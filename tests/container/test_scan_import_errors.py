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
"""A module that cannot be imported during the scan is named, instead of leaving its beans out without a word."""

from __future__ import annotations

import logging
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from pyfly.container.container import Container
from pyfly.container.scanner import ModuleScanError, scan_package
from pyfly.core import PyFlyApplication, pyfly_application

GOOD = """
from pyfly.container import service

@service
class Greeter: ...
"""


@pytest.fixture
def package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """A package with a healthy module, one that imports a name nobody has, and one that needs a missing package."""
    root = tmp_path / "scanned_app"
    root.mkdir()
    (root / "__init__.py").write_text("")
    (root / "healthy.py").write_text(GOOD)
    (root / "mistyped.py").write_text(f"from scanned_app.healthy import Greter\n{GOOD}")
    (root / "optional.py").write_text(f"import a_package_nobody_installed\n{GOOD}")
    monkeypatch.syspath_prepend(str(tmp_path))
    yield "scanned_app"
    for name in [name for name in sys.modules if name.split(".")[0] == "scanned_app"]:
        del sys.modules[name]


def test_the_modules_left_out_are_named_and_the_others_are_scanned(
    package: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        assert scan_package(package, Container()) == 1
    mistyped, optional = [record.getMessage() for record in caplog.records]
    assert "scanned_app.mistyped" in mistyped and "Greter" in mistyped
    assert "scanned_app.optional" in optional and "a_package_nobody_installed" in optional


def test_a_strict_scan_stops_at_the_first_one(package: str) -> None:
    with pytest.raises(ModuleScanError, match="scanned_app.mistyped") as failure:
        scan_package(package, Container(), strict=True)
    assert isinstance(failure.value.__cause__, ImportError)


@pytest.mark.parametrize("strict", [False, True])
def test_the_application_stops_on_one_when_its_configuration_says_so(
    package: str, tmp_path: Path, strict: bool
) -> None:
    @pyfly_application(name="scan", scan_packages=[package])
    class App: ...

    config = tmp_path / "pyfly.yaml"
    config.write_text(f"pyfly:\n  context:\n    fail-on-scan-error: {str(strict).lower()}\n")
    if strict:
        with pytest.raises(ModuleScanError):
            PyFlyApplication(App, config_path=config)
    else:
        assert PyFlyApplication(App, config_path=config).context
