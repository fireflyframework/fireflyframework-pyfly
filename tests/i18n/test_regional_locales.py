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
"""Regional and variant locales: which one a request gets, and where a missing message is looked for."""

from __future__ import annotations

from pathlib import Path

import pytest
from starlette.requests import Request

from pyfly.context import ApplicationContext
from pyfly.core import Config
from pyfly.i18n import AcceptHeaderLocaleResolver
from pyfly.i18n.adapters.resource_bundle import ResourceBundleMessageSource
from pyfly.i18n.auto_configuration import I18nAutoConfiguration

SUPPORTED = ["es-ES", "ca-ES", "ca-ES-valencia", "en"]


def _resolve(resolver: AcceptHeaderLocaleResolver, header: str) -> str:
    return resolver.resolve_locale(Request({"type": "http", "headers": [(b"accept-language", header.encode())]}))


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("ca-ES-valencia", "ca-ES-valencia"),
        ("CA-es-VALENCIA", "ca-ES-valencia"),
        ("ca-ES-valencia-x-private", "ca-ES-valencia"),
        ("ca-ES", "ca-ES"),
        ("ca", "ca-ES"),
        ("es-MX", "es-ES"),
        ("en-GB", "en"),
        ("de-DE,ca;q=0.5,es;q=0.9", "es-ES"),
        ("de-DE", "es-ES"),
        ("*", "es-ES"),
        ("en;q=0", "es-ES"),
        ("", "es-ES"),
    ],
)
def test_a_request_gets_the_closest_supported_locale(header: str, expected: str) -> None:
    assert _resolve(AcceptHeaderLocaleResolver("es-ES", supported=SUPPORTED), header) == expected


def test_with_no_supported_list_the_language_alone_is_kept() -> None:
    resolver = AcceptHeaderLocaleResolver("en")
    assert _resolve(resolver, "ca-ES-valencia") == "ca"
    assert _resolve(resolver, "*") == "en"


@pytest.fixture
def source(tmp_path: Path) -> ResourceBundleMessageSource:
    (tmp_path / "messages_es.json").write_text('{"hello": "Hola", "bye": "Adiós", "total": "Total"}')
    (tmp_path / "messages_ca.json").write_text('{"hello": "Bon dia", "bye": "Adéu"}')
    (tmp_path / "messages_ca-ES-valencia.json").write_text('{"hello": "Bon dia, xiquets"}')
    return ResourceBundleMessageSource(base_path=str(tmp_path), default_locale="es-ES")


@pytest.mark.parametrize(
    ("code", "locale", "expected"),
    [
        ("hello", "ca-ES-valencia", "Bon dia, xiquets"),
        ("hello", "ca-es-VALENCIA", "Bon dia, xiquets"),
        ("hello", "ca_ES_valencia", "Bon dia, xiquets"),
        ("bye", "ca-ES-valencia", "Adéu"),
        ("bye", "ca-ES", "Adéu"),
        ("total", "ca-ES-valencia", "Total"),
        ("hello", "fr-FR", "Hola"),
    ],
)
def test_a_message_is_looked_for_in_the_wider_locales_before_the_default(
    source: ResourceBundleMessageSource, code: str, locale: str, expected: str
) -> None:
    assert source.get_message(code, (), locale) == expected


def test_a_code_no_locale_has_is_an_error(source: ResourceBundleMessageSource) -> None:
    with pytest.raises(KeyError, match="unknown.code"):
        source.get_message("unknown.code", (), "ca-ES-valencia")


async def test_the_supported_locales_come_from_the_configuration() -> None:
    i18n = {"enabled": True, "default-locale": "es-ES", "supported-locales": SUPPORTED}
    context = ApplicationContext(Config({"pyfly": {"i18n": i18n}}), auto_configurations=[I18nAutoConfiguration])
    await context.start()
    try:
        assert _resolve(context.get_bean(AcceptHeaderLocaleResolver), "ca-ES-valencia") == "ca-ES-valencia"
    finally:
        await context.stop()
