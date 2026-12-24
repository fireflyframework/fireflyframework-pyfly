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
"""Tests for saga execution orchestrator — layer-based parallel execution."""

from __future__ import annotations

import asyncio
import random
import time
from typing import Any
from unittest.mock import AsyncMock

import pytest

from pyfly.transactional.core.exceptions import OrchestrationError
from pyfly.transactional.saga.core.context import SagaContext
from pyfly.transactional.saga.engine.execution_orchestrator import (
    SagaExecutionOrchestrator,
)
from pyfly.transactional.saga.engine.step_invoker import StepInvoker
from pyfly.transactional.saga.registry.saga_definition import SagaDefinition
from pyfly.transactional.saga.registry.step_definition import StepDefinition
from pyfly.transactional.shared.ports.outbound import TransactionalEventsPort
from pyfly.transactional.shared.types import StepStatus

# ── Helpers ──────────────────────────────────────────────────


class _FakeBean:
    """Dummy saga bean used as ``self`` receiver."""


def _make_step_def(
    step_id: str,
    depends_on: list[str] | None = None,
    retry: int = 1,
    backoff_ms: int = 0,
    timeout_ms: int = 0,
    jitter: bool = False,
    jitter_factor: float = 0.0,
) -> StepDefinition:
    """Create a minimal StepDefinition for tests."""

    async def _noop(self: Any, context: SagaContext) -> str:
        return f"result-{step_id}"

    return StepDefinition(
        id=step_id,
        step_method=_noop,
        depends_on=depends_on or [],
        retry=retry,
        backoff_ms=backoff_ms,
        timeout_ms=timeout_ms,
        jitter=jitter,
        jitter_factor=jitter_factor,
    )


def _make_saga(
    steps: dict[str, StepDefinition],
    *,
    layer_concurrency: int = 0,
    name: str = "test-saga",
) -> SagaDefinition:
    return SagaDefinition(
        name=name,
        bean=_FakeBean(),
        layer_concurrency=layer_concurrency,
        steps=steps,
    )


def _make_events() -> AsyncMock:
    """Return a fully-mocked TransactionalEventsPort."""
    mock = AsyncMock(spec=TransactionalEventsPort)
    return mock


def _make_invoker_from_fn(fn: Any) -> AsyncMock:
    """Return a mock StepInvoker whose invoke_step calls *fn*."""
    mock = AsyncMock(spec=StepInvoker)
    mock.invoke_step = fn
    return mock


@pytest.fixture
def events() -> AsyncMock:
    return _make_events()


@pytest.fixture
def ctx() -> SagaContext:
    return SagaContext(saga_name="test-saga")


# ── Linear saga (A -> B -> C) ───────────────────────────────


class TestLinearSaga:
    @pytest.mark.anyio
    async def test_linear_executes_in_order(self, ctx: SagaContext, events: AsyncMock) -> None:
        """Steps in a linear chain A->B->C execute sequentially, all succeed."""
        execution_order: list[str] = []

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            execution_order.append(step_def.id)
            return f"result-{step_def.id}"

        invoker = _make_invoker_from_fn(invoke)

        steps = {
            "A": _make_step_def("A"),
            "B": _make_step_def("B", depends_on=["A"]),
            "C": _make_step_def("C", depends_on=["B"]),
        }
        saga = _make_saga(steps)

        orchestrator = SagaExecutionOrchestrator(invoker, events)
        completed = await orchestrator.execute(saga, ctx)

        assert execution_order == ["A", "B", "C"]
        assert completed == ["A", "B", "C"]
        assert ctx.step_statuses["A"] == StepStatus.DONE
        assert ctx.step_statuses["B"] == StepStatus.DONE
        assert ctx.step_statuses["C"] == StepStatus.DONE


# ── Parallel steps ───────────────────────────────────────────


class TestParallelSteps:
    @pytest.mark.anyio
    async def test_independent_steps_run_in_same_layer(self, ctx: SagaContext, events: AsyncMock) -> None:
        """A and B with no dependencies execute in the same layer (concurrently)."""
        concurrency_tracker: list[int] = []
        active_count = 0

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            nonlocal active_count
            active_count += 1
            concurrency_tracker.append(active_count)
            await asyncio.sleep(0.05)
            active_count -= 1
            return f"result-{step_def.id}"

        invoker = _make_invoker_from_fn(invoke)

        steps = {
            "A": _make_step_def("A"),
            "B": _make_step_def("B"),
            "C": _make_step_def("C", depends_on=["A", "B"]),
        }
        saga = _make_saga(steps)

        orchestrator = SagaExecutionOrchestrator(invoker, events)
        completed = await orchestrator.execute(saga, ctx)

        # Both A and B should have been active concurrently
        assert max(concurrency_tracker) >= 2
        # C comes after both A and B
        assert "C" in completed
        assert completed.index("C") > completed.index("A")
        assert completed.index("C") > completed.index("B")


# ── Layer concurrency ────────────────────────────────────────


class TestLayerConcurrency:
    @pytest.mark.anyio
    async def test_semaphore_limits_concurrent_steps(self, ctx: SagaContext, events: AsyncMock) -> None:
        """layer_concurrency=1 ensures only one step runs at a time even in same layer."""
        max_observed = 0
        active_count = 0

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            nonlocal active_count, max_observed
            active_count += 1
            if active_count > max_observed:
                max_observed = active_count
            await asyncio.sleep(0.05)
            active_count -= 1
            return f"result-{step_def.id}"

        invoker = _make_invoker_from_fn(invoke)

        steps = {
            "A": _make_step_def("A"),
            "B": _make_step_def("B"),
            "C": _make_step_def("C"),
        }
        saga = _make_saga(steps, layer_concurrency=1)

        orchestrator = SagaExecutionOrchestrator(invoker, events)
        completed = await orchestrator.execute(saga, ctx)

        assert max_observed == 1
        assert len(completed) == 3


# ── Retry on failure ─────────────────────────────────────────


class TestRetry:
    @pytest.mark.anyio
    async def test_succeeds_on_second_attempt(self, ctx: SagaContext, events: AsyncMock) -> None:
        """A step that fails once then succeeds on retry 2 completes successfully."""
        attempt_counter: dict[str, int] = {}

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            attempt_counter.setdefault(step_def.id, 0)
            attempt_counter[step_def.id] += 1
            if step_def.id == "A" and attempt_counter[step_def.id] < 2:
                raise RuntimeError("transient failure")
            return f"result-{step_def.id}"

        invoker = _make_invoker_from_fn(invoke)

        steps = {
            "A": _make_step_def("A", retry=3, backoff_ms=10),
        }
        saga = _make_saga(steps)

        orchestrator = SagaExecutionOrchestrator(invoker, events)
        completed = await orchestrator.execute(saga, ctx)

        assert completed == ["A"]
        assert ctx.step_statuses["A"] == StepStatus.DONE
        assert ctx.step_attempts["A"] == 2


# ── Timeout per step ─────────────────────────────────────────


class TestTimeout:
    @pytest.mark.anyio
    async def test_timeout_raises_on_slow_step(self, ctx: SagaContext, events: AsyncMock) -> None:
        """A step that exceeds its timeout_ms triggers a TimeoutError."""

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            await asyncio.sleep(5)  # much longer than timeout
            return "never-reached"

        invoker = _make_invoker_from_fn(invoke)

        steps = {
            "A": _make_step_def("A", timeout_ms=50, retry=1),
        }
        saga = _make_saga(steps)

        orchestrator = SagaExecutionOrchestrator(invoker, events)

        with pytest.raises(asyncio.TimeoutError):
            await orchestrator.execute(saga, ctx)

        assert ctx.step_statuses["A"] == StepStatus.FAILED


# ── Backoff delay ─────────────────────────────────────────────


class TestBackoff:
    @pytest.mark.anyio
    async def test_backoff_introduces_delay_between_retries(self, ctx: SagaContext, events: AsyncMock) -> None:
        """Retry with backoff_ms=100 introduces a measurable delay."""
        timestamps: list[float] = []

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            timestamps.append(time.monotonic())
            if len(timestamps) < 2:
                raise RuntimeError("transient failure")
            return "ok"

        invoker = _make_invoker_from_fn(invoke)

        steps = {
            "A": _make_step_def("A", retry=3, backoff_ms=100),
        }
        saga = _make_saga(steps)

        orchestrator = SagaExecutionOrchestrator(invoker, events)
        await orchestrator.execute(saga, ctx)

        assert len(timestamps) == 2
        gap_ms = (timestamps[1] - timestamps[0]) * 1000
        # Should be at least 80ms (allow some scheduling variance)
        assert gap_ms >= 80


# ── Failure stops remaining layers ────────────────────────────


class TestFailureStopsLayers:
    @pytest.mark.anyio
    async def test_failure_returns_completed_ids(self, ctx: SagaContext, events: AsyncMock) -> None:
        """When B fails, C never executes; completed list contains only A."""

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            if step_def.id == "B":
                raise RuntimeError("B failed permanently")
            return f"result-{step_def.id}"

        invoker = _make_invoker_from_fn(invoke)

        steps = {
            "A": _make_step_def("A"),
            "B": _make_step_def("B", depends_on=["A"]),
            "C": _make_step_def("C", depends_on=["B"]),
        }
        saga = _make_saga(steps)

        orchestrator = SagaExecutionOrchestrator(invoker, events)

        with pytest.raises(RuntimeError, match="B failed permanently"):
            await orchestrator.execute(saga, ctx)

        assert ctx.step_statuses["A"] == StepStatus.DONE
        assert ctx.step_statuses["B"] == StepStatus.FAILED
        assert "C" not in ctx.step_statuses

    @pytest.mark.anyio
    async def test_failure_in_parallel_layer_awaits_running_siblings(self, ctx: SagaContext, events: AsyncMock) -> None:
        """A sibling already running when a step fails is awaited to its end, never cancelled mid-commit."""
        b_running = asyncio.Event()

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            if step_def.id == "A":
                await b_running.wait()
                raise RuntimeError("A failed")
            b_running.set()
            await asyncio.sleep(0.05)  # still running when A fails
            return f"result-{step_def.id}"

        invoker = _make_invoker_from_fn(invoke)
        saga = _make_saga({"A": _make_step_def("A"), "B": _make_step_def("B")})
        orchestrator = SagaExecutionOrchestrator(invoker, events)

        with pytest.raises(RuntimeError, match="A failed"):
            await orchestrator.execute(saga, ctx)

        assert ctx.step_statuses["A"] == StepStatus.FAILED
        assert ctx.step_statuses["B"] == StepStatus.DONE  # settled before the failure was raised
        assert ctx.committed_steps == ["B"]  # the engine compensates it

    @pytest.mark.anyio
    async def test_failure_in_parallel_layer_never_starts_waiting_siblings(
        self, ctx: SagaContext, events: AsyncMock
    ) -> None:
        """A sibling still waiting for the layer's concurrency limit when a step fails never starts."""
        started: list[str] = []

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            started.append(step_def.id)
            raise RuntimeError(f"{step_def.id} failed")

        invoker = _make_invoker_from_fn(invoke)
        saga = _make_saga({"A": _make_step_def("A"), "B": _make_step_def("B")}, layer_concurrency=1)
        orchestrator = SagaExecutionOrchestrator(invoker, events)

        with pytest.raises(RuntimeError, match="A failed"):
            await orchestrator.execute(saga, ctx)

        assert started == ["A"]
        assert "B" not in ctx.step_statuses

    @pytest.mark.anyio
    async def test_a_running_sibling_starts_no_new_attempt_once_a_step_failed(
        self, ctx: SagaContext, events: AsyncMock
    ) -> None:
        attempts: list[str] = []
        b_failed_once = asyncio.Event()

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            attempts.append(step_def.id)
            if step_def.id == "A":
                await b_failed_once.wait()
                raise RuntimeError("A failed")
            b_failed_once.set()
            await asyncio.sleep(0)  # A fails while B's first attempt is ending
            raise RuntimeError("B failed")

        invoker = _make_invoker_from_fn(invoke)
        saga = _make_saga({"A": _make_step_def("A"), "B": _make_step_def("B", retry=3, backoff_ms=20)})
        orchestrator = SagaExecutionOrchestrator(invoker, events)

        with pytest.raises(RuntimeError, match="A failed"):
            await orchestrator.execute(saga, ctx)

        assert attempts.count("B") == 1
        assert ctx.step_statuses["B"] == StepStatus.FAILED

    @pytest.mark.anyio
    async def test_a_sibling_failing_during_a_steps_backoff_ends_it_without_a_new_attempt(
        self, ctx: SagaContext, events: AsyncMock
    ) -> None:
        """A step sleeping in its retry backoff when a sibling fails starts no new attempt (it could commit after
        the saga is known to be failing), and its backoff ends at once."""
        attempts: list[str] = []
        b_backing_off = asyncio.Event()

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            attempts.append(step_def.id)
            if step_def.id == "A":
                await b_backing_off.wait()
                await asyncio.sleep(0.01)  # B is sleeping in its backoff now
                raise RuntimeError("A failed")
            b_backing_off.set()
            raise RuntimeError("B failed")

        invoker = _make_invoker_from_fn(invoke)
        saga = _make_saga({"A": _make_step_def("A"), "B": _make_step_def("B", retry=3, backoff_ms=30_000)})
        orchestrator = SagaExecutionOrchestrator(invoker, events)

        with pytest.raises(RuntimeError, match="A failed"):
            await asyncio.wait_for(orchestrator.execute(saga, ctx), 5)  # not the 30 s backoff

        assert attempts.count("B") == 1
        assert ctx.step_statuses["B"] == StepStatus.FAILED
        assert ctx.step_attempts["B"] == 1
        failed = {call.args[2]: call.args[3] for call in events.on_step_failed.await_args_list}
        assert str(failed["B"]) == "B failed"  # reported with its last failure
        assert ctx.committed_steps == []

    @pytest.mark.anyio
    async def test_a_step_that_ends_cancelled_on_its_own_fails_and_its_dependents_never_run(
        self, ctx: SagaContext, events: AsyncMock
    ) -> None:
        """A step whose body ends in a ``CancelledError`` nobody requested (it awaited a reply future a client
        library cancelled) failed; it is not a success, and not a cancellation of the saga."""
        ran: list[str] = []

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            ran.append(step_def.id)
            if step_def.id == "reserve":
                reply = asyncio.get_running_loop().create_future()
                asyncio.get_running_loop().call_soon(reply.cancel)
                await reply
            return f"result-{step_def.id}"

        invoker = _make_invoker_from_fn(invoke)
        saga = _make_saga(
            {"reserve": _make_step_def("reserve"), "charge": _make_step_def("charge", depends_on=["reserve"])}
        )
        orchestrator = SagaExecutionOrchestrator(invoker, events)

        with pytest.raises(OrchestrationError, match="'reserve' ended cancelled") as raised:
            await orchestrator.execute(saga, ctx)

        assert isinstance(raised.value.__cause__, asyncio.CancelledError)
        assert ran == ["reserve"]
        assert ctx.step_statuses == {"reserve": StepStatus.FAILED}
        assert ctx.committed_steps == []
        events.on_step_failed.assert_awaited_once()

    @pytest.mark.anyio
    async def test_a_step_that_ended_cancelled_on_its_own_is_retried_like_any_failure(
        self, ctx: SagaContext, events: AsyncMock
    ) -> None:
        attempts: list[str] = []

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            attempts.append(step_def.id)
            if len(attempts) == 1:
                reply = asyncio.get_running_loop().create_future()
                reply.cancel()
                await reply
            return "reserved"

        invoker = _make_invoker_from_fn(invoke)
        orchestrator = SagaExecutionOrchestrator(invoker, events)

        await orchestrator.execute(_make_saga({"reserve": _make_step_def("reserve", retry=2)}), ctx)

        assert attempts == ["reserve", "reserve"]
        assert ctx.step_statuses["reserve"] == StepStatus.DONE

    @pytest.mark.anyio
    async def test_a_sibling_that_ends_cancelled_on_its_own_fails_the_layer_once_the_others_settled(
        self, ctx: SagaContext, events: AsyncMock
    ) -> None:
        reserve_running = asyncio.Event()

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            if step_def.id == "notify":
                await reserve_running.wait()
                reply = asyncio.get_running_loop().create_future()
                reply.cancel()
                await reply
            reserve_running.set()
            await asyncio.sleep(0.05)  # still running when its sibling fails
            return f"result-{step_def.id}"

        invoker = _make_invoker_from_fn(invoke)
        saga = _make_saga({"reserve": _make_step_def("reserve"), "notify": _make_step_def("notify")})
        orchestrator = SagaExecutionOrchestrator(invoker, events)

        with pytest.raises(OrchestrationError, match="'notify' ended cancelled"):
            await orchestrator.execute(saga, ctx)

        assert ctx.step_statuses == {"reserve": StepStatus.DONE, "notify": StepStatus.FAILED}
        assert ctx.committed_steps == ["reserve"]  # the engine compensates it

    @pytest.mark.anyio
    async def test_an_events_port_call_ending_cancelled_on_its_own_fails_the_layer(
        self, ctx: SagaContext, events: AsyncMock
    ) -> None:
        events.on_step_success.side_effect = asyncio.CancelledError()  # nobody cancelled the step's task

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            return f"result-{step_def.id}"

        invoker = _make_invoker_from_fn(invoke)
        saga = _make_saga({"A": _make_step_def("A"), "B": _make_step_def("B", depends_on=["A"])})
        orchestrator = SagaExecutionOrchestrator(invoker, events)

        with pytest.raises(OrchestrationError, match="'A' ended cancelled"):
            await orchestrator.execute(saga, ctx)

        assert ctx.step_statuses == {"A": StepStatus.DONE}  # it completed: the engine compensates it
        assert ctx.committed_steps == ["A"]

    @pytest.mark.anyio
    async def test_a_step_that_cancels_its_own_task_fails_the_layer(self, ctx: SagaContext, events: AsyncMock) -> None:
        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            if step_def.id == "A":
                task = asyncio.current_task()
                assert task is not None
                task.cancel()
                await asyncio.sleep(0)
            return f"result-{step_def.id}"

        invoker = _make_invoker_from_fn(invoke)
        saga = _make_saga({"A": _make_step_def("A"), "B": _make_step_def("B", depends_on=["A"])})
        orchestrator = SagaExecutionOrchestrator(invoker, events)

        with pytest.raises(OrchestrationError, match="'A' was cancelled although the saga was not"):
            await orchestrator.execute(saga, ctx)

        assert ctx.step_statuses == {"A": StepStatus.FAILED}

    @pytest.mark.anyio
    async def test_cancelling_the_saga_cancels_and_awaits_every_step_task(self, ctx: SagaContext) -> None:
        running = asyncio.Event()
        ended: list[str] = []

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            running.set()
            try:
                await asyncio.sleep(30)
            finally:
                ended.append(step_def.id)
            return "never"

        invoker = _make_invoker_from_fn(invoke)
        saga = _make_saga({"A": _make_step_def("A"), "B": _make_step_def("B")})
        orchestrator = SagaExecutionOrchestrator(invoker)

        task = asyncio.create_task(orchestrator.execute(saga, ctx))
        await running.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        assert sorted(ended) == ["A", "B"]  # both step tasks ended before the cancellation propagated
        assert [t for t in asyncio.all_tasks() if t.get_name().startswith("saga-step-") and not t.done()] == []
        assert ctx.step_statuses == {"A": StepStatus.FAILED, "B": StepStatus.FAILED}
        assert ctx.committed_steps == []

    @pytest.mark.anyio
    async def test_steps_run_with_the_transaction_state_cleared(self, ctx: SagaContext) -> None:
        from pyfly.data.transaction.context import COMMIT_TRACKERS, current_state

        seen: list[object] = []

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            seen.append(current_state().units)
            seen.append(len(COMMIT_TRACKERS.get()))  # only the step's own attempt tracker
            return "ok"

        invoker = _make_invoker_from_fn(invoke)
        orchestrator = SagaExecutionOrchestrator(invoker)
        await orchestrator.execute(_make_saga({"A": _make_step_def("A")}), ctx)

        assert seen == [(), 1]


# ── Events emitted ────────────────────────────────────────────


class TestEventsEmitted:
    @pytest.mark.anyio
    async def test_success_event_emitted(self, ctx: SagaContext, events: AsyncMock) -> None:
        """on_step_success is called for each successfully completed step."""

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            return f"result-{step_def.id}"

        invoker = _make_invoker_from_fn(invoke)

        steps = {"A": _make_step_def("A")}
        saga = _make_saga(steps)

        orchestrator = SagaExecutionOrchestrator(invoker, events)
        await orchestrator.execute(saga, ctx)

        events.on_step_success.assert_awaited_once()
        call_args = events.on_step_success.call_args
        assert call_args[0][0] == "test-saga"  # saga name
        assert call_args[0][2] == "A"  # step_id
        assert call_args[0][3] == 1  # attempts

    @pytest.mark.anyio
    async def test_failure_event_emitted(self, ctx: SagaContext, events: AsyncMock) -> None:
        """on_step_failed is called when a step fails after exhausting retries."""

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            raise RuntimeError("permanent failure")

        invoker = _make_invoker_from_fn(invoke)

        steps = {"A": _make_step_def("A", retry=1)}
        saga = _make_saga(steps)

        orchestrator = SagaExecutionOrchestrator(invoker, events)

        with pytest.raises(RuntimeError, match="permanent failure"):
            await orchestrator.execute(saga, ctx)

        events.on_step_failed.assert_awaited_once()
        call_args = events.on_step_failed.call_args
        assert call_args[0][0] == "test-saga"  # saga name
        assert call_args[0][2] == "A"  # step_id
        assert isinstance(call_args[0][3], RuntimeError)  # error
        assert call_args[0][4] == 1  # attempts


# ── No events port ────────────────────────────────────────────


class TestNoEventsPort:
    @pytest.mark.anyio
    async def test_works_without_events_port(self, ctx: SagaContext) -> None:
        """Orchestrator works when events_port is None."""

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            return f"result-{step_def.id}"

        invoker = _make_invoker_from_fn(invoke)

        steps = {"A": _make_step_def("A")}
        saga = _make_saga(steps)

        orchestrator = SagaExecutionOrchestrator(invoker, events_port=None)
        completed = await orchestrator.execute(saga, ctx)

        assert completed == ["A"]


# ── Context populated correctly ───────────────────────────────


class TestContextPopulation:
    @pytest.mark.anyio
    async def test_context_fully_populated(self, ctx: SagaContext, events: AsyncMock) -> None:
        """After execution, context has statuses, results, attempts, and latencies."""

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            return f"result-{step_def.id}"

        invoker = _make_invoker_from_fn(invoke)

        steps = {
            "A": _make_step_def("A"),
            "B": _make_step_def("B", depends_on=["A"]),
        }
        saga = _make_saga(steps)

        orchestrator = SagaExecutionOrchestrator(invoker, events)
        _completed = await orchestrator.execute(saga, ctx)

        # Statuses
        assert ctx.step_statuses["A"] == StepStatus.DONE
        assert ctx.step_statuses["B"] == StepStatus.DONE

        # Results
        assert ctx.step_results["A"] == "result-A"
        assert ctx.step_results["B"] == "result-B"

        # Attempts
        assert ctx.step_attempts["A"] == 1
        assert ctx.step_attempts["B"] == 1

        # Latencies
        assert ctx.step_latencies_ms["A"] >= 0
        assert ctx.step_latencies_ms["B"] >= 0

        # Topology layers stored
        assert len(ctx.topology_layers) == 2
        assert ctx.topology_layers[0] == ["A"]
        assert ctx.topology_layers[1] == ["B"]

    @pytest.mark.anyio
    async def test_step_input_forwarded(self, ctx: SagaContext, events: AsyncMock) -> None:
        """step_input is forwarded to the StepInvoker."""
        received_inputs: list[Any] = []

        async def invoke(
            step_def: StepDefinition,
            bean: Any,
            context: SagaContext,
            step_input: Any = None,
        ) -> str:
            received_inputs.append(step_input)
            return "ok"

        invoker = _make_invoker_from_fn(invoke)

        steps = {"A": _make_step_def("A")}
        saga = _make_saga(steps)

        orchestrator = SagaExecutionOrchestrator(invoker, events)
        await orchestrator.execute(saga, ctx, step_input={"order": 42})

        assert received_inputs == [{"order": 42}]


# ── Exponential backoff ───────────────────────────────────────


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The delays that the orchestrator asks for between attempts, in seconds; none of them is waited for.

    ``TestBackoff`` proves that a delay is really waited. Here only its length matters, and a clock would measure how
    busy the machine is.
    """
    asked: list[float] = []
    real_timeout = asyncio.timeout

    def end_at_once(delay: float) -> asyncio.Timeout:
        asked.append(delay)
        return real_timeout(0)

    monkeypatch.setattr("pyfly.transactional.saga.engine.execution_orchestrator.asyncio.timeout", end_at_once)
    return asked


def _fails_until(attempt: int) -> StepInvoker:
    """An invoker whose step fails until its *attempt*-th call."""
    calls: list[str] = []

    async def invoke(step_def: StepDefinition, bean: Any, context: SagaContext, step_input: Any = None) -> str:
        calls.append(step_def.id)
        if len(calls) < attempt:
            raise RuntimeError("transient")
        return "ok"

    return _make_invoker_from_fn(invoke)


class TestExponentialBackoff:
    @pytest.mark.anyio
    async def test_exponential_backoff_doubles(self, ctx: SagaContext, events: AsyncMock, waits: list[float]) -> None:
        """Backoff delay doubles on each retry (exponential)."""
        saga = _make_saga({"A": _make_step_def("A", retry=4, backoff_ms=50)})

        await SagaExecutionOrchestrator(_fails_until(4), events).execute(saga, ctx)

        assert waits == pytest.approx([0.05, 0.1, 0.2])
        assert ctx.step_statuses["A"] == StepStatus.DONE


# ── Jitter ────────────────────────────────────────────────────


class TestJitter:
    @pytest.mark.anyio
    async def test_jitter_varies_delay(
        self, ctx: SagaContext, events: AsyncMock, waits: list[float], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """With jitter_factor=0.5 each delay is between half and one and a half times its backoff, and they differ."""
        monkeypatch.setattr("pyfly.transactional.saga.engine.execution_orchestrator.random", random.Random(20261224))
        saga = _make_saga({"A": _make_step_def("A", retry=20, backoff_ms=100, jitter=True, jitter_factor=0.5)})

        await SagaExecutionOrchestrator(_fails_until(20), events).execute(saga, ctx)

        shares = [wait / (0.1 * 2**attempt) for attempt, wait in enumerate(waits)]
        assert len(shares) == 19
        assert all(0.5 <= share <= 1.5 for share in shares)
        assert min(shares) < 0.75 and max(shares) > 1.25


# ── Cancelled saga engine ─────────────────────────────────────


class TestCancelledSagaEngine:
    @pytest.mark.anyio
    async def test_the_callers_own_cancellation_is_re_raised_after_compensation(self) -> None:
        """The cancellation that reaches the caller is the one it issued (a cancel scope recognizes its own)."""
        from pyfly.transactional.saga.engine.argument_resolver import ArgumentResolver
        from pyfly.transactional.saga.engine.compensator import SagaCompensator
        from pyfly.transactional.saga.engine.saga_engine import SagaEngine
        from pyfly.transactional.saga.registry.saga_registry import SagaRegistry

        compensated: list[str] = []
        waiting = asyncio.Event()

        class Bean:
            async def first(self) -> str:
                return "done"

            async def undo_first(self) -> None:
                compensated.append("first")

            async def second(self) -> None:
                waiting.set()
                await asyncio.sleep(30)

        saga_def = _make_saga(
            {
                "first": StepDefinition(id="first", step_method=Bean.first, compensate_method=Bean.undo_first),
                "second": StepDefinition(id="second", step_method=Bean.second, depends_on=["first"]),
            },
            name="cancelled",
        )
        saga_def.bean = Bean()
        registry = SagaRegistry()
        registry._sagas["cancelled"] = saga_def
        invoker = StepInvoker(ArgumentResolver())
        engine = SagaEngine(
            registry=registry,
            step_invoker=invoker,
            execution_orchestrator=SagaExecutionOrchestrator(invoker),
            compensator=SagaCompensator(invoker),
        )

        task = asyncio.create_task(engine.execute("cancelled"))
        await waiting.wait()
        task.cancel("caller gave up")
        with pytest.raises(asyncio.CancelledError) as raised:
            await task

        assert raised.value.args == ("caller gave up",)
        assert compensated == ["first"]

    @pytest.mark.anyio
    async def test_a_step_that_ends_cancelled_on_its_own_fails_the_saga_and_compensates(self) -> None:
        """No silent success: the saga fails, the step that completed is compensated, the dependent never runs."""
        from pyfly.transactional.saga.engine.argument_resolver import ArgumentResolver
        from pyfly.transactional.saga.engine.compensator import SagaCompensator
        from pyfly.transactional.saga.engine.saga_engine import SagaEngine
        from pyfly.transactional.saga.registry.saga_registry import SagaRegistry

        calls: list[str] = []

        class Bean:
            async def hold(self) -> str:
                calls.append("hold")
                return "held"

            async def release_hold(self) -> None:
                calls.append("release_hold")

            async def reserve(self) -> str:
                calls.append("reserve")
                reply = asyncio.get_running_loop().create_future()
                asyncio.get_running_loop().call_later(0.01, reply.cancel)  # a client library cancels its reply
                await reply
                return "reserved"

            async def charge(self) -> str:
                calls.append("charge")
                return "charged"

        saga_def = _make_saga(
            {
                "hold": StepDefinition(id="hold", step_method=Bean.hold, compensate_method=Bean.release_hold),
                "reserve": StepDefinition(id="reserve", step_method=Bean.reserve, depends_on=["hold"]),
                "charge": StepDefinition(id="charge", step_method=Bean.charge, depends_on=["reserve"]),
            },
            name="self-cancelled",
        )
        saga_def.bean = Bean()
        registry = SagaRegistry()
        registry._sagas["self-cancelled"] = saga_def
        invoker = StepInvoker(ArgumentResolver())
        engine = SagaEngine(
            registry=registry,
            step_invoker=invoker,
            execution_orchestrator=SagaExecutionOrchestrator(invoker),
            compensator=SagaCompensator(invoker),
        )

        result = await engine.execute("self-cancelled")

        assert result.success is False
        assert isinstance(result.error, OrchestrationError)
        assert result.steps["reserve"].status == StepStatus.FAILED
        assert result.steps["charge"].status == StepStatus.PENDING
        assert calls == ["hold", "reserve", "release_hold"]
