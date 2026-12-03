"""Single-attempt Anthropic-wire adapter with server-enforced price ceilings.

Protocol: https://openrouter.ai/docs/api/api-reference/anthropic-messages/create-a-message.md
Only explicitly priced text/function models are enabled; task quality is unmeasured.
"""

from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace

import httpx

from .budget_pricing import BudgetError
from .openrouter_pricing import provider_policy, request_bound


def _without_cache(request):
    # Only protocol cache hints are removed. Tool arguments and JSON schemas
    # belong to the user and may legitimately have a "cache_control" property.
    body = deepcopy(request)

    def content(blocks):
        if not isinstance(blocks, list):
            return
        for block in blocks:
            block.pop("cache_control", None)
            if block.get("type") == "tool_result":
                content(block.get("content"))

    content(body.get("system"))
    for message in body.get("messages", []):
        content(message.get("content"))
    for tool in body.get("tools") or []:
        tool.pop("cache_control", None)
    return body


class OpenRouterHTTPError(BudgetError):
    def __init__(self, operation, status_code):
        super().__init__(f"{operation} request failed (HTTP {status_code}); no automatic retry.")
        self.status_code = status_code


class OpenRouterClient:
    def __init__(self, api_key, *, http_client=None):
        if not api_key or not api_key.strip():
            raise BudgetError("Configure the selected OpenRouter account's API key.")
        self._key = api_key
        self._http = http_client
        self.messages = self

    def create(self, **request):
        request_bound(request)
        if request.get("model") == "moonshotai/kimi-k3" and "thinking" in request:
            return self._create_k3(request)
        body = _without_cache(deepcopy(request))
        body.pop("service_tier", None)
        if body["model"] == "anthropic/claude-sonnet-5":
            # Validated default-only above. Current Sonnet endpoints do not
            # accept sampling controls when require_parameters is enabled.
            body.pop("temperature", None)
        body.update(
            provider=provider_policy(body["model"]), thinking={"type": "disabled"}, stream=False
        )

        def dispatch(client):
            return client.post(
                "https://openrouter.ai/api/v1/messages",
                json=body,
                headers={"Authorization": f"Bearer {self._key}", "anthropic-version": "2023-06-01"},
            )

        if self._http is not None:
            response = dispatch(self._http)
        else:
            with httpx.Client(timeout=180, follow_redirects=False) as client:
                response = dispatch(client)
        if response.status_code != 200:
            raise OpenRouterHTTPError("OpenRouter", response.status_code)
        # Keep normal JSON types in tool arguments/public responses, but never
        # pass monetary literals through binary float before micro-USD rounding.
        exact = response.json(parse_float=Decimal)
        data = response.json()
        if isinstance(data, dict) and isinstance(data.get("usage"), dict):
            exact_cost = exact["usage"].get("cost")
            if isinstance(exact_cost, Decimal):
                data["usage"]["cost"] = str(exact_cost)
        if not isinstance(data, dict) or not isinstance(data.get("content"), list):
            raise BudgetError("OpenRouter returned an incomplete response; reservation retained.")
        if data.get("model") != request["model"]:
            raise BudgetError("OpenRouter returned a different model; reservation retained.")
        blocks = []
        for block in data["content"]:
            if not isinstance(block, dict) or block.get("type") not in ("text", "tool_use"):
                raise BudgetError("OpenRouter returned unsupported content; reservation retained.")
            blocks.append(SimpleNamespace(**block))
        return SimpleNamespace(
            content=blocks,
            usage=data.get("usage"),
            stop_reason=data.get("stop_reason"),
            model=data.get("model"),
            id=data.get("id"),
        )

    def _create_k3(self, request):
        from .k3_reasoning import chat_request, decode_chat_response

        body = chat_request(request)

        def dispatch(client):
            return client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                json=body,
                headers={"Authorization": f"Bearer {self._key}"},
            )

        if self._http is not None:
            response = dispatch(self._http)
        else:
            with httpx.Client(timeout=600, follow_redirects=False) as client:
                response = dispatch(client)
        if response.status_code != 200:
            raise OpenRouterHTTPError("K3", response.status_code)
        return decode_chat_response(response)
