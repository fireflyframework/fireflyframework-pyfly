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

"""Tests for prompt templates."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
import yaml
from packaging.requirements import Requirement

from pyfly.agentic import PromptError
from pyfly.agentic.prompts.template import Prompt, PromptTemplate


@pytest.fixture
def prompt():
    path = Path(__file__).parent / "assets" / "valid" / "valid.yaml.j2"
    with open(path) as f:
        return yaml.safe_load(f)


def test_new_prompt_template(prompt):
    template = PromptTemplate(**prompt)

    assert template.name == "TestTemplate"
    assert template.version == "1.0.0"
    assert template.description == "A test template"
    assert "You are a helpful assistant" in template.system_template
    assert "{{ query }}" in template.user_template
    assert template.required_variables == ["query"]
    assert template.metadata == {"category": "test"}


def test_prompt_template_render(prompt):
    template = PromptTemplate(**prompt)
    result = template.render(query="What is the weather?")

    assert isinstance(result, Prompt)
    assert result.system is not None
    assert result.user is not None
    assert "You are a helpful assistant" in result.system
    assert "What is the weather?" in result.user


def test_prompt_template_render_missing_variables(prompt):
    template = PromptTemplate(**prompt)

    with pytest.raises(PromptError, match="Template 'TestTemplate' is missing required variables: query"):
        template.render()


@pytest.mark.parametrize("part", ["system", "user"])
def test_a_template_cannot_reach_the_internals_of_its_values(part):
    source = "You are {{ role.__class__.__name__ }}."
    template = PromptTemplate("stored", source if part == "system" else "", source if part == "user" else "")
    with pytest.raises(PromptError, match="'stored'.*not allowed"):
        template.render(role="reviewer")


def test_ordinary_template_features_are_unchanged():
    source = (
        "{% macro item(x) %}- {{ x|upper }}{% endmacro %}"
        "{% set names = [] %}{% for t in tools.items() %}{{ names.append(t[0]) or '' }}{% endfor %}"
        "{{ names|join(', ') }} {{ item(role.strip()) }} {{ '%05.1f'|format(score) }} {{ person.name }}"
    )

    class Person:
        name = "Ada"

    rendered = PromptTemplate("features", source, "").render(
        tools={"search": 1, "read": 2}, role=" judge ", score=2.25, person=Person()
    )
    assert rendered.system == "search, read - JUDGE 002.2 Ada"


def test_no_extra_allows_a_jinja_whose_sandbox_has_known_escapes():
    pyproject = tomllib.loads((Path(__file__).parents[4] / "pyproject.toml").read_text(encoding="utf-8"))
    extras = pyproject["project"]["optional-dependencies"]
    declared = {name: Requirement(entry) for name, entries in extras.items() for entry in entries if "jinja2" in entry}
    assert "agentic" in declared
    assert [name for name, requirement in declared.items() if requirement.specifier.contains("3.1.5")] == []
