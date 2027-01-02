"""One way to reach the internet safely from a packaged app."""
from __future__ import annotations

import os
import ssl

# A packaged Python can look for the computer's certificates where they were on the machine that built it.
_CERTS = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt",
          "/etc/ssl/ca-bundle.pem")


def context() -> ssl.SSLContext:
    """Always checks who is at the other end."""
    c = ssl.create_default_context()
    if not c.cert_store_stats()["x509_ca"]:
        for p in _CERTS:
            if os.path.exists(p):
                try:
                    c.load_verify_locations(p)
                    break
                except (OSError, ssl.SSLError):
                    pass
    return c


def root(e: BaseException) -> BaseException:
    """What really went wrong, under our own message."""
    while True:
        under = e.__cause__ or (e.reason if isinstance(getattr(e, "reason", None), BaseException) else None)
        if under is None:
            return e
        e = under
