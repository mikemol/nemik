# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W413: nemik's cards as tasks with predecessor links, the one mapping every export reuses.

Every tool the integration survey ranks (docs/integration-survey.md) reads the same structure:
tasks, and links saying one task cannot finish before another. MS Project XML writes it as
PredecessorLink (Type 1, finish-to-start; CrossProject for a predecessor in another project), issue
trackers as
"blocked by". So the mapping is made once, here, and each exporter (W365 MSPDI, W366 issue JSON)
only serializes `Task`.

A card's predecessors are what it waits for (`waitsFor`, resolved by annotate) and what enables it
(`enables` points from the enabler). `decode` inverts the projection to (card, predecessor) pairs,
so a test can pin that nothing is lost.

UIDs: MSPDI wants positive integers, unique in the file. A task's UID is its index in the sorted
cite list plus one: stable for a given set of cards, and decode never needs it (a predecessor is
its cite).

nemik:W3200: whether a task is done is one of two classes and not a boolean argument, which the
house lint refuses by position and the pinned Codon refuses by keyword only. Each class holds its
own answer, so no reader asks which it is, and mypy refuses a third class that has none. Whether a
predecessor is in another repo was a second such field; its cite says that. The module reads plain
cards and no graph, so the pinned Codon compiles it.
"""

from nemik._typing import TYPE_CHECKING

if TYPE_CHECKING:
    from nemik.cards import Card


class Unfinished:
    """The state of a task whose card is not done."""

    finished: bool

    def __init__(self) -> None:
        """Answer that the task is not done."""
        self.finished = False


class Finished:
    """The state of a task whose card is done."""

    finished: bool

    def __init__(self) -> None:
        """Answer that the task is done."""
        self.finished = True


class Task:
    """A card as a task. `done` is MSPDI's 100% complete; `preds` are finish-to-start links.

    Treat a task as read-only. `preds` holds the predecessors' cites, of any repo.
    """

    uid: int
    cite: str
    name: str
    state: Unfinished | Finished
    preds: list[str]

    def __init__(
        self,
        uid: int,
        cite: str,
        name: str,
        state: Unfinished | Finished,
        preds: list[str],
    ) -> None:
        """Hold the task's number, card, name, state and predecessors."""
        self.uid = uid
        self.cite = cite
        self.name = name
        self.state = state
        self.preds = preds

    def __eq__[T](self, other: T) -> bool:
        """Say whether two tasks are the same.

        Returns:
            True when `other` is a Task with every field equal, `done` for the state.

        """
        return (
            isinstance(other, Task)
            and self.uid == other.uid
            and self.cite == other.cite
            and self.name == other.name
            and self.done == other.done
            and self.preds == other.preds
        )

    def __hash__(self) -> int:
        """Hash the card, which equal tasks share.

        Returns:
            The hash of its cite.

        """
        return hash(self.cite)

    @property
    def done(self) -> bool:
        """Whether the task is done."""
        return self.state.finished

    @property
    def repo(self) -> str:
        """The repo the task lives in."""
        return self.cite.partition(":")[0]


def state_of(word: str, finished: str) -> Unfinished | Finished:
    """Read a task's state from the word a queue or a file has for it.

    Args:
        word: What it says of this task.
        finished: What it says of one that is done: a card's `done`, an issue's `closed`, MSPDI's
            `100` percent.

    Returns:
        Finished when the two are the same, else Unfinished.

    """
    if word == finished:
        return Finished()
    return Unfinished()


def project_cards(by_cite: dict[str, Card], repos: set[str]) -> list[Task]:
    """nemik:W425: the projection over plain `Card`s, no rdflib: the portable core (W422).

    A card's predecessors are what it waits for and what enables it, in any repo. nemik.mspdi's
    `project` reads the cards from a graph and hands them here.

    Args:
        by_cite: Every card, by cite.
        repos: The repos whose cards become tasks.

    Returns:
        One Task per card of the chosen repos, numbered from 1 in cite order, with its
        predecessors.

    """
    tasks: list[Task] = []
    for cite in sorted(by_cite):
        card = by_cite[cite]
        if card.repo not in repos:
            continue
        name = card.title or cite
        preds = sorted(set(card.waits_for) | set(card.enabled_by))
        state = state_of(card.state, "done")
        tasks.append(Task(len(tasks) + 1, cite, name, state, preds))
    return tasks


def decode(tasks: list[Task]) -> set[tuple[str, str]]:
    """(card, predecessor) cite pairs: what the projection was given, for a round-trip test.

    Returns:
        The set of (card cite, predecessor cite) pairs across the tasks.

    """
    return {(t.cite, pred) for t in tasks for pred in t.preds}
