# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W131 (luthen-observability:W190): a waypoint's WV:1 vector -> a priority band.

mtools stores and validates the vector (mikemol.pathsforward.vector, mtools:W248); nemik owns the
band table (data/bands.toml) and everything built on it: rank composition (W132) and the ordering
guarantees `nemik-rank --check` enforces (W133). The vector is parsed only by mtools' parser.
"""

from __future__ import annotations

from mikemol.pathsforward.model import RefusedError
from mikemol.pathsforward.vector import parse

from nemik.bandsdata import GATE, ORDER, RULES, TAG, UNMATCHED, UNSCORED
from nemik.packaged import files
from nemik.tomlreader import loads as loads_toml


def packaged_bands() -> Bands:
    """Build the packaged band table from nemik.bandsdata, which a test holds equal to bands.toml.

    Returns:
        The bands as load_bands() reads them from the packaged TOML, with no TOML parse.

    """
    rules = {
        b: tuple({m: frozenset(v) for m, v in r.items()} for r in RULES.get(b, []))
        for b in ORDER
    }
    tags = tuple((b, TAG[b]) for b in ORDER if b in TAG)
    return Bands(tuple(ORDER), rules, UNSCORED, UNMATCHED).tagged(tags, tuple(GATE))


class Bands:
    """The urgency bands from bands.toml: their order, the rules for each and the two fallbacks.

    Read-only once made: `tagged`, `watching` and `chained` each give a copy with their part set.
    """

    order: tuple[str, ...]
    rules: dict[str, tuple[dict[str, frozenset[str]], ...]]
    unscored: str
    unmatched: str
    # the `file:<ratchet>` tags of the ratchets the repo being ranked is behind on (nemik:W993)
    behind: frozenset[str]
    # nemik:W2039: (band, touches tag) pairs from bands.toml's [tag] table. A card whose owner
    # tagged it so is in that band (gate-repair and velocity), so no tag name is hard-coded.
    tags: tuple[tuple[str, str], ...]
    # nemik:W2039: the bands bands.toml's `gate` key makes a strict first tier of a repo's ranking,
    # above band and weight, so within a repo a card in one outranks every other.
    gate: tuple[str, ...]
    # nemik:W2212: each open card a gate-repair card waits on, directly or through other cards, with
    # the gate-repair card(s) it is on the chain of, as (`repo:W<n>`, roots) pairs: a repair that
    # waits behind them cannot land, so they take the gate band, and an audit sees the path.
    chain: tuple[tuple[str, tuple[str, ...]], ...]

    def __init__(
        self,
        order: tuple[str, ...],
        rules: dict[str, tuple[dict[str, frozenset[str]], ...]],
        unscored: str,
        unmatched: str,
    ) -> None:
        """Hold the order, the rules and the fallbacks, with no tag, gate, ratchet or chain."""
        self.order = order
        self.rules = rules
        self.unscored = unscored
        self.unmatched = unmatched
        self.behind = frozenset()
        self.tags = ()
        self.gate = ()
        self.chain = ()

    def __eq__[T](self, other: T) -> bool:
        """Say whether two sets of bands are the same.

        Returns:
            True when `other` is a Bands with every field equal.

        """
        return (
            isinstance(other, Bands)
            and self.order == other.order
            and self.rules == other.rules
            and self.unscored == other.unscored
            and self.unmatched == other.unmatched
            and self.behind == other.behind
            and self.tags == other.tags
            and self.gate == other.gate
            and self.chain == other.chain
        )

    def __hash__(self) -> int:
        """Hash the bands' names, which equal bands share.

        Returns:
            The hash of the order as one string.

        """
        return hash("|".join(self.order))

    def rank(self, band: str) -> int:
        """0 is most urgent.

        Returns:
            The band's position in the declared order.

        """
        return self.order.index(band)

    def _copy(self) -> Bands:
        """Copy the bands, for one of the three below to set its part of.

        Returns:
            Equal bands that are another object.

        """
        made = Bands(self.order, self.rules, self.unscored, self.unmatched)
        made.behind = self.behind
        made.tags = self.tags
        made.gate = self.gate
        made.chain = self.chain
        return made

    def tagged(self, tags: tuple[tuple[str, str], ...], gate: tuple[str, ...]) -> Bands:
        """Say which bands a tag puts a card in, and which of them are a gate.

        Returns:
            These bands with the two set.

        """
        made = self._copy()
        made.tags = tags
        made.gate = gate
        return made

    def watching(self, behind: frozenset[str]) -> Bands:
        """Say which ratchets the repo being ranked is behind on.

        Returns:
            These bands with the behind tags set, so a card that pays one down takes velocity.

        """
        made = self._copy()
        made.behind = behind
        return made

    def chained(self, chain: tuple[tuple[str, tuple[str, ...]], ...]) -> Bands:
        """Say which cards a gate-repair card waits on (nemik:W2212).

        Returns:
            These bands with the chain set, so each of those cards takes the gate band.

        """
        made = self._copy()
        made.chain = chain
        return made


def _table(value: object) -> dict[str, object]:
    """Read a TOML value as a table, or an empty one when it is anything else.

    Returns:
        The table's entries, keyed by string.

    """
    return {str(k): v for k, v in value.items()} if isinstance(value, dict) else {}


def _tables(value: object) -> list[dict[str, object]]:
    """Read a TOML value as an array of tables, or an empty list when it is anything else.

    Returns:
        One table per element.

    """
    return [_table(v) for v in value] if isinstance(value, list) else []


def _strings(value: object) -> list[str]:
    """Read a TOML value as an array of strings, or an empty list when it is anything else.

    Returns:
        One string per element.

    """
    return [str(v) for v in value] if isinstance(value, list) else []


def _text(value: object) -> str | None:
    """Read an optional TOML string.

    Returns:
        The value as a string, or None when it is absent.

    """
    return None if value is None else str(value)


def _rule(value: dict[str, object]) -> dict[str, frozenset[str]]:
    """Read one rule table: each metric to the set of values it allows.

    Returns:
        The rule, keyed by metric.

    """
    return {m: frozenset(_strings(v)) for m, v in value.items()}


def load_bands(text: str | None = None) -> Bands:
    """Read the band rules from bands.toml: the order, each band's rules and the two fallbacks.

    Args:
        text: The TOML text to read; None reads the packaged bands.toml.

    Returns:
        The bands, with each band's rules as tuples of method to frozenset of values.

    Raises:
        ValueError: when unscored or unmatched names a band that is not in order, or the file
            holds a band that is not in order.

    """
    if text is None:
        return packaged_bands()
    parsed: object = loads_toml(text)
    d = _table(parsed)
    order = tuple(_strings(d["order"]))
    listed = _table(d.get("band"))
    rules = {b: tuple(_rule(r) for r in _tables(listed.get(b))) for b in order}
    for key in ("unscored", "unmatched"):
        if d[key] not in order:
            msg = f"bands.toml: {key} = {d[key]!r} is not in order"
            raise ValueError(msg)
    stray = set(listed) - set(order)
    if stray:
        msg = f"bands.toml: bands {sorted(stray)} are not in order"
        raise ValueError(msg)
    declared = _table(d.get("tag"))
    unknown = set(declared) - set(order)
    if unknown:
        msg = f"bands.toml: [tag] names bands {sorted(unknown)} that are not in order"
        raise ValueError(msg)
    tags = tuple((b, str(declared[b])) for b in order if b in declared)
    gate = tuple(_strings(d.get("gate")))
    outside = set(gate) - set(order)
    if outside:
        msg = f"bands.toml: gate names bands {sorted(outside)} that are not in order"
        raise ValueError(msg)
    found = Bands(order, rules, str(d["unscored"]), str(d["unmatched"]))
    return found.tagged(tags, gate)


def band(vector: str | None, bands: Bands) -> tuple[str, str]:
    """(band, why) for a vector; why is 'unscored', 'invalid: ...', 'unmatched' or the rule matched.

    Returns:
        (band, why): the unscored band for a missing or invalid vector, the first band whose
        rule matches, else the unmatched band.

    """
    if not vector:
        return bands.unscored, "unscored"
    try:
        values = parse(vector)
    except RefusedError as e:
        # mtools' --check reports the bad vector to its owner; here it ranks as unscored, visibly.
        return bands.unscored, f"invalid: {e}"
    for b in bands.order:
        for rule in bands.rules[b]:
            if _matches(values, rule):
                return b, "/".join(
                    f"{m}:{'|'.join(sorted(a))}" for m, a in rule.items()
                )
    return bands.unmatched, "unmatched"


# nemik:W1077: a card whose owner tagged it `touches: velocity` is in the velocity band, which
# bands.toml lists above critical: the operator's order (host 695f3e0a line 100702) is that velocity
# work comes before the work it carries. The owner's tag is the declaration, so nemik keeps no list.
VELOCITY = "velocity"


def tagged_band(
    b: str,
    why: str,
    touches: set[str],
    behind: frozenset[str] = frozenset(),
    tags: tuple[tuple[str, str], ...] = (),
) -> tuple[str, str]:
    """Move a card into a band its owner tagged, or into velocity when it pays a behind ratchet.

    A paydown card is tagged `file:<the ratchet file>` (the fleet loop prompt), and a repo behind
    its required fall is owed that paydown ahead of feature work (operator 2026-10-24, host
    695f3e0a lines 92679 and 93406), beside velocity and not above it (line 100702): nemik:W993.
    The tagged bands are the ones bands.toml's [tag] table declares, most urgent first (nemik:W2039:
    the gate-repair band above velocity); velocity's own tag always counts, after the declared
    ones, so a [tag] table that omits it does not switch velocity off (nemik:W2045).

    Args:
        b: The band the card's vector gave.
        why: Why it gave that band.
        touches: The card's touches.
        behind: The `file:<ratchet>` tags of the ratchets its repo is behind on.
        tags: The (band, touches tag) pairs bands.toml declares, in band order.

    Returns:
        (band, why) for the first declared tag the touches carry, or (velocity, why) for a behind
        ratchet's file tag; otherwise the band and why given.

    """
    declared = list(tags)
    if not any(band == VELOCITY for band, _ in tags):
        declared.append((VELOCITY, VELOCITY))
    for tagged, tag in declared:
        if tag in touches:
            return tagged, f"touches {tag}"
    for tag in sorted(touches):
        file = tag.removesuffix("!w")
        if file in behind:
            return VELOCITY, f"pays down {file}, which is behind"
    return b, why


def _matches(values: dict[str, str], rule: dict[str, frozenset[str]]) -> bool:
    """Say whether a rule matches: every metric it names has one of the listed values.

    Returns:
        True when every metric the rule names has one of its listed values.

    """
    return all(values[m] in allowed for m, allowed in rule.items())


class Policy:
    """An item class that blocks the ready items sharing a surface with its open members (W133)."""

    name: str
    tag: str | None
    rules: tuple[dict[str, frozenset[str]], ...]
    # nemik:W138 (luthen's letter, section 3): when set, only dependents carrying one of these
    # touches tags are blocked ("no tenant-facing rollout while a trust-boundary item is open");
    # empty blocks every dependent on a shared surface, as W133 did.
    only: frozenset[str]

    def __init__(
        self,
        name: str,
        tag: str | None,
        rules: tuple[dict[str, frozenset[str]], ...],
        only: frozenset[str] = frozenset(),
    ) -> None:
        """Hold the class's name, tag and rules, and the tags it is limited to."""
        self.name = name
        self.tag = tag
        self.rules = rules
        self.only = only

    def blocks(self, touches: set[str]) -> bool:
        """Whether a dependent with these touches is in the class's scope at all.

        Returns:
            True when the class has no `only` tags or the touches carry one of them.

        """
        return not self.only or bool(self.only & touches)

    def member(self, vector: str | None, touches: set[str]) -> bool:
        """In the class when it carries the tag, or its vector matches one of the rules.

        Returns:
            True for a card tagged with the class, or whose valid vector matches a rule.

        """
        if self.tag is not None and self.tag in touches:
            return True
        try:
            values = parse(vector) if vector else None
        except RefusedError:
            values = (
                None  # an invalid vector is unscored (band()); it proves no membership
            )
        return values is not None and any(_matches(values, r) for r in self.rules)


class Guarantees:
    """The bands.toml guarantee: the floor band and the policies that block shared surfaces."""

    floor: str | None
    policies: tuple[Policy, ...]

    def __init__(self, floor: str | None, policies: tuple[Policy, ...]) -> None:
        """Hold the floor and the policies."""
        self.floor = floor
        self.policies = policies


def load_guarantees(text: str | None = None, bands: Bands | None = None) -> Guarantees:
    """Read [guarantee] and [[policy]] from bands.toml (nemik:W133); `text` overrides it.

    Returns:
        The floor band (or None) and one Policy per [[policy]] table.

    Raises:
        ValueError: guarantee.floor names a band that is not in the declared order.

    """
    if text is None:
        text = files("nemik.data").joinpath("bands.toml").read_text()
    bands = bands or load_bands(text)
    parsed: object = loads_toml(text)
    d = _table(parsed)
    floor = _text(_table(d.get("guarantee")).get("floor"))
    if floor is not None and floor not in bands.order:
        msg = f"bands.toml: guarantee.floor = {floor!r} is not in order"
        raise ValueError(msg)
    policies = tuple(
        Policy(
            str(p["class"]),
            _text(p.get("tag")),
            tuple(_rule(r) for r in _tables(p.get("vector"))),
            frozenset(_strings(p.get("only"))),
        )
        for p in _tables(d.get("policy"))
    )
    return Guarantees(floor, policies)


class Weights:
    """The edge weights of rank-weights.toml: one per class of downstream card.

    Treat them as read-only: the hash reads every field.
    """

    local: int
    peer: int
    peer_blocked: int
    operator: int

    def __init__(
        self, local: int, peer: int, peer_blocked: int, operator: int = 0
    ) -> None:
        """Hold the four weights."""
        self.local = local
        self.peer = peer
        self.peer_blocked = peer_blocked
        self.operator = operator

    def __eq__[T](self, other: T) -> bool:
        """Say whether two sets of weights are the same.

        Returns:
            True when `other` is a Weights with the same four numbers.

        """
        return (
            isinstance(other, Weights)
            and self.local == other.local
            and self.peer == other.peer
            and self.peer_blocked == other.peer_blocked
            and self.operator == other.operator
        )

    def __hash__(self) -> int:
        """Hash the four weights, so equal ones hash alike.

        Returns:
            The hash of the numbers as one string.

        """
        return hash(f"{self.local}|{self.peer}|{self.peer_blocked}|{self.operator}")


def load_weights(text: str | None = None) -> Weights:
    """Read the edge weights; `text` overrides the packaged file (for tests).

    `operator` (nemik:W249) is the demand an operator ask injects as a source in the flow model; a
    text that does not name it weighs an ask nothing beyond its class.

    Returns:
        The local, peer, peer_blocked and operator weights; operator is 0 when the
        text omits it.

    """
    if text is None:
        text = files("nemik.data").joinpath("rank-weights.toml").read_text()
    data: dict[str, object] = loads_toml(text)
    return Weights(
        local=int(str(data["local"])),
        peer=int(str(data["peer"])),
        peer_blocked=int(str(data["peer_blocked"])),
        operator=int(str(data.get("operator", 0))),
    )
