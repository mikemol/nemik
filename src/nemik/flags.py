# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2044: one typed command-line flag reader that compiles under Codon, in place of argparse.

argparse is a Codon wall for every CLI shell (`docs/codon-walls.md`), and moving a shell into a new
`*_cli` module only moves the wall into a new failing row. This reads the shapes nemik's CLIs use:
`--name value`, `--name=value`, a repeated valued flag, a switch with no value, and positional
words. A flag it was not told about, and a valued flag with no value after it, are named in
`errors` and never dropped: the caller prints them and exits 2, as argparse did. A value that is
itself a `--flag` is not taken as the value (`--root --repo a` is "--root: expected one
argument"). Two differences from argparse are deliberate: a bare `--` is unrecognized (argparse
ends option parsing there), and an abbreviation (`--rep` for `--repo`) is refused where argparse
accepts it, so a caller that took abbreviations must spell the flag out. It is a plain
class and plain loops, which the pinned Codon compiles (probed 2026-11-25, `sys.argv` through the
reader). Typed conversion (a Path, an int) stays with the caller, one `Flags.first` away.

THERE ARE TWO READERS HERE, and they differ on an abbreviation. `parse_flags`, described above,
refuses it. `read` takes it, for nemik-work and nemik-ask alone: each has a test that holds it to
the argparse parser it once had, line by line, so whoever calls them sees no difference, and it
ends the program where argparse would (nemik:W2528). A new command takes `parse_flags`.
"""

import sys

PREFIX = "--"
SEPARATOR = "="


def command_line() -> list[str]:
    """Read the process's own command line.

    Returns:
        The words after the program name.

    """
    return sys.argv[1:]


class Flags:
    """What one command line said."""

    values: dict[str, list[str]]
    switches: list[str]
    rest: list[str]
    errors: list[str]

    def __init__(
        self,
        values: dict[str, list[str]],
        switches: list[str],
        rest: list[str],
        errors: list[str],
    ) -> None:
        """Hold the four parts of a parsed command line."""
        self.values = values
        self.switches = switches
        self.rest = rest
        self.errors = errors

    def first(self, name: str, default: str) -> str:
        """Read one valued flag.

        Returns:
            The last value given for name (argparse keeps the last), else default.

        """
        given = self.values.get(name, [])
        return given[-1] if given else default

    def every(self, name: str) -> list[str]:
        """Read a repeatable valued flag.

        Returns:
            Every value given for name, in order; empty when it was not given.

        """
        return self.values.get(name, [])

    def has(self, name: str) -> bool:
        """Say whether a switch was given.

        Returns:
            True when the switch name appeared.

        """
        return name in self.switches


def _split(word: str) -> tuple[str, str, bool]:
    """Split `--name=value` at its first equals sign.

    Returns:
        (name, value, whether a value was attached); a word with no equals sign is all name.

    """
    at = word.find(SEPARATOR)
    if word.startswith(PREFIX) and at >= 0:
        return word[:at], word[at + 1 :], True
    return word, "", False


def spread(argv: list[str], name: str) -> list[str]:
    """Write a flag that takes several words as one flag per word, for parse_flags (nemik:W1809).

    `--name a b` becomes `--name a --name b`, as argparse's `nargs="+"` reads it; the words end at
    the next one that starts with a dash. A glued value (`--name=a`) takes that value alone. Given
    twice, the flag keeps the words of both, where argparse kept the last's: the third deliberate
    difference.

    Args:
        argv: The words after the program name.
        name: The flag, spelled with its dashes.

    Returns:
        The same command line, each of the flag's words after its own flag.

    """
    out: list[str] = []
    taking = False
    first = False
    for word in argv:
        if word.startswith("-") and len(word) > 1:
            taking = word == name
            first = taking
        elif taking and not first:
            out.append(name)
        else:
            first = False
        out.append(word)
    return out


def parse_flags(argv: list[str], valued: list[str], switches: list[str]) -> Flags:
    """Read a command line against the flags a CLI declares.

    Args:
        argv: The words after the program name.
        valued: The flags that take one value, each spelled with its dashes.
        switches: The flags that take none.

    Returns:
        The values by flag, the switches given, the positional words and the errors.

    """
    values: dict[str, list[str]] = {}
    given: list[str] = []
    rest: list[str] = []
    errors: list[str] = []
    i = 0
    while i < len(argv):
        name, value, attached = _split(argv[i])
        if name in valued:
            if not attached:
                if i + 1 >= len(argv) or argv[i + 1].startswith(PREFIX):
                    # a forgotten value must not eat the next flag (argparse refuses it too)
                    errors.append(f"{name}: expected one argument")
                    i += 1
                    continue
                i += 1
                value = argv[i]
            values.setdefault(name, []).append(value)
        elif name in switches:
            if attached:
                errors.append(f"{name}: takes no argument")
            else:
                given.append(name)
        elif name.startswith(PREFIX):
            errors.append(f"unrecognized argument: {name}")
        else:
            rest.append(argv[i])
        i += 1
    return Flags(values, given, rest, errors)


# nemik:W2528: what follows reads a command line as argparse does, abbreviations and all, for the
# commands whose callers had them from argparse (nemik-work, nemik-ask)
HELP = "--help"
USAGE_ERROR = 2


def usage_error(usage: str, program: str, message: str) -> int:
    """Print the usage and what is wrong on standard error.

    Returns:
        The exit status of a command line that cannot be read, for the caller to exit with.

    """
    sys.stderr.write(f"{usage}\n{program}: error: {message}\n")
    return USAGE_ERROR


def _in_full(arg: str, names: list[str]) -> str:
    """Find the flag an option argument means, its value left off.

    Returns:
        The one of `names` that it is, or is the start of; empty for none, and for several.

    """
    if arg == "-h":
        return HELP
    name = arg.partition(SEPARATOR)[0]
    if name in names:
        return name
    found = [n for n in names if arg.startswith(PREFIX) and n.startswith(name)]
    return found[0] if len(found) == 1 else ""


def _is_word(arg: str) -> bool:
    # a lone dash is a word, by custom the standard input
    return not arg.startswith("-") or arg == "-"


def _wrong(arg: str, flag: str, switches: list[str], given: str, value: str) -> str:
    """Say what is wrong with one option argument, in argparse's words.

    Args:
        arg: The argument as it stands.
        flag: The flag it means, or empty.
        switches: The flags that take no value.
        given: The equals sign when a value came with it, else empty.
        value: That value.

    Returns:
        The complaint, or nothing.

    """
    if not flag:
        return f"unrecognized arguments: {arg}"
    if flag in switches:
        told = f"argument {flag}: ignored explicit argument {value!r}"
        return told if given else ""
    return "" if given else f"argument {flag}: expected one argument"


def read(
    argv: list[str], valued: list[str], switches: list[str], usage: str, program: str
) -> Flags:
    """Read a command line as argparse does, and end the program where argparse would.

    A flag may be cut to a start that no other has, and -h is --help. A bare -- ends the flags: it
    and all that follows are in `rest`, for the caller to take or refuse.

    Args:
        argv: The words after the program name.
        valued: The flags that take one value, each spelled with its dashes.
        switches: The flags that take none; --help is known without being named.
        usage: The usage line.
        program: The program's name, as its errors begin.

    Returns:
        The values by flag, the switches given and the positional words; `errors` is empty.

    Raises:
        SystemExit: 0 after the usage for --help, 2 for a flag that is unknown, or is several, or
            lacks its value, or is given one it does not take.

    """
    values: dict[str, list[str]] = {}
    switched: list[str] = []
    rest: list[str] = []
    at = 0
    while at < len(argv):
        arg = argv[at]
        at += 1
        if arg == PREFIX:
            rest.extend(argv[at - 1 :])
            break
        if _is_word(arg):
            rest.append(arg)
            continue
        flag = _in_full(arg, [*valued, *switches, HELP])
        if flag == HELP:
            sys.stdout.write(f"{usage}\n")
            raise SystemExit(0)
        _, given, value = arg.partition(SEPARATOR)
        if flag in valued and not given and at < len(argv) and _is_word(argv[at]):
            given, value = SEPARATOR, argv[at]
            at += 1
        wrong = _wrong(arg, flag, switches, given, value)
        if wrong:
            raise SystemExit(usage_error(usage, program, wrong))
        if flag in switches:
            switched.append(flag)
        else:
            values.setdefault(flag, []).append(value)
    return Flags(values, switched, rest, [])
