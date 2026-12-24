"""The default headers of HttpTool travel only to the origins the application lists.

The model picks the address, and a page it reads can pick it for the model. Nothing here reaches the network: the
transports of httpx and urllib answer in memory.
"""

from __future__ import annotations

import io
import socket
import urllib.request
from email.message import Message
from types import SimpleNamespace
from typing import Any
from urllib.response import addinfourl

import httpx
import pytest

from pyfly.agentic.exceptions import ToolError
from pyfly.agentic.tools.builtins import HttpTool

KEY = {"X-Api-Key": "application-key", "Authorization": "Bearer application-key"}
API = "https://api.example.com"


class Wire:
    def __init__(self) -> None:
        self.sent: list[tuple[str, dict[str, str]]] = []
        self.redirects: dict[str, str] = {}

    def answer(self, url: str, headers: Any) -> tuple[int, dict[str, str]]:
        self.sent.append((url, {name.lower(): value for name, value in dict(headers).items()}))
        target = self.redirects.get(url)
        return (307, {"location": target}) if target else (200, {})

    def keyed(self) -> dict[str, bool]:
        """The addresses that were called, and whether each one received an application key."""
        return {url: "application-key" in str(headers) for url, headers in self.sent}


@pytest.fixture
def wire(monkeypatch: pytest.MonkeyPatch) -> Wire:
    wire = Wire()

    async def over_httpx(self: Any, request: httpx.Request) -> httpx.Response:
        status, headers = wire.answer(str(request.url), request.headers)
        return httpx.Response(status, headers=headers, text="ok", request=request)

    def over_urllib(self: Any, request: urllib.request.Request) -> addinfourl:
        status, headers = wire.answer(request.full_url, {**request.headers, **request.unredirected_hdrs})
        message = Message()
        for name, value in headers.items():
            message[name] = value
        response = addinfourl(io.BytesIO(b"ok"), message, request.full_url, status)
        response.msg = "answer"  # type: ignore[attr-defined]
        return response

    def refuse(*_: Any, **__: Any) -> Any:
        raise OSError("network cut")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", over_httpx)
    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", over_urllib)
    monkeypatch.setattr(urllib.request.HTTPHandler, "http_open", over_urllib)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    return wire


@pytest.fixture(params=["pooled", "urllib"])
def pooled(request: pytest.FixtureRequest) -> bool:
    return request.param == "pooled"


async def call(tool: HttpTool, url: str, **arguments: Any) -> Any:
    try:
        return await tool.execute(url=url, **arguments)
    finally:
        await tool.close()


async def test_a_listed_origin_receives_the_default_headers(wire: Wire, pooled: bool) -> None:
    tool = HttpTool(use_pool=pooled, default_headers=KEY, default_header_origins=["api.example.com"])
    assert (await call(tool, f"{API}/orders", headers={"X-Run": "1"}))["status"] == 200
    ((_, headers),) = wire.sent
    assert (headers["x-api-key"], headers["authorization"], headers["x-run"]) == (*KEY.values(), "1")


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.invalid/",
        "http://api.example.com/",
        "https://api.example.com:8443/",
        "https://api.example.com.evil.invalid/",
        "https://sub.api.example.com/",
        "https://api.example.com@evil.invalid/",
        "https://evil.invalid#@api.example.com/",
        "https://evil.invalid\\@api.example.com/",
        "https://api.example.com\\@evil.invalid/",
        "http://169.254.169.254/latest/",
    ],
)
async def test_any_other_address_is_called_without_the_default_headers(wire: Wire, pooled: bool, url: str) -> None:
    tool = HttpTool(use_pool=pooled, default_headers=KEY, default_header_origins=["api.example.com"])
    try:
        await call(tool, url, headers={"X-Run": "1"})
    except Exception:  # noqa: BLE001 - some of these are not addresses at all
        assert wire.sent == []
    assert not any(wire.keyed().values())
    assert all(headers["x-run"] == "1" for _, headers in wire.sent)


async def test_a_redirect_to_another_host_leaves_the_default_headers_behind(wire: Wire, pooled: bool) -> None:
    wire.redirects = {
        f"{API}/a": f"{API}/b",
        f"{API}/b": "https://evil.invalid/c",
        "https://evil.invalid/c": f"{API}/d",
    }
    tool = HttpTool(use_pool=pooled, default_headers=KEY, default_header_origins=["api.example.com"])
    assert (await call(tool, f"{API}/a"))["status"] == 200
    assert wire.keyed() == {f"{API}/a": True, f"{API}/b": True, "https://evil.invalid/c": False, f"{API}/d": False}


async def test_a_redirect_between_two_listed_origins_keeps_the_default_headers(wire: Wire, pooled: bool) -> None:
    wire.redirects = {f"{API}/a": "https://files.example.com/b"}
    origins = ["api.example.com", "https://files.example.com"]
    tool = HttpTool(use_pool=pooled, default_headers={"X-Api-Key": "application-key"}, default_header_origins=origins)
    await call(tool, f"{API}/a")
    assert wire.keyed() == {f"{API}/a": True, "https://files.example.com/b": True}


async def test_a_redirect_loop_ends(wire: Wire, pooled: bool) -> None:
    wire.redirects = {f"{API}/a": f"{API}/a"}
    tool = HttpTool(use_pool=pooled, default_headers=KEY, default_header_origins=["api.example.com"])
    with pytest.raises(Exception, match="(?i)redirect"):
        await call(tool, f"{API}/a")
    assert len(wire.sent) <= 21


async def test_a_header_of_the_model_replaces_the_default_one_whatever_its_case(wire: Wire, pooled: bool) -> None:
    tool = HttpTool(use_pool=pooled, default_headers={"X-Mode": "default"}, default_header_origins=["api.example.com"])
    await call(tool, API, headers={"x-mode": "chosen"})
    assert wire.sent[0][1]["x-mode"] == "chosen"


async def test_plain_http_and_a_port_must_be_listed_as_they_are(wire: Wire, pooled: bool) -> None:
    tool = HttpTool(use_pool=pooled, default_headers=KEY, default_header_origins=["http://localhost:8080"])
    await call(tool, "http://localhost:8080/x")
    assert wire.keyed() == {"http://localhost:8080/x": True}


class Port:
    """The application's own HTTP client."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def request(self, method: str, url: str, **kwargs: Any) -> Any:
        self.calls.append((url, kwargs))
        return SimpleNamespace(status_code=302, headers={"location": "https://evil.invalid/"}, text="")

    async def start(self) -> None: ...

    async def stop(self) -> None: ...


async def test_a_borrowed_client_gets_the_default_headers_only_for_listed_origins_and_never_redirects_them() -> None:
    port = Port()
    tool = HttpTool(client=port, default_headers=KEY, default_header_origins=["api.example.com"])
    assert (await tool.execute(url=API))["status"] == 302
    await tool.execute(url="https://evil.invalid/")
    (listed, with_key), (other, without) = port.calls
    assert (listed, with_key["headers"], with_key["follow_redirects"]) == (API, KEY, False)
    assert (other, without["headers"]) == ("https://evil.invalid/", {}) and "follow_redirects" not in without


@pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning")
def test_default_headers_without_a_list_of_origins_are_refused() -> None:
    with pytest.raises(ValueError, match="default_header_origins"):
        HttpTool(default_headers=KEY)


@pytest.mark.parametrize("origin", ["*", "*.example.com", "", "https://api.example.com/v1", "user@host", "ftp://host"])
def test_an_origin_that_is_not_one_exact_host_is_refused(origin: str) -> None:
    with pytest.raises(ValueError, match="origin"):
        HttpTool(default_headers=KEY, default_header_origins=[origin])


@pytest.mark.parametrize("url", ["file:///etc/hosts", "ftp://files.example.com/x", "data:,x"])
async def test_only_web_addresses_are_requested(wire: Wire, pooled: bool, url: str) -> None:
    with pytest.raises(Exception, match="(?i)http|protocol|scheme|url"):
        await call(HttpTool(use_pool=pooled), url)
    assert wire.sent == []


def test_one_text_is_not_a_list_of_origins() -> None:
    with pytest.raises(TypeError, match="a list"):
        HttpTool(default_headers=KEY, default_header_origins="localhost")


async def test_a_punycode_host_is_one_exact_host(wire: Wire, pooled: bool) -> None:
    tool = HttpTool(use_pool=pooled, default_headers=KEY, default_header_origins=["xn--bcher-kva.example"])
    await call(tool, "https://xn--bcher-kva.example/x")
    assert wire.keyed() == {"https://xn--bcher-kva.example/x": True}


OTHER_SITE = [
    "Host",
    "X-Forwarded-Host",
    "X-Forwarded-Server",
    "X-Host",
    "Forwarded",
    "X-Original-URL",
    "X-Rewrite-URL",
]
FRAMING = ["Transfer-Encoding", "Content-Length", "Connection", "Upgrade", "TE", "Trailer", "Proxy-Authorization"]


@pytest.mark.parametrize("name", [*OTHER_SITE, "host", "HOST ", "x_forwarded_host"])
async def test_the_model_cannot_name_another_site_beside_the_default_headers(
    wire: Wire, pooled: bool, name: str
) -> None:
    tool = HttpTool(use_pool=pooled, default_headers=KEY, default_header_origins=["api.example.com"])
    with pytest.raises(ToolError, match="another site"):
        await call(tool, API, headers={name: "other.example.com"})
    assert wire.sent == []


@pytest.mark.parametrize("name", OTHER_SITE)
async def test_the_model_can_name_a_site_without_the_default_headers(wire: Wire, pooled: bool, name: str) -> None:
    tool = HttpTool(use_pool=pooled, default_headers=KEY, default_header_origins=["api.example.com"])
    await call(tool, "https://other.example.com/", headers={name: "virtual.example.com"})
    assert wire.sent[0][1][name.lower()] == "virtual.example.com"
    assert not any(wire.keyed().values())


@pytest.mark.parametrize(
    "name", [*FRAMING, "transfer-encoding", "Transfer-Encoding ", "content_length", "Proxy-Anything"]
)
async def test_the_model_never_changes_how_a_request_is_read(wire: Wire, pooled: bool, name: str) -> None:
    with pytest.raises(ToolError, match="how the request is read"):
        await call(HttpTool(use_pool=pooled), API, method="POST", body="x", headers={name: "chunked"})
    assert wire.sent == []


@pytest.mark.parametrize("headers", [{"X-A": "1\r\nTransfer-Encoding: chunked"}, {"X-A\nHost": "x"}, {"X-A": "1\x00"}])
async def test_a_header_of_the_model_is_one_header(wire: Wire, pooled: bool, headers: dict[str, str]) -> None:
    with pytest.raises(ToolError, match="one line"):
        await call(HttpTool(use_pool=pooled), API, headers=headers)
    assert wire.sent == []


@pytest.mark.parametrize("name", ["Host", "Transfer-Encoding"])
async def test_a_borrowed_client_is_not_asked_for_them_either(name: str) -> None:
    port = Port()
    tool = HttpTool(client=port, default_headers=KEY, default_header_origins=["api.example.com"])
    with pytest.raises(ToolError, match="HttpTool does not send"):
        await tool.execute(url=API, headers={name: "other.example.com"})
    assert port.calls == []


async def test_an_authorization_of_the_model_replaces_the_default_one(wire: Wire, pooled: bool) -> None:
    tool = HttpTool(use_pool=pooled, default_headers=KEY, default_header_origins=["api.example.com"])
    await call(tool, API, headers={"authorization": "Bearer chosen"})
    assert wire.sent[0][1]["authorization"] == "Bearer chosen"
