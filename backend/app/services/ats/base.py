"""Abstract base interface for ATS (Applicant Tracking System) adapters.

All adapters are implemented against official vendor API documentation and fixtures.
Marked UNVERIFIED against live endpoints.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit


@dataclass(frozen=True)
class AtsRef:
    ats_type: str
    token: str
    posting_id: Optional[str] = None
    base_url: Optional[str] = None


class AtsAdapter(ABC):
    """Interface for vendor-specific ATS integration."""

    @property
    @abstractmethod
    def ats_type(self) -> str:
        """Name of the ATS vendor (e.g. greenhouse, lever, ashby, workable)."""
        pass

    @abstractmethod
    def detect(self, url: str) -> Optional[AtsRef]:
        """Detect if the URL points to this ATS and extract vendor reference."""
        pass

    @abstractmethod
    def list_postings(self, ref: AtsRef, client: Any = None) -> List[Dict[str, Any]]:
        """List postings for this ATS token. UNVERIFIED against live endpoints."""
        pass

    @abstractmethod
    def get_posting(self, ref: AtsRef, posting_id: str, client: Any = None) -> Optional[Dict[str, Any]]:
        """Fetch a specific posting. UNVERIFIED against live endpoints."""
        pass

