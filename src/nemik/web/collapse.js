// nemik:W970a (W2405): the marks of the collapse umbrellas, as a pure function. A classic script
// like the page's others (docs/web-modules.md): only definitions, no statement that touches the page
// when it loads, so it may be read and evaluated on plain rows.
//
// umbrellas.json carries ONE ROW PER MEMBER CARD of each umbrella ({id, blockers, enables, card,
// address}, W973; serve.umbrella_docs): the id is the umbrella's own and is shared by its members. The
// page draws one BUTTON per umbrella (github-00's ruling 2026-11-22: the umbrella is a rollup the
// reader opens, so it takes name, role and state); this function groups the rows by umbrella id and
// decides what each button says and in what state it starts, so the drawing (W2406) has nothing to
// decide.
//
// A row of the result:
//   id, blockers   the umbrella's identity and the cards it rolls up under
//   cards          its member cards, each once, in the order the rows gave them
//   label          the VISIBLE text of the button: the blockers and how many cards it holds
//   name           the accessible name, which HOLDS the label (WCAG 2.5.3, label in name)
//   expanded       false: an umbrella starts closed (aria-expanded)
function marks(umbrellas) {
  const byId = new Map();
  for (const u of umbrellas || []) {
    if (!byId.has(u.id)) byId.set(u.id, { id: u.id, blockers: u.blockers || [], cards: [] });
    const mark = byId.get(u.id);
    if (!mark.cards.includes(u.card)) mark.cards.push(u.card);
  }
  return [...byId.values()].map(m => {
    const under = m.blockers.length ? m.blockers.join(", ") : "nothing";
    const label = `${under} (${m.cards.length})`;
    return { id: m.id, blockers: m.blockers, cards: m.cards, label, name: `Umbrella ${label}`, expanded: false };
  });
}
