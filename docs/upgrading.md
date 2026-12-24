# Upgrading

What an existing application notices when it takes a new release, most important first. The
[changelog](https://github.com/fireflyframework/fireflyframework-pyfly/blob/main/CHANGELOG.md) has every change.

## To 26.12.01

### Two changes can stop the start

1. **A singleton that cannot be built stops the start.** It used to be skipped with a DEBUG line, and the application
   ran without its listeners, jobs and endpoints. The error names the bean and what is missing. Fix the bean, mark it
   `@lazy` or take the dependency as optional. `pyfly.context.allow-unresolvable-beans: true` starts without such
   beans meanwhile, with a warning for each.
   See [Beans that cannot be built](modules/dependency-injection.md#beans-that-cannot-be-built).
2. **An unknown name in the configuration stops the start.** A mistyped provider, store, engine or mode used to give
   the default one. The error gives the key and the names it knows. Electronic signatures no longer have a default: an
   application that injects `ESignatureService` names its provider, or `noop` for the development stand-in.
   See [Provider Names](modules/configuration.md#provider-names) and
   [E-signature](modules/ecm.md#auto-configuration-provider-selection).

Start the application once with its production configuration before you deploy, and you have seen both.

### Six change what it does

3. **Webhooks.** `process()` raises when a listener fails, so answer it with a server error and the provider sends the
   event again. An `on_error()` that takes charge of an event must return `True`. The signed body tells duplicates, for
   every source, whatever the `X-Idempotency-Key` says: a source that sends equal bodies for different events needs an
   `event_ids` function, or the second one is ignored. See [Webhooks](modules/webhooks.md#upgrading-to-261201).
4. **`Idempotency-Key`.** A key belongs to an authenticated caller. For anybody else it is ignored, unless the handler
   has `@allow_anonymous_idempotency`. A second request while the first one runs gets 409, and a key reused for another
   request gets 422. See [IdempotencyWebFilter](modules/web-filters.md#idempotencywebfilter).
5. **Notifications.** People who opted out are no longer written to, the templates you registered are rendered by the
   engine you configured, and the sends are counted: the auto-configured services never received those three. An SMS or
   a push that may have gone out is `UNKNOWN`, and no longer `FAILED`. Send only `FAILED` ones again.
   See [Notifications](modules/notifications.md#preferences-opt-out).
6. **Errors of commands and queries.** They are answered with the status and the code of the error the handler raised,
   and no longer all with 400. See [CQRS](modules/cqrs.md).
7. **Parameters.** `?flag=false` is `False`, text that is not of the declared type gets 400, and a value out of its
   declared limits gets 422. See [Type Coercion](modules/web.md#type-coercion).
8. **Metrics.** The buses, transactions, notifications, webhooks and rules now count what their guides say, so new
   series appear. See [MetricsRegistry](modules/observability.md#metricsregistry).

### Smaller ones

- An event listener written with one pattern and no list takes effect. `@event_listener("order.*")` registered nothing,
  and now runs: if you also subscribed that handler by hand, remove one of the two, or it handles each event twice.
  `event_types="order.*"` was read letter by letter, and its `*` matched every event: it now receives only `order.*`
  ([Events](modules/events.md#event_listener)).
- Liveness no longer depends on the database, the broker or the cache: when one is away the process leaves the load
  balancer and is not restarted ([Actuator](modules/actuator.md)).
- A controller its profile or its conditions leave out answers 404.
- Answers and the request log no longer repeat values the server read, nor the address of a failed call to another
  service ([Error handling](modules/error-handling.md)).
- Notification templates render in a sandbox ([Notifications](modules/notifications.md)).
- `TwilioSignatureValidator` wants the body of a JSON callback ([Webhooks](modules/webhooks.md)).
- A project that depends on `pyfly[...]` alone takes another project from PyPI: name the wheel of the release
  ([Installation](installation.md#extras-syntax)).
