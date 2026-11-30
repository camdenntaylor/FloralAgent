"""A. Search approved portfolio captions with the same text encoder used at import."""
from uuid import UUID

from app.contracts import PortfolioMatch


def embed_text(text: str) -> list[float]:
    """Use EMBEDDING_MODEL for reviewed captions and search queries. Validate 1536 dimensions."""
    raise NotImplementedError("Implement the shared text encoder")


def search_portfolio(florist_id: UUID, query: str, limit: int = 3) -> list[PortfolioMatch]:
    """Embed query, rank approved rows within florist scope by cosine similarity,
    discard weak matches and sign the private object paths for browser display.
    Choose the relevance threshold with the florist using example queries.
    """
    raise NotImplementedError("Implement scoped semantic search")
