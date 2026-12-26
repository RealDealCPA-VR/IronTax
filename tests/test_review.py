import json

import pytest

from irontax import cli
from irontax.errors import IronTaxError
from irontax.pipeline import resolve
from irontax.review import sign_off, signoff_status, to_html


def complete_facts(kb, **overrides):
    facts = {n: {"value": s.default, "source": "client_statement", "ref": "organizer"}
             for n, s in kb.registry.inputs.items() if s.has_default and not s.election}
    facts.update(overrides)
    return facts


@pytest.fixture()
def releasable_wp(kb):
    # stated facts above the EIC screen, with withholding that covers the tax: no guard fires, nothing blocks release
    wp = resolve({"tax_year": 2024, "facts": complete_facts(kb, filing_status="single", wages=120000,
                                                            federal_withholding=25000)}, kb)
    assert wp.releasable
    return json.loads(json.dumps(wp.to_dict(), default=str))


def test_sign_off_records_who_what_when(releasable_wp):
    rec = sign_off(releasable_wp, "Jane Preparer, CPA", "approved", role="reviewer", notes="tied to W-2")
    assert rec["decision"] == "approved" and rec["scope"] == ["all"] and rec["at"].endswith("+00:00")
    assert signoff_status(releasable_wp)[0]["valid"] is True
    releasable_wp["conclusions"][0]["value"] = 1  # any later change makes the sign-off stale
    assert signoff_status(releasable_wp)[0]["valid"] is False


def test_engine_cannot_sign_and_policy_blocks_approval(kb, releasable_wp):
    with pytest.raises(IronTaxError, match="named human reviewer"):
        sign_off(releasable_wp, "IronTax", "approved")
    with pytest.raises(IronTaxError, match="decision must be"):
        sign_off(releasable_wp, "Jane", "ok")
    with pytest.raises(IronTaxError, match="unknown conclusions"):
        sign_off(releasable_wp, "Jane", "approved", scope=["nope"])
    blocked = resolve({"tax_year": 2024, "facts": {"filing_status": "single", "wages": 9000}}, kb).to_dict()
    with pytest.raises(IronTaxError, match="cannot approve"):
        sign_off(blocked, "Jane", "approved")
    assert sign_off(blocked, "Jane", "changes_requested", notes="ask about EIC")["decision"] == "changes_requested"


def test_html_memo_escapes_and_shows_review_state(kb, releasable_wp):
    releasable_wp["meta"]["question"] = "<script>alert(1)</script>"
    html = to_html(releasable_wp)
    assert "<script>alert(1)" not in html and "&lt;script&gt;" in html
    assert "Not reviewed" in html and "120,000.00" in html
    sign_off(releasable_wp, "Jane Preparer", "approved")
    assert "Jane Preparer" in to_html(releasable_wp) and "stale" not in to_html(releasable_wp).split("<h2>Review")[1]


def test_cli_signoff_and_memo_on_a_file(releasable_wp, tmp_path, capsys):
    f = tmp_path / "wp.json"
    f.write_text(json.dumps(releasable_wp), encoding="utf-8")
    assert cli.main(["signoff", str(f), "--reviewer", "Jane", "--decision", "approved"]) == 0
    assert json.loads(f.read_text(encoding="utf-8"))["signoffs"][0]["reviewer"] == "Jane"
    assert cli.main(["signoff", str(f), "--status"]) == 0
    assert cli.main(["memo", str(f), "--out", str(tmp_path / "m.html")]) == 0
    assert "Jane" in (tmp_path / "m.html").read_text(encoding="utf-8")
    assert cli.main(["signoff", str(f), "--reviewer", "", "--decision", "approved"]) == 1
