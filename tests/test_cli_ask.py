"""`irontax resolve --ask`: the terminal interview for the facts IronTax reports missing (TODO 7.7)."""
import json
import os
import subprocess
import sys


def test_resolve_ask_interviews_for_missing_facts(repo_root, tmp_path):
    # 2025 single, wages 60,000, one child under 17: taxpayer_valid_ssn is missing. The first answer ("maybe") is
    # refused and asked again; "yes" is taken. Tax: 60,000 - 15,750 = 44,250 (Tax Table 5,075) less the 2,200 child tax
    # credit = 2,875.
    case = tmp_path / "case.json"
    case.write_text(json.dumps({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000,
                                                            "qualifying_children_under_17": 1}}), encoding="utf-8")
    saved = tmp_path / "answered.json"
    proc = subprocess.run([sys.executable, "-m", "irontax", "resolve", str(case), "--ask", "--json",
                           "--save-case", str(saved)], input="maybe\nyes\n", capture_output=True, text=True,
                          cwd=repo_root, env={**os.environ, "PYTHONPATH": str(repo_root / "src")}, timeout=300)
    assert "taxpayer_valid_ssn" in proc.stderr and "answer yes or no" in proc.stderr
    wp = json.loads(proc.stdout)
    assert wp["missing_facts"] == [] and wp["calculation"]["values"]["total_tax"] == 2875
    fact = json.loads(saved.read_text(encoding="utf-8"))["facts"]["taxpayer_valid_ssn"]
    assert fact == {"value": True, "source": "client_statement", "ref": "irontax resolve --ask"}


def test_resolve_ask_with_no_answers_leaves_the_fact_missing(repo_root, tmp_path):
    case = tmp_path / "case.json"
    case.write_text(json.dumps({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000,
                                                            "qualifying_children_under_17": 1}}), encoding="utf-8")
    proc = subprocess.run([sys.executable, "-m", "irontax", "resolve", str(case), "--ask", "--json"], input="",
                          capture_output=True, text=True, cwd=repo_root,
                          env={**os.environ, "PYTHONPATH": str(repo_root / "src")}, timeout=300)
    assert [m["name"] for m in json.loads(proc.stdout)["missing_facts"]] == ["taxpayer_valid_ssn"]
