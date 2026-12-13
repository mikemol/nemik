# waitemit and waitlog under Codon (nemik:W2567)

Design note for `nemik.waitemit` (and its twin `nemik.waitlog`). Both import
`mikemol.endpoints.resolve`, `mikemol.otlp.metrics` or `.logs`, and `mikemol.otlp.sender`.
The census's first error for `waitemit` is `no module named 'mikemol.endpoints.resolve'`;
behind it sit the protobuf request (`google.protobuf.message.Message`,
`SerializeToString`) that `mikemol.otlp` builds. Those are libraries nemik does not own, so
the question is which part nemik carries itself and which part stays behind a seam.

## What the emit needs

1. Resolve the endpoint name to a base URL from the environment (`base_url`).
2. Build one OTLP metrics request: a resource plus gauge points (name, value, unit, labels,
   time in Unix nanoseconds).
3. Serialise it to protobuf wire bytes.
4. POST the bytes to `base + METRICS_PATH`, and report a failure.

Only step 3 is a Codon wall in kind (a generated protobuf message class). Steps 1, 2 and 4
are plain code that happens to live in a library.

## Decision, per piece

| piece | decision | why |
|---|---|---|
| `Sample`, `Resource` shapes | keep in nemik as plain classes | nemik already builds `Sample` rows; a class with class-level annotations compiles |
| endpoint resolve | port the lookup (env name to URL) in-tree | it is a dict read; the library adds no semantics nemik uses |
| protobuf serialise | write the wire format in-tree for the one message shape (varint, length-delimited, fixed64) | `nemik.ruler` already encodes naturals without a library; a gauge request is five nested messages, so the encoder is under 100 lines and testable by decoding |
| HTTP POST | keep behind the `Post` seam (a function argument already) | Codon has no dependable HTTP client; the caller passes the poster, and the shell supplies `post` |

## Parity witness

The in-tree encoder is held equal to `mikemol.otlp` by one test: for a table of readings,
`encode(readings)` equals `gauges(resource, readings).SerializeToString()`. That test imports
`mikemol.otlp` and so is not a Codon module; it is the oracle, the way `tests/test_ruler.py`
holds `emit_f` equal to `mikemol.rulerseq.ruler`.

## Ordering

1. Encoder and its parity test (one stack, a new module, so it must compile under Codon:
   probe first).
2. `waitemit.payload` calls the encoder; `mikemol.otlp.metrics` import goes.
3. `waitlog` follows the same way for logs (`mikemol.otlp.logs`), as its own card.
4. The shell keeps `post`/`send`; those two names are the only `mikemol.otlp` imports left,
   and `waitemit` splits into a core module and a thin shell module so the core compiles.

## Not decided here

Whether the endpoints library (`mikemol.endpoints`) should offer a Codon-clean resolve itself
is mtools'/luthen's call; this note only says nemik does not need to wait on it.
