"""The standalone email worker stops cleanly on SIGTERM (a deploy or restart): the batch in
progress finishes, so a message already handed to the provider is recorded as sent instead of
being claimed and sent again after its lease, and no new batch starts."""

from __future__ import annotations

import asyncio
import os
import signal
import time

import pytest

from app.workers import email_worker


@pytest.fixture
def batches(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record batch starts and ends instead of touching the database."""
    events: list[str] = []

    async def fake_batch() -> int:
        events.append("start")
        await asyncio.sleep(0.2)  # a send in flight
        events.append("end")
        return 0

    async def no_maintenance() -> None:
        return None

    monkeypatch.setattr(email_worker, "process_batch", fake_batch)
    monkeypatch.setattr(email_worker, "run_maintenance", no_maintenance)
    return events


async def test_a_stop_lets_the_batch_in_progress_finish_and_starts_no_other(
    batches: list[str],
) -> None:
    stop = asyncio.Event()
    task = asyncio.create_task(email_worker.run_worker(stop))
    await asyncio.sleep(0.05)  # mid-batch
    stop.set()
    await asyncio.wait_for(task, timeout=2)
    assert batches == ["start", "end"]


async def test_an_idle_worker_stops_at_once(
    batches: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(email_worker.get_settings(), "email_worker_poll_seconds", 30.0)
    stop = asyncio.Event()
    task = asyncio.create_task(email_worker.run_worker(stop))
    await asyncio.sleep(0.4)  # first batch done, now sleeping for 30 s
    started = time.monotonic()
    stop.set()
    await asyncio.wait_for(task, timeout=2)
    assert time.monotonic() - started < 1
    assert batches == ["start", "end"]


async def test_sigterm_stops_the_standalone_worker_and_leaves_no_handler(
    batches: list[str],
) -> None:
    loop = asyncio.get_running_loop()
    task = asyncio.create_task(email_worker._run_until_signalled())
    await asyncio.sleep(0.05)
    os.kill(os.getpid(), signal.SIGTERM)
    await asyncio.wait_for(task, timeout=2)
    assert batches == ["start", "end"]
    # The handler was removed again: re-adding and removing it reports it wasn't there.
    loop.add_signal_handler(signal.SIGTERM, lambda: None)
    assert loop.remove_signal_handler(signal.SIGTERM) is True
    assert loop.remove_signal_handler(signal.SIGTERM) is False
