# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2355, W2356: the gate-repair rule is one text in two files, held together by a test.

bands.toml says what the `gate-repair` tag admits in comment lines, and skills/nemik/SKILL.md says
it to every session. TOML comments are discarded by the parser, so no other test sees them; this
reads both files as text and requires the whole paragraph in each, from its first sentence to its
last, to EQUAL the shared sentences joined (whitespace and comment marks aside): a sentence changed,
added or dropped in one file and not the other fails here. It also requires the [tag] table and the
gate key to still declare gate-repair, and every tag in the table to be named in the skill.
"""

from pathlib import Path

from nemik.score import load_bands

ROOT = Path(__file__).parent.parent
BANDS = ROOT / "src" / "nemik" / "data" / "bands.toml"
SKILL = ROOT / "skills" / "nemik" / "SKILL.md"
# the first words of the comment that follows the paragraph in bands.toml
NEXT_COMMENT = "Host reach across a trust boundary"

ADMITS = (
    "A card earns `gate-repair` when landing it repairs a gate that is red or blocked now, "
    "in its own repo, and the card names the witness in its evidence (not in the `--witness` "
    "query field): the open card that records the red or blocked gate, or a measured "
    "recurrence."
)
NOT_ADMITS = (
    "It does not admit a repair of gate machinery while no gate is red or blocked (that is "
    "ordinary work, or `velocity` if it speeds the gate), a card that is merely important, or "
    "a card a gate repair waits on (the chain lifts those)."
)
LIFTS = (
    "The tag lifts the card above `velocity`, above every priority band and above any weight in "
    "its repo, and it lifts every open card the tagged card waits on, through any number of "
    "`blocked_on` edges and into other repos, so a false tag or a false edge under a tagged "
    "card lifts them all; the chain stops at a done card, and an `enables` edge lifts nothing."
)
ROUND = (
    "The round still pins working cards and fills only the room they leave, so a ready tagged "
    "card can come first in the order and not be in the round; marking it working pins it into "
    "the next published round."
)
WRITER = (
    "`--update W<n> --touches ...` REPLACES the card's whole touches list, so give every tag "
    "the card keeps; the card's evidence is the record of the tag: write the witness in it when "
    "the tag is taken and the reason when it is removed."
)
REMOVE = "Remove the tag when the gate is green again or the repair has landed."
DEFECT = "A false tag is a defect, not a preference."
ITEM = (
    "`nemik-rank REPO --item repo:W<n>` names the band and the reason a card is in it."
)
# a limit of another repo's tool is not in the rule: it would be false here on the day it is mended
SHARED = [ADMITS, NOT_ADMITS, LIFTS, ROUND, WRITER, REMOVE, DEFECT, ITEM]
PARAGRAPH = " ".join(SHARED)


def _plain(text: str) -> str:
    """Collapse runs of whitespace to one space.

    Returns:
        The text on one line.

    """
    return " ".join(text.split())


def _bands_paragraph() -> str:
    """Read the comment paragraph of bands.toml, from its first shared sentence to its last.

    Returns:
        The comment lines joined, without their marks, from ADMITS to the next comment.

    """
    lines = [
        line.lstrip("# ")
        for line in BANDS.read_text(encoding="utf-8").splitlines()
        if line.startswith("#")
    ]
    text = _plain(" ".join(lines))
    return text[text.index(ADMITS) : text.index(NEXT_COMMENT)].strip()


def _skill_paragraph() -> str:
    """Read the skill's paragraph, from its first shared sentence to the end of its line.

    Returns:
        The tail of the one line that holds ADMITS, whitespace collapsed.

    """
    lines = SKILL.read_text(encoding="utf-8").splitlines()
    line = next(line for line in lines if ADMITS in line)
    return _plain(line[line.index(ADMITS) :])


def test_the_paragraph_is_the_same_in_bands_toml_and_the_skill() -> None:
    """Each file's paragraph EQUALS the shared sentences: not merely contains them.

    MUTANT: changing, adding or dropping a sentence in either file alone fails here, a
    contradicting sentence added to the skill included.
    """
    assert _bands_paragraph() == PARAGRAPH
    assert _skill_paragraph() == PARAGRAPH


def test_the_skill_counts_the_shared_sentences_it_says_it_shares() -> None:
    """The skill says how many sentences follow, and that is the number the test holds."""
    words = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight"]
    skill = SKILL.read_text(encoding="utf-8")
    assert f"The {words[len(SHARED)]} sentences below" in skill


def test_bands_toml_still_declares_gate_repair_as_a_tag_and_a_gate() -> None:
    """The rule is about a tag and a tier that must exist: removing either fails here.

    MUTANT: gate-repair dropped from [tag], or `gate = []`, leaves the prose describing nothing.
    """
    bands = load_bands()
    assert ("gate-repair", "gate-repair") in bands.tags
    assert "gate-repair" in bands.gate


def test_every_tag_bands_toml_declares_is_named_in_the_skill() -> None:
    """A tag the [tag] table declares must be taught: gate-repair and velocity both."""
    skill = SKILL.read_text(encoding="utf-8")
    tags = load_bands().tags
    assert tags
    for _, tag in tags:
        assert f"`{tag}`" in skill, tag
