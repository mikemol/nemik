# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W660: the image's test stage stamps the time before and after each long step.

Forgejo cancelled the image build 20:00 after each start and the run log could not say which step
it was in. Each long step now prints a UTC stamp when it starts and when it ends, so the next
cancelled run's log names the step.

nemik:W2955: the test stage text holds one `ENV TEST_SIZE=enormous` line before the pytest RUN.
That is a line in the stage text, not a reading of what pytest receives: a wrapper such as
`env -i` and a name split across lines are not held. A continuation line before the ENV and any
heredoc in the stage are refused, by a line-level scan and no parser.
"""

from pathlib import Path

import pytest
from cpuline import CPU_BY_SIZE

CONTAINERFILE = Path(__file__).resolve().parents[1] / "Containerfile"
SHIPPED = CONTAINERFILE.read_text(encoding="utf-8")
STAGE_HEAD = "FROM base AS test"
GATED_HEAD = "FROM base AS gated"
SIZE_LINE = "ENV TEST_SIZE=enormous"
PYTEST_RUN = 'RUN date -u +"test stage: pytest start'
TESTED = "touch /app/.tested"


def test_the_deps_and_pytest_steps_stamp_their_start_and_end() -> None:
    """Both long steps print a UTC stamp on entry and on exit."""
    text = CONTAINERFILE.read_text()
    for step in ("deps", "pytest"):
        for edge in ("start", "end"):
            assert f"test stage: {step} {edge} %FT%TZ" in text, f"{step} {edge}"


def test_the_pytest_step_is_stamped_around_the_run() -> None:
    """The stamps bracket pytest, and the tested marker is written after the end stamp."""
    text = CONTAINERFILE.read_text()
    start = text.index("pytest start")
    run = text.index(".venv/bin/pytest -q")
    end = text.index("pytest end")
    marker = text.index(TESTED)
    assert start < run < end < marker


def stage_lines(text: str) -> list[str]:
    """List the non-comment lines of the test stage, from its FROM line to the next FROM.

    Returns:
        The stripped lines after the stage head and before the next stage, comments dropped.

    """
    lines = [line.strip() for line in text.splitlines()]
    start = lines.index(STAGE_HEAD)
    stops = [i for i in range(start + 1, len(lines)) if lines[i].startswith("FROM ")]
    stop = stops[0] if stops else len(lines)
    return [x for x in lines[start + 1 : stop] if x and not x.startswith("#")]


def size_is_set_once_before_pytest(text: str) -> bool:
    """Say whether the test stage text sets TEST_SIZE once, as one named ENV line, before pytest.

    This is a line in the stage text and not what pytest receives. The word is scanned line by
    line in the stage: any other non-comment line that holds it, an earlier or later ENV, an ARG,
    a RUN that assigns it, refuses the text; so does a heredoc marker anywhere in the stage, and
    a line before the ENV that ends in a backslash, which would swallow the ENV into its
    instruction. The size's value is checked by the shipped-stage test, against cpuline.

    Returns:
        True when the only TEST_SIZE line in the stage is SIZE_LINE, ahead of the one pytest RUN.

    """
    lines = stage_lines(text)
    if any("<<" in line for line in lines):
        return False
    holders = [i for i, line in enumerate(lines) if "TEST_SIZE" in line]
    runs = [i for i, line in enumerate(lines) if line.startswith(PYTEST_RUN)]
    if len(holders) != 1 or len(runs) != 1:
        return False
    at = holders[0]
    if at > 0 and lines[at - 1].endswith("\\"):
        return False
    return lines[at] == SIZE_LINE and at < runs[0]


def test_the_shipped_test_stage_sets_the_enormous_size_once_before_pytest() -> None:
    """The one TEST_SIZE line of the stage is the named ENV, and its size is a cpuline key."""
    assert size_is_set_once_before_pytest(SHIPPED)
    assert SIZE_LINE.partition("=")[2] in CPU_BY_SIZE


REFUSED = {
    "the medium size": (SIZE_LINE, "ENV TEST_SIZE=medium"),
    "no setting": (SIZE_LINE + "\n", ""),
    "a second ENV after the first": (SIZE_LINE, SIZE_LINE + "\nENV TEST_SIZE=medium"),
    "a RUN that assigns it": (SIZE_LINE, SIZE_LINE + "\nRUN TEST_SIZE=medium true"),
    "an ARG of the same name": (SIZE_LINE, SIZE_LINE + "\nARG TEST_SIZE"),
    "a second pytest run": (
        PYTEST_RUN,
        PYTEST_RUN + ' %FT%TZ" && true\n' + PYTEST_RUN,
    ),
    "the ENV swallowed by a continuation": (SIZE_LINE, "RUN true \\\n" + SIZE_LINE),
    "a blank line between a continuation and the ENV": (
        SIZE_LINE,
        "RUN true \\\n\n" + SIZE_LINE,
    ),
    "a size that only starts like the right one": (
        SIZE_LINE,
        SIZE_LINE + "2",
    ),
    "no pytest run at all": (
        PYTEST_RUN,
        'RUN date -u +"test stage: other start',
    ),
    "a heredoc in the stage": (SIZE_LINE, SIZE_LINE + "\nRUN cat <<EOF\nEOF"),
}
ACCEPTED = {
    "a later stage sets its own size": (
        GATED_HEAD,
        GATED_HEAD + "\nENV TEST_SIZE=medium",
    ),
    "a line that only quotes the pytest RUN": (
        SIZE_LINE,
        SIZE_LINE + "\nLABEL note='" + PYTEST_RUN + "'",
    ),
    "an indented ENV": (SIZE_LINE, "    " + SIZE_LINE),
}


@pytest.mark.parametrize("name", sorted(REFUSED))
def test_a_changed_test_stage_is_refused(name: str) -> None:
    """Each plant turns the shipped stage into a way the old bug could return; none passes."""
    old, new = REFUSED[name]
    text = SHIPPED.replace(old, new, 1)
    assert text != SHIPPED, name
    assert not size_is_set_once_before_pytest(text), name


@pytest.mark.parametrize("name", sorted(ACCEPTED))
def test_a_change_that_leaves_the_stage_setting_alone_is_accepted(name: str) -> None:
    """Each plant changes text the check should not read; the stage still passes."""
    old, new = ACCEPTED[name]
    text = SHIPPED.replace(old, new, 1)
    assert text != SHIPPED, name
    assert size_is_set_once_before_pytest(text), name


def test_the_setting_after_the_pytest_run_is_refused() -> None:
    """An ENV written after the run has not reached the process that ran."""
    without = SHIPPED.replace(SIZE_LINE + "\n", "", 1)
    late = without.replace(TESTED, TESTED + "\n" + SIZE_LINE, 1)
    assert late != SHIPPED
    assert not size_is_set_once_before_pytest(late)


def test_the_setting_moved_into_another_stage_is_refused() -> None:
    """An ENV that sits in the gated stage does not reach the test stage."""
    without = SHIPPED.replace(SIZE_LINE + "\n", "", 1)
    moved = without.replace(GATED_HEAD, GATED_HEAD + "\n" + SIZE_LINE, 1)
    assert moved != SHIPPED
    assert not size_is_set_once_before_pytest(moved)


def test_a_comment_that_names_the_variable_is_accepted() -> None:
    """Comments are not instructions: the Containerfile's own prose names TEST_SIZE and passes."""
    noted = SHIPPED.replace(SIZE_LINE, "# a note on TEST_SIZE\n" + SIZE_LINE, 1)
    assert noted != SHIPPED
    assert size_is_set_once_before_pytest(noted)
