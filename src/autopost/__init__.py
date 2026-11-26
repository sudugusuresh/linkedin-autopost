"""linkedin-autopost: research -> draft -> render -> approve on Telegram -> publish."""

__version__ = "0.1.0"

# Verify TLS with the operating system's certificate store (Windows store / Ubuntu
# ca-certificates) instead of Python's bundled list. Without this, machines whose
# antivirus or proxy inspects HTTPS fail with CERTIFICATE_VERIFY_FAILED on LinkedIn and
# Telegram calls. Certificates are still fully verified.
try:
    import truststore as _truststore

    _truststore.inject_into_ssl()
except ImportError:  # pragma: no cover - dependency is declared in pyproject
    pass
