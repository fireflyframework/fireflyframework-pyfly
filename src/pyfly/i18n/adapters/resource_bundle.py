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
"""Resource-bundle message source — loads messages from YAML/JSON files."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pyfly.i18n.locale import wider_locales


class ResourceBundleMessageSource:
    """Resolves messages from locale-specific YAML or JSON resource files.

    File naming convention::

        {base_path}/messages_{locale}.yaml   (preferred)
        {base_path}/messages_{locale}.json   (fallback)

    Nested keys are flattened with dots, so the YAML structure::

        greeting:
          hello: "Hello, {0}!"

    is accessed as ``get_message("greeting.hello", ("World",), "en")``.
    """

    def __init__(
        self,
        base_path: str = "i18n/",
        default_locale: str = "en",
    ) -> None:
        self._base_path = Path(base_path)
        self._default_locale = default_locale
        self._cache: dict[str, dict[str, str]] = {}
        self._files: dict[str, Path] | None = None

    # ------------------------------------------------------------------
    # Public API (MessageSource protocol)
    # ------------------------------------------------------------------

    def get_message(
        self,
        code: str,
        args: tuple[Any, ...] = (),
        locale: str = "en",
    ) -> str:
        """Resolve *code* for *locale*, substituting positional *args*.

        Looks in the wider locales when *code* is missing in the requested one
        (``ca-ES-valencia``, ``ca-ES``, ``ca``), then in the default locale and
        its wider ones.  Raises ``KeyError`` when none has it.
        """
        for candidate in (*wider_locales(locale), *wider_locales(self._default_locale)):
            template = self._load_bundle(candidate).get(code)
            if template is not None:
                return self._substitute(template, args)
        raise KeyError(f"No message found for code '{code}' in locale '{locale}'")

    def get_message_or_default(
        self,
        code: str,
        default: str,
        args: tuple[Any, ...] = (),
        locale: str = "en",
    ) -> str:
        """Resolve *code* for *locale*, returning *default* on miss."""
        try:
            return self.get_message(code, args, locale)
        except KeyError:
            return self._substitute(default, args)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _load_bundle(self, locale: str) -> dict[str, str]:
        """The messages of *locale* alone, loaded once; the case of the tag and ``_`` for ``-`` do not matter."""
        key = locale.replace("_", "-").lower()
        if key not in self._bundle_files():
            return {}  # not kept: a request may ask for any locale
        if key not in self._cache:
            path = self._bundle_files()[key]
            self._cache[key] = self._load_json(path) if path.suffix == ".json" else self._load_yaml(path)
        return self._cache[key]

    def _bundle_files(self) -> dict[str, Path]:
        """The file of each locale under the base path, found once: YAML before ``.yml`` before JSON."""
        if self._files is None:
            self._files = {
                path.stem.removeprefix("messages_").replace("_", "-").lower(): path
                for suffix in (".json", ".yml", ".yaml")  # the last one wins
                for path in sorted(self._base_path.glob(f"messages_*{suffix}"))
            }
        return self._files

    @staticmethod
    def _load_yaml(path: Path) -> dict[str, str]:
        import yaml  # type: ignore[import-untyped]

        with path.open(encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        return _flatten(data)

    @staticmethod
    def _load_json(path: Path) -> dict[str, str]:
        with path.open(encoding="utf-8") as fh:
            data = json.load(fh) or {}
        return _flatten(data)

    @staticmethod
    def _substitute(template: str, args: tuple[Any, ...]) -> str:
        """Substitute ``{0}``, ``{1}``, ... placeholders, honoring MessageFormat quoting.

        Mirrors the quote semantics of ``java.text.MessageFormat`` (audit #187):

        - ``''`` renders as a literal single quote.
        - Single-quoted text (``'...'``) is copied literally; placeholders inside
          are NOT substituted, so ``'{0}'`` renders as ``{0}``.
        - ``{n}`` and ``{n,type,style}`` reference ``args[n]``. The format
          type/style after the index is parsed but NOT locale-applied — only the
          positional argument is inserted (documented subset of MessageFormat).
        - An index with no corresponding argument is left as the literal
          placeholder, matching the previous lenient behavior.
        """
        out: list[str] = []
        i = 0
        n = len(template)
        in_quote = False
        while i < n:
            ch = template[i]
            if ch == "'":
                if i + 1 < n and template[i + 1] == "'":
                    out.append("'")  # '' -> literal single quote
                    i += 2
                    continue
                in_quote = not in_quote  # toggle a literal-text section
                i += 1
                continue
            if ch == "{" and not in_quote:
                close = template.find("}", i + 1)
                if close == -1:
                    out.append(ch)
                    i += 1
                    continue
                index_part = template[i + 1 : close].split(",", 1)[0].strip()
                if index_part.isdigit() and 0 <= int(index_part) < len(args):
                    out.append(str(args[int(index_part)]))
                else:
                    out.append(template[i : close + 1])  # leave unmatched placeholder literal
                i = close + 1
                continue
            out.append(ch)
            i += 1
        return "".join(out)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _flatten(data: dict[str, Any], prefix: str = "") -> dict[str, str]:
    """Flatten a nested dict into dot-separated keys with string values."""
    items: dict[str, str] = {}
    for key, value in data.items():
        full_key = f"{prefix}{key}" if not prefix else f"{prefix}.{key}"
        if isinstance(value, dict):
            items.update(_flatten(value, full_key))
        else:
            items[full_key] = str(value)
    return items
