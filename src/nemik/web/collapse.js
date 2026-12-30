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

// nemik:W2420: the marks as buttons in the side panel, each showing its cards while it is open. The section
// is hidden when no umbrella is in view, as on nemik-serve, which has no umbrellas.json.
const openMarks = new Set();  // the umbrellas the reader opened, by id
function drawMarks() {
  const rows = marks(data.umbrellas).filter(m => m.cards.some(c => wants(c.split(":")[0])));
  document.getElementById("umbrellaBox").hidden = !rows.length;
  paint("umbrellas", rows.map(m => {
    const open = openMarks.has(m.id) || m.expanded;
    return `<div><button type="button" data-mark="${esc(m.id)}" aria-expanded="${open}" aria-label="${esc(m.name)}">${esc(m.label)}</button> ${open ? m.cards.map(c => citeLink(c)).join(" ") : ""}</div>`;
  }).join(""));
}
function pressMark(ev) {
  const pressed = ev.target.closest("button[data-mark]");
  if (!pressed) return;
  const id = pressed.dataset.mark;
  if (!openMarks.delete(id)) openMarks.add(id);
  drawMarks();
  document.querySelector(`#umbrellas button[data-mark="${CSS.escape(id)}"]`).focus();  // the redraw made a new one
}
