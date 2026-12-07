"""Shared HTTP client factory.

Uses an explicit proxy from the environment with trust_env=False: some
environments carry NO_PROXY values (bracketed IPv6) that httpx's env
parser rejects, which would otherwise break every provider call.
"""

from __future__ import annotations

import os
import ssl

import httpx


def env_proxy() -> str | None:
    for var in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        value = os.environ.get(var, "").strip()
        if value:
            return value
    return None


def _verify() -> ssl.SSLContext | bool:
    """TLS verification context honoring SSL_CERT_FILE when set."""
    ca_file = os.environ.get("SSL_CERT_FILE", "").strip()
    if ca_file:
        return ssl.create_default_context(cafile=ca_file)
    return True


def make_client(
    timeout: float = 60.0,
    transport: httpx.AsyncBaseTransport | None = None,
    follow_redirects: bool = False,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=timeout,
        transport=transport,
        follow_redirects=follow_redirects,
        proxy=env_proxy() if transport is None else None,
        verify=_verify(),
        trust_env=False,
    )
