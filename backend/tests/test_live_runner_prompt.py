from datetime import date

from app.agent import live_runner
from app.models import Intake


def test_client_details_include_date_budget_and_items():
    intake = Intake(
        venue_type="Outdoor ballroom",
        wedding_date=date(2027, 6, 12),
        budget_range="$2,000-$3,000",
        needed_items={"centerpiece": 8, "boutonniere": 0},
    )
    text = live_runner.client_details(intake)
    assert "2027-06-12" in text
    assert "$2,000-$3,000" in text
    assert "8 x centerpiece" in text
    assert "boutonniere" not in text
    assert "do not ask for these again" in text


def test_client_details_mark_missing_date_and_budget_as_askable_once():
    text = live_runner.client_details(Intake(venue_type="Barn"))
    assert "Wedding date: not given yet" in text
    assert "not sure yet" in text


def test_client_details_without_intake():
    assert "none provided" in live_runner.client_details(None)


def test_scrub_item_ids_removes_uuids_from_prose():
    reply = (
        "Soft bouquets, as seen in styles like items "
        "00151188-c86a-490c-a3b7-46c3844c38b0 and e603d4a3-8adc-45b8-a4fc-934b20b5c6cd. "
        "What palette do you want?"
    )
    cleaned = live_runner.scrub_item_ids(reply)
    assert "00151188" not in cleaned
    assert "e603d4a3" not in cleaned
    assert "styles like the examples shown here." in cleaned
    assert cleaned.endswith("What palette do you want?")


def test_scrub_item_ids_leaves_normal_text_alone():
    text = "Peach and ivory garden roses look lovely together."
    assert live_runner.scrub_item_ids(text) == text


def test_system_prompt_forbids_ids_and_reasking_known_details():
    from app.agent.system_prompt import SYSTEM_PROMPT

    assert "Never write item IDs" in SYSTEM_PROMPT
    assert "do not ask for them again" in SYSTEM_PROMPT
