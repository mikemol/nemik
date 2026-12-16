# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2988: history reads a series option by name without typing.cast."""

from __future__ import annotations

import argparse

from nemik import history


def test_a_set_option_is_a_series() -> None:
    """is_series reads an option by name: set reads True, unset and empty read False."""
    base: dict[str, object] = dict.fromkeys(history.SERIES_MODES, None)
    assert not history.is_series(argparse.Namespace(**base))
    assert history.is_series(argparse.Namespace(**{**base, "weekly": True}))
    assert not history.is_series(argparse.Namespace(**{**base, "score": ""}))
    assert history.is_series(argparse.Namespace(**{**base, "score": "f.tsv"}))
    assert history.is_series(
        argparse.Namespace(**base, extra_mode=1), extra=("extra_mode",)
    )
