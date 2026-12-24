# Webhooks (inbound)

`pyfly.webhooks` accepts webhook callbacks from external systems
(Stripe, GitHub, custom partners). It validates HMAC signatures, dedupes
by idempotency key, and dispatches to listener subclasses.

## Listener

```python
from pyfly.webhooks import AbstractWebhookEventListener, WebhookEvent

class StripeListener(AbstractWebhookEventListener):
    source = "stripe"

    async def handle(self, event: WebhookEvent) -> None:
        if event.event_type == "payment_intent.succeeded":
            ...
```

## Processor

```python
from pyfly.webhooks import HmacSignatureValidator, WebhookProcessor

processor = WebhookProcessor(
    listeners=[StripeListener()],
    signature_validators={"stripe": HmacSignatureValidator(secret="whsec_...")},
)
await processor.process(
    source="stripe",
    raw_body=request_body,
    headers={"X-Signature": "sha256=...", "X-Idempotency-Key": "evt_123"},
)
```

An event is remembered once it was handled, so a duplicate (the same source and the same signed content) is ignored,
and an event that failed is handled when the provider sends it again.

### When a listener fails

The other listeners of the source still run. Then `process()` raises `WebhookListenerError`: answer the provider
with a server error (5xx), so that it sends the event again. The next delivery runs only the listeners that failed.

```python
from pyfly.webhooks import WebhookInProgressError, WebhookListenerError

try:
    await processor.process(source="stripe", raw_body=raw, headers=headers)
except (WebhookListenerError, WebhookInProgressError):
    return Response(status_code=503)   # not handled: the provider tries again
except ValueError:
    return Response(status_code=400)   # not acceptable: bad signature, too large, no validator
return Response(status_code=204)
```

A listener that keeps its failed events itself overrides `on_error()` and returns `True`: the event is settled for
that listener, and a new delivery does not run it again. After any other result, or an exception, the provider is
asked for a new delivery, so an override that only logs loses nothing.

```python
class StripeListener(AbstractWebhookEventListener):
    source = "stripe"

    async def on_error(self, event: WebhookEvent, error: BaseException) -> bool:
        await self.failed_events.save(event)
        return True   # ours from now on
```

Delivery is at least once. A process that dies after the listener's work and before the event is remembered has it
handled again, so make a listener's effects repeatable.

### What makes two deliveries one event

The content the signature covers. Two deliveries of a source with the same body are one event, whatever their
headers say: whoever can repeat a signed request can send it with another `X-Idempotency-Key`. A duplicate found this
way is logged as a warning.

A provider may send one event with bodies that differ, for example in the number of the attempt. Read the event's
identifier from the content then:

```python
processor = WebhookProcessor(
    listeners=[StripeListener()],
    signature_validators={"stripe": StripeSignatureValidator(secret="whsec_...")},
    event_ids={"stripe": lambda event: event.body.get("id")},
)
# or, on the auto-configured bean: processor.register_event_id("stripe", lambda event: event.body.get("id"))
```

An event whose identifier is missing or empty is told apart by its body.

A provider may also send equal bodies for different events, such as a periodic ping, and number them in a header.
Name that header, and only for a source whose headers you trust, because something else authenticates it:

```python
processor.register_event_id("internal-gateway", lambda event: event.headers.get("X-Event-Id"))
```

`event.headers` finds a header whatever its case.

### Knowing that a delivery was ignored

`process()` returns the event of a duplicate too, with `event.duplicate` true, and no listener ran for it. The counter
`pyfly_webhooks_duplicates_total` counts them by `source` and by what told them (`told_by` is `id` or `body`). Watch
`told_by="body"` for a new source: if it grows, the source sends equal bodies for different events, and needs a
function that tells them apart.

## Idempotency providers (SP-6)

The processor deduplicates events by idempotency key using a pluggable
`WebhookEventStore`. Two providers are available out of the box:

| Provider | Class | Characteristics |
|----------|-------|-----------------|
| `in-memory` (default) | `InMemoryWebhookEventStore` | Single-process, no extra deps; state is lost on restart |
| `redis` | `RedisWebhookEventStore` | Durable, shared across all workers; keys expire automatically |

Select the provider via `pyfly.webhooks.idempotency.provider`.

### Redis store

`RedisWebhookEventStore` stores each idempotency key in Redis with an expiry
TTL, so the store self-prunes without a background job. The `redis.asyncio`
client is injected by auto-configuration; the `redis` package must be present
(`pip install redis[asyncio]`).

```yaml
pyfly:
  webhooks:
    enabled: true
    idempotency:
      provider: redis
      redis:
        url: redis://localhost:6379/0
      ttl-seconds: 86400
      claim-seconds: 300
```

### Configuration keys

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `pyfly.webhooks.enabled` | `bool` | — | Must be `true` to activate auto-configuration |
| `pyfly.webhooks.idempotency.provider` | `in-memory` \| `redis` | `in-memory` | Idempotency store backend |
| `pyfly.webhooks.idempotency.redis.url` | `str` | `redis://localhost:6379/0` | Redis connection URL (redis provider only) |
| `pyfly.webhooks.idempotency.ttl-seconds` | `int` | `86400` | Seconds before an idempotency key expires (redis provider only) |
| `pyfly.webhooks.idempotency.claim-seconds` | `int` | `300` | Longest time a process may hold an event it is handling (redis provider only) |

**Duplicates that arrive at the same time.** In one process the second waits for the first. Across processes the
Redis store claims the event while it is handled, and `process()` raises `WebhookInProgressError` for the duplicate:
answer with a server error, and the provider asks again later. A claim expires after `claim-seconds`, so set it above
the time your slowest listener takes. A store of your own takes part when it also implements `WebhookClaimStore`
(`claim` and `release`); with `already_processed` and `remember` alone, two processes may handle one event at the
same time.

## Signature validators (SP-6)

### `SignatureValidator` Protocol

All validators implement the `SignatureValidator` Protocol:

```python
class SignatureValidator(Protocol):
    def is_valid(self, *, body: bytes, signature: str | None) -> bool: ...
```

Register validators with `WebhookProcessor` by source name:

```python
processor.register_validator("github", GitHubSignatureValidator(secret="..."))
```

or pass them at construction time via `signature_validators={"source": validator}`.

### Built-in validators

#### `NoOpSignatureValidator`

Accepts every request regardless of the signature value. Register it explicitly, and only for a source something
else authenticates: a source with no validator is refused.

> **Security note.** `NoOpSignatureValidator` accepts forged requests. Configure a real validator (such as
> `HmacSignatureValidator`) for every source that anyone can reach.

#### `HmacSignatureValidator`

Verifies a `sha256=<hex>` style HMAC-SHA256 header. The prefix is
configurable via `header_prefix` (default `"sha256="`).

```python
HmacSignatureValidator(secret="shared_secret")
```

#### `StripeSignatureValidator`

Validates Stripe's `Stripe-Signature` header format:
`t=<unix-timestamp>,v1=<hmac>[,v1=<hmac>...]`. The signed payload is
`f"{timestamp}.{body}"` (UTF-8). Requests older than `tolerance_seconds`
(default 300) are rejected to prevent replay attacks.

```python
StripeSignatureValidator(secret="whsec_...", tolerance_seconds=300)
```

#### `GitHubSignatureValidator`

Validates GitHub's `X-Hub-Signature-256` header (`sha256=<hex>` over the
raw body). A named alias over `HmacSignatureValidator` with the `sha256=`
prefix.

```python
GitHubSignatureValidator(secret="github_webhook_secret")
```

#### `TwilioSignatureValidator` — HTTP middleware only

> **Not compatible with the `SignatureValidator` Protocol.**
>
> Twilio's scheme signs the *request URL* and *form parameters*, not the raw
> body, so `is_valid(*, body, signature)` cannot be used. Do **not** register
> it with `WebhookProcessor`. Instead, verify Twilio requests in an HTTP
> middleware layer that has access to the full URL and decoded form data
> before the body is consumed as JSON.

```python
validator = TwilioSignatureValidator(auth_token="...")
ok = validator.is_valid(
    url="https://example.com/webhooks/twilio",
    params=request.form,
    signature=request.headers["X-Twilio-Signature"],
)
```

Twilio does not sign a JSON body itself. It signs a URL whose `bodySHA256` query parameter is the digest of the
body, so pass the raw body, which is compared with that digest, and empty `params`:

```python
ok = validator.is_valid(
    url=str(request.url),            # the public URL, with its query string
    params={},
    signature=request.headers["X-Twilio-Signature"],
    body=await request.body(),
)
```

A URL that carries `bodySHA256` is not valid without the body, and a body is not valid with a URL that carries no
digest of it.

## Secure ingress and migration

Sources without an explicitly registered signature validator now fail closed.
For an already-authenticated internal source, register `NoOpSignatureValidator()`
explicitly; merely registering a listener no longer disables authentication.
Signature and idempotency header names are case-insensitive, and duplicate names
with different casing are rejected. The HTTP boundary must also reject duplicate
raw header fields before converting them into a dictionary.

`WebhookProcessor(max_body_bytes=1_048_576)` rejects oversized input before
signature validation or JSON parsing. This bounds processor input, not HTTP
server allocation: read `request.stream()` with a counter at ingress for a true
request-body limit. `Body[bytes]` preserves the original bytes, including empty
and non-UTF-8 payloads, but uses the usual eager body binding and has no standalone
streaming cap. The form-size setting applies only to form binding.

HMAC validators consume original bytes. Stripe verification signs the original
ASCII timestamp plus `b"."` plus the unchanged body; no decode/re-encode occurs.
The in-memory/Redis duplicate check and listener dispatch do not constitute a
transaction with application data. Durable atomic receipt/workflow creation and
business deduplication belong in the application.

### Upgrading to 26.12.01

- **Check your `on_error()` overrides first.** `process()` used to return normally when a listener failed, and
  remembered the event first, so a new delivery was ignored and the event was lost. It now raises
  `WebhookListenerError`, unless the listener's `on_error()` returns `True` to say that it took charge of the event.
  An override that keeps the event but returns nothing gets it again: return `True` from it.
- Answer `WebhookListenerError` with a server error, as in [When a listener fails](#when-a-listener-fails).
  `process()` also raises `WebhookInProgressError` when another process is handling the event (Redis store).
- Duplicates were told by the `X-Idempotency-Key` header alone, so a source that sends no such header had no duplicate
  check at all. They are now told by the signed content, for every source (see
  [What makes two deliveries one event](#what-makes-two-deliveries-one-event)). If a source sends equal bodies for
  different events, register the function that tells them apart before you upgrade, or the second one is ignored.
- The keys a `WebhookEventStore` receives have a new form, `<source>:<digest>`. Keys remembered before the upgrade are
  not recognized: an event the provider sends again across the upgrade may be handled once more.
- The in-memory store keeps the last 100,000 keys; it used to keep them all.
- `TwilioSignatureValidator.is_valid()` refuses a URL with `bodySHA256` unless it gets the `body` too.
