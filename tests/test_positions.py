import pytest

from irontax.pipeline import resolve
from irontax.positions import AUTHORITIES, assess

BASE = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000}}


@pytest.mark.parametrize("position, unreasonable, form, advice_missing", [
    ({"authority": "more_likely_than_not"}, False, None, False),
    ({"authority": "substantial_authority"}, False, None, False),
    # Below substantial authority: unreasonable unless disclosed (section 6694(a)(2)(A) and (B)).
    ({"authority": "reasonable_basis"}, True, None, True),
    ({"authority": "reasonable_basis", "disclosed": True, "client_informed": True}, False, "Form 8275", False),
    ({"authority": "reasonable_basis", "disclosed": True, "contrary_to_regulation": True}, False, "Form 8275-R", True),
    # A tax shelter needs more-likely-than-not support; disclosure does not help (section 6694(a)(2)(C)).
    ({"authority": "substantial_authority", "tax_shelter": True, "disclosed": True}, True, "Form 8275", True),
    ({"authority": "more_likely_than_not", "tax_shelter": True, "client_informed": True}, False, None, False),
    ({"authority": "none", "disclosed": True}, True, "Form 8275", True),
])
def test_position_standards(position, unreasonable, form, advice_missing):
    (row,), counts = assess([{"description": "x", **position}])
    assert (row["unreasonable"], row["form"], row["penalty_advice_missing"]) == (unreasonable, form, advice_missing)
    assert counts["positions_without_reasonable_basis"] == (position["authority"] == "none")


def test_bad_positions_are_refused():
    with pytest.raises(ValueError, match="authority must be one of"):
        assess([{"description": "x", "authority": "strong"}])
    with pytest.raises(ValueError, match="description"):
        assess([{"authority": "none"}])
    with pytest.raises(ValueError, match="unknown keys"):
        assess([{"description": "x", "authority": "none", "disclosd": True}])


def test_policies_block_and_review_a_work_product(kb):
    wp = resolve(BASE, kb)
    assert not [p for p in wp.policy_actions if p["policy"].startswith(("circ230", "disclose"))]
    wp = resolve({**BASE, "positions": [{"description": "Home office", "authority": "reasonable_basis"}]}, kb)
    acts = {p["policy"]: p for p in wp.policy_actions}
    assert acts["circ230-unreasonable-position"]["action"] == "block"
    assert acts["circ230-unreasonable-position"]["authorities"] == ["circ230-10-34", "irc-6694-a-2", "irc-6662-d-2-b"]
    assert "circ230-penalty-advice" in acts and "circ230-no-reasonable-basis" not in acts
    wp = resolve({**BASE, "positions": [{"description": "Home office", "authority": "reasonable_basis",
                                         "disclosed": True, "client_informed": True}]}, kb)
    assert [p["policy"] for p in wp.policy_actions if p["policy"].startswith(("circ230", "disclose"))] == \
        ["disclose-on-form-8275"]
    md = wp.to_markdown()
    assert "## Tax return positions" in md and "| Home office | reasonable basis | Form 8275 |" in md
    assert wp.to_dict()["positions"][0]["form"] == "Form 8275"


def test_the_policy_authorities_are_stored_and_verified(kb):
    cited = set(AUTHORITIES)
    for p in kb.policies:
        cited |= set(p.authorities)
    for a in cited:
        assert kb.store.authorities[a].verification == "verified"
