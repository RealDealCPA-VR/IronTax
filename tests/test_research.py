import json

from irontax import research
from irontax.cli import main
from irontax.llm import Assistant, NullModel

Q = "deduction for dividends paid on preferred stock of public utilities"


class Scripted:
    """A model that returns a fixed reply (no network)."""
    name, remote = "scripted", False

    def __init__(self, reply):
        self.reply = reply

    def complete_json(self, system, prompt, schema):
        assert "[1]" in prompt and Q in prompt
        return self.reply


def _passage(rep, needle):
    return next(p for p in rep["passages"] if needle in " ".join(p["text"].split()))


def test_search_finds_the_stored_passage(kb):
    hits = research.search(kb, Q, top=5)
    p = next(p for p in hits if p["source"] == "irs-i1120-2025")
    assert "allows public utilities a deduction of 40%" in " ".join(p["text"].split())
    assert "i1120-2025" in p["authorities"] and p["url"].startswith("https://www.irs.gov/")
    assert [h["n"] for h in hits] == list(range(1, len(hits) + 1))


def test_no_match_and_no_model(kb):
    assert research.research(kb, "zzyzx qwxv")["status"] == "no stored source matches"
    rep = research.research(kb, Q, top=3)
    assert rep["status"] == "passages only" and rep["answer"] is None and len(rep["passages"]) == 3


def test_a_synthesis_keeps_only_verified_quotes(kb, tmp_path):
    hits = research.search(kb, Q, top=5)
    n = next(p["n"] for p in hits if p["source"] == "irs-i1120-2025")
    reply = {"answer": "A public utility deducts 40% of the smaller of the preferred dividends it paid or its taxable "
                       f"income figured without the deduction [{n}].",
             "citations": [{"passage": n, "quote": "allows public utilities a deduction of 40% of the smaller of"},
                           {"passage": n, "quote": "allows every corporation a deduction of 100%"},
                           {"passage": 99, "quote": "anything"}]}
    rep = research.research(kb, Q, Assistant(Scripted(reply), home=tmp_path), top=5)
    assert rep["status"].startswith("synthesized") and rep["answer"].startswith("A public utility")
    assert [c["quote"] for c in rep["citations"]] == ["allows public utilities a deduction of 40% of the smaller of"]
    assert rep["citations"][0]["source"] == "irs-i1120-2025" and len(rep["rejected"]) == 2


def test_an_answer_without_a_verified_quote_is_dropped(kb, tmp_path):
    reply = {"answer": "Utilities deduct everything.", "citations": [{"passage": 1, "quote": "not in the text at all"}]}
    rep = research.research(kb, Q, Assistant(Scripted(reply), home=tmp_path), top=3)
    assert rep["answer"] is None and rep["status"].startswith("passages only") and rep["rejected"]


def test_a_null_model_gives_passages_only(kb, tmp_path):
    rep = research.research(kb, Q, Assistant(NullModel(), home=tmp_path), top=2)
    assert rep["answer"] is None and len(rep["passages"]) == 2


def test_cli(capsys):
    assert main(["research", Q, "--top", "2"]) == 0
    out = capsys.readouterr().out
    assert "Status: passages only" in out and "[1] " in out and "not a conclusion of the engine" in out
    assert main(["research", Q, "--top", "1", "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)["passages"]) == 1
