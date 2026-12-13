# How nemik's image is pinned, tagged and kept (nemik:W1070, answering luthen-observability:W1668)

luthen-observability:W1668 asked nemik three things: pin the Containerfile's base by digest, say
whether the image tag's epoch can come from `SOURCE_DATE_EPOCH` or the commit time, and declare a
registry retention rule keyed to the deployed pin. This page answers each, and says for each what is
on `main`, what is built but not landed, and what nemik has not read.

Sections 1 and 2 were read at `main` 2449eb3f on 2026-11-29; section 3 carries luthen-observability's
answers of 2026-12-13, read against `main` 4ffe0b22.

## 1. The base is pinned by digest (done)

The Containerfile has no `BASE` argument any more. nemik:W2161 (909b1953) replaced it with two, each
pinned by content:

| Argument | Image | Pinned by |
|---|---|---|
| `PYTHON` | `docker.io/library/python:3.14.7-slim-bookworm` | `@sha256:82bc3c53...` (the index digest) |
| `UV` | `ghcr.io/astral-sh/uv:0.9.30` | `@sha256:538e0b39...` |

The full digests are in the Containerfile, which is the only place they are written; this page
abbreviates them so it cannot disagree with the file.

What holds it:

- `tests/test_interpreter_floor.py` fails unless the Containerfile has a `PYTHON` argument naming
  3.14.7 or newer with a sha256 digest, a `UV` argument with a digest, and no `ARG BASE`.
- A digest says which bytes were pulled, not that they behave. So the build also runs
  `tools/interpreter_floor.py` after `uv sync`, and stops unless the interpreter is 3.14.7 or newer
  and its collector is the generational one. That is a check of behaviour, not of the number.

A bump of either image is a reviewed edit of its digest. Nothing on this host resolves a tag to its
digest without a hand-written request to the registry; if a bump needs that, it is a new card
(nemik:W2444 was that card and was dropped as overtaken, with this reason).

## 2. The tag's epoch: not `SOURCE_DATE_EPOCH`, not the commit time

The tag is `<unix-seconds>-<sha>`. `deploy/image-automation.yaml` (nemik's ImagePolicy) reads the
leading number and takes the largest, so that number is the ORDER KEY: it decides which image Flux
deploys.

It cannot be the commit time, and `SOURCE_DATE_EPOCH` set from the commit is the same thing:

- Commit time is not push order. A rebased or amended commit keeps or resets its time freely, and a
  machine with a skewed clock stamps what it likes. An older commit's image could then carry a
  larger number than a newer one and win.
- The order key must rise with every build that should replace the last. Only the builder's own
  clock at build time does that.

`SOURCE_DATE_EPOCH` is still the right input for timestamps INSIDE the image (file times, so the
layers reproduce). That is a different use and is not what orders the tags. This page makes no
claim that the build sets it today; nemik has not checked.

What the workflow does, in two states:

| | Epoch | Sha |
|---|---|---|
| On `main` today | `date -u +%s` in the build step, AFTER the clone | `github.sha`, the event's commit |
| Built, not landed (nemik:W2424, `refs/review/w2424` 7d5ce98f) | written to a file BEFORE the clone | `git -C src rev-parse HEAD`, the cloned tip |

Why the second is the answer (nemik:W2311, approved as a design by the host reviewer on 2026-11-22):

- Epoch before the clone: a commit landed at or before the epoch is then certainly in the clone, so
  a reader who sees a tag newer than a landing knows the image holds it. With the epoch after the
  clone, a landing pushed between the two satisfies that reading without being in the image.
- The clone's own sha: when a push races the clone, the cloned tip is not the event's commit, and
  the tag on `main` today then names a commit the image does not hold.

Two things are not settled and are stated on nemik:W2424:

- Ties. Two builds that start in the same second get the same number, and the policy then orders by
  the rest of the tag. Nothing in this repository shows the runner starts builds one at a time, and
  what the ImagePolicy does on a tie is unread.
- The file that carries the epoch between steps relies on the steps sharing a workspace on the
  `luthen-build` runner. That is unproven until a build runs.

## 3. Retention: what the registry must keep, keyed to the deployed pin

The registry is luthen's, and so is removing anything from it. This section is nemik's
requirement: what must stay for nemik to deploy and to go back one step. It is DECLARED here and
not yet applied by anything. luthen-observability read its tree (2026-12-13, not tested on its
instance): the registry removes nothing today. Deletion is enabled in
`terraform/modules/registry/main.tf`, but nothing there deletes a manifest or runs garbage
collection.

The deployed pin is the tag `nemik/deploy-state` names now (luthen's ImageUpdateAutomation commits
it). Call its leading number D.

Keep:

1. The deployed tag itself.
2. Every tag whose leading number is larger than D. One of them is what Flux takes next, and a
   build in flight has pushed or is about to.
3. The tag that was deployed immediately before the current one, so one step back is always
   possible without a rebuild.

Everything else under `nemik` may be removed.

Rules that keep that honest:

- Never by age alone. A quiet month must not empty the registry of the image that is running. The
  key is the pin, not the calendar.
- Read the pin, then remove. If `deploy-state` cannot be read, nothing is removed: an unreadable pin
  is unknown, not "nothing deployed".
- The previous pin (item 3) comes from `deploy-state`'s own history, the commit before the current
  pin, not from the second-largest tag: the second-largest tag may be a build that never deployed.
- The two base images are not in this registry. They are pulled from their upstream registries by
  digest, so this rule does not cover them. If luthen mirrors them, the mirror must keep the two
  digests the Containerfile names for as long as any kept tag was built from them.

What luthen-observability told nemik (2026-12-13, from how distribution works, not tested on this
instance):

- Removing a manifest does not free its layers. That needs a separate garbage-collect run with
  writes stopped.
- Deleting by digest takes every tag on that digest. So the rule above is computed by digest: a
  digest is kept when any kept tag points at it. On 2026-10-25 three nemik tags shared one digest.
- The only tag-list reader luthen found is `checks/forgejo_seed.py`.

What is still not known: whether any other repo or a debugging pull reads old tags. luthen did not
search the other repos or the registry's access log.

## What is still open

- nemik:W2424 lands the workflow of section 2. Until then the table's first row is the truth.
- The retention rule of section 3 is nemik's ask of luthen-observability:W1668; applying it is
  luthen's.
