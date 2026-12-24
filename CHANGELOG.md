# Changelog

All notable changes to PyFly will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

---

## v26.12.01 (2026-12-24)

**This release has security fixes: upgrade every application that uses an earlier one.** Read
[Upgrading](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/upgrading.md) first. It says in one page what an existing application notices, and what to do.

### Check whom you wrote to

**People who had opted out were still written to, even with the right setting.** The email, SMS, and push services
that PyFly configures never received the preference service, so neither `pyfly.notifications.preference.store` nor a
`NotificationPreferenceService` bean of your own had any effect. Opt-outs take effect from this release on, but the
upgrade does not undo what was sent: compare the opt-outs that you keep with the messages that you sent after them. A
service that your own code builds with a `preference_service` was not affected.

### Breaking changes that can stop the start

Start the application once with its production configuration before you deploy it, and you have seen them.

- A singleton that cannot be built stops the start. It was skipped with a DEBUG line, and the application ran without
  its listeners, jobs, and endpoints. `pyfly.context.allow-unresolvable-beans: true` starts without such beans
  meanwhile ([guide](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/dependency-injection.md#beans-that-cannot-be-built)).
- An unknown name stops the start in every setting that chooses among a few: providers, stores, engines, and modes.
  It gave the default one without a word ([list](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/configuration.md#provider-names)).
- E-signatures have no default provider. An application that injects `ESignatureService` names its provider, or
  `noop` for the development stand-in, which marked every envelope as signed
  ([guide](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/ecm.md#auto-configuration--provider-selection)).
- `pyfly.notifications.template.engine: jinja2` without Jinja installed stops the start.

### Breaking changes in what an application does

- **Webhooks.** `WebhookProcessor.process()` raises when a listener fails, so that the provider sends the event
  again: answer it with a server error. `on_error()` must return `True` to take charge of an event. Duplicates are told by the
  signed body and no longer by `X-Idempotency-Key`: a source that sends equal bodies for different events needs an
  `event_ids` function ([guide](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/webhooks.md#upgrading-to-261201)).
- **`Idempotency-Key`.** A key belongs to an authenticated caller and is ignored for anybody else, unless the handler has
  `@allow_anonymous_idempotency`. A second request while the first one runs gets 409, and a key reused for another
  request gets 422 ([guide](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/web-filters.md#idempotencywebfilter)).
- **Notifications.** An SMS or a push that may have gone out is `UNKNOWN`, no longer `FAILED`: send only `FAILED` ones
  again. The templates that you register are rendered by the engine that you configured
  ([guide](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/notifications.md#preferences--opt-out)).
- **Commands and queries.** Their errors are answered with the status and code of the error that the handler raised, no
  longer all with 400 ([guide](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/cqrs.md)).
- **Parameters.** `?flag=false` is `False`, text that is not of the declared type gets 400, and a value outside its
  declared limits gets 422 ([guide](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/web.md#type-coercion)).
- **Event listeners.** `@event_listener("order.*")` registered nothing and now runs: remove a subscription that you
  added by hand, or the handler runs twice. `event_types="order.*"` matched every event and now matches only those
  ([guide](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/events.md#event_listener)).
- A controller that its profile or its conditions leave out answers 404.
- Liveness no longer depends on the database, the broker, or the cache. When one is away the process leaves the load
  balancer and is not restarted ([guide](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/actuator.md)).

### Breaking changes in Agentic

Read the upgrade notes of the guides for [models](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/agentic/models.md#which-credential-and-which-endpoint),
[embedders](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/agentic/embeddings.md#which-key-and-which-address),
[HttpTool](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/agentic/tools.md#default-headers),
[prompts](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/agentic/prompts.md), and
[costs](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/agentic/observability.md#cost-resolution) before you upgrade an application that uses Agentic.
[Pydantic AI 2.84.0](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/agentic/migration.md#pydantic-ai-2840-and-current-claude-prices) has its own.

- `base_url` of a model specification now counts for Anthropic, Google, Mistral, and Bedrock, where it
  was ignored. A stale value now receives the credential: remove or correct it.
- An explicit credential no longer goes to an address of the environment. **This does not fail:** a call
  with an explicit key and a gateway in `OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL`, or a similar variable
  leaves the gateway and goes to the provider itself, with only a warning in the log, until you set
  `base_url`. A provider without an address of its own, such as Azure or Ollama, does fail.
- A key of the environment no longer goes to the address of a specification or an embedder. State both, or
  neither. Models raise `ModelBuildError`; embedders and stores raise `CredentialAddressError`.
- The Pinecone store and the Cohere, Google, Mistral, and Voyage embedders take no address. To keep one from
  the environment (`PINECONE_CONTROLLER_HOST`, `CO_API_URL`, `GOOGLE_CLOUD_UNIVERSE_DOMAIN`), leave `api_key`
  out and set the variable of the key too.
- An empty credential is refused instead of falling back to the environment.
- A credential or an address of the caller is refused while `ANTHROPIC_CUSTOM_HEADERS`,
  `OPENAI_CUSTOM_HEADERS`, or `PINECONE_ADDITIONAL_HEADERS` is set for that client. Move the headers of a
  model to `settings={"extra_headers": {...}}`.
- `region`, `project`, `api_version`, and Azure, Google, and Vertex AI model names must be plain names.
- `google-vertex` refuses a credential or a `base_url` that it would not use.
- `HttpTool` refuses `default_headers` without `default_header_origins`, `file:` and other addresses that
  are not `http` or `https`, and headers of the model that change how a request is read
  (`Transfer-Encoding`, `Content-Length`, `Connection`, `Upgrade`, `TE`, `Trailer`, `Proxy-*`).
- Prompt templates render in Jinja's sandbox: access to interpreter internals raises `PromptError`, and
  `range()` above 100,000 items fails.
- These clients no longer follow redirects: the OpenAI and Azure embedders, OpenAI models with a
  `ModelClientPolicy`, and OpenRouter models with a `base_url`. Give them the final address.
- An `HttpTool` with a borrowed client returns the redirect response, instead of following it, when the
  default headers go with the request.
- `FRAMEWORK_PRICE_TABLE` is empty. Costs, budgets, and quotes of Claude 5.x models change to their own
  published prices, and a model without a price is reported as unknown.
- Claude on Bedrock without `max_tokens` asks for the model's maximum output and streams. The role needs
  `bedrock:InvokeModelWithResponseStream`, and answers can cost more.
- `agentic` requires Jinja 3.1.6, Pydantic AI 2.84.0, and genai-prices 0.4.1; `agentic-binary` requires
  pypdf 7.

### Security

- Idempotent responses are replayed only to the authenticated caller they were made for, in the same tenant, and after
  the authorization rules have run. A 401, 403, or 429 is never stored.
- Webhook events are identified by what their signature covers, and the signed digest of a Twilio JSON body is checked.
- Answers and the request log no longer repeat values that the server read, nor the address of a failed call to
  another service.
- Notification templates render in Jinja's sandbox, and access to interpreter internals raises `ValueError`.
- The development SMS and push providers no longer log the number, the title, or the text of a message.
- An unknown token store name stops the start, instead of keeping revocations in the memory of one process.
- `pyfly.web.correlation.accept-tenant-header: false` ignores the tenant that a caller claims.
- New projects and the installation instructions name the wheel of the GitHub release. PyFly is not published on PyPI,
  where another project has its name; `pyfly add` warns when a project depends on that name alone.
- A provider credential travels only to an address that its own source chose, for models, embedders, and
  vector stores. Owned clients of models do not follow redirects.
- `HttpTool` sends its default headers only to listed origins, drops them on a redirect to another one, and
  refuses headers of the model that name another site beside them.
- Prompt templates cannot reach the interpreter.
- Raise pypdf, dnspython, filelock, oauthlib, pyasn1, semver, and soupsieve to releases with security fixes.
- **Advisories without a fix that PyFly can take:** chromadb, orjson, Pillow, and ragas, which arrive only with optional
  Agentic extras, and virtualenv, which only the development group of this repository installs. The
  [dependency guide](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/dependency-updates.md#known-advisories-and-the-packages-that-carry-them) says which extras
  and what to do.
- GitHub attests the wheel and the source distribution of each release:
  `gh attestation verify pyfly-26.12.1-py3-none-any.whl --repo fireflyframework/fireflyframework-pyfly`.

### New metric series

The buses, transactions, notifications, webhooks, and rules that PyFly configures never received the metrics registry.
They count now, so these series appear ([guide](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/modules/observability.md#metricsregistry)):

- `firefly_cqrs_command_*` and `firefly_cqrs_query_*`: processed, failed, and time; also validation failures of commands.
- `pyfly_notifications_sent_total`, `_failed_total`, `_suppressed_total`, and the new `_unknown_total`.
- `pyfly_rule_evaluations_total`, `pyfly_rules_matched_total`, `pyfly_rule_actions_fired_total`, and
  `pyfly_rule_errors_total`.
- `pyfly_webhooks_duplicates_total`, new: the ignored deliveries, by source and by what told them.

### Added

- Regional locales and variants: `pyfly.i18n.supported-locales`, and messages that fall back from `ca-ES-valencia` to
  `ca-ES` and `ca` before the default locale.
- `pyfly.eda.outbox.unmatched-events: dead-letter` keeps the events that no handler subscribes to. By default they are
  settled as before, now with a warning and a count.
- `pyfly.context.fail-on-scan-error: true` stops the start when a module of a scanned package cannot be imported. By
  default the module is left out as before, now with a warning.
- The health indicator `eda_delivery` fails liveness when the process stopped delivering events for good.
- `WebhookEvent.duplicate` says that a delivery was ignored, and `event.headers` finds a header whatever its case.
- `NotSentError` lets a notification provider of your own say that nothing was sent.
- `pyfly.web.validation.include-input: false` leaves the rejected value out of validation errors.
- `public_message` of an exception class says what its caller is told.
- Your own bean for the port of a provider, a preference service, or a template engine replaces the configured one.
- Test on Python 3.14 and 3.15, and on PostgreSQL 18 and 19. On Python 3.15 the extras that need `onnxruntime` do not
  install yet.
- `ModelClientPolicy` accepts Anthropic and Bedrock for retries and timeouts.
- `HttpTool(default_header_origins=...)` lists the hosts that receive the default headers.
- `CredentialAddressError` is public, and `AzureEmbedder` can take its endpoint from the environment.

### Fixed

- `@disable_idempotency` works on a controller method, and answers with 204 and 205 are kept for a retry.
- A send is no longer reported as an error because its counter failed.
- An exception converter of your own with a negative `@order` replaces a built-in one, also for `Valid[Body[T]]`.
- Unknown routes and refused CSRF checks answer as problem documents when `pyfly.web.problem-details.enabled` is set.
- A parameter of a class of your own is built with the constructor of the class.
- Processes that start together on a new database create the audit journal once, instead of failing.
- `pyfly.server.http: 2` without quotes starts Granian.
- A bean declared as a union is named after its members on Python 3.14 and later.
- The Lumen sample names a cache provider that exists, and CI runs its tests.
- New installations work with the Anthropic SDK 2.x, which failed on every Claude call with history or tools.
- Honor `max_retries=0` on Bedrock, which made up to five attempts.
- Record Anthropic models in the automatic audit, and Bedrock models built with one attempt. A request that
  the Anthropic adapter would repeat by itself is not sent.
- Price each Claude 5.x model at its own rate, with the regional rate of Bedrock.
- Detect common Spanish, French, and German orders to ignore the instructions in the prompt guard.

### Documentation

- [Upgrading](https://github.com/fireflyframework/fireflyframework-pyfly/blob/v26.12.01/docs/upgrading.md) is new. The filter guide lists the CSRF filter at its real place, and both editions of
  the book describe webhooks and signatures as they work.
- Agent budgets count the spend of one process, not of a deployment.

---

## v26.11.08 (2026-11-13)

### Added

- Add native OpenRouter support to PyFly Agentic model factories and portable
  reasoning options, with OpenRouter credentials, gateway profiles, custom endpoints,
  app attribution, and managed HTTP client policies.

### Fixed

- Remove sub-millisecond jitter from Redis session expiry observations without
  renewing or recreating sessions; document approximate deadlines on older servers.
- Correct integration fixtures for externally migrated PostgreSQL cache tables
  and verify the documented fail-closed OAuth behavior on MySQL and MariaDB.
- Inspect SQLite transaction state on its worker thread to prevent an event-loop
  deadlock with shared connections on SQLAlchemy 2.0.
- Resolve secret-manager placeholders and environment overrides in configured
  HTTP Basic and form-login users before authentication.
- Honor native auto-configuration ordering so Agentic can resolve Data and Audit
  infrastructure, and preserve model identifiers in quota configuration maps.
- Respect OTLP trace endpoint precedence, preserving signal-specific receiver
  paths. Deliver incurred usage to cost sinks even when a hard budget is exceeded,
  and record traced failures once.
- Keep pipeline and delegated memory local to each agent invocation, bypass result
  caching for streams, and isolate cancelled cache followers from shared tool work.
- Recheck workflow budgets after queued calls acquire concurrency capacity.
- Bound concurrent `BatchLLMStep` calls with a total deadline and validate sizes
  and timeouts. Reject background execution, deprecate the ignored polling option,
  and document ordinary provider pricing rather than provider batch discounts.
- Scope new Qdrant point IDs to namespace and logical document ID, protect reserved
  payload fields, and retain namespace-scoped legacy reads and deletes. Successful
  upserts retire matching legacy points; existing physical-ID collisions fail closed.
  Upgrade or stop old writers before migration and restore already overwritten data
  from authoritative documents or backups.
- Reject SQLite vector upserts for document IDs owned by another namespace and
  roll back the entire batch while preserving updates within the same namespace.
- Scope new Chroma IDs and reserved metadata to each namespace. Preserve legacy
  reads, but reject legacy writes and deletes that need migration; back up and
  reindex into a new collection rather than attempting unsafe automatic cleanup.
- Keep OpenRouter requests on their configured endpoint and credential instead of
  falling back to OpenAI defaults. Reject incompatible provider/model-class combinations
  before constructing a client.

### Security

- Mask credentials nested inside configuration lists, tuples, and dictionaries
  before exposing configuration through Admin views.
- Warn when Admin binds externally without required authentication. Document
  authenticated operator access, CSRF handling, and network controls while
  retaining the existing isolated-network defaults.
- Require `pypdf>=6.21.4,<7` and the OpenTelemetry 1.45.2 family, and refresh
  dependency locks to `certifi==2026.10.23`.

### Known limitations

- ChromaDB 1.5.9 retains upstream security advisories. Its server, collection
  schemas, and configuration writers must be trusted; dense embeddings do not
  bypass schema deserialization. Namespace isolation fixes do not repair those
  advisories. Use another backend when this trust boundary cannot be enforced.

## v26.11.07 (2026-11-02)

### Added

- Expose a typed streaming HTTP response port so applications can consume bounded
  response streams without depending on a particular HTTP vendor.
- Publish the existing OAuth URI and scope validation helpers, together with
  read-only client identity and endpoint properties for application registration checks.

### Fixed

- Allow applications to suppress inherited authorization on signed downloads without
  changing a shared client's defaults. This mode rejects redirect, authentication
  and event-hook paths that could reintroduce credentials.
- Provide opt-in sanitized transport errors during streaming send, body reads and
  response cleanup. Default HTTP exception and timeout behavior remains unchanged
  for existing SDK bridges and retry policies.

## v26.11.06 (2026-11-02)

### Added

- Add asynchronous pipeline checkpoint adapters while retaining synchronous file
  checkpoint compatibility. The native relational durable-run port supports
  scoped, static linear flows with one human approval on SQLite and PostgreSQL.
- Bind persisted runs to immutable graph and execution-plan digests, original
  input, completed results, worker claim epochs and approval generations. An
  independent human decision can admit continuation without replaying completed
  nodes; queued or waiting runs can be cancelled with a version check.
- Register the opt-in durable store through native Agentic DI and framework schema
  management. State changes, ordered lifecycle events and immutable audit facts
  share the primary PyFly Data transaction, including rollback after a caught
  inner persistence error.

### Changed

- Reject unsupported durable branching, automatic retries, shared-state reducers,
  arbitrary starting positions and caller-supplied approval flags before effects.
  Hosts must enforce current reviewer permissions and bind executable resources
  into the admitted plan. Unknown external outcomes are never automatically replayed.

## v26.11.05 (2026-11-02)

### Added

- Add bounded FIFO admission for asynchronous workers, with explicit waiter limits,
  queue deadlines and cancellation-safe permit transfer. Configure queued bulkheads
  through the native resilience registry and close them during application shutdown.

### Fixed

- Stop pipeline execution when checkpoint persistence fails and reject inconsistent
  saved results or typed state before scheduling effects. Persistence errors are
  non-retryable and do not expose stored content or backend exception messages.
- Resume cyclic runs from their saved position and preserve explicit starting
  boundaries across restarts. Keep a human approval barrier authoritative when
  parallel nodes complete, retaining completed peer results without bypassing approval.
- Acknowledge workflow journal entries only after successful persistence and return
  detached durable replay values so callers cannot silently rewrite earlier history.
  Propagate journal failures through native workflow composition and retry boundaries.
- Keep resilience primitive imports independent of optional database and context
  dependencies while preserving the public dependency-injected registry type.

### Changed

- Reject checkpointed dynamic fan-out and ambiguous historical conditional resumes
  before dispatch rather than implying durability the saved format cannot establish.
  Document uncertain external effects, execution-only completion callbacks and the
  limits of checkpoint authorization, graph identity and distributed coordination.

## v26.11.04 (2026-11-01)

### Added

- Add optional immutable output-admission hooks and explicit guarded streaming with
  configurable byte and time limits, preserving native typed results and message APIs.

### Fixed

- Admit guarded output before ordinary observers, agent memory and result delivery
  across asynchronous, synchronous and guarded streaming runs. Recheck changed hook
  output and reject replaced result types or native history before further publication.
- Reject incompatible incremental streams and raw event callbacks before model calls
  when output guards are attached. Retain observed usage and finalize interrupted
  streams without repeating model calls, admission or memory writes.

## v26.11.03 (2026-11-01)

### Added

- Add native atomic session claims for memory, Redis, SQLite and PostgreSQL, consuming
  persisted OAuth2/OIDC state, nonce and PKCE exactly once before provider exchange.
  Unsupported stores and SQL dialects reject callback claims before external I/O.

### Fixed

- Retire the previous session capability during claims so stale requests cannot restore
  consumed challenges. Keep pending and uncertain continuations anonymous; publish
  authentication only through conditional persistence and configured session limits.
- Suppress stale cookies after session revocation or expiry, and preserve authentication
  recency and concurrency admission when a completed failed reauthentication restores
  the prior identity. Rejection, cancellation and uncertain persistence fail closed.
- Exclude raw session identifiers, malformed serialized values and provider error
  descriptions from session/OAuth2 diagnostics.

## v26.11.02 (2026-11-01)

### Added

- Add optional `SessionExpiryStore.expires_at()` observations to the SQL, in-memory
  and explicit Redis session stores without reading attributes, renewing TTL or
  changing custom-store compatibility. SQL observations use a fresh primary read.
- Record `HttpSession.authenticated_at` only on a fresh-login rotation, allowing
  applications to distinguish completed authentication from OAuth state persistence.
  This observation is not an identity-provider claim or an authority grant.

## v26.11.01 (2026-11-01)

### Added

- Expose native `LabInput` for text or finite JSON objects across datasets, evaluations,
  benchmarks, comparisons and sessions. Mapping-aware runners receive actual objects;
  existing text input, output strings and scorer semantics remain compatible.

### Fixed

- Validate complete Lab input batches before invoking runners and give each invocation
  an independent snapshot, preserving authored inputs and recorded results when a runner
  mutates its argument. Reject non-JSON values, nonfinite numbers and cyclic inputs.
- Preserve custom evaluation-case fields during dataset export, and exclude input-copy
  overhead from measured benchmark latency.
- Encode Unicode SMTP text and HTML bodies for seven-bit servers while preserving
  message content, attachments and blind-recipient privacy.

## v26.10.32 (2026-10-31)

### Fixed

- Consume Azure email request logging options through an explicitly disabled logging policy before
  the aiohttp transport. Sending and same-operation status lookup no longer fail locally with an
  unexpected `logging_enable` argument. Keep logging disabled, retries and redirects blocked, and
  ambiguous provider outcomes unchanged; this correction does not replay prior unknown submissions.

## v26.10.31 (2026-10-31)

### Added

- Add optional native `CacheCoordination` for serialized compare-and-set, owner-checked eviction,
  rolling-window admission and per-bucket reset. PostgreSQL uses database time, row locks,
  independent primary transactions, bounded event history and bounded expired-bucket cleanup.
- Declare `pyfly_cache_windows` on framework metadata for operator-owned migrations.
  Native DI exposes coordination and the cache on the same adapter and datasource.
- Bind the owning application's transaction registry outside the complete native HTTP/WebSocket
  middleware stack, including management and streaming responses. Expose `bind_registry` for explicit
  headless ownership, with nested/error/cancellation restoration and explicit no-registry masking.

### Changed

- Select PostgreSQL for enabled default/auto caching, borrowing the registered primary datasource.
  Use database time for default PostgreSQL TTL writes, reads and cleanup; preserve explicit clock overrides.
  Unknown/unavailable providers fail startup; memory and Redis remain explicit choices.
  The cache extra includes native relational/PostgreSQL dependencies and retains Redis compatibility.
- Keep cache clearing separate from rolling-window coordination and dedicated idempotency namespaces.
  Existing generic HTTP response idempotency and local resilience rate limiting are unchanged.

### Fixed

- Recheck conditional-value expiry after acquiring the row lock, so an expired owner cannot act after
  waiting. Skip locked expiry candidates and recheck their expiry during deletion, preserving owners
  renewed concurrently with cache cleanup.
- Keep PostgreSQL TTLs and coordination windows in UTC elapsed seconds across session-local DST,
  and prevent another started application context redirecting a request's plain transaction calls.

## v26.10.30 (2026-10-31)

### Added

- Add opt-in native DI Admin audit read ports with mandatory trusted scope resolution,
  current scoped permissions, bounded immutable cursor pages and unanchored range checks.
  Provide a read-only native dashboard view with keyboard details and authorized paging;
  no journal mutation, external custody, global tenant search or OTel history is implied.
- Expose known/partial/unknown/unavailable cost coverage and a known subtotal from the
  shared native UsageTracker, plus a bounded OTel status counter. Preserve legacy
  numeric totals and budgets without repricing historical or manual observations.
- Add frozen, bounded SkillPackage snapshots with exact skill pins, dependency-first
  resolution and host-provided requirement checks. Packaging grants no tool capability,
  implicit installation, signature trust or remote execution authority.

### Fixed

- Fail closed on invalid Admin configuration instead of silently disabling configured
  authentication. Discard HTTP query values before retention and honor configured
  monitoring exclusions; keep saturated SSE advancing with gaps and replay deduplication.
- Retain the actual prepared streaming HTTP status instead of the filter's 200 sentinel.
  Label HTTP dispatch and Agentic retained usage honestly as process-local operations data.
- Register Admin log capture only through native lifecycle start/stop, retaining other
  contexts' handlers and removing it after failed startup or ordinary shutdown.
- Refuse Admin journal reads inside active, suspended or repository auto-read Data units,
  and recheck current scope authority before releasing facts.

## v26.10.29 (2026-10-31)

### Added

- Add opt-in `pyfly.audit` frozen, bounded reference facts and an injectable native
  SQL journal sharing the existing business Data unit and transactional outbox.
- Serialize scoped hash chains, deduplicate stable event IDs, reject conflicting
  facts and keep mandatory audit failures atomic with business state.
- Provide cheap scoped high-watermarks, bounded reads, captured-prefix verification
  and deterministic complete NDJSON export with concurrent/tamper checks.
- Expose checkpoint signing/verifying ports and safe low-cardinality native
  observability, provider-neutral archive/receipt ports, bounded signed segments
  and native outbox delivery. Supply a create-only local filesystem adapter with
  explicit unlocked storage limits and injected Ed25519 key resolvers.
- Add opt-in trusted-context recording and native SQL repository, SQL outbox,
  Agentic, HTTP dispatch and authentication/authorization hooks. Commit mandatory
  external-effect intent before dispatch and retain observed/unknown outcomes
  without copying model content, entity state, envelopes or HTTP credentials.
- Add optional atomic once-only intent admission for stable native command IDs;
  fence uncertain EDA deliveries and Agentic effects against automatic replay.
  Expose configured modules and actual DI-bound adapters as a bounded coverage
  report rather than claiming exhaustive application event capture.

### Security

- Reject ambiguous declared-port bean aliases instead of silently selecting one;
  honor exactly one primary across every bound factory and retain all list candidates.
- Reject audit entry updates/deletes and PostgreSQL truncation; prevent SQLite
  replacement inserts from bypassing guards when recursive triggers are disabled.
- Reject unbounded/content payload fields and redact native append storage errors
  and caught-failure rollback diagnostics without changing rollback/savepoint state.
- Refuse another manager's same-named native Data unit in transaction boundaries,
  auto/infrastructure units and managed repository/session/stream access; caught
  refusals mark the held unit rollback-only instead of crossing application contexts.
- Fail startup when enabled native audit requires missing SQL extras; preserve
  lightweight disabled discovery and explicitly supplied journal/archive adapters.
- Preserve native rollback-test manager ownership without weakening application
  isolation; refuse unsupported audited checkpoint resumes and tool boundary
  overrides before provider dispatch.

### Migration

- Audit is opt-in. Apply native audit/outbox schema and mutation guards through the
  schema owner before enabling a migration-managed deployment. Keep the application
  role separate from the migration owner and use the business datasource.
- Existing operational logs/traces are not automatically converted into a complete
  journal. Hosts retain responsibility for authenticated scope/actor facts,
  semantic event coverage, read/export permissions and retention acceptance.
- Enroll recording modules explicitly and provide a trusted context resolver.
  Review supported adapters and reconciliation requirements before enabling
  strict delivery. Local archive readback is not business-table restoration,
  independent signing custody, WORM retention or remote exactly-once execution.

## v26.10.28 (2026-10-31)

### Added

- Add inline CID attachments across native SMTP, SendGrid, Resend and optional
  Azure Communication Email, preserving existing positional message constructors.
- Add explicit email transport capabilities and an optional operation-status port.
  Azure email uses the official async SDK, explicitly selected managed identity or
  injected credentials, stable operation correlation and bounded same-origin status
  lookup. It does not automatically replay POSTs, follow operation URLs to another
  host or infer mailbox delivery. Azure Email retires September 30, 2028; retain
  replaceable configuration and review current Microsoft lifecycle guidance.

### Fixed

- Verify SMTP certificate chains and hostnames for STARTTLS and implicit TLS;
  reject plaintext authentication and unverified injected contexts. Native CA and
  client-certificate files or a qualified SSLContext can configure trusted endpoints.
- Fail closed on explicitly unknown email provider names while retaining custom
  provider overrides and explicit dummy/local compatibility.
- Keep message payloads, headers, attachments and provider bodies out of default
  diagnostics. Native error results expose stable codes, with uncertain DATA or
  SDK outcomes reported as UNKNOWN rather than retryable guaranteed failures.

### Migration

- Treat SENT as provider acceptance. UNKNOWN requires reconciliation or explicit
  review; a stable message/operation ID is not an exactly-once guarantee. Dummy
  capabilities do not declare real delivery or observed network readiness.
- Consumers relying on raw provider error strings must use the safe native codes.

## v26.10.27 (2026-10-31)

### Added

- Provide portable authenticated MCP tools, resources and prompts through public SDK
  registries, with bounded SQL session metadata and admission for independent API replicas.
- Honor `pyfly.scheduling.enabled` without changing the default scheduling behavior;
  disabled applications discover and start no scheduled jobs.
- Add a bounded, copied JSON consumer context with scoped asynchronous lifetimes and
  recursive private-envelope redaction for composing applications.
- Allow native after-begin customizers to return transaction synchronizations, registering
  them before binding a new unit and preserving completion and cleanup on every outcome.
- Configure verified outbound HTTP TLS and optional client certificates through native
  HTTP clients, and serve native TLS and mutual TLS through supported server adapters.

### Fixed

- Preserve every managed datasource's parameter-hiding policy, including replicas,
  migrations and named compatibility factories, to keep bound values out of diagnostics.
- Restrict certificate-header trust to explicitly configured ingress policy and redact
  sensitive HTTP headers and span attributes from default diagnostics.

### Migration

- Multi-instance MCP hosts must provision the framework session and admission tables;
  production schema validation does not create them automatically. Keep inbound credential
  authorization in the host application and never forward its bearer token to a provider.
- Customizers returning `None` remain compatible. Hand-opened transactions using a returned
  synchronization must supply a registration callback; dropping it fails closed.

## v26.10.26 (2026-10-31)

### Added

- Expose frozen `ModelPriceQuote` values and `quote_model_price()` for known base
  USD input/output text-token rates, using an explicit pricing provider and public
  timestamp/context selection. Record effective Decimal rates, source version and
  selected-row digest without retaining context values or probing usage totals.
- Return no quote for missing, invalid or usage-tiered rates, local/transport-only
  identities or cross-provider fallback rows so applications can choose an explicit
  fallback before reserving durable budgets.

### Fixed

- Omit the model credential secret from `Credential` representations and nested
  `ModelSpec` representations without changing intentional field access, dataclass
  serialization, equality or native factory/resolver credential use.
- Skip invalid scalar cost resolver results (booleans, non-numeric, negative or
  non-finite values) while preserving zero, ordered fallback and strict unknown-cost
  behavior. Existing usage aggregates are unchanged.

## v26.10.25 (2026-10-31)

### Fixed

- Preserve missing and ambiguous transitive dependency errors inside configured beans
  instead of silently replacing a policy with `None` or a parameter default.
- Defer auto-configured consumers of declared user beans until later auto-configuration
  dependencies are available, preserving native model transport and security policies.
- Keep genuinely absent optional dependencies, root defaults and explicitly declining
  factories unchanged; retain precise dependency diagnostics when startup fails.
- Restore the certifi lock entry's published version and artifact URLs after the
  previous framework version bump changed unrelated dependency metadata.

### Migration

- Repair or remove configured beans with broken dependency graphs. Optional injection
  no longer hides their missing or ambiguous dependencies by selecting a default.

## v26.10.24 (2026-10-31)

### Added

- Add `read_from_primary=True` to native `@transactional`, `TransactionTemplate` and
  `TransactionDefinition` boundaries for read-only snapshots on a datasource's primary
  even when a read replica is configured. Preserve isolation, read-only guards, dialect
  hints, native session participants and application session options.
- Expose the actual route through `UnitOfWork.read_from_primary`; reject an explicit
  primary-demanding participant joining a replica unit with `IllegalTransactionStateError`
  and guidance to open an independent `REQUIRES_NEW` snapshot.

### Fixed

- Allow read-only primary snapshots to use SQLite's deferred read transaction while an
  outer writing unit is suspended, avoiding the write-lock cycle of a writing workaround.
- Refuse explicit primary authority on a custom session factory bound directly to a
  known replica engine, and report that replica route accurately for transactional and auto units.

## v26.10.23 (2026-10-31)

### Added

- Add native `pyfly.security` policy specifications, contexts, decisions and a pure
  evaluator with strict version-one schemas and deeply immutable value fields.
- Intersect principal/action/target permissions and execution ceilings across policy
  layers; deny overrides approval, approval thresholds increase and approval TTLs shorten.
- Preserve explicit zero limits, reject malformed numbers and unknown fields, and
  fail closed when the required policy set is missing. Applications retain ownership
  of durable revisions, trusted approval evidence, reservations and effect enforcement.

## v26.10.22 (2026-10-30)

### Fixed

- Render native Agentic skills through bounded config interpolation without executing
  template calls, operators, loops or Python attribute traversal.
- Preserve deeply immutable JSON config, schemas and requirements; validate nested
  fields, nullable types and defaults with shared expansion limits before allocation.
- Confine declared skill files and lazy resource reads to descriptor-relative,
  no-follow filesystem operations with explicit size, depth and resource limits.
- Reject duplicate skill/resource keys, ambiguous frontmatter and unsupported schema
  rules instead of silently selecting or ignoring conflicting authoring data.

### Migration

- Canonical skill digest serialization changes existing digest values; republish or
  version approved snapshots explicitly. Skill bodies now accept the documented
  interpolation/filter subset, and nested JSON arrays are immutable tuples. Review
  the [skill authoring and migration guidance](docs/modules/agentic/skills.md#bind-and-render)
  before upgrading existing published skills.

## v26.10.21 (2026-10-30)

### Added

- Run bounded JSON functions in operator-approved Docker and Kubernetes sandboxes with explicit authorization, resource observation, effect callbacks and fail-closed reconciliation.
- Isolate Kubernetes control traffic with a bounded direct websocket, protected connection snapshots and a verified restricted namespace.
- Add the optional `agentic-sandbox-kubernetes` extra and document sandbox lifecycle and isolation requirements.

## v26.10.20 (2026-10-30)

### Added

- Select native Google Cloud Storage through ECM auto-configuration and the optional `ecm-gcs` extra.
- Create each document version with a generation precondition and no SDK retry. Preserve ambiguous upload failures for explicit readback; reads select retained document versions.
- Document the adapter, credentials, configuration and large-file boundaries in the module guide and both book editions.

## v26.10.19 (2026-10-30)

### Added

- Compose an authenticated, bounded MCP 2026 Streamable HTTP transport with native web lifecycle and request context.
- Stop and drain individual RabbitMQ subscriptions without deleting their durable queues.
- Stop and drain individual Kafka listeners while retaining committed offsets and configure shared SASL/TLS client security.

## v26.10.18 (2026-10-30)

### Added

- Expose `pyfly.server.launch` for synchronous launcher composition before the
  ASGI application lifecycle. It selects native server and event-loop adapters
  without creating a second application context or resolving asynchronous beans.
- Share context-free active-profile resolution between application and CLI startup.

### Fixed

- Retain typed TLS, listener and tuning settings in CLI launch and development
  reload. Explicit unavailable event loops fail before serving.
- Carry the selected event loop into native server configuration without mutating
  the caller's properties. Translate winloop to Uvicorn's custom factory contract.
- Preserve ephemeral port zero across native server adapters and suppress private
  filesystem details when TLS file validation fails.

## v26.10.17 (2026-10-30)

### Added

- Build OpenAI-compatible and Ollama models through a DI-owned `ModelFactory`
  with explicit SDK retry/timeouts and a borrowed native streaming HTTP port.
- Expose native incremental HTTP responses, cookie suppression, shared-client
  transport configuration, and per-context OTLP header mappings.
- Select native auto-configurations explicitly in headless `ApplicationContext`
  instances and create bounded operation runtimes with `AgenticRuntime.scope()`,
  borrowing DI providers and shared services without retaining per-operation models.
- Select `pyfly.observability.metrics.exporter=none` to suppress ambient OTLP
  export while keeping the DI-owned metrics provider available.

### Fixed

- Route native web and pipeline spans through private DI providers, preserve W3C
  parentage, and finalize pipeline spans/tasks on cancellation.
- Defer application-owned observability provider disposal until native operations
  and lifecycle beans drain, preserving spans completed during shutdown.
- Fail startup clearly when configured OTLP export lacks its optional HTTP exporter.
- Rebind native Pydantic AI tracers and metric instruments when the application
  selects its providers during startup, preserving resource/exporter ownership.
- Close buffered and incremental stream spans and restore the parent context on
  startup, native close, memory, and usage-finalization failures.
- Withhold exception messages and stack traces in Agentic spans by default; retain
  error types/status and count failed runs without duplicating token metrics.
- Enforce the goal-decomposition step budget across decomposition, phase planning,
  and task execution. Stop before planning later phases after exhaustion and report
  incomplete goals as unsuccessful while retaining completed task results.

## v26.10.16 (2026-10-29)

### Fixed

- Derive `supports_forced_tool_choice=False` for Ollama so the native SDK uses
  automatic tool selection. Explicit measured profile overrides retain precedence;
  native JSON schemas, reasoning fields and `max_tokens` budgets are preserved.
- Apply the factory-derived Ollama profile to public string-selected agents and
  per-run overrides. Preserve SDK endpoint/credential environment behavior,
  supplied model identity and application-owned client lifecycles.

## v26.10.15 (2026-10-29)

### Added

- Add public synchronous persistent `ExecutionSession` instances through
  `MontyEnvironment.create_session`, keeping callbacks on the creating thread
  and guest variables/functions across explicitly counted feeds.
- Add typed `ExecutionHalt` and `ExecutionReject` controls, trusted rejection
  feedback, cumulative budgets, exact built-in data-only crossings and
  deny-by-default OS/host-object snapshot dispatch. Accepted halt never resumes
  guest code; rejected feeds drain with further host callbacks denied.
- Add installed-wheel real-Monty qualification on Linux. Persistent static
  `type_check=True` is explicitly unavailable with SDK 0.0.23 because suspended
  callbacks lose checker context; one-shot asynchronous checking is unchanged.
  Session lifetime checks are cooperative; trusted callbacks own I/O deadlines.

## v26.10.14 (2026-10-29)

### Fixed

- Build Ollama chat models with the native Ollama provider and serialize configured
  token budgets through its supported `max_tokens` request field. Preserve model
  reasoning fields, tool-schema capabilities and explicit measured profile overrides.
  OpenAI, Azure and unknown compatible endpoints retain their existing behavior.

## v26.10.13 (2026-10-28)

### Fixed

- Keep headless OAuth authorization and token-validation imports usable with the
  security extra alone. HTTP endpoints and browser login load on demand when
  their public exports are requested; existing type identities remain unchanged.
- Preserve the authenticated resource owner's subject and originating grant type
  throughout refresh-token rotation and persistent-store restarts. Access tokens
  identify the registered application separately with `client_id`, so owned-token
  introspection does not confuse an application with its user.
- Permit public authorization-code clients to rotate their client-bound refresh
  tokens after PKCE acquisition. Confidential clients still authenticate, machine
  grants remain restricted to their registered grant type, and existing atomic
  rotation/reuse defenses remain in place.
- Reject refresh records whose original subject and grant type were not recorded.
  After upgrading, existing user refresh sessions require authorization again;
  machine callers acquire a new client-credentials token. The current client
  registration cannot establish a historical grant's origin. Existing access
  JWTs retain their normal expiry and validation policy.

## v26.10.12 (2026-10-27)

### Added

- Typed SSE events with IDs, retry hints and comments, a bounded asynchronous
  emitter, optional heartbeats and an asynchronous response-factory preflight.
  A single pull-driven producer owns stream iteration and cleanup so native
  agent context managers remain valid across yields and disconnects. The
  existing finite emitter and synchronous response construction remain available.
- Optional native OAuth2 authorization-parameter and verified-authentication
  hooks, a public ID-token validator factory, configurable login claim mappings
  and strict OIDC mode. Reserved state, nonce, PKCE and client parameters remain
  framework controlled; policy denial happens before session identity publication.
- Opt-in raw verified claim mappings preserve structured JSON attributes without
  changing existing string-only attribute mappings.

### Fixed

- Forward an explicitly configured OpenAI embedding API base URL to the SDK
  instead of silently selecting its ambient/default endpoint.
- Forward explicitly configured Ollama embedding bearer credentials to the selected HTTP endpoint.
- Bind configuration properties before eager factories resolve dependent services,
  preserving explicit user factories and late registration.
- Include IANA time zone data so named zones remain available without an
  operating-system time zone database.
- Redact client registration credentials from generated representations.

## v26.10.11 (2026-10-24)

### Changed

- Include the previously unreleased dependency metadata from Dependabot PR #196:
  `agentic-openai-embeddings` and `agentic-azure-embeddings` require
  `openai>=3.36.0`, `agentic-binary` requires `pypdf>=6.21.2`, and the `fastapi`
  extra requires `fastapi>=0.158.0`. The v26.10.10 lock already selected OpenAI
  3.37.0, pypdf 6.21.2 and FastAPI 0.162.0; these changes raise declared
  minimums without introducing an application API change. PR #196 also separates
  native uv project updates from pip documentation updates.
- Preserve the qualified SQLAlchemy `>=2.0.50` minimum while the repository lock
  selects 2.1.6. Use Dependabot's `lockfile-only` strategy for project dependency
  updates so compatible lock refreshes do not raise application requirements.
  Keep documentation requirements under the separate pip updater and retain
  the existing SDK and feature-flag compatibility caps.
- Raise the book toolchain's PyYAML requirement to `>=6.0.3,<7` from Dependabot
  PR #197; the installed version remains 6.0.3.
- Refresh the Lumen and native Agentic book companion locks against 26.10.11,
  including the current SDK pins, so their documented locked installs work.

### Documentation

- Refresh current release installation examples and download links, document
  dependency-floor maintenance, and rebuild the aligned English/Spanish books.
  Native Agentic APIs, Monty 0.0.23 examples and canonical artwork are preserved.

## v26.10.10 (2026-10-24)

### Fixed

- Bind Code Mode arguments using inferred `@agent_tool` handler signatures when
  explicit `ParameterSpec` metadata is absent. Preserve defaults and keyword
  arguments while routing every bridged call through `tool.execute` for guards
  and call listeners.

### Changed

- Adapt optional script execution to `pydantic-monty==0.0.23` and its SDK runtime
  binary. Each run owns a bounded `AsyncMonty` worker pool and a fresh session;
  completion, failure and cancellation close the session and workers.
- Preserve `MontyEnvironment`, `SecureScriptRunner` and direct Code Mode calls
  for synchronous and asynchronous host tools. Synchronous callbacks run off the
  application event loop; asynchronous callbacks are awaited on their owner loop.
- Keep deny-by-default guest capabilities, the 30-second wall-clock default,
  memory and recursion limits. Reject non-`None` `max_allocations` before starting
  workers because Monty 0.0.23 removed that control. The wall-clock budget also
  covers host-tool waits; cancellation does not undo completed host effects.
- Keep Pydantic AI 2.59.0 and the existing Ragas, datasets and feature-flag cohort
  compatibility constraints.

### Documentation

- Update current installation and dependency guidance and English/Spanish books
  for Monty 0.0.23, with runnable computation and mixed sync/async Code Mode
  examples, lifecycle guidance and allocation-limit migration instructions.

## v26.10.09 (2026-10-24)

### Changed

- Remove the Presidio backend, its spaCy/model setup, the `pii` extra and the
  dedicated Presidio CI lane. Native pattern redaction stays enabled by default.
  The default engine is `regex`; legacy `auto` selects regex. Explicit
  `presidio` selection fails with migration guidance; remove the old nested
  configuration and rebuild application dependency locks.
- Consolidate compatible dependency updates from Dependabot PR #193 and pin
  native Agentic to Pydantic AI 2.59.0. Preserve Monty 0.0.18 and the compatible
  Ragas 0.2.6 / LangChain community 0.3 adapter; document why incompatible major upgrades
  remain excluded.
- Retain `openfeature-flagd-core>=1.0.0,<2` to preserve the shared PyFly/LaraFly
  fractional cohort contract. Version 2 changes the hash input to a canonical
  CBOR array and shifts existing assignments; adopting it requires an explicit
  shared-contract migration rather than changing the conformance vectors.
- Preserve the qualified asyncmy 0.2.11 minimum while the lock selects 0.2.16.
- Reduce the admin console's canonical brand-kit logo size in the header.
- Stage installer source without copying local virtual environments, worktrees
  or caches, avoiding large duplicate trees while preserving source dotfiles and
  the book build tools.

### Documentation

- Update installation, logging, dependency and Agentic guides, current release
  links, and both English and Spanish books for the hotfix and redaction
  migration. Historical release records retain their original dependency facts.

## v26.10.08 (2026-10-24)

### Added

- Integrate the complete Agentic framework as the optional native `pyfly.agentic`
  module, with agents, tools, memory, content ingestion, embeddings, vector stores,
  reasoning, pipelines, workflows, evaluation, security and observability.
- Add application-owned configuration, dependency injection, `AgentFactory`,
  registries, usage/quota accounting and provider/resource lifecycle management.
  Agent beans must come from their application's factory or receive its runtime
  explicitly; unmanaged and foreign beans fail startup with guidance.
- Add namespaced `agentic` and `agentic-*` extras. Existing framework extras keep
  their meanings; the base installation does not require an AI SDK.
- Compose relational, PostgreSQL, MongoDB and pgvector persistence with native
  `pyfly.data` datasources, clients and transaction managers. Memory operations
  join the application's unit of work and preserve rollback and resource ownership.
- Add agents, tools, workflows and usage/quota views to the admin console, with
  per-application inventories and the console's existing authorization controls.
- Apply the canonical `fireflyframework/brand-kit` logos, Manrope font, colors and
  favicon throughout `pyfly admin`, including light, dark and mobile layouts.
- Publish downloadable SHA-256 checksums for every package and book release asset.
- Expose Agentic in CLI project creation, the interactive feature wizard and
  feature management, plus an explicit installer option. Generated Agentic
  applications select the official GitHub Release wheel for their CLI version.

### Changed

- Require migration from `fireflyframework_agentic` to `pyfly.agentic` without
  legacy aliases. Public APIs use `Agent`, `AgentTool`, `AgenticConfig`, `agent`
  and `agent_tool`; see the native migration guide for the complete name map.
- Isolate provider credentials and HTTP-client ownership between applications,
  preserve owner-loop affinity, and close/reopen owned model resources on runtime
  shutdown/restart. Blocking on the owner loop and cross-loop streaming fail
  clearly rather than reusing a client on the wrong loop.
- Exclude nested virtual environments, caches and generated book review artifacts
  from source distributions.
- Await native application events and async memory operations, route managed HTTP
  tools through `HttpClientPort`, and initialize plugins through native DI and lifecycle.
- Encrypt typed memory content when configured and reject ambiguous legacy
  namespace/schema layouts with explicit migration guidance. Conversation history
  remains process-local; persistent working facts use the configured memory store.
- Reject removed standalone configuration controls instead of accepting settings
  that no longer affect native behavior.
- Keep PostgreSQL JSONB variants executable in Alembic revisions generated on
  SQLite by importing their nested text type.

### Documentation

- Integrate every standalone guide and example into the framework documentation,
  with native configuration, DI/lifecycle, migration and local Ollama tutorials.
- Add matching English and Spanish book chapters and runnable companions covering
  agents/tools, knowledge/reasoning and workflow operations.

Standalone repository archival remains gated on publication and verification of
this replacement release and its migration notice.

## v26.10.07 (2026-10-21)

### Fixed

- Preserve explicit application response security policies in both
  `SecurityHeadersFilter` and the public `SecurityHeadersMiddleware`. Match header
  names case-insensitively and add configured defaults only when absent, avoiding
  values such as `X-Content-Type-Options: nosniff, nosniff` and preserving an
  explicit `Referrer-Policy: no-referrer`.
- Keep unrelated response headers and repeated `Set-Cookie` fields unchanged,
  including when both public security header adapters are composed.

### Documentation

- Explain response-policy precedence in the security, web, and filter guides and
  both book editions. Explicit application policies remain the application's
  responsibility; the framework does not compare their strength.
- Synchronize package, installer, website, examples, and book downloads with
  `v26.10.07` (normalized package version `26.10.7`).

## v26.10.06 (2026-10-14)

### Fixed

- Honor standard OpenTelemetry service identity for newly created trace and
  metric providers ([#151](https://github.com/fireflyframework/fireflyframework-pyfly/issues/151)).
  An explicit nonempty `pyfly.observability.tracing.service-name`, including
  `PYFLY_OBSERVABILITY_TRACING_SERVICE_NAME`, retains priority; otherwise use
  `OTEL_SERVICE_NAME`, then `service.name` from `OTEL_RESOURCE_ATTRIBUTES`,
  then `pyfly.app.name`, then `pyfly-app`.
- Preserve other SDK resource attributes and use SDK parsing for resource
  environment values, including URL encoding. Remove the implicit framework
  service-name default that previously masked standard environment identity.

### Documentation

- Explain identity precedence and deliberate overrides in the observability
  guide and both book editions; examples leave the service name unset so a
  platform-injected `OTEL_SERVICE_NAME` is respected.
- Synchronize package, installer, site, and book download examples with
  `v26.10.06` (normalized package version `26.10.6`).

### Compatibility

- Existing global and user-defined providers keep their resources. Identity is
  configured at provider creation; restart the process to apply changes to
  process-global providers. This release does not redeploy running workloads
  or rewrite historical telemetry.

## v26.10.05 (2026-10-14)

### Changed

- Resolve the grouped Dependabot updates with refreshed runtime, development,
  documentation, and book dependencies; pin all 14 Python setup workflow uses
  to the v7.0.0 action commit. Preserve the qualified SQLAlchemy 2.0.50 and
  asyncmy 0.2.11 minimums while updating their locked versions.
- Upgrade cryptography to the patched 50 line. The optional `pii` extra uses
  official Presidio commit `5e2fcea990aa3b99660d2aea9121d0ba74a8940b` because
  the published anonymizer still caps cryptography below 49. PII installations
  require Git and GitHub access until a compatible upstream release is qualified.
  Existing pip PII installations must explicitly reinstall that source before
  upgrading because the upstream distribution version is unchanged; follow the
  migration commands in the dependency notes and finish with `pip check`.
- Update WeasyPrint to 70 and CairoSVG to 2.9.1 or later for the EN/ES books.
  See [dependency update notes](docs/dependency-updates.md) for the complete
  version ledger, source provenance, and platform requirements.

### Fixed

- Preserve Redis Streams blocking reads beyond Redis 8's five-second socket
  timeout, including indefinite reads, delivery after idling, and cancellation.
- Adapt strict typing to updated Click, jsonpath-ng, Redis, and mypy contracts.
  Keep installer and Testcontainers unit checks isolated from host profiles
  and the Docker daemon.

### Documentation

- Synchronize package, installer, site, and book download examples with this
  release. The tag and displayed version are `v26.10.05`; package metadata is
  `26.10.5`.

## v26.10.04 (2026-10-14)

### Documentation

- Include the revised public OAuth client and authorization-server references
  and rebuilt English and Spanish PDF/EPUB books in the software release.
  The references describe the shipped code and refresh APIs, endpoint bindings,
  response-validation limits, and application-owned token custody.
- Synchronize package, installer, site, and download examples with this release.
  The tag and displayed version are `v26.10.04`; package metadata is `26.10.4`.

### Compatibility

- Runtime behavior is unchanged from v26.10.03. Books are rebuilt from the
  software tag and their checksum manifest records that exact source commit.
  Earlier software and standalone book releases retain their original assets.

## v26.10.03 (2026-10-14)

### Fixed

- The native authorization-server HTTP token endpoint now forwards an
  authorization code, its exact redirect URI and its PKCE verifier to
  `AuthorizationServer.token()`. Missing bindings and malformed verifiers are
  rejected before code redemption; Unicode verifier input returns a protocol
  error instead of an internal server error.
- OAuth Basic credentials are form-decoded after splitting the encoded pair.
  The public acquisition client and native opaque-token introspector now
  interoperate with registered credentials containing reserved characters,
  spaces or Unicode. Ordinary ASCII credential wires remain unchanged.

### Compatibility

- The direct authorization-server API, atomic grant-store behavior and existing
  machine/refresh HTTP contracts are preserved. Code replay still revokes the
  refresh family issued from that code. The standalone machine acquisition
  client's strict access-token-only response profile is unchanged.

## v26.10.02 (2026-10-13)

### Added

- Public `OAuth2Client.refresh_token()` for one bounded refresh request with
  optional scopes, explicit Basic or POST authentication and a resource
  indicator. Missing response scopes and refresh tokens remain absent;
  applications retain access-policy validation and rotating-token custody.
- `OAuth2Client.exchange_code()` accepts explicit client authentication and a
  resource indicator. The existing POST authentication and default wire format
  are preserved. Resources are validated identifiers sent only to the trusted
  token endpoint; they are never fetched.

### Compatibility

- Code, redirect URI and client credentials now reject controls, invalid UTF-8
  and values exceeding their 4096-byte request bound before HTTP. Public clients
  retain POST authentication without a secret; Basic requires confidential
  credentials. Resource and refresh-scope limits are documented in the
  [standalone OAuth client guide](docs/modules/oauth2-client.md).
- Neither operation retries or changes authentication methods after a failure.
  Applications still own callback state and issuer checks, encrypted storage,
  refresh serialization and reconciliation of unknown provider outcomes.
  Returned ID tokens remain opaque values, not verified identities.

## v26.10.01 (2026-10-06)

### Added

- Feature flags backed by OpenFeature and the flagd evaluator. The optional
  `feature-flags` extra enables layered configuration, watched JSON or YAML,
  HTTP sync, and writable in-memory or relational stores. The portable flag
  document, targeting, and shared tables follow the Firefly contract used by
  PyFly and LaraFly.
- `FeatureFlags` provides typed synchronous and asynchronous evaluation with
  principal, roles, tenant, application, profiles, and contributed context.
  `@feature_flag` gates functions, classes, and routes, with fallbacks and a
  configurable disabled-route status. Templates rendered through
  `ModelAndView` receive `feature_flag()` and `feature_variant()` helpers.
- `/actuator/flags`, the admin dashboard, and `pyfly flags` provide reads,
  previews, and guarded writes with optimistic `expectedVersion`. A put whose
  definition is not yet visible can return `{key, refreshPending: true}`;
  callers should poll GET after the owning transaction commits. A native
  database conflict can require retrying the entire caller transaction.
- An optional flagd-compatible sync endpoint publishes effective definitions
  with bearer authentication and ETag handling. Source failures preserve the
  last good document and report source health.
- Flag evaluation metrics, change and evaluation events, health information,
  expired-flag debt, test overrides, and the `feature_flags` pytest fixture.
- A [Feature Flags guide](docs/modules/feature-flags.md), the shared
  [contract](docs/modules/feature-flags-contract.md), executable
  [Lumen example](samples/lumen/README.md), and updated English and Spanish
  books with a feature-flags appendix.

### Compatibility

- Feature flags remain off until `pyfly.feature-flags.enabled` is true. The
  optional extra is included in `full`; public imports and a closed gate remain
  available without it.
- Applications whose Alembic `target_metadata` includes `framework_metadata`
  will see the shared `firefly_feature_flags` and
  `firefly_feature_flag_changes` tables in their next autogenerated revision.
  Runtime creation depends on the database store and its DDL setting.
- The admin dashboard displays a Feature flags page even while flags are
  disabled. An application fixture named `feature_flags` takes precedence over
  the plugin fixture. Poll durations use PyFly syntax such as `500ms` and `5s`.

## v26.09.15 (2026-09-30)

### Added

- Public typed synchronous and asynchronous JWKS fetch injection and caller
  validation budgets, including
  single-flight refresh lock waiting. Existing byte, key, cache, algorithm,
  issuer and audience limits remain enforced. Custom fetch resources belong
  to the caller; late results are rejected without publishing a new cache.
- `OAuth2Client.client_credentials()` acquires Bearer tokens with bounded
  scopes, explicit Basic or POST confidential-client authentication, and an
  optional remaining timeout. Unsolicited refresh and ID tokens are rejected.

### Fixed

- Default JWKS networking disables environment proxies as well as redirects.
  Fetch failures are redacted at the public token-validation boundary.

### Compatibility

- Existing authorization-code, device and opt-in device PKCE flows retain
  their authentication defaults. No provider policy or refresh grant is added.
- Synchronous JWKS deadlines are cooperative: blocking network operations and
  injected fetchers cannot be preempted, and cancelling an outer thread does
  not cancel its work. The API rejects results returned after the budget.
  `validate_async()` awaits an explicitly supplied async fetcher, propagates
  cancellation and waits for its cleanup, without background thread work.

## v26.09.14 (2026-09-30)

### Added

- `OAuth2Client.authorize_device(..., use_pkce=True)` supports providers that
  require S256 PKCE for device authorization. PyFly generates the proof, sends
  its challenge and method, and retains the verifier privately on the returned
  client-owned grant. `poll_device_token(grant)` sends the matching verifier on
  every poll without exposing it in the grant representation.

### Compatibility

- Device PKCE is explicitly opt-in; the default device authorization and token
  forms are unchanged. Existing ownership, deadline, cumulative slow-down,
  timeout backoff, cancellation and resource cleanup behavior is preserved.
- No password grant, plain challenge method or automatic downgrade is added.
  Keep grants opaque and do not log or serialize their secret fields.

## v26.09.13 (2026-09-30)

### Fixed

- OpenAPI component names and references for constrained named aliases no longer
  include process-specific Pydantic identities when constraints contain colons.
  Independent processes now produce the same document while preserving schema
  constraints, aliases, validation/serialization modes and discriminator mappings.
- Preserve custom Pydantic schema-generator policies and distinguish colliding
  types without rewriting schema values or changing HTTP runtime behavior.

### Upgrading

- No public API or dependency changes. Component names affected by the identity
  leak intentionally change; regenerate clients from the corrected specification.
  Release 26.09.12 remains available as historical evidence.

## v26.09.12 (2026-09-30)

### Added

- Documentation-only `@openapi_operation` and public operation, request body,
  parameter, response and response-header metadata for manual handlers. Declare
  optional bodies, multiple media types/statuses and exact response headers
  without changing function signatures, request binding or response dispatch.
- Public framework-neutral `RouteMetadata` supports offline generation without
  application startup, service resolution or optional web dependencies.
- OpenAPI security schemes, global requirements and per-operation overrides,
  including explicit public operations. These declarations describe the contract;
  they neither grant access nor enforce authentication or authorization.
- Public custom Pydantic `schema_generator` and `create_app(openapi_generator=...)`
  extension points for consumer schema policies and the served specification.

### Fixed

- Generate unions, discriminated unions, `Annotated` types, containers, recursive
  models, UUIDs, enums and parameter constraints using Pydantic. Input schemas use
  validation mode; response schemas use serialization mode, preserving aliases.
- Resolve schema references and discriminator mappings across colliding model
  names and differing input/output schemas. Repeated exports and reversed route
  discovery produce deterministic documents.
- Respect explicit operation IDs and mapping names, qualify inferred name
  collisions, and reject duplicate explicit IDs or controller path/method pairs.
- Inspect controller methods without evaluating custom descriptors or properties.

### Upgrading

- Existing decorators and runtime bindings retain their behavior. Explicit
  responses replace the declared status, including framework validation errors;
  `replace_responses=True` replaces the whole inferred response map. An explicit
  `request_body=None` suppresses body inference and `security=[]` overrides global
  requirements for that operation.
- Richer inferred schemas and collision-qualified IDs intentionally change the
  generated specification. Set an explicit unique name/operation ID for clients
  that require a fixed identifier. See the web guide for complete examples.

## v26.09.11 (2026-09-30)

### Fixed

- `TaskScheduler.discover()` skips custom descriptors before binding
  scheduled methods. Scanning a Pydantic settings instance no longer evaluates
  `model_fields` or `model_computed_fields`, which emitted
  `PydanticDeprecatedSince211` warnings in 26.09.10. Discovery still finds and
  executes ordinary, inherited, static and class methods marked `@scheduled`.
- Regression coverage verifies both the absence of Pydantic warnings and that
  discovery never executes custom descriptor, property or cached-property getters.

### Upgrading

- No configuration or public API changes. No warning filters are required.
  Custom descriptors are not evaluated to obtain scheduled callables; expose
  scheduled jobs as methods.

## v26.09.10 (2026-09-29)

Reusable infrastructure hardening discovered while building Firefly Weave.

### Added

- Public `HttpxClientAdapter` client/transport injection, ownership, TLS, proxy,
  environment and connection-retry controls; separate `BoundedHttpClientPort` and
  `request_bounded()` preserve existing `HttpClientPort` implementations.
- Optional `pyfly[oauth2-client]` and standalone `pyfly.oauth2` code exchange,
  S256 PKCE and device authorization primitives. Device polling handles cumulative
  slow-down, timeout backoff, cancellation and monotonic expiry. No web/application
  boot, credential storage, password grant or provider-admin dependency.
- JWKS response/key/token limits, expiring snapshot cache, coordinated refresh and
  explicit JOSE type, token-use and client-ID policy options.

### Fixed

- Cached JWKS keys expire with the snapshot; removed keys cannot survive indefinitely.
  Unknown-key refreshes are throttled and coordinated. Failed refreshes preserve
  still-fresh keys but never extend their deadline. Discovery checks the exact issuer.
- Failed/cancelled startup releases partially started beans and other owned resources;
  lifecycle aliases and overlapping declarations call each hook once. Cleanup
  continues after individual failures, preserving the startup error. Native scanned
  `@service` constructor injection and port/concrete aliases have regression coverage.
- User tracing, meter and metrics beans suppress default infrastructure. Existing
  process-global providers are reused; optional context-local providers have explicit
  shutdown ownership. Pydantic introspection avoids deprecated instance field access.
- `Body[bytes]` returns original bytes, including empty and non-UTF-8 payloads.
  Stripe HMAC verification no longer decodes/re-encodes the signed body.
- Login token/userinfo failures no longer log provider bodies or transport exception text.

### Migration and limits

- Webhook sources now require an explicit validator. For deliberately unsigned,
  independently authenticated sources, register `NoOpSignatureValidator` explicitly.
  Processor input defaults to 1 MiB; this is not an HTTP ingress streaming limit.
- JWKS/discovery reject redirects, encoded responses and non-HTTPS remote endpoints
  (loopback HTTP remains available). Tokens require a nonempty `kid` and asymmetric
  configured algorithms. Optional token/client policy is not domain authorization.
- Ordinary HTTP `request()` is unchanged and remains eager. The bounded API uses
  identity encoding and disallows automatic redirects, auth challenge flows and
  client event hooks; injected transports remain responsible for their allocations
  and destination policy. No core SSRF policy is implied.
- Default OTel globals are process-owned, preserving existing instrumentation;
  `register-global=false` enables context ownership and requires explicit provider
  injection into instrumentation. Async lifecycle hooks must cooperate with cancellation;
  synchronous user hooks must not block the event loop.
- OAuth callers own callback state/issuer/replay validation and secure persistence.
  Returned ID tokens are opaque, not verified identity. See the standalone OAuth,
  security, HTTP client, context, observability and webhook guides.

## v26.09.09 (2026-09-28)

A fix found by the first application that moved to `26.09.08`. That application's integration suite
starts and stops one shared context per test module, and every module after the first failed to
start.

### Fixed

- **A restarted context no longer resolves an interface through the previous run's binding.** A restart
  dropped the registrations the last `start()` added, so that it could rebuild from the registry a cold
  start sees, but it kept the interface bindings that went with them. A configuration processed before
  the one that binds an interface could then resolve that interface through the stale binding, which
  pointed at a registration that no longer existed. The start then failed with
  `BeanCreationException: ... KeyError: <class '...'>`. For example, `CqrsAutoConfiguration` resolved
  `EventPublisher` before `EdaAutoConfiguration` had bound `InMemoryEventBus` again.
  - **Who was affected:** a process that starts one context more than once, such as a test suite whose
    modules share an application, or an embedding that restarts its context. A single start was not
    affected.
  - **The fix:** `start()` now drops the previous run's interface bindings together with its
    registrations.
  - **Regression test:** `tests/context/test_restart_cold_start.py` restarts a context three times, with
    the consumer configuration registered before the provider.

### Upgrading

- **No changes needed.** If a test suite added a workaround for this error, remove it.

---

## v26.09.08 (2026-09-28)

The data layer, rebuilt on a unit of work. An audit of the ORM and transaction layer at `26.09.07`
found fourteen defects and 179 catalog entries, 170 distinct issues once duplicates were merged, and
the worst were silent: two concurrent `@transactional` calls swapped sessions and lost a committed
write (five runs out of five on PostgreSQL), `REQUIRES_NEW` lost the outer transaction's later writes,
repositories used outside a transaction never committed and pinned their connections until the pool ran
dry, `isolation=` crashed, a caught failure of a participant committed partial work, child tasks shared
one `AsyncSession`, the framework's own stores wrote beside the business transaction instead of in it,
and MongoDB `@transactional` crashed on every call. None of this was a pooling problem: the primary
path already reused its connections (1.08 ms for a pooled unit of work against 12.16 ms for a new
connection); the defects were in how a session reached the code that used it.

Every transactional boundary is now a `UnitOfWork` bound to the running task, and every repository call
resolves it when it runs; no connection is ever held by a bean. `@transactional` has Spring's semantics
on every backend, one `DataSourceRegistry` builds and disposes every engine, the framework's stores
(event store, outbox, saga state, caches, locks, tokens, sessions) run on the application's datasources
and join the caller's unit where atomicity matters, and MongoDB runs the same model on a replica set.
The audit's proofs, ported to the new API, now hold every expected line on a SQLite file and on
PostgreSQL 17, and the fixes are pinned by tests that run on a backend matrix (a SQLite file with
foreign keys on, PostgreSQL 17, MySQL 8, MariaDB 11 and a MongoDB replica set), on SQLAlchemy 2.1 and
the 2.0 line: the fast suite went from 5,330 to 7,574 passing tests, and the integration suite from 50
to 2,564.

Many behaviors change on purpose, several of them breaking: read **Upgrading** at the end of this
section before you deploy.

### Breaking

#### Transactions and the unit of work

- **A repository call outside a transaction commits.** Through `26.09.07` such a call ran on a
  session nobody committed: the write was invisible to other connections, the connection stayed idle
  in transaction, and the row was gone once the context stopped. Now every public repository method opens a
  short unit of its own when no unit is bound for its datasource: a *read* method (`find*`, `count*`,
  `exists*`, `stream*`, `scroll*`, `get*`) a read unit, any other method a write unit that commits.
  On PostgreSQL a read unit runs on an `AUTOCOMMIT` connection, one round trip instead of three
  (measured at 0.45 ms against 0.94 ms), and it is retried once when the connection was invalidated.
  Inside a transaction, the call joins it.
- **`rollback_for` adds rules; it no longer replaces the default.** A narrowed `rollback_for` used to
  commit on every other exception. The rules now follow Spring's `RuleBasedTransactionAttribute`: any
  `Exception` rolls back, `rollback_for` and `no_rollback_for` add rules, the most specific match wins
  (by MRO distance, ties to rollback), and a `BaseException` that is not an `Exception` (cancellation,
  `KeyboardInterrupt`) always rolls back.
- **A caught failure of a participant makes the outer commit raise `UnexpectedRollbackError`.** A
  `REQUIRED` call that joins a unit and exits with an exception its rules roll back on marks the unit
  rollback-only, and so does any statement that leaves the connection's transaction inactive; catching
  the exception no longer lets the caller commit half of the work. The outermost boundary then rolls
  back and raises `UnexpectedRollbackError`. Use `Propagation.NESTED` for a best-effort step: its
  failure rolls back to its savepoint and leaves the outer unit alone.
- **`@transactional` refuses sync functions and async generators when it decorates them**
  (`TypeError`): the data layer is async end to end, and a transaction cannot span an iteration
  safely. Put `TransactionTemplate` around the loop instead.
- **A service that exposes both a `_session_factory` and a `_motor_client` must name its datasource**
  (`@transactional(datasource=...)`), or the call raises `IllegalTransactionStateError`. Through
  `26.09.07` only the relational arm ran and the MongoDB writes committed on their own. A unit on one
  datasource never satisfies a join on another: a `REQUIRED` call on datasource B inside a unit on A
  starts B's own transaction (there is no two-phase commit).
- **An injected `AsyncSession` joins the unit of work.** The transient `async_session` bean is now a
  `ScopedAsyncSession`: inside a unit for its datasource its unit-of-work API delegates to the unit's
  session, and `commit()` and `rollback()` raise `IllegalTransactionStateError` there (as Spring's
  shared `EntityManager` does); outside a unit it behaves as before. A DAO that injects `AsyncSession`
  therefore takes part in `@transactional` without changes, and must stop committing by hand inside it.
- **Repositories and commits raise the kernel's persistence exceptions.** A repository call, a
  `@transactional` commit and a `NESTED` savepoint release raise `DuplicateKeyException`,
  `DataIntegrityException` and `OptimisticLockingFailureException` (chained from the driver error)
  instead of SQLAlchemy's `IntegrityError` and `StaleDataError`, and `DataIntegrityException` and
  `ConcurrencyException` are now `ConflictException`s (HTTP 409). An HTTP 409 body names the
  constraint and never carries SQL or bound values. `except IntegrityError`, `rollback_for` and
  `@retry(exceptions=...)` that name SQLAlchemy types must name the kernel types.
- **On SQLite, a write `REQUIRES_NEW` inside another write unit is refused at once.** SQLite has one
  writer, and a write unit takes the lock at an eager `BEGIN IMMEDIATE`, so the inner unit would wait
  for a lock its own task holds. It now raises `IllegalTransactionStateError` immediately; `26.09.07`
  hung for the busy timeout and then failed with "database is locked". A read-only `REQUIRES_NEW` works,
  and an in-memory SQLite database (one shared connection) refuses any overlapping unit.
- **`read_only=True` refuses writes, and `isolation=` and `timeout=` take effect.** A read-only unit
  used to accept and commit writes; it now raises `IllegalTransactionStateError` at the flush, on every
  backend. `isolation=`, which crashed, is applied to the connection and validated per dialect (an
  unsupported level raises at `begin`). A body that runs over its `timeout=` rolls back and raises
  `TransactionTimedOutError` (also a `TimeoutError`); the deadline is the unit's, participants cannot
  extend it, and on PostgreSQL the unit also sets `SET LOCAL statement_timeout`.

#### Relational repositories and queries

- **`save()` persists or merges, and returns the managed instance.** It follows Spring's `save`: a new
  entity (a `Persistable.is_new()` hook, else a `None` version, else a `None` key) is inserted, any other
  merged, so a DTO carrying an existing id updates its row instead of failing with `IntegrityError`.
  Use the returned object. `save()` is one `INSERT` with no refresh (generated values come through
  `RETURNING`, or one targeted `SELECT` where there is none), and `save_all(n)` sends no per-entity
  `SELECT`: on PostgreSQL `save_all(100)` is one batched `INSERT` where `26.09.07` sent it plus 100
  `SELECT`s. Only the relationships the mapping loads eagerly are loaded after a save.
- **The delete family runs ORM cascades, version checks and delete listeners on every backend.**
  `delete(entity)`, `delete_by_id`, `delete_all_by_id` and `delete_all` delete entity by entity through
  the ORM and fall back to one bulk `DELETE` only when nothing needs the ORM; `delete_all_in_batch()`
  and `delete_all_by_id_in_batch()` are the explicit bulk forms. Deleting a detached entity now reads
  its row first (`SELECT` + `DELETE`: 693 µs against 544 µs on a SQLite file, 2.49 ms against 2.11 ms
  on PostgreSQL), and the cascaded relationships of the entities a unit holds are loaded once for all
  of them (six parents: 2 `SELECT` and 2 `DELETE` against 6 and 12).
- **Soft-deleted rows are invisible to every ORM `SELECT`**, on every session: relationship loads,
  joins, `session.get`, a plain `Repository` and derived queries (Hibernate `@SoftDelete` parity). Opt
  out with `execution_options(include_deleted=True)` or `with including_deleted():`. A direct
  `session.delete()` of a parent whose cascades, nullable foreign keys or many-to-many links reach
  soft-deleted rows now violates the foreign key (use `soft_delete_criteria.hard_delete(session, obj)`,
  as the repositories and the admin data API do), and `session.merge()` of a detached soft-deleted
  object must run inside `including_deleted()`. `SoftDeleteRepository` soft-deletes detached entities by
  key with one `UPDATE`, bumps the version, stamps `updated_at`/`updated_by` and never overwrites
  `deleted_at`.
- **Derived query methods are checked when the repository is built, and take their result shape from
  the return annotation.** A method is compiled only when its body is a stub by shape (a docstring,
  then nothing, `...`, `pass` or `raise NotImplementedError`): a hand-written `delete_by_*` soft delete
  used to become a physical `DELETE`. Every field must be a column, synonym, hybrid, many-to-one
  relationship or composite, and the parameters must match the name, or the start fails with
  `InvalidQueryMethodError`. `T | None` returns one entity or `None` and raises
  `IncorrectResultSizeException` for more than one row; `Page[T]`, `Slice[T]`, projections and `list[T]`
  are honored. `and` binds tighter than `or` (`find_by_a_or_b_and_c` is `a OR (b AND c)`). Derived
  queries honor soft delete, and `_containing`, `_starting_with`, `_ending_with` and
  `FilterOperator.contains` match their argument as written (`%` and `_` escaped); `_like` still takes a
  pattern.
- **`@query` returns identity-mapped entities, and a changing statement needs `@modifying`.** Entity
  results are the unit's own instances (the query must select the entity's columns), pending changes
  are flushed first, and results take their shape from the return annotation. An `UPDATE`, `DELETE` or
  `INSERT` without the new `@modifying` (which returns the row count) fails the start, and so does a
  `Pageable` or `Sort` parameter, which used to be ignored. The JPQL transpiler rewrites tokens instead
  of regexes: string literals, quoted names and comments are never rewritten, and `[name]` is a quoted
  identifier on SQL Server and SQLite only. `IN (:x)` binds any collection by its elements (typed by
  them) and any other value as a list of one, and an empty collection matches no row (`NOT IN`: every
  row) on every backend.
- **Sort and filter names are validated.** An unknown, private or `@property` name, a `$` key, or a
  relationship (except a many-to-one used as a filter) raises `InvalidPropertyError` (HTTP 400) in
  `Sort`, `find_all(**filters)`, `FilterOperator`, `FilterUtils` and query-by-example; `__sortable__`
  and `__filterable__` are allow-lists checked when the repository is built. `Specification` `|` and
  `~` compose by what each operand matches (a joining operand becomes a correlated `EXISTS`) instead of
  rebuilding the whole `WHERE`.
- **A relational repository whose derived or `@query` stubs no post-processor compiled fails the start**
  (`RepositoryWiringCheck`), where it used to answer `None` from every such method; with
  `pyfly.data.relational.enabled` the auto-configuration compiles them.
- **Private helpers:** `Repository._pk_column` is removed (use `_pk_attributes`), and
  `_apply_orders` needs the call's session. A scalar id for a composite key raises `TypeError`.

#### Schema, datasources and configuration

- **`pyfly.data.relational.ddl-auto` defaults to `create` only for an embedded database.** Unset, it
  is `create` on SQLite (or with no URL in the `dev` profile) and `none` on a database server, and
  `none` whenever `pyfly.data.relational.migrations.enabled` is on; `create` or `create-drop` beside
  startup migrations fails the start. `update` and any unknown value, which used to become `create`
  silently, fail the start naming the key; `validate` is new; `false`, `off` and `no` mean `none`.
- **A relational application without `pyfly.data.relational.url` fails at startup.** Only the `dev`
  profile falls back to `sqlite+aiosqlite:///./app.db`, with a warning. `pyfly.data.url`, `pool-size`
  and `echo` are deprecated aliases of the `pyfly.data.relational.*` keys, and `echo: "false"` from an
  environment variable no longer turns SQL echo on.
- **The per-module URL keys are aliases resolved through the registry.** The event store, snapshots,
  projection checkpoints, saga persistence, SQL cache, scheduler lock, OAuth2 token store, session
  stores and outbox each take `<prefix>.datasource` (a registry name) or `<prefix>.url`: no key is the
  primary, a URL of a registered datasource reuses its engine, and another URL registers a named
  datasource with the same pool settings. A store with neither key and no primary fails at startup
  instead of opening `./app.db` (or, for the cache, `localhost:5432/cache`) on its own. The audit's
  engine census went from six or seven engines (one of them disposed) to three, all disposed.
- **Framework tables are created only when `ddl-auto` creates, and checked otherwise.** The
  framework's `pyfly_*` tables are portable SQLAlchemy Core tables on
  `pyfly.data.relational.framework_schema.framework_metadata`. Under `create` or `create-drop` a store
  creates what is missing (indexes included, `CONCURRENTLY` on PostgreSQL); under `none` or `validate`
  it fails fast with `FrameworkSchemaError` (`framework_schema.creates_tables(ddl_auto)` is true for
  `create` and `create-drop` only). Key columns compare exactly on MySQL and MariaDB (a binary
  `utf8mb4` collation), so keys, lease names and usernames that differ only by case or accents are
  distinct there too.
- **`pyfly db init` writes an `env.py` that imports your models and the framework tables.** Its
  autogenerate used to see no model and drop every table; an autogenerate that would still do that is
  refused. Regenerate an `env.py` made before `26.09.08`. Startup migrations run before the schema
  strategy and every other lifecycle bean, serialized across instances (a PostgreSQL advisory lock,
  MySQL/MariaDB `GET_LOCK`, a lease elsewhere).
- **`BaseEntity` and `SoftDeleteMixin` timestamps are `UtcDateTime`**: aware UTC with microseconds on
  every backend (`DATETIME(6)` on MySQL/MariaDB, `TIMESTAMPTZ` on PostgreSQL for new tables), and a
  naive value is taken as UTC. See Upgrading for existing columns.
- **The data beans back off for an application's singleton only, and a singleton `AsyncEngine` or
  `async_sessionmaker` bean is the primary of every unit of work.** A request- or refresh-scoped engine,
  session factory or MongoDB client is a second bean, and injection by type gets the `@primary`
  auto-configured one. Declare a second database under `pyfly.data.relational.datasources.<name>`,
  never as an engine bean: a singleton `AsyncEngine` beside a configured URL splits the primary (the
  framework stores keep the registry's) and logs `relational_engine_not_in_registry`.

#### Dependency injection and lifecycle

- **`ApplicationContext.stop()` runs in phases, and the datasources close last.** `ContextClosedEvent`;
  drain (tasks, the `TaskScheduler`, `CONSUMER_PHASE` lifecycle beans); `@pre_destroy` in reverse
  dependency order; scoped instances; the other lifecycle beans; singleton destroy methods;
  `ResourceRegistry.dispose_all()`. Through `26.09.07` the adapters stopped first and the primary engine
  was disposed before every `@pre_destroy`. After stop the container builds no bean
  (`BeanCreationNotAllowedError`), an engine of a closed registry refuses to open a new pool, and a
  restart is a cold start. `DataSourceRegistry.close()` is bounded (5 s) and closes idle connections of
  a silent database.
- **Post-processors and `@post_construct` run on every scope, and non-singleton `@bean` methods are not
  called at startup.** A transient, request, session or refresh-scoped instance goes through the same
  pipeline as a singleton. A non-singleton `@bean` is registered under its declared return class (a
  parametrized hint registers its origin class) and is resolvable by that class, not by the concrete
  class it returns. A post-processor may declare `singletons_only = True`; the datasource SPI registrar
  does, so a scoped `AfterBeginCustomizer` or `DataSourceCredentialsProvider` is ignored with a
  `datasource_spi_bean_not_singleton` warning.
- **Smaller DI changes:** an ambiguous `@bean` parameter raises `NoUniqueBeanError`;
  `Provider[T]` resolves a parametrized `T`; `@scoped_proxy` on a singleton or transient bean raises
  `TypeError`; `POST /actuator/refresh` keys are `__pyfly_bean_<module>.<class>[#name]`; the repository
  post-processors run before AOP, so an aspect wraps derived and `@query` methods.

#### MongoDB

- **Failed saves and rolled-back units give documents back their stored id and revision.** The
  repository makes ids and revisions on the client, and a call that fails, or a transaction that rolls
  back, restores the id, revision and saved state of the documents it wrote (before the application's
  after-rollback callbacks), so the same objects can be saved again after a `ConcurrencyException` or a
  fixed `DuplicateKeyException`. Spring Data never restores an entity; PyFly deliberately does. A write
  whose write concern alone failed stays stored, and an unknown commit outcome leaves the documents as
  the saves left them.
- **The repository no longer calls Beanie's `Document.insert` or `Document.save`.** New documents go
  out with `insert_one`/`InsertOne` and stored ones through `Document.update`/`UpdateOne`, and the
  repository runs the event actions and state management itself, outside the unit's operation guard,
  so an action may call a repository. Move logic in an `insert`/`save` override into
  `@before_event`/`@after_event` actions.
- **The client is built with `tz_aware=True`.** Every `datetime` read back is aware UTC, and comparing
  one with a naive value raises `TypeError`. `pyfly.data.document.tz-aware: false` restores naive values.
- **`MongoFilterOperator.like` is SQL `LIKE`, anchored and case-sensitive.** It used to ignore case;
  pass `ignore_case=True`. Derived `_like` is anchored and `_containing` case-sensitive.
- **In a MongoDB-only application the document datasource is the default transaction manager**
  (`pyfly.data.document.transaction.default`), so a message listener delivery opens a MongoDB unit. On a
  standalone server every delivery then raises `IllegalTransactionStateError` until
  `pyfly.messaging.listener.transactional` (`pyfly.eda.listener.transactional`) is `false`.
- **A document class declaring `id: str` is stored with a string `_id`.** Earlier releases stored an
  `ObjectId` the driver made; declare `id: PydanticObjectId | None = None` to keep `ObjectId`s.
- **Only PyMongo's `AsyncMongoClient` is accepted.** The transaction manager refuses a Motor or mongomock
  client with `TypeError`, a `_motor_client` that is not an `AsyncMongoClient` raises
  `IllegalTransactionStateError`, and the legacy runner is gone. `@transactional` on a standalone server
  raises `IllegalTransactionStateError` (transactions need a replica set), `NESTED` raises
  `NestedTransactionNotSupportedError`, and only `Isolation.DEFAULT` is accepted.

#### Event sourcing

- **A `26.09.07` event table is refused at start until it is migrated.** `SqlAlchemyEventStore` gives
  every event a global position (`pyfly_event_store` gains columns, `pyfly_event_store_head` is new);
  the eventsourcing guide gives the SQL, and the set-based statement that numbers a large table before
  the first start. `SqlAlchemyEventStore.DDL` and `SqlAlchemySnapshotStore.DDL` are removed.
- **The stores join the caller's unit of work.** Appends, reads and snapshots run in the unit bound for
  their datasource, so an aggregate's events and snapshot commit or roll back with the business
  transaction (an append is one `INSERT`); outside one, each call is a short transaction of its own.
  `ConcurrencyError` is now the kernel's `OptimisticLockingFailureException`, and
  `stream_all(after_event_id=...)` raises `ValueError` for an id that is not on the stream (it used to
  return nothing, forever).
- **`eventsourcing.TransactionalOutbox` needs a data layer.** It was a dictionary in the process; it is
  now table-backed: an event enqueued by a unit that rolls back is never published, a restart keeps what
  is pending, and a delivered event leaves the table. An application without a data layer gets
  `IllegalTransactionStateError` from `start()`.

#### Outbox, events and messaging

- **The database event bus runs on the `pyfly_outbox_*` framework tables.** `pyfly_eda_outbox` and
  `pyfly_eda_offsets` are no longer read (the serving role needs `DELETE` on the new tables), a publish
  after `stop()` writes durably instead of raising, and the relay registers consumer groups in units of
  its own.
- **The `DomainEventPublisher` is on by default and drains an aggregate's pending events as its unit
  commits.** An application that collected `pending_events()` (or called `clear_events()`) after the
  unit and published them by hand finds the buffer empty: set `pyfly.eda.domain-events.destination`, or
  `pyfly.eda.domain-events.enabled: false` to keep publishing by hand. CQRS and domain-event payloads are
  JSON (ISO-8601 instants), and `@app_event_listener` takes a transaction phase.
- **Kafka and RabbitMQ listeners run each delivery in a unit with the listener's own `@transactional`
  settings, and acknowledge it after that unit commits.** A SERIALIZABLE listener runs at SERIALIZABLE,
  a timeout rolls the delivery back and retries it, and a read-only listener cannot write;
  `REQUIRES_NEW`, `NESTED`, `SUPPORTS`, `NOT_SUPPORTED`, `NEVER` and `@retry` listeners run as declared
  with no unit of the container's, and listeners that cannot share one unit each run on their own
  (`listener_units_differ`). A `@transactional` service a listener calls joins the delivery's unit, so
  its failure rolls the delivery back even when the listener catches it (`UnexpectedRollbackError`), and
  transient failures use the same `retry.max-attempts` as any other: with the defaults an outage longer
  than about 15 s dead-letters what is consumed during it.
- **The EDA Kafka and RabbitMQ buses consume only once an `@event_listener` has subscribed**, so a
  backlog is no longer acknowledged before the application's listeners are wired.

#### Caching and CQRS

- **The query cache fails closed.** A cacheable query is cached only when the cache can see who calls
  it: `USER` scope needs a user (`ExecutionContext.user_id` or the authenticated `RequestContext`
  principal), `TENANT` a tenant or organization, or else a user. Anonymous callers, consumers,
  background jobs and a tenant kept in a `ContextVar` are no longer served one shared entry; a
  `query_cache_skipped` warning names the handler once. `X-Tenant-Id` only narrows a key and never
  identifies a caller. Declare `@cacheable(scope=QueryCacheScope.GLOBAL)` for data that is the same for
  everyone. Keys are a full SHA-256 digest (they were truncated to 64 bits), so existing entries miss
  once.
- **Cache writes made in a unit of work wait for its commit.** The cache decorators and the CQRS query
  cache go through the new `TransactionAwareCache` (Spring's `TransactionAwareCacheDecorator`): in a
  unit, `put`, `evict`, `evict_by_prefix` and `clear` run once it has committed and are dropped when it
  rolls back, so no request is served a value that never committed. Reads, `put_if_absent` and the
  explicitly immediate operations run inside `pyfly.data.transaction.outside_transaction()`: the
  caller's rollback does not undo them, and they never wait for a business unit's row locks.
- **Cache entries live under a namespace.** The Redis and SQL caches keep their entries under
  `pyfly:cache:`, and the orchestration state of `CachePersistenceProvider` and the HTTP idempotency
  records moved to dedicated caches (`orchestration`, `idempotency`): what an earlier release wrote is not
  read.

#### Scheduling, orchestration and shell

- **`@async_method` returns the `asyncio.Task` running the method at once**, detached from the caller's
  transaction (Spring `@Async`): await the task for the result (`await (await svc.m())`). Uncaught
  exceptions go to the `AsyncUncaughtExceptionHandler` bean.
- **`@scheduled` `fixed_rate` and `cron` jobs no longer overlap themselves** (`@scheduled(concurrent=N)`
  opts in); `cron` computes its next fire time after the run ends, and an async run with `lock=...` is
  cancelled at `lock_ttl`.
- **Saga and workflow steps run detached and no longer join the caller's unit.** A step that committed
  and then failed, timed out or was cancelled (`track_commits()`) is compensated and never retried,
  running saga siblings are awaited rather than cancelled, and a caller's cancellation is re-raised
  after the compensation or the TCC CANCEL phase ran to completion. TCC participants still run in the
  caller's task and join its unit. On a SQLite file a saga cannot run inside a write `@transactional`
  ("database is locked"); start it outside. An `ASYNC` workflow started inside a unit starts once that
  unit commits, and never when it rolls back.
- **Shell commands run on the application's event loop**; `ClickShellAdapter.invoke()` raises
  `RuntimeError` for an async command while a loop runs (use `ainvoke()` or `run()`), and a command that
  exits on purpose returns its own exit code.

#### Sessions and security

- **`PostgresTokenStore` and `RedisTokenStore` implement the new `AtomicTokenStore`** and drop the
  key-value `store`/`find`/`revoke` methods. The SQL store moves to `pyfly_oauth2_grants` and
  `pyfly_oauth2_token_families` and does not read `pyfly_oauth2_tokens`; the Redis store does not read
  its earlier key layout. Refresh tokens issued before the upgrade must be obtained again. The SQL token
  store never joins a caller's unit, so a grant is not undone by the caller's rollback.
- **The SQL session registry uses `pyfly_session_registrations` and `pyfly_session_principals`** and
  does not read `pyfly_session_registry`. An unknown `pyfly.session.store` or
  `pyfly.session.concurrency.registry` value raises `ValueError` instead of becoming `memory`.

#### Testing

- **A bare `@DataTest` runs every test of the class in a data slice whose units roll back** (a SQLite
  file per test by default, with `create_all`); through `26.09.07` it only marked the class. Override
  the `pyfly_data_config` fixture for another database. Detached work (saga steps, `@async_method`) is
  refused in such a test; TCC participants join the test's unit and roll back with it.
- **`pyfly_config_for()` maps MySQL testcontainers to `mysql+asyncmy://`** (aiomysql only when asyncmy is
  not installed) and MariaDB images to `mariadb+asyncmy://`.

### Changed

- **Pool pre-ping stays off by default, and connections are recycled after 1800 s.** Pre-ping costs
  about 0.675 ms per checkout, nearly doubling a single-read unit of work; instead SQLAlchemy invalidates
  a connection on a disconnect and a read unit retries once. `pool.recycle`, `connect-args` pass-through
  and a default PostgreSQL `application_name` are new settings, and every engine gets the pool settings.
- **SQLite runs with foreign keys on, WAL, `synchronous=NORMAL` and `busy_timeout=5000` on file
  databases**, and PyFly emits `BEGIN` itself (`BEGIN IMMEDIATE` for a write unit), so reads on a file
  database run in a real transaction and isolation is real; all of it is configurable under
  `pyfly.data.relational.sqlite.*`.
- **The db health indicator is readiness-only and answers within `pyfly.data.relational.health.timeout`
  (2 s).** An exhausted pool reports `UNKNOWN`, every datasource of the registry is checked, and a late
  check has its connection's socket closed, so one black-holed pooled connection costs one `DOWN` probe
  instead of about 15 minutes. A check on an in-memory SQLite connection is never cancelled (that used to
  drop the database), and each probe request runs the indicators once.
- **`exists_by_id` is `SELECT 1 ... LIMIT 1`** (or the unit's identity map), derived `exists_by_*` probes
  one row, derived statements are built once per shape, and long id lists are chunked per dialect and
  padded (one `= ANY(:array)` statement on PostgreSQL). Pages always end with a primary-key tie-break and
  `find_all(Pageable)` skips the `COUNT` when the page proves the total; `stream_all` fetches in batches.
- **Entities returned outside a transaction are never expired**, whatever `expire_on_commit` the session
  factory sets, and a write auto unit counts as the call's transaction (a `@transactional` boundary inside
  a repository write method joins it).
- **The event store numbers events with a global position.** The default `head-row` strategy works on
  every backend and numbers committed events as readers page (a backlog is sorted once per 100,000 events
  and numbered in rounds of 1,000); `xid8` is an opt-in on PostgreSQL 13+
  (`pyfly.eventsourcing.store.position-strategy`), and the table records its strategy.
- **The saga and TCC engines and `SagaRecoveryService` persist through the configured provider**
  (`pyfly.transactional.persistence.provider`, the `transactional_persistence_port` bean) instead of
  always in memory; with `sqlalchemy`, a saga's record commits or rolls back with the caller's unit.
- **The scheduler lock `provider=database` (and `postgres`) is the portable lease table `LeaseLock`**: it
  honors `lock_ttl`, holds no connection while the job runs, and takes a lease in one statement on
  PostgreSQL and SQLite. PostgreSQL advisory locks are an opt-in
  (`pyfly.scheduling.lock.postgres.advisory=true`), and a tick whose lock ended no longer releases the
  lock the next tick took.
- **The session cap is atomic, and only live sessions count.** Concurrent logins never exceed
  `max-sessions` (SQL registry, one Redis Lua script, the in-memory registry), and on MariaDB a capped
  login that meets a concurrent change reruns its unit up to three times.
- **The PyFly pytest plugin loads `pyfly.testing` lazily**, which saves about 0.15 s per pytest start.
- **Auditing rewrites `updated_by` on every change** (`NULL` without a principal), runs its hooks once per
  process, and a change to a child collection no longer bumps its versioned parent.
- **Framework schedulers and pollers declare `CONSUMER_PHASE`** (`OrchestrationScheduler`,
  `RecoveryService`, `TransactionalOutbox`, `ProjectionRunner` among them): they start last and stop
  before any `@pre_destroy`.
- **SQLAlchemy 2.1 is supported, and 2.0.50 is the floor.** The lock holds 2.1.1, the `data-relational`
  extra requires `sqlalchemy>=2.0.50` with no upper bound (2.0.49 broke MySQL/MariaDB pre-ping when
  PyMySQL 1.2 was installed), and every 2.0/2.1 difference lives in
  `pyfly.data.relational.sqlalchemy.compat`. CI runs the fast suite and `mypy` on the 2.0 line on every
  push (`test-sqlalchemy-2-0`) and its PostgreSQL lane nightly.
- **The PR gate runs the MongoDB unit tests**, which no longer need a server; the replica-set tests run in
  the integration gate. `mongomock-motor`, `motor` and `pytz` are gone from the development dependencies.

### Added

- **`pyfly.data.transaction`: one unit of work for every backend.** `@transactional` (bare or
  parametrized, on a method or a class) with all seven propagations, `NESTED` savepoints, isolation
  validated per dialect, read-only, timeouts, rollback rules and `datasource=`/`manager=`;
  `TransactionTemplate` (`async with template.transaction(...)`); synchronizations
  (`register_synchronization`, `after_commit`, `TransactionPhase`); `detached()` and
  `outside_transaction()` for work that must not join its caller's unit; `infrastructure_unit()` for
  framework adapters; `track_commits()` (whether a block committed anything: a write that commits as it
  runs and fails after it ran reports `UNKNOWN`, since it may have committed, whether a single-statement
  write on an autocommit connection or a MongoDB repository write without a transaction) and `untracked()` (the framework's idempotent bookkeeping, which no tracker counts); the
  `UnitOfWork` attributes `autocommit` and `operations`; the `TransactionManager` SPI
  (`SessionPort` is its deprecated alias), `TransactionManagerRegistry` (`set_default`), and the errors
  `UnexpectedRollbackError`, `IllegalTransactionStateError`, `TransactionTimedOutError`,
  `NestedTransactionNotSupportedError` and `CommitOutcomeUnknownError` (a commit interrupted in flight,
  never retried). Commits, rollbacks and closes run shielded, so a cancelled request never returns a
  poisoned connection to the pool. A manager may inject its resource into a `session` parameter
  (`resource_parameter`), and `SessionProvider` gives custom data access the current unit's session.
- **`DataSourceRegistry`**: the primary, a read replica, named datasources
  (`pyfly.data.relational.datasources.<name>`, placeholders and environment overrides resolved) and the
  framework stores' datasources, built by one factory and disposed exactly once. A new read-only unit
  runs on the replica (`@transactional(read_only=True)`). The after-begin customizer SPI
  (`AfterBeginCustomizer`, for a tenant GUC or a statement timeout), credential rotation without a restart
  (`DataSourceCredentialsProvider`), per-datasource pool metrics (`pyfly_db_pool_*`), and
  `close_connections_on_return(engine)`.
- **Repository APIs:** `find_slice`/`find_slice_by_spec` (`Slice`, no `COUNT`), keyset `scroll`
  (`Window`, `KeysetPosition`), fetch plans (`load=`, `__load__`), pessimistic locks
  (`find_by_id(id, lock=LockMode.PESSIMISTIC_WRITE)`), `Order.nulls_first()`/`nulls_last()`/
  `ignoring_case()`, composite keys in every id method, `stream_all(chunk_size=)`, `@modifying` (with
  `flush_automatically` and `clear_automatically`), and `InvalidQueryMethodError` and
  `IncorrectResultSizeException` exported from `pyfly.data`.
- **Entities:** the `UtcDateTime` column type, a naming convention for unnamed constraints on `Base`
  (opt-in for Alembic operations, `rename_constraints_to_convention` for existing databases), and
  auditing ports (`AuditorAware`, `DateTimeProvider`, `pyfly.data.auditing.enabled`, `run_as(...)` as a
  block or decorator, `SecurityContextHolder`); session-login and switch-user principals are audited.
- **MongoDB on the unit of work:** `MongoTransactionManager` (every propagation but `NESTED`, a clear
  error on a standalone server), repositories that pass the unit's session on every call, discovery of
  every Beanie document including `Link` targets, `DocumentProperties.client_options()`,
  `MongoHealthIndicator`, `MongoMetrics`, `AggregateDocument` domain events published when a document
  unit commits, and `BaseDocument` audit fields kept current. A write concern failure at commit raises
  `CommitOutcomeUnknownError`. `mongo_transactional` and `run_mongo_transaction` are deprecated. A unit's
  transaction reads from the primary (`read_preference=ReadPreference.PRIMARY`), since MongoDB refuses any other
  read preference in a transaction: a client configured with `readPreference=secondaryPreferred` (the URI,
  `pyfly.data.document.options`, an `AsyncMongoClient` bean) reads in its units and keeps its preference outside
  them.
- **MongoDB commit tracking.** A repository write that runs without a transaction and fails after its command
  ran completes as `UNKNOWN`. This covers `save`, `delete`, `delete_by_id`, the bulk and derived deletes, a
  `@query` pipeline with `$out`/`$merge`, and every write on a standalone server. Failures include an
  after-insert/after-save event action, a `WriteConcernError`, a standalone ordered `save_all` stopped at a
  failing document, and a lost connection. `track_commits()` counts such a write as work that may have
  committed, so a saga, TCC or workflow step is compensated instead of retried into a second write. A command
  the server rejected (duplicate key) counts as `UNKNOWN` too, as on a PostgreSQL autocommit connection. A custom
  repository method that takes `self._session` counts as having run an operation. Transactional units
  (`save_all` on a replica set, `@transactional`) roll back and restore the documents.
- **The transactional outbox as a layer of its own.** `pyfly.eda.ports.outbox.OutboxStore` (append in the
  caller's unit, claim, settle, retention), `SqlOutboxStore` on the framework tables (`Outbox` stays an
  alias), and `TransactionalEventPublisher` with `OutboxForwarder`: with `pyfly.eda.outbox.enabled` (off by
  default; the `database` and `postgres` event buses are the outbox already), any
  `EventPublisher` transport (Kafka, RabbitMQ, Redis Streams, in-process) becomes transactional, each
  publish appended in the caller's unit and forwarded after the commit at least once, with the event id
  in `x-pyfly-event-id`, retries and dead letters (`pyfly.eda.outbox.forward.*`), on the SQL store or the
  MongoDB one (`pyfly.eda.outbox.store`, below).
  `DatabaseEventBus(store=...)` and `TransactionalOutbox(store=...)` run on any store and stop the store
  they were given when they stop, and `DatabaseEventBus.outbox` and `TransactionalOutbox.outbox` are typed
  `OutboxStore` (`DatabaseEventBus.sql_store` gives the SQL store). A bus given a store of its own opens
  its PostgreSQL `LISTEN` connection only when that store notifies the bus's channel, and polls otherwise.
  `OutboxRelay.alive`, and a bus health of `DOWN` when the relay task ended. The outbox stores the
  payload as JSON, so an in-process listener behind it receives a `datetime`, `Decimal` or `UUID` value
  as a string.
- **The transactional outbox on MongoDB.** `pyfly.eda.adapters.mongo_outbox.MongoOutboxStore` (with
  `MongoOutboxCollections`, `DEFAULT_PREFIX`, `DEFAULT_DATABASE`) is the `OutboxStore` port on MongoDB. The outbox
  lives in five collections of the document database: `pyfly_outbox_events`, `pyfly_outbox_deliveries`,
  `pyfly_outbox_consumers`, `pyfly_outbox_dead_letters` and `pyfly_outbox_counters`. `start()` creates their
  indexes (idempotent), or with `create_indexes=False` only checks them. It has the `SqlOutboxStore`'s
  guarantees, and the same outbox store contract suite runs on both. Claims are by state with a lease and a claim
  token, every later write on a claim is fenced by that token, and retention and dead letters work alike.
  - Each append writes one event and its deliveries in one multi-document transaction. That is the transaction
    of the caller's `@transactional` unit of the document datasource, which the event then commits or rolls back
    with. Outside a unit, or in a unit that runs no transaction, it is a short transaction of the store's own.
    The atomicity is per event. Outside `@transactional`, the events of one `MongoRepository.save` are appended
    one by one, each in its own transaction: if a later one fails, the earlier ones stand and are delivered, and
    the save raises with its document stored. Use `@transactional` when an aggregate's events must commit
    together.
  - Outbox ids are integers taken from a counter document with one atomic `findAndModify` (`$inc`) outside the
    unit's transaction. A rolled-back unit leaves a gap, and a late commit leaves a lower id behind higher ones,
    as with a SQL identity column. Delivery order per group follows the outbox id.
  - It needs a replica set (a single-node one is enough). `start()` refuses a standalone server with
    `IllegalTransactionStateError`, so the publisher and the application fail to start.
  - `stop()` releases nothing. The store never owns or closes its client (`DocumentBindings` or the caller
    does), so the database bus, the transactional publisher and the event-sourcing outbox may share one store
    and each stop it.
- **`pyfly.eda.outbox.store` picks the outbox store** of the transactional publisher (`pyfly.eda.outbox.enabled`
  with a Kafka, RabbitMQ, Redis or in-process transport) and of the database bus: `sql`, `mongo`, or `auto`, the
  default. `mongo` builds a `MongoOutboxStore` on `pyfly.data.document.datasource` and
  `pyfly.data.document.database`; index creation follows `pyfly.eda.outbox.auto-create-tables`. `auto` picks
  `mongo` exactly when the document datasource is the default of `@transactional` (the document data layer on and
  the relational one off, unless `pyfly.data.document.transaction.default` says otherwise) and no
  `pyfly.eda.outbox.datasource`/`url` is set. That is the rule the document auto-configuration makes its
  datasource the default by, read from the configuration alone, so the outbox and a plain `@transactional` never
  land on two databases, whatever the `DataSourceRegistry` holds (the `dev` profile's SQLite fallback, a URL
  another store registered, a `pyfly.data.relational.url` without the relational layer) and whatever order the
  beans are built in. The store chosen is logged at INFO (`eda_outbox_store`). In an application with both data
  layers `auto` keeps the SQL store, and a publish inside a document unit is then appended in a short SQL unit
  that commits at once (a dual write); set `store: mongo` to have events commit with the document units.
  Combinations that cannot work fail with an error that names the fix:
  - `provider=postgres` with `outbox.store=mongo` raises a `ValueError` pointing to `provider=database`, or to a
    broker with `outbox.enabled`;
  - `store=mongo` with `pyfly.eda.outbox.datasource` or `pyfly.eda.outbox.url` raises a `ValueError` naming the
    conflict;
  - `store=mongo` without the document data layer raises a `ValueError` naming the missing setting, and without
    pymongo installed a `ValueError` naming the `data-document` extra;
  - the database bus with `outbox.notify=true` on the Mongo store fails at start, because the wake-ups are
    PostgreSQL's.
- **Domain events raised while a unit's events go out.** An event raised by a `BEFORE_COMMIT` listener (or by any
  before-commit synchronization that runs after the events go out) is published in the same unit, before it
  commits. Each synchronization's before-commit part runs once, in registration order, including one an earlier
  synchronization registered as the unit began committing. Listeners or synchronizations that keep raising events
  or registering new synchronizations roll the unit back with a `RuntimeError` after `MAX_PUBLICATION_ROUNDS` (16)
  rounds. New API: `UnitOfWork.claim_before_commit()` and `pyfly.data.transaction.template.run_before_commit()`.
- **Event sourcing:** `stream_all(after_position=, limit=)`, `last_position()`,
  `StoredEventEnvelope.global_position`, and a `ProjectionRunner` with durable checkpoints
  (`CheckpointStore`, the `projection_checkpoint_store` bean), a lease so one replica is active,
  `batch_size`, `start_from` and `lease_ttl_s`.
- **Security and sessions:** the `AtomicTokenStore` port (`GrantOutcome`, `TokenRecord`,
  `KeyValueTokenStore` for a custom key-value store), a SQL session store (`pyfly.session.store=postgres`,
  `pyfly_sessions`) on any SQL backend, `AtomicSessionRegistry.register_limited`, and
  `ConditionalSessionStore` (`replace`, `rename`), which keeps a revoked session from being written back.
- **Portable framework SQL:** `pyfly.data.relational.upsert` (`upsert`, `insert_if_absent`, `take_over`)
  runs the saga store, SQL cache, lease lock and `SqlUserDetailsService` on PostgreSQL, SQLite, MySQL and
  MariaDB; `KeyString` and `UtcTimestamp` column types.
- **Dependency injection:** `@conditional_on_missing_bean(..., singletons_only=True)`,
  `@refresh_scope(proxy=True)` and `@scoped_proxy`, `@bean(destroy_method=...)` with inferred
  `dispose()`/`aclose()`/`close()` for scoped beans, and `BeanCreationNotAllowedError`.
- **Scheduling and messaging:** `@scheduled(concurrent=N)`, the `AsyncUncaughtExceptionHandler` bean, a
  listener container shared by the Kafka and RabbitMQ adapters and buses (back-off policies, poison
  messages, dead letters, `pyfly.messaging.kafka.max-poll-records`), and
  `bus.dead_letter_store_failures`.
- **Testing:** `StatementCounter` and `RecordedStatement` (`pyfly.testing`) count the SQL statements an
  engine sends; `data_slice(..., rollback=True)` and `RollbackTransaction` roll back every unit of work of a
  test; `mariadb_container()` and `mongodb_replica_set_container()` (a single-node `rs0` replica set that
  runs transactions).
- **The `mysql` extra** (`asyncmy>=0.2.11`) for `mysql+asyncmy://` and `mariadb+asyncmy://`, included in
  `full`.
- **`benchmarks/data/`**, a data-layer benchmark harness (unit-of-work overhead, statements per repository
  method, pool reuse) on four backends, with its baseline in `BASELINE.md`.

### Fixed

- **An aggregate's events stay in sequence order on the global stream when a clock steps back.**
  `26.09.07` streamed events in the order of `occurred_at`, the clock of each writing process, and the
  first cut of the global positions followed `recorded_at`, stamped row by row by the database: either
  way an NTP step or a VM time sync during or between appends put an aggregate's later events before its
  earlier ones, for good, and a projection saw a deposit before the account was opened (the MariaDB lane
  failed once this way). Events are now placed at the running maximum of their aggregate's record times:
  where no clock went back the order is unchanged, rows an earlier release wrote keep their aggregate's
  order, and the documented upgrade SQL does the same. Steady-state reads stay on the position index
  (+0.3 ms); numbering a million-event backlog went from 23 to 28 s on PostgreSQL, 25 to 30 s on MySQL and
  24 to 39 s on MariaDB.
- **A saga composition compensates its sagas on its own, also when cancelled.** Compensations run
  detached and shielded, so a caller's `@transactional` that rolls back keeps them; compensated sagas are
  persisted as failed with their steps compensated; every completed saga of a failed layer is compensated
  and each composed saga has its own correlation id (they overwrote one state row); a saga that ends
  cancelled on its own fails the composition.
- **A failed `ApplicationContext.start()` stops the lifecycle beans it had started**, highest phase first and in
  reverse start order within a phase, as `stop()` does and as Spring does when a refresh fails, then raises its
  failure; a bean that fails to stop is logged and does not replace it. Through `26.09.07` they kept running
  until the caller called `stop()`, which still releases the rest of the failed run.
- **A handler's own `CancelledError` is a failed delivery** (retried, then dead-lettered) in the listener
  container; it no longer ends the Kafka consume loop or requeues the RabbitMQ message at once.
- **OAuth2 grants are atomic on every token store**: refresh tokens, authorization codes and pushed
  request URIs are single use across replicas, a family revocation is final, and a replay revokes the
  family; a transient failure no longer turns the client's retry into a false theft signal.
- **`VersionedMixin` keeps optimistic locking when the entity or a base declares `__mapper_args__`**
  (the version column was silently dropped).
- **On SQL Server, `BaseEntity` user columns are `NVARCHAR`** and the random UUID key is non-clustered.
- **The SQL saga persistence and the SQL cache bind UTC instants**: `find_stale()` and `cleanup()` no
  longer fail on PostgreSQL, the provider uses its configured table name, and `put_if_absent` takes over
  an expired key.
- **SQLite batch migrations refuse a rebuild that would silently drop an unnamed `CHECK` constraint.**
- **A `KafkaEventBus` whose start cannot reach the broker closes its producer**, and a publish from a
  `@pre_destroy` after a bus stopped no longer leaves a producer or AMQP connection open.
- **A failing dead-letter store no longer re-runs handlers** or floods the dead-letter topic or queue.
- **A query handler that subclasses a concrete handler is registrable** (it failed with "query type
  unresolvable"), and a `PagedHandler[Q, T]` reports `Page[T]`, so its cache hits are no longer dropped
  (`resolve_type_arguments`).
- **`SwitchUserFilter` and the session security filter set `RequestContext.security_context`**, so method
  security and the query cache see the impersonated or session principal.
- **The Lumen sample keeps `balance >= 0` under concurrency.** Two withdrawals of 60 from a wallet holding
  100 both succeeded on PostgreSQL, and two concurrent transfers both completed on SQLite and PostgreSQL.
  The deposit and withdrawal handlers now read the wallet with a pessimistic lock, and the transfer saga
  changes balances with one guarded `UPDATE`; `tests/test_concurrent_balance_changes.py` races them on a
  SQLite file and on PostgreSQL. The docs describe the three concurrency-control options (a guarded
  atomic update, a pessimistic lock, `VersionedMixin`) and route read-replica work through
  `@transactional(read_only=True)`; the `RoutingSessionFactory` example no longer leaks sessions.

### Upgrading

- **`ddl-auto`.** On a database server the schema is no longer created for you. Run migrations
  (`pyfly.data.relational.migrations.enabled: true`, with `validate` if you want the models compared with
  the schema), or set `pyfly.data.relational.ddl-auto: create` explicitly where that is what you want. Replace
  `update`, which `26.09.07` silently ran as `create`, with migrations; a typo now fails the start.
- **`save()`.** Use the instance `save()` returns. A detached object or a DTO with an existing id is now
  merged into its row instead of raising `IntegrityError`; if you relied on that error to detect
  duplicates, check first or catch `DuplicateKeyException` on a new entity.
- **Deletes.** Repository deletes now run cascades, version checks and delete listeners, and deleting a
  detached entity reads it first. Use `delete_all_in_batch()`/`delete_all_by_id_in_batch()` where you
  want one bulk `DELETE`. A `session.delete()` of a parent with soft-deleted dependents must go through
  `hard_delete(session, obj)` or `passive_deletes=True` with `ON DELETE CASCADE`.
- **`UtcDateTime`.** New tables get `TIMESTAMPTZ` on PostgreSQL and `DATETIME(6)` on MySQL/MariaDB. On
  MySQL/MariaDB migrate existing `DATETIME` columns of `BaseEntity`/`SoftDeleteMixin` to `DATETIME(6)`; on
  PostgreSQL a `timestamp without time zone` column reads back as UTC but should be migrated to
  `timestamptz`. Compare these values with aware datetimes.
- **Naming convention.** `Base` names the constraints your models leave unnamed (`uq_<table>_<column>`,
  `fk_...`, `ck_...`, `pk_<table>`), and autogenerate spells those names out, while a database created
  before `26.09.08` keeps the names its backend chose. Adopt the convention once, with a revision that calls
  `rename_constraints_to_convention(op, Base.metadata)`; call `apply_convention_to_operations` in `env.py`
  only for a history whose every revision was first applied under the convention.
- **`pyfly db init`.** Regenerate an `env.py` created before `26.09.08`: its `target_metadata` must list your
  models and `framework_metadata`, or autogenerate drops tables.
- **Kernel exceptions.** Replace `except IntegrityError`/`StaleDataError` around repository calls and
  commits, and the SQLAlchemy types in `rollback_for`, `no_rollback_for` and `@retry(exceptions=...)`,
  with `DuplicateKeyException`, `DataIntegrityException` and `OptimisticLockingFailureException`.
- **`rollback_for` is additive.** A method that listed `rollback_for=(SomeError,)` to commit on other
  exceptions must now list those in `no_rollback_for`.
- **Repository calls outside a transaction commit per call.** Code that relied on those writes being
  discarded (or on a later manual commit of a shared session) must wrap the calls in `@transactional`
  to make them one unit. Read-prefixed methods that write (`get_or_create`) are refused outside a
  transaction; call them inside one.
- **`UnexpectedRollbackError`.** A caller that catches a participant's exception and carries on now gets
  `UnexpectedRollbackError` at commit. Make the participant `Propagation.NESTED` (best effort, rolled back
  to its savepoint) or `REQUIRES_NEW`, or let the exception propagate.
- **A service with both factories** (`_session_factory` and `_motor_client`) must name the datasource on
  each `@transactional` method, e.g. `@transactional(datasource="document")`.
- **`@transactional` on a sync function or an async generator** now fails at import: make the function
  `async def`, or use `TransactionTemplate` around the iteration.
- **Listeners are acknowledged after their unit commits.** A listener whose service call fails is retried
  and dead-lettered even when the listener catches the failure; declare best-effort steps
  `@transactional(propagation=Propagation.NESTED)`. Size `retry.max-attempts` and `retry.max-delay` to
  outlast your failovers, and set `pyfly.messaging.listener.transactional: false` for a listener that
  never touches the database.
- **`DomainEventPublisher`.** If you published `pending_events()` after the unit yourself, set
  `pyfly.eda.domain-events.destination` or `pyfly.eda.domain-events.enabled: false`.
- **Event store.** Stop the writers of the earlier release, then add the event table's new columns (and,
  under migrations, the head table) with the SQL in the eventsourcing guide before the first start; the
  guide also gives the set-based statement that numbers a large table at once.
- **Outbox and database event bus.** Drain `pyfly_eda_outbox` before upgrading, create the
  `pyfly_outbox_*` tables through migrations (or `ddl-auto: create`), and grant the serving role `DELETE`
  on them.
- **Token and session stores.** Refresh tokens issued before the upgrade must be obtained again. The old
  tables (`pyfly_oauth2_tokens`, `pyfly_session_registry`) and Redis token keys are no longer read; drop
  them once no instance of an earlier release uses them.
- **Query cache.** Declare `@cacheable(scope=QueryCacheScope.GLOBAL)` for data that is the same for every
  caller, or pass an `ExecutionContext` with the user or tenant; anonymous calls are no longer cached.
- **Caches.** Entries written by an earlier release are not read (each costs one miss; Redis entries
  written without a TTL stay until deleted). Drain the sagas and workflows in flight before upgrading an
  application that keeps orchestration state in a cache, since their state moved to the `orchestration`
  cache.
- **`@async_method`.** Callers that awaited the result must await the returned task:
  `await (await service.method())`.
- **MongoDB.**
  - `tz_aware`: compare document datetimes with aware values, or set `pyfly.data.document.tz-aware: false`.
  - `like`: pass `ignore_case=True` where the old case-insensitive match was intended.
  - String ids: a class declaring `id: str` now stores a string `_id`; declare
    `id: PydanticObjectId | None = None` to keep `ObjectId`s, or migrate the collection's `_id`s first.
  - `insert`/`save` overrides are no longer called: move their logic into `@before_event`/`@after_event`
    actions.
  - Standalone listeners: a MongoDB-only application on a standalone server sets
    `pyfly.messaging.listener.transactional` (and `pyfly.eda.listener.transactional`) to `false`, or moves
    to a replica set.
  - Restore on rollback: after a failed save or a rolled-back unit, the same document objects can be saved
    again; a document stored with `use_revision` whose update failed its write concern should be reloaded
    before the next save.
  - Replace Motor and mongomock clients with PyMongo's `AsyncMongoClient`, and test transactions against a
    replica set (`mongodb_replica_set_container()`).
- **SQLAlchemy.** Upgrade to 2.0.50 or later (2.1 is supported).

---

## v26.09.07 (2026-09-24)

Three asks a platform raised against `26.09.06` on the day it shipped: logs that could not be
searched by the identifiers the product is built around, a serving process that had to own the
framework's own tables to start, and a cache bridge that made every process a consumer of a
queue it had nothing to do with. Each was found by running a service on the framework, not by
reading it.

### Fixed

- **An identifier in a log message survives redaction, and `PHONE` means a phone number.** The
  built-in `PHONE` rule was guarded by digits only — `(?<!\d)` and `(?!\d)` — and a hex letter
  or a hyphen satisfies a digit-only guard, so the rule matched happily inside a uuid: about one
  uuid in four had a digit run in its middle replaced, and a line read `run
  01a0b263-b0b7-71f5-bfb<PHONE>b2aa0`. A run id grepped out of an application therefore never
  matched its own log line — silently, and only sometimes, which is worse than always, because
  the operator concludes the event never happened. The same rule could not match compact E.164
  at all (eleven contiguous digits cannot be split by `\d{3}\d{4}`), so `+34911234567` went to
  the log untouched: it gave up searchability *and* privacy at once, and neither is traded away
  to fix the other. Identifier shapes — uuid of any version, W3C trace id and span id, ULID —
  are now carved out of the message **before** any entity pattern runs, and the entity rules
  only ever see the gaps between them, so no rule can consume half of one, on the regex engine
  and on the Presidio engine alike. This is the message-text half of the rule `#156` applied to
  the structlog correlation *field keys*; the 16- and 32-character hex shapes require at least
  one hex letter on purpose, so an all-digit run of that length is still read as a card number
  rather than hidden behind the guard. `PHONE` itself is now anchored on word boundaries and
  matches compact E.164, separated international, `(212) 555-0143`, `202-555-0143` and
  `555-0143`; a national number written as seven bare digits with no separator is deliberately
  no longer matched. `pyfly.logging.redaction.preserve-patterns` (a named-regex map, symmetric
  with `extra-patterns`) protects a consumer's own id shape, and an invalid entry there is
  warned about and ignored exactly as an invalid `extra-patterns` entry is. Forty tests in
  `tests/logging/test_identifiers_survive_redaction.py`, including a sweep over three thousand
  generated uuids per version — with a quarter of them mangled before, a handful of examples
  would have passed by luck.

- **A serving process boots the Postgres event bus with no right to create schema.**
  `PostgresEventBus.start()` ran the outbox `CREATE TABLE/INDEX IF NOT EXISTS` in every process
  at every boot, including a pure publisher, since `publish()` lazily starts the bus. PostgreSQL
  checks `CREATE` on the schema *before* it checks `IF NOT EXISTS`, so an existing table did not
  save a role without that right; and `CREATE INDEX IF NOT EXISTS` on a table you do not own
  fails even when the index is already there, which a `GRANT CREATE ON SCHEMA` does not fix. The
  framework was not asking for one privilege, it was asking every deployment to keep a boot role
  that *owned* two framework-internal tables and to make the serving role a member of it —
  under a least-privilege posture, not an inconvenience but a violation. `start()` now probes
  first with a single `to_regclass` round trip, which needs nothing beyond `USAGE` on the schema,
  and issues the DDL only when a table is genuinely missing; a first boot against an empty
  database still creates everything, so `pyfly new` needs no configuration. The gate is an
  opt-*out*: `pyfly.eda.postgres.auto-create-tables: false` stops the framework issuing DDL under
  any circumstance, for a deployment whose schema belongs to its migrations. The consumer group's
  cursor row is deliberately outside the skip — it is data, not schema, it needs only `INSERT`,
  and a new group joining an existing deployment still has to create its own. Six unit tests in
  `tests/eda/test_postgres_outbox_ddl_gate.py` drive `start()` against a fake asyncpg and assert
  on the statements it sends; three in `tests/integration/test_eda_postgres_least_privilege.py`
  boot the bus against a real server as a role that holds `USAGE`, `SELECT/INSERT/UPDATE` and
  nothing else, and fail on the old adapter with `permission denied for schema public`.

- **The CQRS cache-invalidation bridge subscribes one handler per rule, not the wildcard.**
  `EdaCacheInvalidationBridge.subscribe()` registered `"*"` the moment a CQRS context had an EDA
  bus, whether or not any rule was registered — so a process subscribed to everything in order
  to discard it, since an unregistered event type reaches `on_envelope` and does nothing at all.
  On the Postgres bus that is not passive: `_drain` refuses to advance the consumer group's
  cursor while no handler is registered, precisely so events published before a worker subscribed
  are not lost, and a wildcard handler that dispatches nothing defeated that guard — an API
  sharing a worker's consumer group drained the worker's queue into a no-op and its jobs stayed
  queued. On Kafka and Redis the same subscription cost a partition assignment and a pattern
  subscription for no work. The bridge now subscribes an event type when a rule for it is
  registered, and nothing while it has no rule, so a process that invalidates nothing is not a
  consumer of the bus and the `_drain` guard works as written; registering before or after the
  framework attaches the bridge both work. There was also no way to refuse it short of disabling
  CQRS entirely — `pyfly.cqrs.cache.invalidation.enabled: false` now does exactly that. Eleven
  tests in `tests/cqrs/test_cache_bridge_subscribes_narrowly.py` and the regression that names
  the damage in `tests/eda/test_cursor_guard_with_cache_bridge.py`.

---

## v26.09.06 (2026-09-24)

> Prepared during the wave of 2026-09-17 as `26.09.05`; that number was taken meanwhile by the
> native-webapps release of 2026-09-23, so this work ships as **`26.09.06`**. The two commits on
> the branch still carry the old number in their subjects — this section is the released truth.

Six things a Python service sharing a platform with a LaraFly control plane had to work around
at boot, each now a framework feature with its own tests. Found by one worker runtime that
carried a hand-built database wrapper, three Kafka shims, a monkeypatched management app, a
class-attribute mutation and its own `MeterProvider` — and by the CI diff of its OpenAPI
document, which could not see the routes that carried its traffic.

### Added

- **A user `@bean` may depend on a bean an `@auto_configuration` provides.** User
  `@configuration` classes are processed before auto-configurations so that
  `@conditional_on_missing_bean` can see what the user declared — and until now that was also
  the order in which the `@bean` methods were CALLED, so a user factory taking
  `async_sessionmaker`, `EventPublisher` or a client pool failed with "No matching bean is
  registered": the framework offered the bean and refused to inject it. A user factory whose
  parameters are not registered yet is now deferred. Its declared return type is registered at
  once (so the missing-bean conditions still back off, and a resolve in the meantime builds it
  lazily), and the call completes in a new step 2d, after the auto-configurations. Parameters are
  resolved before the factory body runs, so a deferred factory never starts twice; deferred
  factories may depend on each other; a dependency nobody registers raises the same
  `NoSuchBeanError`, naming the configuration, the method and the parameter, that an eager
  failure raised. Auto-configuration factories are never deferred — they run last, so a
  dependency they cannot resolve is a real error. The declared type is the class a hint
  names, so `-> Port | None` (the idiomatic hint for a factory that may decline) claims `Port`
  exactly as `-> Port` does — deferred or eager: the union used to be bound as-is, a key
  nobody asked for, so `get_bean(Port)` failed and a deferred claim was never completed. A
  two-class union claims nothing; a factory answering `None` registers nothing (not
  `NoneType`, as before) and drops its provisional claim. Thirteen tests in
  `tests/context/test_bean_method_after_auto_configuration.py`.

- **Kafka records carry a partition key.** `KafkaEventBus.publish()` sent no key, so Kafka
  round-robined the records and two events of one aggregate could be consumed in either order —
  the per-aggregate ordering every other Firefly publisher guarantees was lost on the Python side.
  The key is now `headers["partition_key"]`, else `headers["x-correlation-id"]`, else the event
  type: the rule `KafkaEventPublisher::partitionKey` applies in LaraFly, byte for byte (an empty
  header stays an empty key, as PHP's `??` keeps it), so a topic written from both runtimes is
  keyed the same way. `publish(..., key=)` overrides it for one call and
  `pyfly.eda.kafka.partition-key-header` names a different header to consult first.

- **A poison record is dead-lettered, not dropped.** The consume loop `continue`d past a record
  it could not deserialise; with auto-commit on, the offset advanced and the message was gone
  before any listener ran — a decorator on a listener cannot help, no listener ever sees it. The
  record is now republished verbatim (bytes, key, headers) to `<topic>.DLT` with `x-dlt-reason`,
  `x-dlt-source-topic` and `x-dlt-source-offset`, retried three times, and only then does the
  loop move on; a publish that fails after every retry is logged `CRITICAL` and counted on
  `dlt_publish_failures` beside `dlt_published`. `pyfly.eda.kafka.dlt.enabled` (`true`) and
  `pyfly.eda.kafka.dlt.suffix` (`.DLT`) configure it. A handler that raises is deliberately not
  dead-lettered: the envelope was readable, and what to do with a failing handler is the
  listener's error strategy, not the transport's.

- **The JSON serializer reads both envelope shapes of the family; `firefly-json` writes the
  PHP one.** `JsonEventSerializer.deserialize` did `raw["event_id"]` and died with a `KeyError`
  on a LaraFly envelope (`eventId`/`eventType`, camelCase, `[]` for an empty object), so on a
  shared topic every cross-runtime event was poison. It now reads either shape, fills in an
  absent event id or timestamp (metadata the reader can stand in for), and raises one typed
  `EnvelopeDecodeError` — for bytes that are not UTF-8 JSON, a value that is not an object, a
  missing event type, a non-object payload, a timestamp that is not ISO 8601 — so a consumer can
  dead-letter on one exception and name the reason. `FireflyJsonEventSerializer`
  (`pyfly.eda.serialization-format: firefly-json`) writes the LaraFly shape in LaraFly's key
  order with `DATE_ATOM` timestamps, for the service whose wire contract is the PHP side.

- **`ManagementRoutesContributor` and `@write_operation`.** The actuator's read model —
  `GET /actuator/{id}` with query parameters — was the whole management surface an application
  could extend, so a management command that took a document had one way onto the management
  port: replace `create_management_app` on its module at boot, from a bean whose only job was to
  exist early enough. Two doors now. `@write_operation` (`pyfly.actuator`) marks the one method
  of a custom `ActuatorEndpoint` mounted as `POST /actuator/{id}` with a JSON body, the Spring
  `@WriteOperation` equivalent: a body that is missing, not JSON or not an object is refused with
  400 before the method runs; `None` answers 204, a dict 200, a dict with `"error"` 400.
  `ManagementRoutesContributor` (`pyfly.web.ports`) is a bean returning Starlette routes that
  `create_management_app` mounts under the management base path — and `create_app` mounts on the
  main app when the management surface is shared, and nowhere when it is disabled, exactly like
  the actuator, so an application that runs shared in tests and separate in production sees one
  behaviour. Contributors are scanned twice, like health indicators: at build time for a context
  started beforehand, and from the post-start rescan for the canonical boot order (the generated
  `main.py` starts the context inside the lifespan, after `create_app` returned), each asked
  once. The management app built for a separate listener is exposed as
  `app.state.pyfly_management_app`.

- **`/openapi.json` describes the routes handed to `create_app(extra_routes=...)`.** A service
  that mounts provider webhooks as Starlette sub-applications beside its controllers had a
  document that described the controllers and nothing else: the paths carrying the traffic were
  invisible, so a CI diff could not notice one disappearing. The generator now walks the extra
  routes — plain `Route` objects and the routes inside a `Mount` whose app is a router,
  recursively, with the mount prefix — and emits them as operations marked
  `x-pyfly-mounted: true` (there is no handler signature to read a contract from; a controller's
  operation on the same path and method is never overwritten). The document validates: a
  template such as `/{botId}/updates` declares its path parameters from Starlette's convertors
  (`int` → integer, `float` → number, `uuid` → string/uuid, anything else a string; the
  convertor suffix never reaches the template), a mount's own parameters are inherited by what
  it contains, and `operationId`s are unique — the first holder of a name keeps it, a later
  endpoint with the same `__name__` (six sub-apps each with `health`) is qualified as
  `health_get_api_slack_health`, deterministically, so a diff stays stable. A mount whose app
  cannot be walked (static files, a foreign ASGI app) is listed under `x-pyfly-mounts`, so the
  document at least says the prefix exists.

- **`MeterProviderAutoConfiguration`.** The framework set a global `TracerProvider` and no
  `MeterProvider`, so every OpenTelemetry metric an application recorded went to the API's no-op
  provider and was dropped, silently. A `MeterProvider` bean is now registered beside the tracer
  provider, with the same `service.name`, reading to OTLP/HTTP: the endpoint under
  `pyfly.observability.metrics.otlp.endpoint` or `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT`, else the
  traces endpoint with `/v1/traces` rewritten to `/v1/metrics`. With no endpoint the provider has
  no reader — instruments still work, nothing is exported, tests stay offline.

### Changed

- **`TracingFilter` skips the actuator, and its exclusions are configurable.** The filter opened
  a `SERVER` span for every request on both listeners, so kubelet probes at 1 Hz per replica
  outnumbered every business span in the trace store; and because `exclude_patterns` was a
  class attribute that `create_app` instantiated past, the only way to exclude a path was to
  mutate the class before the app was built. The patterns now live on the instance
  (`TracingFilter(exclude_patterns=[...])`), default to `/actuator` and `/actuator/*`, and are
  read from `pyfly.observability.tracing.exclude-patterns` (a list or a comma-separated string)
  by `create_app` and `create_management_app` alike.

- **`async_session` is transient.** The relational auto-configuration's `AsyncSession` bean was
  a singleton: every repository, every user bean and the engine lifecycle shared one SQLAlchemy
  session — one transaction, one identity map and one connection's local state (`SET LOCAL`, a
  tenant GUC, a `search_path`) for the whole process — and anything multi-tenant or concurrent
  had to refuse the bean and open its own. Every injection now receives its own session; the
  factory (`async_session_factory`) is the unit of sharing, the session the unit of work. A bean
  that needs a session per request or per tenant injects the factory and calls it, which the
  deferral above makes possible from a user `@bean`.

## v26.09.05 (2026-09-23)

### Added

- Native web applications on Starlette and FastAPI: asynchronous templates, `ModelAndView`,
  redirects, validated browser forms, CSRF integration, named routes, and Python/template
  `reverse` and `static_url` helpers that preserve mounted prefixes.
- A PyFly-branded welcome page and custom HTML errors with configurable names, logos,
  colors, links, and bounded development stack traces. Browser features are opt-in;
  API and microservice scaffolds retain their existing behavior.
- Datasource browsing and model CRUD in the admin dashboard, using existing SQLAlchemy
  entities and Beanie documents with explicit registration, field/operation permissions,
  row scoping, authenticated CSRF-protected writes, stale-edit detection, and auditing.
- A runnable SQLite catalog sample sharing the same models and validation between HTML
  forms and administration, complete configuration reference, and English/Spanish book
  appendices with regenerated PDF and EPUB editions.
- CI coverage for strict documentation builds, book sources, installed optional extras,
  browser rendering, dashboard CRUD, and the catalog sample.

### Fixed

- Typed environment-only configuration binding, multipart parsing and upload cleanup,
  safe validation redisplay, and controller/template lifecycle rebuilding.
- Late-discovered home controllers take precedence over the welcome fallback. REST errors
  remain JSON when HTML diagnostics are enabled, and failed error templates use an
  independent branded fallback.
- Book rendering preserves nested code fences and valid EPUB markup; active version
  badges and installation examples now match the release.

### Compatibility

- No second persistence model or automatic schema migration is introduced. Model
  administration is disabled until explicitly configured and registered.
- Built-in Mongo conditional writes do not run arbitrary Beanie action hooks; provide
  a custom `AdminDataProvider` for those hooks or service-level invariants. Concurrent
  relational writes are verified on PostgreSQL and SQLite.

## v26.09.04 (2026-09-10)

### Fixed

- **A restart reproduces a cold start.** `26.09.03` made `stop()` release the singletons it built, but
  the REGISTRATIONS the previous `start()` created were left in place, so the next `start()` layered a
  second pipeline on top of them instead of rebuilding. Two things went wrong, both silent:

  - a `@bean` reachable under several keys — its concrete class and the protocol it satisfies — stopped
    being one object. The first start aliased those keys to a single instance; the restart resolved each
    key independently and called the factory once per key, so `get_bean(Protocol)` and
    `get_bean(Concrete)` returned **different** singletons.
  - the registration set drifted, because the `@conditional_on_*` passes re-evaluated against a registry
    that already held the previous run's output rather than against the user's own definitions.

  `start()` now records exactly which registrations its pipeline added and drops them at the next start,
  so the registry a restart begins from is the one a cold start begins from. Two tests pin it: a bean
  published under an interface stays one instance across a restart, and the registration set after a
  restart is identical to the set after the cold start.

  This completes the lifecycle trilogy of `26.09.02` (idempotent `start()`), `26.09.03` (`stop()`
  releases what it destroyed) and this release, all found by one service that shares a module-level
  application across test modules.

---

## v26.09.03 (2026-09-10)

### Fixed

- **`ApplicationContext.stop()` releases the singletons it destroyed.** `stop()` called `@pre_destroy`
  on every resolved bean and then left each instance on its registration, so the container went on
  holding objects whose pools were closed, whose consumers were stopped and whose files were flushed.
  Two consequences followed, both silent: `get_bean()` after a stop returned a **destroyed** singleton
  rather than failing or rebuilding, and a later `start()` created a fresh set **beside** the stale one,
  so anything walking the registrations — health reporting, metrics, a bean inventory — saw every
  singleton twice, one live and one dead.

  `stop()` now clears the instance from every registration it destroyed, which is what makes it the
  inverse of `start()` rather than half of it. It releases only what the container **built**: anything
  handed to it as a ready-made object — the container's own self-registration, the context's, anything
  an embedder registered as an instance — has no factory to rebuild it, so it is left in place and the
  next `start()` still works. `start()` records that distinction as it begins.

  Found with the same service that surfaced the double-start in `26.09.02`: a start/stop/start cycle
  across two test modules left two `EventPublisher` instances in one container, one of them dead.

---

## v26.09.02 (2026-09-10)

### Fixed

- **`ApplicationContext.start()` is idempotent.** The context already tracked `_started` — set at the
  end of `start()`, cleared at the end of `stop()` — but nothing ever read it, so a second `start()`
  re-ran the whole pipeline rather than returning. Auto-configurations registered again,
  `@configuration` classes were processed again, and a second fully-initialised set of singletons was
  created and **started** beside the first: a second Kafka consumer joining the same group and stealing
  partitions from the first, a second scheduler firing every `@scheduled` task twice, a second
  connection pool. Nothing owned the duplicates, so `stop()` disposed one set and leaked the other.

  A double start is easy to reach — an ASGI server that runs the lifespan twice, a reload, a test
  harness sharing one module-level application across files — and it failed silently, which is the
  worst property a lifecycle bug can have. Every adapter in the codebase already guards itself this way
  (`KafkaEventBus.start()` opens with `if self._started: return`); the context now follows its own
  convention. `stop()` still clears the flag, so a stopped context restarts and rebuilds normally.

---

## v26.09.01 (2026-09-09)

Found by building a real service on `26.07.01`. Two defects, both of the same shape: a capability the
framework advertises, wired in a way that silently did nothing.

### Fixed

- **The OTLP endpoint is now built to the OpenTelemetry specification.** `OTEL_EXPORTER_OTLP_ENDPOINT`
  is a BASE url — the SDK appends the per-signal path to it — while `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`
  and the exporter's own `endpoint=` argument are the COMPLETE url, used verbatim. `TracingAutoConfiguration`
  read the base variable and handed it straight to `OTLPSpanExporter(endpoint=...)`, collapsing the two: an
  operator who set the spec-correct `http://collector:4318` got an exporter POSTing to
  `http://collector:4318`, which is not a signal endpoint, so **every span was dropped and nothing was
  logged**. The only way to make it work was to write a value into the base variable that the spec says is
  not a base. Both spellings work now — a url with no path is treated as a base and gains `/v1/traces`,
  a url that already has one is left alone — and the same normalisation applies to
  `pyfly.observability.tracing.otlp.endpoint`.

- **`@sse_mapping` routes appear in the OpenAPI document.** `collect_route_metadata()` looked only at
  `__pyfly_mapping__`, so server-sent-event routes were absent from `/openapi.json` and from
  `pyfly openapi` with nothing said about it — a CI job that exports the document and diffs it, which is
  the standard way to keep an HTTP surface honest, could not see the streaming half of the API at all, and
  a deleted stream read as no change. SSE is plain HTTP, so it is now emitted as the GET it is, with a
  `text/event-stream` success response.

### Added

- **`x-pyfly-websocket-routes`.** WebSocket has no OpenAPI representation — that is what AsyncAPI is for —
  but leaving `@websocket_mapping` routes out of the document entirely made it quietly incomplete in the
  same way SSE was. `ControllerRegistrar.collect_websocket_routes()` now reports them and the generator
  publishes them under this document-level extension: still not operations, but visible, diffable, and
  honest about what the document does not cover. Wired through `pyfly openapi`, the Starlette adapter and
  the FastAPI adapter alike.

- **`opentelemetry-exporter-otlp-proto-http` is a dev dependency.** OTLP is the exporter
  `TracingAutoConfiguration` selects by default as soon as an endpoint is configured, yet it appeared in no
  extra, so no CI job ever imported it and the entire OTLP path — the endpoint bug above included — was
  unexercised. It is a dev dependency rather than a new runtime one: applications still choose and pay for
  their own exporter.

### Changed

- The README version badge, which the `v26.07.01` release left at `26.06.114`.

---

## v26.07.01 (2026-07-16)

### Fixed

- **Trace/span correlation keys are never redacted.** PII redaction ran over each
  log record *after* the active span's `trace_id`/`span_id` were injected, and a
  32-char `trace_id` hex can contain a 7-digit island that matches the built-in
  `PHONE` pattern — so the redactor could mutilate the correlation keys and silently
  break log↔trace correlation. A hardcoded `NEVER_REDACT` allowlist
  (`trace_id`, `span_id`, `trace_flags`, `correlationId`) in the structlog redactor
  now protects these keys even against an explicit `deny_fields` entry, and the
  structlog pre-chain redacts *before* trace-id injection as defense in depth.

---

## v26.06.114 (2026-06-26)

A comprehensive security release: PyFly now aligns with **RFC 9700 (OAuth 2.0
Security Best Current Practice)** and **OAuth 2.1**, reaches broad **Spring
Security parity**, and ships a complete OAuth 2.1 / OpenID Connect stack — followed
by a full security documentation refresh.

### Added

- **OAuth 2.1 authorization server.** `AuthorizationServer` implements the
  `authorization_code` grant (single-use codes, exact redirect-URI matching,
  mandatory PKCE `S256`, code-reuse → token revocation) alongside
  `client_credentials` and `refresh_token`. It issues OIDC `id_token`s for the
  `openid` scope, supports symmetric (`HS*`) and asymmetric (`RS*`/`ES*`/`PS*`)
  signing with a published JWK set (`jwks()`), and is fronted by
  `AuthorizationServerEndpoints`: `GET /oauth2/authorize`, `POST /oauth2/par`,
  `POST /oauth2/token`, `POST /oauth2/introspect`, `POST /oauth2/revoke`,
  `POST /oauth2/register`, `GET /oauth2/jwks`, and the
  `/.well-known/oauth-authorization-server` + `/.well-known/openid-configuration`
  discovery documents. Includes Dynamic Client Registration (RFC 7591), Pushed
  Authorization Requests (RFC 9126), JWT-Secured Authorization Requests (RFC 9101),
  token introspection (RFC 7662), revocation (RFC 7009), and AS metadata (RFC 8414).
- **Sender-constrained tokens.** DPoP (RFC 9449) and mTLS (RFC 8705): the
  authorization server binds tokens via a `cnf` claim and the resource server
  enforces proof-of-possession (`DPoPProofValidator`, `confirm_dpop_binding`,
  `confirm_mtls_binding`) when
  `pyfly.security.oauth2.resource-server.enforce-sender-constraints=true`.
- **Opaque-token introspection.** `OpaqueTokenIntrospector` validates non-JWT
  access tokens via a remote RFC 7662 endpoint, mapping claims identically to the
  JWKS validator.
- **Authentication mechanisms (Spring parity).** A `UserDetailsService` SPI
  (`InMemoryUserDetailsService`, SQLAlchemy-backed `SqlUserDetailsService`), an
  `AuthenticationManager` (`ProviderManager` + `DaoAuthenticationProvider`, with
  username-enumeration-resistant timing and credential erasure), and config-driven
  **form login** (`FormLoginFilter`), **HTTP Basic** (`HttpBasicAuthenticationFilter`),
  **X.509** client-certificate auth (`X509AuthenticationFilter`), generic **logout**
  (`LogoutFilter`), and **run-as** impersonation (`SwitchUserFilter`).
- **Password encoders.** `Pbkdf2PasswordEncoder`, `ScryptPasswordEncoder`,
  `Argon2PasswordEncoder` (Argon2id; `pip install pyfly[argon2]`), and a
  `DelegatingPasswordEncoder` (`{id}`-prefixed, with `upgrade_encoding` for
  transparent on-login migration) plus `create_delegating_password_encoder()`.
- **Authorization breadth.** HTTP-method-scoped URL rules
  (`request_matchers(..., methods=...)`), method-security collection filtering
  (`@pre_filter` / `@post_filter` binding `filterObject`), and a `PermissionEvaluator`
  SPI backing ACL-style `hasPermission(target, perm)`.
- **RFC 9207** issuer (`iss`) validation in the OAuth2 client callback (mix-up
  attack defense; `ClientRegistration.require_iss`).
- **Configuration.** New keys under `pyfly.security.{http-basic,form-login,logout}.*`,
  `pyfly.security.password.delegating.enabled`, `pyfly.security.csrf.cookie-gated`,
  `pyfly.security.oauth2.authorization-server.audience`,
  `pyfly.security.oauth2.resource-server.{enforce-sender-constraints,mtls-cert-header}`,
  per-registration `use-pkce` / `require-iss`, and `pyfly.idp.allow-password-grant`.
  New optional extra: `pyfly[argon2]`.

### Changed

- **PKCE is on by default** for the OAuth2 `authorization_code` login flow and is
  always enforced for public clients (`ClientRegistration.use_pkce` now defaults
  `True`).
- **CSRF is enabled by default** in cookie-gated mode (stateless / `Bearer` clients
  are unaffected); opt out with `pyfly.security.csrf.enabled=false`, or set
  `pyfly.security.csrf.cookie-gated=false` for strict enforcement.
- **`client_credentials` scope validation:** a request for a scope the client is
  not registered for is now rejected with `invalid_scope` instead of being echoed.

### Security

- **Signing-secret fail-fast.** The composition root refuses to start when a
  token-signing secret is left at the built-in placeholder `change-me-in-production`,
  and requires ≥ 32-byte HMAC keys for `HS*` algorithms (RFC 7518 §3.2).
- **ROPC disabled by default.** The IdP Resource Owner Password Credentials grant
  (`grant_type=password`) on the Keycloak / Cognito / Entra adapters is refused
  unless `pyfly.idp.allow-password-grant=true` (OAuth 2.1 / RFC 9700 §2.4).
- **Refresh-token reuse detection.** Replaying an already-rotated refresh token
  revokes the entire token family.
- **Owner-scoped introspection & revocation.** A client may only introspect /
  revoke its own tokens (RFC 7009 §2.1); empty client credentials are rejected.

### Documentation

- New **OAuth 2.1 & OpenID Connect** guide (`docs/modules/oauth2.md`). The Security
  guide gained *Authentication Mechanisms*, *Security Headers*, and *Secure-by-Default
  & Hardening* sections; the Spring comparison, IDP, and web-filters docs were
  updated; and *PyFly by Example* chapter 14 (English **and** Spanish) gained
  sections on form login, modern password hashing, the authorization server, and
  sender-constrained tokens.

---

## v26.06.113 (2026-06-17)

### Added

- **Server-layer observability.** Observability is no longer only application-layer
  (the `http_server_requests_seconds` filter, tracing/correlation, process metrics):
  pyfly now emits metrics about the ASGI **server itself** across Uvicorn, Granian,
  and Hypercorn. A pure-ASGI `ServerMetricsASGIMiddleware` (the uniform primary
  source, running in every worker) emits `server_active_connections`,
  `server_in_flight_requests`, and `server_requests_total`; a `ServerMetricsBinder`
  bound from the in-worker ASGI lifespan emits `server_workers`,
  `server_uptime_seconds`, and `server_started_total` / `server_stopped_total`; and
  a best-effort `ServerStatsPort` surfaces Uvicorn's true socket count
  (`server_native_connections`) on the in-process `serve_async` path. Every meter is
  labeled `server` and `worker_pid`.
- **Correct multi-worker aggregation.** With `workers > 1`, `pyfly run` enables
  `prometheus_client` multiprocess mode (sets `PROMETHEUS_MULTIPROC_DIR` before
  forking), so a single `/actuator/prometheus` scrape aggregates across all workers
  via `MultiProcessCollector` — this also fixes the previous per-worker gap for
  `http_server_requests_*`.
- **Live admin Observability dashboard.** A new real-time **Observability** view
  (under Monitoring) shows server workers, uptime, active connections, in-flight
  requests, requests/sec, a per-worker breakdown, and worker lifecycle, with links
  to the Metrics and Traces views. Backed by `GET /admin/api/observability` and the
  `observability` SSE stream.
- **Configuration.** New `pyfly.server.observability.*` keys — `enabled`
  (default `true`, activated by the web/core starters), `sample-interval-seconds`
  (`5.0`), and `access-log` (`false`, opt-in). Requires the observability extra
  (`prometheus_client`); degrades to a no-op without it.
- **Local observability stack.** `docker-compose.yml` gained loopback-bound
  Prometheus + Grafana services (config in `ops/prometheus/prometheus.yml`) that
  scrape `/actuator/prometheus`.

> Scope: gunicorn is intentionally not added (the stack stays async-only ASGI:
> Granian > Uvicorn > Hypercorn), but the `ServerStatsPort` + multiprocess design is
> gunicorn-ready for a future adapter.

---

## v26.06.112 (2026-06-16)

### Changed

- **"PyFly by Example" — all diagrams redesigned.** Every content figure in both
  the English and Spanish editions was rebuilt in a single, polished design
  language (consistent cards, gradient headers, numbered step flows, monospace
  code tokens, brand palette, vector iconography). This fixes real defects in the
  previous artwork — broken/tofu glyphs (font-dependent arrows, circled numbers
  and check marks) and clipped/overflowing content — by drawing all arrows,
  checkmarks and numbered badges as vector shapes and keeping figure text to
  ASCII/Latin-1 only.
- **Two new figures** where they help most: *Page / Pageable / Sort* (Chapter 5)
  and *Value Object vs Entity* (Chapter 6). Both editions rebuilt and re-attached
  to the release.

---

## v26.06.111 (2026-06-16)

### Added

- **"PyFly by Example" — Spanish edition.** The book is now published in Spanish
  (`book/dist/pyfly-by-example-es.{epub,pdf}`) alongside the English edition,
  built from a parallel `book/manuscript-es/` manuscript via `book.es.yaml`. The
  book build (`book/build/build.py`) is now language-parameterized (`--config`,
  per-manifest `manuscript_dir` / `output_basename` / localized labels). Both
  editions are attached to the GitHub release.
- **Quick Start tutorial + step-by-step depth.** A new "Build Lumen Step by Step"
  walkthrough takes the reader from an empty folder to a running, tested wallet
  feature; every chapter was deepened into a more granular, beginner-friendly
  tutorial. A dedication was added (EN + ES).

### Fixed

- **`pyfly new` no longer scaffolds the removed `pyfly.web.port` key.** The project
  template (`pyfly.yaml.j2`) now emits the port under `server:` as
  `pyfly.server.port` (Spring `server.port` parity); the legacy `pyfly.web.port`
  was removed in v26.06.102 and had been left as a dead key in freshly scaffolded
  applications.

---

## v26.06.110 (2026-06-16)

### Fixed

- **The separate management port (actuator + admin) is now OPEN by default.** When
  ``pyfly.management.server.port`` runs actuator/admin on a dedicated port, the
  app's user security filters (e.g. an ``HttpSecurity`` gate whose ``deny-all``
  catch-all is scoped to the *main* app's URL space) were applied there too —
  rejecting ``/admin``, ``/actuator/info``, ``/actuator/metrics`` with 401/403
  while only ``/actuator/health`` (explicitly permitted) worked. The management
  port is a separate, typically-internal listener (Spring ``management.server.port``
  parity) protected by network isolation, so it no longer applies the app's
  security filters by default. Opt back in with
  ``pyfly.management.security.enabled: true``.

---

## v26.06.109 (2026-06-16)

### Fixed

- **CORS preflight is no longer rejected by the security gate.** The
  ``CORSMiddleware`` is now the **outermost** middleware (ahead of the
  ``WebFilterChain`` that holds the ``HttpSecurity`` gate) on both the Starlette
  and FastAPI adapters. Previously the filter chain wrapped CORS, so a browser
  ``OPTIONS`` preflight (which carries no credentials) to a gated route was
  answered with ``401`` and *without* ``Access-Control-*`` headers — the browser
  then blocked the real request ("Load failed"/"Failed to fetch"). The preflight
  is now answered by CORS before the gate runs, and ``Access-Control-*`` headers
  are added to every response.

---

## v26.06.108 (2026-06-16)

### Added

- **The live actuator ``HealthAggregator`` is exposed on
  ``app.state.pyfly_health_aggregator``.** Consumers can now register extra
  health indicators after ``create_app`` (e.g. a readiness-only probe for an
  external dependency) without introspecting route closures. It is the *same*
  aggregator the live health routes use — whether actuator runs on the main app
  (shared management mode) or on the separate management port — so indicators
  added through it are reflected on ``/actuator/health`` in either mode.

---

## v26.06.107 (2026-06-16)

### Added

- **OAuth2 resource server: config-driven, multi-IdP, Spring-parity.** The
  bearer-token resource server now works out of the box with **Keycloak**,
  **Microsoft Entra ID** (v1.0 + v2.0) and **AWS Cognito** via configuration
  alone (no subclassing), and reaches Spring-Security parity:
  - **`issuer-uri` OIDC discovery** — derive the JWKS endpoint + issuer from
    `<issuer-uri>/.well-known/openid-configuration` (alternative to `jwks-uri`).
  - **Config-driven claim mapping** (`pyfly.security.oauth2.resource-server.*`):
    `principal-claim-names`, `authorities-claim-names`, `scope-claim-names`,
    `attribute-claims`, `authority-prefix`. Claim names accept **dotted paths**
    with a `*` wildcard and are colon-safe, so authorities resolve from
    `realm_access.roles`, `resource_access.*.roles` (Keycloak), `roles` + `groups`
    (Entra), and `cognito:groups` (Cognito) with zero code.
  - **`audiences`** (a list; `aud` must match any) and **`validate-audience`**
    (disable for Cognito *access* tokens, which carry no `aud`).
  - Configurable **`algorithms`**, **`clock-skew-seconds`**, **`jwks-timeout-seconds`**,
    **`jwks-cache-seconds`**.
  - New typed **`ResourceServerProperties`** (`@config_properties`) and
    **`ClaimMappings`**.

### Fixed

- **OAuth2 resource server — clock-skew leeway.** JWT validation now allows 60s
  of clock skew by default (configurable). Previously a token whose `iat`/`nbf`
  was a few seconds ahead of the server clock — routine with real IdPs — was
  rejected as "not yet valid", causing intermittent 401s.
- **OAuth2 resource server — event-loop stall.** The bearer filter now runs JWKS
  validation (which does blocking network I/O on a cache miss) in a worker thread
  (`anyio.to_thread`) instead of inline on the event loop.
- **OAuth2 resource server — multi-IdP claim coverage.** Token-to-`SecurityContext`
  mapping previously read only `realm_access.roles` and `scope`/`permissions`,
  silently dropping Keycloak `resource_access` client roles, Entra `groups` /
  `scp`, Cognito `cognito:groups`, and any token `attributes`. All are now mapped
  (configurably).
- **OAuth2 resource server — case-insensitive `Bearer` scheme** (RFC 7235): a
  `bearer …` / `BEARER …` Authorization header is now accepted.
- **OAuth2 resource server — opt-in strict rejection.** New
  `authenticate-error-mode: "401"` rejects a *present-but-invalid* token at the
  filter with `401` + `WWW-Authenticate: Bearer error="invalid_token"` (RFC
  6750). Default remains `"anonymous"` (the gate decides) — no behavioural change
  unless opted in.

## v26.06.106 (2026-06-16)

### Fixed

- **Admin dashboard: the Overview "Thread Count" gauge no longer renders the
  thread count as a percentage.** The gauge widget (`createGaugeChart`) was a
  fixed 0–100 percentage meter — it clamped its value to 100 and appended a
  hard-coded `%` to the centre readout — but the Overview page feeds it the
  absolute active-thread count. A process with 8 threads therefore showed
  `8%`, and any count above 100 clamped to `100%`. The gauge now accepts a
  `max` (the value that fills the arc) and a `unit` (the readout suffix); the
  thread gauge passes `unit: ''` and `max: 100`, so it shows the raw count
  (`8`, `150`, …) while still acting as a thread-leak indicator (amber past 60,
  red past 80). The defaults (`max: 100`, `unit: '%'`) keep every percentage
  gauge rendering exactly as before.

---

## v26.06.105 (2026-06-15)

### Fixed

- **Management-port observability now covers BOTH the application and the
  management ports.** When actuator + admin run on a separate
  `pyfly.management.server.port`, the dashboard/actuator there is the single
  observability pane — but it previously reflected only the application port:
  - **Access log:** the management app was built without `RequestLoggingFilter`,
    so health probes, Prometheus scrapes and admin calls to the management port
    produced no `http_request` log line. It is now wired into the management
    chain (honoring `pyfly.web.request-logging.enabled`), so management-port
    traffic is logged through pyfly's structured logger like the main app.
  - **Metrics / HTTP exchanges / traces:** the data-capture filters
    (`MetricsFilter`, `HttpExchangeRecorderFilter`, the admin `TraceCollector`)
    ran only on the main app, so `http.server.requests`, `/actuator/httpexchanges`
    and the admin Traces view excluded management-port traffic. The **same shared
    capture instances** now also run on the management app, so the dashboard
    reflects both ports. A request traverses exactly one app's chain, so there is
    no double counting; the recorders keep their own path exclusions (Prometheus
    scrape, admin SSE self-polling).

---

## v26.06.104 (2026-06-15)

### Changed

- **Clean error reporting — no raw tracebacks for expected (4xx) errors.** A new
  `pyfly.kernel.exceptions.is_expected_error()` classifies `BusinessException`
  and `SecurityException` (validation, business-rule, not-found, auth — the HTTP
  4xx family) as *expected*. These are now logged at **WARNING without a stack
  trace**; only unexpected infrastructure/5xx errors get a full traceback:
  - CQRS `CommandHandler.on_error` / `QueryHandler.on_error` no longer log
    `exc_info=True` for expected errors (previously every command/query failure,
    including validation, dumped a stack trace).
  - The web `RequestLoggingFilter` logs expected 4xx request failures at WARNING
    instead of ERROR (the RFC 7807 response is unchanged).
- **CLI shows clean one-line errors.** `pyfly` now surfaces uncaught failures
  (e.g. a configuration/validation error during boot) as a single
  `Error: <message>` line and exit code 1, instead of a raw Python traceback.
  Pass `--debug` (or set `PYFLY_DEBUG=1`) to see the full traceback.

---

## v26.06.103 (2026-06-15)

### Fixed

- **Management server robustness (follow-up to v26.06.102).**
  - The management endpoints no longer silently disappear when `create_app()` is
    called without a `lifespan` while a separate management port is configured.
    Because the management listener can only be started from the app lifespan,
    separation now requires a lifespan; without one it degrades to the shared
    port so `/actuator/*` and `/admin` stay reachable.
  - The management listener's start/stop is now fully wrapped in `try/finally`,
    so the bound socket is always released if startup fails partway through.
  - `make_reuse_socket` closes its socket deterministically if `bind()`/`listen()`
    fails (e.g. the management port is already in use) instead of leaking the fd.
  - On a slow shutdown, the embedded management server task is now awaited after
    cancellation so it is not left pending.

---

## v26.06.102 (2026-06-15)

### Changed

- **BREAKING — actuator and admin now run on a separate management port by
  default, and the application port key is `pyfly.server.port`.** PyFly gains a
  second in-process HTTP listener that serves the actuator endpoints
  (`/actuator/*`) and the admin dashboard (`/admin`), keeping them off the public
  business port (Spring Boot `management.server.port` parity). Out of the box the
  app runs on `pyfly.server.port` (**8080**) and management on
  `pyfly.management.server.port` (**9090**).

  New / changed configuration (all bind from the uniform `PYFLY_*` prefix):
  - `pyfly.server.port` (env `PYFLY_SERVER_PORT`, default `8080`) and
    `pyfly.server.host` (env `PYFLY_SERVER_HOST`, default `0.0.0.0`) — the
    application listener, Spring `server.port` / `server.address` parity.
  - `pyfly.management.server.port` (env `PYFLY_MANAGEMENT_SERVER_PORT`, default
    `9090`): a different port runs the dedicated management listener; equal to the
    app port collapses to a single shared port; `-1` disables the management web
    endpoints entirely.
  - `pyfly.management.server.address` (env `PYFLY_MANAGEMENT_SERVER_ADDRESS`,
    default = app host) and `pyfly.management.server.base-path`
    (env `PYFLY_MANAGEMENT_SERVER_BASE_PATH`).

  The management listener is adapter-agnostic (Uvicorn/Granian/Hypercorn) and is
  started/stopped within the application lifespan. Full multi-worker support: each
  worker binds the management port with `SO_REUSEPORT`.

- **BREAKING — `pyfly.web.port` / `pyfly.web.host` removed.** The application
  port/host keys (and the `PYFLY_WEB_PORT` / `PYFLY_WEB_HOST` env vars) are
  removed in favor of `pyfly.server.port` / `pyfly.server.host`.

### Fixed

- `pyfly.__version__` was stale at `26.06.100`; it now tracks the released version.

### Migration

- Application port: replace `pyfly.web.port` → `pyfly.server.port` and
  `PYFLY_WEB_PORT` → `PYFLY_SERVER_PORT` (likewise `*.host` / `PYFLY_WEB_HOST` →
  `PYFLY_SERVER_HOST`).
- If you previously reached `/actuator/*` or `/admin` on the application port,
  either point clients/probes at the management port (default `9090`), or restore
  single-port behavior by setting `pyfly.management.server.port` equal to your app
  port (e.g. `PYFLY_MANAGEMENT_SERVER_PORT=8080`). Set it to `-1` to disable the
  management web endpoints entirely.

---

## v26.06.101 (2026-06-14)

### Changed

- **BREAKING — PyFly Data repositories now match Spring Data's reactive contract.** The data
  repositories `Repository` (SQLAlchemy), `MongoRepository` (Beanie) and `SoftDeleteRepository`
  implement the full Spring-parity hierarchy `CrudRepository` → `ReactiveSortingRepository` →
  `PagingAndSortingRepository` (exported from `pyfly.data`), verified by `isinstance`. The protocol
  hierarchy mirrors Spring Boot WebFlux's `ReactiveCrudRepository` → `ReactiveSortingRepository`
  (plus paging). `RepositoryPort` is now an alias of `CrudRepository`, and the legacy
  `PagingRepository` protocol has been removed (folded into `PagingAndSortingRepository`).

  Method renames (hard cutover, no aliases):
  - `exists(id)` → `exists_by_id(id)`
  - `delete(id)` → `delete_by_id(id)`, with a **new** `delete(entity)` that deletes a managed instance
  - `find_all_by_ids(ids)` → `find_all_by_id(ids)`
  - `delete_all(ids)` → `delete_all_by_id(ids)`
  - `delete_all_entities(entities)` → `delete_all(entities)`

  New capabilities:
  - `delete_all()` (no args) truncates the table/collection (Spring `deleteAll()`).
  - `find_all(Sort)` returns a sorted `list[T]` (Spring `ReactiveSortingRepository.findAll(Sort)`).
  - `find_all(Pageable)` returns a `Page[T]` (replaces the removed `find_paginated(...)`; use
    `find_all(Pageable.of(page, size, sort))`).
  - `stream_all(Sort | None = None, **filters)` returns an `AsyncIterator[T]` — the `Flux<T>` analogue —
    streaming rows lazily via a server-side cursor (SQLAlchemy `stream_scalars`) or async cursor (Beanie).
  - All delete methods now return `None` (the `*_all` deletes no longer return an `int` count).

### Migration

- `repo.exists(x)` → `repo.exists_by_id(x)`
- `repo.delete(id)` → `repo.delete_by_id(id)` (and `repo.delete(entity)` to delete an instance)
- `repo.find_all_by_ids(xs)` → `repo.find_all_by_id(xs)`
- `repo.delete_all([ids])` → `repo.delete_all_by_id([ids])`
- `repo.delete_all_entities(es)` → `repo.delete_all(es)`
- `repo.find_paginated(page=p, size=s)` → `repo.find_all(Pageable.of(p, s))`
- `repo.find_paginated(pageable=pg)` → `repo.find_all(pg)`

## v26.06.100 (2026-06-13)

### Fixed

- **`@conditional_on_bean(T)` / `@conditional_on_missing_bean(T)` ignored a bean registered
  as *exactly* `T`.** `ConditionEvaluator._has_bean_of_type` skipped any registration whose
  key was the queried `bean_type` itself (`if cls is bean_type or cls is exclude: continue`),
  counting only strict subclasses. Two consequences:
  - `@conditional_on_bean(T)` never matched a bean registered under exactly `T`. Concretely,
    an `HttpSecurity` bean (registered as `HttpSecurity`) did **not** satisfy
    `HttpSecurityFilterAutoConfiguration`'s `@conditional_on_bean(HttpSecurity)`, so the
    URL-authorization filter was never built and applications relying on the documented
    "register an `HttpSecurity` bean" path had no effective `HttpSecurityFilter`.
  - `@conditional_on_missing_bean(T)` failed to detect an exact-`T` user bean, so a custom
    override had to *subclass* `T` purely to be seen — registering a bean of exactly `T`
    silently left the framework default in place, producing two beans of the same type.

  `_has_bean_of_type` now counts an exact-type registration (`cls is bean_type or
  issubclass(cls, bean_type)`), matching Spring semantics and the sibling
  `_candidate_bean_groups` logic; the `exclude` (declaring-class) self-reference guard is
  unchanged. Regression tests added for both conditionals in
  `tests/context/test_condition_evaluator.py`. Full fast suite green (4715 passed; the only
  failures are pre-existing `pyotp`-not-installed IDP MFA tests, unrelated to this change).

---

## v26.06.99 (2026-06-12)

### Fixed

- **Admin bean-graph 500 on union / `TypeVar` beans.** The admin dashboard's
  `#bean-graph` view (and `/beans`, `/beans/{name}`) returned a 500 whenever a bean's
  registration key was not a plain class. The idiomatic `@bean def make_foo(self) -> Foo
  | None` is the common trigger: `typing.get_type_hints` preserves `Foo | None` as a
  `types.UnionType`, and the configuration processor registered that union object
  directly as a `_registrations` key. A `types.UnionType` (and `TypeVar`) has no
  `__name__`/`__qualname__`/`__module__`, so `BeansProvider`, which derived bean
  names/types straight from the key, raised
  `AttributeError: 'types.UnionType' object has no attribute '__name__'`. Notably this
  only surfaced *after* the v26.06.95 startup fix made union beans bootable. Fixed at
  three layers:
  - **Source** (`ApplicationContext._process_configurations`): a non-class return hint
    is no longer registered as a `_registrations` key — the concrete `type(result)`
    registration already backs single-bean resolution, so nothing is lost.
  - **Provider hardening** (`BeansProvider`): all bean-name / type-string derivation now
    goes through union/`TypeVar`-safe `_key_name` / `_key_qualname` helpers, so admin
    introspection never raises on an unusual registration key from any source.
  - **Backstop** (Starlette admin adapter): admin API handlers now convert any
    unexpected error into a logged, structured JSON 500 instead of a raw Starlette 500,
    so a single odd bean can never blank an entire dashboard view.
- **Admin bean-detail 500s on awkward bean metadata.** `/beans/{name}` additionally
  hardened against three reproduced crashes: generic-alias condition values
  (`@conditional_on_bean(list[str])`) are now coerced to JSON-serialisable strings; an
  `@conditional_on_class` `check()` that raises is reported as *not passed* rather than
  propagating; and a class-level descriptor whose `__get__` raises during the autowired
  field scan is skipped (mirroring the existing lifecycle-scan guard).
- **Stale `pyfly.__version__`.** `__version__` had drifted to `26.06.94` while the
  package shipped `26.06.98`, so the admin dashboard's `framework_version`, the CLI
  banner, generated SBOMs, and the admin static-asset cache-busting query all reported
  the wrong version. It now tracks the release version again.

Regression coverage drives the **real** `ApplicationContext`/`Container` (not the mocked
container the prior admin tests used, which is exactly why these 500s shipped):
`tests/context/test_bean_method_union_return.py` and
`tests/admin/test_beans_provider_realcontext.py`.

---

## v26.06.98 (2026-06-12)

### Added

- **Public health-indicator container scan: `pyfly.actuator.install_health_indicators`.**
  The scan that discovers `HealthIndicator` beans in a started `ApplicationContext` and
  registers them on a `HealthAggregator` existed only as private closures inside the
  FastAPI and Starlette `create_app` factories, each reaching into
  `container._registrations`. It is now a public, documented helper in
  `pyfly.actuator.wiring` (exported from `pyfly.actuator`, alongside
  `build_actuator_routes`) built on the container's public
  `registered_types()` / `get_registration()` surface, with an optional `groups=`
  parameter to assign probe-group membership to every scanned indicator. Both web
  adapters (actuator + admin paths) now delegate to it, and out-of-web-stack
  processes — e.g. EDA workers that serve `/actuator/health/*` from a standalone
  Starlette app — can wire indicators without copying framework internals.
  `HealthAggregator` also gains a public `has_indicator(name)` accessor.
  Tests in `tests/actuator/test_health_indicators_wiring.py`.

---

## v26.06.97 (2026-06-11)

### Fixed

- **Process-global, idempotent metric registration.** `MetricsRegistry` cached its
  Prometheus collectors in **per-instance** dicts (`self._counters`/`_histograms`/
  `_gauges`), but prometheus_client registers every `Counter`/`Histogram`/`Gauge` on the
  process-global default `REGISTRY` keyed by name. A second `MetricsRegistry` (e.g. a
  second `create_app()` in one pytest process) therefore re-created an already-registered
  collector and prometheus raised `ValueError: Duplicated timeseries in CollectorRegistry:
  pyfly_db_query_duration_seconds...`. The collector caches are now **module-level**
  (process-global), so get-or-create is idempotent across every `MetricsRegistry` in the
  process — matching prometheus's one-collector-per-name model. The global default registry
  is still used for `/metrics` exposition (production behavior unchanged). This retires the
  per-app `conftest` fixture workaround that downstream services carried to reset the
  registry between apps. Regression tests in `tests/observability/test_metrics_idempotent.py`.

---

## v26.06.96 (2026-06-10)

### Fixed

- **`Any` / `Any | None` parameters are no longer autowired.** A constructor or
  `@bean`-method parameter typed `Any` (e.g. `registry: Any = None`) or `Any | None`
  (e.g. `metrics: Any | None = None`) was resolved against the container, matching
  whatever bean was registered under `Any` (such as an `@bean ... -> Any` cache health
  indicator). That injected the wrong object, e.g. `'CacheHealthIndicator' object has
  no attribute 'counter'` landing in `RuleEngineService(metrics=...)`. `Any` is now
  treated like `type` — not injectable — so the parameter falls back to its default.
  Regression tests in `tests/container/test_any_not_injectable.py`.

---

## v26.06.95 (2026-06-10)

### Fixed

- **Union-safe bean-name derivation.** Registering a bean whose implementation type is
  a PEP 604 union (`X | Y`, a `types.UnionType`) crashed application startup with
  `AttributeError: 'types.UnionType' object has no attribute '__name__'`, surfaced as a
  `BeanCreationException` from `ApplicationContext.start()`. Default bean-name derivation
  now goes through a new union-safe `Registration.display_name`, which falls back to the
  union member names (then `str()`) when `impl_type` has no `__name__`. The same property
  is reused for scope-resolution error messages so they never raise either. Added
  regression tests in `tests/container/test_registration_display_name.py`.

---

## v26.06.94 (2026-06-10)

### Docs (parity initiative — final cross-cutting sweep)

- Refreshed `ROADMAP.md` from `v26.05.03` to `v26.06.93`, adding a "Production-readiness & parity
  hardening" summary of everything that landed across the `v26.06.78 → v26.06.93` wave (the real-backend
  integration-test foundation; the MongoDB production fix; the Postgres cache + RabbitMQ EDA adapters;
  durable orchestration/event-sourcing persistence; HTTP idempotency; exception converters; CQRS EDA→cache
  invalidation; real-transport client tests + grpc/websocket extras; notifications templates/opt-out/metrics;
  TOTP MFA; resilience config; httpx callbacks + webhook validators; plugin lifecycle; Git config backend;
  rule-engine completeness).
- Corrected two now-stale parity claims in `spring-comparison.md` (the EDA bus can switch to
  RabbitMQ/Redis-Streams/Postgres, not only Kafka; the cache supports a Postgres backend) and filled the
  Integration Testing links missing from the top-level `docs/index.md` / `docs/README.md`. A drift scan
  across all module/adapter docs confirmed the remaining references are accurate (the per-module docs were
  kept current as each capability shipped).

This release concludes the PyFly↔Spring-Boot parity initiative: real-backend integration tests, the missing
adapters, per-subsystem depth, and documentation are in place across the framework.

## v26.06.93 (2026-06-10)

### Added (rule engine completeness — parity initiative SP-13)

Brought the rule engine (the weakest subsystem, ~18% parity) to functional parity:

- **Rich operators**: added `between`, `contains`, `not_contains`, `starts_with`, `ends_with`, `exists`,
  `is_null`, `is_empty` (all None-safe) on top of the existing comparison/logical set.
- **Fluent builder DSL** (`pyfly.rule_engine.builder`): `field(...).<op>()`, `all_of/any_of/not_`,
  `set_action/increment_action/log_action`, and `rule(id)...build()` / `ruleset(...)...build()`.
- **Loading + validation**: `RuleSetLoader.from_json` (alongside YAML/dict) and a `RuleSetValidator` /
  `validate_ruleset` / `RuleValidationError` that catches duplicate ids, unknown operators, missing action
  targets, malformed `between`, empty `and`/`or`, and bad `not` arity.
- **Hexagonal port + service**: `RuleEnginePort` + `ActionHandler` SPI (`ports/outbound.py`) and a
  `RuleEngineService` facade (`evaluate`, async `evaluate_by_name` over the repository, save/get/list) with
  `pyfly_rule_*_total` metrics (evaluations/matched/actions-fired/errors) when a `MetricsRecorder` is present.
- **Pluggable action handlers**: `RuleEvaluator(action_handlers={...})` makes `call`/`calculate`/custom action
  types pluggable without subclassing (built-in `set`/`increment`/`log` preserved, additive).
- **Evaluation modes**: `EvaluationMode.ALL` (default) and `FIRST_MATCH` on `RuleSetEvaluator`, wired via
  `pyfly.rule-engine.mode`.
- End-to-end integration test + full `docs/modules/rule-engine.md` rewrite (operator reference, modes,
  builder, validation, service, handlers, metrics). Stateful forward-chaining remains out of scope by design.

## v26.06.92 (2026-06-10)

### Added / Fixed (config server backends — parity initiative SP-12)

- **Git-backed config backend**: `GitConfigBackend` (new `pyfly[config-server-git]` extra, GitPython) clones a
  config repo (works for local paths too), checks out a label/branch, and serves config from the working tree;
  `save()` commits locally; all blocking git work runs off the event loop. Selectable via
  `pyfly.config-server.backend.type=git` (+ `.git.uri`/`.git.label`), with a graceful filesystem fallback when
  GitPython is absent.
- **Tiered search-locations overlay**: `FilesystemConfigBackend(root, search_locations=[...])` merges matching
  config across multiple base directories (a common/core/domain convention — highest precedence first), wired
  via `pyfly.config-server.backend.search-locations`. Single-root behavior is unchanged.
- **ConfigClient real e2e test**: `ConfigClient` now accepts an injectable `http_client`, enabling a true
  round-trip test through `httpx.ASGITransport` → the Starlette config-server routes → backend, asserting the
  reverse-merge precedence (app+profile overrides application+default; inherited keys survive).
- **Fixes**: wired the backend-selection logic into the auto-config bean (it was previously dead code, so
  `backend.type`/`search-locations` were silently ignored); cleaned up the Git clone tempdir (atexit) and
  guarded concurrent clone with a lock; corrected an over-promising docstring/doc that implied shipped
  Consul/Vault backends. Docs updated.

## v26.06.91 (2026-06-10)

### Added (plugins parity — parity initiative SP-11)

- **Plugin lifecycle state model**: `PluginState` (LOADED/STARTED/STOPPED/FAILED) + a `PluginDescriptor`
  (state, loaded_at, last_state_change, failed_reason) tracked per plugin by the `PluginManager`.
- **Per-plugin lifecycle with dependency cascade**: `start_plugin(id)` starts the plugin's transitive
  dependencies first (skipping already-started ones); `stop_plugin(id)` stops its dependents first; a
  failing hook transitions the plugin to FAILED and raises a typed `PluginStartError`/`PluginStopError`.
  `get_plugin(id)` returns the descriptor.
- **Plugin exception hierarchy**: `PluginException` (over `PyFlyException`) + `PluginLoadError`,
  `PluginStartError`, `PluginStopError`, `PluginStateError` (`PluginResolutionError` now extends it).
- **`ExtensionRegistry.get_extension(point)`**: single highest-priority getter (raises clearly for an
  unknown/empty point) alongside the existing list getter.
- **`@plugin(name=, author=)`**: optional metadata fields (backward-compatible; `name` defaults to `id`).
- End-to-end multi-plugin lifecycle test + `PluginsAutoConfiguration` test + docs.

## v26.06.90 (2026-06-10)

### Added / Fixed / Tested (notifications completeness — parity initiative SP-10)

- **Template engine**: a `NotificationTemplateEngine` Protocol + `Jinja2TemplateEngine` (autoescaped)
  with render-then-send wired into `DefaultEmailService` — an injected engine renders `template_id`
  locally into `body_html`; without one the provider's native template routing (e.g. SendGrid Dynamic
  Templates) is used. New `pyfly[notifications]` extra (jinja2).
- **Per-channel opt-out**: a `NotificationPreferenceService` + `InMemoryPreferenceService`. Opt-out is
  enforced **per recipient across every address** — email `to`+`cc`+`bcc` and every push device token
  are checked and opted-out recipients are pruned so the provider never delivers to them; a `SUPPRESSED`
  result is returned only when *all* recipients opted out. Preference keys are normalized
  (case-insensitive email/token; SMS formatting stripped). *(Fixes an opt-out bypass where only the first
  recipient was checked — flagged by the automated commit security review.)*
- **Metrics**: the services emit `pyfly_notifications_sent_total` / `_failed_total` (labels channel,
  provider) and `_suppressed_total` (label channel) when a `MetricsRecorder` is present.
- **Tests**: a real SendGrid send-path behavior test (fake-http via the `_http` seam) and a real SMTP test
  running `SmtpEmailProvider` against an in-process `aiosmtpd` (replacing the prior MIME-reimplementing
  test). Docs updated.

## v26.06.89 (2026-06-10)

### Added / Tested (client subsystem maturation — parity initiative SP-9)

- **Real-transport tests for every protocol client** (previously builder-field-only): `HttpxClientAdapter`
  and `GraphQLClient`/`SoapClient` via `respx` (real httpx wire calls + envelope/error-path assertions);
  `WebSocketClient` against a live in-process `websockets.serve` echo server; `GrpcClientBuilder.channel()`
  against an in-process `grpc.aio` server with a generic unary-unary handler (no proto codegen).
- **New extras** `pyfly[grpc]` (grpcio) and `pyfly[websocket]` (websockets), folded into `full`. The
  `GrpcClientBuilder` and `WebSocketClientBuilder` are now auto-wired as beans when their library is present
  (`@conditional_on_class`), with `GrpcClientBuilder` reading `pyfly.client.grpc.target`.
- **Docs**: documented the GraphQL / WebSocket / gRPC / SOAP protocol clients (wire methods, builders,
  required extras) in `client.md` — they were public+exported but undocumented.

## v26.06.88 (2026-06-09)

### Added / Fixed / Tested (web + CQRS — parity initiative SP-8)

- **HTTP idempotency** (Java-parity enterprise capability): a new `IdempotencyWebFilter` (opt-in via
  `pyfly.web.idempotency.enabled`) replays the stored response for repeat mutating requests carrying the
  same `Idempotency-Key` header (keyed by method+path+key, `Idempotency-Replayed: true` on replay,
  `pyfly.web.idempotency.ttl-seconds` TTL). It does NOT cache 5xx (so retries re-execute), passes
  streaming responses through uncached, and a handler can opt out with `@disable_idempotency`.
- **Exception converters**: added the Python-relevant set to the conversion chain — SQLAlchemy
  `IntegrityError` → 409, httpx errors → 502 (504 on timeout), open circuit breaker → 503 — all
  lazy-loaded (active only when the library is installed) and auto-discovered.
- **CQRS cache/event bridges**: `QueryCacheAdapter` is now the single `:cqrs:` prefix layer (fixing a
  double-prefix that silently broke cache invalidation); the `EdaCacheInvalidationBridge` now actually
  evicts bus-cached query results in response to domain events on the `pyfly.eda` bus (verified
  end-to-end), and the command bus honors `@publish_domain_event(destination=...)`. Replaced fake-only
  coverage with real `InMemoryCache` + real in-memory-EDA tests.
- **Tests**: live-socket smoke tests for the Uvicorn + Hypercorn servers (Granian deferred — its
  thread-pool `serve_async` can't install signal handlers in-process), real WebSocket + SSE end-to-end
  tests via `TestClient`/ASGI transport, and OAuth2/HttpSecurity filter chain tests. Docs updated.

## v26.06.87 (2026-06-09)

### Added / Tested (security & IDP depth — parity initiative SP-7)

- **IDP provider test depth.** Real behavior tests for the previously-untested `AzureAdIdpAdapter`
  (was zero coverage) and an expanded `AwsCognitoIdpAdapter` suite (via its `client=` injection seam),
  each exercising the real request/response code paths against fake httpx/boto3 clients. New
  real-Redis integration test for `RedisSessionStore` (round-trips a `SecurityContext` through the
  type-tagged serialization + TTL expiry).
- **`IdpAdapter` port extended toward Java parity**: `get_user_info(access_token)`,
  `register_user(user, password)` (public self-registration), `get_roles(user_id)`, and TOTP MFA
  (`mfa_challenge` / `mfa_verify`). `InternalDbIdpAdapter` fully implements MFA via **pyotp** — when a
  user has MFA enabled, `login()` returns `mfa_required=True` + a single-use challenge (no token
  issued) until `mfa_verify` succeeds; this wires the previously-dead `MfaChallenge` / `mfa_required`
  DTOs. Keycloak/Cognito/Azure implement userinfo/roles/register and raise a clear `NotImplementedError`
  for `mfa_*` (those providers manage MFA natively).
- New per-provider extras: `pyfly[idp-cognito]` (boto3), `pyfly[idp-azure]` / `pyfly[idp-keycloak]`
  (httpx); `pyotp` added to the `security` extra. Docs updated (`idp.md`).

> Note: a live Keycloak testcontainer integration test is deferred (heavy realm bootstrap); the
> Keycloak adapter is covered by fake-httpx behavior tests. `listSessions`/`revokeSession`/`createScope`
> are intentionally deferred to the session registry / authorization server.

## v26.06.86 (2026-06-09)

### Added / Fixed (resilience config + callbacks/webhooks production-readiness — parity initiative SP-6)

- **Resilience config layer.** The `pyfly.resilience.*` config keys the docs advertised now actually work:
  a new `ResilienceRegistry` materializes named `CircuitBreaker` / `RateLimiter` / `Bulkhead` /
  `TimeLimiter` instances from `pyfly.resilience.{circuit-breaker,rate-limiter,bulkhead,time-limiter}.<name>.<param>`
  (Resilience4j-style), injectable and looked up by name. Fixed the docs (`RateLimiter`/`Bulkhead` use
  `threading.Lock`, not `asyncio.Lock`).
- **Callbacks actually deliver.** Replaced the shipped **no-op** callback sender (outbound callbacks
  silently did nothing) with a real `httpx`-backed `HttpSender`, auto-wired when the `[client]` extra is
  present, wrapped in a `pyfly.resilience` circuit breaker + per-request timeout. HMAC signing
  (`X-Pyfly-Signature`) and the SSRF authorized-domains allowlist are documented. respx round-trip tests.
- **Webhook idempotency is now distributable.** New `RedisWebhookEventStore` (SETNX/TTL) selectable via
  `pyfly.webhooks.idempotency.provider=redis`, so dedup survives restarts and is shared across workers
  (fixed a bug where the provider could never be selected — the config param was map-injected, not the
  `Config`). New provider-specific signature validators: `StripeSignatureValidator` (`t=`/`v1=` HMAC with
  replay window), `GitHubSignatureValidator`, and a standalone `TwilioSignatureValidator` (URL/param-based).

## v26.06.85 (2026-06-09)

### Added / Fixed (durable adapters wave — parity initiative SP-5)

- **Orchestration persistence is now durable + config-selectable.** `pyfly.transactional.persistence.provider`
  ∈ `memory` (default) | `redis` | `sqlalchemy` | `cache` chooses where orchestration execution state is
  stored (previously only in-memory was auto-wired). Fixed the `CachePersistenceProvider` — it kept a
  non-durable in-process index and called a non-existent `set()` method; it now uses the `CacheAdapter`
  port correctly and enumerates state from the cache backend, so it is durable across processes/restarts.
- **Event sourcing durability.** New `SqlAlchemySnapshotStore` (table `pyfly_snapshots`, sequence-guarded
  upsert) and config-selectable event/snapshot stores (`pyfly.eventsourcing.store.provider` /
  `…snapshot.provider` = `memory` | `sqlalchemy`). New `EventSourcingPublisher` bridges stored events onto
  the `pyfly.eda` bus when an `EventPublisher` is present (`pyfly.eventsourcing.eda.destination`). Fixed a
  timezone bug in `SqlAlchemyEventStore.append` for asyncpg, and added a real-Postgres integration test
  covering append/load/stream_all/latest_version + snapshots.
- **PostgreSQL cache adapter** (`PostgresCacheAdapter`, parity with Java `PostgresCacheAdapter`): a durable
  SQL cache (`pyfly_cache_entries`, BYTEA value, `TIMESTAMPTZ` expiry, `ON CONFLICT` upsert, LIKE-prefix
  evict) selectable via `pyfly.cache.provider=postgres` / `pyfly.cache.postgres.url`.
- Real-backend (testcontainers) integration tests for all of the above (orchestration Redis/Postgres,
  event-store/snapshot Postgres, Postgres cache), plus unit coverage and docs.

> Note: a fully durable SQL transactional **outbox** with a relay loop (replacing the in-memory outbox) is
> deferred to a later pass; the snapshot store + EDA publisher bridge land the core durability + integration.

## v26.06.84 (2026-06-09)

### Added

- `pyfly test/lint/format/typecheck` — thin wrappers over pytest/ruff/mypy that honor the project's config and mirror the tool's exit code.
- `pyfly add/remove <feature>` and `pyfly features` — manage PyFly feature extras in an existing project's `pyproject.toml`.
- `pyfly build wheel|sdist|info|image` — package the app (uv build), stamp `build-info.json`, or build an OCI image (Cloud Native Buildpacks `pack`, or Docker).
- `pyfly completion bash|zsh|fish` — print the shell completion script; `pyfly upgrade` — upgrade the installed package.
- `pyfly plugins` — discover/list third-party CLI subcommands published under the `pyfly.cli_plugins` entry-point group (auto-registered on the root CLI).

---

## v26.06.83 (2026-06-09)

### Added

- `pyfly routes/beans/env/health/metrics/conditions` — app-context introspection, offline (boots the app) or against a running app via `--url`, with `--json`.
- `pyfly actuator <endpoint> --url ...` — query any actuator endpoint of a running app.
- `pyfly shell` — interactive REPL with the booted application context (`ctx`, `container`, `bean()`); `-c` runs one statement.
- `pyfly openapi` — export the application's OpenAPI schema (`--format json|yaml`, `-o`).

## v26.06.82 (2026-06-09)

### Fixed / Tested (data fidelity — parity initiative SP-4)

- **MongoDB now works against a real server.** `beanie>=2.1` dropped Motor for pymongo's native
  async driver; PyFly was still building a Motor `AsyncIOMotorClient`, which crashed Beanie's
  `init_beanie` against a real MongoDB (`append_metadata`). Switched the production client to
  `pymongo.AsyncMongoClient` (auto-config + initializer), fixed `@transactional`'s Mongo arm
  (pymongo's `start_session()` is synchronous — removed an erroneous `await`), and dropped `motor`
  from the `data-document` extra. *(Previously only ever exercised against the mongomock fake.)*
- **Real-backend repository integration tests** (testcontainers): the SQLAlchemy `Repository` now
  runs against real **Postgres** (UUID PK, `TIMESTAMPTZ`, `ILIKE`, pagination, specifications,
  soft-delete — paths aiosqlite can't faithfully exercise), and `MongoRepository` against real
  **MongoDB** (CRUD, pagination, `$regex`, batch ops).
- **DB-query metrics** — a new `SqlAlchemyQueryMetrics` adapter (parity with Java `R2dbcMetrics`)
  records `pyfly_db_query_duration_seconds`, `pyfly_db_queries_total`, and
  `pyfly_db_query_errors_total` (labelled by `operation`) via SQLAlchemy cursor-execute listeners,
  auto-enabled when the observability `MetricsRecorder` is present.
- **Health/lifecycle unit tests** — `SqlAlchemyHealthIndicator` UP/DOWN and `EngineLifecycle`
  `ddl-auto` create/none/create-drop, with real create/drop verification.
- **Docs** — `data.md`: `find_all_paged` → `find_paginated`; documented the health indicator and the
  new DB-query metrics.

> Note: the optional health-status→metrics gauge bridge (parity with Java `HealthMetricsBridge`) is
> deferred to a later observability pass (it needs an auto-refresh/scrape mechanism).

## v26.06.81 (2026-06-09)

### Added / Tested (EDA broker correctness — parity initiative SP-3)

- **EDA** — new `RabbitMqEventBus` adapter (aio-pika) implementing the `EventPublisher` port, at
  parity with the Java `eda-rabbitmq` module: DIRECT-exchange routing by `destination`, dispatch by
  `event_type` glob, and **at-least-once delivery** (manual ack on success, reject-with-requeue on
  handler failure — matching the Redis Streams and Postgres buses). Wired into auto-config via
  `pyfly.eda.provider=rabbitmq` (`pyfly.eda.rabbitmq.url` / `exchange-name`).
- **EDA / messaging** — real-backend (testcontainers) round-trip integration tests for every event
  bus (Kafka, Redis Streams, Postgres, RabbitMQ) and both message brokers (Kafka, RabbitMQ),
  including the subscribe-after-start lifecycle; previously these were validated only against mocks.
- **EDA / messaging** — parametrized `detect_provider()` coverage (incl. the new rabbitmq case).
- **EDA** — `RedisStreamsEventBus.stop()` now uses `aclose()` (the deprecated `close()` is removed).
- **Docs** — `events.md` no longer documents the non-existent `EventConsumer` protocol, labels all
  implemented buses, and documents the provider/config keys; `redis.md` cache-doc errors fixed
  (redis 7.4+, `backend=` decorator args, `InMemoryCache` not `MemoryCacheAdapter`).

## v26.06.80 (2026-06-09)

### Added

- `pyfly generate` (alias `g`) command family: scaffold controllers, services, repositories, entities, DTOs, aggregates, CQRS commands/queries with handlers, domain events with listeners, sagas, scheduled jobs, shell commands, a database migration passthrough, and a composite `resource` CRUD stack. Supports `--dry-run` and `--force`.
- `pyfly.app.archetype` is now recorded in generated `pyfly.yaml` so generators emit archetype-appropriate code.
- `pyfly run` gains `--profile/-p`, `-D/--define KEY=VALUE` (config overrides), `--env KEY=VALUE`, `--debug` (debug logging), and `--watch` (extra reload dirs).
- `pyfly db` gains `current`, `history`, `show`, `heads`, `revision`, `stamp`, `merge`, and `reset`.
- `pyfly new` gains `--list` (show archetypes/features), `--git` (init repo), and `--no-input` (CI-friendly).

## v26.06.79 (2026-06-09)

### Tested / Added (adapter quick wins — parity initiative SP-2)

Building on the SP-1 integration foundation, the first wave of real-backend coverage + small
adapter gaps:

- **Cache** — a real-Redis integration test for `RedisCacheAdapter` exercising the paths mocks
  can't reach: SCAN-based `evict_by_prefix`/`get_keys`, `SET NX` `put_if_absent`, real TTL
  expiry, `FLUSHDB` `clear`, and the `PING` on `start()`.
- **ECM** — `AzureBlobStorageAdapter` gains a `service=` constructor injection seam (mirroring
  `AwsS3StorageAdapter`'s `client=`), with a full behavior test of upload/download/delete against
  a fake `BlobServiceClient` (previously the only storage adapter with zero behavior coverage).
- **ECM** — new optional-dependency extras `ecm-aws` (`boto3`) and `ecm-azure`
  (`azure-storage-blob`), so the S3/Azure adapters install cleanly instead of raising at runtime;
  both folded into the `full` extra.
- **ECM** — the Logalty behavior test no longer imports `httpx` at module top level
  (`pytest.importorskip`), so it can never break base-suite collection when `httpx` is absent.

## v26.06.78 (2026-06-09)

### Tested (real-backend integration foundation — parity initiative SP-1)

The foundation for testing every adapter against a *real* backend (testcontainers) so "it works"
is provable, not assumed — the first sub-project of the PyFly↔Spring-Boot hexagonal-parity drive.

- **pytest markers** — `integration` and `docker` are registered; the default/fast suite excludes
  integration (`addopts = -m 'not integration'`), and everything under `tests/integration/` is
  auto-marked. Run the real-backend suite with `pytest -m integration`.
- **Backend fixtures** — session-scoped `mysql_url` / `mongo_url` / `kafka_url` / `amqp_url` (alongside
  the existing `redis_url` / `pg_url`), each starting a testcontainer or honoring a `PYFLY_IT_*` env
  override so a `docker compose up` stack works too. Added a `rabbitmq_container()` helper and a
  RabbitMQ `pyfly_config_for` mapping; `pika` added to the `testcontainers` extra (its
  `RabbitMqContainer` readiness probe needs it).
- **Fail-hard gate** — `PYFLY_INTEGRATION_REQUIRE_DOCKER=1` flips a missing-backend *skip* into a
  *failure* so it cannot masquerade as passing. Used by the new CI `integration` job (manual
  dispatch + nightly; **not** a PR merge gate — the fast unit suite remains the gate).
- **Smoke tests** — real round-trip coverage for the Mongo / Kafka / RabbitMQ fixtures.
- **Local DX** — `docker-compose.yml` (Postgres/MySQL/Redis/MongoDB/Kafka/RabbitMQ/Keycloak) and a
  `docs/modules/integration-testing.md` contributor guide.

## v26.06.77 (2026-06-08)

### Docs (feature sync — v26.06.57-76 are now documented)

A sweep bringing the docs (and the companion plugin skills) in line with everything shipped since
v26.06.57, verified key-by-key against the source:

- **Scheduling** — distributed-lock providers (`pyfly.scheduling.lock.provider` = none|memory|redis|
  **postgres** advisory lock) and the pluggable executor (`pyfly.scheduling.executor.type` =
  asyncio|thread).
- **Session** — concurrency registry backends (`pyfly.session.concurrency.registry` = memory|redis|
  **postgres**).
- **Security** — persistent OAuth2 token store (`pyfly.security.oauth2.token-store.provider` =
  memory|redis|postgres) for multi-instance auth servers.
- **Config** — `Config.reload_from_sources()` + `POST /actuator/refresh` now re-reads config files.
- **Data/CLI** — run-on-startup Alembic migrations (`pyfly.data.relational.migrations.enabled`).
- **Web** — access-log opt-out (`pyfly.web.request-logging.enabled`).
- **Observability** — the `MetricsRecorder` port + `NoOpMetricsRecorder`.
- **DI** — the public container SPI (`register_instance` / `contains_type` / `get_registration` /
  `registered_types` / `reset_instance`).
- Fixed the broken `@mongo_transactional(client)` example in the MongoDB adapter doc and the
  stale `/actuator/refresh` description (now reflect the unified `@transactional` + config reload).

## v26.06.76 (2026-06-08)

### Tested (data — MongoDB query/projection execution coverage)

Closes the last audit test-depth gaps for the document repository. The Mongo query compiler and
projections were previously only smoke-tested (clause construction / return-type acceptance);
`tests/data/test_mongo_query_execution.py` now EXECUTES them against a real (mongomock) collection
and asserts results: every comparison operator (`greater_than`/`_equal`, `less_than`, `between`,
`in`, `containing` case-insensitive, `order_by` desc, `count_by`) end-to-end, and projection
queries returning the field-subset (`SimpleNamespace`, non-projected fields absent) rather than full
documents.

## v26.06.75 (2026-06-07)

### Changed (data — unified `@transactional` for every backend)

There is now **one** `@transactional` annotation for both relational and document services,
imported from `pyfly.data` (Spring's uniform-annotation model). It dispatches at call time to the
transaction manager the service exposes:

- relational `async_sessionmaker` on `self._session_factory` → SQLAlchemy transaction (propagation,
  isolation, read-only, `rollback_for`/`no_rollback_for`, repository session patching);
- MongoDB client on `self._motor_client` → Mongo session + transaction (session injected as the
  `session` kwarg, commit/abort with `rollback_for`/`no_rollback_for` parity).

The decorator is backend-neutral (`pyfly.data.transactional`) and imports neither SQLAlchemy nor
Motor at module scope; each backend supplies a lazily-imported runner (`run_relational_transaction`
/ `run_mongo_transaction`). `from pyfly.data.relational.sqlalchemy import transactional` still works
(same object); **`mongo_transactional` is now a deprecated alias** of `@transactional`.

### Fixed / tested

- The MongoDB transaction path — previously **completely untested** — now has behavior tests
  (commit, abort on `rollback_for`, commit-and-re-raise on `no_rollback_for`, session injection,
  missing-client error) and gained `rollback_for`/`no_rollback_for` parity with relational.
- Relational isolation is now verified (a test asserts the `isolation_level` execution option
  actually reaches the session — previously only the enum/metadata were checked).
- Docs (`data.md`, `data-document.md`) + the companion `implement-data-repository` skill updated to
  teach the single annotation; the doc's broken `@mongo_transactional(client)` example is corrected.

## v26.06.74 (2026-06-07)

### Docs (data — query-mechanism decision guide + Spring-Data parity matrix)

Following a full Spring-Data parity audit (CrudRepository / Pageable / derived queries / @query /
Specifications / Query-by-Example, relational **and** document — all present and behavior-tested),
`docs/modules/data.md` gains two teaching sections so users know **when** to use each tool and
where the boundaries are:

- **Choosing a Query Mechanism** — a decision table for derived methods vs `@query` vs
  Specifications vs Query-by-Example (and when *not* to use each), plus how `Pageable`/`Sort`
  layer on top.
- **Spring Data Parity & Current Limitations** — a relational-vs-document capability matrix
  (soft-delete, optimistic locking, auditing, transactions differ by backend) and an explicit list
  of Spring features **not yet** implemented (`@Modifying` bulk writes, `Slice`, DTO/open
  projections, the `StartingWith`/`IgnoreCase`/`Top<N>` derived keywords, etc.) — so the docs set
  accurate expectations rather than implying parity that isn't there.

The companion plugin's `implement-data-repository` skill gains the same decision table + capability
matrix + limitations (verified against the source: every cited symbol and operator exists).

## v26.06.73 (2026-06-07)

### Changed (benchmarks — rigor overhaul)

A critical audit of `benchmarks/run.py` to measure what actually matters and keep ratios stable:

- **Baseline de-inflated.** The old "bare Starlette ~436µs/req" was ~99% `TestClient`/httpx
  round-trip artifact. Request benchmarks now drive the ASGI app **directly** (one event loop,
  no httpx) — real bare-ASGI handling is **~5µs/req**. PyFly's filter-chain overhead is now
  reported as an **absolute ~+44µs/req** over that real base (not a % of an inflated number);
  the TestClient cost is called out and excluded.
- **DI coverage expanded** to transient with 1/3/5/10 dependencies + nested depth-1/3/5 graphs —
  the data shows resolution is **linear** in both width (~+0.4µs/cached dependency) and depth
  (~+2.7µs/node, the transient-construction rate), with no superlinear or hidden per-bean cost.
- **Request overhead reconciles.** The +~44µs is the sum of all **seven** default filters
  (including the default-on `MetricsFilter` + `HttpExchangeRecorderFilter`, not just the explicit
  web filters); the README per-filter decomposition sums to it, and the zero-filter chain
  machinery is confirmed free (+0.2µs vs bare ASGI).
- **Dependency baselines labelled.** `pydantic v2 model_dump_json` is tagged `[dep]` (measures
  Pydantic, not PyFly); bare Starlette is tagged `[base]`.
- **Naming fixed.** `TransactionIdFilter` is documented as an MDC-style `X-Transaction-Id`
  correlation id — explicitly **not** declarative `@Transactional` transaction management.
- **Measurement reliability.** Warmup + 9 timed runs with the GC disabled during measurement;
  reports median µs/op, best, p99, and run-to-run spread (`±%`, observed ~1–3%). The access log
  (sink-dependent I/O) is excluded from the CPU number and documented separately.

## v26.06.72 (2026-06-07)

### Added (observability — metrics recording port)

- **`MetricsRecorder`** protocol port (`pyfly.observability`) — the abstraction instrumentation
  depends on, so code is not hard-coupled to Prometheus. `MetricsRegistry` is now a nominal
  `MetricsRecorder` (the Prometheus adapter), and **`NoOpMetricsRecorder`** is a dependency-free
  adapter for tests and metrics-disabled deployments (every metric op is an inert no-op handle).
  (Tracing exporters were already config-swappable via `pyfly.observability.tracing.exporter`;
  a full multi-backend metrics abstraction would be YAGNI, so this stays a lightweight port + a
  real second adapter.)

## v26.06.71 (2026-06-07)

### Added (tests — behavior coverage for external adapters)

Closes the audit gap where several external adapters were only wiring/`isinstance`-tested. Added
**42 mocked-I/O behavior tests** (no network/Docker) asserting both the outbound request shape
(URL, verb, payload, auth headers) and the response→domain parsing, for:

- **Notifications**: `ResendEmailProvider`, `TwilioSmsProvider`, `FirebasePushProvider`.
- **ECM e-signature**: `DocuSignESignatureAdapter`, `AdobeSignESignatureAdapter`, `LogaltyESignatureAdapter`.
- **ECM storage**: `AwsS3StorageAdapter` (fake injected boto3 client).
- **IDP**: `KeycloakIdpAdapter`.

Each covers happy-path, error/non-2xx mapping, and key edge cases (sender precedence, attachment
encoding, multi-token partial success, status mapping, etc.).

## v26.06.70 (2026-06-07)

### Performance (notifications/ECM — pooled outbound HTTP clients)

The SendGrid/Resend/Twilio/Firebase notification providers and the DocuSign/Adobe Sign/Logalty
e-signature adapters built a **new `httpx.AsyncClient` per call** (no connection reuse). They now
keep one long-lived, lazily-created client (connection pool reused across calls) and close it on
shutdown via new `start()`/`stop()` lifecycle methods. A shared `PooledHttpClient` async-context
wrapper keeps the existing `async with await self._client()` call sites unchanged while reusing
the pooled client (it does not close on exit). Found by the ports/adapters audit.

## v26.06.69 (2026-06-07)

### Added (OAuth2 — persistent token stores; fixes a multi-instance production blocker)

The OAuth2 authorization server's `TokenStore` was in-memory only, so refresh tokens were lost
on restart and revocation didn't propagate across instances. It is now pluggable via
`pyfly.security.oauth2.token-store.provider`:

- **`RedisTokenStore`** (`provider=redis`) — JSON values with a TTL set to the refresh-token
  lifetime (expired tokens self-evict); fast cross-instance revocation.
- **`PostgresTokenStore`** (`provider=postgres`) — durable, auditable token rows; lazy
  idempotent table creation; table name validated against injection.
- `memory` (default) keeps `InMemoryTokenStore` for dev/test.

Hexagonal: the Redis client / SQLAlchemy engine are obtained in the composition root and
injected; the adapters import no driver at module scope. Both validated against **real Redis
and real Postgres** (testcontainers: store/find/upsert/revoke).

## v26.06.68 (2026-06-07)

### Added (session — Postgres SessionRegistry; Postgres parity)

- **`PostgresSessionRegistry`** (`pyfly.session.adapters.postgres_registry`) — a durable,
  queryable, cross-process session-concurrency registry backed by a Postgres table
  (`session_id` PK, `principal`, `created_at`), selected via
  `pyfly.session.concurrency.registry=postgres`. Lets relational-only deployments run clustered
  `maximumSessions` control with **no Redis** (the user's "postgres, not just redis"). The table
  is created lazily and idempotently; the table name is validated against injection. Hexagonal:
  the SQLAlchemy `AsyncEngine` is resolved lazily and injected by the composition root; the
  adapter imports no SQLAlchemy at module scope. Validated against **real Postgres**
  (testcontainers: upsert, oldest-first ordering, count, deregister).
- **`SessionRegistry`** is now exported from `pyfly.session.ports` alongside `SessionStore`
  (consistency fix from the audit).

## v26.06.67 (2026-06-07)

### Added (scheduling — pluggable task executor; fixes a weak default)

- The `TaskScheduler`'s executor is now selectable via `pyfly.scheduling.executor.type`
  (`asyncio`, default — in-loop tasks; or `thread` — offload blocking jobs to a pool of
  `pyfly.scheduling.executor.max-workers`, default 4). The `ThreadPoolTaskExecutor` already
  existed and was tested but was never reachable through configuration — the auto-config
  hardcoded `AsyncIOTaskExecutor`. Found by the ports/adapters audit (weak default).

## v26.06.66 (2026-06-07)

### Added (distributed lock — Postgres advisory-lock adapter; Postgres parity)

- **`PostgresAdvisoryLock`** (`pyfly.scheduling.adapters.postgres_lock`) — a `DistributedLock`
  backed by Postgres `pg_try_advisory_lock`/`pg_advisory_unlock`, selected via
  `pyfly.scheduling.lock.provider=postgres`. Cluster-safe `@scheduled(lock=...)` coordination
  with **no extra infrastructure** for apps already on Postgres (no Redis required) — the user's
  "postgres, not just redis". Session-level advisory locks hold their connection from acquire to
  release; a crashed instance drops the connection and Postgres auto-releases the lock (the
  crash-safety mechanism in lieu of a TTL).
- Hexagonal: the SQLAlchemy `AsyncEngine` is resolved lazily and injected by the composition
  root; the adapter imports no SQLAlchemy at module scope. Validated against **real Postgres**
  (testcontainers integration test: cross-connection contention).

## v26.06.65 (2026-06-07)

### Fixed (hexagonal — httpx adapter import leak)

- **`HttpxClientAdapter`** no longer imports `httpx` at module scope — the import is now lazy
  (inside the constructor, under `TYPE_CHECKING` for annotations). Found by the framework-wide
  ports/adapters audit: it was the only adapter that broke hexagonal discipline (importing its
  third-party driver outside the composition root, so the module failed to import without the
  `http` extra). Now the module imports cleanly without httpx; only the composition root that
  selects this adapter triggers the import.

## v26.06.64 (2026-06-07)

### Performance (web — per-request footprint)

Profiling the filter chain showed the chain *machinery* is essentially free (the middleware
with zero filters measures within noise of bare Starlette) — the ~22% overhead vs bare
Starlette is entirely the per-filter features, dominated by the per-request access log (~38µs).

- **Access logging is now opt-out** via `pyfly.web.request-logging.enabled` (default `true`).
  Disabling it drops ~38µs/request (overhead ~22% → ~13%) for latency-sensitive services.
- **`SecurityHeadersFilter`** now precomputes its encoded header tuples once and bulk-appends
  them to `response.raw_headers`, instead of N `MutableHeaders` setitems per request.
- `benchmarks/README.md` documents the full per-filter footprint decomposition.

## v26.06.63 (2026-06-07)

### Performance (DI container — cached constructor plan)

The container now parses each constructor's injection plan **once** (cached on the
`Registration`) instead of calling `typing.get_type_hints` + `inspect.signature` on every
resolution, and `_resolve_param` computes `get_origin` once per parameter with a fast path
for plain-class dependencies. Singleton resolution (already cached) is unchanged, but
**transient bean resolution with dependencies is ~5.3x faster** (~15.6µs → ~2.9µs per resolve;
~64K → ~342K ops/s on the benchmark machine). The residual cost is the irreducible per-resolve
dependency resolution + object construction. Behavior is unchanged (182 container tests green);
`benchmarks/README.md` updated with the new numbers.

## v26.06.62 (2026-06-07)

### Added (hardening — benchmarks + Redis integration tests)

- **`benchmarks/`** — a dependency-free micro-benchmark harness (`uv run python benchmarks/run.py`)
  measuring DI container resolution (singleton/transient/with-deps), Pydantic serialization, and
  the PyFly filter-chain request overhead vs bare Starlette. Surfaces regressions and quantifies
  overhead (e.g. cached singleton resolve ~5.3M ops/s; filter chain ~+26% over bare Starlette;
  transient-with-deps reveals per-resolve `get_type_hints` as a future optimization).
- **`tests/integration/`** — Redis integration tests (testcontainers, `@requires_docker`) that
  exercise `RedisDistributedLock` (SET NX PX, owner-token Lua release, TTL expiry) and
  `RedisSessionRegistry` (sorted-set oldest-first) against a **real Redis**, not fakes.

## v26.06.61 (2026-06-07)

### Added (data — run-on-startup database migrations)

- **`MigrationRunner`** + **`MigrationAutoConfiguration`** — when
  `pyfly.data.relational.migrations.enabled=true`, pyfly applies `alembic upgrade head` on
  startup (Spring Boot Flyway-style auto-migrate), reusing the project's existing Alembic
  environment (`alembic.ini` + `alembic/env.py` from `pyfly db init`) and migrating the same
  datasource as the app. The upgrade runs in a worker thread so the generated async `env.py`
  (which calls `asyncio.run`) isn't nested in the running loop; if `alembic.ini` is absent it
  logs a warning and skips rather than failing startup.
- Config: `pyfly.data.relational.migrations.{enabled,config,revision}`.

## v26.06.60 (2026-06-07)

### Fixed (auto-configuration discovery)

- **Session concurrency control now actually auto-wires.** `SessionConcurrencyAutoConfiguration`
  (v26.06.55) was missing its `pyfly.auto_configuration` entry point, so it was never discovered
  at startup and the `SessionConcurrencyController` bean was never created. Added the entry point.

### Added (guardrail)

- A test that AST-scans every `@auto_configuration` class and asserts each is reachable via an
  entry point — so a forgotten entry point fails CI instead of silently disabling a feature.

## v26.06.59 (2026-06-07)

### Added (distributed primitives — Redis adapters, hexagonal)

The clustering features shipped in v26.06.53/55 now have real cross-process backends. All
adapters are hexagonal — the async Redis client is injected; **no adapter imports redis**, and
the only gated lazy ``import redis.asyncio`` lives in the auto-config composition roots:

- **`RedisDistributedLock`** (`pyfly.scheduling.adapters.redis_lock`) — `SET NX PX` acquire +
  owner-token compare-and-delete release (an instance only releases a lock it still owns).
  Selected via `pyfly.scheduling.lock.provider=redis`.
- **`InProcessDistributedLock`** (`pyfly.scheduling`) — real single-process mutual exclusion
  with TTL self-heal (`provider=memory`); `none` (default) stays the no-op `LocalLock`.
- **`RedisSessionRegistry`** (`pyfly.session.adapters.redis_registry`) — a sorted set per
  principal (oldest-first), for cross-process session concurrency control. Selected via
  `pyfly.session.concurrency.registry=redis`.

Verified by an adversarial review against the installed redis-py (signatures + token/ordering
semantics) — `@scheduled(lock=...)` and `maximumSessions` now actually coordinate across a cluster.

## v26.06.58 (2026-06-07)

### Added (config — runtime reload, completing @RefreshScope)

- **`Config.reload_from_sources()`** — re-reads the original config files/profiles (the exact
  merge `from_sources` performed) and atomically swaps in the result, so file/profile changes
  are picked up at runtime. Returns `False` (no-op) for dict-constructed configs. `get()` reads
  a single atomically-rebound dict, so concurrent readers always see a consistent snapshot.
- **`ContextRefresher.refresh()`** now reloads config first, so a refresh (or
  `POST /actuator/refresh`) rebuilds refresh-scoped and `@config_properties` beans against the
  freshly-read config — not just the live environment. This closes the v26.06.52 follow-up.

## v26.06.57 (2026-06-07)

### Added (container — public registration/introspection SPI)

Promotes the previously-internal `Container._registrations` mutation pattern to a supported
public API (no more reaching into registration internals across modules):

- **`register_instance(cls, instance, *, name="")`** — register an already-constructed object
  as a singleton bean (Spring's `registerSingleton`).
- **`contains_type(cls)`**, **`get_registration(cls)`**, **`registered_types()`** — read-only
  introspection.
- **`reset_instance(cls)`** — drop a singleton's cached instance so it rebuilds on next resolve.

`ApplicationContext`, test slices, and `ContextRefresher` now use this SPI instead of
mutating `_registrations` directly.

## v26.06.56 (2026-06-07)

### Docs (parity documentation for v26.06.37–55)

Documented every feature shipped in v26.06.37–55 across 14 docs files (verified — all
referenced imports/config keys resolve against the released source):

- **dependency-injection**: custom-scope SPI, `@RefreshScope`, `Scope.SESSION`,
  `@conditional_on_single_candidate` / `@conditional_on_web_application` / `@conditional_on_resource`
- **security**: full method-security SpEL, role hierarchy, OAuth2 PKCE
- **observability**: OpenTelemetry distributed-trace propagation
- **configuration**: profile boolean expressions (`& | ! ()`)
- **events**: injectable `ApplicationEventPublisher` + arbitrary domain events
- **caching**: `@cacheable` condition / unless
- **resilience**: `@retry` jitter, circuit-breaker failure-rate window & half-open tuning
- **scheduling**: `@scheduled` time zones + distributed lock
- **messaging**: `@message_listener` retry + dead-letter routing
- **data-relational**: multiple named datasources
- **testing**: functional test slices
- **session**: session concurrency control
- **actuator**: `POST /actuator/refresh`
- **spring-comparison**: parity rows for all of the above (and corrected stale resilience API examples)

## v26.06.55 (2026-06-07)

### Added (session — concurrency control)

Spring Security's `maximumSessions` — limit concurrent sessions per authenticated principal:

- **`SessionConcurrencyController`** + **`ConcurrencyControlPolicy`** (`max_sessions`,
  `strategy`) + a **`SessionRegistry`** port with an `InMemorySessionRegistry`
  (`pyfly.session`). On login, an over-cap principal is either **rejected** (`reject-new`)
  or the **oldest session is evicted** (`evict-oldest`, also deleted from the session store);
  logout deregisters.
- Wired into the OAuth2 login flow (the one point where a principal binds to a session) and
  auto-configured (gated, opt-in) via `pyfly.session.concurrency.enabled` /
  `.max-sessions` / `.strategy`. Unlimited by default — behavior unchanged when not enabled.

## v26.06.54 (2026-06-07)

### Added (security — OAuth2 authorization_code PKCE)

The OAuth2 login flow (`OAuth2LoginHandler`) gained **PKCE** (RFC 7636, S256):

- **`ClientRegistration(use_pkce=True)`** — when enabled, the authorization redirect carries a
  `code_challenge` + `code_challenge_method=S256` (the one-time verifier is stashed in the
  session), and the callback sends the `code_verifier` on the token exchange. Recommended for
  public clients; harmless and more secure for confidential clients.
- Default `use_pkce=False` preserves the existing flow byte-for-byte.

## v26.06.53 (2026-06-07)

### Added (scheduling — @scheduled distributed lock)

- **`@scheduled(..., lock=..., lock_ttl=...)`** (ShedLock / Spring `@SchedulerLock` parity) —
  when a job declares a lock, the scheduler acquires it before each run and **skips the tick**
  if held elsewhere, so only one instance per cluster runs the job. `lock=True` auto-derives
  the name `"Class.method"`; a string sets an explicit shared name; `lock_ttl` (a `timedelta`,
  default 60s) bounds the hold so a crashed instance self-heals.
- New **`DistributedLock`** protocol (`try_acquire`/`release`) + default **`LocalLock`**
  (always acquires — single-instance behavior unchanged). Register a `DistributedLock` bean
  (e.g. Redis-backed) and the scheduler auto-wires it for cross-process coordination.
- The lock is always released in `finally` once the body completes.

## v26.06.52 (2026-06-07)

### Added (context — @RefreshScope + ContextRefresher + POST /actuator/refresh)

Spring Cloud's refresh scope, built on the v26.06.50 custom-scope SPI:

- **`@refresh_scope`** (`pyfly.container`) / `scope="refresh"` — a bean is cached like a
  singleton but evicted on refresh, so the next resolution rebuilds it (re-running injection
  and re-reading `@Value`/env placeholders against the live `Config`). The `"refresh"` scope
  and `RefreshScope` handler are built in (always available).
- **`ContextRefresher`** (`pyfly.context`, injectable) — `await refresher.refresh()` evicts all
  refresh-scoped beans, resets `@config_properties` beans so they re-bind from the live config,
  and publishes a **`RefreshScopeRefreshedEvent`**.
- **`POST /actuator/refresh`** — triggers a refresh and returns the refreshed bean keys
  (web-exposed only when opted in via `management.endpoints.web.exposure.include`).

Config *source* reload (re-reading files) remains a follow-up; this release rebinds beans
against the live `Config` (which already re-reads env vars + `${...}` placeholders).

## v26.06.51 (2026-06-07)

### Added (testing — functional test slices)

- **`web_slice(*controllers, ...)`**, **`service_slice(...)`**, **`data_slice(...)`**, and the
  generic **`slice_context(*beans, ...)`** (`pyfly.testing`) — build a minimal, *started*
  ApplicationContext containing only the beans you pass, with collaborators supplied via an
  `overrides={Interface: fake_or_class}` map (Spring's `@WebMvcTest`/`@DataJpaTest` slices).
  `web_slice` additionally wraps the context in a `PyFlyTestClient` via `create_app(context=...)`.
  Each builder returns an async context manager that stops the context on exit, and **fails
  fast**: the slice's beans are resolved at build time, so a missing collaborator raises
  immediately rather than on first request.

## v26.06.50 (2026-06-07)

### Added (container — custom bean-scope SPI)

- **`Container.register_scope(name, handler)`** / **`unregister_scope(name)`** plus the
  **`ScopeHandler`** protocol (`get(name, object_factory)` / `remove(name)`) — Spring's
  `ConfigurableBeanFactory.registerScope` + `Scope` SPI. Declare a bean with a custom scope
  via `register(cls, scope="my-scope")` or `__pyfly_scope__ = "my-scope"`, and the container
  resolves it through the registered handler. Built-in scope names are reserved; resolving an
  unregistered scope raises a clear error.
- Back-compat: `SINGLETON` / `TRANSIENT` / `REQUEST` / `SESSION` dispatch is byte-for-byte
  unchanged (the new branch is a single `isinstance(reg.scope, str)` check after them).
  `Registration.scope` is widened to `Scope | str`; admin/actuator bean views render the
  scope via a `scope_name()` helper.

## v26.06.49 (2026-06-07)

### Added (context — @ConditionalOnSingleCandidate)

- **`@conditional_on_single_candidate(bean_type)`** — register the bean only when exactly one
  candidate assignable to *bean_type* exists, or when several exist but exactly one is
  `@primary` (Spring Boot's `@ConditionalOnSingleCandidate`). Evaluated in pass 2 and purely
  type/registration-based (never resolves or instantiates a bean). Interface-alias
  registrations are deduped so one implementation of an interface counts once, not twice.

## v26.06.48 (2026-06-07)

### Added (data — multiple named datasources)

- **`NamedDataSources`** — configure secondary datasources under
  `pyfly.data.relational.datasources.<name>.url` (+ optional `echo`); inject `NamedDataSources`
  and call `.get("<name>")` for that datasource's `async_sessionmaker` (Spring's multiple
  `DataSource` beans). `.names()` lists them; `await .dispose()` closes their engines. The
  primary datasource keeps its dedicated beans unchanged; the registry is empty when none
  are configured.

## v26.06.47 (2026-06-07)

### Added (messaging — @message_listener retry + dead-letter routing)

`@message_listener` gained resilience options (Spring Kafka `@RetryableTopic` /
`DefaultErrorHandler` parity), applied adapter-agnostically (Kafka, RabbitMQ, in-memory):

- **`retries`** — re-invoke the handler N times on failure, with linear `retry_delay`
  backoff (attempt N waits `retry_delay * N`).
- **`dead_letter_topic`** — a message still failing after `retries` is re-published there
  with `x-original-topic` / `x-exception` headers, instead of propagating.

With no options set, the handler is wired unchanged (zero overhead). The wrapper lives in
`pyfly.messaging.error_handling.wrap_listener` and is applied during listener wiring.

## v26.06.46 (2026-06-07)

### Added (container — SESSION bean scope)

- **`Scope.SESSION`** — register a bean with `scope=Scope.SESSION` to get one instance per
  HTTP session (Spring's session scope). The instance lives as an `HttpSession` attribute, so
  the `SessionFilter` must be active; it is persisted with the session, so it must be
  serializable when a non-memory session store (e.g. Redis) is used.
- The `SessionFilter` now exposes the active `HttpSession` to the container via the
  `RequestContext`, mirroring how `REQUEST`-scoped beans are resolved.

(A general custom-scope SPI remains on the roadmap; this adds the concrete SESSION scope.)

## v26.06.45 (2026-06-07)

### Added (security — role hierarchy)

- **`RoleHierarchy`** (`pyfly.security`) — declare `ADMIN > MANAGER`, `MANAGER > USER` so a
  higher role implies every authority of the lower ones (Spring Security's `RoleHierarchy`).
  `RoleHierarchy.from_string(...)` parses `HIGHER > LOWER` rules; `.expand(roles)` returns the
  transitive closure.
- **`set_role_hierarchy(...)` / `get_role_hierarchy()`** install the process-wide hierarchy
  consulted by `hasRole` / `hasAnyRole` / `hasAuthority` in all method-security expressions
  (`@pre_authorize` / `@post_authorize` / `@secure`). With no hierarchy set, behavior is
  unchanged (no implicit roles).

## v26.06.44 (2026-06-07)

### Added (scheduling — @scheduled time zones)

- **`@scheduled(cron=..., zone="America/New_York")`** — cron expressions are now evaluated
  in the given IANA time zone (Spring's `@Scheduled(zone=...)`); defaults to UTC.
  `CronExpression` gained a `zone` argument and computes fire times in that zone.

## v26.06.43 (2026-06-07)

### Added (resilience — tuning)

Completes the v26.06.36 resilience decorators toward Resilience4j parity:

- **`@retry(jitter=...)`** — a randomization fraction in ``[0, 1]`` applied to each backoff
  wait (``±jitter * wait``), to avoid thundering-herd retries.
- **`CircuitBreaker` failure-rate window** — set `failure_rate_threshold` (+ `window_size`)
  to open on the failure *rate* over the last N calls (Resilience4j COUNT_BASED) instead of
  consecutive failures.
- **`CircuitBreaker(half_open_max_calls=...)`** — admit N trial calls in HALF_OPEN; that
  many successes close the circuit, any failure re-opens it.

Existing consecutive-failure behavior is unchanged when these options are not set.

## v26.06.42 (2026-06-07)

### Added (cache — @cacheable condition / unless)

`@cacheable` / `cache` now accept Spring-style predicates (Pythonic callables):

- **`condition`** — a predicate over the call arguments; when it returns ``False`` caching
  is bypassed entirely (the function runs, nothing is read from or written to the cache).
- **`unless`** — a predicate over the *result*; when it returns ``True`` the result is
  returned but not stored (e.g. skip caching empty/None results).

## v26.06.41 (2026-06-07)

### Added (context — injectable ApplicationEventPublisher + arbitrary domain events)

- **`ApplicationEventPublisher`** is now an injectable singleton bean (Spring's
  `ApplicationEventPublisher`): inject it into any bean and `await publisher.publish(event)`
  to fire events into the context event bus.
- **Arbitrary domain events** — the event bus and `@app_event_listener` no longer require
  events to subclass `ApplicationEvent`; any object can be published, and a listener whose
  parameter type matches (by `isinstance`) receives it (an untyped/`Any` parameter still
  falls back to the catch-all `ApplicationEvent`).

`ApplicationEventPublisher` is exported from `pyfly.context`.

## v26.06.40 (2026-06-07)

### Added (context — more @ConditionalOn* conditions)

- **`@conditional_on_web_application()`** — registers the bean only when a web stack
  (Starlette or FastAPI) is importable (Spring `@ConditionalOnWebApplication`).
- **`@conditional_on_resource(path)`** — registers only when the filesystem resource at
  *path* exists (Spring `@ConditionalOnResource`).

Both exported from `pyfly.context`. (`@ConditionalOnSingleCandidate` remains on the
roadmap — it needs careful bean-counting around interface-alias registrations.)

## v26.06.39 (2026-06-07)

### Added (config — Spring Boot 2.4+ profile expressions)

`Environment.accepts_profiles` (and `@profile` / `conditional_on_*` profile checks) now
support the full Spring Boot 2.4+ profile expression grammar — boolean operators `&`
(AND), `|` (OR), `!` (NOT), and `()` grouping — e.g. `"prod & cloud"`, `"prod | qa"`,
`"(prod & cloud) | qa"`, `"!(dev | test)"`. Parsed via a safe AST evaluator (no `eval`).
The legacy comma-OR (`"dev,test"`) and simple/negated forms remain supported.

## v26.06.38 (2026-06-07)

### Added (observability — OpenTelemetry distributed-trace propagation)

Tracing previously never propagated context: inbound `traceparent` was ignored (so
`@span` started a new root trace), nothing was injected outbound, and logs had no
trace/span IDs. Now a trace flows across service boundaries (no-op without the
observability extra):

- **Inbound**: a new `TracingFilter` (wired into both the Starlette and FastAPI filter
  chains) extracts the W3C trace context from request headers and opens a SERVER span as
  its child — so every span and log line during the request joins the upstream trace.
- **Outbound**: the httpx client injects the current trace context (`traceparent`) into
  outgoing request headers.
- **Logs**: structlog records now carry `trace_id` / `span_id` of the active span (the
  SLF4J MDC equivalent), for both structlog-native and foreign stdlib records.
- New `pyfly.observability.propagation` helpers: `extract_context`, `inject_headers`,
  `current_trace_ids`.

---

## v26.06.37 (2026-06-07)

### Added (security — full method-security SpEL)

Method-security expressions (`@pre_authorize` / `@post_authorize` / `@secure(expression=...)`)
were a narrow regex-based subset (`hasRole` / `hasAnyRole` / `hasPermission` / bare
`isAuthenticated`). They now run through a proper AST-based Spring-Security SpEL evaluator
(`pyfly.security.expression`):

- Full vocabulary — `hasRole`, `hasAnyRole`, `hasAuthority`, `hasAnyAuthority`,
  `hasPermission` (1- and 2-arg), `isAuthenticated`, `isAnonymous`, `permitAll`, `denyAll`
  (each usable bare or called, e.g. `isAuthenticated` or `isAuthenticated()`).
- **`principal` / `authentication`** references with attribute access, **method-argument
  references `#paramName`** (`@pre_authorize`), and **`returnObject`** (`@post_authorize`) —
  enabling ownership/ABAC rules like `@pre_authorize("#ownerId == principal.user_id")`.
- Boolean operators, comparisons, and `in`/`not in`.

Safe by construction (parsed with `ast`, whitelisted nodes, no `eval`, only security
functions callable, dunder attributes rejected). Existing expressions remain valid.

---

## v26.06.36 (2026-06-07)

### Added (resilience — `@retry` + `@circuit_breaker` decorators)

The final parity audit flagged that the starter docs advertised `@retry` and
`@circuit_breaker` as resilience capabilities, but no such decorators existed (retry /
circuit breaking lived only as config-driven behavior inside `pyfly.client` / `pyfly.eda`).
They now exist as standalone decorators in `pyfly.resilience`:

- **`@retry(max_attempts, delay, backoff, max_delay, exceptions)`** — re-invokes on the
  listed exceptions with exponential backoff (capped), re-raising the last exception when
  exhausted; works on sync and async callables. (Spring Retry / Resilience4j `@Retry`.)
- **`@circuit_breaker(breaker)`** with **`CircuitBreaker`** / **`CircuitState`** — a
  thread-safe closed→open→half-open state machine that rejects calls with
  `CircuitBreakerException` while open and recovers via a half-open trial. (Resilience4j
  `@CircuitBreaker`.)

---

## v26.06.35 (2026-06-07)

### Fixed (messaging — Kafka consumer per-message error isolation)

From the final parity audit: the Kafka consume loop awaited each handler with no
per-message guard, so **a single handler exception propagated out of the `async for`
and killed the consumer** — silently halting processing of every subsequent message
(and, under auto-commit, losing it). Each handler invocation is now wrapped: a handler
exception is logged (`kafka_message_handler_failed`) and the consumer continues with
the next message; `asyncio.CancelledError` is re-raised so shutdown still stops the
loop cleanly. (RabbitMQ already isolated per message via `message.process()`.)

---

## v26.06.34 (2026-06-07)

### Fixed (data — @transactional correctness)

From the final parity audit:

- **No partial commit on cancellation/shutdown (silent-failure fix).** The
  `except` branch committed any `BaseException` not listed in `rollback_for`
  (default `(Exception,)`) — so `asyncio.CancelledError`, `KeyboardInterrupt`, and
  `SystemExit` **committed a partially-applied transaction**. A `BaseException` that
  is not an `Exception` now always rolls back, regardless of `rollback_for`.
- **`@transactional(read_only=True)` is now wired** (was dead code): it enters the
  `read_only()` routing scope — so a `RoutingSessionFactory` routes the transaction to
  the read replica — and flags the session (`session.info["read_only"]`).

### Added

- **`@transactional(no_rollback_for=(...))`** — exceptions that should commit rather
  than roll back (Spring's `noRollbackFor`).

---

## v26.06.33 (2026-06-07)

### Fixed (web — FastAPI adapter serialization parity)

The final parity audit found the **FastAPI adapter** (auto-config-preferred) silently
bypassed the entire serialization stack added in v26.06.27/28, so global JSON config,
content negotiation, and RFC 7807 only worked on the Starlette adapter.

- The FastAPI controller now threads `accept` + the message-converter registry into
  `handle_return_value`, so responses honor **`Accept` content negotiation** (JSON/XML,
  q-values) and request bodies are parsed by **`Content-Type`** (incl. XML).
- The FastAPI app now wires `pyfly_json_serializer`, `pyfly_message_converters`, and
  `pyfly_problem_details` onto `app.state` — so the global `pyfly.web.json.*` config and
  **RFC 7807 problem+json** apply on FastAPI too.
- The wiring is now a **shared `install_serialization_state(app, context)`** used by both
  the Starlette and FastAPI adapters, so they cannot drift again.

---

## v26.06.32 (2026-06-07)

### Fixed (DI — two regressions found by the final parity audit)

- **`@bean(primary=True)` now wins when multiple `@bean` methods share a return
  type.** The direct return-type registration used for single-bean resolution was
  created only for the first-processed `@bean` and never updated, so
  `ctx.get_bean(Interface)` could return a non-primary implementation. A later
  `@bean(primary=True)` for the same return type now overwrites it. (The class-level
  `@primary` path was already correct.)
- **`@lazy` beans now run the full init pipeline on first resolution.** A lazily
  created singleton (built post-startup) previously got constructor + field injection
  only — it **skipped `@post_construct`, BeanPostProcessors, and AOP weaving**, so
  `@lazy` beans were never advised by aspects. The container now invokes a
  post-create hook (installed by the `ApplicationContext` after startup) that runs
  BeanPostProcessors + `@post_construct` on lazily-created singletons. (Async
  `@post_construct` on a `@lazy` bean is unsupported in the sync resolution path and
  logs a warning — use an eager bean for async init.)

---

## v26.06.31 (2026-06-07)

### Added (testing — Testcontainers integration)

Wave 4 (final) — the Spring Boot `@Testcontainers` / `@ServiceConnection` equivalent,
in `pyfly.testing.testcontainers`.

- **Container factories** (`postgres_container`, `mysql_container`, `redis_container`,
  `mongodb_container`, `kafka_container`) wrapping `testcontainers` (new optional
  extra `pyfly[testcontainers]`; lazily imported with a clear install hint).
- **`@ServiceConnection`-style auto-wiring**: `pyfly_config_for(container)` maps a
  started container to the right pyfly config keys (Postgres/MySQL → async
  `pyfly.data.relational.url`; Redis → `pyfly.cache.redis.url` + `pyfly.session.redis.url`;
  Mongo → `pyfly.data.document.uri`; Kafka → `pyfly.eda.kafka.bootstrap-servers`), and
  `pyfly_config(*containers)` builds a ready-to-use `Config`.
- **Graceful skip**: `is_docker_available()` + the `@requires_docker` decorator skip
  integration tests cleanly when Docker (or the extra) is absent.

All exported from `pyfly.testing`.

---

## v26.06.30 (2026-06-07)

### Added (core — SpEL-lite expression evaluation)

Wave 4 — a safe subset of Spring's SpEL for the `#{ ... }` form.

- **`@Value("#{ ... }")`** now evaluates expressions: arithmetic, comparison,
  boolean (`and`/`or`/`not`), the ternary `a if c else b`, lists/tuples, literals,
  `${key:default}` config-placeholder substitution (numeric values participate in
  arithmetic), and an `env` mapping — e.g. `Value("#{${pyfly.workers} * 2}")`.
- **`@conditional_on_expression("#{ ... }")`** (`pyfly.context`) — register a bean
  when an expression is truthy (Spring's `@ConditionalOnExpression`), evaluated in the
  config pass at startup.
- **Safe by construction**: expressions are parsed with `ast` and evaluated against a
  whitelist of node types — no attribute access, no function/method calls, no imports;
  `eval` is never used. `pyfly.core.expression.evaluate` / `ExpressionError` /
  `is_expression` are public.

Plain `${key}` placeholders and literal `@Value` strings behave exactly as before.

---

## v26.06.29 (2026-06-07)

### Added (data — read/write datasource routing)

Wave 4 — the Spring `AbstractRoutingDataSource` equivalent.

- **`RoutingSessionFactory`** (`pyfly.data.relational`) routes to a read-replica
  inside a `read_only()` block and to the primary otherwise — selecting by a context
  "lookup key" (the `read_only` contextvar), like `@Transactional(readOnly = true)`.
- **Opt-in via config**: set `pyfly.data.relational.read-replica.url` to enable a
  replica; with none configured the factory always uses the primary (no behavior
  change). Wired as the `routing_session_factory` bean in `RelationalAutoConfiguration`.
- `read_only()` (context manager, nestable), `is_read_only()`, and
  `RoutingSessionFactory` (`.primary()` / `.replica()` explicit accessors) exported
  from `pyfly.data.relational`.

---

## v26.06.28 (2026-06-07)

### Added (web — HTTP message converters / content negotiation, the `HttpMessageConverter` chain)

Completing Jackson parity: serialization is now a pluggable, ordered converter chain
selected by media type for **both** reading and writing — Spring's
`HttpMessageConverter` model.

- **`MessageConverter`** base + **`JsonMessageConverter`** / **`XmlMessageConverter`**,
  both backed by `PyFlyJsonSerializer` (so `pyfly.web.json.*` config applies to every
  format). **`MessageConverterRegistry`** holds them ordered; user-added converters
  take priority (register a `MessageConverterRegistry` bean to add e.g. CBOR or reorder).
- **Real content negotiation**: responses pick a converter from the `Accept` header
  with **q-value** ordering (`default_message_converters` exports JSON+XML, JSON
  default); requests pick a reader from `Content-Type`.
- **XML request bodies** are now deserialized into models (previously XML was
  response-only; requests were JSON-only).
- **`fail-on-unknown-properties`** (from `pyfly.web.json.*`) is enforced on the read
  path via a cached `extra='forbid'` overlay (no user-model mutation).
- All exported from `pyfly.web`. Wired through the controller response path and the
  parameter resolver's body path; both Starlette and FastAPI adapters benefit.

Per-field Jackson features remain Pydantic's domain (`Field(alias=)`,
`@field_serializer`, discriminated unions). Not built: per-route `produces`/`consumes`
constraints (a candidate follow-up) and binary formats beyond a user-registered converter.

---

## v26.06.27 (2026-06-07)

### Added (web — central JSON serialization, the ObjectMapper equivalent)

Spring-parity work, wave 4 (Jackson centralization). Pydantic remains the per-model
engine; this adds what Spring centralizes and pyfly lacked — without cloning Jackson
(no `@JsonView`, no Modules SPI, no `ObjectMapper` god-object, no codegen):

- **Global JSON config** under `pyfly.web.json.*`, applied at one serialization
  boundary: `property-naming-strategy` (`as-is`/`camelCase`), `by-alias`,
  `exclude-none`, `exclude-defaults`, and `fail-on-unknown-properties`. Bound into a
  `JsonProperties` bean.
- **`JsonSerializers` registry** — register an encoder for a **non-Pydantic** arbitrary
  type (e.g. a `Money` value object) so it serializes consistently everywhere
  (provide a `JsonSerializers` bean to customize). The thing Pydantic can't express
  per-model because the type isn't a model.
- **Opt-in `CamelModel`** base — camelCase JSON I/O (accepts snake_case input). No
  global `alias_generator` is injected into user models (that would break validation
  aliases); use this base or the `by-alias` flag.
- **`PyFlyJsonSerializer`** threads through the response path; `JsonProperties`,
  `JsonSerializers`, `PyFlyJsonSerializer`, `CamelModel` are exported from `pyfly.web`.

### Fixed

- **Response serialization of nested/mixed structures.** `_to_json_data` only
  normalized a single `BaseModel` or a list whose *first* element was one — a list of
  dicts, a mixed/heterogeneous list, or a dict containing models/datetimes/UUIDs fell
  through to `json.dumps` and could raise `TypeError`. The serializer now normalizes
  recursively (models, dicts, lists, and common stdlib types).

---

## v26.06.26 (2026-06-07)

### Added (DI — generics-aware injection)

- **Generics-aware injection.** A constructor/field parameter typed as a
  parametrized generic — e.g. `Repository[User, UUID]` — now resolves to the
  registered implementation whose generic bases carry the requested concrete type
  arguments (`class UserRepository(Repository[User, UUID])`). Among a family of
  implementations of the same generic interface, the one matching the type args
  wins; `@primary` breaks ties; a request with no matching parametrization raises
  `NoSuchBeanError`. This supersedes the v26.06.23 note that the parametrized form
  was not auto-matched — it now is, mirroring Spring's `Repository<T, ID>` injection.

---

## v26.06.25 (2026-06-07)

### Added (web — RFC 7807 Problem Details)

Spring-parity work, wave 4 (broader features):

- **Opt-in RFC 7807 `application/problem+json` error responses.** When
  `pyfly.web.problem-details.enabled` is set, the global exception handler emits a
  standard problem detail (`type`/`title`/`status`/`detail`/`instance`, plus
  `code`/`transactionId`/`timestamp`/`context` as extension members) with the
  `application/problem+json` content type. **Default off** — the existing
  `{"error": {...}}` envelope is preserved — mirroring Spring Boot 3's opt-in
  `spring.mvc.problemdetails.enabled`. Applies to both the Starlette and FastAPI
  adapters (they share the handler).

---

## v26.06.24 (2026-06-07)

### Improved (`pyfly.data.Mapper` — the MapStruct equivalent)

Spring-parity work, wave 3. Extended the existing runtime mapper rather than
cloning MapStruct's compile-time codegen:

- **Pydantic-aware.** Field extraction is now shallow and keeps nested models as
  live instances (previously `dataclasses.asdict` deep-flattened nested models to
  dicts, breaking nested destinations). Pydantic models are read via
  `model_fields` and constructed through their validating constructor.
- **Nested-model recursion.** A destination field whose declared type is itself a
  mappable model (dataclass / Pydantic) is now mapped recursively.
- **Collection recursion.** `list`/`tuple`/`set` destination fields of a mappable
  element type are mapped element-wise.
- **Declarative `@mapping` decorator.** `@mapping(Source, Dest, rename=..., transform=..., exclude=...)`
  registers a mapping on the module-level `default_mapper`, so configuration lives
  next to the types. Exported as `pyfly.data.mapping` / `pyfly.data.default_mapper`.

Existing `Mapper` API (`add_mapping`, `map`, `map_list`, projections) is unchanged
and back-compatible.

---

## v26.06.23 (2026-06-07)

### Added (DI / autowiring feature parity)

Spring-parity DI work, wave 2 (feature gaps):

- **Constructor-parameter `@Value`.** Inject a config value into a constructor
  argument via `Annotated[T, Value("${key:default}")]` (Spring's most common
  `@Value` form) — previously `@Value` worked only on fields. The resolved value
  is coerced to the declared type (`int`/`float`/`bool`/`str`).
- **`Provider[T]`** (`pyfly.container.Provider`). Inject a deferred handle and call
  `.get()` (or the instance) for a freshly-resolved bean each time — so a singleton
  can obtain fresh `TRANSIENT` instances, or defer expensive/cyclic beans. The
  Spring `ObjectFactory`/`Provider` equivalent.
- **Map injection.** A `dict[str, T]` constructor/field parameter is injected as
  `{bean-name: bean}` for every named bean assignable to `T` (Spring `Map<String,T>`).
- **`@lazy`** (`pyfly.container.lazy`). Mark a bean lazy-initialized — not created
  during startup, constructed on first resolution instead (Spring `@Lazy`).

Note: generics-aware injection of a parametrized interface (e.g. `Repository[User]`)
remains a deliberate scope decision — inject the concrete repository type; the
parametrized form is not auto-matched.

---

## v26.06.22 (2026-06-07)

### Fixed (DI / autowiring correctness)

Surfaced by a Spring-parity review of the DI container (autowiring front, wave 1):

- **`@Qualifier` now verifies the named bean's type.** `resolve_by_name` /
  `Annotated[T, Qualifier(name)]` / `Autowired(qualifier=...)` looked the bean up
  purely by name and **silently injected a wrong-typed bean**. A qualifier now
  raises if the named bean is not assignable to the declared type (Protocols /
  generics that can't be `isinstance`-checked are still accepted).
- **`list[T]` injection now honors `@order`.** `resolve_all` returned beans in
  binding order, so an injected `list[T]` (e.g. a filter/interceptor chain) was
  unordered — Spring orders injected `List<T>` by `@Order`. Now sorted by `@order`
  (stable within equal order).
- **`@bean` factories can be marked primary.** `bean(primary=True)` records the
  primary flag on the registration so it wins interface resolution among several
  beans (the `@Bean @Primary` equivalent — previously only the class-level
  `@primary` worked, never `@bean` methods).
- **`@bean` methods are profile-filtered.** `bean(profile="...")` is now honored —
  a profile-guarded factory is skipped when the profile is inactive (previously
  only class beans were profile-filtered; `@bean` methods always ran).
- **Cycle detection is thread-safe.** The in-creation set used for
  circular-dependency detection was a single process-wide dict mutated without the
  lock on the transient/request paths, so concurrent resolution could raise
  spurious `BeanCurrentlyInCreationError`. It is now thread-local.

---

## v26.06.21 (2026-06-07)

### Changed (security — behavior change)

- **`HttpSecurity` now denies unmatched requests by default (fail-closed).**
  Previously a request matching none of the configured rules was **allowed
  through** (open-by-default, mitigated only by a build-time warning in
  v26.06.12). It is now **denied with 403**, matching Spring Security 6: once you
  declare authorization rules, undeclared paths are denied unless you explicitly
  permit them. This closes a footgun where a forgotten terminal rule silently left
  paths open.

  **Migration:** add an explicit catch-all or list your public paths —
  `.any_request().permit_all()` to restore the previous open behavior, or
  `.request_matchers("/health", "/docs").permit_all()` for specific public paths.
  An `HttpSecurity` built with **no rules at all remains a no-op** (never a blanket
  lockout). The build-time "no terminal rule" warning is removed (the secure
  default makes it unnecessary).

These surfaced in the `implement-security` audit (v26.06.12), where the open
default was flagged as a Spring-6 deviation; deferred then, now adopted.

---

## v26.06.20 (2026-06-07)

### Fixed

- **`pyfly.testing` is now importable without `jsonpath-ng`.** `pyfly.testing`
  unconditionally imported `client.py`, which imported `jsonpath_ng` at module
  load — but `jsonpath-ng` was only a dev dependency, so any consumer that
  followed a `testing-*` skill (`from pyfly.testing import ...`) without it hit
  `ModuleNotFoundError`. The import is now lazy (only `TestResponse.assert_json_path`
  needs it, with a clear "install `pyfly[testing]`" error), and **a `testing`
  optional-dependency extra** provides `jsonpath-ng`.
- **Scaffolded `todo_service` guards a missing id.** The generated service
  dereferenced `find_by_id` without a None check — a latent `AttributeError` on a
  missing id and a `mypy --strict` `union-attr` error in the data-relational /
  data-document variants. All variants now raise `ResourceNotFoundException`
  (→ 404), and the in-memory repository's `find_by_id` returns `Optional`.

### Added

- **`pyfly[testing]` extra** (`jsonpath-ng`).
- Regression tests: `tests/testing/test_import_without_jsonpath.py` and
  `tests/cli/test_scaffold_todo_service_guard.py`.

These surfaced validating the `testing-async-services`, `testing-cqrs-handlers`,
`testing-sagas`, and `debugging-async-services` skills — all of which validated
faithful (a fresh agent proved saga compensation-on-failure and diagnosed a planted
contextvars bug; every referenced `pyfly.testing` utility exists and works).

---

## v26.06.19 (2026-06-06)

### Fixed

- **WebSocket `on_disconnect` failures are no longer silently swallowed.** The
  Starlette adapter wrapped the `on_disconnect` cleanup hook in
  `contextlib.suppress(Exception)`, so a failing cleanup (leaked resource, lock)
  vanished without a trace. Failures are now logged (`warning` + traceback),
  matching the handler-error path.
- **`on_disconnect` runs only when the connection was accepted.** It previously
  fired unconditionally in `finally`, so a handler that raised before
  `session.accept()` got a spurious disconnect for a never-completed handshake.
  `WebSocketSession` now tracks `accepted`, and the adapter gates the hook on it.
- **`WebSocketHandler` protocol docstrings corrected.** They implied `on_connect`
  and `on_message` were auto-dispatched by the framework; they are **not** (only
  `on_disconnect` is). The `@websocket_mapping` method owns the full lifecycle
  (accept + receive loop). Implementing `on_connect`/`on_message` and expecting
  the framework to call them was a silent no-op; the docstrings now state they are
  caller-invoked. (The `implement-websocket` skill already documented this
  correctly.)

### Added

- **`WebSocketSession.accepted`** property.
- **`tests/websocket/` suite (5 tests)** — the module was previously untested.
  Covers message flow, disconnect cleanup, the accept-gating + error-logging
  fixes, the `accepted` flag, and the on_message-not-auto-dispatched contract.

### Notes

- Documented that the WebSocket controller instance is a **singleton shared
  across all connections** — keep per-connection state on the `WebSocketSession`,
  never on `self`.

These surfaced in an audit while validating the `implement-websocket` skill (which
validated clean — messages flow, broadcast, and disconnect cleanup all proven).

---

## v26.06.18 (2026-06-06)

### Tests

- **Expanded `rule_engine` evaluator coverage** (8 → 44 tests). Validating the
  `implement-rule-engine` skill found **no bug** — the evaluator is correct — but
  the module had only ~8 tests for 361 lines, with many paths unexercised. Added
  `tests/rule_engine/test_evaluator_coverage.py` locking in: every leaf operator
  (`eq/ne/gt/ge/lt/le/in/not_in/regex`) including None/missing-field safety and a
  type-mismatch surfacing, composite `and`/`or`/`not` (+ `not`-arity), `then` vs
  `otherwise`, `set`/`increment`/nested-write/unsupported-action isolation, the
  loud unknown-operator error, the disabled-rule skip, and `RuleSet` priority
  ordering + cross-rule error isolation. No framework behavior changed.

---

## v26.06.17 (2026-06-06)

### Fixed

- **A synchronous `@scheduled` task no longer blocks the event loop.**
  `TaskScheduler._invoke` ran the scheduled method inline on the loop, so a sync
  task with a blocking body (I/O, `time.sleep`, a blocking DB/HTTP call) stalled
  the entire application for its duration — every request and every other task.
  Sync methods are now offloaded to a worker thread via `asyncio.to_thread`;
  async methods are still awaited on the loop. (Confirmed: a sync task with
  `time.sleep(0.4)` previously froze a 20 ms heartbeat to a single tick over
  0.2 s; it now keeps ticking.)

This surfaced in an audit while validating the `implement-scheduling` skill (which
validated clean — tasks fire repeatedly, errors are isolated, shutdown is
graceful, and the cron next-run is correct via croniter).

---

## v26.06.16 (2026-06-05)

### Fixed

- **The `hexagonal` archetype now actually wires its ports.** The generated app
  defined inbound (use-case) and outbound (repository) ports that **nothing
  implemented** — `resolve(TodoRepositoryPort)` raised `NoSuchBeanError`, the
  ports were dead code, and `TodoService`'s docstring "Implements the inbound
  ports" was false (the DI scanner binds ports by MRO, so an adapter must inherit
  the port). Now the application service implements the four inbound use-case
  ports and the in-memory adapter implements the outbound repository port, so both
  resolve and the architecture is genuinely hexagonal. The use-case boundary is
  async across all variants (in-memory / relational / document) for consistency.
- **Generated hexagonal code is `mypy --strict`-clean and handles not-found.** The
  data-relational / data-document variants dereferenced `find_by_id()`'s
  `T | None` result without a check (a `mypy` error and a latent `AttributeError`
  on a missing id); they now raise `ResourceNotFoundException` (→ 404).
- **DTO id type fixed.** `TodoResponseDTO.id` was `int` in the relational variant
  while the domain `Todo.id` is always `str`; it is now `str` in every variant.

These surfaced in an audit while validating the `implement-hexagonal-adapter` skill
(which validated clean — DI resolves a Protocol/ABC outbound port to its adapter,
the keystone capability for the pattern; zero/multiple-implementation cases raise
clear `NoSuchBeanError` / `NoUniqueBeanError`).

---

## v26.06.15 (2026-06-05)

### Fixed

- **`CacheManager` now satisfies the `CacheAdapter` protocol.** It implemented
  only `get`/`put`/`evict`/`clear`, so `isinstance(mgr, CacheAdapter)` was `False`
  and passing one as a `@cacheable` backend raised `AttributeError: 'CacheManager'
  object has no attribute 'exists'` on the first null-cached hit. Added the
  missing `exists` / `put_if_absent` / `evict_by_prefix` / `start` / `stop`
  (mirrored to both primary and fallback).
- **Cache decorators reject a sync target with a clear error.** `@cacheable` /
  `@cache_evict` / `@cache_put` await an async backend, so decorating a sync
  function used to fail with a cryptic `await` `TypeError` at call time; it now
  raises a clear `TypeError` at decoration time (cache adapters are async-only).
- **Bad key templates raise a clear `ValueError`.** A `{param}` template
  referencing a name not in the function signature raised a bare `KeyError` at
  call time; it now names the unknown parameter.

### Added

- **`InMemoryCache(max_size=...)` with LRU eviction.** The in-memory adapter was
  unbounded (the advertised `max_size` stat was always `None`). It now accepts an
  optional `max_size` (wired from `pyfly.cache.max-size`) and evicts the
  least-recently-used entry on overflow; the default remains unbounded.

### Notes

- Documented two by-design properties surfaced by the audit: cache **keys are
  namespaced by the backend instance + key template** (reuse the same template
  across methods only for the same logical entry — that is what lets
  `@cache_evict` invalidate a `@cacheable` entry), and the **Redis JSON
  round-trip is lossy** (a cached Pydantic model returns as a `dict` on a Redis
  hit, unlike the in-memory adapter).

These surfaced in an edge-case audit while validating the `implement-cache-strategy`
skill (which validated clean — cache hits skip the source and evict invalidates).

---

## v26.06.14 (2026-06-05)

### Fixed

- **Validator-raised errors now return 422, not a bare 500.** When a Pydantic
  `field_validator`/`model_validator` raised `ValueError` — which is exactly how
  the framework's own `valid_iban` / `valid_currency_code` markers work — Pydantic
  embedded the raw `ValueError` in the error `ctx`. The global handler dumped the
  exception context verbatim and `json.dumps` crashed, so the client got an empty
  500 instead of the structured 422. The error envelope now coerces the context to
  a JSON-safe form (stringifying anything non-serializable), so it always renders.
- **`is_valid_amount` no longer crashes on non-finite floats.** `inf` / `-inf` /
  `NaN` raised `OverflowError`/`ValueError` (surfacing as a 500 inside a validator);
  they are now rejected as invalid.
- **`@validator` / `@validate_input` work on sync functions.** Both unconditionally
  `await`-ed the target, so decorating a synchronous function raised
  `TypeError: object ... can't be used in 'await' expression`. They now adapt to the
  target (sync stays sync, async stays async).
- **`@validate_input` no longer silently skips non-dict input.** A value that was
  neither a `dict` nor a model instance passed through unvalidated; it is now
  rejected with a `ValidationException`.
- **Visa card pattern tightened** to valid lengths (13/16/19 digits) instead of
  also accepting 14/17.

These surfaced in an audit while validating the `implement-validation` skill (which
itself validated clean — invalid input is genuinely rejected). The IBAN mod-97 and
Luhn algorithms were confirmed correct.

---

## v26.06.13 (2026-06-05)

### Security

- **Session fixation fixed.** Authentication now rotates the session id, so an
  attacker who fixed a victim's pre-auth `PYFLY_SESSION` id cannot ride the
  authenticated session. New `HttpSession.rotate_id()` (preserves data, records
  `previous_id`); `SessionFilter` migrates the store entry and re-issues the
  cookie under the new id; the OAuth2 login flow calls it on successful login.
- **Session cookie `Secure` auto-set over HTTPS.** `SessionFilter` now marks the
  cookie `Secure` when the request arrives over HTTPS (honoring
  `X-Forwarded-Proto`) even if not explicitly configured — hardening production
  without breaking plain-HTTP local development.
- **Redis session deserialization hardened.** `RedisSessionStore` rehydrated
  *any* tagged type via `importlib` + `obj(**payload)` — an arbitrary-object
  instantiation gadget if the store were ever attacker-writable. Rehydration is
  now restricted to an allowlist (`SecurityContext` pre-registered); other tagged
  values return a plain dict. Apps opt custom dataclasses in via
  `allow_session_type()`.

### Added

- **`tests/session/` suite (16 tests)** — the session subsystem was previously
  untested. Covers `HttpSession` (incl. rotation), `InMemorySessionStore`
  (incl. TTL expiry), `SessionFilter` (new/existing/invalidate/rotation/secure
  auto-detect), and `RedisSessionStore` (SecurityContext round-trip + the
  allowlist gadget guard).

Completes the session-hardening follow-up deferred from v26.06.12.

---

## v26.06.12 (2026-06-05)

### Security

- **JWT now requires `exp`.** `JWTService.decode` (and the JWKS resource-server
  validator) verified `exp` only when present, so a token minted with **no `exp`**
  was accepted and never expired. `decode` now requires `exp`
  (`options={"require": ["exp"]}`), and `JWTService.encode` auto-adds an `exp`
  (now + `expiration_seconds`, default 3600) when the payload omits one — so every
  issued token expires.
- **OAuth2 client secret compared in constant time.** `AuthorizationServer`
  compared the client secret with `!=` (a timing side-channel); it now uses
  `secrets.compare_digest`.
- **OAuth2 grant-type confusion fixed.** The token endpoint ignored the client's
  registered `authorization_grant_type`, so a client registered for
  `authorization_code` could mint `client_credentials` tokens. The
  `client_credentials` grant now requires the client to be registered for it
  (otherwise `UNAUTHORIZED_CLIENT`); server-unsupported grants still return
  `UNSUPPORTED_GRANT_TYPE`.
- **`HttpSecurity` footgun warning.** `build()` now logs a warning when
  authorization rules are configured without a terminal `any_request()` rule
  (paths matching no rule fall through allowed) — recommending
  `.any_request().deny_all()` / `.authenticated()`.

These surfaced in an adversarial security audit while validating the
`implement-security` skill (which itself validated clean — enforcement proven,
no silent auth bypass). Session-subsystem hardening (session-fixation id
rotation, `secure` cookie default, Redis-deserialization allowlisting) plus a
dedicated `tests/session` suite are tracked as a focused follow-up.

---

## v26.06.11 (2026-06-05)

### Fixed

- **Scaffolded web entry points are now `mypy --strict`-clean.** A generated
  `main.py` (web-api / SSR web archetypes) had an **untyped** lifespan
  (`async def _lifespan(app):`) and assigned to **undeclared private**
  `PyFlyApplication` attributes (`_route_metadata`, `_docs_enabled`, `_host`,
  `_port`), so a scaffolded project that enabled `mypy --strict` — which PyFly's
  conventions mandate — failed type-checking on code it never wrote. The lifespan
  is now fully annotated (`app: Starlette) -> AsyncIterator[None]`) in both entry
  templates, and those four web-runtime fields are declared (typed) on
  `PyFlyApplication`. A freshly scaffolded web project now passes `mypy --strict`
  on `main.py`. (The `implement-web-controller` skill itself validated clean,
  including confirming the v26.06.07 Annotated request-binding markers keep user
  controllers strict-clean.)

---

## v26.06.10 (2026-06-05)

### Fixed

- **`SqlAlchemyEventStore` optimistic-concurrency hole.** `append()` read the
  current version via `latest_version()` on a **separate connection before** the
  write transaction, so two concurrent writers could both pass the
  `expected_version` check; the loser then violated `UNIQUE(aggregate_id,
  sequence)` and surfaced a **raw `IntegrityError`** — never the documented
  `ConcurrencyError` — so retry-on-`ConcurrencyError` callers missed the
  collision. The version check now runs **inside** the write transaction, and a
  `UNIQUE` violation is translated to `ConcurrencyError`. (`InMemoryEventStore`
  was already correct — atomic under its lock.)
- **`EventUpcaster` was dead code.** `EventUpcaster`/`NoOpUpcaster` were exported
  and documented but **never invoked** by any read path. Both event stores now
  accept `upcasters=...` and apply them in `load()` and `stream_all()`, so stored
  events are upcast to the current schema on read (default: no upcasters → identity).

### Changed

- **`EventHandlerException` is now exported from `pyfly.eventsourcing`** (it was
  only reachable via the private `pyfly.eventsourcing.aggregate` submodule, unlike
  its sibling `ConcurrencyError`). Users can now `from pyfly.eventsourcing import
  EventHandlerException` to catch missing-handler failures.
- **`TransactionalOutbox.dead_letters()`** added — surfaces records that exhausted
  `max_attempts` (retained, but excluded from `pending()`) for inspection / manual
  retry.

---

## v26.06.09 (2026-06-05)

### Fixed

- **Startup `wiring_summary` now reports EDA event listeners.** The bean/wiring
  summary logged at startup surfaced `event_listeners` (`@app_event_listener`),
  `message_listeners`, `cqrs_handlers`, `scheduled_tasks`, `async_methods`, and
  `post_processors` — but **omitted EDA `@event_listener` subscriptions**
  (tracked under `event_listeners_eda`). So a service that wired EDA listeners saw
  them reported as absent in the summary, which is misleading when using the
  summary to diagnose noop-wiring (as `debugging-async-services` recommends). The
  EDA listeners were correctly subscribed and dispatched — only the summary line
  under-reported them. The summary now includes `event_listeners_eda`; the field
  assembly was extracted to a testable `pyfly.core.application._wiring_summary_fields`
  helper with regression tests. No behavioural change to event subscription or
  dispatch. Found while validating the `implement-eda` skill (the skill and the
  eda/messaging runtime were already correct).

---

## v26.06.08 (2026-06-05)

### Fixed

- **Data-backed scaffolds now ship passing tests.** `pyfly new <name> --features
  data-relational` (or `data-document`) generated an **async, DB-backed**
  `TodoService`/`TodoRepository`, but the CLI's `test_todo_service.py.j2` template
  emitted only **synchronous** tests that called those async methods without
  `await` (and constructed the repository with no session) — so a freshly
  scaffolded data project failed `pytest` out of the box with 5 errors
  (`coroutine object has no attribute …` / `object of type coroutine has no
  len()`). The test template now branches on the selected feature: a real
  in-memory SQLite async test for `data-relational`, a fast async test with a
  mocked repository for `data-document`, and the original synchronous in-memory
  test otherwise. Added regression tests (`tests/cli/test_scaffold_todo_tests.py`)
  asserting data-backed scaffolds emit async tests and the plain scaffold stays
  synchronous; verified end-to-end that a freshly generated `data-relational` and
  `data-document` project each pass `pytest` (5 passed) out of the box. The
  `data` runtime, the data adapters, and the `implement-data-repository` skill
  were already correct — this was purely a scaffold-generator (CLI template) bug.

---

## v26.06.07 (2026-06-05)

### Fixed

- **Web request-binding markers are now type-checker transparent.** `PathVar`,
  `QueryParam`, `Body`, `Header`, `Cookie`, `File`, and `Valid` (in
  `pyfly.web.params`) were plain `Generic[T]` classes, so `mypy --strict` saw a
  handler parameter `order_id: PathVar[str]` as a `PathVar[str]` object rather
  than `str` — meaning user controllers written exactly as the docs show could
  not pass strict type-checking without `# type: ignore`/`cast`. The markers are
  now `Annotated[T, <sentinel>]` aliases, so a type checker sees `PathVar[str]`
  as `str` and `Valid[Body[Order]]` as `Order`, while the binder recovers the
  source from the annotation metadata at runtime via the new
  `pyfly.web.params.inspect_binding`. Runtime binding semantics are unchanged
  (path/query/body/header/cookie/file resolution, `Valid[...]` validation, and
  the `Valid[Model]` → validated-body shorthand all behave identically).
  Internally removed the now-redundant `cast(...)`/`# type: ignore` workarounds
  in `idp/web.py` and `transactional/rest/controllers.py`. The whole tree
  (`mypy src/pyfly`, 607 files) and the full suite stay green.

---

## v26.06.06 (2026-06-05)

### Fixed

- **Web services boot without the `security` extra.** Both web adapters
  (`pyfly.web.adapters.starlette` and `pyfly.web.adapters.fastapi`) collected
  OAuth2 login routes during `create_app()` via an **unconditional**
  `from pyfly.security.oauth2.login import OAuth2LoginHandler`. That module imports
  `pyjwt` at load time, so a `pyfly[web]`-only install (no `pyfly[security]`) —
  exactly what `pyfly new --archetype web-api` / `fastapi-api` produces — crashed
  at app-build time with `ModuleNotFoundError: No module named 'jwt'`. The import is
  now lazy and guarded (`try/except ImportError`): a web-only service boots cleanly,
  and OAuth2 login routes still mount when `pyfly[security]` is installed and an
  `OAuth2LoginHandler` bean is registered. Regression test:
  `tests/web/test_web_only_boot.py`.

---

## v26.06.05 (2026-06-05)

### Fixed

- **`RateLimiter` sync path is now thread-safe.** The token bucket was guarded by
  an `asyncio.Lock`, but the `@rate_limiter` **sync** decorator mutated the bucket
  with no lock at all, so concurrent threaded calls could over-consume tokens
  (race on the read-modify-write of `_tokens`). The bucket now uses a
  `threading.Lock`, and both the async (`acquire`) and sync decorator paths go
  through one locked `_try_acquire()`, so a limiter shared across async tasks and
  sync/threaded callers stays consistent. Same class of fix as the v26.06.01
  Bulkhead change.

---

## v26.06.04 (2026-06-05)

### Documentation accuracy pass

A comprehensive sweep of the docs against the current codebase — no functional
changes.

- **New guide:** `docs/modules/session.md` (HTTP session store, `SessionFilter`,
  in-memory/Redis stores, `pyfly.session.*`) — previously only mentioned inside
  the security guide.
- **README** now advertises the unified structured logging, Spring-style logging
  configuration, and on-by-default **PII redaction** (with the optional
  `pyfly[pii]` / Presidio upgrade); the `pii` extra is listed in the installation
  guide.
- **Indexes refreshed** (`docs/index.md`, `docs/README.md`,
  `docs/modules/README.md`, `docs/adapters/README.md`) so every module/adapter
  guide is linked; fixed the Logging link (was pointing at the observability
  guide).
- **Corrected factual drift across ~37 guides** to match the code, e.g.: the five
  always-active web filters and their ordering; `SecurityException` → HTTP 403;
  relational pool keys (`pool.size`/`max-overflow`/…); `@message_listener`
  `group=`; actuator `beans` `contexts` envelope and the `threaddump`/`prometheus`
  endpoints; health statuses (`UP`/`UNKNOWN`/`OUT_OF_SERVICE`/`DOWN`); `@timed`/
  `@counted`/`@span` work on sync and async; AOP advice sync/async semantics;
  DI error types (`NoSuchBeanError`/`NoUniqueBeanError`/`BeanCurrentlyInCreationError`)
  and the `Registration.factory` field; `Query.get_cache_key` SHA-256; the IDP
  provider/route surface; notification provider adapters; and more.

---

## v26.06.03 (2026-06-05)

### Presidio PII path — now functional + CI-covered

- **`PresidioRedactor` now actually uses Presidio.** It previously passed pyfly's
  regex-oriented entity names (`EMAIL`, `IBAN`, `PHONE`…) to Presidio, whose
  recognizers use different names (`EMAIL_ADDRESS`, `IBAN_CODE`, `PHONE_NUMBER`…),
  so detection found almost nothing and always fell back to regex. It now detects
  with Presidio's **full recognizer set** (including NER for free-text **names**,
  locations, etc.) and then runs the regex pass over the result, so token-types
  Presidio has no recognizer for (JWT, bearer tokens, URL credentials) are still
  masked.
- **Configurable spaCy model** — new `pyfly.logging.redaction.presidio.model`
  (default `en_core_web_lg`). Set a lighter model (e.g. `en_core_web_sm`) where the
  full model is too heavy. If the model isn't installed, redaction falls back to
  regex rather than failing.
- **Opt-in CI job** (`.github/workflows/pii.yml`, `PII / Presidio`) installs
  `pyfly[pii]` + a small spaCy model and exercises the Presidio NER path
  end-to-end. It runs on manual dispatch and automatically only when the redaction
  code changes — the main CI stays fast (it excludes the heavy `pii` extra).

---

## v26.06.02 (2026-06-05)

### Unified logging, Spring-style configuration & PII redaction

A logging overhaul that intercepts and uniformly formats **every** logger, adds
Spring-style file-based configuration, and redacts PII by default.

- **Unified interception & formatting.** All loggers — framework, third-party
  libraries (uvicorn, sqlalchemy, kafka, httpx…), and anything on stdlib
  `logging` — now render through a single formatter, so output shares one
  timestamp/level/structure. The `StructlogAdapter` uses structlog's
  `ProcessorFormatter` + `foreign_pre_chain`; the stdlib fallback uses a matching
  `Formatter`. Previously third-party logs bypassed the framework format
  (bare `%(message)s`).
- **Spring-style configuration.** New `pyfly.logging.*` keys: `format`
  (`console`|`json`|`logfmt`), `pattern.console`/`pattern.file` (logback-style
  layout tokens), `file.name`/`file.path` (file appender), `rolling.*`
  (size-based rotation), and `config` — an external `logging.yaml` (dictConfig)
  or `logging.ini` (fileConfig) escape hatch. Existing `pyfly.logging.level.*` /
  `format` keys are unchanged.
- **PII redaction.** PII is masked in every log record by default via a fast
  built-in regex engine (email, credit-card [Luhn-validated], IBAN, US SSN, JWT,
  bearer tokens, URL credentials, phone; IPv4/IPv6 available but off by default).
  Configurable via `pyfly.logging.redaction.*` (`enabled`, `engine`
  `regex`|`presidio`|`auto`, `entities`, `mask` `placeholder`|`partial`|`hash`,
  `deny-fields`/`allow-fields`, `extra-patterns`). Installing the new
  **`pyfly[pii]`** extra auto-upgrades detection to Microsoft Presidio
  (`engine: auto`); any Presidio failure falls back to regex so a logging
  misconfiguration never crashes the app. An opt-in `redaction.streams.enabled`
  wraps `stdout`/`stderr` to mask raw `print()`/direct writes (the rich CLI
  console is bypassed).

### Docs

- Rewrote the logging guide for the above. Design spec + implementation plan
  added under `docs/superpowers/`.

---

## v26.06.01 (2026-06-05)

### Full-framework parity & wiring remediation

A framework-wide audit against the Java Firefly Framework surfaced ~130 verified
issues — mostly *noop-wiring* (a capability was built but never connected) and
parity gaps. This release fixes them. Most changes are bug fixes or new
auto-wiring; behavior changes that could affect existing apps are called out as
**[behavior]**.

**Web**

- **[behavior]** A missing **required** `QueryParam`/`Header`/`Cookie` (no default
  and a non-`Optional` type) now returns **HTTP 400** (`MISSING_PARAMETER`) instead
  of silently binding `None`. Make a parameter optional with a default or an
  `X | None` type.
- **CORS** is now auto-configured from `pyfly.web.cors.*` (`enabled`,
  `allowed-origins`, `allowed-methods`, `allowed-headers`, `allow-credentials`,
  `exposed-headers`, `max-age`) — secure-by-default disabled, like Spring's
  `CorsAutoConfiguration`. No more hand-passing a `CORSConfig` to `create_app`.
- The `ExceptionConverterService` is now wired into the global error handler:
  non-PyFly exceptions (Pydantic, JSON, `TimeoutError`, plus user `@bean`
  converters) are translated to the right HTTP status before responding.

**Configuration & config-server**

- `get()` and `${...}` placeholder references now use **relaxed** kebab/snake
  matching (`${my-prop.sub-key}` resolves a value stored under `my_prop.sub_key`),
  consistent with `bind()`.
- An **env-only** `PYFLY_<PREFIX>_*` variable with no file entry now binds to a
  `@config_properties` field.
- **Remote config import**: when `pyfly.cloud.config.uri` (or
  `pyfly.config.import`) is set, the app fetches config from a config server at
  startup and merges it at high precedence (non-fatal unless
  `pyfly.cloud.config.fail-fast=true`).
- The **config server now serves HTTP**: `GET/POST /{application}/{profile}[/{label}]`
  and `GET /_list` are mounted when `pyfly.config-server.enabled=true`; `fetch`
  returns the full Spring-Cloud-Config overlay set (app/profile → app/default →
  application/profile → application/default); the filesystem backend root is
  configurable and persistent via `pyfly.config-server.backend.root`.

**Admin dashboard**

- **[behavior]** `pyfly.admin.require-auth` is now **enforced** on every
  `/admin/api/*` route (401 unauthenticated, 403 missing every role in
  `pyfly.admin.allowed-roles`); the SPA shell and static assets stay public.
- **Server mode** (`pyfly.admin.server.enabled`) wires an instance registry,
  mounts `/admin/api/instances`, and reports `serverMode=true`.
- **Client self-registration**: with `pyfly.admin.client.url` +
  `auto-register=true`, the app registers with a remote admin server at startup
  and deregisters at shutdown.
- Selecting the `TRACE` or `OFF` logger level now applies instead of silently
  failing; a beans SSE stream is served at `/admin/api/sse/beans`.

**Observability & actuator**

- Distributed tracing now **exports** spans (the `TracerProvider` previously had
  no span processor, so every `@span` was discarded). Configure via
  `pyfly.observability.tracing.exporter` (`otlp`|`console`|`none`) or the standard
  `OTEL_EXPORTER_OTLP_ENDPOINT`.
- `/actuator/threaddump` reports the correct `className` (module) / `methodName`;
  `/actuator/prometheus` degrades gracefully (503) when `prometheus_client` is
  absent instead of raising.

**Starters**

- Fixed the property keys the `@enable_*_stack` bundles set so the bundled
  adapters actually activate: `pyfly.data.relational.enabled` /
  `pyfly.data.document.enabled`, `pyfly.eda.provider=auto`,
  `pyfly.security.enabled`, and `pyfly.web.actuator.enabled` (the previous keys
  were read by nothing).

**ECM**

- Storage and e-signature adapters are now selected from config
  (`pyfly.ecm.storage.provider` = `local`|`s3`/`aws`|`azure`;
  `pyfly.ecm.esignature.provider` = `noop`|`docusign`|`adobe`|`logalty`) — only
  local + noop were ever wired before. `DocumentService.delete` now reports
  storage-delete failures.

**Plugins**

- Extension points are now registered and type-validated
  (`register_extension_point`/`has_extension_point`; extensions are checked against
  their declared `@extension_point` class). Unloading a plugin
  (`PluginManager.remove`/`unload_all`) now unregisters its extensions.

**Orchestration / resilience / i18n / shell / testing / CLI**

- Orchestration REST: added `GET /api/orchestration/dlq/count`; **[behavior]**
  `GET /api/orchestration/executions` with no `status` now returns in-flight
  executions only.
- `Bulkhead` now uses a single lock-guarded permit counter shared by sync and
  async calls, so a shared bulkhead can no longer desynchronise.
- i18n message substitution now honors `java.text.MessageFormat` quoting
  (`''` → `'`, single-quoted text is literal).
- `@shell_option(type=…, choices=…)` / `@shell_argument(type=…)` overrides are now
  honored by parameter inference.
- `mock_bean(...)` descriptors are now injected into the test `ApplicationContext`,
  so DI-resolved collaborators receive the mock.
- `pyfly new` now honors the package name entered in the interactive wizard.

### Docs

- New module guides for **i18n** and **WebSocket**; updated guides for web,
  configuration, config-server, admin, observability, actuator, ECM, plugins,
  resilience, transactional, validation, shell, testing, and CLI to match the
  changes above; doc indexes refreshed.

---

## v26.06.00 (2026-06-04)

### Spring Boot parity — observability, actuator & configuration

Brings pyfly's observability, actuator, and configuration to drop-in Spring Boot
parity: identical Micrometer metric names, the full `/actuator/*` endpoint surface,
and Spring-style YAML config semantics (Spring's `management.*` key structure under
the `pyfly.*` namespace; legacy keys still work).

- **Observability.** HTTP auto-instrumentation now emits Micrometer's
  `http_server_requests_seconds` (count/sum + `_max` gauge; optional histogram)
  tagged `method`/`uri` (templated, cardinality-safe)/`status`/`outcome`/`exception`.
  The metrics filter is wired directly in `create_app` (it was previously a bean
  built too late to ever join the chain, so HTTP metrics were silently never
  collected). Process/system meters use Micrometer names (`process_uptime_seconds`,
  `process_cpu_usage`, `system_cpu_count`, …). `@timed`/`@counted` follow Micrometer
  naming + tags (`class`/`method`/`exception`, `result` for counters).
- **Actuator.** On by default with Spring-exact secure exposure
  (`pyfly.management.endpoints.web.exposure.include`, default `health,info`),
  configurable base-path, and a now-registered `/actuator/prometheus`
  (pinned to `version=0.0.4`). `/actuator/metrics` returns Micrometer JSON
  (dot names, `COUNT`/`TOTAL_TIME`/`MAX`, `availableTags`, `?tag=` drill-down).
  New endpoints: `configprops`, `mappings`, `scheduledtasks`, `threaddump`,
  `caches`, `conditions`, `httpexchanges`; `/actuator/beans` uses the `contexts`
  envelope; loggers use the Spring shape (`WARN`/`OFF`, `GET`/`POST /loggers/{name}`,
  groups). The Starlette and FastAPI adapters share one wiring path.
- **Health.** Severity-based status aggregation (`UP`/`UNKNOWN`/`OUT_OF_SERVICE`/`DOWN`),
  503 for down states, `show-details`/`show-components` config, `/health/{component|group}`.
  The DB and CQRS health indicators are now registered and conform to the protocol.
- **Configuration.** Relaxed binding (kebab→snake), env-var overrides visible to
  `@config_properties` binding and type-coerced, ordered property sources, and secret
  masking (incl. URI userinfo passwords). The admin Configuration/Environment views
  are sorted, grouped, source-attributed, and masked; the admin Metrics view uses the
  Prometheus names and is now SSE-push driven.
- **Fixes.** mongomock + beanie 2.x test compatibility shim; `install.sh` now probes
  version-suffixed interpreters (`python3.13`/`3.12`) so it no longer aborts when the
  bare `python3` is an older build.

## v26.05.12 (2026-05-31)

### Admin dashboard — responsive cards, fullscreen, navbar polish

- **Fullscreen / expand cards.** New reusable affordance: the **Bean Graph** and
  **Log Viewer** cards gain a maximize button that expands them to fill the
  viewport (Escape to exit) — ideal for exploring a large dependency graph or a
  busy log stream. The expanded card re-parents to the document root so it sits
  above the page (the ⌘K palette, toasts and the bean detail panel still layer
  correctly on top).
- **Responsive sizing.** The dependency graph now scales with the viewport
  (was a fixed 600px) and re-lays out on window resize / fullscreen toggle; the
  log output grows with the window instead of a fixed 600px cap.
- **Bean Graph** also gains a **Reset view** control (clears pan/zoom).
- **Loggers** view: an **Effective Level Distribution** bar (share of each level)
  and the table now scrolls within a viewport-relative height with a sticky header.
- **Metrics** view: the metric-list card now stretches to the full height of the
  detail panel (was capped at 520px) and scrolls internally, so it uses the
  available vertical space.
- **Navbar & sidebar.** The sidebar brand is now exactly the navbar height so the
  two top bars line up across the split; the brand shows the pyfly wordmark only.
  The navbar gains a live auto-refresh status pill and tidier, grouped controls.

---

## v26.05.11 (2026-05-31)

### Admin dashboard — loading skeletons & consistent empty states

A cross-cutting polish pass over every view:

- **Skeleton loaders.** While a view fetches its data it now shows a shimmer
  skeleton that mirrors the eventual layout (stat cards + table/cards) instead of
  a bare spinner, so the page doesn't jump and loads feel faster. New reusable
  `components/skeleton.js` (`pageSkeleton`, `skeletonStatCards`, `skeletonTable`,
  `skeletonCard`, `skeletonLine`); theme-aware sheen; honours
  `prefers-reduced-motion`.
- **Consistent empty / error states.** "No data" and "failed to load" panels are
  now a single iconographic component (`components/empty-state.js` —
  `createEmptyState` / `createEmptyStateCard`) with a fitting icon, a clear title
  and a helpful sentence, replacing the ad-hoc title+text blocks scattered across
  views. Errors use a danger-tinted alert icon and preserve the error message.
- Applied across all 17 views; behaviour is otherwise unchanged (data handling,
  SSE/chart lifecycle and cleanup are untouched). Verified live across every view
  with zero console errors.

---

## v26.05.10 (2026-05-31)

### Admin dashboard — HTTP request analytics on Traces

- The **Traces** view now leads with **live request analytics** computed from the
  trace stream:
  - **Stat cards**: Total Requests, Avg Duration, **Error Rate** (4xx+5xx %, tinted
    amber/red when elevated), and Max Latency.
  - **Status Mix**: a segmented bar + legend showing the 2xx/3xx/4xx/5xx split with
    counts and percentages.
  - **Latency Distribution**: a histogram across latency buckets (<10 ms … ≥1 s)
    plus a **p50 / p90 / p95 / p99** percentile strip.
- Everything updates live as requests arrive (debounced) and resets on **Clear**.
- The client trace buffer is now **bounded to 500 entries** (matching the server
  ring buffer): the in-memory array, the table DOM and the per-refresh analytics
  cost no longer grow without bound on a long-lived dashboard tab.
- Responsive (cards/charts stack and resize on mobile, dark + light themes) and
  accessible (the decorative mix bar is `aria-hidden`; the legend carries the
  numbers). Avg Duration reads `--` (not `0.0 ms`) when no trace carries a duration.

---

## v26.05.09 (2026-05-31)

### Admin dashboard — live time-series metrics

- **Live trend on the Metrics view.** Selecting a numeric metric now opens a
  rolling **time-series chart** (Chart.js, themed) that polls the metric on the
  configured refresh interval and keeps a 60-point window — replacing the old
  static value snapshot.
- **Value / Rate toggle.** Switch between the absolute value and a per-second
  delta (Δ/s); a downward step is shown honestly (real gauge decrease or counter
  reset) rather than smoothed away.
- **Pause/Resume** the live feed, a **Current / Min / Max / Avg** summary strip,
  and a **measurement selector** for multi-series (tagged) Prometheus metrics —
  switching reseeds the series. The measurements table refreshes live too.
- Non-numeric metrics (e.g. `python.version`) show a snapshot with a clear note
  instead of an empty chart. Rapid metric switching and navigation are race-safe
  (a load-generation token drops superseded fetches and poll ticks) and tear down
  the timer + chart on exit — no dangling intervals.
- **Responsive.** The list/detail split stacks on mobile and the chart canvas
  resizes; verified zero horizontal overflow at 390px and side-by-side at 1440px,
  in both dark and light themes.

### Admin dashboard — cache correctness

- The SPA shell (`index.html`) is now served with `Cache-Control: no-cache`, so
  the version-stamped (`?v=…`) asset URLs are actually revalidated after a
  framework upgrade. Previously a heuristically cached shell could keep pointing
  at the prior version's CSS/JS.

---

## v26.05.08 (2026-05-31)

### Admin dashboard — ⌘K command palette

- A keyboard-first **command palette**: press <kbd>⌘K</kbd> / <kbd>Ctrl-K</kbd>
  (or the new navbar **Search** button) to fuzzy-filter every view plus quick
  actions (toggle theme, wallboard mode) and jump on <kbd>Enter</kbd>.
- Full keyboard navigation (↑/↓ with clamping, Enter to run, Esc to close),
  click-to-run, and a blurred modal backdrop. Brand-green active state, Maven Pro.
- Reuses the sidebar's navigation definition (now exported) so the palette
  always stays in sync with the nav. The navbar Search trigger collapses to an
  icon on mobile.

---

## v26.05.07 (2026-05-31)

### Admin dashboard — brand refresh & UI foundation

First pass of the best-in-class admin dashboard overhaul.

- **Logo-aligned theme.** The palette is retargeted to the pyfly logo's vivid
  lime-green brand — accent/primary, sidebar, focus/active states and all chart
  palettes are green; dark surfaces shifted from navy to a desaturated
  dark-forest charcoal. Light theme accents greened to match.
- **Typography.** Switched the UI font to **Maven Pro** (rounded,
  friendly-professional — matches the logo), keeping JetBrains Mono for
  tabular/numeric data.
- **Stat cards.** Implemented the previously-empty overview stat-card icons
  (health / beans / uptime / profiles) and refined card depth (subtle gradient,
  hover lift, bolder headers).
- **Asset caching.** Admin static assets now serve with `Cache-Control: no-cache`
  and the SPA injects a `?v={__version__}` query, so theme/JS updates are picked
  up on upgrade instead of being served stale from the browser cache.
- **Responsive.** Verified zero horizontal overflow at mobile (390px) and desktop
  (1440px); mobile drawer, stacked stat cards and horizontally-scrollable tables
  all behave.
- `pyfly.__version__` kept in sync with the packaged version.

---

## v26.05.06 (2026-05-31)

### Hardening pass — framework-wide bug fixes

A deep audit of the whole framework surfaced a class of *silent wiring gaps*
and correctness bugs — features that existed but were never connected to the
runtime path, so the test suite passed while the behaviour was broken. This
release fixes them. The full test suite passes and CI (`ruff`, `ruff format`,
`mypy --strict`) is green.

#### Admin dashboard

- **HTTP traces are now recorded.** The `TraceCollectorFilter` was resolved
  from the DI container at `create_app()` time — before beans are instantiated —
  so it was always `None` and never joined the request filter chain. It is now
  created and owned by `create_app` and wired into the chain; `/admin/api/traces`
  and the SSE trace stream show real traffic.
- **Live updates (SSE) now stream.** `WebFilterChainMiddleware` buffered the
  *entire* response body before returning, which hung every infinite SSE stream
  (this broke **all** Server-Sent Events framework-wide, not just admin). The
  filter chain now forwards streaming responses incrementally.
- **Server info** resolves lazily instead of showing `unknown`.

#### Dependency injection & AOP

- **Same-type beans no longer collapse.** Two `@bean` methods returning the same
  concrete type overwrote each other in the type-keyed registry and vanished
  from `list[T]` resolution. All registrations are now tracked and
  `resolve_all`/`list[T]` returns every bean.
- **AOP advice is woven regardless of registration order.** Bean post-processing
  is now two-pass (all `before_init`, then `post_construct`+`after_init`), so a
  target initialised before its `@aspect` is still advised.
- **A side-effecting `@property` no longer aborts startup.** Weaving, scheduled-
  task discovery and every context wiring/lifecycle scan now look attributes up
  statically (`inspect.getattr_static`) instead of triggering property getters.
- **`RequestContextFilter` is wired by default**, so `REQUEST`-scoped beans and
  `@pre_authorize`/`@post_authorize` work out of the box.

#### Web

- `RequestLoggingFilter`/middleware no longer crash on every request when
  `structlog` is not installed (new `pyfly.logging.get_logger` shim).
- The FastAPI adapter now generates a correct OpenAPI document for controller
  routes and honours `@controller_advice` global exception handlers.
- The health-indicator rescan hook now actually runs after startup, so
  `/actuator/health` reflects `DOWN` subsystems instead of always reporting `UP`.
- `/actuator/prometheus` returns the Prometheus text exposition format (was JSON).

#### Transactional engine

- **Workflow `@compensation_step` now executes on failure** — completed
  compensatable steps are rolled back in reverse order.
- **Transactional REST controllers** (`/api/orchestration`, `/dlq`, `/workflow`)
  are now mounted as HTTP routes.
- The saga compensator records compensation outcomes, so
  `SagaResult.compensated`/`compensation_result` are populated.
- Saga stale-recovery no longer raises `TypeError` (`started_at` is persisted as
  a `datetime`; `get_stale` tolerates ISO strings).
- Workflow `@wait_for_all`/`@wait_for_any` timeouts are honoured (no unbounded waits).
- Fire-and-forget child workflows return the real child correlation id.

#### CQRS

- The query cache adapter now receives the `CacheAdapter`, so `@cacheable`
  queries are actually cached.
- Domain-event publishing is wired when an EDA/messaging producer bean is
  present (was a permanent no-op).

#### EDA, messaging & scheduling

- The EDA circuit breaker no longer gets permanently stuck `OPEN`.
- Kafka/RabbitMQ message-broker adapters handle `@message_listener` subscriptions
  that arrive after `start()` (they previously never consumed).
- A scheduled `fixed_delay` task that raises no longer kills its loop.

#### Data, config, event sourcing, notifications, callbacks

- Derived-query stub detection no longer misclassifies documented repository
  methods as real implementations (SQLAlchemy + MongoDB).
- MongoDB derived-query `LIKE` wildcards (`%`, `_`) are now translated to regex.
- `Config.bind()` resolves `${...}` placeholders and binds nested dataclass fields.
- `ConfigServer` filesystem backend writes back the file `fetch()` reads, so
  saves are no longer silently shadowed by a stale `.yaml`.
- The event-sourcing `ProjectionRunner` no longer advances its cursor past a
  failed event (at-least-once, in-order; was silent data loss).
- The SMTP notification provider no longer drops BCC recipients.
- Outbound callback/webhook HMAC signatures are computed over canonical JSON
  (were computed over `str(dict)` — unverifiable).

#### Internal

- `pyfly.__version__` is back in sync with the packaged version (it was stale).
- Lint/format/type fixes across the EDA adapters and correlation surface.

---

## v26.05.05 (2026-05-19)

### Fixed — `PostgresEventBus` is multi-worker safe

The Postgres EDA adapter (`pyfly.eda.adapters.postgres`) used a
per-group cursor (`pyfly_eda_offsets.last_event_id`) without any
row-level claim, so scaling consumers in the same group resulted in
**every replica dispatching every event in parallel**. The
`WHERE last_event_id < $1` guard on the cursor-advance UPDATE only
prevents going backwards — it doesn't prevent duplicate dispatch when
two replicas read the same offset concurrently.

Wrapped `_drain` in `pg_try_advisory_lock(group_key)`. The key is a
deterministic SHA-256 fold of the consumer-group name into a signed
bigint. Whoever wins the lock drains the outbox; everyone else
returns immediately and waits for the next NOTIFY or poll tick.
Session-level lock — auto-releases on connection death, so a crashed
worker never zombies the group.

The Kafka and Redis Streams adapters were already safe (their
respective brokers handle competitive consumption natively).

Helper `_group_lock_key()` exposed for tests; pinned in
[`tests/eda/test_postgres_event_bus.py::TestGroupLockKey`](tests/eda/test_postgres_event_bus.py).

---

## v26.05.04 (2026-05-08)

### Fixed — `pyfly.security` no longer needs `pyjwt` to import

`pyfly.security/__init__.py` used to eagerly re-export
`SecurityMiddleware`, which transitively imported the starlette
adapter and `pyjwt` at module load time. The chain meant that
`import pyfly` itself failed when those optional packages were
missing — even for non-HTTP services that just want the kernel + DDD
primitives.

The import is now wrapped in `try / except ImportError`, matching the
pattern already used for `JWTService` and `BcryptPasswordEncoder`.
Optional symbols (`SecurityMiddleware`, `JWTService`,
`BcryptPasswordEncoder`) only land in the `__all__` export list when
their underlying packages (`starlette`, `pyjwt`, `bcrypt`) are present.

Regression test pinned in
[`tests/security/test_optional_imports.py`](tests/security/test_optional_imports.py).

### Verified — bare-wheel install works end-to-end

* `pip install pyfly` (no extras) → `pyfly.domain` primitives
  importable, no infra deps required.
* `pip install "pyfly[web,cqrs,transactional,eventsourcing]"` →
  `PyFlyApplication`, `@enable_*_stack` decorators, and
  `register_*_stack(app)` imperative API all work without `pyjwt`
  installed.

---

## v26.05.03 (2026-05-08)

### Changed — starter decorators are now functional

The ``@enable_*_stack`` decorators (`enable_core_stack`,
`enable_application_stack`, `enable_data_stack`,
`enable_domain_stack`) used to set a marker attribute that nothing
read at boot, so the bundle they advertised did not actually take
effect. They now inject their property defaults between framework
defaults and the user's ``pyfly.yaml``:

```
framework defaults  <  starter defaults  <  user pyfly.yaml  <  profiles  <  env
```

`Config.from_sources()` accepts a new ``starter_defaults`` parameter
that ``PyFlyApplication.__init__`` populates by scanning the
application class for ``__pyfly_starter_*__`` attributes. Auto-configs
guarded on ``pyfly.X.enabled = "true"`` (CQRS, EDA, cache,
event sourcing, transactional, IDP, etc.) now wire up automatically
when the matching starter is applied.

### Added — `@enable_web_stack` (new)

Pure web-tier bundle separate from `@enable_core_stack`. Activates
``pyfly.web``, ``pyfly.server``, ``pyfly.observability``,
``pyfly.actuator`` and ``pyfly.resilience`` — useful for HTTP/REST
APIs that don't need EDA, CQRS, or cache. Java rolls these into
``starter-core``; .NET rolls them into ``Starter.Core``; pyfly keeps
them split so a non-HTTP service (worker, scheduler, CLI tool) can
opt out of the web stack entirely.

### Added — imperative `register_*_stack(app)` API

Every starter now ships an imperative counterpart for parity with
.NET's ``services.AddFireflyXxx(...)`` extension methods:

* ``register_core_stack(app)``
* ``register_web_stack(app)``
* ``register_application_stack(app)``
* ``register_data_stack(app)``
* ``register_domain_stack(app)``

Imperative registration is **authoritative** — it merges starter
properties on top of whatever's already in the config, including the
user's ``pyfly.yaml``. Mirrors .NET's last-call-wins DI semantics.

### Added — re-exports

Each starter now re-exports the most commonly used types and
decorators of its tier so a controller / service file needs only a
single import line:

* `pyfly.starters.core` re-exports `service`, `component`,
  `configuration`, `rest_controller`, `Autowired`, `Scope`,
  `pyfly_application`, `Command`, `CommandBus`, `CommandHandler`,
  `command_handler`, `Query`, `QueryBus`, `QueryHandler`,
  `query_handler`.
* `pyfly.starters.web` re-exports `rest_controller`, `controller`,
  `controller_advice`, `exception_handler`, `request_mapping`,
  `get_mapping`, `post_mapping`, `put_mapping`, `patch_mapping`,
  `delete_mapping`, `sse_mapping`, `Body`, `PathVar`, `QueryParam`,
  `Header`, `Cookie`, `File`, `UploadedFile`, `Valid`.
* `pyfly.starters.domain` re-exports the full DDD primitive set
  (`Entity`, `ValueObject`, `AggregateRoot`, `DomainEvent`,
  `Specification`, `DomainRepository`, `DomainException`,
  `BusinessRuleViolation`, `AggregateNotFound`) plus the core
  re-exports above.

### Documentation

New module guide [`docs/modules/starters.md`](docs/modules/starters.md)
explains the property-layering model, shows the cross-language
correspondence table (Java / .NET / Python), and documents both the
declarative (decorator) and imperative (function) usage patterns.

---

## v26.05.02 (2026-05-08)

### Added — `pyfly.domain` DDD building blocks

A new pure-Python module that mirrors `fireflyframework-starter-domain`
(Java) and `FireflyFramework.Starter.Domain` (.NET). Zero runtime
dependencies — just standard-library Python — so it imports from any
layer of the application.

- **`pyfly.domain.Entity[TID]`** — base class with identity-based
  equality, transient-vs-persisted distinction, and `(type, id)` hashing.
- **`pyfly.domain.ValueObject`** — marker base for `@dataclass(frozen=True)`
  records with structural equality, immutability, and a uniform
  `replace(...)` helper.
- **`pyfly.domain.AggregateRoot[TID]`** — extends `Entity[TID]` with a
  `pending_events` buffer plus `raise_event` / `pending_events` /
  `clear_events`. Distinct from the event-sourced
  `pyfly.eventsourcing.AggregateRoot`; both coexist.
- **`pyfly.domain.DomainEvent`** — frozen-dataclass base that
  auto-assigns a UUID `event_id` and UTC `occurred_at` timestamp; the
  `event_type` property defaults to the subclass name.
- **`pyfly.domain.Specification[T]`** — composable in-memory predicate
  with `&` / `|` / `~` combinators and a `Specification.of(callable)`
  factory.
- **`pyfly.domain.DomainRepository[A, TID]`** — runtime-checkable
  collection-like protocol (`add`, `find`, `remove`, `next_id`).
- **`pyfly.domain.DomainException`** + **`BusinessRuleViolation`**
  (`code="DOMAIN_RULE_VIOLATION"`) + **`AggregateNotFound`**
  (`code="DOMAIN_AGGREGATE_NOT_FOUND"`) — extend
  `pyfly.kernel.BusinessException` so existing RFC 7807 mappers,
  filters, and `@controller_advice` handlers translate them
  automatically.
- **`pyfly.starters.domain`** now re-exports every primitive above
  alongside `enable_domain_stack`, so a single import line is enough
  for a domain-tier service.

### Added — OrderService sample

`samples/order_service/` is a complete, runnable DDD microservice that
mirrors the layered split used by Java domain services in
[`firefly-oss`](https://github.com/firefly-oss) and the .NET
`FireflyFramework.Samples.OrdersService`:

```
samples/order_service/
├── interfaces/         DTOs + enums (PlaceOrderRequest, OrderDto, OrderStatus)
├── models/             Order aggregate root + repository (port + in-memory adapter)
├── core/               Commands, queries, handlers, mapper, ConfirmOrderSaga
├── web/                @rest_controller exposing /api/v1/orders
├── sdk/                Typed httpx-based client
└── app.py              @pyfly_application + @enable_domain_stack
```

`Order` is a real `AggregateRoot[str]` with state-machine invariants
enforced by `BusinessRuleViolation`. `PlaceOrderHandler` creates and
persists the aggregate and publishes its pending events.
`ConfirmOrderSaga` walks the order through
`PLACED → INVENTORY_RESERVED → PAID → SHIPPED` with full compensation
via three stub external services (`InventoryService`, `PaymentService`,
`ShippingService`). 13/13 end-to-end tests pass against the real CQRS
bus and saga engine — no mocks.

### Fixed — async saga and TCC step support

The `@saga_step`, `@try_method`, `@confirm_method`, and `@cancel_method`
decorators used to wrap the target function with a synchronous
`functools.wraps` adapter. That made `inspect.iscoroutinefunction`
return `False` for `async def` steps, so the engine called them
without `await` and the actual coroutine never ran. The wrappers were
no-ops (they just forwarded args to the original); they have been
removed and the metadata is now attached directly to the original
function. Regression test added at
`tests/transactional/saga/test_async_steps.py`.

### Documentation

- New module guide [`docs/modules/domain.md`](docs/modules/domain.md)
  with end-to-end examples for every primitive.
- README adds a "Domain — DDD Building Blocks" section to the
  Featured Patterns and a row to the Modules table; module count
  updated from 38 to 39.
- ROADMAP marks Phase 4 DDD as complete; Backoffice and Utils remain
  planned.

---

## v26.05.01 (2026-05-07)

### CalVer migration

PyFly switches from SemVer-with-milestone (`0.X.Y-MN`) to **Calendar
Versioning** (`YY.MM.PATCH`), aligning with every other Firefly Framework
sibling (Java, .NET, Go) on the same monthly release cadence. See
[`docs/versioning.md`](docs/versioning.md) for the full convention.

The `26.05.01` release ships exactly the same code as `0.3.0-M1`. No
behaviour change — only:

- `pyproject.toml` `version` field: `0.3.0a1` → `26.5.1` (PEP 440 normalised
  form of `26.05.01`).
- `pyfly.__version__`: `"0.2.0-M11"` → `"26.05.01"`.
- `install.sh` `PYFLY_VERSION`: `0.2.0-M11` → `26.05.01`.
- README badge, install commands, "Current" line, and CLI doctor example all
  show the new version.
- `docs/versioning.md` rewritten for the CalVer convention.
- `Development Status` classifier bumped to `4 - Beta` to reflect the
  Java-parity payload that landed under the previous milestone.

The previous tag (`v0.3.0-M1`) and its GitHub release stay in place for
historical reference; new clones, badges, and install-from-release links
should use `v26.05.01`.

---

## v0.3.0-M1 (2026-05-07)

### Java framework parity push — major release

This milestone closes the parity gap with the Java Firefly Framework
(``fireflyframework-orchestration`` and the surrounding modules). It rewrites
the transactional engine from scratch and adds nine missing modules.

### Added — additional adapters & meta-packages
- **IDP adapters**: ``KeycloakIdpAdapter``, ``AwsCognitoIdpAdapter``,
  ``AzureAdIdpAdapter`` (alongside the existing ``InternalDbIdpAdapter``).
- **ECM storage adapters**: ``AwsS3StorageAdapter``, ``AzureBlobStorageAdapter``.
- **ECM e-signature adapters**: ``DocuSignESignatureAdapter``,
  ``AdobeSignESignatureAdapter``, ``LogaltyESignatureAdapter``.
- **Notification provider adapters**: ``SendGridEmailProvider``,
  ``TwilioSmsProvider``, ``FirebasePushProvider``, ``ResendEmailProvider``.
- **Client protocols**: ``SoapClient``/``SoapClientBuilder``,
  ``GrpcClientBuilder``, ``GraphQLClient``/``GraphQLClientBuilder``,
  ``WebSocketClient``/``WebSocketClientBuilder``.
- **Config server**: ``pyfly.config_server`` with
  ``ConfigServer``/``ConfigClient`` and filesystem + in-memory backends.
- **Starter meta-packages**: ``pyfly.starters`` exposing
  ``enable_core_stack``, ``enable_application_stack``, ``enable_data_stack``,
  ``enable_domain_stack`` mirroring the Java starter modules.
- **Extra domain validators**: ``is_valid_date``, ``is_valid_datetime``,
  ``is_valid_national_id``, ``is_valid_sort_code``, ``is_valid_interest_rate``.

### Added — transactional engine, complete rewrite
- **`pyfly.transactional.core`** — new shared foundation: `ExecutionContext`,
  `ExecutionStatus`, `ExecutionPattern`, `RetryPolicy`, `TopologyBuilder`,
  `ArgumentResolver`, `StepInvoker`, `BackpressureStrategy` (adaptive,
  batched, circuit-breaker), `OrchestrationEvents` /
  `CompositeOrchestrationEvents` / `LoggerOrchestrationEvents`,
  `OrchestrationMetrics`, `OrchestrationTracer`, `DeadLetterService`,
  `RecoveryService`, `OrchestrationScheduler`, `OrchestrationValidator`,
  `EventGateway`, `ExecutionReport`, `InMemoryPersistenceProvider`.
- **`pyfly.transactional.workflow`** — entirely new pattern: `@workflow`,
  `@workflow_step`, `@wait_for_signal`, `@wait_for_timer`,
  `@wait_for_all`/`@wait_for_any`, `@child_workflow`, `@compensation_step`,
  `@workflow_query`, `@on_workflow_complete`/`@on_workflow_error`,
  `@scheduled_workflow`, plus `WorkflowEngine`, `WorkflowExecutor`,
  `WorkflowRegistry`, `SignalService`, `TimerService`,
  `ChildWorkflowService`, `ContinueAsNewService`, `WorkflowQueryService`,
  `WorkflowBuilder`.
- **Persistence adapters** — `pyfly.transactional.persistence.RedisPersistenceProvider`,
  `CachePersistenceProvider`, `SqlAlchemyPersistenceProvider`.
- **REST controllers** — `OrchestrationController`, `DeadLetterController`,
  `WorkflowController` exposing list/start/signal/retry endpoints.
- **HealthIndicator** + composite `OrchestrationHealthIndicator`.
- `OrchestrationBuilder` root + `SagaBuilder` + `TccBuilder` for programmatic
  pattern definition.
- `@scheduled_saga`, `@scheduled_tcc`, `@step_event`, `@tcc_event`
  annotations.

### Added — new modules
- **`pyfly.eventsourcing`** — `AggregateRoot`, `EventStore` (in-memory and
  SQLAlchemy), `SnapshotStore`, `TransactionalOutbox`, `Projection` /
  `ProjectionRunner`, `EventUpcaster`, `EventSourcedRepository`.
- **`pyfly.callbacks`** — outbound callback dispatcher with HMAC signing,
  retries, configurable subscriptions and execution tracking.
- **`pyfly.webhooks`** — inbound webhook ingestion with signature validation,
  idempotency dedup, and pluggable listeners.
- **`pyfly.notifications`** — email / SMS / push abstractions with port
  pattern and dummy + SMTP adapters.
- **`pyfly.idp`** — identity provider port + internal-DB adapter with bcrypt
  password hashing, user / session / role management.
- **`pyfly.ecm`** — document storage, metadata, folders, e-signature ports
  with local-filesystem and no-op adapters.
- **`pyfly.plugins`** — pluggable module system: `@plugin`, `@extension`,
  `@extension_point`, `PluginManager`, `PluginDependencyResolver`,
  `ExtensionRegistry`.
- **`pyfly.rule_engine`** — YAML-based business rules with logical
  composition, batch evaluation and an in-memory rule-set repository.

### Added — EDA enhancements
- `EventCircuitBreaker`, `InMemoryEdaDeadLetterStore`,
  `JsonEventSerializer` / `AvroEventSerializer` / `ProtobufEventSerializer`,
  `HeaderEventFilter` / `PredicateEventFilter`.

### Added — domain validators (`pyfly.validation.domain`)
- `is_valid_iban` / `valid_iban`, `is_valid_bic` / `valid_bic`,
  `is_valid_phone_number`, `is_valid_credit_card`, `is_valid_cvv`,
  `is_valid_currency_code`, `is_valid_amount`, `is_valid_account_number`,
  `is_valid_tax_id`, `is_valid_pin`, `is_strong_password`.

### Tests
- 2700+ tests passing, ~135 new tests for the new modules.

---

## v0.2.0-M11 (2026-03-01)

### Fixed
- **Thread-safe singleton initialization**: DI container now uses RLock with double-check pattern to prevent duplicate singleton creation under concurrent access
- **Condition list inheritance**: `@conditional_on_*` decorators now copy conditions via `cls.__dict__` instead of `getattr()` to prevent cross-class mutation through MRO
- **`@transactional` rollback_for semantics**: Replaced `session.begin()` context manager with explicit `begin()`/`commit()`/`rollback()` to support selective rollback matching Spring's `@Transactional`
- **SecurityException status code**: Base `SecurityException` now maps to 403 (Forbidden) instead of 401; `UnauthorizedException` subclass retains 401
- **`@secure` decorator**: Authorization failures now raise `ForbiddenException` (403) instead of base `SecurityException`
- **Security context bridge**: `SecurityMiddleware` now sets `security_context` on both `request.state` and `RequestContext` for `@pre_authorize`/`@post_authorize`
- **Lazy controller race condition**: Added `asyncio.Lock` with double-check to prevent duplicate bean resolution on concurrent first requests
- **Parameter coercion errors**: `_coerce()` now raises `InvalidRequestException` (HTTP 400) instead of unhandled `ValueError`/`TypeError`
- **Bulkhead TOCTOU**: Replaced `semaphore.locked()` check with `_active >= _max_concurrent` for consistent capacity tracking
- **`asyncio.get_event_loop()`**: Replaced 3 occurrences with `get_running_loop()` to avoid deprecation warnings and ensure correct loop in nested contexts

### Changed
- **Resilience sync/async support**: All 4 resilience decorators (`@fallback`, `@rate_limiter`, `@time_limiter`, `@bulkhead`) now detect sync functions via `inspect.iscoroutinefunction` and wrap accordingly
- **Event bus optimization**: Listeners are pre-sorted at subscribe time instead of on every `publish()` call
- **Repository dynamic PK**: `find_all_by_ids()` and `delete_all()` use `_pk_column` property (via `sa_inspect`) instead of hardcoded `.id`
- **Nested repository patching**: `_patch_repositories()` now patches repositories one level deep into nested services
- **Kahn's algorithm**: `_sort_bean_methods` uses `collections.deque` instead of `list.pop(0)` for O(1) popleft
- **Auto-config logging**: `ImportError` during entry point discovery now logged at DEBUG level instead of silently swallowed
- **Exception handling**: `_inject_autowired_fields` catches `NameError` specifically (not bare `Exception`) and logs a warning
- **Filter chain**: Fast path bypasses response buffering when no filters are registered; 100MB body size guard prevents OOM

---

## v0.2.0-M10 (2026-02-28)

### Changed
- **uv-first tooling**: Migrated project from pip-centric to uv-first across all surfaces (CI, scaffolding, installer, docs, error messages)
- **PEP 735 dependency-groups**: Moved dev/test dependencies (`pytest`, `ruff`, `mypy`, `mongomock-motor`, `jsonpath-ng`) from `[project.optional-dependencies].dev` to `[dependency-groups].dev`; `mongomock-motor` now persists across `uv sync`
- **CI workflow**: Changed `uv sync --extra dev` → `uv sync --all-extras --group dev` in all CI jobs
- **Scaffolded templates**: `pyproject.toml.j2` uses `[dependency-groups]`, `readme.md.j2` shows uv-first Quick Start, `dockerfile.j2` uses multi-stage uv build
- **`install.sh`**: Added uv detection — uses `uv pip install` when available, falls back to pip
- **`pyfly doctor`**: Now checks for `uv` instead of `pip` as required package manager
- **Tool-neutral error messages**: All `pip install pyfly[xxx]` messages in source code changed to "Install the xxx extra: pyfly[xxx]"
- **Documentation**: All `docs/**/*.md` and `README.md` updated to show uv as primary tool with pip as fallback

### Removed
- **`cqrs` extra**: Removed empty `[project.optional-dependencies].cqrs = []` (CQRS module has no external deps)
- **`testing` extra**: Moved `jsonpath-ng` to `[dependency-groups].dev`
- **`dev` extra**: Replaced by `[dependency-groups].dev` (PEP 735)

### Added
- **`.python-version`** file (`3.12`) for uv auto-detection

---

## v0.2.0-M9 (2026-02-20)

### Added
- **Method-level security**: `@pre_authorize` and `@post_authorize` decorators with SpEL-style expressions (`hasRole`, `hasPermission`, `isAuthenticated`) evaluated against `RequestContext`
- **DI-aware `@transactional`**: Full transaction management with `Propagation` enum (REQUIRED, REQUIRES_NEW, SUPPORTS, NOT_SUPPORTED, NEVER, MANDATORY) and `Isolation` enum, ContextVar-based session propagation, automatic Repository patching
- **`async_sessionmaker` bean**: Exposed as injectable DI bean for `@transactional` and custom session management
- **Kubernetes probes**: `ProbeGroup` enum (LIVENESS, READINESS), `/actuator/health/liveness` and `/actuator/health/readiness` endpoints with independent indicator grouping
- **Pydantic `@config_properties`**: `Config.bind()` extended to support Pydantic `BaseModel` subclasses with `model_validate()` for fail-fast validation, type coercion, and nested model binding
- **`SoftDeleteMixin`**: Opt-in `deleted_at` column with `is_deleted` property for soft delete support
- **`VersionedMixin`**: Opt-in `version` column with SQLAlchemy `version_id_col` for automatic optimistic locking (`StaleDataError` on concurrent modification)
- **`SoftDeleteRepository`**: Repository subclass with soft-delete-aware CRUD operations (`delete`, `find_all`, `restore`, `hard_delete`, `find_all_including_deleted`)

### Changed
- `RelationalAutoConfiguration`: Refactored to expose `async_session_factory` as a separate bean; `async_session` now depends on it
- `HealthAggregator.add_indicator()`: Accepts optional `groups` parameter for probe group membership

---

## v0.2.0-M8 (2026-02-20)

### Added

- **HttpSecurity DSL**: Fluent builder for URL-level access control — `http_security.authorize_requests().request_matchers("/api/**").authenticated()` with `AccessRule` types (PERMIT_ALL, DENY_ALL, AUTHENTICATED, HAS_ROLE, HAS_ANY_ROLE, HAS_PERMISSION) and RFC 7807 problem+json error responses
- **HttpSecurityFilter**: New WebFilter at HP+350 that evaluates `SecurityRule` chains, reads `SecurityContext` from `request.state`, and returns 401/403 on access denial
- **OAuth2 authorization_code login flow**: `OAuth2LoginHandler` with 3 routes — authorization redirect, callback/code exchange, and session logout — with CSRF state validation and automatic `SecurityContext` persistence in session
- **OAuth2SessionSecurityFilter**: WebFilter at HP+225 that restores `SecurityContext` from session on each request
- **OAuth2LoginAutoConfiguration**: Auto-configures `OAuth2LoginHandler` and `OAuth2SessionSecurityFilter` when `pyfly.security.oauth2.login.enabled=true`
- **Data auditing**: `AuditingEntityListener` wires SQLAlchemy ORM `before_insert`/`before_update` events on `BaseEntity` (with `propagate=True`) to auto-populate `created_at`, `updated_at`, `created_by`, and `updated_by` fields from `RequestContext`
- **`@query` for MongoDB**: `MongoQueryExecutor` compiles `@query`-decorated repository methods into Beanie `find()` or `aggregate()` operations with `:param` placeholder substitution
- **Shared `@query` decorator**: Extracted backend-neutral `@query` decorator to `pyfly.data.query` (re-exported by both SQLAlchemy and MongoDB modules)
- **`@sse_mapping` decorator**: Controller-driven Server-Sent Events — `@sse_mapping("/prices")` on async generator methods, auto-discovered by `SSERegistrar`
- **`SseEmitter`**: High-level SSE emitter with `send()` / `close()` API and async iteration support
- **`format_sse_event()`**: SSE event formatter supporting Pydantic models, dicts, lists, and raw strings with `event:`, `id:`, `retry:` fields

### Changed

- **SecurityFilter ordering**: Moved from default 0 to `HIGHEST_PRECEDENCE + 220` to ensure proper filter chain ordering
- **SecurityContext in RequestContext**: Security filters now write `SecurityContext` into `RequestContext` ContextVar (in addition to `request.state`) for access by data auditing listeners
- **Hexagonal architecture test**: Added `/security/` exemption for httpx imports (required for OAuth2 token exchange)

---

## v0.2.0-M7 (2026-02-19)

### Added

- **WebSocket support**: New `pyfly.websocket` module with `@websocket_mapping` decorator, `WebSocketSession` wrapper, and auto-discovery in `create_app()` via `WebSocketRegistrar`
- **OAuth2 auto-configuration**: Three new auto-configuration classes — `OAuth2ResourceServerAutoConfiguration` (JWKS-based Bearer validation), `OAuth2AuthorizationServerAutoConfiguration` (token endpoint with client_credentials/refresh_token grants), `OAuth2ClientAutoConfiguration` (client registrations from config)
- **OAuth2ResourceServerFilter**: WebFilter for Bearer token validation using `JWKSTokenValidator`, with configurable exclude patterns
- **Session management**: New `pyfly.session` module with `HttpSession`, `SessionStore` Protocol, `InMemorySessionStore`, `RedisSessionStore`, `SessionFilter` middleware, and auto-configuration
- **i18n / locale support**: New `pyfly.i18n` module with `MessageSource` Protocol, `ResourceBundleMessageSource` (YAML/JSON), `AcceptHeaderLocaleResolver`, `FixedLocaleResolver`, and auto-configuration
- **XML serialization**: `dict_to_xml()` / `xml_to_dict()` converters (stdlib xml.etree), `XMLResponse` class, and content negotiation via `Accept` header in controller dispatch
- **`@controller_advice`**: New stereotype for global exception handling across all controllers, with MRO-sorted handler resolution
- **`@shell_method_availability`**: Decorator for conditional shell command registration — unavailable commands are skipped during wiring
- **`@Value` injection**: Existing `Value` descriptor now wired into `Container._inject_autowired_fields()` for config property injection
- **`EventFailureStrategy`**: Configurable strategy (LOG/RAISE) for `CommandBus` event publishing failures

### Fixed

- **InMemoryMessageBroker race condition**: Added `asyncio.Lock` to protect subscriptions and group iterators from concurrent access
- **InMemoryPersistenceAdapter race condition**: Added `asyncio.Lock` to protect saga state store from concurrent mutations
- **Background task lifecycle**: Background tasks created during startup are now tracked and cancelled on `stop()`
- **ASGI pathsend OOM risk**: Changed `read_bytes()` to chunked 64 KB streaming for large file responses

---

## v0.2.0-M6 (2026-02-19)

### Fixed

- **ASGI pathsend extension**: `WebFilterChainMiddleware` now handles the ASGI `http.response.pathsend` extension correctly when running under Granian

---

## v0.2.0-M5 (2026-02-19)

### Added

- **Auto-configuration audit**: 8 new auto-configuration classes bring total to 20, completing Spring Boot-style auto-wiring for all applicable modules
  - `JwtAutoConfiguration` — auto-wires `JWTService` when `pyjwt` is installed and `pyfly.security.enabled=true`
  - `PasswordEncoderAutoConfiguration` — auto-wires `BcryptPasswordEncoder` when `bcrypt` is installed and `pyfly.security.enabled=true`
  - `SchedulingAutoConfiguration` — auto-wires `TaskScheduler` when `croniter` is installed
  - `MetricsAutoConfiguration` — auto-wires `MetricsRegistry` when `prometheus_client` is installed
  - `TracingAutoConfiguration` — auto-wires `TracerProvider` when `opentelemetry` is installed
  - `ActuatorAutoConfiguration` — auto-wires `ActuatorRegistry` and `HealthAggregator` when `pyfly.web.actuator.enabled=true`
  - `MetricsActuatorAutoConfiguration` — auto-wires `MetricsEndpoint` and `PrometheusEndpoint` when actuator is enabled and `prometheus_client` is installed
  - `AopAutoConfiguration` — auto-wires `AspectBeanPostProcessor` unconditionally (always active)
- **Stdlib logging fallback**: `StdlibLoggingAdapter` provides zero-dependency logging when `structlog` is not installed, eliminating the hard `structlog` import in `application.py`
- **Post-processor deduplication**: `ApplicationContext._discover_post_processors()` now performs type-level deduplication, preventing double-weaving when both manual and auto-config post processors exist
- **Container-managed scheduler**: `_wire_scheduled()` now prefers a container-managed `TaskScheduler` bean from auto-configuration before creating one ad-hoc

### Changed

- **MongoDB guarded imports**: `pyfly.data.document.mongodb.__init__` wraps all beanie/motor imports in `try/except ImportError`, preventing crashes when optional dependencies aren't installed

### Fixed

- **Hard import crash**: `pyfly.core.application` no longer crashes with `ImportError` when `structlog` is not installed

## v0.2.0-M4 (2026-02-18)

### Added

- **Pure ASGI middleware**: Rewrote `WebFilterChainMiddleware`, `SecurityMiddleware`, `SecurityHeadersMiddleware`, and `RequestLoggingMiddleware` as pure ASGI middleware classes, eliminating the `BaseHTTPMiddleware` dependency. Fixes `ModuleNotFoundError: No module named 'anyio._backends'` when running with Granian
- **Built-in process metrics**: `MetricsProvider` now collects CPU time (user/system), memory RSS, PID, thread count, uptime, open file descriptors, GC stats per generation, and Python version/implementation without requiring `prometheus_client`. Prometheus metrics are included when available
- **Bean category inference**: Beans without an explicit `@stereotype` decorator are classified by class name suffix (AutoConfiguration, Adapter, Provider, Filter, Middleware, Handler, Factory, Listener) or as "component" instead of "none"
- **Mapping detail panel**: Mappings view shows handler parameters (with types and path/query/body kind), return type, docstring, and response model via `inspect.signature()` extraction. Method breakdown stat cards added
- **Logger descriptions**: 25+ known logger prefixes mapped to human-readable descriptions (e.g., `pyfly.web` → "Web layer (HTTP, routing, filters)"). Reset button returns loggers to NOTSET. Level changes re-fetch to verify
- **Trace detail panel**: Traces now capture query string, client host, content type, user agent, and response content-length. Click-to-detail panel and status code filter pills (All, 2xx, 3xx, 4xx, 5xx) added
- **Wallboard subtitles**: Each tile shows a contextual subtitle (e.g., health component count, top bean stereotype, heap percentage, server version)

### Changed

- **Admin sidebar**: Logo increased from 26px to 36px, vertical divider added, text changed from "Admin" to "Admin Dashboard"
- **Wallboard health tile**: Color is now dynamic based on status (UP → green, DOWN → red, DEGRADED → warning, UNKNOWN → muted) instead of always green
- **Wallboard beans tile**: Shows just the total count instead of verbose stereotype breakdown
- **Wallboard requests tile**: Now displays live trace count from the trace collector instead of "--"
- **Configuration view**: Exposes all top-level config namespaces (e.g., `myapp.*`, `redis.*`), not just `pyfly.*`
- **Metrics view**: Shows built-in/Prometheus source breakdown and metric descriptions

---

## v0.2.0-M3 (2026-02-18)

### Added

- **Admin Wallboard Enhancement**: 9-tile 3x3 grid layout with CPU, GC, Server, and Requests tiles plus live SSE updates
- **Bean Dependency Graph Enhancement**: Click-to-detail panel, real-time search toolbar, stereotype filter pills, dependency highlighting (outgoing/incoming), enhanced tooltips, stats bar
- **Graceful Shutdown**: SQLAlchemy engine lifecycle bean for proper connection pool disposal, SSE stream cancellation handling, configurable shutdown timeout (`pyfly.context.shutdown-timeout`) with `asyncio.wait_for` protection

### Changed

- **Server Startup Output**: Clean Spring Boot-style banner — printed once from CLI process before workers spawn, native server logging suppressed, per-worker startup logs silenced when `workers > 1`
- **Default Workers**: Changed from `os.cpu_count()` to `1` (Spring Boot parity — explicit opt-in for multi-worker)
- **Decorator Typing**: Conditional decorator factories (`conditional_on_class`, `conditional_on_missing_bean`, `conditional_on_property`, `conditional_on_bean`) now return `Callable[[F], F]` instead of `Any`, fixing all `untyped-decorator` mypy strict errors

---

## v0.2.0-M2 (2026-02-18)

### Added

- **Server Abstraction Layer**: Pluggable ASGI servers via `ApplicationServerPort` protocol
  - Granian adapter (Rust/tokio, ~3x faster than Uvicorn, default when installed)
  - Uvicorn adapter (ecosystem standard, fallback)
  - Hypercorn adapter (HTTP/2 and HTTP/3 support)
- **Event Loop Layer**: Pluggable event loops via `EventLoopPort` protocol
  - uvloop (Linux/macOS), winloop (Windows), asyncio (fallback)
- **FastAPI Web Adapter**: First-class peer to Starlette with native OpenAPI support
  - `FastAPIControllerRegistrar` for `@rest_controller` bean discovery
  - Auto-configuration: FastAPI preferred over Starlette when both installed
- **Server Configuration**: `pyfly.server.*` YAML properties with Granian-specific tuning
- **CLI**: `pyfly run --server granian|uvicorn|hypercorn --workers N`
- **Admin Dashboard**: Server info tab with live SSE metrics
- **Scaffolding**: `fastapi-api` archetype in `pyfly new`
- **Installer**: New extras (web-fast, web-fastapi, fastapi, granian, hypercorn)

---

## v0.1.0-M6 (2026-02-18)

### Added

- **`web` archetype** (`pyfly new --archetype web`) — New scaffolding archetype for server-rendered HTML applications. Generates `@controller` endpoints with Jinja2 `TemplateResponse`, `@service` page data providers, HTML templates (`base.html`, `home.html`, `about.html`), static CSS assets, and `StaticFiles` mounting in `main.py`. Includes `jinja2>=3.1` dependency. Default feature: `web`
- **`@controller` runtime support** — `ControllerRegistrar` now discovers both `@rest_controller` and `@controller` stereotypes for route registration. Controllers returning Starlette `Response` objects (e.g., `TemplateResponse`) are passed through unchanged
- **`Request` parameter injection** — `ParameterResolver` now supports injecting the raw Starlette `Request` object into controller method parameters via type hint (`request: Request`). Required for `TemplateResponse` rendering
- **Admin log viewer** — Real-time log viewer with SSE live tail, level-based color-coded badges, filter toolbar (All/ERROR/WARNING/INFO/DEBUG), pause/resume streaming, clear buffer, and auto-scroll. `AdminLogHandler` ring buffer (2000 records) with structlog `ConsoleRenderer` parsing and ANSI escape code stripping
- **Admin cache introspection** — Enhanced cache view with adapter stats (type, entry count), key listing with search, per-key eviction, and bulk evict-all. `InMemoryCache.get_stats()` / `get_keys()` and `RedisCacheAdapter.get_stats()` / `get_keys()` via duck-typed provider

### Changed

- **Web API archetype** — Replaced generic "Item" CRUD example with a "Todo" CRUD example (`title`, `completed`, `description` fields). Files renamed: `item_controller.py` → `todo_controller.py`, `item_service.py` → `todo_service.py`, `item.py` → `todo.py`, `item_repository.py` → `todo_repository.py`, `test_item_controller.py` → `test_todo_service.py`. Added `PUT /todos/{todo_id}` for toggling completion
- **Hexagonal archetype** — All hex templates updated from "Item" to "Todo" naming with `completed` field, `toggle_complete()` methods, and `PUT` mapping in controllers
- **Vendor isolation tests** — Updated to exclude `/cli/templates/` from starlette import leak detection (scaffolding templates legitimately contain starlette imports)

---

## v0.1.0-M5 (2026-02-17)

### Added

- **Transactional engine** (`pyfly.transactional`) — Full port of `fireflyframework-transactional-engine` (Java/Spring Boot) to Python/asyncio. Implements two distributed transaction patterns:
  - **SAGA pattern** — `@saga` and `@saga_step` decorators with DAG-based topological execution, 5 compensation policies (STRICT_SEQUENTIAL, GROUPED_PARALLEL, RETRY_WITH_BACKOFF, CIRCUIT_BREAKER, BEST_EFFORT_PARALLEL), parameter injection via `typing.Annotated` markers (`Input`, `FromStep`, `Header`, `Variable`, `SetVariable`, `FromCompensationResult`, `CompensationError`), retry with exponential backoff and jitter, step timeout via `asyncio.wait_for`, layer concurrency via `asyncio.Semaphore`
  - **TCC pattern** — `@tcc` and `@tcc_participant` decorators with `@try_method`, `@confirm_method`, `@cancel_method` for three-phase Try-Confirm-Cancel transactions, participant ordering, timeout and retry support
  - **Saga composition** — `SagaCompositionBuilder` fluent DSL for orchestrating multiple sagas into a DAG with cross-saga data flow and compensation management
  - **Persistence** — `TransactionalPersistencePort` protocol with `InMemoryPersistenceAdapter` default, state tracking for saga and TCC executions, recovery service for stale/in-flight sagas
  - **Observability** — `TransactionalEventsPort` protocol with `LoggerEventsAdapter` and `CompositeEventsAdapter`
  - **Backpressure** — `BackpressureStrategyPort` protocol with 3 strategies: `AdaptiveBackpressureStrategy`, `BatchedBackpressureStrategy`, `CircuitBreakerBackpressureStrategy`
  - **Compensation error handling** — `CompensationErrorHandlerPort` protocol with 4 handlers: `FailFastHandler`, `LogAndContinueHandler`, `RetryWithBackoffHandler`, `CompositeCompensationErrorHandler`
  - **Auto-configuration** — `TransactionalEngineAutoConfiguration` with 14 `@bean` factory methods, enabled via `pyfly.transactional.enabled=true`
  - **681 tests** including end-to-end integration tests

---

## v0.1.0-M4 (2026-02-17)

### Added

- **Admin dashboard** (`pyfly.admin`) — Spring Boot Admin-inspired embedded management dashboard for monitoring PyFly applications at runtime. 15 built-in views: Overview, Health, Beans, Environment, Configuration, Loggers, Metrics, Scheduled Tasks, HTTP Traces, Mappings, Caches, CQRS (with bus pipeline introspection), Transactions (Saga/TCC visualization), Log Viewer, and Instances (server mode). Real-time SSE updates for health, metrics, and traces (`/admin/api/sse/*`). Server mode with `InstanceRegistry` and `StaticDiscovery` for multi-instance fleet monitoring. Client registration for auto-announcing to a remote admin server. Extensible via `AdminViewExtension` protocol for custom views. Zero-build vanilla JavaScript SPA frontend served from `pyfly.admin.static`. No additional dependencies beyond `pyfly[web]`. Enable with `pyfly.admin.enabled: true`
- **CLI archetype** (`pyfly new --archetype cli`) — New scaffolding archetype for command-line applications. Generates `@shell_component` commands, `@service` business logic, non-ASGI `main.py` entry point, and shell-enabled `pyfly.yaml`. Includes `shell` feature in the feature system with `FEATURE_GROUPS`, `FEATURE_DETAILS`, and `FEATURE_TIPS` entries
- **Shell subsystem** (`pyfly.shell`) — Spring Shell-inspired CLI framework with full DI integration. `@shell_component` stereotype for command classes, `@shell_method` for command declarations, `@shell_option` / `@shell_argument` for explicit parameter overrides. Automatic parameter inference from type hints (positional args, `--options`, `--flags`). `ShellRunnerPort` protocol with `ClickShellAdapter` (Click 8.1+). `CommandLineRunner` and `ApplicationRunner` protocols for post-startup hooks. `ApplicationArguments` for parsed CLI argument access. `ShellAutoConfiguration` via `pyfly.auto_configuration` entry point (enabled with `pyfly.shell.enabled=true`). Install via `pip install pyfly[shell]`

### Changed

- **Decentralized auto-configuration** — `AutoConfigurationEngine` has been removed. Each subsystem now owns its own `@auto_configuration` class (e.g. `CacheAutoConfiguration`, `MessagingAutoConfiguration`, `WebAutoConfiguration`, `RelationalAutoConfiguration`, `DocumentAutoConfiguration`, `ClientAutoConfiguration`). The central `AutoConfigurationEngine.configure()` call is replaced by `discover_auto_configurations()` which discovers `@auto_configuration` classes via the `pyfly.auto_configuration` entry-point group. Third-party packages can register their own auto-configuration classes through the same mechanism. Provider detection (`detect_provider()`) now lives inside each subsystem's auto-configuration class; the core `AutoConfiguration` class only exposes the generic `is_available()` helper
- **`ApplicationContext` Beanie initialization** — `_initialize_beanie()` has been removed from `ApplicationContext`. Beanie ODM initialization is now handled by `BeanieInitializer`, a lifecycle bean registered by `DocumentAutoConfiguration`
- **`SecurityMiddleware` relocated** — Canonical location moved from `pyfly.security` to `pyfly.web.adapters.starlette.security_middleware`. JWT enforcement is now handled by `SecurityFilter` (a `WebFilter` in the filter chain); `SecurityMiddleware` is retained as a `BaseHTTPMiddleware` for backward compatibility
- **`ServiceClient` class removed** — The `pyfly.client.service_client` module (containing the `ServiceClient` class) has been deleted. The `@service_client` decorator remains available in `pyfly.client.declarative` and is exported from `pyfly.client`. HTTP client functionality is provided by the declarative `@http_client` / `@service_client` interface and `HttpClientPort` adapter
- **`pyfly.observability` consolidated** — `pyfly.observability.health` and `pyfly.observability.logging` removed; health and logging concerns are handled by `pyfly.actuator` and `pyfly.logging` respectively
- **`pyfly.cache.types` removed** — Cache type definitions consolidated into `pyfly.cache` package exports

---

## v0.1.0-M3 (2026-02-15)

### Added

- **Spring Data umbrella refactoring** — `pyfly.data` is now a pure commons layer (Page, Pageable, ports, QueryMethodParser). Relational modules moved to `pyfly.data.relational` (Specification, Filter, Query, SQLAlchemy adapter). Document modules moved to `pyfly.data.document` (MongoDB/Beanie adapter). Config prefixes changed to `pyfly.data.relational.*` and `pyfly.data.document.*`. Feature names renamed to `data-relational` and `data-document`. Properties renamed to `RelationalProperties` and `DocumentProperties`
- **MongoDB/Document Database Support** (`pyfly.data.document.mongodb`) — `MongoRepository[T, ID]`, `BaseDocument`, `MongoQueryMethodCompiler`, `MongoRepositoryBeanPostProcessor`, `mongo_transactional`. Install via `pip install pyfly[data-document]`. Beanie ODM initialization is handled by `BeanieInitializer` lifecycle bean (registered by `DocumentAutoConfiguration` in M4)
- `DocumentProperties` configuration (`pyfly.data.document.*` — uri, database, pool sizes)
- Auto-detection of Beanie ODM via `AutoConfiguration.detect_document_provider()` [Superseded in M4: detection now handled by `DocumentAutoConfiguration` registered via `@auto_configuration`]
- CLI scaffolding: `--features data-document` generates Beanie documents, MongoRepository, and MongoDB config. Both `data-relational` and `data-document` can be selected together for multi-backend projects
- Derived query method compilation for MongoDB (reuses shared `QueryMethodParser` + `MongoQueryMethodCompiler`)
- New documentation guide: `docs/guides/data-document.md`
- **Generic repository IDs** — `RepositoryPort[T, ID]` and `Repository[T, ID]` are now dual-generic, accepting any primary key type (UUID, int, str). `CrudRepository[T, ID]` and `PagingRepository[T, ID]` were already dual-generic
- **CLI wizard revamp** — Interactive `pyfly new` wizard now uses 4 numbered steps with archetype comparison table, grouped feature selection with `questionary.Separator`, and feature-aware post-generation tips
- **Feature-aware scaffolding** — Templates generate code based on selected features: `Valid[T]` in controllers (replaces `Body[T]`), `Field()` constraints in models, conditional SQLAlchemy `Repository[ItemEntity, int]` (with `data-relational` feature) vs in-memory store, actuator config, `adapter: auto` in pyfly.yaml

### Changed

- **`RepositoryPort`** — **Breaking:** Now `RepositoryPort[T, ID]` instead of `RepositoryPort[T]`. Existing code using `RepositoryPort[MyEntity]` must change to `RepositoryPort[MyEntity, UUID]` (or appropriate ID type)
- **`Repository`** — **Breaking:** Now `Repository[T, ID]` instead of `Repository[T]`. Existing code using `Repository[MyEntity]` must change to `Repository[MyEntity, UUID]` (or appropriate ID type). `bound=BaseEntity` constraint removed — any SQLAlchemy model works
- **Scaffolded controllers** — Now use `Valid[T]` instead of `Body[T]` for structured 422 error responses
- **Scaffolded models** — Now include `Field(min_length=..., max_length=...)` constraints and conditional `ItemEntity(Base)` when data feature is selected
- **Scaffolded pyfly.yaml** — Now includes `adapter: auto` under `web:` and `actuator: endpoints: enabled: true` for non-library archetypes

### Added

- **`Valid[T]` annotation** (`pyfly.web.params`) — Explicit parameter validation marker for controller handlers. `Valid[T]` standalone implies `Body[T]` + structured 422 errors; `Valid[Body[T]]` and `Valid[QueryParam[T]]` wrap inner binding types. Catches Pydantic `ValidationError` and converts to `ValidationException` with `code="VALIDATION_ERROR"` and `context={"errors": [...]}`
- **Config-driven web adapter selection** — New `pyfly.web.adapter` config key (`auto|starlette`). `AutoConfiguration.detect_web_adapter()` checks if Starlette is importable. `AutoConfigurationEngine._configure_web()` registers `StarletteWebAdapter` as a `WebServerPort` bean [Superseded in M4: `AutoConfigurationEngine` removed; web adapter registration now handled by `WebAutoConfiguration` via `@auto_configuration` and entry-point discovery]
- **`StarletteWebAdapter`** — Class-based `WebServerPort` implementation that delegates to `create_app()`, registered via auto-configuration
- **WebFilter chain architecture** — `WebFilterChainMiddleware` wraps all `WebFilter` instances into a single Starlette middleware. Built-in filters: `TransactionIdFilter`, `RequestLoggingFilter`, `SecurityHeadersFilter`, `SecurityFilter`. User filters auto-discovered from DI context
- **`OncePerRequestFilter`** base class — URL-pattern matching via `url_patterns` and `exclude_patterns` (fnmatch globs)
- **`ActuatorEndpoint` protocol** — Extensible actuator endpoint interface with `endpoint_id`, `enabled`, and `handle()`. Custom endpoints auto-discovered from DI container
- **`ActuatorRegistry`** — Collects and manages actuator endpoints with per-endpoint enable/disable via `pyfly.actuator.endpoints.{id}.enabled` config
- **`/actuator` index endpoint** — HAL-style `_links` response listing all enabled endpoints
- **`LoggersEndpoint`** — `GET /actuator/loggers` lists all loggers; `POST /actuator/loggers` changes log levels at runtime
- **`MetricsEndpoint`** — Stub endpoint at `/actuator/metrics` (disabled by default) for future Prometheus/OpenTelemetry integration
- **New documentation guides** — `web-filters.md` (WebFilter chain reference), `custom-actuator-endpoints.md` (extensible actuator guide)

### Changed

- **`WebProperties`** — Added `adapter: str = "auto"` field for config-driven web adapter selection
- **`ParameterResolver`** — `ResolvedParam` dataclass gains `validate: bool` field; resolver inspects and unwraps `Valid[T]` annotations during parameter inspection and resolution
- **`ControllerRegistrar`** — `_extract_param_metadata()` now unwraps `Valid[T]` for correct OpenAPI spec generation
- **`AutoConfigurationEngine.configure()`** — Now calls `_configure_web()` before other subsystem configurations [Superseded in M4: `AutoConfigurationEngine` removed; replaced by `discover_auto_configurations()` with per-subsystem `@auto_configuration` classes]

---

## v0.1.0-M2 (2026-02-15)

### Added

- **Unified Lifecycle protocol** (`pyfly.kernel.Lifecycle`) — All infrastructure adapters now implement a standard `start()`/`stop()` contract for connection management and resource cleanup
- **Fail-fast startup** — If explicitly configured infrastructure (Redis, Kafka, RabbitMQ, etc.) is unreachable, the application fails immediately with `BeanCreationException` instead of starting in a broken state
- **Multi-source config loading** (`Config.from_sources()`) — Auto-discovers and loads config files from a directory with source tracking via `loaded_sources` property
- **Config source logging** — Startup now logs which configuration sources were loaded (framework defaults, user config, profile overlays)
- **Route and API docs logging** — Startup logs mapped HTTP endpoints and API documentation URLs (Swagger UI, ReDoc, OpenAPI)
- **Interactive CLI wizard** (`pyfly new`) — Arrow-key archetype selection and space-bar feature toggling via questionary, with Rich-styled confirmation summary
- **Graceful Ctrl+C handling** — Interactive wizard exits cleanly without traceback on keyboard interrupt

### Changed

- **Port lifecycle standardization** — All infrastructure ports (`HttpClientPort`, `CacheAdapter`, `TaskExecutorPort`, `EventPublisher`) now use `start()`/`stop()` instead of `close()`/`shutdown()`
- **ServiceClient** — `close()` renamed to `stop()`, added `start()` for lifecycle symmetry
- **TaskScheduler.stop()** — No longer accepts `wait` parameter; always performs graceful shutdown
- **BeanCreationException** — Now inherits from `InfrastructureException` (was `Exception`)
- **Auto-configuration engine** — Tracks created adapters for lifecycle management; validation moved from socket-level checks to adapter `start()` methods [Superseded in M4: centralized engine removed; each subsystem's `@auto_configuration` class manages its own adapter lifecycle]
- **Startup sequence** — Added adapter lifecycle phase: infrastructure adapters are started after auto-configuration and stopped in reverse order during shutdown
- **Scan logging deferred** — Package scan results now appear after the banner, not before
- **Uvicorn noise suppressed** — Redundant startup/shutdown messages from uvicorn are suppressed

### Fixed

- **Config key alignment** — Scaffolding templates now use correct `pyfly.*` config keys matching framework defaults
- **Framework defaults** — Default providers set to `memory` (not `auto`) so apps start without external infrastructure

---

## v0.1.0-M1 (2026-02-14) — Initial Release

The first public release of PyFly — the official native Python implementation of the [Firefly Framework](https://github.com/fireflyframework).

### Foundation Layer

- **`pyfly.kernel`** — Unified exception hierarchy with 25+ domain-specific error types, `ErrorResponse`, `ErrorCategory`, `ErrorSeverity`
- **`pyfly.core`** — Application bootstrap (`PyFlyApplication`, `@pyfly_application`), `Config` with YAML/TOML support, profile overlays, banner rendering
- **`pyfly.container`** — DI container with constructor injection, stereotype decorators (`@service`, `@component`, `@repository`, `@controller`, `@rest_controller`, `@configuration`), scopes (singleton, transient, request), `@bean`, `@primary`, `@order`, `Qualifier`
- **`pyfly.context`** — `ApplicationContext`, lifecycle hooks (`@post_construct`, `@pre_destroy`), `BeanPostProcessor`, conditions (`@conditional_on_property`, `@conditional_on_class`, `@conditional_on_bean`, `@conditional_on_missing_bean`), application events
- **`pyfly.config`** — `AutoConfiguration` utility with provider detection helpers, `discover_auto_configurations()` entry-point discovery [Superseded in M4: `AutoConfigurationEngine` removed; provider detection remains in `AutoConfiguration`, but subsystem registration is now handled by per-subsystem `@auto_configuration` classes discovered via entry points]
- **`pyfly.logging`** — `LoggingPort` and `StructlogAdapter` for structured logging

### Application Layer

- **`pyfly.web`** — HTTP routing (`@get_mapping`, `@post_mapping`, etc.), parameter binding (`Body`, `PathVar`, `QueryParam`, `Header`, `Cookie`), CORS, security headers, exception handling, Starlette/ASGI adapter
- **`pyfly.data`** — `RepositoryPort`, `SessionPort`, derived query methods (`QueryMethodParser`), `Specification` pattern, `Page`/`Pageable`/`Sort`, `Mapper`, SQLAlchemy async adapter. The `@query` decorator lives in `pyfly.data.relational.sqlalchemy.query`
- **`pyfly.cqrs`** — `Command`, `Query`, `CommandHandler`, `QueryHandler`, `Mediator`, logging and metrics middleware
- **`pyfly.validation`** — `@validate_input`, `@validator`, Pydantic model validation

### Infrastructure Layer

- **`pyfly.security`** — `JWTService`, `BcryptPasswordEncoder`, `SecurityContext`, `@secure`, `SecurityMiddleware` [Superseded in M4: `SecurityMiddleware` relocated to `pyfly.web.adapters.starlette.security_middleware` and integrated as a `WebFilter`]
- **`pyfly.messaging`** — `MessageBrokerPort`, `@message_listener`, adapters for Kafka (`aiokafka`), RabbitMQ (`aio-pika`), and in-memory
- **`pyfly.eda`** — `EventPublisher`, `EventEnvelope`, `@event_listener`, `@publish_result`, `InMemoryEventBus`, `ErrorStrategy`
- **`pyfly.cache`** — `CacheAdapter`, `CacheManager`, `@cacheable`, `@cache_evict`, `@cache_put`, Redis and in-memory adapters
- **`pyfly.client`** — `HttpClientPort`, `ServiceClient`, `CircuitBreaker`, `RetryPolicy`, declarative `@http_client`, HTTPX adapter
- **`pyfly.scheduling`** — `TaskExecutorPort`, `@scheduled`, `@async_method`, `CronExpression`, `TaskScheduler`, asyncio and thread pool executors
- **`pyfly.resilience`** — `@rate_limiter`, `@bulkhead`, `@time_limiter`, `@fallback`

### Cross-Cutting Layer

- **`pyfly.aop`** — `@aspect`, `@before`, `@after`, `@around`, `@after_returning`, `@after_throwing`, `AspectBeanPostProcessor`
- **`pyfly.observability`** — `@timed`, `@counted`, `@span`, `MetricsRegistry`
- **`pyfly.actuator`** — Health, beans, environment, and info endpoints via `ActuatorEndpoint` protocol and `ActuatorRegistry`
- **`pyfly.testing`** — `PyFlyTestCase`, `create_test_container`, event assertions
- **`pyfly.cli`** — `pyfly new`, `pyfly run`, `pyfly info`, `pyfly doctor`, `pyfly db` (init, migrate, upgrade, downgrade), `pyfly license`, `pyfly sbom`

### Tooling

- Interactive `install.sh` installer with venv creation, extras selection, and PATH configuration
- Non-interactive mode for CI/CD with environment variable overrides (`PYFLY_HOME`, `PYFLY_EXTRAS`)
