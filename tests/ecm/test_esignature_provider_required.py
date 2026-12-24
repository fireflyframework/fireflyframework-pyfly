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
"""An application signs through the provider it named, or not at all: nothing is marked as signed by default."""

from __future__ import annotations

from typing import Any

import pytest

from pyfly.container.exceptions import BeanCreationException, NoSuchBeanError
from pyfly.container.stereotypes import service
from pyfly.context import ApplicationContext
from pyfly.core import Config
from pyfly.ecm.adapters.noop_esignature import NoOpESignatureAdapter
from pyfly.ecm.ports import ESignatureAdapter
from pyfly.ecm.services import DocumentService, ESignatureService

KEY = "pyfly.ecm.esignature.provider"


@service
class Contracts:
    def __init__(self, signatures: ESignatureService) -> None:
        self.signatures = signatures


@service
class Archive:
    def __init__(self, documents: DocumentService) -> None:
        self.documents = documents


def _context(*beans: type, **esignature: Any) -> ApplicationContext:
    context = ApplicationContext(Config({"pyfly": {"ecm": {"enabled": "true", "esignature": esignature}}}))
    for bean in beans:
        context.register_bean(bean)
    return context


async def test_an_application_that_signs_without_naming_a_provider_does_not_start() -> None:
    with pytest.raises(NoSuchBeanError) as refused:
        await _context(Contracts).start()
    message = str(refused.value)
    assert "Contracts" in message and KEY in message and "noop" in message


async def test_an_application_that_only_stores_documents_starts() -> None:
    context = _context(Archive)
    await context.start()
    try:
        assert context.get_bean(Archive).documents
        with pytest.raises(NoSuchBeanError, match=KEY):
            context.get_bean(ESignatureService)
    finally:
        await context.stop()


async def test_the_stand_in_is_given_to_who_names_it() -> None:
    context = _context(Contracts, provider="noop")
    await context.start()
    try:
        assert isinstance(context.get_bean(Contracts).signatures._adapter, NoOpESignatureAdapter)  # noqa: SLF001
    finally:
        await context.stop()


async def test_an_adapter_of_the_application_needs_no_name() -> None:
    adapter = NoOpESignatureAdapter()
    context = _context(Contracts)
    context.container.register_instance(ESignatureAdapter, adapter, name="ours")
    await context.start()
    try:
        assert context.get_bean(Contracts).signatures._adapter is adapter  # noqa: SLF001
    finally:
        await context.stop()


async def test_a_blank_provider_is_not_a_choice() -> None:
    with pytest.raises(BeanCreationException, match=KEY):
        await _context(Archive, provider="").start()
