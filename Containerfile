# syntax=docker/dockerfile:1.7
# nemik-serve: read-only graph view. Mount the export (<repo>/paths-forward.{json,ledger}) read-only at /export.
# nemik:W2161: the interpreter and the uv binary are each pinned by DIGEST, not by a floating tag. The
# old base, ghcr.io/astral-sh/uv:python3.14-bookworm-slim, is uv 0.9.30 built 2026-02-04 and bundles
# CPython 3.14.2, which has the incremental collector: the builder's nemik-serve used about 20 percent
# more memory than on 3.13 and the pods were OOMKilled at 1536Mi (nemik:W2159; the same code is 998M on
# 3.14.7 and 1.2G on 3.14.4, measured). astral publishes no uv image with a newer 3.14, so the
# interpreter is the official python image at 3.14.7, whose index digest is below, and uv is copied in from
# astral's plain uv image. Bumping either is a reviewed edit of its digest.
ARG PYTHON=docker.io/library/python:3.14.7-slim-bookworm@sha256:82bc3c539b8813ada9d68c63b40158fa002f7f33de9bf3312a3dfdc0620dff56
ARG UV=ghcr.io/astral-sh/uv:0.9.30@sha256:538e0b39736e7feae937a65983e49d2ab75e1559d35041f9878b7b7e51de91e4
# nemik:W703: which stage the final one takes the gate marker from (`test`, or `gated` when the commit
# gate already ran on this tree). It must be a global ARG (before the first FROM) because only a
# `FROM` expands it; a variable in a `COPY --from` fails the whole build ("failed to parse stage name").
ARG TESTS=test
FROM ${UV} AS uv
FROM ${PYTHON} AS base
COPY --from=uv /uv /uvx /bin/
# uv runs on this image's own interpreter and never fetches or picks another one.
ENV UV_PYTHON_DOWNLOADS=never UV_PYTHON_PREFERENCE=only-system
# nemik:W6/H1: mikemol-pathsforward is a vendored wheel (vendor/wheels), not a build-time git+https
# fetch, so the build has no egress to github.com. No git binary needed: nemik-serve never shells
# out to git (only nemik-check does, for provenance, and it isn't run from inside the image).
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY vendor ./vendor
COPY src ./src
# nemik:W2611: the project is installed as a built wheel in the venv, not as an editable link back to
# /app/src, so the pod runs the package it was built from and nemik-collapse prints no editable warning.
# The wheel build force-includes skills/nemik (pyproject, nemik:W2386), so that one directory is copied here.
COPY skills/nemik ./skills/nemik
RUN uv sync --frozen --no-dev --no-editable
# nemik:W2161: the interpreter that runs is checked by its behaviour, not by trusting the digest: a
# 3.14.7 or newer with the generational collector, or the build stops here.
COPY tools/interpreter_floor.py ./tools/interpreter_floor.py
RUN /app/.venv/bin/python tools/interpreter_floor.py

# The gate: the image does not build unless the tests pass. BuildKit skips stages nothing depends
# on, so the final stage copies the marker this stage writes.
FROM base AS test
COPY tests ./tests
COPY skills ./skills
# nemik:W122: test_architecture gates ARCHITECTURE.md against the source, so the image gate carries
# the paper and its checks, and the docs extra (paperkit) that runs them. -rs names every skip.
COPY ARCHITECTURE.md paper.toml warrants.bib rubric.tsv ./
# nemik:W2387: test_readme_commands holds the README's command tables to pyproject.toml.
COPY README.md ./
COPY checks ./checks
# nemik:W455: every path the Bazel test targets read as data must be here too (tests/test_containerfile.py
# holds the two lists equal): docs/positioning.md (W361) and tools/nemik_client.py (W442) were missing,
# pytest stopped at collection (exit 2), and no image was pushed from 3d73711 on for ~30 h.
COPY docs ./docs
COPY tools ./tools
# nemik:W504: test_deploy_manifest holds the pod's shape to the constraints luthen-observability agreed.
COPY deploy ./deploy
# nemik:W521: test_precommit_gate reads the pre-commit hook (the script it names is under tools/).
COPY .githooks ./.githooks
# nemik:W522: test_ruff_ratchet reads the house ruff config and the baseline it holds the tree to.
COPY ruff-house.toml ruff-edit.toml ruff-baseline.json ./
COPY mypy-house.ini mypy-baseline.json codon-baseline.json ./
COPY codon-runs.json codon-walls.json codon-wall-table.json ratchets.json rebaselines.json wide-tests.json ./
COPY stubs ./stubs
COPY BUILD.bazel Containerfile ./
# nemik:W2157: test_required_scripts reads the list of the git hooks and tools' shell files, and the
# console-script launcher test (nemik:W2137) reads the venv rule, which was missing here before.
COPY bazel/codon_cones.bzl bazel/narrow_tests.bzl bazel/nemik_shell.bzl bazel/nemik_src.bzl bazel/nemik_tests.bzl bazel/venv.bzl ./bazel/
# nemik:W703: test_containerfile holds the workflow's gated-tree branch to the Containerfile's stages.
COPY .forgejo ./.forgejo
# The hooks wiring (mikemol-hook-inbound-asks, mikemol-hook-nemik-check) is tested against the settings file.
COPY .claude/settings.json ./.claude/settings.json
COPY .claude/generated.json ./.claude/generated.json
# paperkit is a pinned git source (nemik:W102), and uv needs a git binary to fetch it. The test stage
# only: the final image never carries git.
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
# nemik:W123: test_witnesses evaluates Rego, so the gate carries the same pinned opa Bazel uses
# (MODULE.bazel @opa: v1.20.2, checked by sha256), test stage only; NEMIK_OPA names it.
ADD --checksum=sha256:69da5179ee403d10fa11bab6cfb4ffb0d23dba5f9b682fa977db772a1da5670f --chmod=755 \
    https://github.com/open-policy-agent/opa/releases/download/v1.20.2/opa_linux_amd64_static /usr/local/bin/opa
ENV NEMIK_OPA=/usr/local/bin/opa
# nemik:W124: the browser tests (layout budgets, treemap, side panel) run here too, on the same
# chrome-headless-shell Bazel pins (MODULE.bazel @chromium, by sha256), test stage only.
ADD --checksum=sha256:a9da028861a0cf789ff25c2fed45f5f1aaf969ed9247835b6a7821a4f7af9d1d \
    https://cdn.playwright.dev/builds/cft/153.0.8010.12/linux64/chrome-headless-shell-linux64.zip /tmp/chs.zip
# nemik:W904: the PDF tests draw the graph's SVG with rsvg-convert (librsvg2-bin), test stage only.
RUN apt-get update && apt-get install -y --no-install-recommends unzip librsvg2-bin && unzip -q /tmp/chs.zip -d /opt && rm /tmp/chs.zip \
    && rsvg-convert --version && rm -rf /var/lib/apt/lists/*
ENV NEMIK_CHROMIUM=/opt/chrome-headless-shell-linux64/chrome-headless-shell
# nemik:W660: each long step stamps the time it starts and ends, so a run the server cancels leaves a log
# that names the step it was in (the image build was cancelled 20:00 after each start, 2026-10-18).
RUN date -u +"test stage: deps start %FT%TZ" && uv sync --frozen --extra docs \
    && .venv/bin/playwright install-deps chromium-headless-shell && date -u +"test stage: deps end %FT%TZ"
# nemik:W2955, W3181: this is ONE process running the whole suite, and tests/conftest.py bounds a session's
# CPU by TEST_SIZE, medium (600 s) when unset. One replica build at 66dc89d9 read 1946.5 CPU s for it (the
# process plus the children it waited for, tools/cpuline.py). enormous gives the session 7200 s, and each
# test in it 1800 (cpuline.ONE_TEST), so one that spins is stopped and named and the rest still run. It is
# an ENV instruction on its own line, so no shell parses it, and only tests/conftest.py reads it.
ENV TEST_SIZE=enormous
# nemik:W3297: nemik takes its scratch directory from TMPDIR and guesses none
ENV TMPDIR=/tmp
RUN date -u +"test stage: pytest start %FT%TZ" &&.venv/bin/pytest -q -rs --durations=15 tests \
    && date -u +"test stage: pytest end %FT%TZ" && touch /app/.tested

# nemik:W703: a tree the commit gate already ran on (a Gated-Tree trailer equal to the pushed tree,
# checked in build.yml) takes this stage instead of `test`, so the image does not rerun a 41 min
# suite that a newer push would cancel. BuildKit skips the stage nothing depends on.
FROM base AS gated
RUN touch /app/.tested

# `FROM` expands a global ARG and may name an earlier stage; `COPY --from` expands nothing. So the
# choice is made here, and the final stage copies from the fixed name `verdict`.
FROM ${TESTS} AS verdict

FROM base
COPY --from=verdict /app/.tested /app/.tested
USER 1000:1000
EXPOSE 8750
ENV NEMIK_ROOT=/export
ENTRYPOINT ["/app/.venv/bin/nemik-serve", "--bind", "0.0.0.0", "--port", "8750"]
