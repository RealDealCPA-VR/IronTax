"""A wholly grantor type trust on Form 1041 (TODO 13.18): "If the entire trust is a grantor trust, fill in only the
entity information of Form 1041. Don't show any dollar amounts on the form itself; show dollar amounts only on an
attachment to the form" (Instructions for Form 1041, Grantor Type Trusts, 2024-2026)."""
from irontax.pipeline import resolve


def fid(year, facts):
    wp = resolve({"tax_year": year, "return": "1041", "facts": facts})
    return wp, {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}


def test_no_amounts_and_no_tax():
    for year in (2024, 2025, 2026):
        wp, v = fid(year, {"fid_entity": "complex_trust", "fid_wholly_grantor_trust": True})
        assert (v["fid_line21"], v["fid_line23"], v["fid_line24"]) == (0, 0, 0), wp.calculation["abstained"]
        assert not wp.calculation["guards_fired"]


def test_amounts_given_as_the_trusts_are_refused():
    wp, _ = fid(2025, {"fid_entity": "complex_trust", "fid_wholly_grantor_trust": True, "fid_interest": 30000})
    assert "grantor" in wp.calculation["abstained"]["fid_line24"]


def test_a_partly_grantor_trust_stays_guarded():
    wp, _ = fid(2025, {"fid_entity": "complex_trust", "fid_interest": 30000, "fid_special_entity": True})
    assert [g["rule"] for g in wp.calculation["guards_fired"]] == ["fed.fid.guard.special_entities"]
