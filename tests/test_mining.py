import json

from irontax import mining
from irontax.cli import main

CIT = {"passage": 1, "source": "irs-i1120-2025", "authorities": ["i1120-2025", "not-a-record"],
       "quote": "allows public utilities a deduction of 40% of the smaller of"}


def _rep(question, cits=(CIT,), answer="40% of the smaller amount."):
    return {"question": question, "answer": answer, "citations": list(cits)}


def test_only_answers_with_verified_citations_are_logged(tmp_path):
    assert mining.log(_rep("q", cits=()), tmp_path) is None
    assert mining.log({"question": "q", "answer": None, "citations": [CIT]}, tmp_path) is None
    path = mining.log(_rep("How do public utilities deduct preferred dividends?"), tmp_path)
    assert json.loads(path.read_text(encoding="utf-8").splitlines()[0])["question"].startswith("How do")


def test_recurring_questions_become_a_draft_proposal(kb, tmp_path):
    for q in ["How do public utilities deduct preferred dividends paid?",
              "public utilities preferred dividends paid deduction amount",
              "What deduction do public utilities get for preferred dividends paid"]:
        mining.log(_rep(q), tmp_path)
    other = dict(CIT, source="irs-p527-2025", quote="Postponing decision.", authorities=[])
    mining.log(_rep("Can I postpone the hobby-loss presumption for a rental?", cits=(other,)), tmp_path)
    assert mining.mine(kb, tmp_path, min_count=4) == []
    (p,) = mining.mine(kb, tmp_path, min_count=3)
    assert p["status"] == "draft" and p["id"].startswith("draft.mined.") and p["asked"] == 3
    assert p["authorities"] == ["i1120-2025"]                 # only stored authority records
    assert p["quotes"] == [{"source": "irs-i1120-2025", "quote": CIT["quote"]}] and "public" in p["id"]
    (path,) = mining.write([p], tmp_path)
    assert path.parent == tmp_path / "proposals" and json.loads(path.read_text(encoding="utf-8"))["id"] == p["id"]
    assert p["id"] not in kb.registry.rules                   # the registry never loads a proposal


def test_questions_quoting_the_same_passage_are_grouped(kb, tmp_path):
    for q in ["utility dividend rule?", "what about section 247", "Form 1120 line 21 meaning"]:
        mining.log(_rep(q), tmp_path)
    (p,) = mining.mine(kb, tmp_path, min_count=3)
    assert p["asked"] == 3


def test_cli(kb, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("IRONTAX_HOME", str(tmp_path))
    assert main(["knowledge", "mine"]) == 0
    assert "no recurring" in capsys.readouterr().out
    for q in ["public utilities preferred dividends deduction"] * 3:
        mining.log(_rep(q), tmp_path)
    assert main(["knowledge", "mine", "--write"]) == 2
    out = capsys.readouterr().out
    assert "asked 3 times" in out and len(list((tmp_path / "proposals").glob("*.json"))) == 1
