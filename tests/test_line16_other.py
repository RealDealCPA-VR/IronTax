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


def test_negative_form_8978_abstains(kb):
    r = run(kb, 2026, W | O | {"form_8978_line14": -200})
    assert "Form 8978" in r.abstained["tax_line16"]
