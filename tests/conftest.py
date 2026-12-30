# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""pytest hooks: the session's CPU line and stop (W928, W1140) and Bazel's test shards (W1044)."""

import os
import sys
import time
from typing import TYPE_CHECKING, Protocol, cast

import hangrecord
import idlestop
import pytest
from cpuline import bound_cpu, budget_for, cpu_line

if TYPE_CHECKING:
    from contextlib import AbstractContextManager

STARTED = time.monotonic()


class _Capture(Protocol):
    """What is used of pytest's capture manager, whose own type is private."""

    def global_and_fixture_disabled(self) -> AbstractContextManager[None]:
        """Take the capture off while the block runs."""


def shard_of[T](items: list[T], total: int, index: int) -> list[T]:
    """Pick the share of the collected tests that one Bazel shard runs.

    Args:
        items: The collected tests, in collection order.
        total: How many shards the target runs in.
        index: This shard's number, from 0.

    Returns:
        Every `total`-th test starting at `index`, so slow tests that sit together spread out.

    """
    return [item for position, item in enumerate(items) if position % total == index]


def pytest_configure(config: pytest.Config) -> None:
    """Give the collection its CPU stop, by the size its target declares (nemik:W1140).

    Bazel's own timeout is wall time, which a loaded host spends for a test that is not slow; the
    stop here is the CPU the test spends (tools/cpuline.py), and bazel's timeout is the outer guard.
    A test that waits spends none, and is ended when nothing reaches it and nobody works for it
    (tools/idlestop.py, nemik:W3340). Either end says what it was waiting on (tools/hangrecord.py),
    on the log itself: what the capture holds is lost with the process.
    """
    capture: object = config.pluginmanager.getplugin("capturemanager")
    with cast("_Capture", capture).global_and_fixture_disabled():
        hangrecord.install(os.dup(2))
    idlestop.install()
    bound_cpu(budget_for(os.environ.get("TEST_SIZE", "medium")))


def pytest_runtest_setup(item: pytest.Item) -> None:
    """Start the CPU budget again for each test, before its fixtures (nemik:W3181)."""
    del item
    bound_cpu(budget_for(os.environ.get("TEST_SIZE", "medium")))


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Keep only this shard's tests when Bazel runs the target in several (nemik:W1044)."""
    total = int(os.environ.get("TEST_TOTAL_SHARDS", "1"))
    index = int(os.environ.get("TEST_SHARD_INDEX", "0"))
    items[:] = shard_of(items, total, index)


def pytest_sessionfinish(session: pytest.Session) -> None:
    """Print the CPU line the gate's per-target series reads."""
    del session
    sys.stdout.write(cpu_line(time.monotonic() - STARTED) + "\n")
