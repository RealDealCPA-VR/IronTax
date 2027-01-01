"""A trade-or-business rental's prior unallowed losses and the QBI deduction (TODO 13.16): the QBI Loss Tracking
Worksheet (Instructions for Form 8995) with first-in, first-out use (Regulations section 1.199A-3(b)(1)(iv)(A)).
Worked by hand, 2025, single, wages 80,000. The rental: rents 30,000, expenses 20,000 (line 21 10,000), a trade or
business for the QBI deduction, with 12,000 of prior unallowed losses: 4,000 from 2017 (non-QBI), 5,000 from 2020
(all QBI) and 3,000 from 2023 (2,400 QBI, 80%).
"""
from decimal import Decimal

from irontax.carryforward import roll_forward
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()
TRACK = [{"year": 2017, "amount": 4000, "qbi": 0}, {"year": 2020, "amount": 5000, "qbi": 5000},
         {"year": 2023, "amount": 3000, "qbi": 2400}]


def case(**rental):
    return {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 80000},
            "rentals": [{"description": "Duplex", "type": 2, "fair_rental_days": 365, "personal_use_days": 0,
                         "rents": 30000, "expenses": {"repairs": 20000}, "trade_or_business": True,
                         "all_at_risk": True, "prior_unallowed": 12000, "prior_unallowed_qbi": TRACK, **rental}]}


def values(c):
    return resolve(c, KB).calculation


def test_all_prior_losses_allowed():
    # Active participation: Form 8582 allows the 2,000 net loss (special allowance), so all 12,000 is allowed. QBI:
    # the rental's 10,000, less the prior losses' QBI part 7,400 (0 + 5,000 + 2,400) on line 3: 2,600 x 20% = 520.
    # Taxable income before the QBI deduction 80,000 - 2,000 - 15,750 = 62,250.
    c = values(case(active_participation=True))
    assert not c["missing_facts"] and not c["abstained"]
    assert Decimal(str(c["values"]["qbi_deduction_line"])) == Decimal("520")


def test_prior_losses_partly_allowed_fifo():
    # Without active participation the prior loss is allowed up to the 10,000 of passive income: 2017's 4,000
    # (non-QBI), 2020's 5,000 (QBI) and 1,000 of 2023's 3,000 (800 QBI). QBI: 10,000 - 5,800 = 4,200 x 20% = 840.
    # Left suspended: 2,000 from 2023, 1,600 of it QBI.
    c = case(active_participation=False)
    assert Decimal(str(values(c)["values"]["qbi_deduction_line"])) == Decimal("840")
    nxt = roll_forward(c, KB)["next_year"]["rentals"][0]
    assert nxt["prior_unallowed"] == 2000
    assert [{k: (v if k == "year" else Decimal(str(v))) for k, v in r.items()} for r in nxt["prior_unallowed_qbi"]] \
        == [{"year": 2023, "amount": Decimal("2000"), "qbi": Decimal("1600")}]


def test_tracking_rows_are_asked_and_checked():
    import pytest
    for rows, words in ((None, "give prior_unallowed_qbi"), (TRACK[:2], "add up to 9000"),
                        ([{"year": 2017, "amount": 12000, "qbi": 100}], "pre-2018 losses")):
        c = case(active_participation=True, prior_unallowed_qbi=rows)
        if rows is None:
            del c["rentals"][0]["prior_unallowed_qbi"]
        with pytest.raises(ValueError, match=words):
            resolve(c, KB)
