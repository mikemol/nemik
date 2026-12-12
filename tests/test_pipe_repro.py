# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2060: the pipe repro of nemik:W2053 runs under the test and the forms agree on a verdict.

The pre-commit tests the staged queue for a ready card with `printf %s "$queue" | grep -q ...`.
grep -q stops at its first match, so on a queue larger than a pipe buffer printf can write into a
closed pipe; where SIGPIPE is ignored it prints "Broken pipe". The verdict is grep's either way.
tools/pipe_repro.sh runs that form beside the two that make no pipe (a case pattern and a
temporary file), and these tests pin what the replacement must keep: the same verdict, and no
noise on the forms that have no pipe.
"""

from pathlib import Path

import pytest
from mikemol.procrun.proc import capture

SCRIPT = Path(__file__).parent.parent / "tools" / "pipe_repro.sh"
FORMS = ("pipe_form", "case_form", "tmpfile_form")
# larger than any pipe buffer, so the writer is still writing when grep -q has exited
PADDING = ' "x": "' + "y" * (1 << 21) + '"}]}'
READY = '{"waypoints": [{"status": "ready"},' + PADDING
WORKING = '{"waypoints": [{"status": "working"},' + PADDING


def _lines(queue: str, tmp_path: Path, mode: str) -> dict[str, tuple[int, int]]:
    """Run the repro on a queue text and read each form's status and stderr line count.

    Returns:
        form name to (status, stderr lines).

    """
    path = tmp_path / "queue.json"
    path.write_text(queue, encoding="utf-8")
    done = capture(["sh", str(SCRIPT), str(path), mode])
    assert done.returncode == 0, done.stderr
    rows: dict[str, tuple[int, int]] = {}
    for line in done.stdout.splitlines():
        name, _, rest = line.partition(": ")
        if name in FORMS:
            fields = dict(part.split("=") for part in rest.split())
            rows[name] = (int(fields["rc"]), int(fields["stderr_lines"]))
    assert sorted(rows) == sorted(FORMS), done.stdout
    return rows


@pytest.mark.parametrize("mode", ["", "ignore"])
def test_every_form_gives_the_same_verdict_a_ready_card_present(
    tmp_path: Path, mode: str
) -> None:
    """A queue with a ready card answers 0 on all three forms, with SIGPIPE default or ignored."""
    rows = _lines(READY, tmp_path, mode)
    assert {form: rc for form, (rc, _) in rows.items()} == dict.fromkeys(FORMS, 0)


@pytest.mark.parametrize("mode", ["", "ignore"])
def test_every_form_gives_the_same_verdict_no_ready_card(
    tmp_path: Path, mode: str
) -> None:
    """With no ready card grep reads it all, so each form answers 1 and none can differ.

    MUTANT: a replacement form that answered 0 for a missing word would admit a stack with no card.
    """
    rows = _lines(WORKING, tmp_path, mode)
    assert {form: rc for form, (rc, _) in rows.items()} == dict.fromkeys(FORMS, 1)


def test_the_forms_that_make_no_pipe_print_nothing_even_with_sigpipe_ignored(
    tmp_path: Path,
) -> None:
    """The case pattern and the temporary file leave stderr empty where the pipe may not."""
    rows = _lines(READY, tmp_path, "ignore")
    assert rows["case_form"][1] == 0
    assert rows["tmpfile_form"][1] == 0
