# Copyright 2026 Firefly Software Foundation
# SPDX-License-Identifier: Apache-2.0
"""What the outcome of an HTTP send says about the message, without response bodies or implicit replays."""

from typing import Any

from pyfly.notifications.models import EmailMessage, EmailStatus, NotificationResult


async def dispatch_http_email(
    provider: Any, message: EmailMessage, payload: dict[str, Any], path: str, *, id_header: str | None = None
) -> NotificationResult:
    dispatched = False
    try:
        async with await provider._client() as client:
            dispatched = True
            response = await client.post(
                provider._api_base + path,
                json=payload,
                headers={"Authorization": f"Bearer {provider._api_key}", "Content-Type": "application/json"},
            )
            if 200 <= response.status_code < 300:
                provider_id = response.headers.get(id_header) if id_header else response.json().get("id")
                return NotificationResult(message.id, provider.name, EmailStatus.SENT, provider_id=provider_id)
            status = outcome_of(response.status_code)
            return NotificationResult(message.id, provider.name, status, error=f"EMAIL_HTTP_{response.status_code}")
    except Exception as error:
        known_unsent = not dispatched or was_not_sent(error)
        return NotificationResult(
            message.id,
            provider.name,
            EmailStatus.FAILED if known_unsent else EmailStatus.UNKNOWN,
            error="EMAIL_CONNECTION_FAILED" if known_unsent else "EMAIL_SEND_OUTCOME_UNKNOWN",
        )


def was_not_sent(error: BaseException) -> bool:
    """Whether *error*, raised by an HTTP request, says that the request never left: the connection was not made."""
    try:
        import httpx
    except ImportError:
        return False
    return isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.UnsupportedProtocol))


def outcome_of(status_code: int) -> EmailStatus:
    """What an error answer says: a 4xx refused the message, a 5xx may have come after it was accepted."""
    return EmailStatus.UNKNOWN if status_code >= 500 else EmailStatus.FAILED
