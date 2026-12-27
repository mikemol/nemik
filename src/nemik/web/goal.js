// nemik:W3203: draws supports/<repo>.json, the rows nemik.supports makes: a goal, its findings, and under
// each what supports it by repo, open and done. What supports what is decided there; here is only grouping,
// counting and drawing. The address is goal.html#<repo>:W<n>, or goal.html#<repo> for a list of its goals.

const TREE = document.getElementById("tree"), STAT = document.getElementById("stat"), UP = document.getElementById("up");
const STATE_COLORS = ["ready", "working", "blocked", "landed", "done"];
let drawn = "";

function make(tag, props = {}, ...children) {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...children);
  return el;
}

// a card's own place in the graph view
function cardLink(cite) {
  const [repo, symbol] = cite.split(":");
  return make("a", { href: `./#/${encodeURIComponent(repo)}/${encodeURIComponent(symbol)}`, textContent: cite });
}

function stateMark(state) {
  const mark = make("span", { className: "state", textContent: state });
  mark.style.color = `var(--${STATE_COLORS.includes(state) ? state : "other"})`;
  return mark;
}

const finished = row => row.state === "done";
const tally = rows => `${rows.filter(finished).length} of ${rows.length} done`;

function progress(rows) {
  const fill = make("i");
  fill.style.width = `${rows.length ? 100 * rows.filter(finished).length / rows.length : 0}%`;
  const bar = make("div", { className: "bar" }, fill);
  bar.setAttribute("aria-hidden", "true");  // the count beside it says the same
  return bar;
}

function cardItem(row) {
  return make("li", { className: finished(row) ? "finished" : "" }, stateMark(row.state), cardLink(row.card), ` ${row.title}`);
}

function findingBox(finding, rows) {
  const box = make("section", { className: "finding-box" },
    make("h3", {}, stateMark(finding.state), cardLink(finding.card), ` ${finding.title}`));
  if (!rows.length) {
    box.append(make("p", { className: "stat", textContent: "No card supports this yet." }));
    return box;
  }
  box.append(make("div", { className: "stat", textContent: `supporting cards: ${tally(rows)}` }), progress(rows));
  for (const repo of [...new Set(rows.map(r => r.repo))].sort()) {
    const own = rows.filter(r => r.repo === repo);
    const shown = [...own.filter(r => !finished(r)), ...own.filter(finished)];
    box.append(make("div", { className: "byrepo" },
      make("h4", {}, repo, make("div", { className: "stat", textContent: tally(own) })),
      make("ul", {}, ...shown.map(cardItem))));
  }
  return box;
}

// the rows of each kind: a goal's stands under nothing, a finding's under its goal, a supporter's under both
const ofKind = (rows, kind) => rows.filter(r => r.kind === kind);

function goalTree(top, rows) {
  const heads = ofKind(rows, "finding"), cards = ofKind(rows, "supporter");
  // a card that supports two findings is one card of the goal
  const distinct = [...new Map(cards.map(r => [r.card, r])).values()];
  STAT.textContent = `findings: ${tally(heads)}; supporting cards: ${tally(distinct)}`;
  return [
    make("h2", {}, stateMark(top.state), cardLink(top.card), ` ${top.title}`), progress(distinct),
    ...heads.map(head => findingBox(head, cards.filter(r => r.finding === head.card))),
  ];
}

function goalList(rows, repo) {
  const tops = ofKind(rows, "goal");
  STAT.textContent = `${repo}: ${tops.length} goals with findings`;
  return [make("ul", {}, ...tops.map(top => make("li", {},
    stateMark(top.state), make("a", { href: `#${top.card}`, textContent: top.card }), ` ${top.title}`)))];
}

async function show(always) {
  const at = decodeURIComponent(location.hash.slice(1)), repo = at.split(":")[0];
  if (!repo) { STAT.textContent = "Name a repo or a goal in the address, as #github:W484."; return; }
  let text;
  try {
    const reply = await fetch(`supports/${encodeURIComponent(repo)}.json`);
    if (!reply.ok) throw new Error(`supports/${repo}.json answered ${reply.status}`);
    text = await reply.text();
  } catch (e) { STAT.textContent = `not up to date: ${e.message}`; return; }
  if (text === drawn && !always) return;
  drawn = text;
  const all = JSON.parse(text), top = ofKind(all, "goal").find(r => r.card === at);
  STAT.textContent = "";
  if (at === repo) TREE.replaceChildren(...goalList(all, repo));
  else if (top) TREE.replaceChildren(...goalTree(top, all.filter(r => r.goal === at)));
  else TREE.replaceChildren(make("p", { textContent: `${at} is not an open goal with findings.` }));
  Object.assign(UP, { href: `#${repo}`, textContent: `goals of ${repo}`, hidden: at === repo });
  document.title = `${at} - nemik goals`;
}

window.addEventListener("hashchange", () => show(true));
show(true);
setInterval(show, 60000);
