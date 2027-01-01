"""A dwelling unit used as a home with a prior unallowed passive loss (TODO 13.16): not a passive activity this year
(Instructions for Form 8582, item 4), so a former passive activity. The prior loss is allowed up to the year's net
income from it, and more through Form 8582. Worked by hand, 2025, single, wages 60,000. The unit: rented 100 days,
used 25 days (used as a home), so 80% of each expense is rental: mortgage interest 4,000, taxes 1,600, utilities 800,
depreciation 2,000 (8,400); rents 12,000; line 21 3,600. Prior unallowed loss 5,000.
"""
from irontax.carryforward import roll_forward
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def case(**extra):
    return {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "rentals": [{"description": "Cabin", "type": 1, "fair_rental_days": 100, "personal_use_days": 25,
                         "rents": 12000, "expenses": {"mortgage_interest": 5000, "taxes": 2000, "utilities": 1000,
                                                      "depreciation": 2500},
                         "trade_or_business": False, "all_at_risk": True, "prior_unallowed": 5000, **extra}]}


def test_active_participation_allows_the_prior_loss():
    # Form 8582 Part IV: income 3,600, prior loss 5,000, a 1,400 net loss within the special allowance: all allowed.
    # Line 22 -5,000; AGI 60,000 + 3,600 - 5,000 = 58,600.
    wp = resolve(case(active_participation=True), KB)
    assert not wp.calculation["missing_facts"] and not wp.calculation["abstained"]
    assert wp.calculation["values"]["agi"] == 58600


def test_without_active_participation_the_rest_carries():
    # Part V: the prior loss is allowed up to the 3,600 of income; 1,400 carries to next year. AGI 60,000.
    c = case(active_participation=False)
    assert resolve(c, KB).calculation["values"]["agi"] == 60000
    assert roll_forward(c, KB)["next_year"]["rentals"][0]["prior_unallowed"] == 1400


def test_active_participation_is_asked():
    import pytest
    with pytest.raises(ValueError, match="active_participation"):
        resolve(case(), KB)
