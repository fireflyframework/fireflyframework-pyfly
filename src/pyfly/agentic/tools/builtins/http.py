# Copyright 2026 Firefly Software Foundation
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

"""Built-in HTTP request tool.

Sends HTTP requests using httpx with connection pooling (if available),
or falls back to :mod:`urllib.request` if httpx is not installed.
Connection pooling significantly improves performance by reusing TCP connections.
"""

from __future__ import annotations

import asyncio
import logging
import urllib.request
import warnings
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlsplit

try:
    import httpx
except ImportError:  # pragma: no cover - optional dep
    httpx = None  # type: ignore[assignment]

from pyfly.agentic._runtime_context import selected_runtime
from pyfly.agentic.tools.base import AgentTool, GuardProtocol, ParameterSpec
from pyfly.client.ports.outbound import HttpClientPort

logger = logging.getLogger(__name__)

HTTPX_AVAILABLE = httpx is not None

_MAX_REDIRECTS = 20
_Origin = tuple[str, str, int]


def _origin(url: str) -> _Origin | None:
    """The scheme, host and port of *url*, or ``None`` when it does not name one web address beyond doubt.

    The model writes the URL, and two parsers can read one text as two hosts. An origin that not every parser
    agrees on is no origin.
    """
    if "\\" in url or any(character.isspace() or not character.isprintable() for character in url):
        return None
    try:
        parts = urlsplit(url)
        port = parts.port or {"http": 80, "https": 443}[parts.scheme]
        if not parts.hostname or "@" in parts.netloc:
            return None
        origin = parts.scheme, parts.hostname, port
        if httpx is not None:
            other = httpx.URL(url)
            # The host as it is sent: ``host`` shows a punycode name in Unicode.
            if (other.scheme, other.raw_host.decode("ascii"), other.port or port) != origin:
                return None
    except Exception:  # noqa: BLE001 - whatever a parser refuses is not an address
        return None
    return origin


def _listed_origin(entry: str) -> _Origin:
    """One entry of ``default_header_origins``: an exact host, for https, or an exact origin."""
    url = entry if "://" in entry else f"https://{entry}"
    origin = _origin(url)
    if origin is None or "*" in entry or urlsplit(url)[2:] not in {("", "", ""), ("/", "", "")}:
        raise ValueError(
            f"default_header_origins: {entry!r} is not an origin. Write one exact host, such as 'api.example.com' "
            "for https, or 'http://localhost:8080' for another scheme or port; write an international name in its "
            "'xn--' form."
        )
    return origin


#: Headers by which a proxy or a shared host picks the site or the path of a request.
_SITE_HEADERS = frozenset(
    {
        "host",
        "x-forwarded-host",
        "x-forwarded-server",
        "x-host",
        "forwarded",
        "x-original-url",
        "x-rewrite-url",
    }
)
#: Headers that say where a request ends and what the connection does next. The transport writes them.
_FRAMING_HEADERS = frozenset({"transfer-encoding", "content-length", "connection", "upgrade", "te", "trailer"})


def _plain_name(name: str) -> str:
    """The name as a server may read it: some take an underscore for a hyphen."""
    return name.strip().lower().replace("_", "-")


def _refuse_framing(headers: Mapping[str, str]) -> None:
    """Refuse a header of the model that changes how a server or a proxy reads the request."""
    for name, value in headers.items():
        if any(ord(character) < 32 and character != "\t" for character in f"{name}{value}"):
            raise ValueError("HttpTool does not send a header that is not one line")
        plain = _plain_name(name)
        if plain in _FRAMING_HEADERS or plain.startswith("proxy-"):
            raise ValueError(
                f"HttpTool does not send the {name!r} header of the model: it changes how the request is read, and a "
                "proxy could find a second request in it. Leave it out; the transport writes it."
            )


def _refuse_another_site(headers: Mapping[str, str]) -> None:
    """Refuse a header of the model that names another site while the default headers go with the request."""
    for name in headers:
        if _plain_name(name) in _SITE_HEADERS:
            raise ValueError(
                f"HttpTool does not send the {name!r} header of the model together with default_headers: it could "
                "take them to another site behind the same address. Leave it out."
            )


class _Redirects(urllib.request.HTTPRedirectHandler):
    """Follows a redirect and leaves the default headers behind when it goes to an origin that is not listed."""

    def __init__(self, tool: HttpTool, defaults: Mapping[str, str]) -> None:
        self._tool, self._defaults = tool, defaults

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        request = super().redirect_request(req, fp, code, msg, headers, newurl)
        if request is not None and not self._tool._listed(newurl):
            for name in self._defaults:
                request.remove_header(name.capitalize())
        return request


class HttpTool(AgentTool):
    """Execute HTTP requests (GET, POST, PUT, DELETE) with connection pooling.

    Uses httpx with connection pooling when available, providing significant
    performance improvements by reusing TCP connections. Falls back to urllib
    if httpx is not installed.

    Parameters:
        timeout: Request timeout in seconds.
        default_headers: Headers that the application adds, for example its key. They go only to
            ``default_header_origins``, which is required with them.
        default_header_origins: The exact hosts that receive the default headers: ``"api.example.com"``
            for https on its usual port, or a whole origin such as ``"http://localhost:8080"``. The
            model can still call any other address, without those headers.
        guards: Optional guard chain.
        use_pool: Whether to use connection pooling (requires httpx).
        pool_size: Maximum number of connections in the pool.
        pool_max_keepalive: Maximum number of idle connections to keep alive.
    """

    def __init__(
        self,
        *,
        client: HttpClientPort | None = None,
        timeout: float = 30.0,
        default_headers: dict[str, str] | None = None,
        default_header_origins: Sequence[str] = (),
        guards: Sequence[GuardProtocol] = (),
        use_pool: bool = True,
        pool_size: int = 100,
        pool_max_keepalive: int = 20,
    ) -> None:
        super().__init__(
            "http",
            description="Send HTTP requests (GET, POST, PUT, DELETE)",
            tags=["http", "web"],
            guards=guards,
            timeout=timeout,
            parameters=[
                ParameterSpec(name="url", python_type=str, description="Request URL", required=True),
                ParameterSpec(name="method", python_type=str, description="HTTP method", required=False, default="GET"),
                ParameterSpec(
                    name="body", python_type=str | None, description="Request body", required=False, default=None
                ),
                ParameterSpec(
                    name="headers",
                    python_type=dict[str, str],
                    description="Additional headers",
                    required=False,
                    default=None,
                ),
            ],
        )
        self._client: Any = None  # before any refusal: __del__ reads it
        if isinstance(default_header_origins, str):
            raise TypeError(
                f"default_header_origins takes a list of origins, not one text: [{default_header_origins!r}]"
            )
        if default_headers and not default_header_origins:
            raise ValueError(
                "HttpTool has default_headers and no default_header_origins. The model chooses the address of each "
                "request, so name the hosts that may receive these headers: default_header_origins=['api.example.com']."
            )
        self._timeout = timeout
        self._default_headers = dict(default_headers or {})
        self._default_header_origins = frozenset(_listed_origin(entry) for entry in default_header_origins)
        runtime = selected_runtime()
        self._managed_runtime = runtime
        self._native_client = client if client is not None else (runtime.http_client if runtime is not None else None)
        self._use_pool = runtime is None and self._native_client is None and use_pool and HTTPX_AVAILABLE

        # Create httpx client with connection pooling
        if self._use_pool:
            assert httpx is not None  # guaranteed by HTTPX_AVAILABLE
            limits = httpx.Limits(
                max_connections=pool_size,
                max_keepalive_connections=pool_max_keepalive,
            )
            self._client = httpx.AsyncClient(
                timeout=timeout,
                limits=limits,
                follow_redirects=True,
            )
            logger.info(
                "HttpTool initialized with connection pooling (pool_size=%d, max_keepalive=%d)",
                pool_size,
                pool_max_keepalive,
            )
        else:
            self._client = None
            if use_pool and not HTTPX_AVAILABLE:
                logger.warning("Connection pooling requested but httpx not available. Install with: pip install httpx")

    def __del__(self) -> None:
        """Warn if the client was not explicitly closed."""
        if self._client is not None:
            warnings.warn(
                f"Unclosed {self.__class__.__name__!r}. Call 'await tool.close()' to release connections.",
                ResourceWarning,
                stacklevel=2,
            )

    async def close(self) -> None:
        """Close the HTTP client and release connections."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _execute(self, **kwargs: Any) -> dict[str, Any]:
        url: str = kwargs["url"]
        method: str = kwargs.get("method", "GET").upper()
        body: str | None = kwargs.get("body")
        chosen: dict[str, str] = dict(kwargs.get("headers") or {})
        _refuse_framing(chosen)
        defaults: dict[str, str] = {}
        if self._default_headers and self._listed(url):
            replaced = {name.lower() for name in chosen}
            defaults = {name: value for name, value in self._default_headers.items() if name.lower() not in replaced}
        if defaults:
            _refuse_another_site(chosen)
        headers = {**defaults, **chosen}

        if self._native_client is None and self._managed_runtime is not None:
            self._native_client = self._managed_runtime.http_client
            if self._native_client is None:
                raise ValueError("Managed HttpTool requires an application HttpClientPort bean")
        if self._native_client is not None:
            # The application's client may follow redirects by itself, and would take the default headers along.
            limits: dict[str, Any] = {"follow_redirects": False} if defaults else {}

            async def request() -> Any:
                assert self._native_client is not None
                return await self._native_client.request(
                    method=method,
                    url=url,
                    content=body.encode("utf-8") if body else None,
                    headers=headers,
                    **limits,
                )

            response = (
                await self._managed_runtime.on_application_loop(request)
                if self._managed_runtime is not None
                else await request()
            )
            return {"status": response.status_code, "headers": dict(response.headers), "body": response.text}
        if urlsplit(url).scheme.lower() not in {"http", "https"}:
            raise ValueError("HttpTool requests only http and https URLs")
        if self._client is not None:
            # Use httpx with connection pooling
            return await self._do_request_httpx(url, method, body, headers, defaults)
        else:
            # Fallback to urllib
            return await asyncio.to_thread(self._do_request_urllib, url, method, body, headers, defaults)

    def _listed(self, url: str) -> bool:
        """Whether the application listed the origin of *url* for its default headers."""
        return _origin(url) in self._default_header_origins

    async def _do_request_httpx(
        self, url: str, method: str, body: str | None, headers: dict[str, str], defaults: Mapping[str, str]
    ) -> dict[str, Any]:
        """Perform the async HTTP request using httpx with connection pooling."""
        assert self._client is not None

        content = body.encode("utf-8") if body else None
        if not defaults:
            response = await self._client.request(method=method, url=url, content=content, headers=headers)
        else:
            response = await self._follow_with_defaults(
                self._client.build_request(method=method, url=url, content=content, headers=headers), defaults
            )

        return {
            "status": response.status_code,
            "headers": dict(response.headers),
            "body": response.text,
        }

    async def _follow_with_defaults(self, request: Any, defaults: Mapping[str, str]) -> Any:
        """Send a request with default headers and follow its redirects, without them outside the listed origins."""
        for _ in range(_MAX_REDIRECTS + 1):
            response = await self._client.send(request, follow_redirects=False)
            if response.next_request is None:
                return response
            request = response.next_request
            if not self._listed(str(request.url)):
                for name in defaults:
                    request.headers.pop(name, None)
        raise RuntimeError(f"HttpTool stopped after {_MAX_REDIRECTS} redirects")

    def _do_request_urllib(
        self, url: str, method: str, body: str | None, headers: dict[str, str], defaults: Mapping[str, str]
    ) -> dict[str, Any]:
        """Perform the blocking HTTP request using urllib in a thread."""
        data = body.encode("utf-8") if body else None
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        # An opener of its own only when there is something to leave behind on a redirect.
        send = urllib.request.build_opener(_Redirects(self, defaults)).open if defaults else urllib.request.urlopen

        with send(req, timeout=self._timeout) as resp:
            response_body = resp.read().decode("utf-8")
            return {
                "status": resp.status,
                "headers": dict(resp.headers),
                "body": response_body,
            }
