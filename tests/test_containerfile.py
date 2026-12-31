# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W455: the image's test stage carries every repo path the Bazel test targets read.

Two gates run the same tests: Bazel (the commit gate) and the Containerfile's test stage (the image
build). Each lists its inputs on its own. When docs/positioning.md joined the Bazel data (W361) but
not
the image, pytest stopped at collection inside the build (exit 2), so no image was pushed and the
cluster ran 60 commits behind for ~30 hours while every commit gate was green. This holds the lists
equal.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _strings(pattern: str, text: str) -> list[str]:
    """Give every match of a one-group pattern.

    Returns:
        The matched groups, as `re.findall` returns them.

    """
    found: list[str] = re.findall(pattern, text)
    return found


def _bazel_data_paths() -> set[str]:
    """Repo-relative paths named in the test targets' data (own labels and @repos skipped).

    A label in another package of ours, `//bazel:nemik_shell.bzl`, is the path it names
    (nemik:W2157: with it skipped, a file one test reads was in the gate and not in the image).

    Returns:
        The named paths whose first segment exists at the repo root.

    """
    build = (ROOT / "BUILD.bazel").read_text()
    start = build.index("sh_test(")
    block = build[start : build.index("for src, item in TARGETS", start)]
    names = set(_strings(r'"([A-Za-z.][^":@$]*)"', block))
    names |= set(_strings(r'glob\(\["([^"*]+)', block))
    labels = _strings(r'"//([^":]+:[^"]+)"', block)
    names |= {label.replace(":", "/") for label in labels}
    return {n for n in names if (ROOT / n.split("/")[0]).exists()}


def _image_copies() -> set[str]:
    """List the sources the Containerfile copies into the test stage (and its base).

    Returns:
        The sources named by its COPY lines that do not copy from another stage.

    """
    text = (ROOT / "Containerfile").read_text()
    copied: set[str] = set()
    for line in text.splitlines():
        m = re.match(r"COPY (?!--from)(.+) \S+$", line.strip())
        if m:
            body: str = m[1]
            copied |= set(body.split())
    return copied


def test_every_bazel_test_input_is_in_the_image_test_stage() -> None:
    """Every bazel test input is in the image test stage."""
    copies = _image_copies()
    missing = sorted(
        p
        for p in _bazel_data_paths()
        if p not in copies and p.split("/")[0] not in copies
    )
    assert not missing, (
        f"the image's test stage lacks {missing}: add a COPY to Containerfile"
    )


def test_a_gated_tree_selects_a_stage_the_containerfile_has() -> None:
    """nemik:W703: the workflow picks `gated` on a trailer; the image takes it by TESTS."""
    workflow = (ROOT / ".forgejo/workflows/build.yml").read_text()
    text = (ROOT / "Containerfile").read_text()
    assert "Gated-Tree: $tree" in workflow
    assert "build-arg:TESTS=$tests" in workflow
    assert "tests=gated" in workflow
    assert "FROM base AS gated" in text
    # BuildKit expands only a `FROM` from a global ARG: `COPY --from=${TESTS}` broke every build
    # ("failed to parse stage name"), so the choice is a stage named by a global ARG.
    assert text.index("ARG TESTS=test") < text.index("FROM ")
    assert "FROM ${TESTS} AS verdict" in text
    assert "COPY --from=verdict /app/.tested" in text
    assert "--from=${" not in text


def test_the_forge_builds_the_whole_containerfile() -> None:
    """nemik:W3359: the workflow names the file and no stage, so a red test stage ships nothing."""
    workflow = (ROOT / ".forgejo/workflows/build.yml").read_text()
    assert "--opt filename=Containerfile " in workflow
    assert "--opt target=" not in workflow
    assert 'grep -qx "Gated-Tree: $tree"' in workflow


def test_the_check_reads_something() -> None:
    """The check reads something."""
    assert {"tests", "docs", "tools"} <= {p.split("/")[0] for p in _bazel_data_paths()}
