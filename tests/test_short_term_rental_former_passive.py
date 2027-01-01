"""A short-term rental (average stay 7 days or less, a trade or business) in which you now materially participate,
with a prior unallowed passive loss (TODO 13.16): a former passive activity (Instructions for Form 8582). Worked by
hand, 2025, single, wages 70,000; rents 40,000, expenses 30,000 (line 21 10,000).
"""
from irontax.carryforward import roll_forward
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def case(prior, track):
    return {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 70000},
            "rentals": [{"description": "Beach unit", "type": 3, "fair_rental_days": 200, "personal_use_days": 0,
                         "rents": 40000, "expenses": {"cleaning_maintenance": 30000},
                         "average_stay_7_days_or_less": True, "trade_or_business": True,
                         "material_participation": True, "net_investment_income": False, "all_at_risk": True,
                         "prior_unallowed": prior, "prior_unallowed_qbi": track}]}


def test_prior_loss_within_the_income():
    # Form 8582 line 2: income 6,000 and the 6,000 prior loss, all allowed; 4,000 of the income is nonpassive. AGI
    # 70,000 + 10,000 - 6,000 = 74,000. QBI: 10,000, less the prior loss (all QBI, 2022) on line 3: 4,000 x 20% = 800.
    c = resolve(case(6000, [{"year": 2022, "amount": 6000, "qbi": 6000}]), KB).calculation
    assert not c["missing_facts"] and not c["abstained"]
    assert c["values"]["agi"] == 74000 and c["values"]["qbi_deduction_line"] == 800


def test_prior_loss_beyond_the_income():
    # 12,000 prior (7,000 from 2021, all QBI; 5,000 from 2022, none QBI): 10,000 allowed against the income, 2,000 of
    # 2022's loss carried. AGI 70,000. QBI: 10,000 - 7,000 = 3,000 x 20% = 600.
    c = case(12000, [{"year": 2021, "amount": 7000, "qbi": 7000}, {"year": 2022, "amount": 5000, "qbi": 0}])
    v = resolve(c, KB).calculation["values"]
    assert v["agi"] == 70000 and v["qbi_deduction_line"] == 600
    nxt = roll_forward(c, KB)["next_year"]["rentals"][0]
    assert nxt["prior_unallowed"] == 2000
    assert [(r["year"], r["amount"], r["qbi"]) for r in nxt["prior_unallowed_qbi"]] == [(2022, 2000, 0)]
