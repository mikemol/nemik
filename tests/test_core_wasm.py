# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W820, W828: the committed core.wasm is the one its hash names, and the server serves it."""

import hashlib
import http.client
import threading
from importlib.resources import files
from pathlib import Path

from nemik.serve import PAGE_FILES, Model, PageServer, handler

WEB = Path(str(files("nemik.web")))
MAGIC = b"\0asm"


def test_the_committed_module_matches_its_hash() -> None:
    """tools/build_wasm.sh made it; a hand edit or a stale rebuild changes the hash."""
    named, _, name = (WEB / "core.wasm.sha256").read_text().strip().partition("  ")
    assert name == "core.wasm"
    assert hashlib.sha256((WEB / "core.wasm").read_bytes()).hexdigest() == named


def test_the_module_is_a_wasm_binary() -> None:
    """It starts with the wasm magic number."""
    assert (WEB / "core.wasm").read_bytes()[:4] == MAGIC


def test_the_module_names_no_home_directory() -> None:
    """nemik:W3194: it is published, and Codon writes the paths it was built from into it."""
    held = (WEB / "core.wasm").read_bytes()
    assert b"/stdlib/internal/" in held, "Codon's paths are not written as they were"
    assert b"/home/" not in held


def test_the_server_answers_it_as_application_wasm(tmp_path: Path) -> None:
    """GET /core.wasm is the file's bytes under the wasm media type the browser needs."""
    httpd = PageServer(("127.0.0.1", 0), handler(Model(tmp_path)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = int(httpd.server_address[1])
    try:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=None)
        connection.request("GET", "/core.wasm")
        reply = connection.getresponse()
        got = (reply.status, reply.getheader("Content-Type"), reply.read())
        connection.close()
    finally:
        httpd.shutdown()
    assert got == (200, PAGE_FILES["core.wasm"], (WEB / "core.wasm").read_bytes())
