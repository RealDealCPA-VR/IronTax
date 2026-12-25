import csv
import io
import json

import pytest

from irontax import assets
from irontax.errors import IronTaxError
from irontax.integrations import WORKPAPER_COLUMNS, to_irontrace, to_workpaper_csv
from irontax.pipeline import resolve

CASE = {"tax_year": 2024, "facts": {"filing_status": "single", "wages": 50000}}


def test_asset_requires_named_verifier_and_known_issue(kb, tmp_path):
    with pytest.raises(IronTaxError, match="human verifier"):
        assets.save_asset(CASE, verified_by="", issue="fed.ind.tax_liability", directory=tmp_path, kb=kb)
    with pytest.raises(IronTaxError, match="unknown issue"):
        assets.save_asset(CASE, verified_by="J. Preparer", issue="nope", directory=tmp_path, kb=kb)
    with pytest.raises(IronTaxError, match="does not resolve completely"):
        assets.save_asset({"tax_year": 2024, "facts": {"wages": 1}}, verified_by="J. Preparer",
                          issue="fed.ind.tax_liability", directory=tmp_path, kb=kb)


def test_asset_round_trip_and_drift(kb, tmp_path):
    path = assets.save_asset(CASE, verified_by="J. Preparer", issue="fed.ind.tax_liability", directory=tmp_path, kb=kb,
                             counterexamples=[{"facts": {"wages": 60000}, "note": "higher wages"}])
    a = json.loads(path.read_text(encoding="utf-8"))
    assert a["verified_by"] == "J. Preparer" and a["applies_to"] == [2024, 2024]
    assert a["rules"] and a["authorities"] and a["expected"]["total_tax"] == 4019
    assert [x["id"] for x in assets.list_assets(tmp_path, kb)] == [a["id"]]
    assert assets.regress(tmp_path, kb) == [{"id": a["id"], "ok": True, "detail": "", "verified_by": "J. Preparer"}]

    a["expected"]["total_tax"] = 1  # simulate a rule change that moves the answer
    path.write_text(json.dumps(a), encoding="utf-8")
    drift = assets.regress(tmp_path, kb)[0]
    assert not drift["ok"] and "expected 1, got 4019" in drift["detail"]

    a["expected"]["total_tax"] = 4019
    a["counterexamples"] = [{"facts": {"wages": 50000}, "note": "same facts"}]
    path.write_text(json.dumps(a), encoding="utf-8")
    assert "no longer leads to a different result" in assets.regress(tmp_path, kb)[0]["detail"]


def test_irontrace_export_follows_v1_envelope(kb):
    wp = resolve(CASE, kb)
    lines = [json.loads(x) for x in to_irontrace(wp, ts=1766600000.0).splitlines()]
    assert lines[0]["type"] == "run_start" and lines[-1]["type"] == "run_end"
    assert [e["seq"] for e in lines] == list(range(len(lines)))
    assert len({e["run_id"] for e in lines}) == 1
    assert all(e["v"] == 1 and isinstance(e["ts"], float) and isinstance(e["data"], dict) for e in lines)
    calls = {e["data"]["call_id"] for e in lines if e["type"] == "tool_call"}
    results = {e["data"]["call_id"] for e in lines if e["type"] == "tool_result"}
    assert calls and calls == results
    assert lines[-1]["data"]["outcome"]["values"]["total_tax"] == 4019


def test_workpaper_csv_has_one_row_per_trace_step(kb):
    wp = resolve(CASE, kb)
    rows = list(csv.reader(io.StringIO(to_workpaper_csv(wp))))
    assert rows[0] == WORKPAPER_COLUMNS
    assert len(rows) - 1 == len(wp.calculation["trace"])
    assert any(r[1] == "fed.ind.regular_tax" and r[7] == "4019" for r in rows[1:])
