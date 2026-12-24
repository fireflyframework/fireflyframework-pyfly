# Copyright 2026 Firefly Software Foundation.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Builder for the separate management ASGI app (actuator + admin only).

When ``pyfly.management.server.port`` selects a separate port, the actuator
endpoints and the admin dashboard are served by this minimal Starlette app on the
management listener instead of the main business app. The data-capture filters
(metrics, http-exchange recorder, admin trace collector) stay on the *main* app so
the moved endpoints keep reporting on business traffic; this app gets only the
infrastructure + user security filters needed for the management endpoints.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.routing import BaseRoute, Mount

from pyfly.container.ordering import get_order
from pyfly.web.adapters.starlette.context_bound import ContextBoundStarlette
from pyfly.web.adapters.starlette.filter_chain import WebFilterChainMiddleware
from pyfly.web.adapters.starlette.filters import (
    CorrelationFilter,
    RequestContextFilter,
    RequestLoggingFilter,
    SecurityHeadersFilter,
    TracingFilter,
    TransactionIdFilter,
)
from pyfly.web.ports.filter import WebFilter
from pyfly.web.ports.management import collect_management_routes

if TYPE_CHECKING:
    from pyfly.actuator.health import HealthAggregator
    from pyfly.actuator.http_exchanges import HttpExchangeRecorder
    from pyfly.context.application_context import ApplicationContext

# Capture filters belong on the MAIN app (they record *business* traffic for the
# actuator/admin endpoints). The management app must not re-add them or it would
# double-count and capture only management traffic. NOTE: RequestLoggingFilter is
# deliberately NOT here — it is the access log, which we DO want on the management
# app so requests to the management port are logged through the same logger.
_CAPTURE_FILTER_NAMES = frozenset({"MetricsFilter", "HttpExchangeRecorderFilter", "TraceCollectorFilter"})


def create_management_app(
    context: ApplicationContext,
    *,
    health_agg: HealthAggregator | None,
    http_exchange_recorder: HttpExchangeRecorder | None,
    admin_trace_collector: Any | None,
    metrics_filter: WebFilter | None = None,
    http_exchange_filter: WebFilter | None = None,
    actuator_active: bool,
    admin_enabled: bool,
    base_path: str = "",
) -> Starlette:
    """Build the management-only Starlette app (no business routes).

    Called from the main app's lifespan AFTER ``ApplicationContext.start()`` so
    security WebFilter beans and health indicators already exist.
    """
    from pyfly.actuator.health import HealthAggregator
    from pyfly.actuator.wiring import build_actuator_routes, install_health_indicators

    filters: list[WebFilter] = [
        RequestContextFilter(),
        CorrelationFilter.from_context(context),
        TracingFilter.from_context(context),
        TransactionIdFilter(),
        SecurityHeadersFilter(),
    ]
    # Access-log management traffic (health probes, Prometheus scrapes, admin
    # calls) through the same structured logger as the main app, honoring the
    # same opt-out flag. Without this, requests to the management port would be
    # invisible in the logs.
    request_logging_enabled = str(context.config.get("pyfly.web.request-logging.enabled", "true")).lower() in (
        "true",
        "1",
        "yes",
    )
    if request_logging_enabled:
        filters.append(RequestLoggingFilter())
    # Capture management-port traffic into the SAME recorders the main app uses,
    # so the dashboard/actuator on the management port (metrics, http-exchanges,
    # traces) reflect BOTH the application port and the management port. These are
    # the shared instances owned by the main app; a request traverses only one
    # app's chain, so counting/recording happens exactly once (no double count).
    # (TraceCollector/HttpExchange keep their own path exclusions for dashboard
    # self-polling.)
    for _capture in (metrics_filter, http_exchange_filter, admin_trace_collector):
        if _capture is not None and not any(f is _capture for f in filters):
            filters.append(_capture)
    builtin_types = tuple(type(f) for f in filters)

    # The management port (actuator + admin) is OPEN by default: it is a separate,
    # typically-internal port (Spring management.server.port parity) protected by
    # network isolation, not by the application's auth. The app's user security
    # WebFilters (e.g. an HttpSecurity gate with a deny-all catch-all scoped to the
    # MAIN app's URL space) would otherwise reject /admin, /actuator/info, etc. with
    # 401/403. Opt in with ``pyfly.management.security.enabled: true`` to also apply
    # the app's security/session/CSRF filters to the management port.
    management_security = str(context.config.get("pyfly.management.security.enabled", "false")).lower() in (
        "true",
        "1",
        "yes",
    )
    data_enabled = str(context.config.get("pyfly.admin.data.enabled", False)).lower() in ("true", "1", "yes")
    if data_enabled and not management_security:
        raise ValueError("Data admin on a management listener requires pyfly.management.security.enabled=true")
    if management_security:
        present = {id(f) for f in filters}
        for _cls, reg in context.container._registrations.items():
            inst = reg.instance
            if (
                inst is not None
                and id(inst) not in present
                and isinstance(inst, WebFilter)
                and not isinstance(inst, builtin_types)
                and type(inst).__name__ not in _CAPTURE_FILTER_NAMES
            ):
                filters.append(inst)
                present.add(id(inst))
    filters.sort(key=lambda f: get_order(type(f)))

    middleware = [Middleware(WebFilterChainMiddleware, filters=filters)]

    routes: list[BaseRoute] = []
    agg = health_agg
    if actuator_active:
        if agg is None:
            agg = HealthAggregator()
            install_health_indicators(context, agg)
        routes.extend(build_actuator_routes(context, agg, http_exchange_recorder))

    if admin_enabled:
        from pyfly.admin.wiring import build_admin_routes

        routes.extend(
            build_admin_routes(
                context,
                admin_trace_collector=admin_trace_collector,
                base_health_agg=agg,
                extra_post_start=[],
            )
        )

    # The application's own management routes (ManagementRoutesContributor beans). They are
    # asked here, after the context has started, so a contributor may close over beans; and
    # they go under the same base path as the actuator, because to the operator they are one
    # surface.
    routes.extend(collect_management_routes(context))

    if base_path:
        # Mount everything under the configured base path (Spring base-path).
        inner = Starlette(routes=routes)
        return ContextBoundStarlette(pyfly_context=context, middleware=middleware, routes=[Mount(base_path, app=inner)])
    return ContextBoundStarlette(pyfly_context=context, middleware=middleware, routes=routes)
