"""A trust only part of which is a grantor type trust (TODO 13.18): "the portion of the income, deductions, etc., that
is allocable to the non-grantor part of the trust is reported on Form 1041, under normal reporting rules. The amounts
that are allocable directly to the grantor are shown only on an attachment to the form" (Instructions for Form 1041,
Grantor Type Trusts, 2024-2026). Worked by hand from the 2025 Tax Rate Schedule in those instructions.
"""
from irontax.pipeline import resolve


def fid(facts, year=2025):
    wp = resolve({"tax_year": year, "return": "1041", "facts": facts})
    return wp, {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}


def test_the_non_grantor_part_under_normal_rules():
    # Non-grantor part: interest 12,000, fiduciary fees 1,000, exemption 100: taxable income 10,900.
    # Tax: 315 + 24% of (10,900 - 3,150) = 315 + 1,860 = 2,175.
    wp, v = fid({"fid_entity": "complex_trust", "fid_partly_grantor_trust": True, "fid_interest": 12000,
                 "fid_fiduciary_fees": 1000})
    assert (v["fid_line23"], v["fid_line24"]) == (10900, 2175), wp.calculation["abstained"]
    assert not wp.calculation["guards_fired"]


def test_refusals():
    wp, _ = fid({"fid_entity": "estate", "fid_partly_grantor_trust": True, "fid_interest": 12000})
    assert "simple or complex trust" in wp.calculation["abstained"]["fid_line24"]
    wp, _ = fid({"fid_entity": "complex_trust", "fid_partly_grantor_trust": True, "fid_wholly_grantor_trust": True})
    assert "not both" in wp.calculation["abstained"]["fid_line24"]
