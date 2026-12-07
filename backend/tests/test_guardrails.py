"""Evidence that the human-approval gate and cost caps are enforced in code, not by prompt.

These run without a database: Supabase access is replaced with small in-memory fakes, so every
test exercises the real guardrail logic in `proposals.py`, `live_runner._run_tool`, `mockups.py`
and the API routes.
"""
import asyncio
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.agent import live_runner
from app.config import settings
from app.contracts import Concept, ConceptProposal, Vision
from app.main import app
from app.services import image_gen, mockups, proposals
from app.services.image_gen import ImageCapReached
from app.services.mockups import ConceptGenerationError, ConceptValidationError
from app.services.proposals import (
    ProposalBlocked,
    ProposalNotFound,
    ProposalStateError,
    check_proposal,
)
from app.services.sessions import MAX_CONCEPTS_PER_SESSION

SESSION = uuid4()
PHOTO_A, PHOTO_B, PHOTO_C, PHOTO_D = (uuid4() for _ in range(4))
GOOD_VISION = Vision(
    venue="Barn", palette=["blush", "ivory"], flowers=["peony"], arrangement="loose bouquet"
)


def _check(vision=GOOD_VISION, refs=None, seen=None, concepts=0, pending=0):
    refs = [PHOTO_A] if refs is None else refs
    seen = {PHOTO_A, PHOTO_B, PHOTO_C, PHOTO_D} if seen is None else seen
    return check_proposal(vision, refs, seen, concepts, pending)


# --- pure rule checks -------------------------------------------------------------------


def test_clean_proposal_passes_every_check():
    assert _check() == []


def test_vision_needs_palette_and_arrangement():
    assert "incomplete_vision" in _check(vision=Vision(arrangement="bouquet"))
    assert "incomplete_vision" in _check(vision=Vision(palette=["blush"], arrangement="  "))


def test_needs_between_one_and_three_references():
    assert "no_references" in _check(refs=[])
    assert "too_many_references" in _check(refs=[PHOTO_A, PHOTO_B, PHOTO_C, PHOTO_D])
    assert _check(refs=[PHOTO_A, PHOTO_B, PHOTO_C]) == []


def test_duplicate_references_count_once():
    assert _check(refs=[PHOTO_A, PHOTO_A, PHOTO_A, PHOTO_A]) == []


def test_references_must_have_been_shown_to_the_client():
    assert "unseen_reference" in _check(refs=[uuid4()])
    assert "unseen_reference" in _check(refs=[PHOTO_A, uuid4()])


def test_session_concept_cap_is_enforced():
    assert _check(concepts=MAX_CONCEPTS_PER_SESSION - 1) == []
    assert "concept_cap_reached" in _check(concepts=MAX_CONCEPTS_PER_SESSION)


def test_only_one_pending_proposal_at_a_time():
    assert "pending_exists" in _check(pending=1)


def test_violations_are_all_reported():
    codes = _check(vision=Vision(), refs=[], concepts=99, pending=1)
    assert {"incomplete_vision", "no_references", "concept_cap_reached", "pending_exists"} <= set(codes)


# --- in-memory stand-ins for the database ----------------------------------------------


class FakeProposalDb:
    """Replaces proposals.py's database helpers with a dict so state changes are inspectable."""

    def __init__(self, monkeypatch, seen=None, concepts=0, pending=0):
        self.rows: dict[UUID, dict] = {}
        self.events: list[tuple[str, str]] = []
        self.concept_calls: list[UUID] = []  # request_ids passed to create_concept
        self.requested_refs: list[list[UUID]] = []  # photos passed to create_concept
        self.concepts = concepts
        self.fail_generation: Exception | None = None
        self.placeholder = False
        self._concept_for: dict[UUID, Concept] = {}
        self.pending_count = pending
        seen = {PHOTO_A, PHOTO_B, PHOTO_C} if seen is None else seen

        monkeypatch.setattr(proposals, "seen_item_ids", lambda _sid: set(seen))
        monkeypatch.setattr(proposals, "count_concepts", lambda _sid: self.concepts)
        monkeypatch.setattr(proposals, "_pending_count", lambda _sid: self.pending_count)
        monkeypatch.setattr(
            proposals,
            "log_guardrail_event",
            lambda _sid, event, reason="", proposal_id=None: self.events.append((event, reason)),
        )
        monkeypatch.setattr(proposals, "get_client", self._client)
        monkeypatch.setattr(proposals, "_load_row", self._load_row)
        monkeypatch.setattr(proposals, "_set_status", self._set_status)
        monkeypatch.setattr(proposals, "proposal_from_row", self._to_contract)
        monkeypatch.setattr(proposals, "create_concept", self._create_concept)

    # supabase insert(...).execute() chain, used only by create_proposal
    def _client(self):
        db = self

        class Table:
            def insert(self, payload):
                self.payload = payload
                return self

            def execute(self):
                row = {
                    "id": str(uuid4()),
                    "request_id": str(uuid4()),
                    "status": "pending",
                    "concept_id": None,
                    **self.payload,
                }
                db.rows[UUID(row["id"])] = row
                return type("R", (), {"data": [row]})()

        class Client:
            def table(self, _name):
                return Table()

        return Client()

    def _load_row(self, _session_id, proposal_id):
        if proposal_id not in self.rows:
            raise ProposalNotFound("Proposal not found for this session.")
        return dict(self.rows[proposal_id])

    def _set_status(self, proposal_id, status, **extra):
        self.rows[proposal_id].update({"status": status, **extra})

    @staticmethod
    def _to_contract(row):
        return ConceptProposal(
            proposal_id=UUID(str(row["id"])),
            status=row["status"],
            vision=Vision.model_validate(row["vision"]),
            reference_ids=[UUID(str(x)) for x in row["reference_ids"]],
            rationale=row.get("rationale", ""),
        )

    def _create_concept(self, _florist_id, _session_id, request):
        self.concept_calls.append(request.request_id)
        self.requested_refs.append(list(request.reference_ids))
        if self.fail_generation:
            raise self.fail_generation
        concept = self._concept_for.setdefault(
            request.request_id,
            Concept(
                concept_id=uuid4(),
                display_url="http://x/c.png",
                vision=request.vision,
                reference_ids=request.reference_ids,
                status="pending_review",
                placeholder=self.placeholder,
            ),
        )
        return concept

    def make_pending(self) -> UUID:
        proposal = proposals.create_proposal(SESSION, GOOD_VISION, [PHOTO_A], "blush bouquet")
        self.events.clear()
        return proposal.proposal_id


@pytest.fixture
def db(monkeypatch):
    return FakeProposalDb(monkeypatch)


# --- creating proposals never generates an image ---------------------------------------


def test_creating_a_proposal_saves_it_pending_and_generates_nothing(db):
    pid = proposals.create_proposal(SESSION, GOOD_VISION, [PHOTO_A], "blush bouquet").proposal_id
    assert db.rows[pid]["status"] == "pending"
    assert db.concept_calls == []
    assert db.events == [("proposal_created", "blush bouquet")]


def test_blocked_proposal_is_logged_and_never_saved(monkeypatch):
    db = FakeProposalDb(monkeypatch, concepts=MAX_CONCEPTS_PER_SESSION)
    with pytest.raises(ProposalBlocked) as err:
        proposals.create_proposal(SESSION, GOOD_VISION, [PHOTO_A], "again")
    assert err.value.reasons == ["concept_cap_reached"]
    assert db.rows == {}
    assert db.events == [("proposal_blocked", "concept_cap_reached")]


# --- the agent tool can only propose, and is blocked by code ---------------------------


def _tool(args, session_id=SESSION, vision=GOOD_VISION, retrieved=None):
    result, _ = live_runner._run_tool(
        "propose_concept", args, uuid4(), "msg", vision, list(retrieved or []), session_id
    )
    return result


def test_agent_tool_returns_a_proposal_and_says_nothing_was_generated(db):
    result = _tool({"reference_item_ids": [str(PHOTO_A)], "rationale": "client wants a mockup"})
    assert result["ok"] is True
    assert "No image has been generated" in result["note"]
    assert db.concept_calls == []


def test_agent_tool_accepts_photos_found_earlier_in_the_same_turn(monkeypatch):
    db = FakeProposalDb(monkeypatch, seen=set())
    fresh = uuid4()
    assert _tool({"reference_item_ids": [str(fresh)]}, retrieved=[fresh])["ok"] is True
    assert db.rows


def test_agent_tool_cannot_use_a_photo_the_client_never_saw(db):
    result = _tool({"reference_item_ids": [str(uuid4())]})
    assert result["ok"] is False
    assert "unseen_reference" in result["codes"]
    assert db.rows == {}


def test_agent_tool_rejects_invented_ids(db):
    result = _tool({"reference_item_ids": ["not-a-real-id"]})
    assert result["ok"] is False
    assert "unseen_reference" in result["codes"]


def test_agent_tool_blocks_incomplete_vision(db):
    result = _tool({"reference_item_ids": [str(PHOTO_A)]}, vision=Vision(venue="Barn"))
    assert result["ok"] is False
    assert "incomplete_vision" in result["codes"]
    assert ("proposal_blocked", "incomplete_vision") in db.events
    # The note the agent reads next to its reply must tell the client what to do next.
    assert "go ahead" in result["note"]
    assert "automatically" in result["note"]


def test_other_blocks_keep_the_generic_note(monkeypatch):
    FakeProposalDb(monkeypatch, pending=1)
    result = _tool({"reference_item_ids": [str(PHOTO_A)]})
    assert "go ahead" not in result["note"]


def test_agent_tool_blocks_a_second_pending_proposal(monkeypatch):
    db = FakeProposalDb(monkeypatch, pending=1)
    result = _tool({"reference_item_ids": [str(PHOTO_A)]})
    assert result["ok"] is False
    assert result["codes"] == ["pending_exists"]
    assert db.rows == {}


def test_agent_tool_without_a_session_is_refused(db):
    result = _tool({"reference_item_ids": [str(PHOTO_A)]}, session_id=None)
    assert result["ok"] is False


def test_agent_has_no_tool_that_generates_images():
    names = {tool["function"]["name"] for tool in live_runner.OPENAI_TOOLS}
    names |= {d.name for d in live_runner.SEARCH_TOOL.function_declarations}
    assert "propose_concept" in names
    assert not {n for n in names if "generate" in n or "create_concept" in n}


# --- approval is the only door to an image ----------------------------------------------


def _approve(pid):
    return asyncio.run(proposals.approve_proposal(SESSION, pid))


def test_approving_generates_exactly_one_concept(db):
    pid = db.make_pending()
    concept = _approve(pid)
    assert db.rows[pid]["status"] == "generated"
    assert db.rows[pid]["concept_id"] == str(concept.concept_id)
    assert len(db.concept_calls) == 1
    assert [e for e, _ in db.events] == ["proposal_approved", "concept_generated"]


def test_approving_twice_returns_the_same_concept_and_logs_once(db):
    pid = db.make_pending()
    first, second = _approve(pid), _approve(pid)
    assert first.concept_id == second.concept_id
    assert len(set(db.concept_calls)) == 1  # same request_id both times, so no second image
    assert [e for e, _ in db.events].count("concept_generated") == 1


def test_placeholder_result_is_flagged_for_the_ui(db):
    db.placeholder = True
    pid = db.make_pending()
    assert _approve(pid).placeholder is True
    assert ("concept_generated", "placeholder") in db.events


def test_rejected_proposal_can_never_be_approved(db):
    pid = db.make_pending()
    proposals.reject_proposal(SESSION, pid)
    with pytest.raises(ProposalStateError):
        _approve(pid)
    assert db.concept_calls == []
    assert ("approve_blocked", "state_rejected") in db.events


def test_reject_is_idempotent_but_cannot_undo_a_generated_image(db):
    pid = db.make_pending()
    proposals.reject_proposal(SESSION, pid)
    proposals.reject_proposal(SESSION, pid)
    assert [e for e, _ in db.events].count("proposal_rejected") == 1
    other = proposals.create_proposal(SESSION, GOOD_VISION, [PHOTO_B], "x").proposal_id
    _approve(other)
    with pytest.raises(ProposalStateError):
        proposals.reject_proposal(SESSION, other)


def test_cap_is_rechecked_at_approval_time(db):
    pid = db.make_pending()
    db.concepts = MAX_CONCEPTS_PER_SESSION  # budget used up after the proposal was made
    with pytest.raises(ProposalBlocked):
        _approve(pid)
    assert db.concept_calls == []
    assert db.rows[pid]["status"] == "pending"
    assert ("approve_blocked", "concept_cap_reached") in db.events


def test_failed_generation_marks_the_proposal_failed(db):
    pid = db.make_pending()
    db.fail_generation = RuntimeError("boom")
    with pytest.raises(RuntimeError):
        _approve(pid)
    assert db.rows[pid]["status"] == "failed"
    assert ("generation_failed", "RuntimeError") in db.events
    db.fail_generation = None
    with pytest.raises(ProposalStateError):
        _approve(pid)


def test_image_service_outage_leaves_the_approval_retryable(db):
    pid = db.make_pending()
    db.fail_generation = ConceptGenerationError("Gemini unavailable")
    with pytest.raises(ConceptGenerationError):
        _approve(pid)
    assert db.rows[pid]["status"] == "approved"
    assert ("generation_failed", "retryable") in db.events
    db.fail_generation = None
    concept = _approve(pid)
    assert db.rows[pid]["status"] == "generated"
    assert db.rows[pid]["concept_id"] == str(concept.concept_id)


def test_unknown_proposal_is_not_found(db):
    with pytest.raises(ProposalNotFound):
        _approve(uuid4())


# --- API routes map guardrail failures to the right HTTP status ------------------------

http = TestClient(app)


@pytest.fixture
def live_routes(monkeypatch):
    monkeypatch.setattr(settings, "app_mode", "live")
    monkeypatch.setattr("app.main.load_session", lambda _sid: object())


def _approve_url(pid):
    return f"/api/sessions/{SESSION}/proposals/{pid}/approve"


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (ProposalBlocked(["concept_cap_reached"]), 400),
        (ProposalStateError("already rejected"), 409),
        (ProposalNotFound("missing"), 404),
        (ConceptValidationError("bad refs"), 400),
    ],
)
def test_approve_route_status_codes(live_routes, monkeypatch, error, status):
    async def boom(*_args):
        raise error

    monkeypatch.setattr("app.main.approve_proposal", boom)
    assert http.post(_approve_url(uuid4())).status_code == status


def test_approve_route_returns_the_concept(live_routes, monkeypatch):
    concept = Concept(
        concept_id=uuid4(),
        display_url=None,
        vision=GOOD_VISION,
        reference_ids=[PHOTO_A],
        status="pending_review",
    )

    async def ok(*_args):
        return concept

    monkeypatch.setattr("app.main.approve_proposal", ok)
    response = http.post(_approve_url(uuid4()))
    assert response.status_code == 200
    assert response.json()["status"] == "pending_review"


def test_approve_route_needs_live_mode(monkeypatch):
    monkeypatch.setattr(settings, "app_mode", "demo")
    assert http.post(_approve_url(uuid4())).status_code == 400


# --- the explicit /mockups button obeys the same session cap ----------------------------


class _Query:
    """Chainable stand-in for a supabase query that finds nothing."""

    def __getattr__(self, _name):
        return lambda *_a, **_k: self

    def execute(self):
        return type("R", (), {"data": [], "count": 0})()


def test_mockups_button_is_capped_per_session(monkeypatch):
    events = []
    monkeypatch.setattr(mockups, "get_client", lambda: type("C", (), {"table": lambda *_: _Query()})())
    monkeypatch.setattr(mockups, "count_concepts", lambda _sid: MAX_CONCEPTS_PER_SESSION)
    monkeypatch.setattr(
        mockups, "log_guardrail_event", lambda _sid, event, reason="", proposal_id=None: events.append(event)
    )
    request = mockups.ConceptRequest(vision=GOOD_VISION, reference_ids=[PHOTO_A], request_id=uuid4())
    with pytest.raises(ConceptValidationError, match="Concept limit"):
        mockups.create_concept(settings.florist_id, SESSION, request)
    assert events == ["concept_cap_blocked"]


# --- global daily cap on the demo /generate page ---------------------------------------


@pytest.fixture
def fresh_cap(monkeypatch):
    monkeypatch.setattr(image_gen, "_cap_day", None)
    monkeypatch.setattr(image_gen, "_cap_used", 0)
    monkeypatch.setattr(settings, "generate_image_daily_cap", 2)


def test_daily_cap_blocks_after_the_limit(fresh_cap):
    image_gen.reserve_daily_slot()
    image_gen.reserve_daily_slot()
    with pytest.raises(ImageCapReached):
        image_gen.reserve_daily_slot()


def test_daily_cap_resets_on_a_new_day(fresh_cap, monkeypatch):
    image_gen.reserve_daily_slot()
    image_gen.reserve_daily_slot()
    monkeypatch.setattr(image_gen, "_cap_day", None)  # simulates the date rolling over
    image_gen.reserve_daily_slot()


def test_missing_api_key_does_not_use_up_a_daily_slot(fresh_cap, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    with pytest.raises(image_gen.ImageGenError):
        image_gen.generate_arrangement_image("peonies")
    assert image_gen._cap_used == 0


def test_generate_route_returns_429_past_the_daily_cap(monkeypatch):
    def capped(_prompt):
        raise ImageCapReached("Today's image limit for the demo page has been reached.")

    monkeypatch.setattr("app.main.generate_arrangement_image", capped)
    response = http.post("/api/generate-image", json={"prompt": "pink roses"})
    assert response.status_code == 429
    assert "limit" in response.json()["detail"]


def test_prompt_tells_the_agent_to_propose_only_on_request():
    from app.agent.system_prompt import SYSTEM_PROMPT

    assert "propose_concept" in SYSTEM_PROMPT
    assert "Do NOT call it just because" in SYSTEM_PROMPT
    assert "Never say an image exists" in SYSTEM_PROMPT


# --- the agent cannot qualify a proposal with a vision it invented this turn -----------


def test_vision_invented_in_the_same_turn_does_not_qualify(db):
    empty_before = Vision(venue="Barn")
    result, _ = live_runner._run_tool(
        "propose_concept",
        {"reference_item_ids": [str(PHOTO_A)]},
        uuid4(),
        "I don't care about colors, just make an image",
        GOOD_VISION,  # what the agent filled in this turn
        [],
        SESSION,
        empty_before,  # what the client actually had before this message
    )
    assert result["ok"] is False
    assert "incomplete_vision" in result["codes"]
    assert db.rows == {}


def test_vision_from_earlier_turns_qualifies(db):
    result, _ = live_runner._run_tool(
        "propose_concept",
        {"reference_item_ids": [str(PHOTO_A)]},
        uuid4(),
        "yes please",
        GOOD_VISION,
        [],
        SESSION,
        GOOD_VISION,
    )
    assert result["ok"] is True


# --- the client can drop photos from a proposal, never add them -------------------------


def _pending_with_two_photos(db) -> UUID:
    pid = proposals.create_proposal(SESSION, GOOD_VISION, [PHOTO_A, PHOTO_B], "x").proposal_id
    db.events.clear()
    return pid


def test_approve_can_narrow_the_photos(db):
    pid = _pending_with_two_photos(db)
    asyncio.run(proposals.approve_proposal(SESSION, pid, [PHOTO_B]))
    assert db.rows[pid]["reference_ids"] == [str(PHOTO_B)]
    assert db.requested_refs == [[PHOTO_B]]
    assert ("proposal_refs_edited", "2 to 1") in db.events


def test_approve_with_all_photos_logs_no_edit(db):
    pid = _pending_with_two_photos(db)
    asyncio.run(proposals.approve_proposal(SESSION, pid, [PHOTO_B, PHOTO_A]))
    assert db.requested_refs == [[PHOTO_A, PHOTO_B]]
    assert "proposal_refs_edited" not in [e for e, _ in db.events]


def test_approve_cannot_add_a_photo(db):
    pid = _pending_with_two_photos(db)
    with pytest.raises(ProposalBlocked) as err:
        asyncio.run(proposals.approve_proposal(SESSION, pid, [PHOTO_A, PHOTO_C]))
    assert err.value.reasons == ["reference_not_in_proposal"]
    assert db.concept_calls == []
    assert db.rows[pid]["status"] == "pending"


def test_approve_cannot_remove_every_photo(db):
    pid = _pending_with_two_photos(db)
    with pytest.raises(ProposalBlocked) as err:
        asyncio.run(proposals.approve_proposal(SESSION, pid, []))
    assert err.value.reasons == ["no_references"]
    assert db.concept_calls == []


def test_photo_list_is_ignored_after_generation(db):
    pid = _pending_with_two_photos(db)
    first = asyncio.run(proposals.approve_proposal(SESSION, pid, [PHOTO_A, PHOTO_B]))
    again = asyncio.run(proposals.approve_proposal(SESSION, pid, [PHOTO_B]))
    assert first.concept_id == again.concept_id
    assert db.requested_refs[0] == db.requested_refs[1] == [PHOTO_A, PHOTO_B]


def test_approve_route_passes_the_photo_list_through(live_routes, monkeypatch):
    seen = {}

    async def capture(_sid, _pid, reference_ids=None):
        seen["refs"] = reference_ids
        return Concept(
            concept_id=uuid4(),
            display_url=None,
            vision=GOOD_VISION,
            reference_ids=[PHOTO_A],
            status="pending_review",
        )

    monkeypatch.setattr("app.main.approve_proposal", capture)
    assert http.post(_approve_url(uuid4()), json={"reference_ids": [str(PHOTO_A)]}).status_code == 200
    assert seen["refs"] == [PHOTO_A]
    assert http.post(_approve_url(uuid4())).status_code == 200
    assert seen["refs"] is None


# --- prompt wording ---------------------------------------------------------------------


def test_prompt_limits_what_the_agent_may_record_and_how_it_declines():
    from app.agent.system_prompt import SYSTEM_PROMPT

    assert "Never invent a palette, flowers, or" in SYSTEM_PROMPT
    assert "names what you cannot help with" in SYSTEM_PROMPT
    assert "never say you need their approval before you propose it" in SYSTEM_PROMPT
    assert "Only the vision from earlier messages counts" in SYSTEM_PROMPT
    assert "go ahead" in SYSTEM_PROMPT
    assert "Do not promise to set it up automatically" in SYSTEM_PROMPT
