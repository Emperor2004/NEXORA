"""Abstract interface for pluggable search backends."""

from abc import ABC, abstractmethod
from typing import Any, Dict, List


class SearchBackend(ABC):
    @property
    @abstractmethod
    def backend_id(self) -> str:
        pass

    @abstractmethod
    def search(self, query: str, max_results: int = 10) -> List[Dict[str, Any]]:
        """Execute a search query and return candidate results."""
        pass

