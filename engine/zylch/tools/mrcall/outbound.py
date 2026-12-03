"""Dashboard-compatible outbound call submission; no retry or answer inference."""

import logging
import re
from urllib.parse import quote

logger = logging.getLogger(__name__)


def normalize_destination(phone_number: str) -> str:
    """Require an international number, retaining national leading zeros."""
    if not isinstance(phone_number, str):
        raise ValueError("Provide an international phone number with country code")
    value = phone_number.strip()
    if not re.fullmatch(r"\+?[0-9 ()-]+", value):
        raise ValueError("Provide one international phone number without extensions")
    number = re.sub(r"[ ()+-]", "", value)
    if not re.fullmatch(r"[1-9][0-9]{7,14}", number):
        raise ValueError("Include the country code, e.g. +390289040671")
    if re.match(r"39(?:199|806|807|840|841|847|848|901|902|905)", number):
        raise ValueError("This destination prefix is blocked by the MrCall dashboard")
    return number


MAX_GUIDANCE_CHARS = 1200
MAX_DURATION_SECONDS = 600


class DefiniteCallFailure(ValueError):
    """StarChat knows whether it stopped before dispatch or the carrier refused."""

    def __init__(self, status: str, reason: str, message: str):
        self.data = {"status": status, "error": reason}
        super().__init__(message)


class UnknownCallOutcome(Exception):
    """The carrier may already have placed this call."""

    def __init__(self, receipt=None):
        identifiers = {}
        if isinstance(receipt, dict):
            identifiers = {
                key: receipt[key]
                for key in ("uuid", "conversation_uuid")
                if isinstance(receipt.get(key), str) and receipt[key].strip()
            }
        self.data = {"status": "unknown", **identifiers}
        super().__init__(
            "Call submission outcome unknown. Do not retry: the call may have started."
        )


def _guided_fields(
    instructions: str, objective: str, end_condition: str, max_duration_seconds: int
) -> dict:
    fields = {"instructions": instructions, "objective": objective, "endCondition": end_condition}
    for name, value in fields.items():
        if not isinstance(value, str) or not value.strip() or len(value) > MAX_GUIDANCE_CHARS:
            raise ValueError(f"{name} must contain 1–{MAX_GUIDANCE_CHARS} characters of text")
    if (
        type(max_duration_seconds) is not int
        or not 1 <= max_duration_seconds <= MAX_DURATION_SECONDS
    ):
        raise ValueError(
            f"max_duration_seconds must be an integer from 1 to {MAX_DURATION_SECONDS}"
        )
    return {**fields, "maxDurationSeconds": max_duration_seconds}


async def submit_outbound_call(
    client, phone_number: str, business_id: str, guidance: dict | None = None
) -> dict:
    """Submit exactly once. HTTP acceptance proves submission, never an answer."""
    number = normalize_destination(phone_number)
    if not isinstance(business_id, str) or not business_id.strip():
        raise ValueError("Select the calling MrCall assistant first")
    business_id = business_id.strip()
    body = {"toNumber": number}
    atom = "outbound"
    if guidance is not None:
        try:
            body.update(_guided_fields(**guidance))
        except TypeError:
            raise ValueError(
                "Guided calls require instructions, objective, end_condition and max_duration_seconds"
            ) from None
        atom = "guided_outbound"
    endpoint = (
        f"/mrcall/v1/{quote(client.realm, safe='')}/atom/{quote(business_id, safe='')}/{atom}"
    )
    logger.debug("[initiate_call] submit business_id=%s", business_id)
    response = await client.client.post(endpoint, json=body)
    if guidance is not None and response.is_server_error:
        raise UnknownCallOutcome()
    response.raise_for_status()
    if not 200 <= response.status_code < 300:
        raise ValueError("MrCall did not accept the call request")
    payload = None
    if response.content:
        try:
            payload = response.json()
        except ValueError:
            payload = response.text
    if guidance is not None and isinstance(payload, dict):
        outcome = (payload.get("status"), payload.get("error"))
        if payload.get("status") == "unknown":
            raise UnknownCallOutcome(payload)
        if outcome == ("failed", "submission_setup_failed"):
            raise DefiniteCallFailure(
                *outcome, "MrCall could not prepare the call. No request was sent to the carrier."
            )
        if outcome == ("rejected", "carrier_rejected"):
            raise DefiniteCallFailure(*outcome, "The carrier rejected the call request.")
    if isinstance(payload, dict) and (
        payload.get("success") is False
        or payload.get("status") in ("error", "failed", "rejected")
        or payload.get("error")
    ):
        raise ValueError("MrCall reported a failed call submission")
    if guidance is not None and (
        not isinstance(payload, dict)
        or not all(
            isinstance(payload.get(key), str) and payload[key].strip()
            for key in ("uuid", "conversation_uuid")
        )
    ):
        raise UnknownCallOutcome(payload)
    logger.debug("[initiate_call] result=submitted http_status=%s", response.status_code)
    return {
        "phone_number": "+" + number,
        "business_id": business_id,
        "status": "submitted",
        "http_status": response.status_code,
        "provider_response": payload,
    }
