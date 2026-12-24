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
"""Locale resolution — protocol and built-in resolvers."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable


def wider_locales(locale: str) -> list[str]:
    """*locale* and the wider ones it belongs to, narrowest first: ``ca-ES-valencia``, ``ca-ES``, ``ca``."""
    subtags = [subtag for subtag in locale.replace("_", "-").split("-") if subtag]
    return ["-".join(subtags[:length]) for length in range(len(subtags), 0, -1)]


@runtime_checkable
class LocaleResolver(Protocol):
    """Port for determining the locale from an incoming request."""

    def resolve_locale(self, request: Any) -> str: ...


class AcceptHeaderLocaleResolver:
    """Parses the ``Accept-Language`` header and returns the best match.

    The resolver picks the language tag with the highest quality value.
    When no header is present or parsing fails it falls back to
    *default_locale*.

    Without *supported* the result is the tag's language alone (``ca-ES-valencia`` gives ``ca``). With the locales
    the application *supports* it is one of them, as written there, or *default_locale*: each tag of the header, in
    order of quality, takes the supported locale it names, or else the closest wider one, or else the first one of
    the same language.
    """

    def __init__(self, default_locale: str = "en", *, supported: Sequence[str] = ()) -> None:
        self._default = default_locale
        self._supported = tuple(supported)

    def resolve_locale(self, request: Any) -> str:
        header: str = getattr(request, "accept_language", "") or ""
        if not header:
            headers = getattr(request, "headers", None)
            if headers is not None:
                header = headers.get("accept-language", "")

        if not header:
            return self._default

        if not self._supported:
            return _parse_accept_language(header, self._default)
        return next((match for tag in _by_quality(header) if (match := self._closest(tag))), self._default)

    def _closest(self, tag: str) -> str | None:
        """The supported locale for *tag* (see the class documentation)."""
        by_tag = {locale.replace("_", "-").lower(): locale for locale in self._supported}
        for wider in wider_locales(tag):
            if wider.lower() in by_tag:
                return by_tag[wider.lower()]
        language = tag.split("-")[0].lower()
        return next((locale for key, locale in by_tag.items() if key.split("-")[0] == language), None)


class FixedLocaleResolver:
    """Always returns a pre-configured locale, ignoring the request."""

    def __init__(self, locale: str = "en") -> None:
        self._locale = locale

    def resolve_locale(self, request: Any) -> str:  # noqa: ARG002
        return self._locale


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _by_quality(header: str) -> list[str]:
    """The language tags of an ``Accept-Language`` header, best first; those with ``q=0`` are refused ones."""
    tags: list[tuple[float, str]] = []
    for part in header.split(","):
        tag, *parameters = (piece.strip() for piece in part.split(";"))
        quality = 1.0
        for parameter in parameters:
            name, _, value = parameter.partition("=")
            if name.strip().lower() == "q":
                try:
                    quality = float(value.strip())
                except ValueError:
                    quality = 0.0
        if tag and tag != "*" and quality > 0:
            tags.append((quality, tag))
    return [tag for _quality, tag in sorted(tags, key=lambda item: -item[0])]


def _parse_accept_language(header: str, default: str) -> str:
    """The language alone of the best tag of *header*, in lowercase (``en-US,en;q=0.9,fr;q=0.8`` gives ``en``)."""
    best = next(iter(_by_quality(header)), None)
    return default if best is None else best.split("-")[0].lower()
