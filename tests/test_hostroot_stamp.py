# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1834: nemik-hostroot stamps its run without datetime.UTC, which the pinned Codon lacks."""

import time
from datetime import UTC, datetime

import pytest

from nemik.hostroot_cli import utc_stamp

FORM = "%Y-%m-%dT%H:%M:%SZ"
# the epoch, the last second of a year, a leap day, a century that is no leap year, and a fraction
MOMENTS = [0.0, 1798761599.0, 1709164800.0, 4107542400.0, 1798447073.999]


@pytest.mark.parametrize("moment", MOMENTS)
def test_the_stamp_is_the_one_datetime_wrote(
    moment: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The oracle is datetime, which wrote the stamp before; a fraction is dropped, not rounded."""
    monkeypatch.setattr(time, "time", lambda: moment)
    assert utc_stamp() == datetime.fromtimestamp(moment, UTC).strftime(FORM)
