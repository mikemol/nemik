# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W366: cards as issue-tracker issues (GitHub / Forgejo shape), a read-only mirror.

A serializer over nemik.projection (W413). Each Task becomes an issue: its title, a body that
names the cite (so a mirrored issue always leads back to the card), `state` open or closed, the
repo as a label, and `blocked_by`, the cites of its predecessors. GitHub's issue-dependency
endpoints and Forgejo's dependency endpoints both take "this issue is blocked by that one"
(docs/integration-survey.md), so the mirror's writer resolves each blocked_by cite to the issue
it created; that writer is a connector (W371), not this module. Nothing here writes anywhere:
`nemik-export --format issues` prints JSON.

Jira's CSV import documents only parent/child columns, not issue links (the survey's verified
finding), so a Jira mirror would lose the blocking edges; it is left to the connector rather
than a lossy file.

nemik:W958: given a tracker's recorded issues, `plan_text` prints the calls a mirror would make
(nemik.mirror.plan), reading them with nemik.tracker; it sends nothing.

nemik:W3200: `read` uses nemik.tracker's JSON reader too, since the pinned Codon cannot narrow what
json.loads gives.
"""

import json

from nemik.mirror import plan
from nemik.projection import Task, state_of
from nemik.tracker import LIST, STR, Tree, parse_tree, read_issues, row_of


def to_issues(tasks: list[Task]) -> list[dict[str, object]]:
    """One issue per task, in cite order.

    Returns:
        The issue rows, one per task: cite, title, body, state, labels and blocked_by.

    """
    return [
        {
            "cite": t.cite,
            "title": t.name,
            "body": f"nemik card {t.cite}",
            "state": "closed" if t.done else "open",
            "labels": [t.repo],
            "blocked_by": list(t.preds),
        }
        for t in tasks
    ]


def write(tasks: list[Task]) -> str:
    """Render the cards as issues.

    Returns:
        The issues as indented JSON.

    """
    return json.dumps(to_issues(tasks), indent=1)


def plan_text(tasks: list[Task], tracker_text: str) -> str:
    """Print the calls that would bring a tracker's recorded issues in line with the cards.

    Args:
        tasks: The cards to mirror.
        tracker_text: The JSON array a GitHub or Forgejo issues endpoint answered.

    Returns:
        One line per call (action, cite, the fields it changes), a line per pull request skipped,
        and a total. Issues the tracker holds that nemik did not mirror are left alone.

    """
    found = read_issues(tracker_text)
    rows = [row_of(issue) for issue in found if not issue.is_pull_request]
    calls = plan(to_issues(tasks), rows)
    lines = [
        f"{action} {cite} {','.join(sorted(fields))}".rstrip()
        for action, cite, fields in calls
    ]
    lines += [f"skipped pull request #{i.number}" for i in found if i.is_pull_request]
    lines.append(f"{len(calls)} call(s) against {len(rows)} issue(s) of the tracker")
    return "\n".join(lines) + "\n"


def _text(tree: Tree, at: int, what: str) -> str:
    """Read a value that must be a string.

    Returns:
        The string.

    Raises:
        ValueError: when it is absent or anything else.

    """
    if tree.kinds[at] != STR:
        message = f"{what} is not a string"
        raise ValueError(message)
    return tree.texts[at]


def _items(tree: Tree, at: int, what: str) -> list[int]:
    """Read a value that must be a list.

    Returns:
        The handles of its items.

    Raises:
        ValueError: when it is absent or anything else.

    """
    if tree.kinds[at] != LIST:
        message = f"{what} is not a list"
        raise ValueError(message)
    return tree.kids[at]


def read(text: str) -> list[Task]:
    """Read the tasks an issues document written by `write` holds, for nemik-import.

    A document of another shape raises ValueError with the issue and the field, so that no task
    comes home without its cite or its blockers.

    Returns:
        The tasks, numbered from 1, each with its blocked-by links.

    """
    tree = parse_tree(text)
    tasks: list[Task] = []
    for issue in _items(tree, tree.root, "the document"):
        uid = len(tasks) + 1
        name = f"issue {uid}'s"
        cite = _text(tree, tree.get(issue, "cite"), f"{name} cite")
        title = _text(tree, tree.get(issue, "title"), f"{name} title")
        state = _text(tree, tree.get(issue, "state"), f"{name} state")
        links = _items(tree, tree.get(issue, "blocked_by"), f"{name} blocked_by")
        preds = [_text(tree, link, f"{name} blocker") for link in links]
        tasks.append(Task(uid, cite, title, state_of(state, "closed"), preds))
    return tasks
