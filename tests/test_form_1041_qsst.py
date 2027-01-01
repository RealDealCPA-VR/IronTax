"""A qualified subchapter S trust on Form 1041 (TODO 13.18): "Income allocated to S corporation stock held by the trust
is treated as owned by the income beneficiary ... Report this income following the rules discussed above for grantor
type trusts", while the trust is the owner "for figuring and attributing the tax results of a disposition of the
stock" (Instructions for Form 1041, QSSTs, 2024-2026). Worked by hand from the 2025 Tax Rate Schedule.
"""
from irontax.pipeline import resolve


def fid(facts, year=2025):
    wp = resolve({"tax_year": year, "return": "1041", "facts": facts})
    return wp, {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}


def test_the_trusts_other_items():
    # The S corporation income is the beneficiary's. The trust's own items: interest 12,000, fiduciary fees 1,000,
    # exemption 100 (complex trust): taxable income 10,900; tax 315 + 24% of 7,750 = 2,175.
    wp, v = fid({"fid_entity": "complex_trust", "fid_qsst": True, "fid_interest": 12000, "fid_fiduciary_fees": 1000})
    assert (v["fid_line23"], v["fid_line24"]) == (10900, 2175), wp.calculation["abstained"]
    assert not wp.calculation["guards_fired"]


def test_refusals():
    wp, _ = fid({"fid_entity": "estate", "fid_qsst": True, "fid_interest": 12000})
    assert "QSST" in wp.calculation["abstained"]["fid_line24"]
    wp, _ = fid({"fid_entity": "simple_trust", "fid_qsst": True, "fid_wholly_grantor_trust": True})
    assert "QSST" in wp.calculation["abstained"]["fid_line24"]
