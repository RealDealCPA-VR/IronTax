"""Form 2210-F (farmers and fishers), worked by hand from the stored 2025 Form 2210-F and its instructions: the
required annual payment is the smaller of 66 2/3% (0.667) of this year's tax and 100% of last year's, due January 15,
and line 16 = line 13 x days / 365 x 0.07."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def run(kb, year=2025, **facts):
    wp = resolve({"tax_year": year, "facts": {"filing_status": "single", **facts}}, kb)
    merged = {**{t["step"]: t["result"] for t in wp.calculation["trace"]}, **wp.calculation["values"]}
    return wp, {k: Decimal(str(x)) if isinstance(x, (int, float)) and not isinstance(x, bool) else x
                for k, x in merged.items()}


# A fishing crew member paid a share of the catch (wages): 80,000, withholding 2,000. Taxable income 64,250; tax
# (Tax Table, 64,250-64,300, midpoint 64,275): 5,578.50 + 22% x 15,800 = 9,054.50 -> 9,055.
CREW = dict(wages=80000, federal_withholding=2000, farmer_or_fisherman_2210f=True)


def test_form_2210f_penalty(kb):
    # Line 6 9,055; line 7 9,055 x 0.667 = 6,039.685 -> 6,039.69; line 8 2,000; line 9 7,055; line 10 5,000; line 11
    # 5,000; line 12 2,000; line 13 3,000; line 15 90 (January 15 to April 15); line 16 3,000 x 90 / 365 x 0.07 =
    # 51.78 (51.7808).
    wp, v = run(kb, **CREW, prior_year_tax_2210=5000)
    assert (v["f2210f_line6"], v["f2210f_line7"], v["f2210f_line11"]) == (Decimal("9055"), Decimal("6039.69"), Decimal("5000"))
    assert v["f2210f_line13"] == Decimal("3000")
    assert v["estimated_tax_penalty"] == Decimal("51.78")


@pytest.mark.parametrize("extra, penalty", [
    (dict(prior_year_tax_2210=5000, form_2210f_line15_days=30), "17.26"),     # 3,000 x 30 / 365 x 0.07 = 17.2603
    (dict(prior_year_tax_2210=5000, form_2210f_filed_by_march_1=True), "0"),  # filed and paid by March 2, 2026
    (dict(prior_year_tax_2210=1500), "0"),
    # Box A of Form 2210-F: the 51.78 penalty less the 20 asked to be waived.
    (dict(prior_year_tax_2210=5000, form_2210_waiver=True, form_2210_waiver_amount=20),
     "31.78"),                                    # line 8 2,000 >= line 11 1,500
    (dict(prior_year_tax_2210=5000, estimated_payments=3000, est_payment_q1=0, est_payment_q2=0, est_payment_q3=0,
          est_payment_q4=3000), "0"),                                         # line 12 5,000 = line 11
])
def test_form_2210f_cases(kb, extra, penalty):
    wp, v = run(kb, **CREW, **extra)
    assert v["estimated_tax_penalty"] == Decimal(penalty)


def test_form_2210f_2026(kb):
    # 2026: no Form 2210-F yet. Withholding within $1,000 of the tax owes nothing; an underpayment is refused by name.
    wp, v = run(kb, year=2026, wages=80000, federal_withholding=9000, farmer_or_fisherman_2210f=True)
    assert v.get("estimated_tax_penalty", 0) == 0 and not any("2210-F" in str(u) for u in wp.unsupported)
    wp, _ = run(kb, year=2026, **CREW, prior_year_tax_2210=5000)
    assert any("2026 Form 2210-F" in str(u) for u in wp.unsupported), wp.unsupported
