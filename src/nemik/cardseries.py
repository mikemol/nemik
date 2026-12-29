# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1138: one series per open card, so a card's age is a query and not a new producer.

The exporter published aggregates (nemik_ready_cards{repo}, wait counts), so every new question
about the cards needed a new producer, and Grafana could not ask "ready by repo and age" because no
series carried an age (operator, host 695f3e0a line 104053: the data is flattened or de-enriched
before Grafana can get at it). This publishes the card record un-flattened and leaves the
aggregation to the query:

    nemik_card_issued_seconds{repo, card, status}       when the card was issued, unix seconds
    nemik_card_last_worked_seconds{repo, card}          when it was last worked, unix seconds
    nemik_card_stamps_unreadable{repo, field}           the stamps that left a sample out

The last is 0 when each open card of the repo is there, so a card that is missing for its stamp is
told from one that is closed (nemik:W3269).

Low-churn fields as labels, never a title or any free text: the egress rules keep withheld cards
out, and a withheld card reaches this as a stub with no state of an open card. Plain strings and
integers only, no import beyond one, so the Codon census compiles it.
"""

from nemik.clock import UnreadableInstantError, epoch_seconds

GAUGE_ISSUED = "nemik_card_issued_seconds"
GAUGE_WORKED = "nemik_card_last_worked_seconds"
GAUGE_UNREADABLE = "nemik_card_stamps_unreadable"
OPEN = ("ready", "working", "blocked")


def card_lines(nodes: list[dict[str, str]]) -> list[str]:
    """Write the per-card series for the open cards of a graph document.

    Args:
        nodes: The graph document's nodes, each with repo, symbol, state, issued and last_worked.

    Returns:
        A TYPE line and one issued sample per open card with a readable issued stamp, then a TYPE
        line and one last-worked sample per open card that has been worked; sorted by repo and
        symbol. Then a TYPE line and, for each repo with an open card, how many of its cards have
        no issued stamp that can be read, and how many a last-worked one that cannot; no last
        worked stamp at all is a card not worked yet, and is not counted. Done, dropped, withheld
        and any node without a repo or symbol are left out of all three.

    """
    open_cards = sorted(
        (
            n["repo"],
            n["symbol"],
            n["state"],
            n.get("issued", ""),
            n.get("last_worked", ""),
        )
        for n in nodes
        if n.get("state", "") in OPEN and n.get("repo", "") and n.get("symbol", "")
    )
    issued = [f"# TYPE {GAUGE_ISSUED} gauge"]
    worked = [f"# TYPE {GAUGE_WORKED} gauge"]
    unreadable: dict[str, int] = {}
    for repo, symbol, state, born, touched in open_cards:
        card = f'repo="{repo}",card="{symbol}"'
        no_issue = f'repo="{repo}",field="issued"'
        no_work = f'repo="{repo}",field="worked"'
        unreadable.setdefault(no_issue, 0)
        unreadable.setdefault(no_work, 0)
        try:
            at = epoch_seconds(born)
            issued.append(f'{GAUGE_ISSUED}{{{card},status="{state}"}} {at}')
        except UnreadableInstantError:
            unreadable[no_issue] += 1
        if not touched:
            continue
        try:
            worked.append(f"{GAUGE_WORKED}{{{card}}} {epoch_seconds(touched)}")
        except UnreadableInstantError:
            unreadable[no_work] += 1
    left_out = [f"# TYPE {GAUGE_UNREADABLE} gauge"]
    for labels, count in unreadable.items():
        left_out.append(f"{GAUGE_UNREADABLE}{{{labels}}} {count}")
    return [*issued, *worked, *left_out]
