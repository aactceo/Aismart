"""Smart archive: indexes a user's documents for search by keyword and by meaning, offline."""
from .arabic import normalize, tokens
from .index import Archive, SearchHit

__all__ = ["Archive", "SearchHit", "normalize", "tokens"]
