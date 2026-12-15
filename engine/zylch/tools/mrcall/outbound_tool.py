"""Approval-gated MrCall calls authenticated with the current Firebase session."""

import logging

import httpx

from zylch.auth import NoActiveSession
from zylch.tools.base import Tool, ToolResult, ToolStatus
from .outbound import (
    MAX_DURATION_SECONDS,
    MAX_GUIDANCE_CHARS,
    DefiniteCallFailure,
    UnknownCallOutcome,
    normalize_destination,
)
from .starchat_firebase import make_starchat_client_from_firebase_session

logger = logging.getLogger(__name__)


class InitiateCallTool(Tool):
    def __init__(self, session_state=None):
        super().__init__(
            name="initiate_call",
            description=(
                "Request a phone call using an explicitly selected MrCall calling assistant. "
                "For a guided call, supply instructions, objective, end_condition and "
                "max_duration_seconds together. Omit all four to use its saved configuration. "
                "Requires approval. Submission does not prove connection or working audio."
            ),
        )
        self.session_state = session_state

    async def execute(self, phone_number: str, business_id: str = None, **guidance) -> ToolResult:
        client = None
        try:
            number = normalize_destination(phone_number)
            caller = business_id
            if not caller:
                raise ValueError("Select the calling assistant via business_id before calling")
            client = make_starchat_client_from_firebase_session()
            result = await client.initiate_outbound_call(number, caller, guidance=guidance or None)
            return ToolResult(
                status=ToolStatus.SUCCESS,
                data=result,
                message=(
                    "Call request submitted to MrCall. This does not confirm an answer, "
                    "working audio, or a completed diagnostic."
                ),
            )
        except NoActiveSession:
            return ToolResult(ToolStatus.ERROR, None, error="Sign in to MrCall before calling")
        except DefiniteCallFailure as exc:
            return ToolResult(ToolStatus.ERROR, exc.data, error=str(exc))
        except ValueError as exc:
            return ToolResult(ToolStatus.ERROR, None, error=str(exc))
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            logger.warning("[initiate_call] HTTP failure status=%s", code)
            return ToolResult(
                ToolStatus.ERROR,
                {"http_status": code},
                error=(
                    "MrCall session expired; sign in again."
                    if code == 401
                    else f"MrCall returned HTTP {code}. No completed call confirmed; do not retry automatically."
                ),
            )
        except UnknownCallOutcome as exc:
            logger.warning("[initiate_call] uncertain guided call outcome")
            return ToolResult(ToolStatus.ERROR, exc.data, error=str(exc))
        except httpx.TransportError:
            logger.warning("[initiate_call] no confirmed submission receipt")
            return ToolResult(
                ToolStatus.ERROR,
                {"status": "unknown"},
                error="Call submission outcome unknown. Do not retry: the call may have started.",
            )
        finally:
            if client is not None:
                try:
                    await client.client.aclose()
                except Exception:
                    logger.warning("[initiate_call] client cleanup failed")

    def get_schema(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": {
                    "phone_number": {
                        "type": "string",
                        "description": "Destination including country code, e.g. +390289040671",
                    },
                    "business_id": {
                        "type": "string",
                        "description": (
                            "Calling assistant ID explicitly chosen by the user. "
                            "Not the destination customer's assistant. Required in every request."
                        ),
                    },
                    "instructions": {
                        "type": "string",
                        "description": "What the calling assistant should say during this call.",
                        "minLength": 1,
                        "maxLength": MAX_GUIDANCE_CHARS,
                    },
                    "objective": {
                        "type": "string",
                        "description": "The result the calling assistant should seek.",
                        "minLength": 1,
                        "maxLength": MAX_GUIDANCE_CHARS,
                    },
                    "end_condition": {
                        "type": "string",
                        "description": "When the assistant should say goodbye and hang up.",
                        "minLength": 1,
                        "maxLength": MAX_GUIDANCE_CHARS,
                    },
                    "max_duration_seconds": {
                        "type": "integer",
                        "description": "The system-enforced maximum duration in seconds.",
                        "minimum": 1,
                        "maximum": MAX_DURATION_SECONDS,
                    },
                },
                "required": ["phone_number", "business_id"],
                "additionalProperties": False,
            },
        }
