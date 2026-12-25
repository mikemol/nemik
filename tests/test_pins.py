# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W273 (gcalculus:W225): nemik-pins reports how far behind a peer's HEAD a pin is."""

from __future__ import annotations

from typing import TYPE_CHECKING

from mikemol.procrun.proc import capture

from nemik import pins as command
from nemik.pins import Counted, Named, Pin, behind, deployed, main, pins
from nemik.spawn import TIMED_OUT, Completed

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

COMMITS_BEHIND = 2
EXIT_TOO_FAR_BEHIND = 6

ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
    "PATH": "/usr/bin:/bin",
}


def _git(repo: Path, *args: str) -> str:
    run = capture(["git", "-C", str(repo), *args], env=ENV)
    assert run.returncode == 0, run.stderr
    return run.stdout.strip()


def _peer(root: Path) -> list[str]:
    peer = root / "peer"
    peer.mkdir()
    _git(peer, "init", "-q")
    shas = []
    for i in range(3):
        (peer / "f").write_text(str(i))
        _git(peer, "add", "-A")
        _git(peer, "commit", "-q", "-m", f"c{i}")
        shas.append(_git(peer, "rev-parse", "HEAD"))
    return shas


def _rows(root: Path) -> list[tuple[str, str, str]]:
    return [(p.repo, p.peer, p.sha) for p in pins(root)]


def _far(root: Path, peer: str, sha: str) -> int | str:
    """Give a pin's distance, or what stopped the count, and check that no scratch file is left.

    Returns:
        The number of commits, or the reason.

    """
    scratch = root / "scratch"
    scratch.mkdir(exist_ok=True)
    found = behind(root, Pin("app", peer, sha), scratch)
    assert list(scratch.iterdir()) == []
    return found.commits if isinstance(found, Counted) else found.why


def test_a_pin_is_as_far_behind_as_the_peer_has_commits_since(tmp_path: Path) -> None:
    """A pin is as far behind as the peer has commits since, or says why it cannot be counted."""
    shas = _peer(tmp_path)
    consumer = tmp_path / "app"
    consumer.mkdir()
    (consumer / "pyproject.toml").write_text(
        f'dependencies = ["peer @ git+https://github.com/o/peer.git@{shas[0]}"]\n'
    )
    (consumer / "MODULE.bazel").write_text(
        f"# git+https://github.com/o/ghost@{'a' * 40}\n"
    )
    assert _rows(tmp_path) == [("app", "ghost", "a" * 40), ("app", "peer", shas[0])]
    assert _far(tmp_path, "peer", shas[0]) == COMMITS_BEHIND
    assert _far(tmp_path, "peer", shas[2]) == 0
    assert _far(tmp_path, "ghost", "a" * 40) == "the peer is not cloned"
    assert _far(tmp_path, "peer", "b" * 40) == "the clone does not hold the commit"


def test_a_vendored_wheel_names_its_mtools_commit_in_its_file_name(
    tmp_path: Path,
) -> None:
    """A vendored wheel names its mtools commit in its file name."""
    # nemik:W303: nemik pins mtools by wheel (vendor/wheels/mikemol_*-0.1.0+<sha>-...), not a git
    # URL.
    consumer = tmp_path / "app"
    consumer.mkdir()
    (consumer / "pyproject.toml").write_text(
        'a = { path = "vendor/wheels/mikemol_hooks-0.1.0+842ab10-py3-none-any.whl" }\n'
        'b = { path = "vendor/wheels/mikemol_icsstruct-0.1.0+842ab10-py3-none-any.whl" }\n'
    )
    assert _rows(tmp_path) == [("app", "mtools", "842ab10")]  # one pin: one commit


def test_the_command_exits_6_only_past_the_threshold(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The command exits 6 only past the threshold; an uncounted pin passes it (nemik:W3125)."""
    shas = _peer(tmp_path)
    consumer = tmp_path / "app"
    consumer.mkdir()
    (consumer / "pyproject.toml").write_text(
        f'x = "git+https://github.com/o/peer@{shas[0]}"\n'
        f'y = "git+https://github.com/o/ghost@{"a" * 40}"\n'
    )
    receipt = str(tmp_path / "none")
    base = ["--root", str(tmp_path), "--no-cluster", "--receipt", receipt]
    assert main(base, tmp_path) == 0
    assert capsys.readouterr().out.splitlines() == [
        "app pins ghost@aaaaaaaaaaaa: behind unknown (peer not cloned, or commit not in it)",
        f"app pins peer@{shas[0][:12]}: behind 2",
    ]
    assert main([*base, "--max-behind", "2"], tmp_path) == 0
    assert main([*base, "--max-behind", "1"], tmp_path) == EXIT_TOO_FAR_BEHIND


def test_the_cluster_is_named_by_its_image_tag_or_says_why_not(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Every way kubectl can fail names no commit, as each did when it was a raised error."""
    answer = Completed([], 0, "", "")

    def kubectl(argv: list[str], timeout: int, root: str) -> Completed:
        assert (argv[0], root) == ("kubectl", str(tmp_path))
        assert timeout > 0
        return answer

    monkeypatch.setattr(command, "capture", kubectl)
    image = f"registry/nemik:1765000000-{'c' * 40}\n"
    for code, said, want in (
        (0, image, "c" * 40),
        (0, "registry/nemik:latest\n", "the image tag carries no commit"),
        (1, image, "kubectl exited 1"),
        (TIMED_OUT, "", "kubectl exited 124"),
        (127, "", "kubectl exited 127"),  # no kubectl
    ):
        answer.returncode, answer.stdout = code, said
        found = deployed(tmp_path)
        assert isinstance(found, Named) == (want == "c" * 40)
        assert (found.sha if isinstance(found, Named) else found.why) == want
