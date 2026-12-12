"""CiteGate citation integrity tools."""

from .audit import AuditGate
from .core import CitationVerifier, ScholarlyClient

__all__ = ["AuditGate", "CitationVerifier", "ScholarlyClient"]
__version__ = "0.1.0"
