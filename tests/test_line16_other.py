"""Form 1040 line 16 box 3 taxes (TODO 12.16): section 962, education credit recapture, Form 8621 line 16e,
Form 8978 line 14 and section 965(i), figured on other forms and entered on line 16 as the instructions direct."""
from irontax.engine import evaluate

W = {"filing_status": "single", "wages": 40000}
O = {"has_other_line16_taxes": True, "section_962_tax": 1000, "education_credit_recapture": 500,
     "form_8621_line16e_tax": 300, "form_8978_line14": 200, "section_965i_tax": 0}


def run(kb, year, facts, targets=("tax_line16",)):
    return evaluate(kb.registry, year, facts, list(targets))


def test_added_to_line_16(kb):
    r = run(kb, 2025, W | O, ["regular_tax", "line16_box3_taxes", "tax_line16"])
    assert (r.values["regular_tax"], r.values["line16_box3_taxes"], r.values["tax_line16"]) == (2675, 2000, 4675)


def test_asked_only_when_present(kb):
    assert not run(kb, 2025, W).missing
    assert run(kb, 2025, W | {"has_other_line16_taxes": True}).missing == [
        "education_credit_recapture", "form_8621_line16e_tax", "form_8978_line14", "section_962_tax", "section_965i_tax"]


def test_amt_line_10_includes_them(kb):
    t = {e["step"]: e["result"] for e in
         evaluate(kb.registry, 2025, W | O | {"amt_iso_adjustment": 200000}, ["amt"]).to_dict()["trace"]}
    assert t["amt_line10"] == 4675


def test_negative_form_8978_schedule_3_line_6l(kb):
    # Negative Form 8978 Adjustment Worksheets (2025 Instructions for Form 1040, Schedule 3 line 6l and Schedule 2
    # line 17z). Line 16: regular tax 2,675 + box 3 1,800 (1,000 + 500 + 300; the negative Form 8978 amount is not on
    # line 16) = 4,475 = line 18. Form 8978 line 14 of -200: line 6l 200, line 22 4,275 = total tax.
    t = ["tax_line16", "f8978_sch3_line6l", "f8978_sch2_adjustment", "income_tax_after_credits", "total_tax"]
    r = run(kb, 2025, W | O | {"form_8978_line14": -200}, t)
    assert [r.values[k] for k in t] == [4475, 200, 0, 4275, 4275]
    # -5,000: line 6l is line 18, 4,475; line 22 is 0; worksheet line 3 is 525. Schedule 2 line 17z: chapter 1 taxes
    # in Part II of 400 (stated in other_taxes) are less than 525, so the adjustment is -400 and total tax 0.
    f = W | O | {"form_8978_line14": -5000, "other_taxes": 400}
    assert run(kb, 2025, f, t).missing == ["form_8978_sch2_chapter1_taxes"]
    r = run(kb, 2025, f | {"form_8978_sch2_chapter1_taxes": 400}, t)
    assert [r.values[k] for k in t] == [4475, 4475, 400, 0, 0]
    r = run(kb, 2025, f | {"form_8978_sch2_chapter1_taxes": 300}, t)
    assert r.values["f8978_sch2_adjustment"] == 300 and r.values["total_tax"] == 100
    r = run(kb, 2025, f | {"form_8978_sch2_chapter1_taxes": 600}, t)
    assert "f8978_sch2_adjustment" in r.abstained
    r = run(kb, 2025, f | {"form_8978_sch2_chapter1_taxes": 400}, ["f2210_line4"])
    assert "Form 8978" in r.abstained["f2210_line4"]
