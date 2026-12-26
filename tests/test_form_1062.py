"""Form 1062 (2026): the section 1062 installments of the tax on a sale of qualified farmland to a qualified farmer."""
from decimal import Decimal

import pytest

from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase

SALE = {"filing_status": "single", "wages": 140000, "capital_gain_or_loss": 200000,
        "net_long_term_capital_gain": 200000, "federal_withholding": 20000}
ELECT = {"files_form_1062": True, "form_1062_gain": 200000, "form_1062_capital_gain_part": 200000}
T = ["form_1062_line14", "tax_line24b", "tax_line24c", "total_tax", "total_payments", "refund", "amount_owed"]


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def test_capital_gain_sale(kb):
    # Line 14 is the 15% tax on the gain; 25% of it is due now (line 24b), the total goes on Schedule 3 line 13e
    v = evaluate(kb.registry, 2026, {**SALE, **ELECT}, T).values
    assert (v["form_1062_line14"], v["tax_line24b"]) == (30000, 7500)
    assert v["tax_line24c"] == v["total_tax"] + 7500
    assert v["total_payments"] == 20000 + 30000
    assert v["amount_owed"] == v["total_tax"] - Decimal("0.75") * 30000 - 20000


def test_no_election_changes_nothing(kb):
    v = evaluate(kb.registry, 2026, SALE, T[1:]).values
    assert v["tax_line24b"] == 0 and v["tax_line24c"] == v["total_tax"] and v["total_payments"] == 20000
    v25 = evaluate(kb.registry, 2025, SALE, ["tax_line24c", "total_tax", "amount_owed"]).values
    assert v25["tax_line24c"] == v25["total_tax"]  # Form 1062 starts with 2026 (tax years beginning after July 4, 2025)


def test_asks_the_gain_and_its_character_together(kb):
    r = evaluate(kb.registry, 2026, {**SALE, "files_form_1062": True}, ["amount_owed"])
    assert r.missing == ["form_1062_capital_gain_part", "form_1062_gain"]
    # an ordinary gain with no net capital gain on the return is not asked about its character
    ordinary = {"filing_status": "single", "wages": 140000, "other_income": 100000, "files_form_1062": True}
    assert evaluate(kb.registry, 2026, ordinary, ["tax_line24b"]).missing == ["form_1062_gain"]


def test_ordinary_gain_uses_the_rate_schedule(kb):
    # Rev. Proc. 2025-32 Table 3: tax on 223,900 = 41,024 + 32% x 22,125 = 48,104; on 123,900 = 17,966 + 24% x 18,200 = 22,334
    f = {"filing_status": "single", "wages": 140000, "other_income": 100000, "files_form_1062": True, "form_1062_gain": 100000}
    v = evaluate(kb.registry, 2026, f, ["form_1062_line14", "tax_line24b"]).values
    assert (v["form_1062_line14"], v["tax_line24b"]) == (48104 - 22334, Decimal("6442.50"))


def test_credits_refigured_against_line_11(kb):
    # The child tax credit offsets the whole redetermined tax (line 12z is limited to line 11), so line 13 is 0
    # and line 14 is the whole net income tax on line 5.
    f = {"filing_status": "mfj", "wages": 36000, "other_income": 60000, "qualifying_children_under_17": 2,
         "taxpayer_valid_ssn": True, "files_form_1062": True, "form_1062_gain": 60000}
    v = evaluate(kb.registry, 2026, f, ["form_1062_line14", "income_tax_after_credits"]).values
    assert v["income_tax_after_credits"] > 0 and v["form_1062_line14"] == v["income_tax_after_credits"]


@pytest.mark.parametrize("extra, phrase", [
    ({"schedule3_nonrefundable_credits": 100}, "Schedule 3 credits stated as a total"),
    ({"form_1062_capital_gain_part": 250000}, "cannot be more than the section 1062 gain"),
    ({"excess_aptc_repayment": 500}, "additions to regular tax"),
])
def test_abstains_where_it_cannot_refigure(kb, extra, phrase):
    r = evaluate(kb.registry, 2026, {**SALE, **ELECT, **extra}, ["tax_line24b"])
    assert "tax_line24b" not in r.values and phrase in str(r.abstained["tax_line24b"])


def test_estimated_tax_penalty_waits_for_2026_instructions(kb):
    r = evaluate(kb.registry, 2026, {**SALE, **ELECT}, ["f2210_may_owe"])
    assert "Notice 2026-3" in str(r.abstained["f2210_may_owe"])
    without = evaluate(kb.registry, 2026, SALE, ["f2210_may_owe"])
    assert not without.abstained and without.unresolved["f2210_may_owe"]  # only the prior-year facts are asked
