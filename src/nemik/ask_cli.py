# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W587: nemik-ask, file an ask: mint the filer's waypoint, then write the entry citing it.

    nemik-ask --filer life --to mtools --slug ask-x-does-y --claim "x does not do y"     (dry run)
    nemik-ask --filer life --to mtools --slug ask-x-does-y --claim "..." --apply

The waypoint is minted in the FILER's queue through the one writer (`mikemol-paths-forward --add`,
then blocked on the owner), never by editing the file. Only then is the entry written to the floor
inbox with `waypoint = {<filer>:W<n>}`, because summit's place_intake refuses a pointer to a card
that is absent. The result is checked: the entry must be on the floor after writing.

nemik:W943: after filing, the same ask is printed as an ActivityStreams Offer addressed to the
owner (nemik.ask.offer), so a peer outside summit's tooling can read it. Nothing else is written:
summit's inbox takes bib letters only.

nemik:W2164 (codon paydown): the command line is read by nemik.flags and the tools' location is an
Env, as nemik.work does (W2125, W2126): argparse and the CPython-only shim's tempfile were the walls
this module reached. The CPython entry that fills the Env is nemik.shims.ask_cli.
"""

import sys
from pathlib import Path

from nemik.ask import blocked_on, braces_balanced, entry, offer, slug_ok, title
from nemik.flags import read, usage_error
from nemik.work import Env, run_writer

PROGRAM = "nemik-ask"
DEFAULT_FLOOR = Path.home() / "github" / "summit" / "floor" / "inbox"
USAGE = (
    "usage: nemik-ask [-h] --filer FILER --to TO --slug SLUG --claim CLAIM "
    "[--owner-card OWNER_CARD] [--title TITLE] [--next NEXT] [--caused-by REF] "
    "[--state STATE] [--floor FLOOR] [--apply]"
)
VALUE_OPTIONS = (
    "--filer",
    "--to",
    "--slug",
    "--claim",
    "--owner-card",
    "--title",
    "--next",
    "--caused-by",
    "--state",
    "--floor",
)
REQUIRED = ("--filer", "--to", "--slug", "--claim")


class Options:
    """The parsed command line of nemik-ask (nemik:W2164)."""

    filer: str
    to: str
    slug: str
    claim: str
    owner_card: str
    card_title: str
    next_step: str
    caused_by: str
    state: Path
    floor: Path
    apply: bool

    def __init__(self) -> None:
        """Start with the defaults: nothing given, the queue file here, the summit floor."""
        self.filer = ""
        self.to = ""
        self.slug = ""
        self.claim = ""
        self.owner_card = ""
        self.card_title = ""
        self.next_step = ""
        self.caused_by = ""
        self.state = Path(".claude/paths-forward.json")
        self.floor = DEFAULT_FLOOR
        self.apply = False


def parse(argv: list[str]) -> Options:
    """Read the command line of nemik-ask as argparse did, by nemik.flags (nemik:W2164, W2528).

    The four required options (--filer, --to, --slug, --claim), --owner-card, --title, --next,
    --caused-by (nemik:W2527), --state, --floor, --apply and -h. A bare -- is refused with whatever
    follows it: there is no positional for it to release (argparse of Python 3.14 reports it as
    unrecognized).

    Args:
        argv: The arguments after the program name.

    Returns:
        The parsed options.

    Raises:
        SystemExit: 0 after the usage for -h, 2 for a missing option, an extra argument or a bad
            option.

    """
    flags = read(argv, list(VALUE_OPTIONS), ["--apply"], USAGE, PROGRAM)
    missing = [name for name in REQUIRED if name not in flags.values]
    if missing:
        wrong = f"the following arguments are required: {', '.join(missing)}"
        raise SystemExit(usage_error(USAGE, PROGRAM, wrong))
    if flags.rest:
        wrong = f"unrecognized arguments: {' '.join(flags.rest)}"
        raise SystemExit(usage_error(USAGE, PROGRAM, wrong))
    out = Options()
    out.filer = flags.first("--filer", "")
    out.to = flags.first("--to", "")
    out.slug = flags.first("--slug", "")
    out.claim = flags.first("--claim", "")
    out.owner_card = flags.first("--owner-card", "")
    out.card_title = flags.first("--title", "")
    out.next_step = flags.first("--next", "")
    out.caused_by = flags.first("--caused-by", "")
    out.state = Path(flags.first("--state", str(out.state)))
    out.floor = Path(flags.first("--floor", str(out.floor)))
    out.apply = flags.has("--apply")
    return out


def _refusal(slug: str, claim: str, target: Path) -> str:
    """Say what is wrong with the request, or nothing.

    Args:
        slug: The proposed key.
        claim: The ask's text.
        target: The floor file it would be written to.

    Returns:
        A one-line reason, empty when the request is fine.

    """
    if not slug_ok(slug):
        return f"slug {slug!r} must be lowercase letters, digits and hyphens"
    if not claim.strip():
        return "the claim is empty"
    if not braces_balanced(claim):
        return "the claim's braces do not balance, so it cannot sit in a BibTeX field"
    if target.exists():
        return (
            f"{target} already exists: pick another slug, never overwrite a filed ask"
        )
    return ""


def next_step(args: Options, symbol: str, wait: str) -> str:
    """Word the minted card's next step, the filer's own unless one was given.

    Args:
        args: The parsed command line.
        symbol: The minted waypoint's symbol.
        wait: What the card waits on.

    Returns:
        The --next text, or a default that says what is waited on and cites the filer's card so
        the blocker can claim it (the nemik skill: a bare repo name gives the blocker nothing to
        cite).

    """
    if args.next_step:
        return args.next_step
    return (
        f"Wait for {wait}'s answer to the ask {args.slug} filed on the floor; "
        f"it cites {args.filer}:{symbol}, so the owner can claim it."
    )


def _mint(args: Options, card_title: str, wait: str, env: Env) -> tuple[int, str]:
    """Mint the filer's waypoint through the writer and block it on the owner.

    The card is complete at mint (resumes:W38): its title is the one given or the cut claim, it is
    caused by --caused-by when one is given, and it carries a next step.

    Args:
        args: The parsed command line (the queue file, --caused-by, --next).
        card_title: The waypoint's title.
        wait: What it waits on.
        env: Where the writer is installed.

    Returns:
        (0, the new symbol) on success, else (a non-zero status, why).

    """
    state = str(args.state)
    add = ["--state", state, "--add", card_title]
    if args.caused_by:
        add.extend(["--caused-by", args.caused_by])
    code, said = run_writer(add, env)
    symbol = said.split()[0] if said.split() else ""
    if code or not symbol.startswith("W"):
        return code or 1, f"the writer did not mint a card: {said}"
    block = ["--state", state, "--update", symbol, "--status", "blocked"]
    block.extend(["--blocked-on", wait, "--blocked-kind", "agent"])
    block.extend(["--next", next_step(args, symbol, wait)])
    code, said = run_writer(block, env)
    if code:
        return code, f"{symbol} was minted but not blocked: {said}"
    return 0, symbol


def main(argv: list[str], env: Env) -> int:
    """File an ask: mint the filer's waypoint, then write the floor entry.

    Args:
        argv: The arguments after the program name.
        env: Where the writer is installed.

    Returns:
        0 on success (or a dry run), 2 on a refused request, the writer's status if it failed.

    """
    args = parse(argv)
    target = args.floor / f"{args.slug}.bib"
    reason = _refusal(args.slug, args.claim, target)
    if reason:
        sys.stderr.write(f"nemik-ask: {reason}\n")
        return 2
    wait = blocked_on(args.to, args.owner_card)
    card_title = args.card_title or title(args.to, args.claim)
    if not args.apply:
        sys.stdout.write(
            f"would mint in {args.state}: {card_title!r}, blocked on {wait}"
            f" ({args.caused_by or 'no caused-by'})\n"
            f"next step: {next_step(args, 'W?', wait)}\n"
            f"would write {target}:\n{entry(args.slug, args.filer, args.to, args.claim, 'W?')}"
        )
        return 0
    code, symbol = _mint(args, card_title, wait, env)
    if code:
        sys.stderr.write(f"nemik-ask: {symbol}\n")
        return code
    target.write_text(
        entry(args.slug, args.filer, args.to, args.claim, symbol), encoding="utf-8"
    )
    if not target.exists():
        sys.stderr.write(f"nemik-ask: {target} is not there after writing\n")
        return 1
    sys.stdout.write(f"filed {args.filer}:{symbol} blocked on {wait}; entry {target}\n")
    sys.stdout.write(offer(args.slug, args.filer, args.to, args.claim, symbol))
    return 0
