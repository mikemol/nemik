# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W273 (gcalculus:W225): how far each repo's pin of a peer trails the peer's HEAD.

A pin is `git+https://github.com/<owner>/<peer>[.git]@<sha>` in a repo's pyproject.toml or
MODULE.bazel. For each pin of a peer that is also cloned under the root, this prints how many
commits the peer's HEAD is ahead of the pinned one. It reads local clones only and writes nothing:
whether the peer has PUBLISHED that HEAD is not asked here (a pin can only name a published commit).

nemik:W3123: it compiles under the pinned Codon. That reads no `X | None`, but it does read a union
of two classes and tells them apart by isinstance, so an answer that may be missing is one of two
classes here, and the missing one says why.
"""

import re
from pathlib import Path

from nemik.flags import command_line, parse_flags
from nemik.queuefiles import default_root
from nemik.say import say, warn
from nemik.spawn import NO_LIMIT, capture
from nemik.tomlreader import ARRAY, STRING, TABLE, Toml, read

VALUED = ["--root", "--max-behind", "--receipt", "--stuck-after"]
SWITCHES = ["--help", "--no-cluster"]
STUCK_AFTER = 5  # call the ship stuck past this many commits
BAD_USAGE = 2  # argparse's exit status for a command line it could not read
# A known hole: wall time, which a loaded host can spend (nemik:W3126).
KUBECTL_SECONDS = 60
# Where a started program's output is held while it runs (nemik.spawn), removed after.
SCRATCH = Path.home() / ".cache" / "nemik"
USAGE = (
    "usage: nemik-pins [--root ROOT] [--max-behind N] [--receipt FILE] [--no-cluster] "
    "[--stuck-after N] [repos ...]\n"
    "  repos            only these repos' pins (default: all)\n"
    "  --root ROOT      ~/github\n"
    "  --max-behind N   exit 6 when any pin is more than this many commits behind\n"
    "  --receipt FILE   uv's receipt for the host install of nemik (W379)\n"
    "  --no-cluster     skip the deployed-image check (W455)\n"
    "  --stuck-after N  call the ship stuck past this many commits (a fresh push is "
    "always briefly behind)"
)


class Counted:
    """A distance that was counted."""

    commits: int

    def __init__(self, commits: int) -> None:
        """Hold how many commits the peer's HEAD is ahead."""
        self.commits = commits


class Uncounted:
    """A distance that could not be counted."""

    why: str

    def __init__(self, why: str) -> None:
        """Hold what stopped the count."""
        self.why = why


class Named:
    """A commit that something runs or was installed from."""

    sha: str

    def __init__(self, sha: str) -> None:
        """Hold the commit's id."""
        self.sha = sha


class Unnamed:
    """No commit: nothing is installed that way, or it could not be read."""

    why: str

    def __init__(self, why: str) -> None:
        """Hold what is missing."""
        self.why = why


class AtMost:
    """The --max-behind that was given."""

    commits: int

    def __init__(self, commits: int) -> None:
        """Hold the furthest a pin may be behind."""
        self.commits = commits


class Unlimited:
    """No --max-behind was given: no distance is too far."""


class Pin:
    """One repo's pin of a peer: the repo that holds it, the peer and the pinned sha."""

    repo: str
    peer: str
    sha: str

    def __init__(self, repo: str, peer: str, sha: str) -> None:
        """Hold the three."""
        self.repo = repo
        self.peer = peer
        self.sha = sha


class Command:
    """The parsed command line of nemik-pins (nemik:W1187, W1874: read with nemik.flags)."""

    repos: list[str]
    root: Path
    max_behind: AtMost | Unlimited
    receipt: Path
    cluster: bool
    stuck_after: int

    def __init__(
        self,
        repos: list[str],
        root: Path,
        limits: tuple[AtMost | Unlimited, int],
        receipt: Path,
        switches: list[str],
    ) -> None:
        """Hold the options; limits is (max_behind, stuck_after)."""
        self.repos = repos
        self.root = root
        self.max_behind, self.stuck_after = limits
        self.receipt = receipt
        self.cluster = "--no-cluster" not in switches


def _whole_number(text: str, name: str, fallback: int, errors: list[str]) -> int:
    # an int flag's value; a text int() refuses adds the error argparse gives and reads as
    # the fallback, so the answer is always a number (the caller exits 2 on any error)
    try:
        return int(text)
    except ValueError:
        errors.append(f"argument {name}: invalid int value: {text!r}")
        return fallback


def _limit(given: str, errors: list[str]) -> AtMost | Unlimited:
    if given:
        return AtMost(_whole_number(given, "--max-behind", 0, errors))
    return Unlimited()


def read_options(argv: list[str]) -> Command:
    """Read nemik-pins's command line, printing usage or errors and exiting like argparse.

    Args:
        argv: The words after the program name.

    Returns:
        The options, each defaulted as the argparse form defaulted it.

    Raises:
        SystemExit: 0 after --help, 2 for an unrecognized argument, a flag with no value or a
            value that is not a whole number.

    """
    flags = parse_flags(argv, VALUED, SWITCHES)
    if flags.has("--help") or "-h" in flags.rest:
        say(USAGE)
        raise SystemExit(0)
    errors = list(flags.errors)
    limit = _limit(flags.first("--max-behind", ""), errors)
    stuck_text = flags.first("--stuck-after", str(STUCK_AFTER))
    stuck = _whole_number(stuck_text, "--stuck-after", STUCK_AFTER, errors)
    if errors:
        warn(USAGE)
        warn("nemik-pins: error: " + "; ".join(errors))
        raise SystemExit(BAD_USAGE)
    return Command(
        flags.rest,
        Path(flags.first("--root", str(default_root()))),
        (limit, stuck),
        Path(flags.first("--receipt", str(RECEIPT))),
        flags.switches,
    )


_PIN = re.compile(
    r"git\+https://github\.com/[\w.-]+/([\w.-]+?)(?:\.git)?@([0-9a-f]{7,40})\b"
)
_FILES = ("pyproject.toml", "MODULE.bazel")
# A vendored mtools wheel names its commit in its file name:
# mikemol_<dist>-0.1.0+<sha>-py3-none-any.whl (vendor/wheels/README.md); every mikemol_*
# distribution there is built from the mtools repo.
_WHEEL = re.compile(r"mikemol_\w+-[\d.]+\+([0-9a-f]{7,40})-py3-none-any\.whl")


def pins(root: Path) -> list[Pin]:
    """Every distinct (repo, peer, sha) pin in the pin files of each repo under `root`.

    Returns:
        The distinct pins, sorted by the three.

    """
    found: set[tuple[str, str, str]] = set()
    for name in _FILES:
        for path in sorted(root.glob(f"*/{name}")):
            repo = path.parent.name
            if repo.startswith("."):
                continue  # a worktree of another repo, not a repo (see check.workstream_files)
            text = path.read_text(errors="replace")
            found.update((repo, str(m[1]), str(m[2])) for m in _PIN.finditer(text))
            found.update((repo, "mtools", str(w[1])) for w in _WHEEL.finditer(text))
    return [Pin(row[0], row[1], row[2]) for row in sorted(found)]


def behind(root: Path, pin: Pin, scratch: Path) -> Counted | Uncounted:
    """Count the commits the peer's HEAD is ahead of the pin.

    Args:
        root: Where the peers are cloned.
        pin: The pin.
        scratch: An existing directory, where git's output is held while it runs.

    Returns:
        The count, or Uncounted when the peer is not cloned under `root` or does not know the pinned
        commit.

    """
    clone = root / pin.peer
    if not (clone / ".git").exists():
        return Uncounted("the peer is not cloned")
    argv = ["git", "-C", str(clone), "rev-list", "--count", f"{pin.sha}..HEAD"]
    run = capture(argv, NO_LIMIT, str(scratch))
    if run.returncode != 0 or not run.stdout.strip():
        return Uncounted("the clone does not hold the commit")
    return Counted(int(run.stdout))


RECEIPT = Path.home() / ".local/share/uv/tools/nemik/uv-receipt.toml"
_REV = re.compile(r"[?&]rev=([0-9a-f]{7,40})")


def _under(doc: Toml, at: int, key: str, kind: str) -> list[int]:
    # The value of a table's key, when there is one and it is of that kind: a list of one or none
    if doc.kind(at) != TABLE or not doc.has(at, key):
        return []
    child = doc.child(at, key)
    return [child] if doc.kind(child) == kind else []


def _nemik_sources(doc: Toml) -> list[str]:
    # The `git` of each requirement of a uv receipt that is nemik's
    out: list[str] = []
    for tool in _under(doc, doc.root, "tool", TABLE):
        for listed in _under(doc, tool, "requirements", ARRAY):
            for req in doc.items(listed):
                names = [doc.text(at) for at in _under(doc, req, "name", STRING)]
                if names == ["nemik"]:
                    out.extend([doc.text(at) for at in _under(doc, req, "git", STRING)])
    return out


def installed(receipt: Path) -> Named | Unnamed:
    """nemik:W379: the commit the host's `uv tool install` of nemik was made from.

    Read from uv's receipt (`git = "file:///...?rev=<sha>"`).

    Returns:
        The rev in the receipt's nemik requirement, or Unnamed when there is no receipt or no such
        requirement: nemik is not installed that way.

    """
    if not receipt.is_file():
        return Unnamed("no receipt")
    for source in _nemik_sources(read(receipt.read_text(encoding="utf-8"))):
        m = _REV.search(source)
        if m:
            return Named(str(m[1]))
    return Unnamed("the receipt names no commit of nemik")


_IMAGE_SHA = re.compile(r"-([0-9a-f]{40})$")


def deployed(scratch: Path, namespace: str = "nemik") -> Named | Unnamed:
    """nemik:W455: the commit the cluster's nemik Deployment runs, from its image tag.

    The tag reads `.../nemik:<epoch>-<sha40>`.

    Found 2026-10-13: pushes were confirmed on origin, but the ship stopped at 3470e43 and the page
    ran 60 commits behind for a day and a half with nothing saying so.

    Returns:
        The 40-hex commit at the end of the image tag, or Unnamed when kubectl or the cluster cannot
        be read or the tag carries none.

    """
    path = "jsonpath={.items[0].spec.template.spec.containers[0].image}"
    argv = ["kubectl", "-n", namespace, "get", "deploy", "-o", path]
    try:
        run = capture(argv, KUBECTL_SECONDS, str(scratch))
    except OSError:
        return Unnamed("kubectl could not be started")
    if run.returncode != 0:
        return Unnamed(f"kubectl exited {run.returncode}")
    m = _IMAGE_SHA.search(run.stdout.strip())
    if m:
        return Named(str(m[1]))
    return Unnamed("the image tag carries no commit")


def _shown(distance: Counted | Uncounted, unknown: str) -> str:
    if isinstance(distance, Counted):
        return str(distance.commits)
    return unknown


def _commits(distance: Counted | Uncounted) -> int:
    # A distance that was not counted is no commits here, so --max-behind passes it: a known hole,
    # as it was before nemik:W3123, and nemik:W3125 gives it an exit of its own.
    if isinstance(distance, Counted):
        return distance.commits
    return 0


def _host_line(args: Command, scratch: Path) -> int:
    """Say how far behind the host's own install of nemik's tools is (nemik:W379).

    It is a pin too, of nemik by the operator's PATH; reinstalling stays a deliberate step, so this
    says how to level it and does not.

    Returns:
        The commits it is behind, 0 when it is not installed or cannot be counted.

    """
    commit = installed(args.receipt)
    if isinstance(commit, Unnamed):
        return 0
    distance = behind(args.root, Pin("host", "nemik", commit.sha), scratch)
    clone = args.root / "nemik"
    argv = ["git", "-C", str(clone), "rev-parse", "HEAD"]
    head = capture(argv, NO_LIMIT, str(scratch)).stdout.strip()
    shown = _shown(distance, "unknown")
    say(f"host installs nemik@{commit.sha[:12]}: behind {shown}")
    if _commits(distance) > 0:
        say(f"  level it: uv tool install --force 'nemik @ git+file://{clone}@{head}'")
    return _commits(distance)


def _cluster_line(args: Command, scratch: Path) -> int:
    """Say how far behind the cluster's nemik is: a push is not a deploy until it runs (W455).

    Returns:
        The commits it is behind, 0 when it cannot be read or counted.

    """
    commit = deployed(scratch)
    if isinstance(commit, Unnamed):
        say("cluster deploys nemik@unknown (kubectl or the Deployment unreadable)")
        return 0
    distance = behind(args.root, Pin("cluster", "nemik", commit.sha), scratch)
    shown = _shown(distance, "unknown")
    say(f"cluster deploys nemik@{commit.sha[:12]}: behind {shown}")
    n = _commits(distance)
    if n > max(args.stuck_after, 0):
        say("  the ship is stuck: a stuck ship goes to luthen-observability")
    elif n > 0:
        say("  in flight: the newest pushes are still building or rolling")
    return n


def main(argv: list[str], scratch: Path) -> int:
    """nemik-pins: how many commits each repo's pin of a peer is behind that peer's HEAD.

    Args:
        argv: The words after the program name.
        scratch: An existing directory, where a started program's output is held while it runs.

    Returns:
        6 when --max-behind is given and some pin is further behind than it, else 0.

    """
    args = read_options(argv)
    worst = 0
    if not args.repos or "nemik" in args.repos:
        worst = _host_line(args, scratch)
        if args.cluster:
            worst = max(worst, _cluster_line(args, scratch))
    for pin in pins(args.root):
        if args.repos and pin.repo not in args.repos:
            continue
        distance = behind(args.root, pin, scratch)
        shown = _shown(distance, "unknown (peer not cloned, or commit not in it)")
        say(f"{pin.repo} pins {pin.peer}@{pin.sha[:12]}: behind {shown}")
        worst = max(worst, _commits(distance))
    limit = args.max_behind
    return 6 if isinstance(limit, AtMost) and worst > limit.commits else 0


def cli() -> int:
    """Run nemik-pins over the process's own arguments: the console script.

    Returns:
        What main returns.

    """
    SCRATCH.mkdir(parents=True, exist_ok=True)
    return main(command_line(), SCRATCH)
