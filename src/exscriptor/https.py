"""HTTPS requests that work on any Python and pass the platform's edge.

A python.org framework build ships without CA certificates until its
« Install Certificates » step runs, and every request then fails with
CERTIFICATE_VERIFY_FAILED. The context uses the default store when it holds
certificates, else the first operating-system CA bundle found (the standard
locations on macOS, Debian/Ubuntu and Red Hat, not machine paths).
Verification is never turned off.

Vetera Novis's edge refuses Python's default User-Agent with a 403, so
every request names the library instead. A request without its own timeout
gives up after 120 seconds.
"""
from __future__ import annotations

import functools
import os
import ssl
import urllib.request

from exscriptor import __version__

SYSTEM_BUNDLES = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt",
                  "/etc/pki/tls/certs/ca-bundle.crt")
USER_AGENT = f"exscriptor/{__version__}"


@functools.cache
def ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    if ctx.cert_store_stats().get("x509_ca"):
        return ctx
    for path in SYSTEM_BUNDLES:
        if os.path.exists(path):
            try:
                candidate = ssl.create_default_context(cafile=path)
            except (ssl.SSLError, OSError):
                continue  # present but unloadable: try the next
            if candidate.cert_store_stats().get("x509_ca"):
                return candidate
    raise RuntimeError(
        "No usable CA certificate store found (default store is empty and none of "
        f"{', '.join(SYSTEM_BUNDLES)} loaded any CA certificates)."
    )


def urlopen(request: urllib.request.Request | str, timeout: float = 120):
    if isinstance(request, str):
        request = urllib.request.Request(request)
    if not request.has_header("User-agent"):
        request.add_header("User-Agent", USER_AGENT)
    return urllib.request.urlopen(request, timeout=timeout, context=ssl_context())
