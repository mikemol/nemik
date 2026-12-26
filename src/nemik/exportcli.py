# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W635: write each repo's version-2 export from the queues and luthen's version-1 list.

The compatible-first step of docs/withholding-at-source.md as a command: until a repo's own writer
emits its export, the pod's builder derives them here and hands the directory to
`nemik-serve --publish --exports`. A repo whose own export exists elsewhere simply replaces the
derived file.
nemik:W873: that replacing is done here: a repo's own export, `paths-forward.export.json` beside its
queue (mtools:W1838), is written out as it stands when it is valid for the repo and no older than
its queue; otherwise the export is derived from luthen's list as before.
nemik:W3167: a list nobody can read is one ERROR line and exit 7, with nothing written.
"""

import argparse
import sys
from pathlib import Path

from nemik.exportcompat import derive, write
from nemik.exportv2 import own_export
from nemik.exportwire import repo_symbols
from nemik.queuefiles import QUEUE, default_root, workstream_files
from nemik.say import say, warn
from nemik.withheld import WithheldError, load

BAD_USAGE = 2  # argparse's exit status for a command line it could not read
CANNOT_RUN = 7  # the fleet's code for an input nobody could read (mtools' corpus/exit-table.json)


class _Options(argparse.Namespace):
    """The parsed command line, typed."""

    root: Path
    withheld: str
    out: str


def _read_options(words: list[str]) -> _Options:
    # An unnamed and an empty path are refused alike: Path("") is the working directory
    ap = argparse.ArgumentParser(
        prog="nemik-exports", description=(__doc__ or "").splitlines()[0]
    )
    ap.add_argument("--root", type=Path, default=default_root())
    ap.add_argument(
        "--withheld", default="", help="luthen's withheld list (v1); required"
    )
    ap.add_argument("--out", default="", help="the exports directory; required")
    args = ap.parse_args(words, namespace=_Options())
    for name, value in (("--withheld", args.withheld), ("--out", args.out)):
        if not value:
            ap.error(f"{name} is required")
    return args


def export(words: list[str]) -> int:
    """Write <repo>.json under --out for every repo under --root.

    Args:
        words: The words after the program name.

    Returns:
        0, or 7 when luthen's list is missing or unreadable, with nothing written (nemik:W3167).
        --help and a bad command line leave through argparse, with 0 and 2.

    """
    args = _read_options(words)
    out = Path(args.out)
    try:
        refs = load(Path(args.withheld))
    except (OSError, WithheldError) as error:
        warn(f"ERROR: {error}")
        return CANNOT_RUN
    out.mkdir(parents=True, exist_ok=True)
    files = workstream_files(args.root, QUEUE)
    found = repo_symbols(files)
    states = dict(files)
    own = 0
    for repo, symbols in found.items():
        mine: dict[str, object] = {}
        if repo in states:
            state = states[repo]
            mine = own_export(repo, state.with_name("paths-forward.export.json"), state)
        own += bool(mine)
        write(out / f"{repo}.json", mine or derive(repo, symbols, refs))
    say(f"{len(found)} export(s) written to {out}")
    say(f"{own} of them from the repo's own export")
    return 0


def main() -> int:
    """Run nemik-exports over the process's own command line.

    Returns:
        The exit status.

    """
    return export(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
