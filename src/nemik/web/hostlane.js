// nemik:W2440 (of W1022): the host-root board's rows as the nodes and edges of a read-only host lane.
// Pure: rows in, {nodes, edges} out; fetching the board and drawing the lane are W2441 and W2442.
//
// A row is {id, state, waitsFor, gate, reading, as_of, stale} (serve.hostroot_board). Its id is a
// resource address (a Terraform address such as module.a.b_c.d["k"][0]), so the node id is the IRI
// adapter.resource_uri gives it: every character outside A-Z a-z 0-9 _ . - ~ percent-encoded.
// encodeURIComponent leaves ! ' ( ) * as they are, so those five are encoded here as well.
const HOST_STATES = ["done", "ready", "blocked"];
const HOST_UNKNOWN = "unknown";

function resourceId(base, repo, address) {
  const hex = c => "%" + c.charCodeAt(0).toString(16).toUpperCase();
  return base + repo + "/" + encodeURIComponent(address).replace(/[!'()*]/g, hex);
}

// A node carries no rank weight and is marked read-only: the lane shows the host, it does not rank it.
// A state the board does not define is drawn as unknown and kept as written in host_state. A waited
// address with no row of its own gets no edge (an edge needs both ends) and is listed in
// waits_outside, so it is shown and never dropped.
function hostLane(rows, repo, base) {
  const idOf = address => resourceId(base, repo, address);
  const known = new Set(rows.map(row => row.id));
  const nodes = rows.map(row => ({
    id: idOf(row.id),
    repo,
    symbol: row.id,
    title: row.reading || "",
    state: HOST_STATES.includes(row.state) ? row.state : HOST_UNKNOWN,
    host_state: row.state,
    gate: row.gate || "",
    as_of: row.as_of || "",
    stale: row.stale === true,
    lane: "host",
    readonly: true,
    waits_outside: (row.waitsFor || []).filter(address => !known.has(address)),
  }));
  const edges = rows.flatMap(row =>
    (row.waitsFor || [])
      .filter(address => known.has(address))
      .map(address => ({ source: idOf(row.id), target: idOf(address), kind: "waits" }))
  );
  return { nodes, edges };
}
