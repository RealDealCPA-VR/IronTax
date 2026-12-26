"""Form 4972 (TODO 12.16): tax on a lump-sum distribution, the 20% capital gain election and the 10-year option.

Expected amounts are worked by hand from the stored Form 4972 (2024, 2025, 2026) and its Tax Rate Schedule; the
form-4972 benchmark cases carry the same derivations.
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate
from irontax.expr import bracket_tax

S = {"filing_status": "single", "wages": 40000, "files_form_4972": True}


def run(kb, year, facts, targets=("form_4972_tax", "tax_line16")):
    return evaluate(kb.registry, year, facts, list(targets))


@pytest.mark.parametrize("year,extra,tax,line16", [
    (2025, {"form_4972_line6": 0, "form_4972_line8": 50000}, 5874, 8549),
    (2025, {"form_4972_line6": 20000, "form_4972_line8": 80000}, 15105, 17780),
    (2024, {"form_4972_line6": 0, "form_4972_line8": 30000, "form_4972_line11": 10000}, 3252, 6071),
    (2026, {"form_4972_line6": 10000, "form_4972_line8": 0}, 2000, 4623),
])
def test_tax(kb, year, extra, tax, line16):
    r = run(kb, year, S | extra)
    assert (r.values["form_4972_tax"], r.values["tax_line16"]) == (tax, line16)


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_rate_schedule_reproduces_printed_base_amounts(kb, year):
    # the schedule is stored as rates; the tax at each bracket floor must equal the printed "Enter on line 24" amount
    sched = kb.registry.rules["fed.ind.form_4972"].params["f4972_rate_schedule"].by_year[year]
    printed = {1190: "130.90", 2270: "260.50", 4530: "576.90", 6690: "900.90", 9170: "1297.70", 11440: "1706.30",
               13710: "2160.30", 17160: "2953.80", 22880: "4441.00", 28600: "6157.00", 34320: "8101.80",
               42300: "11134.20", 57190: "17388.00", 85790: "31116.00"}
    for floor, amount in printed.items():
        assert bracket_tax(Decimal(floor), sched) == Decimal(amount), floor


def test_estate_tax_and_death_benefit(kb):
    # line 10 = 50,000 - 5,000 = 45,000; allowance 10,000 - 5,000 = 5,000; line 19 = 40,000 - 2,000 = 38,000
    # line 23 = 3,800: 260.50 + 14% x 1,530 = 474.70; x 10 = 4,747
    r = run(kb, 2025, S | {"form_4972_line6": 0, "form_4972_line8": 50000, "form_4972_line9": 5000,
                           "form_4972_line18": 2000})
    assert r.values["form_4972_tax"] == 4747


def test_amt_line_10_excludes_form_4972(kb):
    f = S | {"form_4972_line6": 0, "form_4972_line8": 50000, "amt_iso_adjustment": 200000}
    t = {e["step"]: e["result"] for e in evaluate(kb.registry, 2025, f, ["amt"]).to_dict()["trace"]}
    assert t["amt_line10"] == 2675


def test_asks_and_abstains(kb):
    assert run(kb, 2025, S).missing == ["form_4972_line6", "form_4972_line8"]
    r = run(kb, 2025, S | {"form_4972_line6": 0, "form_4972_line8": 50000, "form_4972_multiple_recipients": True})
    assert "multiple recipients" in r.abstained["tax_line16"]


def test_no_form_4972_no_questions(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 40000})
    assert r.values["form_4972_tax"] == 0 and not r.missing
