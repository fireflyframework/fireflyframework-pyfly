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
"""PyFly web application factory built on Starlette."""

from __future__ import annotations

import contextlib
import ipaddress
import logging
from collections.abc import AsyncIterator, Callable
from typing import TYPE_CHECKING, Any

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.routing import Route

from pyfly.container.ordering import get_order
from pyfly.web.adapters.starlette.context_bound import ContextBoundStarlette
from pyfly.web.adapters.starlette.controller import ControllerRegistrar, controllers, drop_left_out_controllers
from pyfly.web.adapters.starlette.docs import (
    make_openapi_endpoint,
    make_redoc_endpoint,
    make_swagger_ui_endpoint,
)
from pyfly.web.adapters.starlette.errors import global_exception_handler
from pyfly.web.adapters.starlette.filter_chain import WebFilterChainMiddleware
from pyfly.web.adapters.starlette.filters import (
    CorrelationFilter,
    RequestContextFilter,
    RequestLoggingFilter,
    SecurityHeadersFilter,
    TracingFilter,
    TransactionIdFilter,
)
from pyfly.web.openapi import OpenAPIGenerator
from pyfly.web.ports.filter import WebFilter
from pyfly.websocket.adapters.starlette import WebSocketRegistrar

if TYPE_CHECKING:
    from pyfly.context.application_context import ApplicationContext
    from pyfly.web.cors import CORSConfig


def create_app(
    title: str = "PyFly",
    version: str = "0.1.0",
    description: str = "",
    debug: bool = False,
    context: ApplicationContext | None = None,
    docs_enabled: bool = True,
    extra_routes: list[Route] | None = None,
    actuator_enabled: bool | None = None,
    cors: CORSConfig | None = None,
    lifespan: object | None = None,
    openapi_generator: OpenAPIGenerator | None = None,
) -> Starlette:
    """Create a Starlette application with PyFly enterprise middleware.

    When ``context`` is provided, auto-discovers all ``@rest_controller`` beans
    and mounts their routes.  Also auto-discovers user ``WebFilter``,
    ``ActuatorEndpoint``, ``@websocket_mapping``, and ``@sse_mapping`` beans.

    Includes:
    - WebFilter chain (transaction ID, request logging, security headers, + user filters)
    - Global exception handler (RFC 7807 style)
    - OpenAPI spec, Swagger UI, and ReDoc (when docs_enabled)
    - Actuator endpoints (when actuator_enabled)
    - CORS support (when cors is provided)
    - WebSocket routes (auto-discovered from @websocket_mapping)
    - SSE routes (auto-discovered from @sse_mapping)
    """
    # Detect the admin dashboard early. Its HTTP trace collector is a WebFilter
    # that must join the chain *here*, while the ASGI middleware is being
    # assembled — which happens before ``ApplicationContext.start()`` runs. The
    # auto-configuration bean for it is therefore not yet instantiated, so we
    # create and own the instance directly and hand the same object to the
    # admin route providers below.
    admin_enabled = False
    if context is not None:
        admin_enabled = str(context.config.get("pyfly.admin.enabled", "false")).lower() in ("true", "1", "yes")

    admin_trace_collector = None
    if admin_enabled:
        from pyfly.actuator.exposure import base_path as actuator_base_path
        from pyfly.admin.middleware.trace_collector import TraceCollectorFilter

        admin_trace_collector = TraceCollectorFilter(
            admin_path=str(context.config.get("pyfly.admin.path", "/admin")) if context else "/admin",
            actuator_path=actuator_base_path(context.config if context else None),
        )

    # HTTP auto-instrumentation (Spring Boot `http.server.requests` parity). Like
    # the admin trace collector, the MetricsFilter is a WebFilter that must join
    # the chain HERE while the ASGI middleware is assembled — which happens before
    # ``ApplicationContext.start()`` instantiates beans. Resolving it as a bean
    # would therefore yield ``None`` and silently leave HTTP metrics uncollected,
    # so we own the instance directly (enabled by default, like Spring Boot).
    metrics_filter_instance: WebFilter | None = None
    metrics_filter_type: type | None = None
    if context is not None:
        metrics_enabled = str(context.config.get("pyfly.observability.metrics.enabled", "true")).lower() in (
            "true",
            "1",
            "yes",
        )
        if metrics_enabled:
            try:
                from pyfly.web.adapters.starlette.filters.metrics_filter import MetricsFilter

                # Histogram buckets for http.server.requests (Spring key:
                # management.metrics.distribution.percentiles-histogram.http.server.requests).
                # The meter-name segment contains dots, so read it from the section.
                hist_section = context.config.get_section("pyfly.management.metrics.distribution.percentiles-histogram")
                histogram = str(
                    hist_section.get(
                        "http.server.requests",
                        context.config.get("pyfly.observability.metrics.histogram.enabled", "false"),
                    )
                ).lower() in ("true", "1", "yes")
                metrics_filter_instance = MetricsFilter(histogram=histogram)
                metrics_filter_type = MetricsFilter

                # Register Micrometer-named process/system meters (process_uptime_seconds,
                # process_cpu_usage, system_cpu_count, ...) into the Prometheus registry.
                from pyfly.observability.process_metrics import register_process_metrics

                register_process_metrics()
            except (ImportError, AssertionError):
                metrics_filter_instance = None  # prometheus_client not installed

    # Server-layer observability (pyfly.server.observability.*). The pure-ASGI
    # server-metrics middleware (added as the OUTERMOST middleware below) is the
    # PRIMARY source for live connection / in-flight / request gauges — it runs
    # in every worker, for every server and worker count, unlike a server's native
    # stats which on the forked uvicorn.run path live in objects the in-worker
    # lifespan cannot reach. The ServerMetricsBinder (started in the lifespan)
    # adds worker / uptime / lifecycle meters. Both no-op without prometheus_client.
    server_obs_enabled = False
    server_obs_interval = 5.0
    if context is not None:
        server_obs_enabled = str(context.config.get("pyfly.server.observability.enabled", "true")).lower() in (
            "true",
            "1",
            "yes",
        )
        try:
            server_obs_interval = float(context.config.get("pyfly.server.observability.sample-interval-seconds", 5.0))
        except (TypeError, ValueError):
            server_obs_interval = 5.0

    # Resolve actuator state early so the httpexchanges recorder filter (if any)
    # can join the chain alongside the metrics filter and trace collector.
    from pyfly.actuator.wiring import make_http_exchange_filter, resolve_actuator_active

    actuator_active = resolve_actuator_active(context, actuator_enabled)
    http_exchange_recorder, http_exchange_filter = make_http_exchange_filter(context, actuator_active)

    # Management server port separation (Spring management.server.* parity). When a
    # separate management port is configured, the actuator + admin routes are served
    # by a dedicated in-process listener (started in the lifespan below) instead of
    # being mounted on the main business app. The data-capture filters stay on the
    # main app so the moved endpoints still report on business traffic.
    management_mode = "shared"
    management_props = None
    if context is not None:
        import os as _os

        from pyfly.config.properties.server import resolve_app_port
        from pyfly.server.management_server import resolve_management_mode

        _env_port = _os.environ.get("_PYFLY_SERVER_PORT")
        _main_port = int(_env_port) if _env_port else resolve_app_port(context.config)
        management_mode, management_props = resolve_management_mode(context.config, _main_port)
    if management_mode == "disabled":
        actuator_active = False
        admin_enabled = False
    management_separated = management_mode == "separate"
    # Serving actuator/admin on a separate port needs a lifespan hook to start the
    # management listener. Without one (e.g. ``create_app(context=ctx)`` with an
    # already-started context), degrade to shared so the endpoints are never
    # silently unreachable.
    _serve_separately = management_separated and lifespan is not None

    if admin_enabled and context is not None:
        from pyfly.admin.config import AdminProperties
        from pyfly.config.properties.server import resolve_app_host

        if not context.config.bind(AdminProperties).require_auth:
            if _serve_separately and management_props is not None:
                admin_host = management_props.address or resolve_app_host(context.config)
                admin_port = management_props.port
            else:
                admin_host = _os.environ.get("_PYFLY_SERVER_HOST") or resolve_app_host(context.config)
                admin_port = _main_port
            try:
                loopback = ipaddress.ip_address(admin_host.strip("[]")).is_loopback
            except ValueError:
                loopback = admin_host.lower().rstrip(".") == "localhost"
            if not loopback:
                security_hint = ""
                if _serve_separately and str(
                    context.config.get("pyfly.management.security.enabled", "false")
                ).lower() not in ("true", "1", "yes"):
                    security_hint = (
                        " The separate management listener excludes application security/session/CSRF filters;"
                        " set pyfly.management.security.enabled=true to include them."
                    )
                logging.getLogger(__name__).warning(
                    "Admin is externally bound at %s:%s without required authentication. "
                    "Set pyfly.admin.require-auth=true and configure authentication/roles, "
                    "or restrict the listener to loopback and isolate it at the network boundary.%s",
                    admin_host,
                    admin_port,
                    security_hint,
                )

    # --- Build the WebFilter chain ---
    # RequestContextFilter runs first (HIGHEST_PRECEDENCE) so REQUEST-scoped beans
    # and @pre_authorize/@post_authorize have a live RequestContext to read.
    # Per-request access logging is on by default; it can be disabled to shave per-request
    # footprint (the structlog emit is the costliest filter) via pyfly.web.request-logging.enabled.
    request_logging_enabled = context is None or str(
        context.config.get("pyfly.web.request-logging.enabled", "true")
    ).lower() in ("true", "1", "yes")
    filters: list[WebFilter] = [
        RequestContextFilter(),
        CorrelationFilter.from_context(context),
        TracingFilter.from_context(context),
        TransactionIdFilter(),
    ]
    if request_logging_enabled:
        filters.append(RequestLoggingFilter())
    filters.append(SecurityHeadersFilter())
    if metrics_filter_instance is not None:
        filters.append(metrics_filter_instance)
    if http_exchange_filter is not None:
        filters.append(http_exchange_filter)
    if admin_trace_collector is not None:
        filters.append(admin_trace_collector)

    builtin_filter_types = (
        RequestContextFilter,
        CorrelationFilter,
        TracingFilter,
        TransactionIdFilter,
        RequestLoggingFilter,
        SecurityHeadersFilter,
    )

    def _install_user_filters() -> int:
        """Append user ``WebFilter`` beans not already in the chain, re-sorting.

        Runs eagerly and again after ``ApplicationContext.start()`` so filters
        whose beans are only instantiated during startup (security, session,
        CSRF, HTTP-security) actually join the live chain (audit #40/#41/#42/#43).
        """
        if context is None:
            return 0
        present = {id(f) for f in filters}
        added = 0
        for _cls, reg in context.container._registrations.items():
            inst = reg.instance
            if (
                inst is not None
                and id(inst) not in present
                and isinstance(inst, WebFilter)
                and not isinstance(inst, builtin_filter_types)
                # The MetricsFilter is owned directly above; skip the bean copy
                # so the request timer is not wired (and counted) twice.
                and not (metrics_filter_type is not None and isinstance(inst, metrics_filter_type))
            ):
                filters.append(inst)
                present.add(id(inst))
                added += 1
        if added:
            # Built-in filters use HIGHEST_PRECEDENCE offsets; re-sort in place so
            # the live list (shared with WebFilterChainMiddleware) stays ordered.
            filters.sort(key=lambda f: get_order(type(f)))
        return added

    _install_user_filters()

    # CORS auto-configuration (audit #204): when no explicit CORSConfig is passed,
    # build one from ``pyfly.web.cors.*`` so CORS is enabled purely via YAML, like
    # Spring's CorsAutoConfiguration. Secure-by-default: disabled unless opted in.
    if cors is None and context is not None:
        from pyfly.web.cors import CORSConfig as _CORSConfig

        cors = _CORSConfig.from_config(context.config)

    # CORS middleware must be the OUTERMOST middleware (first in the list) so it
    # answers the OPTIONS preflight itself — and adds the Access-Control-* headers
    # — BEFORE the WebFilterChain (which holds the security gate). Otherwise the
    # gate rejects the credential-less preflight with 401 and the browser blocks
    # the real request ("Load failed"). Starlette applies middleware outermost
    # first, so CORS is prepended ahead of WebFilterChainMiddleware.
    middleware: list[Middleware] = []
    # Server-metrics counter is the OUTERMOST middleware so it observes every raw
    # ASGI connection (incl. websockets + CORS preflights) before any other layer.
    if server_obs_enabled:
        from pyfly.web.adapters.starlette.asgi_server_metrics import ServerMetricsASGIMiddleware

        middleware.append(Middleware(ServerMetricsASGIMiddleware, enabled=True))
    if cors is not None:
        from starlette.middleware.cors import CORSMiddleware

        middleware.append(
            Middleware(
                CORSMiddleware,
                allow_origins=cors.allowed_origins,
                allow_methods=cors.allowed_methods,
                allow_headers=cors.allowed_headers,
                allow_credentials=cors.allow_credentials,
                expose_headers=cors.exposed_headers,
                max_age=cors.max_age,
            )
        )
    middleware.append(Middleware(WebFilterChainMiddleware, filters=filters))

    routes: list[Route] = []
    registrar = ControllerRegistrar()

    def _collect_context_routes() -> list[Route]:
        """Collect controller / websocket / SSE / OAuth2-login routes.

        Re-runnable: @bean-produced controllers (orchestration, IDP, config
        server) only register their classes during ``ApplicationContext.start()``,
        so this is called eagerly and again after startup to mount routes that
        were not yet discoverable at ``create_app`` time (audit #163/#22/#44/#83).
        """
        if context is None:
            return []
        collected: list[Route] = list(registrar.collect_routes(context))
        collected.extend(WebSocketRegistrar().collect_routes(context))  # type: ignore[arg-type]

        from pyfly.web.sse.adapters.starlette import SSERegistrar

        collected.extend(SSERegistrar().collect_routes(context))

        # OAuth2 login routes exist only when the security extra (pyjwt) is
        # installed and an OAuth2LoginHandler bean is registered. Import lazily and
        # tolerate its absence so a web-only install (pyfly[web], no pyfly[security])
        # still boots — otherwise create_app() crashes on `import jwt`.
        oauth2_login_cls: type | None
        try:
            from pyfly.security.oauth2.login import OAuth2LoginHandler

            oauth2_login_cls = OAuth2LoginHandler
        except ImportError:
            oauth2_login_cls = None

        if oauth2_login_cls is not None:
            for _cls, reg in context.container._registrations.items():
                if reg.instance is not None and isinstance(reg.instance, oauth2_login_cls):
                    collected.extend(reg.instance.routes())
                    break
        return collected

    routes.extend(_collect_context_routes())

    # Config-server and feature-flag sync routes when the context is already started at create_app time
    # (otherwise the post-start rescan mounts them) — audit #83.
    if context is not None:
        from pyfly.config_server.wiring import build_config_server_routes
        from pyfly.feature_flags.server import build_feature_flag_server_routes

        routes.extend(build_config_server_routes(context))
        routes.extend(build_feature_flag_server_routes(context))

    # Append caller-supplied routes (e.g. test helpers)
    if extra_routes:
        routes.extend(extra_routes)

    # Post-start hooks run once after ApplicationContext.start() (inside the
    # lifespan), when every bean is finally instantiated.
    _extra_post_start: list[Callable[[], None]] = []

    # Mount actuator endpoints when active (actuator_active resolved above).
    agg = None
    if actuator_active:
        from pyfly.actuator.health import HealthAggregator
        from pyfly.actuator.wiring import build_actuator_routes, install_health_indicators

        agg = HealthAggregator()

        # Auto-discover HealthIndicator beans from context.
        #
        # NOTE: ``create_app`` is typically called BEFORE the ApplicationContext
        # has started (the startup happens inside the ASGI ``lifespan``
        # function). At this point user / auto-configuration beans have
        # been *registered* but not *instantiated*, so the eager scan only
        # finds indicators that were attached as static singletons.
        #
        # The remaining indicators are picked up by ``_install_indicators``
        # which we attach to the Starlette ``on_startup`` hook below — by
        # the time on_startup fires, the lifespan has already triggered
        # ``PyFlyApplication.startup()`` and every bean has been built.
        def _install_indicators() -> None:
            install_health_indicators(context, agg)

        _install_indicators()
        _extra_post_start.append(_install_indicators)

        # When separated, actuator routes live on the management app, not here.
        if not _serve_separately:
            routes.extend(build_actuator_routes(context, agg, http_exchange_recorder))

    # Mount admin dashboard when enabled (unless served on the management port).
    if admin_enabled and context is not None and not _serve_separately:
        from pyfly.admin.wiring import build_admin_routes

        routes.extend(
            build_admin_routes(
                context,
                admin_trace_collector=admin_trace_collector,
                base_health_agg=agg,
                extra_post_start=_extra_post_start,
            )
        )

    # The application's own management routes (ManagementRoutesContributor beans) belong to
    # the management surface: on the management app when it is separate, here when it is
    # shared, nowhere when management is disabled — exactly like the actuator.
    #
    # Two scans, like the health indicators. A contributor is a bean, and under the canonical
    # boot order (create_app at import, ctx.start() inside the lifespan) no bean exists yet
    # when this line runs — so this scan finds contributors only in a context started
    # beforehand (tests, embedded use), and ``_install_dynamic_wiring`` scans again after
    # start(). ``_contributors_asked`` is shared by both so a contributor is asked once and a
    # route mounted once. Before 26.09.06 fixed this, the first scan was the only one and a
    # service booted the canonical way answered 404 in shared mode for a route that was live on
    # its management port in production.
    _contributors_asked: set[int] = set()
    _mount_contributed_routes = context is not None and management_mode != "disabled" and not _serve_separately
    if _mount_contributed_routes and context is not None:
        from pyfly.web.ports.management import collect_management_routes

        routes.extend(collect_management_routes(context, asked=_contributors_asked))

    # Collect route metadata (used for OpenAPI and startup logging)
    route_metadata = registrar.collect_route_metadata(context) if context is not None else []
    documented = controllers(context) if context is not None else []

    # Generate OpenAPI spec and doc routes
    describe_kept: Callable[[], None] | None = None
    if docs_enabled:
        from pyfly.web.adapters.starlette.mounted_routes import collect_mounted_routes

        generator = openapi_generator or OpenAPIGenerator(title=title, version=version, description=description)
        # The caller's own routes and sub-applications are served beside the controllers; the
        # document describes them too, or a diff of it cannot see them go.
        mounted_routes = collect_mounted_routes(extra_routes) if extra_routes else []

        def _describe() -> dict[str, Any]:
            described = registrar.collect_route_metadata(context, among=documented) if context is not None else []
            sockets = registrar.collect_websocket_routes(context, among=documented) if context is not None else []
            return generator.generate(
                described or None, websocket_routes=sockets or None, mounted_routes=mounted_routes or None
            )

        spec = _describe()

        def _describe_again() -> None:
            """Describe the application without the controllers its start left out."""
            kept = _describe()
            spec.clear()
            spec.update(kept)

        describe_kept = _describe_again

        routes.extend(
            [
                Route("/openapi.json", make_openapi_endpoint(spec)),
                Route("/docs", make_swagger_ui_endpoint(title)),
                Route("/redoc", make_redoc_endpoint(title)),
            ]
        )

    # Late beans (security/session/CSRF WebFilters, @bean-produced controllers,
    # health indicators) are only instantiated by ``ApplicationContext.start()``,
    # which runs inside the provided lifespan — AFTER this factory returns. So
    # re-run filter discovery, controller-route collection, and the indicator
    # scan immediately after startup; otherwise authentication filters never run,
    # orchestration/IDP routes are unreachable, and /actuator/health reports UP
    # even when a subsystem is DOWN. (When no lifespan is supplied — e.g. tests
    # pass an already-started context — the eager scans above already caught
    # everything.)
    def _route_key(r: object) -> tuple[str, frozenset[str]]:
        return (getattr(r, "path", ""), frozenset(getattr(r, "methods", None) or ()))

    def _install_dynamic_wiring(app_: Starlette) -> None:
        from pyfly.web.adapters.starlette.branded_pages import remove_welcome_fallback
        from pyfly.web.adapters.starlette.webapp_wiring import install_webapp

        _install_user_filters()
        remove_welcome_fallback(app_)
        if context is not None and len(controllers(context, among=documented)) != len(documented):
            drop_left_out_controllers(app_.router.routes, context)
            if describe_kept is not None:
                describe_kept()
        existing = {_route_key(r) for r in app_.router.routes}
        for r in _collect_context_routes():
            key = _route_key(r)
            if key not in existing:
                app_.router.routes.append(r)
                existing.add(key)
        # Mount config-server and feature-flag sync routes — their beans only exist after
        # start(), so they must be discovered here, not at create_app time (#83).
        if context is not None:
            from pyfly.config_server.wiring import build_config_server_routes
            from pyfly.feature_flags.server import build_feature_flag_server_routes

            for r in [*build_config_server_routes(context), *build_feature_flag_server_routes(context)]:
                key = _route_key(r)
                if key not in existing:
                    app_.router.routes.append(r)
                    existing.add(key)
        if _mount_contributed_routes and context is not None:
            from pyfly.web.ports.management import collect_management_routes

            for r in collect_management_routes(context, asked=_contributors_asked):
                key = _route_key(r)
                if key not in existing:
                    app_.router.routes.append(r)
                    existing.add(key)
        for hook in _extra_post_start:
            hook()
        install_webapp(app_, context)
        # Rebuild the exception-converter chain now that user @bean ExceptionConverter
        # instances exist (they are only created during start()) — audit #202.
        if context is not None:
            from pyfly.web.converters import build_exception_converter_service

            app_.state.pyfly_exception_converter_service = build_exception_converter_service(context)

    effective_lifespan = lifespan
    if context is not None and lifespan is not None:
        _user_lifespan = lifespan

        @contextlib.asynccontextmanager
        async def _lifespan_with_dynamic_wiring(app_: Starlette) -> AsyncIterator[None]:
            async with _user_lifespan(app_):  # type: ignore[operator]
                _install_dynamic_wiring(app_)  # beans are now instantiated
                mgmt_server = None
                server_binder = None
                if server_obs_enabled:
                    from pyfly.observability.server_metrics import build_binder_for_context

                    server_binder = build_binder_for_context(context, sample_interval=server_obs_interval)
                    if server_binder is not None:
                        await server_binder.start()
                try:
                    if _serve_separately and management_props is not None and context is not None:
                        from pyfly.config.properties.server import resolve_app_host
                        from pyfly.server.management_server import ManagementServer
                        from pyfly.web.adapters.starlette.management_app import create_management_app

                        mgmt_app = create_management_app(
                            context,
                            health_agg=agg,
                            http_exchange_recorder=http_exchange_recorder,
                            admin_trace_collector=admin_trace_collector,
                            metrics_filter=metrics_filter_instance,
                            http_exchange_filter=http_exchange_filter,
                            actuator_active=actuator_active,
                            admin_enabled=admin_enabled,
                            base_path=management_props.base_path,
                        )
                        # Exposed for the same reason as the health aggregator: a test or an
                        # embedding host can drive the management surface without binding the
                        # listener's port a second time.
                        app_.state.pyfly_management_app = mgmt_app
                        mgmt_host = management_props.address or resolve_app_host(context.config)
                        mgmt_server = ManagementServer(
                            mgmt_app, host=str(mgmt_host), port=int(management_props.port or 0)
                        )
                        await mgmt_server.start()
                    yield
                finally:
                    if server_binder is not None:
                        await server_binder.stop()
                    if mgmt_server is not None:
                        await mgmt_server.stop()

        effective_lifespan = _lifespan_with_dynamic_wiring

    app = ContextBoundStarlette(
        pyfly_context=context,
        debug=debug,
        middleware=middleware,
        routes=routes,
        lifespan=effective_lifespan,
    )

    # Store metadata for startup logging
    app.state.pyfly_route_metadata = route_metadata
    app.state.pyfly_docs_enabled = docs_enabled

    # Expose the live actuator HealthAggregator so consumers can register extra
    # health indicators after create_app (e.g. a readiness-only probe for an
    # external dependency). This is the SAME aggregator the live health routes
    # use — whether actuator runs on the main app (shared mode) or on the
    # separate management app — so indicators added here are reflected on
    # /actuator/health regardless of management mode.
    if agg is not None:
        app.state.pyfly_health_aggregator = agg

    # Expose the post-start rescan for callers that manage their own lifespan.
    app.state.pyfly_install_dynamic_wiring = lambda: _install_dynamic_wiring(app)
    if actuator_active:
        app.state.pyfly_install_health_indicators = _install_indicators

    # Register global exception handler + its converter chain (audit #202).
    # Built-ins are available immediately; user converter beans are folded in by
    # _install_dynamic_wiring once the context has started.
    from pyfly.web.converters import build_exception_converter_service

    app.state.pyfly_exception_converter_service = build_exception_converter_service(context)
    app.add_exception_handler(Exception, global_exception_handler)

    # JSON serializer + HttpMessageConverter chain + RFC 7807 flag — shared with the
    # FastAPI adapter via install_serialization_state so the two cannot drift.
    from pyfly.web.adapters.starlette.html_errors import install_problem_documents
    from pyfly.web.message_converters import install_serialization_state

    install_serialization_state(app, context)
    install_problem_documents(app)

    from pyfly.web.adapters.starlette.webapp_wiring import install_webapp

    install_webapp(app, context)
    return app
