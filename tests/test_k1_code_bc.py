"""Schedule K-1 box 15 (S corporation box 13) code BC, eligible credits from transferors under section 6418 (TODO
13.16 part 78): "Report this amount on Form 3800", on the Part III line of the credit the statement identifies; the
partner applies sections 38 and 469 (Instructions for Form 3800), so a passive one goes to Form 8582-CR line 4a."""
import pytest

from irontax import schedule_k1, schedule_k1s


def k1(**kw):
    return {"partnership": "P", "beginning_basis": 10000, "material_participation": True, "trading_business": False,
            "all_at_risk": True, "box1": 20000, **kw}


def test_code_bc_goes_on_the_stated_form_3800_line():
    # A credit the statement puts on a Part III line 1a-1zz is an other credit; one on lines 4a-4z is a specified
    # credit.
    f = schedule_k1.prepare([k1(box15bc=700, transferred_credit_bc_form_3800_line="1f",
                                transferred_credit_bc_passive=False)], 2025)["facts"]
    assert (f["gbc_current_nonpassive"], f["gbc_specified_current"]) == (700, 0)
    f = schedule_k1.prepare([k1(box15bc=700, transferred_credit_bc_form_3800_line="4a",
                                transferred_credit_bc_passive=False)], 2024)["facts"]
    assert (f["gbc_current_nonpassive"], f["gbc_specified_current"]) == (0, 700)


def test_passive_code_bc_goes_to_form_8582cr_line_4a():
    f = schedule_k1.prepare([k1(box15bc=700, transferred_credit_bc_form_3800_line="4a",
                                transferred_credit_bc_passive=True)], 2026)["facts"]
    assert (f["f8582cr_line4a_specified"], f["gbc_specified_current"]) == (700, 0)
    # The K-1's own credits_from_passive_activity is not asked for code BC alone.
    f = schedule_k1.prepare([k1(box15bc=50, transferred_credit_bc_form_3800_line="1zz",
                                transferred_credit_bc_passive=True)], 2025)["facts"]
    assert f["f8582cr_line4a_other"] == 50


def test_code_bc_needs_its_line_and_its_passive_answer():
    with pytest.raises(ValueError, match="box 13 code BC.*transferred_credit_bc_form_3800_line"):
        schedule_k1.prepare([k1(box15bc=700, transferred_credit_bc_passive=False)], 2025)
    with pytest.raises(ValueError, match="transferred_credit_bc_passive must be given"):
        schedule_k1.prepare([k1(box15bc=700, transferred_credit_bc_form_3800_line="1f")], 2025)


def test_s_corporation_box_13_code_bc():
    s = {"corporation": "S", "beginning_stock_basis": 0, "material_participation": True, "trading_business": False,
         "all_at_risk": True, "box1": 5000, "box13bc": 300, "transferred_credit_bc_form_3800_line": "1f",
         "transferred_credit_bc_passive": False}
    f = schedule_k1s.prepare([s], 2025)["totals"]["facts"]
    assert f["gbc_current_nonpassive"] == 300
