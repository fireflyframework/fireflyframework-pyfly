# Observability Guide

Production applications need visibility into their runtime behavior. PyFly provides
first-class support for the three pillars of observability -- metrics, tracing, and
logging -- along with a health check system for readiness and liveness probes.

---

## Table of Contents

1. [Introduction](#introduction)
2. [Metrics](#metrics)
   - [MetricsRecorder Port and NoOpMetricsRecorder](#metricsrecorder-port-and-noopmetricsrecorder)
   - [MetricsRegistry](#metricsregistry)
   - [Counter Metrics](#counter-metrics)
   - [Histogram Metrics](#histogram-metrics)
   - [@timed Decorator](#timed-decorator)
   - [@counted Decorator](#counted-decorator)
   - [Prometheus Integration](#prometheus-integration)
3. [Server-layer metrics](#server-layer-metrics)
   - [Metric Catalog](#metric-catalog)
   - [How It Works](#how-it-works)
   - [Multi-Worker and Multiprocess Mode](#multi-worker-and-multiprocess-mode)
   - [Configuration](#server-observability-configuration)
   - [Exposition and Dashboard](#exposition-and-dashboard)
4. [Tracing](#tracing)
   - [@span Decorator](#span-decorator)
   - [Error Recording](#error-recording)
   - [OpenTelemetry Integration](#opentelemetry-integration)
   - [Distributed Trace Propagation](#distributed-trace-propagation)
5. [Logging](#logging)
   - [Quick Start with get_logger](#quick-start-with-get_logger)
   - [LoggingPort Protocol](#loggingport-protocol)
   - [StructlogAdapter](#structlogadapter)
   - [Structured Logging with Key-Value Pairs](#structured-logging-with-key-value-pairs)
   - [Correlation IDs](#correlation-ids)
6. [Health Checks](#health-checks)
   - [HealthAggregator](#healthaggregator)
7. [Auto-Configuration](#auto-configuration)
8. [Configuration](#configuration)
   - [Logging Settings](#logging-settings)
   - [Metrics and Actuator Settings](#metrics-and-actuator-settings)
9. [Complete Example](#complete-example)

---

## Introduction

Observability answers three fundamental questions about a running system:

| Pillar   | Question                                  | PyFly Module                       |
|----------|-------------------------------------------|------------------------------------|
| Metrics  | "How much?" / "How fast?"                 | `pyfly.observability.metrics`      |
| Tracing  | "What path did this request take?"        | `pyfly.observability.tracing`      |
| Logging  | "What happened, and in what context?"     | `pyfly.logging`                    |

PyFly also provides **health checks** (`pyfly.actuator.health`) so orchestrators
like Kubernetes can determine whether a service is ready to receive traffic.

The core observability utilities come from two packages:

```python
# Metrics and tracing
from pyfly.observability import (
    MetricsRecorder, NoOpMetricsRecorder,  # Metrics port + dependency-free adapter
    MetricsRegistry, timed, counted,   # Metrics (requires pyfly[observability])
    span,                               # Tracing (requires opentelemetry)
)

# Structured logging
from pyfly.logging import get_logger

# Health checks (production-grade, with HealthAggregator)
from pyfly.actuator import (
    HealthIndicator, HealthStatus, HealthResult, HealthAggregator,
)
```

---

## Metrics

### MetricsRecorder Port and NoOpMetricsRecorder

`MetricsRecorder` is the **port** that framework and application instrumentation depend
on, so metric-emitting code is not hard-coupled to Prometheus. It is a
`@runtime_checkable` `Protocol` with three factory methods that each return a backend
metric handle:

```python
from typing import Any, Protocol, runtime_checkable

@runtime_checkable
class MetricsRecorder(Protocol):
    def counter(self, name: str, description: str, labels: list[str] | None = None) -> Any: ...
    def histogram(
        self,
        name: str,
        description: str,
        labels: list[str] | None = None,
        buckets: tuple[float, ...] | None = None,
    ) -> Any: ...
    def gauge(self, name: str, description: str, labels: list[str] | None = None) -> Any: ...
```

`MetricsRegistry` (below) is the default Prometheus-backed adapter for this port.
`NoOpMetricsRecorder` is a **dependency-free** adapter for tests and for deployments
that disable metrics — every method returns a shared no-op metric handle, so
instrumentation code can always hold a recorder instead of guarding `None`:

```python
from pyfly.observability import MetricsRecorder, NoOpMetricsRecorder

recorder: MetricsRecorder = NoOpMetricsRecorder()

# Each factory returns a chainable no-op handle that accepts every Prometheus-style
# operation (.labels(...).inc(), .observe(...), .set(...), and the .time()/async
# context-manager forms) and does nothing.
recorder.counter("orders_total", "Total orders").labels(status="created").inc()
recorder.histogram("latency_seconds", "Latency").observe(0.042)
```

Both `MetricsRecorder` and `NoOpMetricsRecorder` are exported from
`pyfly.observability` (and live in `pyfly.observability.ports`). Because
`NoOpMetricsRecorder` has no `prometheus_client` dependency, it never raises
`ImportError`, unlike constructing a `MetricsRegistry`.

**Source:** `src/pyfly/observability/ports.py`

### MetricsRegistry

With the auto-configuration, every module that counts something receives the registry: the command and query buses,
the transactions, notifications, webhooks and rules. A `MetricsRecorder` bean of your own takes its place in the
modules that ask for the port. Before 26.12.01 the registry was created after those modules, and they counted
nothing: expect their series to appear with the upgrade.

`MetricsRegistry` is a thin wrapper around the `prometheus_client` library. It
provides a clean API for creating counters and histograms, and it guarantees that
each metric name is registered only once -- duplicate calls to `counter()` or
`histogram()` with the same name return the existing metric rather than raising an
error.

```python
from pyfly.observability import MetricsRegistry

registry = MetricsRegistry()
```

Internally the registry maintains three dictionaries:

```python
self._counters: dict[str, Counter] = {}
self._histograms: dict[str, Histogram] = {}
self._gauges: dict[str, Gauge] = {}
```

**Source:** `src/pyfly/observability/metrics.py`

### Counter Metrics

A counter is a monotonically increasing value. Use it to count events such as
requests handled, errors raised, or items processed.

```python
# Create (or retrieve) a counter
requests_total = registry.counter(
    name="http_requests_total",
    description="Total HTTP requests received",
    labels=["method", "path"],
)

# Increment without labels
requests_total.inc()

# Increment with labels
requests_total.labels(method="GET", path="/orders").inc()
```

**`counter()` Parameters:**

| Parameter     | Type              | Default | Description                          |
|---------------|-------------------|---------|--------------------------------------|
| `name`        | `str`             | required | Prometheus metric name              |
| `description` | `str`             | required | Human-readable description          |
| `labels`      | `list[str] \| None` | `None` | Label names for multi-dimensional metrics |

The returned object is a standard `prometheus_client.Counter`. All methods from that
class (`inc()`, `labels()`, etc.) are available.

### Histogram Metrics

A histogram samples observations (usually durations or sizes) and counts them in
configurable buckets. It is the foundation for percentile calculations and SLA
monitoring.

```python
# Create a histogram with custom buckets
request_duration = registry.histogram(
    name="http_request_duration_seconds",
    description="HTTP request processing time",
    labels=["method", "path"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

# Record an observation
request_duration.labels(method="GET", path="/orders").observe(0.042)
```

**`histogram()` Parameters:**

| Parameter     | Type                    | Default | Description                     |
|---------------|-------------------------|---------|---------------------------------|
| `name`        | `str`                   | required | Prometheus metric name         |
| `description` | `str`                   | required | Human-readable description     |
| `labels`      | `list[str] \| None`       | `None` | Label names                    |
| `buckets`     | `tuple[float, ...] \| None` | `None` | Custom histogram buckets. Uses Prometheus defaults when `None`. |

The returned object is a standard `prometheus_client.Histogram`.

### @timed Decorator

The `@timed` decorator records the execution duration of an **async or sync** function
as a histogram observation. It uses Micrometer-style dot.case names and automatically
tags each observation with `class`, `method`, and `exception` labels.

```python
from pyfly.observability import MetricsRegistry, timed

registry = MetricsRegistry()

@timed(registry, "orders.process", "Time to process an order")
async def process_order(order_id: str) -> dict:
    # ... business logic ...
    return {"order_id": order_id, "status": "processed"}
```

**How it works internally:**

1. Records `start = time.perf_counter()`.
2. Calls the decorated function inside a `try/except/finally` block.
3. In the `finally` clause, observes the elapsed time on a labeled histogram —
   the `exception` label is `"none"` on success or the exception type name on failure.

The duration is recorded regardless of success or failure. The histogram name uses
Micrometer dot.case convention and gets a `_seconds` suffix if not already present
(e.g. `"orders.process"` → Prometheus name `orders_process_seconds`).

**Parameters:**

| Parameter     | Type              | Default | Description                               |
|---------------|-------------------|---------|-------------------------------------------|
| `registry`    | `MetricsRegistry` | required | The registry that owns the histogram     |
| `name`        | `str`             | `"method.timed"` | Micrometer dot.case meter name  |
| `description` | `str`             | `"Timed method execution"` | Human-readable description |
| `extra_tags`  | `dict[str, str] \| None` | `None` | Additional Prometheus labels      |

### @counted Decorator

The `@counted` decorator increments a counter each time an **async or sync** function
completes (success or failure).

```python
from pyfly.observability import MetricsRegistry, counted

registry = MetricsRegistry()

@counted(registry, "orders.created", "Total orders created")
async def create_order(data: dict) -> dict:
    # ... business logic ...
    return {"id": "ord-123", **data}
```

**How it works internally:**

1. Calls the decorated function.
2. On success, increments the counter with labels `result="success"`, `exception="none"`.
3. On failure, increments with `result="failure"`, `exception=<ExceptionTypeName>` and
   re-raises.

The counter is labeled with `class`, `method`, `result`, and `exception` and uses
Micrometer dot.case naming (prometheus_client appends `_total` automatically).

**Parameters:**

| Parameter     | Type              | Default | Description                               |
|---------------|-------------------|---------|-------------------------------------------|
| `registry`    | `MetricsRegistry` | required | The registry that owns the counter       |
| `name`        | `str`             | `"method.counted"` | Micrometer dot.case meter name |
| `description` | `str`             | `"Counted method invocations"` | Human-readable description |
| `extra_tags`  | `dict[str, str] \| None` | `None` | Additional Prometheus labels      |

### Combining @timed and @counted

You can stack both decorators on the same function:

```python
@timed(registry, "orders.duration", "Order processing time")
@counted(registry, "orders.processed", "Orders processed")
async def process_order(order_id: str) -> dict:
    ...
```

Both decorators support async and sync functions. Stacking them means each
invocation produces both a timer observation and a counter increment.

### Prometheus Integration

PyFly metrics are built directly on top of `prometheus_client`. This means you can
expose them through the standard Prometheus HTTP handler or through the PyFly actuator
metrics endpoint.

```python
# Expose metrics for Prometheus scraping
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from starlette.responses import Response

async def metrics_endpoint(request):
    """Expose Prometheus metrics for scraping."""
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )
```

Since `MetricsRegistry` returns native `prometheus_client` objects, all existing
Prometheus ecosystem tools (Grafana dashboards, alerting rules, recording rules)
work without modification.

---

## Server-layer metrics

The metrics above are **application-layer** — the `http_server_requests_seconds`
timer emitted by `MetricsFilter`, the tracing/correlation filters, and the
`process_metrics`. As of **v26.06.113**, PyFly also emits **server-layer** metrics
about the ASGI server itself (uvicorn, granian, hypercorn), so you can see open
connections, in-flight requests, worker count, and uptime independently of any
single request. All server meters are written to the same Prometheus registry and
auto-exposed at `/actuator/prometheus`. See the [Server Module Guide](server.md)
for the server adapters these metrics describe.

### Metric Catalog

Every server meter is labeled `server` (the server type) and `worker_pid`.

| Metric                       | Type    | Meaning                                                                                                          |
|------------------------------|---------|------------------------------------------------------------------------------------------------------------------|
| `server_active_connections`  | gauge   | Open ASGI connections (http + websocket). Approximate — **not** true sockets, since idle keep-alive sockets the server holds are invisible to ASGI. |
| `server_in_flight_requests`  | gauge   | HTTP requests currently being handled.                                                                           |
| `server_requests_total`      | counter | Completed HTTP requests at the server layer.                                                                     |
| `server_workers`             | gauge   | Configured worker processes.                                                                                     |
| `server_uptime_seconds`      | gauge   | Seconds since this worker bound (distinct from `process_uptime_seconds`).                                        |
| `server_started_total`       | counter | Worker started (lifecycle).                                                                                      |
| `server_stopped_total`       | counter | Worker stopped (lifecycle).                                                                                      |
| `server_native_connections`  | gauge   | uvicorn's **true** socket connection count, including idle keep-alive. `serve_async` path only; absent for granian/hypercorn. |

### How It Works

Three cooperating mechanisms write these meters to the Prometheus registry:

1. **ASGI middleware (primary source).** `ServerMetricsASGIMiddleware` is a pure-ASGI
   middleware that wraps the app at the **outermost** layer. It runs in every worker,
   for every server and worker count, and emits `server_active_connections`,
   `server_in_flight_requests`, and `server_requests_total`.
   **Source:** `src/pyfly/web/adapters/starlette/asgi_server_metrics.py`

2. **ServerMetricsBinder.** Started from the in-worker ASGI lifespan (beside
   `register_process_metrics` / `ManagementServer`), it emits `server_workers` (from
   the `_PYFLY_WORKERS` env set by `pyfly run`), `server_uptime_seconds`,
   `server_started_total`, `server_stopped_total`, and optionally
   `server_native_connections`.
   **Source:** `src/pyfly/observability/server_metrics.py`

3. **ServerStatsPort (best-effort).** Implemented by each adapter. On the in-process
   `serve_async` path, the uvicorn adapter surfaces its true socket connection count
   and total requests from `uvicorn.Server.server_state`; granian and hypercorn report
   workers and uptime only (Rust runtime / no handle), so their connection fields are
   `None`.
   **Source:** `src/pyfly/server/ports/server_stats.py`

The ASGI middleware is the uniform primary source because of how production runs
work: on the `pyfly run` path, `uvicorn.run(workers=N)` forks worker subprocesses
that each build their **own** server, so the worker's adapter bean is not the object
actually serving and `server_state` is unreachable cross-process. Native stats are
therefore best-effort enrichment layered on top of the in-worker middleware.

### Multi-Worker and Multiprocess Mode

When `workers` is greater than 1, `prometheus_client` multiprocess mode is
auto-enabled: `pyfly run` sets `PROMETHEUS_MULTIPROC_DIR` before forking workers,
each worker writes mmap files, and `/actuator/prometheus` aggregates across all
workers via `MultiProcessCollector`. A single scrape therefore reflects **all**
workers.

> **Limitation:** Multiprocess mode aggregates only `Counter`/`Gauge`/`Histogram`/`Summary`
> values. Custom Python collectors (the `process_*` / `system_*` metrics) are **not**
> aggregated. The `server_*` and `http_server_requests_*` meters aggregate correctly.

**Source:** `src/pyfly/observability/multiprocess.py`

### Server Observability Configuration

Server-layer observability requires the observability extra (`prometheus_client`)
and degrades to a no-op without it.

```yaml
pyfly:
  server:
    observability:
      enabled: true                 # Default: true (enabled by the web and core
                                    #   starters; mirrors pyfly.observability.metrics.enabled)
      sample-interval-seconds: 5.0  # Default: 5.0
      access-log: false             # Default: false; opt-in native server access logging
```

| Config Key                                         | Default | Description                                                                 |
|----------------------------------------------------|---------|-----------------------------------------------------------------------------|
| `pyfly.server.observability.enabled`               | `true`  | Enable server-layer metrics. Enabled by the web and core starters; mirrors `pyfly.observability.metrics.enabled`. |
| `pyfly.server.observability.sample-interval-seconds` | `5.0` | Sampling interval for the binder.                                           |
| `pyfly.server.observability.access-log`            | `false` | Opt-in native server access logging.                                        |

### Exposition and Dashboard

The `server_*` meters appear at `/actuator/prometheus` and `/actuator/metrics`. The
admin dashboard also gains a live **Observability** view (under Monitoring) with stat
cards (workers, uptime, active connections, in-flight requests, requests/sec), rolling
charts, a per-worker breakdown table, and links to the Metrics and Traces views. It is
backed by `GET /admin/api/observability` and the SSE stream
`/admin/api/sse/observability`.

The local stack ships Prometheus and Grafana services (in `docker-compose.yml`)
scraping `/actuator/prometheus`; the scrape config lives in `ops/prometheus/prometheus.yml`.

> **Scope note:** gunicorn is **not** added in this release — the stack stays
> async-only ASGI (granian > uvicorn > hypercorn). The `ServerStatsPort` and
> multiprocess design are gunicorn-ready for a future adapter.

---

## Tracing

### @span Decorator

The `@span` decorator wraps an **async or sync** function in an OpenTelemetry span. This
enables distributed tracing across service boundaries -- each span records the
function's name, timing, and any errors that occur.

```python
from pyfly.observability import span

@span("fetch-inventory")
async def fetch_inventory(sku: str) -> dict:
    # ... call inventory service ...
    return {"sku": sku, "quantity": 42}

# Sync functions are also supported
@span("validate-input")
def validate_input(data: dict) -> bool:
    return bool(data.get("id"))
```

**Parameters:**

| Parameter | Type  | Description                              |
|-----------|-------|------------------------------------------|
| `name`    | `str` | The name of the span in the trace viewer |
| `include_content` | `bool` | Default `false`; explicitly permit exception messages and stacks |

Under the hood, PyFly creates a tracer named `"pyfly"`:

```python
from opentelemetry import trace

_tracer = trace.get_tracer("pyfly")
```

**Source:** `src/pyfly/observability/tracing.py`

### Error Recording

When the decorated function raises an exception or cancellation, the span records
`ERROR` status and the exception type only. The original exception propagates
unchanged. Exception messages and stack traces are withheld by default because
they may contain credentials, prompts, source text, or bound database values.

An explicitly reviewed `@span("operation", include_content=True)` may capture
messages and stacks. Do not enable content capture for sensitive operations.
This option controls exception recording, not arbitrary attributes added by
application code; keep those attributes on a reviewed allowlist.

### OpenTelemetry Integration

When the `opentelemetry` libraries are installed, `TracingAutoConfiguration`
reuses an existing global `TracerProvider`, or builds one **and** attaches a `BatchSpanProcessor` with
an exporter for you, so `@span` traces are actually exported. (Previously the
auto-configured provider had no span processor, so every span was recorded and
immediately discarded.)

Select the exporter through configuration:

```yaml
pyfly:
  observability:
    tracing:
      exporter: otlp          # otlp | console | none
      otlp:
        endpoint: "http://localhost:4318"   # OTLP/HTTP endpoint
```

Exporter selection rules (see `TracingAutoConfiguration._install_span_processor`):

- `pyfly.observability.tracing.exporter` chooses `otlp`, `console`, or `none`
  explicitly.
- When `exporter` is unset, OTLP is selected if an endpoint is configured through
  `pyfly.observability.tracing.otlp.endpoint`,
  `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, or `OTEL_EXPORTER_OTLP_ENDPOINT`. Otherwise no
  exporter is wired and a single info line is logged so the drop is not silent.
- `console` uses the OpenTelemetry `ConsoleSpanExporter`.
- `otlp` requires `opentelemetry-exporter-otlp-proto-http`; a missing exporter
  raises a startup error. Install it or explicitly select `none` or `console`.

Trace endpoint precedence is explicit PyFly configuration, then
`OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, then `OTEL_EXPORTER_OTLP_ENDPOINT`.
The signal-specific environment URL is used verbatim, including custom receiver
paths. PyFly configuration and the general environment URL gain `/v1/traces`
when their path is empty or `/`; existing paths are preserved.

You can still configure the SDK yourself instead — for example to use a gRPC
exporter — by registering your own `TracerProvider`:

```python
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

# Configure the tracer provider
provider = TracerProvider()
processor = BatchSpanProcessor(OTLPSpanExporter(endpoint="http://localhost:4317"))
provider.add_span_processor(processor)
trace.set_tracer_provider(provider)

# Now all @span decorators automatically export to OTLP
```

### Nesting Spans

Spans nest automatically through OpenTelemetry's context propagation:

```python
@span("process-order")
async def process_order(order_id: str) -> dict:
    customer = await fetch_customer(order_id)   # child span
    inventory = await check_inventory(order_id)  # child span
    return {"customer": customer, "inventory": inventory}

@span("fetch-customer")
async def fetch_customer(order_id: str) -> dict:
    ...

@span("check-inventory")
async def check_inventory(order_id: str) -> dict:
    ...
```

In a trace viewer, this appears as:

```
process-order [200ms]
  +-- fetch-customer [50ms]
  +-- check-inventory [30ms]
```

### Distributed Trace Propagation

The spans above stay correlated *within* a single process automatically. To keep a
trace correlated **across** services, PyFly propagates the W3C
[`traceparent`](https://www.w3.org/TR/trace-context/) header on the way in and on the
way out, and stamps the active trace/span IDs onto every log line. This works end to
end without any per-handler code, and every piece is a safe no-op when OpenTelemetry
is not installed.

The low-level helpers live in `pyfly.observability.propagation`:

```python
from pyfly.observability.propagation import (
    extract_context,    # inbound: parse traceparent from request headers
    inject_headers,     # outbound: write traceparent into request headers
    current_trace_ids,  # (trace_id, span_id) hex of the active span, or None
    has_otel,           # whether opentelemetry is installed
)
```

| Function | Signature | Purpose |
|----------|-----------|---------|
| `extract_context` | `(headers: Mapping[str, str]) -> Any` | Parse the upstream context from inbound headers; pass the result as `context=` to `start_as_current_span`. Returns `None` without OTel. |
| `inject_headers` | `(headers: dict[str, str]) -> dict[str, str]` | Inject the active context (W3C `traceparent` etc.) into `headers` in place and return it. |
| `current_trace_ids` | `() -> tuple[str, str] \| None` | `(trace_id, span_id)` as hex (`032x` / `016x`) for the active span, or `None` if there is no valid span / no OTel. |
| `has_otel` | `() -> bool` | Whether `opentelemetry` is importable. |

**Source:** `src/pyfly/observability/propagation.py`

#### Inbound: the TracingFilter server span

Both the Starlette and FastAPI adapters wire `TracingFilter` into the built-in
filter chain (immediately after `CorrelationFilter`). For each request it extracts
the upstream context from the inbound headers and opens a **SERVER** span as a child
of that context, so every `@span` created during the request — and every log line —
belongs to the caller's distributed trace.

```python
from pyfly.web.adapters.starlette.filters import TracingFilter
```

The filter is installed for you by `create_app(...)`; you do not register it
manually. Conceptually it does:

```python
# pyfly/web/adapters/starlette/filters/tracing_filter.py (simplified)
parent = extract_context(request.headers)            # from W3C traceparent
tracer = trace.get_tracer("pyfly")
with tracer.start_as_current_span(
    f"{request.method} {request.url.path}",
    context=parent,
    kind=trace.SpanKind.SERVER,
) as span:
    response = await call_next(request)
    span.set_attribute("http.request.method", request.method)
    span.set_attribute("url.path", request.url.path)
    span.set_attribute("http.response.status_code", response.status_code)
    return response
```

When OpenTelemetry is not installed, the filter is a transparent pass-through.

**Source:** `src/pyfly/web/adapters/starlette/filters/tracing_filter.py` (and the
FastAPI adapter, which wires the same filter).

#### Outbound: the httpx client adapter

`HttpxClientAdapter` injects the current trace context into every outbound request,
so a downstream service's `TracingFilter` can continue the same trace:

```python
from datetime import timedelta
from pyfly.client.adapters.httpx_adapter import HttpxClientAdapter

client = HttpxClientAdapter(base_url="https://inventory.internal")

# Within an active span, the request carries a W3C traceparent automatically:
resp = await client.request("GET", "/skus/WIDGET-42")
# Outbound headers include e.g.:
#   traceparent: 00-<trace_id>-<span_id>-01
```

Internally, `request()` calls `inject_headers()` on the per-request headers before
delegating to `httpx.AsyncClient`, so the same trace flows to the callee.

**Source:** `src/pyfly/client/adapters/httpx_adapter.py`

#### Logs carry trace_id and span_id

The `StructlogAdapter` registers a processor that stamps the active span's IDs onto
every record (the MDC equivalent), so logs and traces are joinable in your backend.
No code change is required — `get_logger(...)` calls pick this up automatically:

```python
from pyfly.logging import get_logger

logger = get_logger("inventory_service")
logger.info("sku_lookup", sku="WIDGET-42")
```

Inside an active span the record gains `trace_id` and `span_id` fields:

```json
{"event": "sku_lookup", "sku": "WIDGET-42", "trace_id": "1a4b3145ed8f2dd11172ee3584123f4a", "span_id": "d2a62aaa81b0ad66", "timestamp": "2026-01-15T10:30:00Z", "level": "info", "logger": "inventory_service"}
```

When there is no active span (or OTel is absent) the fields are simply omitted.

**Source:** `src/pyfly/logging/structlog_adapter.py` (the `_add_trace_ids` processor).

---

## Logging

PyFly provides structured logging through the `pyfly.logging` hexagonal port
with `LoggingPort` (protocol) and `StructlogAdapter` (default implementation).
Both are backed by [structlog](https://www.structlog.org/) for structured, key-value
logging.

### Quick Start with get_logger

Use `get_logger()` from `pyfly.logging` to obtain a named structured logger anywhere
in your code. The logging system is configured automatically during application
bootstrap; no manual setup call is needed:

```python
from pyfly.logging import get_logger

logger = get_logger("order_service")

logger.info("order_created", order_id="ord-123", customer="acme")
logger.warning("inventory_low", sku="WIDGET-42", remaining=3)
logger.error("payment_failed", order_id="ord-123", reason="declined")
```

**`get_logger()` Parameters:**

| Parameter | Type  | Description              |
|-----------|-------|--------------------------|
| `name`    | `str` | The logger name          |

Returns a `structlog.stdlib.BoundLogger` when structlog is installed, or a lightweight
stdlib-backed shim otherwise. Both accept the same `(event, **kwargs)` call signature.

**Source:** `src/pyfly/logging/__init__.py`

### LoggingPort Protocol

For applications following hexagonal architecture, PyFly defines a `LoggingPort`
protocol so the logging implementation can be swapped without changing application
code.

```python
from pyfly.logging import LoggingPort

# LoggingPort is a runtime-checkable Protocol with three methods:
@runtime_checkable
class LoggingPort(Protocol):
    def configure(self, config: Config) -> None: ...
    def get_logger(self, name: str) -> Any: ...
    def set_level(self, name: str, level: str) -> None: ...
```

**Methods:**

| Method       | Parameters                    | Description                           |
|-------------|-------------------------------|---------------------------------------|
| `configure` | `config: Config`              | Configure logging from application config |
| `get_logger`| `name: str`                   | Get a logger by name                  |
| `set_level` | `name: str, level: str`       | Set the log level for a specific logger |

Because `LoggingPort` is a `runtime_checkable` Protocol, you can check whether an
object satisfies it with `isinstance()`:

```python
adapter = StructlogAdapter()
assert isinstance(adapter, LoggingPort)  # True
```

**Source:** `src/pyfly/logging/port.py`

### StructlogAdapter

`StructlogAdapter` is the default `LoggingPort` implementation. PyFly uses it
automatically during application bootstrap in `PyFlyApplication.__init__()`.

```python
from pyfly.logging import StructlogAdapter
from pyfly.core.config import Config

adapter = StructlogAdapter()
adapter.configure(config)

logger = adapter.get_logger("my_module")
logger.info("starting", component="scheduler")

# Change log level at runtime
adapter.set_level("sqlalchemy.engine", "WARNING")
```

**Configuration keys read from `pyfly.yaml`:**

| Config Key                     | Description                        | Default    |
|-------------------------------|------------------------------------|------------|
| `pyfly.logging.level.root`    | Root log level                     | `"INFO"`   |
| `pyfly.logging.level.<module>` | Per-module log level override     | (inherits root) |
| `pyfly.logging.format`        | Output format: `"console"`, `"json"`, or `"logfmt"` | `"console"` |

When `configure()` is called, the adapter performs these steps:

1. Reads the `pyfly.logging.level` section from config.
2. Extracts the `root` level and collects per-module overrides.
3. Reads `pyfly.logging.format` to determine the output renderer (`console`, `json`, or `logfmt`).
4. Configures structlog processors with a `ProcessorFormatter` and `foreign_pre_chain` for unified formatting of all loggers (framework, application, and third-party).
5. Sets up the root logger's level and handlers.
6. Applies per-module levels via `logging.getLogger(module).setLevel()`.

**Source:** `src/pyfly/logging/structlog_adapter.py`

### Structured Logging with Key-Value Pairs

Structured logging replaces format-string interpolation with explicit key-value pairs.
This makes logs machine-parseable while remaining human-readable.

```python
logger = get_logger("payment_service")

# Structured key-value pairs -- each becomes a field in JSON output
logger.info("payment_processed",
    order_id="ord-456",
    amount=99.99,
    currency="USD",
    gateway="stripe",
)
```

**Console output** (development with `json_output=False`):

```
2026-01-15T10:30:00Z [info    ] payment_processed  order_id=ord-456 amount=99.99 currency=USD gateway=stripe
```

**JSON output** (production with `json_output=True`):

```json
{"event": "payment_processed", "order_id": "ord-456", "amount": 99.99, "currency": "USD", "gateway": "stripe", "timestamp": "2026-01-15T10:30:00Z", "level": "info", "logger": "payment_service"}
```

### Correlation IDs

Use structlog's context variables to propagate correlation IDs across async call
chains. The `merge_contextvars` processor (configured automatically) includes these
variables in every log entry within the same async context.

```python
import structlog

# Bind a correlation ID to the current context (e.g., in middleware)
structlog.contextvars.bind_contextvars(
    correlation_id="req-abc-123",
    user_id="user-42",
)

# All subsequent log calls in this async context include these fields
logger.info("processing_request")
# Output includes: correlation_id=req-abc-123 user_id=user-42

logger.info("fetching_data", table="orders")
# Output includes: correlation_id=req-abc-123 user_id=user-42 table=orders

# Clear context when the request completes
structlog.contextvars.unbind_contextvars("correlation_id", "user_id")
```

PyFly's `TransactionIdMiddleware` (part of the web layer) automatically sets a
transaction ID on each incoming HTTP request, making it available in all logs for
that request's lifecycle.

---

## Health Checks

PyFly's production health check system lives in `pyfly.actuator`. See the
[Actuator Guide](actuator.md) for the full reference (`HealthAggregator`,
`HealthIndicator`, `HealthStatus`, `HealthResult`). Below is a quick overview.

### HealthAggregator

`HealthAggregator` collects `HealthIndicator` beans and runs them to produce an
aggregated result. It is typically set up automatically by actuator auto-configuration.

```python
from pyfly.actuator import HealthAggregator, HealthStatus, HealthIndicator
from pyfly.container import component

@component
class DatabaseHealthIndicator:
    async def health(self) -> HealthStatus:
        try:
            await database.execute("SELECT 1")
            return HealthStatus(status="UP", details={"type": "postgresql"})
        except Exception as e:
            return HealthStatus(status="DOWN", details={"error": str(e)})

# Use aggregator directly
aggregator = HealthAggregator()
aggregator.add_indicator("database", DatabaseHealthIndicator())

result = await aggregator.check()
print(result.status)      # "UP" or "DOWN"
print(result.components)  # {"database": HealthStatus(status="UP", ...)}
```

`HealthStatus` values are: `"UP"`, `"DOWN"`, `"OUT_OF_SERVICE"`, `"UNKNOWN"`.

**Source:** `src/pyfly/actuator/health.py`

---

## Auto-Configuration

PyFly auto-configures observability infrastructure when the required libraries are installed. No manual bean registration is needed.

### MetricsAutoConfiguration

**Conditions:** `prometheus_client` library installed and no user `MetricsRegistry` bean.

| Bean | Type | Description |
|------|------|-------------|
| `metrics_registry` | `MetricsRegistry` | Singleton registry for creating counters and histograms |

```yaml
pyfly:
  observability:
    metrics:
      enabled: true   # Default: true
```

With auto-configuration, you can inject `MetricsRegistry` directly into your services:

```python
@service
class OrderService:
    def __init__(self, registry: MetricsRegistry) -> None:
        self._counter = registry.counter("orders_total", "Total orders placed")
```

### TracingAutoConfiguration

**Conditions:** `opentelemetry.sdk.trace` installed and no user bean implementing the OpenTelemetry
API `TracerProvider` (SDK subclasses also count).

| Bean | Type | Config Keys |
|------|------|-------------|
| `tracer_provider` | `TracerProvider` | `pyfly.observability.tracing.service-name`, `pyfly.observability.tracing.exporter`, `pyfly.observability.tracing.otlp.endpoint` |

```yaml
pyfly:
  observability:
    tracing:
      enabled: true                        # Default: true
      exporter: otlp                       # otlp | console | none
      otlp:
        endpoint: "http://localhost:4318"  # OTLP/HTTP exporter endpoint
```

By default the auto-configuration reuses an existing global provider. If none has been installed,
it creates an OpenTelemetry SDK `TracerProvider` with a `Resource` containing the service name,
attaches a `BatchSpanProcessor` with the configured exporter, and installs it globally. See [OpenTelemetry Integration](#opentelemetry-integration) for exporter selection rules, including the `OTEL_EXPORTER_OTLP_ENDPOINT` auto-detection.

The `TracingFilter` that opens a `SERVER` span per request skips the paths in
`pyfly.observability.tracing.exclude-patterns` (a list or a comma-separated string of `fnmatch`
globs). The default is `/actuator` and `/actuator/*`: liveness and readiness probes hit the
actuator at 1 Hz per replica and, traced, outnumber every business span in the store. The
setting applies to the main app and to the management app alike. The patterns live on the filter
instance — `TracingFilter(exclude_patterns=[...])` — not on the class.

### MeterProviderAutoConfiguration

**Conditions:** `opentelemetry.sdk.metrics` installed and no user bean implementing the OpenTelemetry
API `MeterProvider` (SDK subclasses also count).

| Bean | Type | Config Keys |
|------|------|-------------|
| `meter_provider` | `MeterProvider` | `pyfly.observability.metrics.otlp.endpoint`, else derived from `pyfly.observability.tracing.otlp.endpoint` / `OTEL_EXPORTER_OTLP_ENDPOINT` |

Reuses an existing global meter provider, or registers an OpenTelemetry SDK `MeterProvider`
(with the same configured `service.name` as a newly created tracer provider) as the global one, so OTel metric instruments an application records are exported rather than
dropped by the API's no-op provider. The reader is OTLP/HTTP to the metrics endpoint: the one
configured under `metrics.otlp.endpoint` or `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT`, else the
traces endpoint with `/v1/traces` rewritten to `/v1/metrics` (a base URL gains `/v1/metrics`).
With no endpoint at all the provider has no reader: instruments still work, nothing is exported.

### Service identity and resource attributes

For each newly created OpenTelemetry trace or metric provider, PyFly chooses
the resource's `service.name` in this order:

1. A nonempty `pyfly.observability.tracing.service-name`, including an explicit
   `PYFLY_OBSERVABILITY_TRACING_SERVICE_NAME` environment override.
2. `OTEL_SERVICE_NAME`.
3. `service.name` from `OTEL_RESOURCE_ATTRIBUTES`.
4. `pyfly.app.name`.
5. `pyfly-app`.

Leave `tracing.service-name` unset when your deployment supplies the standard
OpenTelemetry identity. The framework default does not set this property:
adding `service-name: "${pyfly.app.name}"` yourself is an explicit override
that takes precedence over both OpenTelemetry environment variables.

```bash
export OTEL_SERVICE_NAME=lumen-api
export OTEL_RESOURCE_ATTRIBUTES='service.namespace=lumen,deployment.environment.name=production,release.note=blue%2Cgreen'
uv run pyfly run --server uvicorn
```

The OpenTelemetry SDK parses resource environment attributes, including
URL-encoded values: `release.note` above becomes `blue,green`. Other resource
attributes, including SDK metadata, are preserved when PyFly selects the service
name. Both newly created providers use the same resolution rules; this does not
change Prometheus metric names or labels.

To deliberately override a platform-injected identity for both signals, set
`pyfly.observability.tracing.service-name: lumen-custom` in your configuration,
or `PYFLY_OBSERVABILITY_TRACING_SERVICE_NAME=lumen-custom` in the environment.
An empty property lets resolution continue to the OpenTelemetry environment.

Resource identity is fixed when the provider is created. Restart the process
after changing these settings for process-global providers. PyFly reuses
existing globals and backs off for user-defined providers; it does not rename
their resources. This change does not redeploy workloads or rewrite historical
traces or metrics in your telemetry backend.

### Provider ownership and isolated contexts

Default providers are **process owned**: OpenTelemetry's SDK shuts them down at process exit.
Stopping or failing an application context does not shut down a global provider another context
or library may still use. Later contexts reuse the installed provider without allocating an extra
exporter or attempting to override OpenTelemetry's write-once global. Configuration for a new
exporter or service name applies only when creating a provider; it does not reconfigure an
already installed global. An embedder that installs its own global owns its shutdown.

For an isolated context, disable global installation per signal:

```yaml
pyfly:
  observability:
    tracing:
      register-global: false
    metrics:
      register-global: false
```

These context-owned SDK providers are shut down when the context stops or startup fails, and
rebuilt on restart. SDK shutdown runs outside the event loop. Inject the API `TracerProvider`
or `MeterProvider` into your `@service` constructor and obtain instruments from that instance.
The framework's `@span`, HTTP tracing filter and libraries using OpenTelemetry's global API
continue to use the process globals; this option does not redirect their instrumentation.
It is intended for applications that explicitly inject their providers.

### Overriding Auto-Configured Beans

Provide your own beans via `@configuration` + `@bean` to override the auto-configured versions.
The matching auto-configuration backs off before constructing exporters or mutating globals.
This works with API interface return annotations, SDK types and deferred user factories.
A user provider's shutdown remains explicit: use `@bean(destroy_method="shutdown")` for a
context-owned provider, or omit it when your process owns the provider. Registering a bean alone
does not install it globally; configure global instrumentation explicitly when required.

```python
from pyfly.container.bean import bean
from pyfly.container import configuration
from pyfly.observability.metrics import MetricsRegistry

@configuration
class MyObservabilityConfig:
    @bean
    def metrics_registry(self) -> MetricsRegistry:
        return MetricsRegistry()  # Custom configuration
```

**Source:** `src/pyfly/observability/auto_configuration.py`

---

## Configuration

### Logging Settings

Configure logging in `pyfly.yaml`:

```yaml
pyfly:
  logging:
    level:
      root: INFO                    # Root log level
      sqlalchemy.engine: WARNING    # Silence SQLAlchemy query logs
      httpx: DEBUG                  # Verbose HTTP client logs
      myapp.services: DEBUG         # Debug your service layer
    format: console                 # "console" (dev) or "json" (prod)
```

The framework defaults (from `pyfly-defaults.yaml`) are:

```yaml
pyfly:
  logging:
    level:
      root: INFO
    format: console
```

Profile-specific overrides work as expected. For example, create a
`pyfly-production.yaml`:

```yaml
pyfly:
  logging:
    level:
      root: WARNING
    format: json
```

Environment variables can also override logging settings. The variable name follows
the pattern `PYFLY_LOGGING_LEVEL_ROOT=WARNING`.

### Metrics and Actuator Settings

Enable the actuator (which includes a health endpoint) via configuration:

```yaml
pyfly:
  web:
    actuator:
      enabled: true
```

The framework default is `enabled: false`. You can also enable it programmatically
when creating the web application:

```python
from pyfly.web.adapters.starlette import create_app

app = create_app(
    title="Order Service",
    version="1.0.0",
    context=context,
    actuator_enabled=True,
)
```

This registers the `/actuator/health`, `/actuator/beans`, `/actuator/env`, and
`/actuator/info` endpoints. See the [Actuator Guide](actuator.md) for full details.

---

## Complete Example

The following example demonstrates the three observability pillars — metrics, tracing,
and logging — working together in a single service, plus a custom health indicator.

```python
"""order_service/app.py -- Full observability example."""

from pyfly.core import pyfly_application, PyFlyApplication
from pyfly.container import service, component, rest_controller
from pyfly.web import request_mapping, post_mapping, Body
from pyfly.web.adapters.starlette import create_app
from pyfly.observability import MetricsRegistry, timed, counted, span
from pyfly.logging import get_logger
from pyfly.actuator import HealthStatus
from pydantic import BaseModel


# =========================================================================
# 1. Logging -- get a logger (configured automatically by the framework)
# =========================================================================

logger = get_logger("order_service")


# =========================================================================
# 2. Metrics -- create a registry and define metrics
# =========================================================================

registry = MetricsRegistry()

orders_counter = registry.counter(
    "orders.created",
    "Total orders processed",
    labels=["status"],
)


# =========================================================================
# 3. Health Indicator -- contributes to /actuator/health
# =========================================================================

@component
class DatabaseHealthIndicator:
    async def health(self) -> HealthStatus:
        try:
            # Replace with your actual database ping
            return HealthStatus(status="UP", details={"type": "postgresql"})
        except Exception as e:
            return HealthStatus(status="DOWN", details={"error": str(e)})


# =========================================================================
# 4. Request/Response Models
# =========================================================================

class CreateOrderRequest(BaseModel):
    customer_id: str
    items: list[dict]


# =========================================================================
# 5. Service Layer -- with tracing, metrics, and logging
# =========================================================================

@service
class OrderService:

    @timed(registry, "orders.process", "Time to process an order")
    @counted(registry, "orders.processed", "Orders processed")
    @span("create-order")
    async def create_order(self, customer_id: str, items: list[dict]) -> dict:
        logger.info("creating_order",
            customer_id=customer_id,
            item_count=len(items),
        )

        # ... business logic here ...
        order_id = "ord-12345"

        logger.info("order_created",
            order_id=order_id,
            customer_id=customer_id,
        )

        orders_counter.labels(status="created").inc()
        return {"order_id": order_id, "status": "created"}

    @span("validate-payment")
    async def validate_payment(self, order_id: str, amount: float) -> bool:
        logger.info("validating_payment", order_id=order_id, amount=amount)
        return True


# =========================================================================
# 6. Controller -- the HTTP entry point
# =========================================================================

@rest_controller
@request_mapping("/api/orders")
class OrderController:
    def __init__(self, order_service: OrderService) -> None:
        self._service = order_service

    @post_mapping("", status_code=201)
    async def create(self, body: Body[CreateOrderRequest]) -> dict:
        return await self._service.create_order(
            customer_id=body.customer_id,
            items=body.items,
        )


# =========================================================================
# 7. Application Bootstrap
# =========================================================================

@pyfly_application(
    name="order-service",
    version="1.0.0",
    scan_packages=["order_service"],
)
class Application:
    pass


async def main():
    pyfly_app = PyFlyApplication(Application)
    await pyfly_app.startup()

    # Create the web app with actuator enabled for /actuator/health
    app = create_app(
        title="Order Service",
        version="1.0.0",
        context=pyfly_app.context,
        actuator_enabled=True,
    )

    await pyfly_app.shutdown()
```

**JSON output** (in production with `pyfly.logging.format: json`):

```json
{"event": "creating_order", "customer_id": "cust-42", "item_count": 2, "timestamp": "2026-01-15T10:30:00Z", "level": "info", "logger": "order_service"}
{"event": "order_created", "order_id": "ord-12345", "customer_id": "cust-42", "timestamp": "2026-01-15T10:30:00Z", "level": "info", "logger": "order_service"}
```

Each log line is a self-contained JSON object ready for ingestion by log aggregation
systems such as Elasticsearch, Datadog, or Grafana Loki.

### Configuration header privacy

Configuration diagnostics redact `Authorization`, `Proxy-Authorization`, `Cookie`
and `Set-Cookie` header leaves, case-insensitively, including native header
environment overrides and bound client properties. Runtime configuration remains
unchanged; only diagnostic values are masked. Do not put secrets in arbitrary
custom header names without a matching application redaction policy.
