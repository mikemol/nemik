# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2438: the round says which of its cards wait for the gate, and behind whose run."""

from typing import TYPE_CHECKING

import pytest

from nemik.commitqueue import entries_of
from nemik.roundcli import NO_LANDINGS, show_round
from nemik.shims import work_cli

if TYPE_CHECKING:
    from pathlib import Path

QUEUED = '[{"key": "20", "state": "queued", "waypoints": ["W1", "W2"]}]'
FLYING = '[{"key": "10", "state": "inflight", "waypoints": ["W7"]}]'
BEHIND = "queued for slot (behind mtools:W7)"


class _Committer:
    """Each repo's planned answer, and the repos that were asked."""

    def __init__(self, answers: dict[str, tuple[int, str]]) -> None:
        """Hold the answers by repo."""
        self.answers = answers
        self.asked: list[str] = []

    def answer(self, clone: Path) -> tuple[int, str]:
        """Answer for a clone, as the committer would.

        Returns:
            The exit status and output planned for the repo.

        """
        self.asked.append(clone.name)
        return self.answers[clone.name]


def _fleet(root: Path, repos: list[str]) -> Path:
    for repo in repos:
        (root / repo / ".claude").mkdir(parents=True)
        (root / repo / ".claude" / "paths-forward.json").write_text("{}")
        (root / repo / ".git").mkdir()
        (root / repo / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    return root


def test_a_queued_card_is_shown_behind_another_repos_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The holder is looked for in every repo; a card that no stack names has no label."""
    fleet = _Committer({"alpha": (0, QUEUED), "mtools": (0, FLYING)})
    monkeypatch.setattr(work_cli, "commit_queue_answer", fleet.answer)
    root = _fleet(tmp_path, ["alpha", "mtools"])
    labels = work_cli.slot_labels("alpha", root, ["W1", "W3"])
    assert labels == {"W1": BEHIND}
    assert fleet.asked == ["alpha", "mtools"]


def test_with_nothing_queued_here_no_other_repo_is_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The usual round starts one process and not one for each repo."""
    fleet = _Committer({"alpha": (0, "[]"), "mtools": (0, FLYING)})
    monkeypatch.setattr(work_cli, "commit_queue_answer", fleet.answer)
    root = _fleet(tmp_path, ["alpha", "mtools"])
    assert work_cli.slot_labels("alpha", root, ["W1"]) == {}
    assert fleet.asked == ["alpha"]


def test_a_queue_that_was_not_read_is_never_shown_as_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The card's own queue unread is unknown; another's unread is named as a possible holder."""
    fleet = _Committer({"alpha": (124, ""), "mtools": (0, "[]")})
    monkeypatch.setattr(work_cli, "commit_queue_answer", fleet.answer)
    root = _fleet(tmp_path, ["alpha", "mtools"])
    unknown = "slot unknown (alpha's queue was not read)"
    assert work_cli.slot_labels("alpha", root, ["W1"]) == {"W1": unknown}
    fleet.answers = {"alpha": (0, QUEUED), "mtools": (1, "[]")}
    maybe = "queued for slot; holder may be in mtools, not read"
    assert work_cli.slot_labels("alpha", root, ["W1"]) == {"W1": maybe}


def test_an_export_has_no_clone_to_ask(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Under the export layout, and for a queue in no clone, nothing is started."""
    fleet = _Committer({})
    monkeypatch.setattr(work_cli, "commit_queue_answer", fleet.answer)
    (tmp_path / "alpha").mkdir()
    (tmp_path / "alpha" / "paths-forward.json").write_text("{}")
    (tmp_path / "beta" / ".claude").mkdir(parents=True)
    (tmp_path / "beta" / ".claude" / "paths-forward.json").write_text("{}")
    for repo in ("alpha", "beta"):
        assert work_cli.slot_labels(repo, tmp_path, ["W1"]) == {}
    assert fleet.asked == []


def test_a_folder_that_is_no_clone_is_not_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fleet's own folder has a queue and a `.git` with no HEAD; a worktree's is a file."""
    fleet = _Committer({"alpha": (0, QUEUED), "tree": (0, FLYING)})
    monkeypatch.setattr(work_cli, "commit_queue_answer", fleet.answer)
    root = _fleet(tmp_path, ["alpha", "state", "tree"])
    (root / "state" / ".git" / "HEAD").rename(root / "state" / ".git" / "mtools")
    (root / "tree" / ".git" / "HEAD").unlink()
    (root / "tree" / ".git").rmdir()
    (root / "tree" / ".git").write_text("gitdir: elsewhere\n")
    behind = "queued for slot (behind tree:W7)"
    assert work_cli.slot_labels("alpha", root, ["W1"]) == {"W1": behind}
    assert work_cli.slot_labels("state", root, ["W1"]) == {}
    assert fleet.asked == ["alpha", "tree"]


def test_the_round_ends_a_cards_line_with_its_labels(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The shared file comes first and the slot after it; every other line is as it was."""
    first: dict[str, object] = {"symbol": "W1", "salience": 2.0, "title": "one"}
    first |= {"state": "working", "manifest": ["a.py"]}
    second: dict[str, object] = {"symbol": "W2", "salience": 1.0, "title": "two"}
    second |= {"state": "ready", "manifest": ["a.py"]}
    show_round("alpha", [first, second], NO_LANDINGS, {})
    plain = capsys.readouterr().out.splitlines()
    show_round("alpha", [first, second], NO_LANDINGS, {"W2": BEHIND})
    marked = capsys.readouterr().out.splitlines()
    assert marked == [*plain[:-1], f"{plain[-1]}  [{BEHIND}]"]
    assert plain[-1].endswith("[shares a.py with W1]")


def test_an_answer_that_is_no_queue_is_refused() -> None:
    """A refusal is an error and not an empty list."""
    assert entries_of("alpha", 0, QUEUED) == [("alpha", "20", "queued", ["W1", "W2"])]
    for code, out in ((1, "[]"), (0, "{}"), (0, "["), (0, '["W1"]')):
        with pytest.raises(ValueError, match=r"committer|shape|offset"):
            entries_of("alpha", code, out)
