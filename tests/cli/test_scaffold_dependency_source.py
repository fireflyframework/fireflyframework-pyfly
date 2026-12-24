# Copyright 2026 Firefly Software Foundation
# SPDX-License-Identifier: Apache-2.0
"""A generated project takes pyfly from its release: the package of that name on PyPI is another project."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
from click.testing import CliRunner
from packaging.requirements import Requirement

from pyfly.cli.main import cli
from pyfly.cli.templates import native_release_wheel_url


def _pyfly_requirements(project: Path) -> list[Requirement]:
    manifest = tomllib.loads((project / "pyproject.toml").read_text())
    requirements = [Requirement(text) for text in manifest["project"]["dependencies"]]
    return [requirement for requirement in requirements if requirement.name == "pyfly"]


@pytest.mark.parametrize(
    ("archetype", "features", "extras"),
    [
        ("core", None, set()),
        ("core", "cache,web", {"cache", "web"}),
        ("library", None, set()),
        ("cli", None, {"shell"}),
        ("web-api", None, {"web"}),
        ("hexagonal", None, {"web"}),
        ("web", None, {"web", "templates"}),
        ("fastapi-api", None, {"fastapi"}),
    ],
)
def test_a_generated_project_names_the_release_once(
    tmp_path: Path, archetype: str, features: str | None, extras: set[str]
) -> None:
    arguments = ["new", "shop", "--archetype", archetype, "--directory", str(tmp_path)]
    result = CliRunner().invoke(cli, [*arguments, *(["--features", features] if features else [])])
    assert result.exit_code == 0, result.output
    (requirement,) = _pyfly_requirements(tmp_path / "shop")
    assert (requirement.url, requirement.extras) == (native_release_wheel_url(), extras)
    manifest = tomllib.loads((tmp_path / "shop" / "pyproject.toml").read_text())
    assert manifest["tool"]["hatch"]["metadata"]["allow-direct-references"] is True


def _existing(tmp_path: Path, dependency: str, sources: str = "") -> Path:
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "app"\nversion = "1"\ndependencies = ["{dependency}"]\n{sources}'
    )
    return tmp_path


def test_adding_a_feature_warns_of_a_dependency_that_would_come_from_pypi(tmp_path: Path) -> None:
    result = CliRunner().invoke(cli, ["add", "cache"], obj={"cwd": _existing(tmp_path, "pyfly[web]")})
    assert result.exit_code == 0, result.output
    assert native_release_wheel_url() in result.output.replace("\n", "")
    assert "PyPI" in result.output


@pytest.mark.parametrize(
    ("dependency", "sources"),
    [
        (f"pyfly[web] @ {native_release_wheel_url()}", ""),
        ("pyfly[web]", '[tool.uv.sources]\npyfly = { path = "../pyfly" }\n'),
    ],
)
def test_adding_a_feature_does_not_warn_when_the_source_is_named(tmp_path: Path, dependency: str, sources: str) -> None:
    result = CliRunner().invoke(cli, ["add", "cache"], obj={"cwd": _existing(tmp_path, dependency, sources)})
    assert result.exit_code == 0, result.output
    assert "PyPI" not in result.output
