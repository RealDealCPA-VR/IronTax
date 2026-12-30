"""Form 1062 (2026) line 9 with Schedule J: the tax on line 8 is Schedule J refigured with line 8 as its line 1."""
from decimal import Decimal

import pytest

from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase

# 2026 single, wages 140,000, other income 100,000 (the section 1062 gain, ordinary): taxable income 240,000 - 16,100
# = 223,900. Schedule J: elected farm income 30,000, base-year taxable incomes 20,000 (2023), 15,000 (2024), 10,000
# (2025), taxes 2,195 + 1,583 + 1,003 = 4,781 (line 22).
FACTS = {"filing_status": "single", "wages": 140000, "other_income": 100000, "files_form_1062": True,
         "form_1062_gain": 100000, "schedule_j_elected": True, "sj_elected_farm_income": 30000,
         "sj_base1_filing_status": "single", "sj_base2_filing_status": "single", "sj_base3_filing_status": "single",
         "sj_base1_taxable_income": 20000, "sj_base2_taxable_income": 15000, "sj_base3_taxable_income": 10000,
         "sj_base1_tax": 2195, "sj_base2_tax": 1583, "sj_base3_tax": 1003}
T = ["sj_line23", "form_1062_line14", "form_1062_line15"]


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def test_line_9_refigures_schedule_j_on_line_8(kb):
    # Schedule J on the return: line 3 193,900; line 4 (Rev. Proc. 2025-32 Table 3) 17,966 + 24% x 88,200 = 39,134.
    # Line 8: 2023 Schedule X on 30,000 = 1,100 + 12% x 19,000 = 3,380; line 12: 2024 on 25,000 = 1,160 + 12% x 13,400 =
    # 2,768; line 16: 2025 on 20,000 = 1,192.50 + 12% x 8,075 = 2,161.50 (8,309.50 together). Line 23 = 39,134 +
    # 8,309.50 - 4,781 = 42,662.50 = Form 1062 line 5.
    # Form 1062 line 8 = 223,900 - 100,000 = 123,900 ("Calculate your regular income tax using line 8 as the taxable
    # income"): Schedule J line 3 93,900, line 4 from the 2026 Tax Table (row 93,900-93,950, midpoint 93,925: 5,800 + 22%
    # x 43,525 = 15,375.50 -> 15,376); line 9 = 15,376 + 8,309.50 - 4,781 = 18,904.50 = line 13.
    # Line 14 = 42,662.50 - 18,904.50 = 23,758; line 15 = 25% = 5,939.50.
    r = evaluate(kb.registry, 2026, FACTS, T)
    assert not r.abstained, r.abstained
    v = r.values
    assert v["sj_line23"] == Decimal("42662.50")
    assert (v["form_1062_line14"], v["form_1062_line15"]) == (Decimal("23758"), Decimal("5939.50"))


@pytest.mark.parametrize("extra, words", [
    ({"f1062_gain_in_elected_farm_income": True}, "elected farm income is not figured"),
    ({"sj_elected_farm_income": 130000}, "more than Form 1062 line 8"),
])
def test_refusals(kb, extra, words):
    r = evaluate(kb.registry, 2026, {**FACTS, **extra}, ["form_1062_line14"])
    assert words in r.abstained["form_1062_line14"]
