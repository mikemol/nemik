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
nemik:W3316: --unstamped prints luthen's list without its stamp and writes nothing: the pod's loop
compares two such lines, to build at once when something is withheld.
"""

from pathlib import Path

from nemik.exportcompat import derive, write
from nemik.exportv2 import own_export
from nemik.exportwire import repo_symbols
from nemik.flags import command_line, parse_flags
from nemik.queuefiles import QUEUE, default_root, workstream_files
from nemik.say import say, warn
from nemik.withheld import WithheldError, load, unstamped

VALUED = ["--root", "--withheld", "--out"]
UNSTAMPED = "--unstamped"
USAGE = (
    "usage: nemik-exports [--root ROOT] --withheld FILE --out DIR\n"
    "       nemik-exports --withheld FILE --unstamped\n"
    "  --root ROOT      ~/github, or the export layout root\n"
    "  --withheld FILE  luthen's withheld list (v1); required\n"
    "  --out DIR        the exports directory; required\n"
    "  --unstamped      print the list in one line without its as_of, and write nothing"
)
BAD_USAGE = 2  # argparse's exit status for a command line it could not read
CANNOT_RUN = 7  # the fleet's code for an input nobody could read (mtools' corpus/exit-table.json)


def print_unstamped(words: list[str]) -> int:
    """Print luthen's list in one line without its stamp (nemik:W3316).

    Args:
        words: The words after the program name, --unstamped among them.

    Returns:
        0, or 7 with nothing on stdout when the list is missing or is not a JSON object.

    Raises:
        SystemExit: 2, for a word or flag that does not go with --unstamped, or no list named.

    """
    flags = parse_flags(words, ["--withheld"], [UNSTAMPED])
    errors = flags.errors + [f"unrecognized argument: {word}" for word in flags.rest]
    named = flags.first("--withheld", "")
    if not errors and not named:
        errors.append("--withheld is required")
    if errors:
        warn(USAGE)
        warn("nemik-exports: error: " + "; ".join(errors))
        raise SystemExit(BAD_USAGE)
    try:
        line = unstamped(Path(named).read_text(encoding="utf-8"))
    except OSError as error:
        return _refused(f"withheld list {named}: {error}")
    except ValueError as error:
        return _refused(f"withheld list {named}: {error}")
    say(line)
    return 0


class Options:
    """The parsed command line."""

    root: Path
    withheld: str
    out: str

    def __init__(self, root: Path, withheld: str, out: str) -> None:
        """Hold the three."""
        self.root = root
        self.withheld = withheld
        self.out = out


def read_options(words: list[str]) -> Options:
    """Read the command line, printing the usage or what is wrong with it.

    Args:
        words: The words after the program name.

    Returns:
        The options, the two required ones not empty.

    Raises:
        SystemExit: 0 after --help, 2 for a word or flag it does not know, a flag with no value, or
            a required one that is missing or empty.

    """
    flags = parse_flags(words, VALUED, ["--help", UNSTAMPED])
    if flags.has("--help") or "-h" in flags.rest:
        say(USAGE)
        raise SystemExit(0)
    options = Options(
        Path(flags.first("--root", str(default_root()))),
        flags.first("--withheld", ""),
        flags.first("--out", ""),
    )
    errors = list(flags.errors)
    errors += [f"unrecognized argument: {word}" for word in flags.rest]
    # An unnamed and an empty path are refused alike: Path("") is the working directory
    if not errors and not options.withheld:
        errors.append("--withheld is required")
    if not errors and not options.out:
        errors.append("--out is required")
    if errors:
        warn(USAGE)
        warn("nemik-exports: error: " + "; ".join(errors))
        raise SystemExit(BAD_USAGE)
    return options


def _refused(why: str) -> int:
    warn(f"ERROR: {why}")
    return CANNOT_RUN


def export(words: list[str]) -> int:
    """Write <repo>.json under --out for every repo under --root.

    Args:
        words: The words after the program name.

    Returns:
        0, or 7 when luthen's list is missing or unreadable, with nothing written (nemik:W3167).
        --help and a bad command line leave through SystemExit, with 0 and 2. With --unstamped it
        is print_unstamped's.

    """
    if UNSTAMPED in words and "--help" not in words:
        return print_unstamped(words)
    args = read_options(words)
    out = Path(args.out)
    # Two clauses, as the pinned Codon reads no tuple of exceptions
    try:
        refs = load(Path(args.withheld))
    except OSError as error:
        return _refused(str(error))
    except WithheldError as error:
        return _refused(str(error))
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
    return export(command_line())
