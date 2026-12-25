"""The model layer: every output is validated, cached, counted; identifiers never leave unredacted.

``ScriptedModel`` replays fixed answers so the validation code can be tested without inference.
"""
import json
from types import SimpleNamespace

import pytest

from irontax.errors import IronTaxError
from irontax.llm import AnthropicModel, Assistant, LocalModel, NullModel, make_model, redact
from irontax.pipeline import resolve


class ScriptedModel:
    def __init__(self, answers, remote=False):
        self.name, self.remote, self.answers, self.prompts = "scripted", remote, answers, []

    def complete_json(self, system, prompt, schema):
        self.prompts.append(prompt)
        task = next(k for k in self.answers if k in json.dumps(schema))
        return self.answers[task]


TEXT = ("I'm single. My W-2 shows wages of $62,500. My SSN is 123-45-6789, email me at a.b@example.com "
        "or call 555-123-4567.")


def test_redact_identifiers():
    out = redact(TEXT + " EIN 12-3456789, account 000123456789.")
    for secret in ("123-45-6789", "a.b@example.com", "555-123-4567", "12-3456789", "000123456789"):
        assert secret not in out
    assert "62,500" in out and "[SSN]" in out and "[EIN]" in out


def test_extract_facts_validates_every_item(kb, tmp_path):
    model = ScriptedModel({"facts": {"facts": [
        {"name": "filing_status", "value": "single", "quote": "I'm single"},
        {"name": "wages", "value": "$62,500", "quote": "wages of $62,500"},
        {"name": "taxable_interest", "value": "900", "quote": "interest of $900"},   # not in the text
        {"name": "made_up_fact", "value": "1", "quote": "single"},                   # unknown name
        {"name": "ordinary_dividends", "value": "lots", "quote": "W-2"},              # wrong type
        {"name": "deduction_method", "value": "itemize", "quote": "single"},          # an election
    ]}})
    a = Assistant(model, home=tmp_path)
    facts = a.extract_facts(TEXT, kb.registry.inputs)
    assert facts == {"filing_status": "single", "wages": 62500}
    assert len(a.rejected) == 4
    assert "123-45-6789" not in model.prompts[0] and "a.b@example.com" not in model.prompts[0]
    assert "deduction_method" not in model.prompts[0]  # elections are never offered to the model


def test_cache_prevents_second_inference(kb, tmp_path):
    model = ScriptedModel({"facts": {"facts": [{"name": "wages", "value": "62500", "quote": "62,500"}]}})
    a = Assistant(model, home=tmp_path)
    first = a.extract_facts(TEXT, kb.registry.inputs)
    b = Assistant(model, home=tmp_path)
    assert b.extract_facts(TEXT, kb.registry.inputs) == first == {"wages": 62500}
    assert len(model.prompts) == 1 and b.stats()["cached"] == 1 and b.stats()["calls"] == 0


def test_issue_ids_and_questions_are_bounded(tmp_path):
    model = ScriptedModel({"issue_ids": {"issue_ids": ["qbi", "invented", "qbi"]},
                           "questions": {"questions": ["Q" * 900] + [f"q{i}" for i in range(20)]}})
    a = Assistant(model, home=tmp_path)
    assert a.discover_issues("I run a shop", [("qbi", "QBI"), ("eitc", "EITC")]) == ["qbi"]
    qs = a.challenge("summary")
    assert len(qs) == 10 and len(qs[0]) == 500


def test_no_usable_answer_is_recorded_not_raised(kb, tmp_path):
    a = Assistant(ScriptedModel({"facts": None}), home=tmp_path)
    assert a.extract_facts(TEXT, kb.registry.inputs) == {}
    assert a.stats()["errors"] and a.stats()["calls"] == 1


def test_remote_calls_are_audited_with_redacted_text(kb, tmp_path):
    a = Assistant(ScriptedModel({"facts": {"facts": []}}, remote=True), home=tmp_path)
    a.extract_facts(TEXT, kb.registry.inputs)
    log = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert "scripted" in log and "123-45-6789" not in log and "[SSN]" in log


def test_null_model_never_infers(kb, tmp_path):
    a = Assistant(NullModel(), home=tmp_path)
    assert a.extract_facts(TEXT, kb.registry.inputs) == {} and a.stats()["calls"] == 0


def test_remote_providers_need_opt_in(monkeypatch):
    monkeypatch.delenv("IRONTAX_ALLOW_REMOTE", raising=False)
    with pytest.raises(IronTaxError, match="IRONTAX_ALLOW_REMOTE"):
        make_model("anthropic")
    with pytest.raises(IronTaxError, match="not on this machine"):
        LocalModel("m", "https://models.example.com/v1")
    assert LocalModel("m", "http://127.0.0.1:11434/v1").remote is False
    assert isinstance(make_model("none"), NullModel)
    with pytest.raises(IronTaxError, match="unknown model provider"):
        make_model("gpt:4")


def _client(stop_reason, text):
    resp = SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)])
    calls = []

    def create(**kw):
        calls.append(kw)
        return resp
    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create))), calls


def test_anthropic_model_uses_structured_output_and_checks_stop_reason():
    client, calls = _client("end_turn", '{"questions": ["a"]}')
    m = AnthropicModel(allow_remote=True, client=client)
    assert m.complete_json("sys", "prompt", {"type": "object"}) == {"questions": ["a"]}
    kw = calls[0]
    assert kw["model"] == "claude-opus-5-6"
    assert kw["output_config"]["format"] == {"type": "json_schema", "schema": {"type": "object"}}
    client, _ = _client("refusal", "")
    m = AnthropicModel(allow_remote=True, client=client)
    assert m.complete_json("sys", "p", {}) is None and "refusal" in m.last_error


def test_pipeline_marks_model_facts_as_assumptions(kb, tmp_path):
    model = ScriptedModel({"facts": {"facts": [{"name": "filing_status", "value": "single", "quote": "I'm single"},
                                               {"name": "wages", "value": "62500", "quote": "wages of $62,500"}]},
                           "issue_ids": {"issue_ids": []}, "questions": {"questions": ["Any dependents?"]}})
    wp = resolve({"tax_year": 2024, "text": TEXT, "facts": {}}, kb, Assistant(model, home=tmp_path))
    d = wp.to_dict()
    assert d["inference"]["calls"] == 3
    assert d["reviewer_questions"] == ["Any dependents?"]
    # model-derived facts always need a preparer's confirmation
    review = [p for p in wp.policy_actions if p["action"] == "require_review"]
    assert any("language model" in p["reason"] for p in review)
