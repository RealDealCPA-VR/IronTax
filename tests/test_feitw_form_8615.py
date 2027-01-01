"""The Foreign Earned Income Tax Worksheet for a child who also files Form 8615.

Form 8615 line 4 instructions: when the child files Form 2555, line 4 is line 3 of the child's Foreign Earned Income
Tax Worksheet instead of taxable income; the worksheet's line 4 is then the tax from Form 8615.
"""
import pytest

from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase

PARENT = {"parent_filing_status_8615": "mfj", "parent_taxable_income_8615": 150000,
          "parent_qualified_dividends_8615": 0, "parent_net_capital_gain_8615": 0}
CHILD = {"filing_status": "single", "can_be_claimed_as_dependent": True, "wages": 30000, "taxable_interest": 20000,
         "files_form_8615": True, "child_unearned_income_8615": 20000, "files_form_2555": True,
         "form_2555_line45": 30000} | PARENT


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def test_child_with_excluded_foreign_wages(kb):
    # 2025. AGI 50,000 - 30,000 = 20,000; standard deduction 15,750 (30,000 earned + 450, capped); line 15 4,250.
    # Form 8615: line 3 20,000 - 2,700 = 17,300; line 4 = worksheet line 3 = 4,250 + 30,000 = 34,250; line 5 17,300.
    # Lines 8-13: tax (mfj) on 167,300 is 26,634 and on 150,000 22,828: 3,806. Line 14 34,250 - 17,300 = 16,950,
    # Tax Table 1,799; line 16 5,605; line 17, the Tax Table on 34,250, 3,875; line 18 5,605.
    # Worksheet: line 4 5,605, line 5 the Tax Table on 30,000 3,365, line 6 2,240.
    r = evaluate(kb.registry, 2025, CHILD, ["regular_tax", "tax_method", "taxable_income"])
    assert not r.missing and r.values["tax_method"] == "Foreign Earned Income Tax Worksheet"
    assert (r.values["taxable_income"], r.values["regular_tax"]) == (4250, 2240)


def test_refused_with_the_childs_capital_gains(kb):
    f = CHILD | {"qualified_dividends_line3a": 1000, "ordinary_dividends": 1000, "taxable_interest": 19000}
    r = evaluate(kb.registry, 2025, f, ["regular_tax"])
    assert "line 14 capital gain excess" in str(r.abstained["regular_tax"])
