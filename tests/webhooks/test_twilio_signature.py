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
"""Twilio signs a JSON request through the ``bodySHA256`` query parameter of the signed URL."""

from __future__ import annotations

import base64
import hashlib
import hmac

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route
from starlette.testclient import TestClient

from pyfly.webhooks import TwilioSignatureValidator

TOKEN = "12345"
BODY = b'{"MessageSid": "SM1", "Status": "delivered"}'


def _sign(url: str, params: dict[str, str] | None = None) -> str:
    signed = url + "".join(f"{key}{value}" for key, value in sorted((params or {}).items()))
    return base64.b64encode(hmac.new(TOKEN.encode(), signed.encode(), hashlib.sha1).digest()).decode()


def _json_url(body: bytes = BODY) -> str:
    return f"https://example.test/hook?tenant=1&bodySHA256={hashlib.sha256(body).hexdigest()}"


def test_the_signed_json_body_is_accepted() -> None:
    url = _json_url()
    assert TwilioSignatureValidator(TOKEN).is_valid(url=url, params={}, signature=_sign(url), body=BODY)


def test_a_json_body_that_was_changed_is_rejected() -> None:
    url = _json_url()
    changed = BODY.replace(b"delivered", b"failed")
    assert not TwilioSignatureValidator(TOKEN).is_valid(url=url, params={}, signature=_sign(url), body=changed)


def test_a_json_request_checked_without_its_body_is_rejected() -> None:
    url = _json_url()
    assert not TwilioSignatureValidator(TOKEN).is_valid(url=url, params={}, signature=_sign(url))


def test_a_body_whose_digest_the_url_does_not_carry_is_rejected() -> None:
    url = "https://example.test/hook"
    assert not TwilioSignatureValidator(TOKEN).is_valid(url=url, params={}, signature=_sign(url), body=BODY)


def test_the_body_digest_is_read_whatever_its_case() -> None:
    url = f"https://example.test/hook?bodySHA256={hashlib.sha256(BODY).hexdigest().upper()}"
    assert TwilioSignatureValidator(TOKEN).is_valid(url=url, params={}, signature=_sign(url), body=BODY)


@pytest.mark.parametrize(("sent", "status"), [(BODY, 200), (BODY + b" ", 403)])
def test_a_json_callback_is_checked_as_the_server_receives_it(sent: bytes, status: int) -> None:
    """The guide's own code, over HTTP: the address with its query string and the untouched body."""

    async def callback(request: Request) -> Response:
        valid = TwilioSignatureValidator(auth_token=TOKEN).is_valid(
            url=str(request.url),
            params={},
            signature=request.headers["X-Twilio-Signature"],
            body=await request.body(),
        )
        return Response(status_code=200 if valid else 403)

    url = f"https://example.test/hook?bodySHA256={hashlib.sha256(BODY).hexdigest()}&attempt=1"
    client = TestClient(Starlette(routes=[Route("/hook", callback, methods=["POST"])]), base_url="https://example.test")
    assert client.post(url, content=sent, headers={"X-Twilio-Signature": _sign(url)}).status_code == status
