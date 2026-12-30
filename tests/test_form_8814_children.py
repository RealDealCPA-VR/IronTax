"""Form 8814 for more than one child (line C), hand-worked from the 2025 Form 8814 and its instructions.

Child A: interest 1,500, ordinary dividends 3,000 (2,000 qualified), capital gain distributions 500. Line 4 5,000;
line 6 5,000 - 2,700 = 2,300; line 7 2,000 / 5,000 = .400, line 8 500 / 5,000 = .100; line 9 920, line 10 230,
line 12 2,300 - 1,150 = 1,150; line 14 5,000 - 1,350 = 3,650, so line 15 is $135.
Child B: interest 2,000 and 300 of tax-exempt interest. Line 4 2,000, under 2,700: lines 9-12 are 0; line 14 650,
line 15 650 x 10% = 65.
All forms (line C): line 9 920, line 10 230, line 12 1,150, line 15 200, line 1b 300.
"""
from decimal import Decimal

import pytest

from irontax.pipeline import resolve

A = {"name": "A", "taxable_interest": 1500, "ordinary_dividends": 3000, "qualified_dividends": 2000,
     "capital_gain_distributions": 500}
B = {"name": "B", "taxable_interest": 2000, "tax_exempt_interest": 300}


def _run(children, **facts):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, **facts},
            "form_8814_children": children}
    wp = resolve(case)
    found = {t["step"]: t["result"] for t in wp.calculation["trace"]}
    found.update(wp.calculation["values"])
    return wp, found


def test_two_children_are_added():
    wp, v = _run([A, B])
    assert [Decimal(str(v[k])) for k in ("form_8814_line9", "form_8814_line10", "form_8814_line12", "form_8814_tax")] \
        == [920, 230, 1150, 200]
    # AGI 60,000 + 920 (line 3b) + 230 (line 7) + 1,150 (Schedule 1 line 8z).
    assert Decimal(str(v["agi"])) == 62300
    # Taxable income 62,300 - 15,750 = 46,550, of which 1,150 is qualified dividends and capital gain at 0% (under
    # 48,350); the Tax Table on 45,400 (row 45,400-45,450) is 5,213. Line 16 adds line 15 of both forms: 5,413.
    assert (Decimal(str(v["regular_tax"])), Decimal(str(v["tax_line16"]))) == (5213, 5413)


def test_line_1b_of_every_child_is_eic_investment_income():
    # A parent with 10,000 of wages figures the EIC: line 1b of all forms (300) is investment income (Pub. 596
    # Worksheet 1 line 1b), with line 9 920 in line 3b and line 12 1,150 on Worksheet 1 line 4.
    _, v = _run([A, B], wages=10000)
    assert Decimal(str(v["form_8814_line1b"])) == 300
    assert Decimal(str(v["eic_investment_income"])) == 920 + 300 + 1150 + Decimal(str(v["eic_ws1_line7"])) \
        + Decimal(str(v["eic_ws1_line10"])) + Decimal(str(v["eic_ws1_line13"]))


def test_the_order_does_not_matter():
    _, v = _run([B, A])
    assert [Decimal(str(v[k])) for k in ("form_8814_line9", "form_8814_line12", "form_8814_tax")] == [920, 1150, 200]


def test_one_listed_child_is_the_same_as_the_facts():
    _, listed = _run([A])
    _, stated = _run(None, files_form_8814=True, child_taxable_interest_8814=1500, child_ordinary_dividends_8814=3000,
                     child_qualified_dividends_8814=2000, child_capital_gain_distributions_8814=500)
    for k in ("form_8814_line9", "form_8814_line10", "form_8814_line12", "form_8814_tax", "agi"):
        assert listed[k] == stated[k]


def test_refusals():
    wp, _ = _run([A, {**B, "alaska_pfd": 100}])
    assert "Alaska Permanent Fund dividends with more than one Form 8814" in str(wp.calculation["abstained"]["agi"])
    wp, _ = _run(None, files_form_8814=True, form_8814_more_than_one=True, child_taxable_interest_8814=1500)
    assert "form_8814_children" in str(wp.calculation["abstained"])
    with pytest.raises(ValueError, match=r"form_8814_children\[2\]: .*gross income limit"):
        _run([A, {"taxable_interest": 13500}])
    with pytest.raises(ValueError, match="give the children or the facts"):
        _run([A], child_taxable_interest_8814=10)
    with pytest.raises(ValueError, match="unknown wages"):
        _run([{"wages": 1}])


CA = {"filing_status": "mfj", "ca_resident": True, "ca_other_subtractions": 0, "ca_line16_additions": 0}


def test_california_form_ftb_3803_for_each_child():
    # TODO 14.4 part 10, from the 2025 form FTB 3803 and its instructions. Child 1: interest 3,000, dividends 1,000.
    # Federal and FTB 3803 line 6 both 4,000 - 2,700 = 1,300; FTB 3803 line 8 2,650 is not less than $1,350: $14.
    # Child 2: interest 4,000, of which 500 is U.S. savings bond interest (ca_interest_difference -500). Federal line 6
    # 1,300; FTB 3803 line 4 3,500, line 6 800: 500 comes off on Schedule CA line 8z; line 8 2,150: $14.
    # Federal AGI 90,000 + 1,300 + 1,300 = 92,600; California line 17 92,100; line 31 adds 14 + 14.
    kids = [{"taxable_interest": 3000, "ordinary_dividends": 1000},
            {"taxable_interest": 4000, "ca_interest_difference": -500}]
    _, v = _run(kids, **CA, wages=90000)
    _, plain = _run(None, **CA, wages=92100)
    assert (Decimal(str(v["agi"])), Decimal(str(v["ca_line14"])), Decimal(str(v["ca_line17"]))) == (92600, 500, 92100)
    assert Decimal(str(v["ca_line31"])) == Decimal(str(plain["ca_line31"])) + 28
    with pytest.raises(ValueError, match="give the children or the facts"):
        _run(kids, **CA, wages=90000, ca_child_interest_difference_3803=-500)
