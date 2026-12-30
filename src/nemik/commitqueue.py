# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2438: the answer of `mikemol-commit REPO --in-gate --json`, read or refused.

The commit_queue witness fact (nemik:W2437) and the round's slot column read the same answer here,
so an answer that one of them cannot read is not an empty queue to the other.
"""

from nemik.tracker import DICT, LIST, STR, Tree, parse_tree

# repo, key, state, waypoints: the entry that nemik.slotcolumn judges
Entry = tuple[str, str, str, list[str]]


def _entry(repo: str, tree: Tree, row: int) -> Entry:
    """Read one entry: its key, its state and the waypoints it names, all text.

    Returns:
        The entry, under its repo.

    Raises:
        ValueError: when it is not an object that holds a text key, a text state and a list of
            text waypoints.

    """
    key, state = tree.get(row, "key"), tree.get(row, "state")
    named = tree.get(row, "waypoints")
    shaped = tree.kinds[row] == DICT and tree.kinds[named] == LIST
    texts = [key, state, *tree.kids[named]]
    if not shaped or any(tree.kinds[at] != STR for at in texts):
        msg = "a commit queue entry of another shape"
        raise ValueError(msg)
    waypoints = [tree.texts[at] for at in tree.kids[named]]
    return (repo, tree.texts[key], tree.texts[state], waypoints)


def entries_of(repo: str, code: int, out: str) -> list[Entry]:
    """Read a repo's commit queue from the committer's answer.

    Args:
        repo: The repo that was asked for.
        code: The committer's exit status.
        out: Its standard output.

    Returns:
        The entries in the committer's order; none when it answered that nothing is queued.

    Raises:
        ValueError: when the queue is not known: the run failed, or its answer is no JSON, no
            list, or holds an entry of another shape.

    """
    if code != 0:
        msg = f"the committer ended with {code}"
        raise ValueError(msg)
    tree = parse_tree(out)
    if tree.kinds[tree.root] != LIST:
        msg = "the committer's answer is not a list"
        raise ValueError(msg)
    return [_entry(repo, tree, row) for row in tree.kids[tree.root]]
