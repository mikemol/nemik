# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1949: resolve a named endpoint to a URL through the host's file, in tree.

A port of mikemol.endpoints.resolve (endpoints_path, base_url) so waitemit and waitlog need no
mikemol library for it (docs/waitemit-codon.md, nemik:W2567). The same contract: every failure is
"no answer" (an empty string here, None there), never an exception. The file is read with hostroot's
flat-JSON reader, which a one-element list reads the same as a string, the one place this differs
from the library. A test holds it equal to the library on a table of environments and files.
"""

from pathlib import Path

from nemik.hostroot import fields

ENV = "MIKEMOL_ENDPOINTS"
HOME_FILE = ".config/mikemol/endpoints.json"


def endpoints_path(environ: dict[str, str]) -> str:
    """Name the host's endpoints file: the variable's path, else the file luthen publishes.

    Returns:
        The path, or an empty string when neither the variable nor HOME is set.

    """
    path = environ.get(ENV, "")
    if path:
        return path
    home = environ.get("HOME", "")
    if home:
        return str(Path(home) / HOME_FILE)
    return ""


def scheme_of(url: str) -> str:
    """Give a URL's scheme, lower case.

    Returns:
        The text before the first colon when a colon and two slashes follow it, else an empty
        string.

    """
    at = url.find("://")
    if at <= 0:
        return ""
    return url[:at].lower()


def base_url(name: str, environ: dict[str, str]) -> str:
    """Resolve an endpoint name through the host's file.

    Returns:
        The base URL, or an empty string when no endpoints file is named, it is unreadable, it is
        not a JSON object, it holds no such name, or the value is not an http(s) URL.

    """
    path = endpoints_path(environ)
    if not path:
        return ""
    try:
        doc = fields(Path(path).read_text(encoding="utf-8"))
    except OSError:
        return ""
    except ValueError:
        return ""
    items = doc.get(name, [])
    if len(items) != 1:
        return ""
    if scheme_of(items[0]) in {"http", "https"}:
        return items[0]
    return ""
