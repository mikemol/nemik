# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W233: luthen's host-apply export is read, validated, and never taken on trust."""

import json
from typing import TYPE_CHECKING

import pytest

from nemik import hostapply
from nemik.hostapply import Applied, Fact, HostApply, NoExport, NotApplied, load_file
from nemik.witnesses import host_apply

if TYPE_CHECKING:
    from pathlib import Path


def test_load_file_never_runs_the_exporter(tmp_path: Path) -> None:
    """An installed exporter is left alone by the file-only read, and run by the witness's."""
    python = tmp_path / "luthen-observability" / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
    python.chmod(0o700)
    assert isinstance(load_file(tmp_path), NoExport)
    with pytest.raises(ValueError, match="exited 3"):
        host_apply(tmp_path)


NOW = "2026-10-09T06:00:00Z"
ROW_OK = {"at": "2026-10-09T05:47:12Z", "digest": "ab" * 32}


def _export(**over: object) -> dict[str, object]:
    doc: dict[str, object] = {
        "version": 1,
        "as_of": "2026-10-09T05:47:12Z",
        "kinds": {
            "bees": {
                "effect": "restart",
                "restarts": [{"unit": "beesd@*.service", "verb": "try-restart"}],
            },
            "drain-tier": {
                "effect": "start-heavy",
                "restarts": [{"unit": "luthen-drain-tier.service", "verb": "start"}],
            },
            "install": {"effect": "install", "restarts": []},
        },
        "rows": [
            {
                "id": "beesd-verbosity",
                "activate": "bees",
                "after": [],
                "applied": ROW_OK,
            },
            {
                "id": "drain-tier-service",
                "activate": "drain-tier",
                "after": [],
                "applied": None,
            },
            {
                "id": "cdi-luthen-tpm",
                "activate": "install",
                "after": [],
                "applied": ROW_OK,
            },
        ],
    }
    doc.update(over)
    return doc


def _parse(doc: dict[str, object]) -> HostApply:
    return hostapply.parse(json.dumps(doc))


def _fact(export: HostApply, name: str, now: str = NOW) -> Fact:
    """Give the fact of a row the export holds.

    Returns:
        The fact.

    """
    seen = hostapply.fact(export, name, now)
    assert isinstance(seen, Fact)
    return seen


def test_the_real_shape_parses_without_problems() -> None:
    """The real shape parses without problems."""
    export = _parse(_export())
    assert export.problems == []
    assert sorted(export.rows) == [
        "beesd-verbosity",
        "cdi-luthen-tpm",
        "drain-tier-service",
    ]
    mark = export.rows["beesd-verbosity"].applied
    assert isinstance(mark, Applied)
    assert (mark.at, mark.digest) == (ROW_OK["at"], ROW_OK["digest"])
    assert isinstance(export.rows["drain-tier-service"].applied, NotApplied)


def test_an_empty_after_is_ordering_unknown_not_independent() -> None:
    """An empty after is ordering unknown not independent."""
    assert _parse(_export()).ordering == "none"
    stated = _export(
        rows=[
            {"id": "a", "activate": "install", "after": [], "applied": None},
            {"id": "b", "activate": "install", "after": ["a"], "applied": None},
        ]
    )
    assert _parse(stated).ordering == "stated"
    declared = {**stated, "ordering": "none"}
    assert _parse(declared).ordering == "none"


def test_a_row_walks_to_its_kind_and_the_units_it_touches() -> None:
    """Row, kind, units: what activating the row touches, and how heavily."""
    export = _parse(_export())
    bees = export.kinds[export.rows["beesd-verbosity"].activate]
    assert bees.restarts == [("beesd@*.service", "try-restart")]
    assert export.kinds[export.rows["cdi-luthen-tpm"].activate].restarts == []
    drain = export.kinds[export.rows["drain-tier-service"].activate]
    assert drain.effect == "start-heavy"


def test_the_fact_passes_only_for_a_fresh_applied_row() -> None:
    """The fact passes only for a fresh applied row."""
    export = _parse(_export())
    ok = _fact(export, "beesd-verbosity")
    assert ok.holds
    assert not ok.stale
    assert not _fact(export, "drain-tier-service").holds


def test_a_stale_export_proves_nothing() -> None:
    """A stale export proves nothing."""
    late = _fact(_parse(_export()), "beesd-verbosity", "2026-10-09T09:00:00Z")
    assert not late.holds
    assert late.stale


def test_an_export_whose_instant_cannot_be_read_is_stale() -> None:
    """MUTANT: read as an age of nothing, it would be the freshest export of all."""
    seen = _fact(_parse(_export(as_of="yesterday")), "beesd-verbosity")
    assert seen.stale
    assert not seen.holds


def test_a_row_the_exporter_could_not_read_is_unknown_not_pending() -> None:
    """A null mark on a root-only path is UNKNOWN (luthen's W680).

    An export without the flag, an older one, reads as observable, the previous behaviour.
    """
    rows = [
        {
            "id": "kubelet-swap",
            "activate": "install",
            "after": [],
            "applied": None,
            "unobservable": True,
        },
        {"id": "plain", "activate": "install", "after": [], "applied": None},
    ]
    export = _parse(_export(rows=rows))
    unknown = export.rows["kubelet-swap"].applied
    pending = export.rows["plain"].applied
    assert isinstance(unknown, NotApplied)
    assert isinstance(pending, NotApplied)
    assert unknown.why == hostapply.UNOBSERVABLE
    assert pending.why == hostapply.PENDING
    assert not _fact(export, "kubelet-swap").holds


def test_an_unknown_row_is_an_unresolved_citation_not_a_pass() -> None:
    """An unknown row is an unresolved citation not a pass."""
    seen = hostapply.fact(_parse(_export()), "home-mount-typo", NOW)
    assert isinstance(seen, hostapply.NoSuchRow)


def test_a_malformed_export_is_reported_and_never_reads_as_applied() -> None:
    """A malformed export is reported and never reads as applied."""
    rows = [
        {
            "id": "x",
            "activate": "no-such-kind",
            "after": ["ghost"],
            "applied": ROW_OK,
        },
        {"id": "y", "activate": "install", "after": [], "applied": ROW_OK},
        {"id": "y", "activate": "install", "after": [], "applied": ROW_OK},
        {"activate": "install"},
    ]
    export = _parse(_export(rows=rows))
    assert any("unknown kind" in p for p in export.problems)
    assert any("unknown row ghost" in p for p in export.problems)
    assert any("duplicate id" in p for p in export.problems)
    assert any("no id" in p for p in export.problems)
    assert not _fact(export, "x").holds
    assert not _fact(export, "y").holds


def test_an_unknown_effect_or_verb_is_a_problem() -> None:
    """An unknown effect or verb is a problem."""
    bad = _export(
        kinds={
            "k": {"effect": "explode", "restarts": [{"unit": "u", "verb": "detonate"}]}
        },
        rows=[],
    )
    problems = _parse(bad).problems
    assert any("unknown effect" in p for p in problems)
    assert any("unknown verb" in p for p in problems)


@pytest.mark.parametrize("version", [2, "1", None])
def test_another_version_is_refused(version: object) -> None:
    """Another version is refused."""
    with pytest.raises(ValueError, match="not a host-apply export v1"):
        _parse(_export(version=version))


def test_the_file_beside_liveness_json_is_read(tmp_path: Path) -> None:
    """The file is read, and no exporter is needed for it."""
    (tmp_path / "host-apply.json").write_text(json.dumps(_export()), encoding="utf-8")
    export = host_apply(tmp_path)
    assert isinstance(export, HostApply)
    assert "beesd-verbosity" in export.rows


def test_neither_file_nor_exporter_is_no_export(tmp_path: Path) -> None:
    """It is told apart from an export that holds no row."""
    assert isinstance(host_apply(tmp_path), NoExport)


def test_a_file_that_is_not_json_is_refused(tmp_path: Path) -> None:
    """The refusal says where the text stops being JSON."""
    (tmp_path / "host-apply.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="offset"):
        host_apply(tmp_path)
