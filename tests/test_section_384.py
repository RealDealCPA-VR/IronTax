"""Section 384: preacquisition losses may not offset recognized built-in gains (26 U.S.C. 384).

Expected values are worked by hand from the statute (irc-384-a, irc-384-c), not by running IronTax."""
import pytest

from irontax.engine import evaluate
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


BASE = {"corp_gross_receipts": 500000, "corp_nol_carryover_post2017": 600000, "corp_section_384_acquisition": True,
        "corp_s384_nol_carryovers": "all_limited", "corp_s384_recognized_builtin_gain": 200000,
        "corp_s384_nubig": 250000}


@pytest.mark.parametrize("extra, line29a, carry_out", [
    # Taxable income before the NOL 500,000, of which 200,000 is recognized built-in gain (within the 250,000 NUBIG):
    # the limited losses offset only 300,000 (384(a)); the 80% limit (400,000) is higher. 600,000 - 300,000 carries.
    ({}, 300000, 300000),
    # 384(c)(1)(C): 150,000 of earlier years' recognized built-in gains leaves 100,000 of NUBIG, so only 100,000 is
    # recognized built-in gain this year; the losses may offset 400,000, which the 80% limit also allows.
    ({"corp_s384_prior_rbig": 150000}, 400000, 200000),
    # The gain corporation's own losses (or the 384(b) common-control exception): no section 384 limit, 80% applies.
    ({"corp_s384_nol_carryovers": "none_limited"}, 400000, 200000),
    # Pre-2018 100,000 first (no 80% limit), then post-2017: together no more than 300,000 against the other income.
    ({"corp_nol_carryover_pre2018": 100000}, 300000, 400000),
])
def test_section_384_keeps_limited_losses_off_recognized_built_in_gains(kb, extra, line29a, carry_out):
    r = evaluate(kb.registry, 2025, {**BASE, **extra}, ["corp_line29a", "corp_line30", "corp_nol_carryover_out"])
    assert r.values["corp_line29a"] == line29a and r.values["corp_line30"] == 500000 - line29a
    assert r.values["corp_nol_carryover_out"] == carry_out


def test_section_384_tax(kb):
    # 500,000 - 300,000 = 200,000 taxable income at 21% = 42,000.
    wp = resolve({"tax_year": 2025, "return": "1120", "facts": BASE}, kb)
    assert wp.calculation["values"]["corp_line31"] == 42000


@pytest.mark.parametrize("extra, message", [
    ({"corp_s384_nol_carryovers": "some_limited"}, "384(e)(2)"),
    ({"corp_s384_credits_or_capital_loss": True}, "384(c)(3)(B), (d)"),
])
def test_section_384_refuses_what_it_does_not_compute(kb, extra, message):
    r = evaluate(kb.registry, 2025, {**BASE, **extra}, ["corp_line30"])
    assert "corp_line30" not in r.values and message in r.abstained["corp_line30"]
