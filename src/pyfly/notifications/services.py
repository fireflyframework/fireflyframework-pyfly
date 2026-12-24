# Copyright 2026 Firefly Software Foundation.
# Licensed under the Apache License, Version 2.0.
"""Default notification services that delegate to a provider adapter.

Template / preference / metrics wiring
---------------------------------------
All three optional capabilities follow the same injection pattern — pass them
to the constructor or leave them ``None`` to keep existing behaviour unchanged.

Template rendering (email only)
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
Precedence when ``template_engine`` is injected:

1. **Engine present + ``message.template_id`` set** — ``engine.render(id, data)``
   is called and the result is written to ``message.body_html``.  The provider
   receives an ordinary ``body_html`` message; ``template_id`` / ``template_data``
   are cleared so provider-native template routing is NOT triggered.  An id the
   engine does not know is the provider's own and is forwarded, with a warning.
2. **No engine** (default) — ``message.template_id`` / ``template_data`` are
   forwarded untouched, enabling provider-native template routing (e.g. SendGrid
   Dynamic Templates).

Opt-out / suppression
^^^^^^^^^^^^^^^^^^^^^^
If a ``preference_service`` is injected, EVERY recipient is checked against the
relevant channel — for email this is the full ``to`` + ``cc`` + ``bcc`` set, for
push it is every device token. Opted-out recipients are pruned from the message so
the provider never delivers to them; only when *all* recipients have opted out is a
:data:`~pyfly.notifications.models.EmailStatus.SUPPRESSED` result returned without
calling the provider (each pruned recipient still increments the suppressed counter).

Metrics
^^^^^^^
If a ``metrics`` recorder is injected, the following counters are incremented:

* ``pyfly_notifications_sent_total`` (labels: ``channel``, ``provider``) — on SENT.
* ``pyfly_notifications_failed_total`` (labels: ``channel``, ``provider``) — on FAILED.
* ``pyfly_notifications_unknown_total`` (labels: ``channel``, ``provider``) — on UNKNOWN.
* ``pyfly_notifications_suppressed_total`` (labels: ``channel``) — on SUPPRESSED.

Counters are created once in ``__init__`` to avoid repeated registry lookups.
"""

from __future__ import annotations

import contextlib
import logging
from typing import Any, cast

from pyfly.notifications.models import (
    EmailMessage,
    EmailStatus,
    NotificationResult,
    PushMessage,
    SmsMessage,
)
from pyfly.notifications.ports import (
    EmailProvider,
    NotSentError,
    PushProvider,
    SmsProvider,
)

_logger = logging.getLogger(__name__)


async def _send_safely(provider: Any, message: Any) -> NotificationResult:
    """Delegate to the provider, converting an exception into a result.

    Provider exceptions become a structured NotificationResult rather than
    propagating to the caller (audit #36), matching the Java contract: FAILED
    when the provider says that nothing was sent (``NotSentError``), UNKNOWN
    otherwise. The message may have gone out before the error, and a caller
    that sends a FAILED one again would send it twice.
    """
    try:
        return cast(NotificationResult, await provider.send(message))
    except NotSentError:
        status, error = EmailStatus.FAILED, "NOTIFICATION_NOT_SENT"
    except Exception:  # noqa: BLE001
        kind = "EMAIL" if isinstance(message, EmailMessage) else "SMS" if isinstance(message, SmsMessage) else "PUSH"
        status, error = EmailStatus.UNKNOWN, f"{kind}_SEND_OUTCOME_UNKNOWN"
    return NotificationResult(id=message.id, provider=getattr(provider, "name", "unknown"), status=status, error=error)


class _Outcomes:
    """The counters of one channel's results (none without a *metrics* recorder).

    Counting never fails a send: a recorder that raises must not turn a message the provider took into an error that
    the caller answers by sending it again.
    """

    def __init__(self, channel: str, metrics: Any | None) -> None:
        self._channel = channel
        self._by_status: dict[EmailStatus, Any] = {}
        self._suppressed: Any = None
        if metrics is None:
            return
        for status, name, description in (
            (EmailStatus.SENT, "sent", "Notification sends that succeeded"),
            (EmailStatus.FAILED, "failed", "Notification sends that failed"),
            (EmailStatus.UNKNOWN, "unknown", "Notification sends whose outcome is unknown"),
        ):
            self._by_status[status] = metrics.counter(
                f"pyfly_notifications_{name}_total", description, labels=["channel", "provider"]
            )
        self._suppressed = metrics.counter(
            "pyfly_notifications_suppressed_total", "Notification sends suppressed by opt-out", labels=["channel"]
        )

    def count(self, result: NotificationResult) -> None:
        counter = self._by_status.get(result.status)
        if counter is not None:
            with contextlib.suppress(Exception):
                counter.labels(channel=self._channel, provider=result.provider).inc()

    def count_suppressed(self) -> None:
        if self._suppressed is not None:
            with contextlib.suppress(Exception):
                self._suppressed.labels(channel=self._channel).inc()


async def _filter_opted_in(
    preference_service: Any, outcomes: _Outcomes, addresses: list[str], channel: str
) -> list[str]:
    """Return only the addresses that are opted IN to *channel*.

    Opted-out addresses are dropped (so the provider never delivers to them) and
    counted. This filters EVERY recipient — not just the first — closing the cc/bcc / multi-token opt-out bypass.
    """
    kept: list[str] = []
    for addr in addresses:
        if await preference_service.is_opted_in(addr, channel):
            kept.append(addr)
        else:
            outcomes.count_suppressed()
    return kept


class DefaultEmailService:
    def __init__(
        self,
        provider: EmailProvider,
        *,
        template_engine: Any | None = None,
        preference_service: Any | None = None,
        metrics: Any | None = None,
    ) -> None:
        self._provider = provider
        self._template_engine = template_engine
        self._preference_service = preference_service

        self._outcomes = _Outcomes("email", metrics)
        self._told_templates: set[str] = set()

    async def send(self, message: EmailMessage) -> NotificationResult:
        try:
            result = await self._prepare(message)
        except Exception as error:  # noqa: BLE001 — reported in the result
            # The type alone: the text of the error may hold what the message says.
            _logger.error("email_not_prepared: message %s was not sent: %s", message.id, type(error).__name__)
            result = NotificationResult(
                message.id,
                getattr(self._provider, "name", "unknown"),
                EmailStatus.FAILED,
                error="EMAIL_PREPARATION_FAILED",
            )
        if result is None:
            result = await _send_safely(self._provider, message)
        self._outcomes.count(result)
        return result

    async def _prepare(self, message: EmailMessage) -> NotificationResult | None:
        # ------------------------------------------------------------------
        # 1. Per-recipient opt-out filtering (to + cc + bcc — NOT just the first)
        # ------------------------------------------------------------------
        if self._preference_service is not None:
            had_recipients = bool(message.to or message.cc or message.bcc)
            message.to = await _filter_opted_in(self._preference_service, self._outcomes, message.to, "email")
            message.cc = await _filter_opted_in(self._preference_service, self._outcomes, message.cc, "email")
            message.bcc = await _filter_opted_in(self._preference_service, self._outcomes, message.bcc, "email")
            if had_recipients and not (message.to or message.cc or message.bcc):
                # Every recipient opted out — suppress the whole send.
                return NotificationResult(
                    id=message.id,
                    provider=getattr(self._provider, "name", "unknown"),
                    status=EmailStatus.SUPPRESSED,
                )

        # ------------------------------------------------------------------
        # 2. Local template rendering (takes priority over provider-native)
        # ------------------------------------------------------------------
        if self._template_engine is not None and message.template_id:
            try:
                rendered: str = await self._template_engine.render(message.template_id, message.template_data)
            except KeyError:  # the engine does not know it, so it is the provider's own
                self._tell_unknown_template(message.template_id)
                return None
            message.body_html = rendered
            # Clear provider-native routing to avoid double-processing.
            message.template_id = None
            message.template_data = {}

        return None

    def _tell_unknown_template(self, template_id: str) -> None:
        """Say once for each template that the provider is asked for it: it may be mistyped, or not registered."""
        if template_id not in self._told_templates:
            self._told_templates.add(template_id)
            _logger.warning(
                "email_template_unknown: the template engine has no template %r, so the provider gets its id. "
                "If it is yours, register it with the engine",
                template_id,
            )


class DefaultSmsService:
    def __init__(
        self,
        provider: SmsProvider,
        *,
        preference_service: Any | None = None,
        metrics: Any | None = None,
    ) -> None:
        self._provider = provider
        self._preference_service = preference_service

        self._outcomes = _Outcomes("sms", metrics)

    async def send(self, message: SmsMessage) -> NotificationResult:
        if self._preference_service is not None and message.to:
            opted_in = await self._preference_service.is_opted_in(message.to, "sms")
            if not opted_in:
                self._outcomes.count_suppressed()
                return NotificationResult(
                    id=message.id,
                    provider=getattr(self._provider, "name", "unknown"),
                    status=EmailStatus.SUPPRESSED,
                )

        result = await _send_safely(self._provider, message)

        self._outcomes.count(result)
        return result


class DefaultPushService:
    def __init__(
        self,
        provider: PushProvider,
        *,
        preference_service: Any | None = None,
        metrics: Any | None = None,
    ) -> None:
        self._provider = provider
        self._preference_service = preference_service

        self._outcomes = _Outcomes("push", metrics)

    async def send(self, message: PushMessage) -> NotificationResult:
        # Per-token opt-out filtering (every device token, not just the first).
        if self._preference_service is not None and message.device_tokens:
            message.device_tokens = await _filter_opted_in(
                self._preference_service, self._outcomes, message.device_tokens, "push"
            )
            if not message.device_tokens:
                return NotificationResult(
                    id=message.id,
                    provider=getattr(self._provider, "name", "unknown"),
                    status=EmailStatus.SUPPRESSED,
                )

        result = await _send_safely(self._provider, message)

        self._outcomes.count(result)
        return result
