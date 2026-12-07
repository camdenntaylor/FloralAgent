"""Compute a private florist estimate from published reference rates in USD."""
from __future__ import annotations

import re

from app.contracts import PriceLine, PriceRange, PricingEstimate, Vision

SOURCE_URL = "https://brontesflorals.com/pricing-availability"

# Benchmark ranges use the published size/style options where available.
RATES = (
    ("Bridal bouquet", 345, 375, r"brid(?:al|e(?:'s)?) bouquets?"),
    ("Attendant bouquet", 145, 145, r"(?:bridesmaids?'?|attendant|toss) bouquets?"),
    ("Bouquet", 145, 375, r"bouquets?"),
    ("Boutonniere", 22, 24, r"boutonni[eè]res?"),
    ("Corsage", 25, 35, r"corsages?"),
    ("Ceremony arch", 750, 5500, r"(?:ceremony )?(?:arch(?:es)?|floral towers?)"),
    ("Aisle flowers", 75, 350, r"aisle (?:flowers?|arrangements?|decor|tie-ons?)"),
    ("Pedestal arrangement", 450, 450, r"pedestal arrangements?"),
    ("Welcome flowers", 185, 185, r"welcome (?:table|sign)(?: flowers?| arrangements?)?"),
    ("Cake flowers", 65, 750, r"cake (?:flowers?|meadows?|accents?)"),
    ("Small centerpiece", 75, 75, r"(?:small centerpieces?|bud vases?)"),
    ("Medium-small centerpiece", 150, 150, r"medium.small centerpieces?"),
    ("Medium centerpiece", 275, 275, r"medium centerpieces?"),
    ("Large centerpiece", 450, 450, r"large centerpieces?"),
    ("Centerpiece", 75, 450, r"centerpieces?"),
    ("Garland", 60, 176, r"(?:table |sweetheart )?garlands?"),
    ("Mantel flowers", 750, 1650, r"mant(?:el|le)(?:piece)?(?: flowers?| arrangements?)?"),
    ("Chandelier flowers", 350, 3500, r"(?:floral )?chandeliers?"),
    ("Staircase flowers", 650, 6000, r"staircases?(?: flowers?)?"),
)


def estimate_pricing(vision: Vision, items: dict[str, int]) -> PricingEstimate:
    lines = []
    unpriced = []
    assumed_quantity = not items
    if not items:
        # A focus without a quantity is a one-piece benchmark, separate from a wedding total.
        items = {vision.arrangement: 1}
    for item, quantity in items.items():
        if quantity < 1:
            continue
        if quantity > 1000:
            unpriced.append(item)
            continue
        match = next((rate for rate in RATES if re.search(rf"\b{rate[3]}\b", item, re.IGNORECASE)), None)
        if match is None:
            unpriced.append(item)
            continue
        label, low, high, _ = match
        lines.append(PriceLine(label=label, quantity=quantity, low=low * quantity, high=high * quantity))
    return PricingEstimate(
        range=PriceRange(low=sum(line.low for line in lines), high=sum(line.high for line in lines))
        if lines else None,
        lines=lines,
        unpriced=unpriced,
        assumed_quantity=assumed_quantity and bool(lines),
        source_url=SOURCE_URL,
    )
