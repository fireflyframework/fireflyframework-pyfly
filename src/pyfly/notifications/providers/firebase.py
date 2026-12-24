# Copyright 2026 Firefly Software Foundation.
# Licensed under the Apache License, Version 2.0.
"""Firebase Cloud Messaging push provider — HTTP v1 API."""

from __future__ import annotations

from typing import Any

from pyfly.client.pooled import PooledHttpClient
from pyfly.notifications.models import EmailStatus, NotificationResult, PushMessage
from pyfly.notifications.providers._http import outcome_of, was_not_sent


class FirebasePushProvider:
    """Bridge to FCM v1 ``/v1/projects/<id>/messages:send`` endpoint.

    Args:
        project_id: GCP project id (FCM uses it in the URL).
        access_token: short-lived OAuth token from your service account.
    """

    name = "firebase"

    def __init__(self, *, project_id: str, access_token: str) -> None:
        self._project_id = project_id
        self._access_token = access_token
        self._http: Any = None

    async def _client(self) -> Any:
        if self._http is None:
            try:
                import httpx  # type: ignore[import-not-found, unused-ignore]
            except ImportError as exc:  # noqa: BLE001
                msg = "FirebasePushProvider requires httpx — `pip install pyfly[client]`"
                raise ImportError(msg) from exc
            self._http = httpx.AsyncClient(timeout=30.0)
        return PooledHttpClient(self._http)

    async def send(self, message: PushMessage) -> NotificationResult:
        async with await self._client() as client:
            sent_ids: list[str] = []
            errors: list[str] = []
            unanswered = refused_late = False
            for token in message.device_tokens:
                try:
                    resp = await self._post(client, message, token)
                    if 200 <= resp.status_code < 300:
                        sent_ids.append(resp.json().get("name", ""))
                        continue
                    errors.append(f"{token}: http {resp.status_code}")
                    refused_late = refused_late or outcome_of(resp.status_code) is EmailStatus.UNKNOWN
                except Exception as error:  # noqa: BLE001 — one device's failure leaves the others' results
                    errors.append(f"{token}: {type(error).__name__}")
                    unanswered = unanswered or not was_not_sent(error)
            if unanswered or (refused_late and not sent_ids):
                status = EmailStatus.UNKNOWN
            else:
                status = EmailStatus.SENT if sent_ids else EmailStatus.FAILED
            return NotificationResult(
                id=message.id,
                provider=self.name,
                status=status,
                error="; ".join(errors) or None,
                provider_id=";".join(sent_ids) or None,
            )

    async def _post(self, client: Any, message: PushMessage, token: str) -> Any:
        return await client.post(
            f"https://fcm.googleapis.com/v1/projects/{self._project_id}/messages:send",
            json={
                "message": {
                    "token": token,
                    "notification": {"title": message.title, "body": message.body},
                    "data": {k: str(v) for k, v in message.data.items()},
                }
            },
            headers={"Authorization": f"Bearer {self._access_token}"},
        )

    async def start(self) -> None:
        """No-op — the pooled HTTP client is created lazily on first use."""

    async def stop(self) -> None:
        """Close the pooled HTTP client on shutdown."""
        if self._http is not None:
            await self._http.aclose()
            self._http = None
