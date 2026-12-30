# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""pendingdeliver: announce the cards the writer closed, once (nemik:W889, W546).

A card marked done by the writer, or dropped to residue, reaches its cross-repo waiters only if a
witness applied it. pending.closed_since lists the cards closed in the last few days from the
queues' own stamps; witnesses.deliver writes one letter per edge and its delivery record keeps a
rerun from writing it again. This joins the two. Run it from a timer as
`python -m nemik.pendingdeliver`, so no closed card is left unannounced. It is a module of its own
and not a flag of nemik-witnesses because it imports witnesses, which would make the flag circular.
"""

import sys
import time
from pathlib import Path

from nemik.clock import SECONDS_PER_DAY, iso_of
from nemik.flags import command_line, parse_flags
from nemik.pending import closed_since
from nemik.say import say, warn
from nemik.witnesses import deliver, queue_texts

DEFAULT_DAYS = 3
DAY = len("YYYY-MM-DD")
VALUED = ["--root", "--days"]
USAGE = (
    "usage: python -m nemik.pendingdeliver [--root ROOT] [--days DAYS]\n"
    "Write the letters owed for every card closed lately, one for each waiter, once.\n"
    "  --root ROOT  the folder that holds the repos (~/github)\n"
    "  --days DAYS  how many days back a closed card is still announced (3)"
)
BAD_USAGE = 2  # argparse's exit status for a command line it could not read


class Options:
    """The parsed command line."""

    root: Path
    days: int

    def __init__(self, root: Path, days: int) -> None:
        """Hold the two."""
        self.root = root
        self.days = days


def read_options(words: list[str]) -> Options:
    """Read the command line, before any letter is written.

    Args:
        words: The words after the program name.

    Returns:
        The options.

    Raises:
        SystemExit: 0 after --help, 2 for a word or flag it does not know, a flag with no value, or
            a number of days that is none.

    """
    flags = parse_flags(words, VALUED, ["--help"])
    if flags.has("--help") or "-h" in flags.rest:
        say(USAGE)
        raise SystemExit(0)
    errors = flags.errors + [f"unrecognized argument: {word}" for word in flags.rest]
    days = flags.first("--days", str(DEFAULT_DAYS))
    if not days.isdecimal():
        errors.append(f"--days: not a whole number: {days}")
    if errors:
        warn(USAGE)
        warn("nemik.pendingdeliver: error: " + "; ".join(errors))
        raise SystemExit(BAD_USAGE)
    return Options(Path(flags.first("--root", str(Path.home() / "github"))), int(days))


def since_day(now: int, days: int) -> str:
    """Name the first day that counts as lately.

    Args:
        now: The current moment, in unix seconds.
        days: How many days back a closed card is still announced.

    Returns:
        `YYYYMMDD` of the UTC day of `now` minus `days`.

    """
    return iso_of(now - days * SECONDS_PER_DAY)[:DAY].replace("-", "")


def sweep(root: Path, now: int, days: int = DEFAULT_DAYS) -> list[Path]:
    """Write the letters owed for every card closed in the last few days.

    Args:
        root: The fleet root, holding each repo's directory.
        now: The current moment, in unix seconds.
        days: How many days back a closed card is still announced.

    Returns:
        The letters written this run; none for an edge the delivery record already shows sent.

    """
    queues = queue_texts(root)
    today = iso_of(now)[:DAY]
    written: list[Path] = []
    for repo, symbol, outcome in closed_since(queues, since_day(now, days)):
        written.extend(deliver(root, queues, (repo, symbol), outcome, today))
    return written


def announce(words: list[str]) -> int:
    """Announce the recently closed cards and print each letter written.

    Args:
        words: The words after the program name.

    Returns:
        0. --help and a bad command line leave through SystemExit, with 0 and 2.

    """
    options = read_options(words)
    for letter in sweep(options.root, int(time.time()), options.days):
        say(f"LETTER {letter}")
    return 0


if __name__ == "__main__":
    sys.exit(announce(command_line()))
