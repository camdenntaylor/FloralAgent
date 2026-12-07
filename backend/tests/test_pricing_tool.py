from app.contracts import Vision
from app.services.pricing_tool import estimate_pricing


def test_pricing_totals_use_confirmed_quantities_and_flag_unpriced_items():
    estimate = estimate_pricing(Vision(), {
        "bridal bouquet": 1, "medium centerpieces": 6, "custom wall installation": 1,
    })

    assert estimate.range is not None
    assert estimate.range.model_dump() == {"low": 1995, "high": 2025}
    assert estimate.unpriced == ["custom wall installation"]
    assert estimate.assumed_quantity is False


def test_no_quantities_uses_one_piece_as_a_benchmark():
    estimate = estimate_pricing(Vision(arrangement="ceremony arch"), {})

    assert estimate.range is not None
    assert estimate.range.model_dump() == {"low": 750, "high": 5500}
    assert estimate.assumed_quantity is True


def test_unrecognized_arrangement_leaves_the_range_for_the_florist():
    estimate = estimate_pricing(Vision(arrangement="custom flower ceiling grid"), {})

    assert estimate.range is None
    assert estimate.unpriced == ["custom flower ceiling grid"]
