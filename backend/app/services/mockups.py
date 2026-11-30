"""C. Generate from the confirmed client vision and the florist's actual images."""
from uuid import UUID

from app.contracts import Concept, ConceptRequest


async def create_concept(
    florist_id: UUID, session_id: UUID, request: ConceptRequest,
) -> Concept:
    """Caller verifies session ownership. Resolve 1-3 distinct selected IDs against
    approved evidence shown in this session for this florist. Load actual image
    bytes from private storage. Build the prompt from request.vision, approved
    style summary and reference captions. Supply BOTH prompt and images to an
    image-conditioned generation API. Store the output privately and save model,
    reference IDs and confirmed vision with the concept. Return a signed URL.
    Reserve (session_id, request_id) before the paid call. Reuse a completed result,
    reject changed inputs under the same key, and avoid automatic replay of an
    ambiguous provider timeout. Never put a generated concept in the portfolio.
    """
    raise NotImplementedError("Implement reference-guided concept generation")
