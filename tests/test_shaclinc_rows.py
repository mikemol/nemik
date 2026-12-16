# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2988: the SHACL report's rows are read by variable name; a row of another type raises."""

from __future__ import annotations

import pytest
from rdflib import Graph, Literal, URIRef, Variable
from rdflib.query import ResultRow

from nemik.shaclinc import rows_by_focus

FOCUS = URIRef("urn:t:focus")
SEVERITY = URIRef("urn:t:severity")
MESSAGE = Literal("the message")
SOURCE = URIRef("urn:t:source")


def _bound_row(labels: list[str], *, leave_out: str = "") -> ResultRow:
    """Build a SELECT row binding the four report variables, optionally leaving one out.

    Returns:
        The row, its columns in the order of `labels`.

    """
    values = {
        Variable("f"): FOCUS,
        Variable("s"): SEVERITY,
        Variable("m"): MESSAGE,
        Variable("src"): SOURCE,
    }
    if leave_out:
        values.pop(Variable(leave_out))
    return ResultRow(values, [Variable(name) for name in labels])


def test_a_row_is_read_by_the_names_of_its_variables_not_its_columns() -> None:
    """A row's four variables are read by name, so a swapped column order or field fails."""
    in_order = rows_by_focus([_bound_row(["f", "s", "m", "src"])])
    reversed_order = rows_by_focus([_bound_row(["src", "m", "s", "f"])])
    expected = {FOCUS: [(str(SEVERITY), str(MESSAGE), str(SOURCE))]}
    assert in_order == expected
    assert reversed_order == expected


@pytest.mark.parametrize("row", [True, ("a", "b", "c", "d"), "SELECT"])
def test_a_row_that_is_not_a_result_row_raises_naming_its_type(row: object) -> None:
    """A row of another type is a TypeError that names the type, not a skipped row."""
    with pytest.raises(TypeError, match=type(row).__name__):
        rows_by_focus([row])


@pytest.mark.parametrize(
    ("query", "named"),
    [
        ("ASK { }", "bool"),
        ("CONSTRUCT { <urn:t:a> <urn:t:b> <urn:t:c> } WHERE { }", "tuple"),
    ],
)
def test_rows_from_a_real_ask_or_construct_raise_naming_their_type(
    query: str, named: str
) -> None:
    """The rows rdflib itself yields for an ASK and a CONSTRUCT are not SELECT rows."""
    rows: list[object] = list(Graph().query(query))
    assert rows, "the query yielded no row to read"
    with pytest.raises(TypeError, match=named):
        rows_by_focus(rows)


def test_a_select_that_matches_nothing_reads_as_no_results() -> None:
    """A SELECT with no rows reads as an empty dict, as a clean graph must (the contract)."""
    rows: list[object] = list(Graph().query("SELECT ?f ?s ?m ?src WHERE { ?f ?s ?m }"))
    assert not rows
    assert rows_by_focus(rows) == {}


@pytest.mark.parametrize("name", ["f", "s", "m", "src"])
def test_an_unbound_variable_raises_and_is_not_read_as_none(name: str) -> None:
    """A row that leaves one of the four variables unbound is a KeyError, never a None field."""
    with pytest.raises(KeyError):
        rows_by_focus([_bound_row(["f", "s", "m", "src"], leave_out=name)])
