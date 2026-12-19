import time
from typing import Literal
from uuid import UUID

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, StrictBool, StrictInt

from yafd_chat.infrastructure.runtime import Runtime


class Decision(BaseModel):
    allowed: StrictBool
    archived: StrictBool
    ticket_id: UUID
    user_id: UUID
    identity_version: StrictInt


async def authorize(
    rt: Runtime, ticket: UUID, authorization: str, action: Literal["read", "write"]
) -> tuple[UUID, int]:
    claims = await rt.verify(authorization)
    if "chat:" + action not in claims["scope"].split():
        raise HTTPException(403, "Insufficient permissions")
    try:
        response = await rt.http.post(
            f"/internal/v1/tickets/{ticket}/chat-access",
            headers={
                "Authorization": authorization,
                "X-Chat-Secret": rt.settings.service_secret.get_secret_value(),
            },
            json={"action": action},
        )
        if response.status_code in {401, 403, 404, 409}:
            detail = {
                401: "Invalid access token",
                403: "You do not have permission to access this ticket",
                404: "Ticket not found",
                409: "ticket_archived",
            }[response.status_code]
            raise HTTPException(response.status_code, detail)
        response.raise_for_status()
        result = Decision.model_validate_json(response.content)
        if (
            result.ticket_id != ticket
            or result.user_id != UUID(claims["sub"])
            or result.identity_version != claims["identity_version"]
        ):
            raise ValueError("Access decision does not match request")
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            503, "Ticket access unavailable", headers={"Retry-After": "2"}
        ) from None
    if not result.allowed or (action == "write" and result.archived):
        raise HTTPException(403, "Ticket access denied")
    if time.time() >= claims["exp"]:
        raise HTTPException(401, "Access token expired")
    return result.user_id, claims["exp"]
