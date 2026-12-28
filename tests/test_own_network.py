# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3225: a bazel test sees no interface of the host, so none can change under a page."""

import os
import socket
from http.server import BaseHTTPRequestHandler

import pytest

from nemik.serve import PageServer


def test_loopback_is_the_only_interface_and_it_is_up() -> None:
    """MUTANT: without the tag block-network in BUILD.bazel the host's interfaces are here."""
    if "TEST_SRCDIR" not in os.environ:
        pytest.skip("only bazel gives a test a network namespace of its own")
    assert [name for _, name in socket.if_nameindex()] == ["lo"]
    # an address can be taken while loopback is down; only a connection shows that it is up
    with PageServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as server:
        socket.create_connection(("127.0.0.1", server.server_port)).close()
