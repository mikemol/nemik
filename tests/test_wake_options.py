# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1956: nemik-wake reads its flags with nemik.flags, refusing what argparse did."""

import pytest

from nemik.queuefiles import default_root
from nemik.wake import (
    BAD_USAGE,
    DEFAULT_SERIES_MAX_AGE,
    Options,
    nudges_path,
    parse_args,
)

ALL_SWITCHES = [
    "--all",
    "--json",
    "--nudge",
    "--alarms",
    "--series-lines",
    "--series-only",
    "--only",
]
EVERY_VALUE = [
    "--root=/srv",
    "--liveness",
    "-",
    "--nudges-state",
    "/srv/n.json",
    "--since=2026-01-01T00:00:00+00:00",
    "--until",
    "2026-01-02T00:00:00+00:00",
    "--series=/srv/s.json",
    "--series-max-age",
    "60",
    "--repo",
    "a",
    "--repo=b",
]
SIXTY = 60
FIFTEEN_MINUTES = 15 * SIXTY


def test_the_defaults_are_the_argparse_ones() -> None:
    """With no flags: the fleet root, no liveness file, every switch off, the default age."""
    options = Options([])
    assert options.errors == []
    assert options.root == default_root()
    assert options.nudges_state == nudges_path()
    assert (options.liveness, options.since, options.until) == (None, None, None)
    assert (options.repo, options.series) == (None, None)
    assert options.series_max_age == DEFAULT_SERIES_MAX_AGE == FIFTEEN_MINUTES


def test_help_prints_the_usage_and_exits_zero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """--help and -h print usage on stdout and exit 0, whatever else the line holds."""
    for words in (["--help"], ["-h"], ["--nope", "--help"]):
        with pytest.raises(SystemExit) as raised:
            parse_args(words)
        assert raised.value.code == 0
        assert "usage: nemik-wake" in capsys.readouterr().out


def test_every_switch_reads_and_none_takes_a_value() -> None:
    """Each switch is on when named; a value glued to one is an error."""
    options = Options(ALL_SWITCHES)
    assert options.errors == []
    assert [
        options.all,
        options.json,
        options.nudge,
        options.alarms,
        options.series_lines,
        options.series_only,
        options.only,
    ] == [True] * len(ALL_SWITCHES)
    assert Options(["--all=1"]).errors == ["--all: takes no argument"]


def test_every_valued_flag_reads_in_either_spelling_and_repo_repeats() -> None:
    """`--flag value` and `--flag=value`; a lone dash is a value; --repo keeps both."""
    options = Options(EVERY_VALUE)
    assert options.errors == []
    assert str(options.root) == "/srv"
    assert options.liveness == "-"
    assert str(options.nudges_state) == "/srv/n.json"
    assert options.since == "2026-01-01T00:00:00+00:00"
    assert options.until == "2026-01-02T00:00:00+00:00"
    assert str(options.series) == "/srv/s.json"
    assert options.series_max_age == SIXTY
    assert options.repo == ["a", "b"]


def test_a_series_max_age_that_is_not_a_whole_number_is_named() -> None:
    """MUTANT: argparse refused `--series-max-age soon`; the reader names it, keeps the default."""
    options = Options(["--series-max-age", "soon"])
    assert options.errors == ["argument --series-max-age: invalid int value: 'soon'"]
    assert options.series_max_age == DEFAULT_SERIES_MAX_AGE


def test_an_unrecognized_flag_and_a_stray_word_are_named() -> None:
    """A flag nemik-wake does not have, and a bare word, are errors."""
    options = Options(["--nope", "stray"])
    assert any("--nope" in error for error in options.errors)
    assert "unrecognized arguments: stray" in options.errors


def test_parse_args_exits_with_the_usage_status_on_a_bad_command_line() -> None:
    """The exit status argparse gave for a command line it could not read (check calls it)."""
    with pytest.raises(SystemExit) as raised:
        parse_args(["--series-max-age", "soon"])
    assert raised.value.code == BAD_USAGE
    assert parse_args(["--json"]).json is True
