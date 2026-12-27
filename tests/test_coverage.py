"""Coverage map of federal tax types (TODO 13.9): kept current against the rule registry."""
import json
from types import SimpleNamespace

import pytest

from irontax.capabilities import capabilities, capabilities_markdown, validate_coverage
from irontax.knowledge import KnowledgeBase


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def test_every_rule_and_guard_is_mapped(kb):
    assert validate_coverage(kb) == []
    assert kb.validate() == []


def test_every_federal_tax_type_is_listed(kb):
    types = {t["tax_type"] for t in capabilities(kb)["coverage"]}
    assert types == {"Individual income tax", "Business and entity income tax", "Employment taxes",
                     "Estate and gift taxes", "Excise taxes", "Exempt organizations", "International",
                     "California individual income tax"}
    md = capabilities_markdown(kb)
    assert "## Coverage map of federal tax types" in md and "| Estate and gift taxes | Form 709" in md


def fake(kb, tmp_path, change):
    cov = json.loads((kb.root / "coverage" / "federal.json").read_text(encoding="utf-8"))
    change(cov)
    (tmp_path / "coverage").mkdir()
    (tmp_path / "coverage" / "federal.json").write_text(json.dumps(cov), encoding="utf-8")
    return SimpleNamespace(root=tmp_path, registry=kb.registry)


def test_a_missing_or_misfiled_rule_fails(kb, tmp_path):
    def drop_4562(cov):
        biz = next(t for t in cov["tax_types"] if t["tax_type"].startswith("Business"))
        biz["computed"][0]["rules"] = []
    problems = validate_coverage(fake(kb, tmp_path, drop_4562))
    assert problems == ["coverage map: rule fed.ind.form_4562 is not in any tax type"]


def test_a_guard_listed_as_computed_fails(kb, tmp_path):
    def misfile(cov):
        cov["tax_types"][0]["computed"][0]["rules"].append("fed.ind.guard.k1")
    assert any("is a guard, listed as computed" in p for p in validate_coverage(fake(kb, tmp_path, misfile)))
