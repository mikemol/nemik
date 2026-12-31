# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""The two things nemik does with a backend's URL: take its parts, and write a query (nemik:W3374).

nemik.witnesses and nemik.endpoint took urllib.parse for them, which the pinned Codon does not
have, and so put that wall on every module that imports either. A base is an address that luthen
declares or the environment names, `http://host:port`, with a path or none. It is not any URL:
nothing here reads a query, a fragment or a user out of one.
"""

from nemik.urnbase import segment

SCHEMES = ("http", "https")


class Base:
    """The parts of a backend's address."""

    scheme: str
    host: str
    path: str

    def __init__(self, scheme: str, host: str, path: str) -> None:
        """Hold the scheme, the host with its port, and the path, "" or starting with a slash."""
        self.scheme = scheme
        self.host = host
        self.path = path


def base_of(url: str) -> Base:
    """Take a backend's address apart.

    Args:
        url: The address, as `http://host:port` or with a path after it.

    Returns:
        Its parts; the path has no slash at its end.

    Raises:
        ValueError: It is not http or https, or names no host. An address without its scheme was
            read as a path with no host, and the connection then failed on an empty name.

    """
    scheme, _, rest = url.partition("://")
    host, slash, path = rest.partition("/")
    if scheme not in SCHEMES or not host:
        msg = f"not an address of a backend: {url}"
        raise ValueError(msg)
    return Base(scheme, host, (slash + path).rstrip("/"))


def query_of(params: dict[str, str]) -> str:
    """Write the query of a request.

    Args:
        params: Each name and its value.

    Returns:
        `name=value` for each, joined by `&`, every byte outside RFC 3986's unreserved characters
        escaped. A space is %20 and not the plus sign that a form writes.

    """
    return "&".join([f"{segment(k)}={segment(v)}" for k, v in params.items()])
