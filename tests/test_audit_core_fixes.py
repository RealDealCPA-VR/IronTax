"""Regression tests for core engine, pipeline, compliance, planner, multiyear, documents, and integrations audit fixes."""
from __future__ import annotations

import csv
import dataclasses
import io
import json
import subprocess
import time
from decimal import Decimal

import pytest

import irontax
from irontax import bench, carryforward, documents, integrations, multiyear, planner, positions, review
from irontax.compliance import classify
from irontax.engine import Evaluation, Fact, coerce, evaluate
from irontax.errors import ExprError, IronTaxError, RuleError
from irontax.expr import compile_expr
from irontax.knowledge import KnowledgeBase, load_knowledge, reload_knowledge
from irontax.money import D, round_half_up, to_jsonable
from irontax.pipeline import resolve
from irontax.rules import Registry, parse_rule


# ------------------------------------------------------------------ 1. money.py & expr.py
@pytest.mark.parametrize("bad", [
    float("nan"), float("inf"), float("-inf"),
    Decimal("NaN"), Decimal("sNaN"), Decimal("Infinity"), Decimal("-Infinity"),
    "NaN", "sNaN", "Inf", "-Inf", "Infinity", "-Infinity",
    "1e30", "1e99999999", 10**25, Decimal("1e-200"), Decimal("0e1000"),
])
def test_money_D_rejects_non_finite_and_out_of_range(bad):
    with pytest.raises(ValueError):
        D(bad)


@pytest.mark.parametrize("bad", [
    Decimal("NaN"), Decimal("sNaN"), Decimal("Infinity"), Decimal("-Infinity"), Decimal("1e99999999"),
])
def test_to_jsonable_rejects_non_finite_and_huge_decimals(bad):
    with pytest.raises(ValueError):
        to_jsonable(bad)


def test_coerce_count_rejects_infinity(kb):
    spec = kb.registry.inputs["qualifying_children_under_17"]
    for bad in (Decimal("Infinity"), "Infinity", float("inf"), Decimal("NaN")):
        with pytest.raises(ExprError):
            coerce(spec, bad, "qualifying_children_under_17")


@pytest.mark.parametrize("bad_wages", ["NaN", "Infinity", "-Inf", float("-inf"), "1e30"])
def test_resolve_rejects_non_finite_and_huge_wages(kb, bad_wages):
    with pytest.raises(ExprError):
        resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": bad_wages}}, kb)


def test_expr_ast_depth_and_node_limits():
    with pytest.raises(ExprError, match="nesting depth"):
        compile_expr("not " * 100 + "True")
    with pytest.raises(ExprError, match="nesting depth"):
        compile_expr("not " * 1500 + "True")
    with pytest.raises(ExprError, match="node count"):
        compile_expr("min(" + ", ".join(["1"] * 2100) + ")")


@pytest.mark.parametrize("src", ["0x10", "0b10", "0o10", "1e999"])
def test_expr_rejects_non_decimal_and_huge_literals(src):
    with pytest.raises(ExprError):
        compile_expr(src)


def test_expr_runtime_errors_converted_to_expr_error():
    def env(n):
        return {"x": Decimal(1), "s": "abc", "t": {"a": Decimal(1)}}[n]

    for src in ["min()", "max()", "x < s", "x in x", "t[[1]]", "round_to(x, 200)"]:
        with pytest.raises(ExprError):
            compile_expr(src).evaluate(env)


# ------------------------------------------------------------------ 2. engine.py & rules.py
def test_caller_override_of_producer_outputs_never_certifies_or_skips_challenges(kb):
    # Direct total_tax override -> traced, flagged, downgraded, not releasable
    wp = resolve({"tax_year": 2024, "facts": {"filing_status": "single", "wages": 50000,
                                              "federal_withholding": 5000, "total_tax": 0}}, kb)
    assert not wp.releasable
    assert wp.classification in ("uncertain", "unsupported")
    assert any(o["name"] == "total_tax" for o in wp.calculation["overridden_outputs"])
    assert any(e["kind"] == "overridden rule output" for e in wp.escalations)
    assert any(t["expr"] == "caller override" and t["step"] == "total_tax" for t in wp.calculation["trace"])
    c_tt = next(c for c in wp.conclusions if c.name == "total_tax")
    assert c_tt.classification != "established"

    # Overriding taxable_income=0 must NOT pass independent challenges and release
    wp2 = resolve({"tax_year": 2024, "facts": {"filing_status": "single", "wages": 50000,
                                               "federal_withholding": 5000, "taxable_income": 0}}, kb)
    assert not wp2.releasable
    assert any(not c["ok"] and c["id"] == "regular-tax-independent" for c in wp2.challenges)

    # Overriding tax_method='Form 8615' must NOT skip independent regular_tax check
    wp3 = resolve({"tax_year": 2024, "facts": {"filing_status": "single", "wages": 50000,
                                               "federal_withholding": 5000, "regular_tax": 100,
                                               "tax_method": "Form 8615"}}, kb)
    assert not wp3.releasable
    ch = {c["id"]: c for c in wp3.challenges}
    assert "regular-tax-independent" in ch and not ch["regular-tax-independent"]["ok"]

    # Overriding TY2027 outputs must abstain (never certify TY2027 as established)
    wp4 = resolve({"tax_year": 2027, "facts": {"filing_status": "single", "wages": 50000,
                                               "total_tax": 0, "agi": 50000, "regular_tax": 0}}, kb)
    assert not wp4.releasable
    assert wp4.classification == "unsupported"
    assert all(c.classification == "unsupported" for c in wp4.conclusions)


def test_multi_output_rule_internal_step_respects_caller_override():
    r = parse_rule({
        "id": "r.multi", "version": "1", "status": "validated", "years": [2024, 2024],
        "authorities": ["a"], "inputs": {"x": {"type": "money"}},
        "steps": [
            {"name": "out_a", "expr": "x * 2"},
            {"name": "out_b", "expr": "out_a + 10"},
        ],
        "outputs": ["out_a", "out_b"],
    })
    reg = Registry([r])
    res = evaluate(reg, 2024, {"x": 5, "out_a": 100}, ["out_a", "out_b"])
    assert res.values == {"out_a": Decimal(100), "out_b": Decimal(110)}
    assert [o["name"] for o in res.overridden_outputs] == ["out_a"]


def test_param_authority_emitted_into_trace_and_result(kb):
    # Synthetic rule with a distinct parameter-only authority
    r = parse_rule({
        "id": "r.param_auth", "version": "1", "status": "validated", "years": [2024, 2024],
        "authorities": ["rule-auth"], "inputs": {"x": {"type": "money"}},
        "params": {"rate": {"authority": ["param-only-auth"], "by_year": {"2024": Decimal("0.10")}}},
        "steps": [{"name": "out", "expr": "x * rate"}],
        "outputs": ["out"],
    })
    res = evaluate(Registry([r]), 2024, {"x": 100}, ["out"])
    assert "param-only-auth" in res.trace[-1].authorities
    assert "param-only-auth" in res.authorities

    # Real KB rule: 2025 SALT cap parameter carries pl-119-21-70120
    real = evaluate(kb.registry, 2025, {"filing_status": "single", "wages": 200000,
                                        "salt_income_or_sales_taxes": 30000}, ["schedule_a_line7"])
    assert "pl-119-21-70120" in real.authorities


def test_guard_isolation_and_return_scoping(kb):
    # Corporate calculate() must NOT execute Form 1040 rules or attach 1040 undetermined guards
    res = irontax.calculate(2024, {"corp_gross_receipts": 500000, "corp_other_deductions": 200000}, ["corp_line31"], kb=kb)
    assert not any(r.startswith("fed.ind.") for r in res.rules_applied)
    assert not any(g["rule"].startswith("fed.ind.") for g in res.guards_undetermined + res.guards_fired)

    # Guard evaluation on 1040 must not pollute trace, rules_applied, or assumptions
    f = {"filing_status": "single", "wages": 60000, "federal_withholding": 9000}
    with_g = Evaluation(kb.registry, 2025, f).run(["total_tax"], guards=True)
    no_g = Evaluation(kb.registry, 2025, f).run(["total_tax"], guards=False)
    assert with_g.rules_applied == no_g.rules_applied
    assert len(with_g.trace) == len(no_g.trace)
    assert with_g.assumptions == no_g.assumptions
    assert with_g.authorities == no_g.authorities


def test_intra_rule_step_cycle_detected_statically_and_at_runtime():
    r = parse_rule({
        "id": "r.cyc", "version": "1", "status": "validated", "years": [2024, 2024],
        "authorities": ["a"], "inputs": {},
        "steps": [
            {"name": "a", "expr": "b + 1"},
            {"name": "b", "expr": "a + 1"},
        ],
        "outputs": ["a"],
    })
    reg = Registry([r])
    assert any("step cycle" in p for p in reg.validate())
    with pytest.raises(RuleError, match="circular step dependency"):
        evaluate(reg, 2024, {}, ["a"])


@pytest.mark.parametrize("bad_facts", [
    {"filing_status": "single", "wages": -50000, "taxable_interest": 60000},
    {"filing_status": "single", "wages": 25000, "federal_withholding": -500},
])
def test_negative_wages_and_withholding_rejected(kb, bad_facts):
    with pytest.raises(ExprError, match="non-negative"):
        resolve({"tax_year": 2025, "facts": bad_facts}, kb)


# ------------------------------------------------------------------ 3. pipeline, review, positions, compliance
@pytest.mark.parametrize("ret, year", [("990T", 2025), ("2290", 2025), ("720", 2027), ("8849", 2027)])
def test_empty_conclusions_cannot_release_or_be_approved(kb, ret, year):
    wp = resolve({"tax_year": year, "return": ret, "facts": {}}, kb)
    assert wp.conclusions == []
    assert wp.classification in ("uncertain", "unsupported")
    assert not wp.releasable
    with pytest.raises(IronTaxError, match="cannot approve"):
        review.sign_off(wp.to_dict(), "Jane CPA", "approved")


def test_malformed_fact_on_2290_raises_expr_error_instead_of_empty_release(kb):
    with pytest.raises(ExprError):
        resolve({"tax_year": 2025, "return": "2290", "facts": {"hvut_line2": "abc"}}, kb)


def test_out_of_target_guards_block_release(kb):
    # CA 2026 guard (ca.ind.form_540_2026) affects ca_line64 (not in 2026 targets)
    wp_ca = resolve({"tax_year": 2026, "facts": {"filing_status": "single", "wages": 80000,
                                                 "federal_withholding": 12000, "ca_resident": True}}, kb)
    assert any(g["rule"] == "ca.ind.form_540_2026" for g in wp_ca.calculation["guards_fired"])
    assert wp_ca.classification == "uncertain"
    assert not wp_ca.releasable

    # Form 461 EBL guard affects amt_atnol_carryover_next_year (not in 1040 targets)
    # 2025 single EBL limit is 313,000: 400,000 - (50,000 + 313,000) = 37,000 excess
    wp_ebl = resolve({"tax_year": 2025, "facts": {
        "filing_status": "single", "wages": 600000, "ss_wages": 176100, "federal_withholding": 120000,
        "schedule_c_net_profit": -400000, "form_4797_other_gains": 50000, "f461_qbi_disallowed": 37000,
        "f461_line8": 0, "f461_nonbusiness_income": 0, "f461_nonbusiness_losses": 0,
    }}, kb)
    assert any(g["rule"] == "fed.ind.guard.excess_business_loss_amt" for g in wp_ebl.calculation["guards_fired"])
    assert wp_ebl.classification == "uncertain"
    assert not wp_ebl.releasable


def test_unknown_facts_and_unsupported_jurisdictions_block_release(kb):
    # Misspelled fact
    wp_typo = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wage": 50000}}, kb)
    assert "wage" in wp_typo.facts["unknown"]
    assert wp_typo.classification == "uncertain"
    assert not wp_typo.releasable
    assert any(e["kind"] == "unrecognized fact" and e["level"] == "required" for e in wp_typo.escalations)

    # Unsupported jurisdiction US-NY
    wp_ny = resolve({"tax_year": 2025, "jurisdiction": "US-NY",
                     "facts": {"filing_status": "single", "wages": 80000, "federal_withholding": 12000}}, kb)
    assert wp_ny.classification == "unsupported"
    assert not wp_ny.releasable
    assert any(e["kind"] == "unsupported jurisdiction" and e["level"] == "required" for e in wp_ny.escalations)

    # Unsupported state fact inside facts
    wp_state = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 80000,
                                                    "federal_withholding": 12000, "state": "TX", "ny_resident": True}}, kb)
    assert wp_state.classification == "unsupported"
    assert not wp_state.releasable
    assert any(e["kind"] == "unsupported jurisdiction" for e in wp_state.escalations)

    # CA Form 100 (corporate) is NOT supported, and ca.ind.* guard must NOT run on 1120
    wp_ca_corp = resolve({"tax_year": 2026, "return": "1120", "jurisdiction": "US-CA",
                          "facts": {"corp_gross_receipts": 500000, "ca_resident": True}}, kb)
    assert wp_ca_corp.classification == "unsupported"
    assert not wp_ca_corp.releasable
    assert not any(g["rule"].startswith("ca.ind.") for g in wp_ca_corp.calculation["guards_fired"])

    # Supported US-CA 2025 individual return still works
    wp_ca_ok = resolve({"tax_year": 2025, "jurisdiction": "US-CA",
                        "facts": {"filing_status": "single", "wages": 80000, "federal_withholding": 12000,
                                  "ca_resident": True, "ca_other_subtractions": 0, "ca_line16_additions": 0,
                                  "ca_withholding": 5000}}, kb)
    assert not any(e["kind"] == "unsupported jurisdiction" for e in wp_ca_ok.escalations)


def test_employees_and_beneficiaries_rejected_in_resolve_even_with_facts(kb):
    with pytest.raises(ValueError, match="payroll"):
        resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000},
                 "employees": [{"name": "A", "quarters": [{"wages": 1000}]}]}, kb)
    with pytest.raises(ValueError, match="beneficiaries"):
        resolve({"tax_year": 2025, "return": "1041", "facts": {"fid_interest": 10000},
                 "beneficiaries": [{"name": "W", "income_required": 5000}]}, kb)


def test_form_draft_authorities_surfaced_without_breaking_2026_release(kb):
    wp = resolve({"tax_year": 2026, "facts": {"filing_status": "single", "wages": 50000,
                                              "federal_withholding": 5000}}, kb)
    assert wp.meta["draft_authorities"]
    assert wp.meta["knowledge_sha256"] == kb.fingerprint()
    assert any(e["kind"] == "draft authority" and e["level"] == "recommended" for e in wp.escalations)
    assert wp.releasable


def test_mixed_verified_and_unverified_authority_is_flagged(kb):
    from irontax.authority import AuthorityStore
    unv_auth = dataclasses.replace(kb.store.get("f1040-2024"), id="test-unverified", verification="unverified")
    store2 = AuthorityStore(sources=kb.store.sources, authorities={**kb.store.authorities, "test-unverified": unv_auth},
                            source_dir=kb.store.source_dir)
    r = parse_rule({
        "id": "fed.ind.test_mixed", "version": "1", "status": "validated", "years": [2024, 2024],
        "authorities": ["f1040-2024", "test-unverified"],
        "inputs": {"wages": {"type": "money", "default": 0, "assumption": kb.registry.inputs["wages"].assumption}},
        "steps": [{"name": "test_mixed_out", "expr": "wages + 1", "authority": ["f1040-2024", "test-unverified"]}],
        "outputs": ["test_mixed_out"],
    })
    reg2 = Registry(list(kb.registry.rules.values()) + [r])
    reg2.bind_authorities(store2.authorities)
    from irontax.issues import Issue, IssueCatalog
    iss = Issue("test.mixed", "Test mixed", [compile_expr("wages > 0")], ["test_mixed_out"])
    kb2 = dataclasses.replace(kb, store=store2, registry=reg2,
                              issues=IssueCatalog(kb.issues.issues + [iss], kb.issues.conflicts))
    wp = resolve({"tax_year": 2024, "facts": {"filing_status": "single", "wages": 50000,
                                              "federal_withholding": 5000}}, kb2)
    c = next(x for x in wp.conclusions if x.name == "test_mixed_out")
    assert c.classification == "conditional"
    assert any("test-unverified" in cond for cond in c.conditions)


def test_no_spurious_policy_warnings_on_1065_1120s_2290_8849(kb):
    cases = [
        {"tax_year": 2025, "return": "1065", "facts": {"pship_gross_receipts": 100000}},
        {"tax_year": 2025, "return": "1120S", "facts": {"scorp_gross_receipts": 100000}},
        {"tax_year": 2025, "return": "2290", "vehicles": [{"vin": "A", "weight": 80000}]},
        {"tax_year": 2025, "return": "8849", "form_8849_schedule": 1,
         "fuel_claims": [{"line": "1a", "type_of_use": 2, "gallons": 5000}]},
    ]
    for case in cases:
        wp = resolve(case, kb)
        assert not any("could not be evaluated" in p["reason"] for p in wp.policy_actions), (case["return"], wp.policy_actions)


def test_qbi_columns_run_after_rentals_populate_rental_qbi(kb):
    case = {
        "tax_year": 2025,
        "facts": {
            "filing_status": "single", "wages": 150000, "ss_wages": 150000,
            "schedule_c_net_profit": 100000, "qbi_w2_wages": 40000, "qbi_ubia": 0, "qbi_is_sstb": False,
        },
        "partnership_k1s": [{
            "partnership": "Alpha LP", "beginning_basis": 500000, "material_participation": True,
            "trading_business": False, "all_at_risk": True, "box1": 60000,
            "qbi": {"amount": 60000, "w2_wages": 20000, "ubia": 0, "sstb": False},
        }],
        "rentals": [{
            "description": "Office", "type": 1, "fair_rental_days": 365, "personal_use_days": 0,
            "rents": 40000, "expenses": {"repairs": 10000}, "active_participation": True,
            "all_at_risk": True, "trade_or_business": True,
        }],
    }
    wp = resolve(case, kb)
    # Must NOT auto-assign qbi_own_column (which would absorb rental_qbi into Schedule C); must ask for columns
    assert "qbi_own_column" not in wp.facts["provided"]
    assert "qbi_b1_income" in wp.calculation["missing_facts"]


def test_stage1_strict_bools_D_parsing_and_shape_validation(kb):
    # eo_nol_coordinated as string "true" or Fact(True) rejected
    for val in ("true", Fact(True), {"value": "true"}):
        with pytest.raises(ValueError, match="eo_nol_coordinated"):
            resolve({"tax_year": 2025, "return": "990T", "facts": {"eo_nol_coordinated": val}}, kb)

    # ca_resident="false" on form_8814_children must NOT produce CA FTB 3803 facts
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000, "ca_resident": "false"},
                  "form_8814_children": [{"taxable_interest": 2000, "ordinary_dividends": 0}]}, kb)
    assert not any(k.startswith("ca_") for k in wp.facts["provided"] if k != "ca_resident")

    # Formatted currency string in nol_carryover uses D() without ConversionSyntax crash
    wp_nol = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 30000,
                                                  "nol_carryover": "$1,000"}}, kb)
    assert wp_nol.calculation["values"]["nol_deduction"] == 1000

    # Malformed case shapes raise ValueError (not TypeError / AttributeError / silent [] -> {})
    for bad_case in ("not a dict", {"facts": {}}, {"tax_year": None, "facts": {}},
                     {"tax_year": True, "facts": {}}, {"tax_year": 2025, "facts": "bad"},
                     {"tax_year": 2025, "facts": []}):
        with pytest.raises(ValueError):
            resolve(bad_case, kb)


def test_nol_first_pass_recomputed_in_alternatives(kb):
    facts = {
        "filing_status": "single", "wages": 100000, "nol_carryover": 90000, "amt_atnold": 0,
        "itemized_deductions": 25000, "itemized_taxes_line7": 0, "deduction_method": "standard",
    }
    wp = resolve({"tax_year": 2025, "facts": facts}, kb)
    alt = next(a for a in wp.alternatives if a["election"] == "deduction_method" and a["value"] == "itemize")
    direct = resolve({"tax_year": 2025, "facts": {**facts, "deduction_method": "itemize"}}, kb)
    assert alt["values"]["total_tax"] == direct.calculation["values"]["total_tax"]


def test_positions_strict_booleans_reg_contrary_and_authorities(kb):
    for key in ("disclosed", "contrary_to_regulation", "tax_shelter", "client_informed"):
        with pytest.raises(ValueError, match="boolean"):
            positions.assess([{"description": "x", "authority": "reasonable_basis", key: "false"}])

    # Contrary to regulation and undisclosed -> unreasonable + Form 8275-R finding + penalty advice required
    (row,), counts = positions.assess([{
        "description": "Challenge reg", "authority": "substantial_authority",
        "contrary_to_regulation": True, "disclosed": False,
    }])
    assert row["unreasonable"] is True
    assert row["penalty_advice_missing"] is True
    assert any("8275-R" in f for f in row["findings"])
    assert counts["positions_unreasonable"] == 1

    # Wired into wp.authorities
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000, "federal_withholding": 5000},
                  "positions": [{"description": "Challenge reg", "authority": "substantial_authority",
                                 "contrary_to_regulation": True, "disclosed": False}]}, kb)
    assert not wp.releasable
    auth_ids = {a["id"] for a in wp.authorities}
    assert set(positions.AUTHORITIES) <= auth_ids


# ------------------------------------------------------------------ 4. knowledge.py
def test_knowledge_fingerprint_and_reload():
    kb1 = load_knowledge()
    fp1 = kb1.fingerprint()
    assert len(fp1) == 64 and all(c in "0123456789abcdef" for c in fp1)
    assert kb1.fingerprint() == fp1
    kb2 = reload_knowledge()
    assert kb2 is not kb1
    assert kb2.fingerprint() == fp1


# ------------------------------------------------------------------ 5. multiyear.py & carryforward.py
def test_multiyear_merges_rental_carryforwards(kb):
    y1 = {
        "tax_year": 2024, "facts": {"filing_status": "single", "wages": 200000},
        "rentals": [{"description": "House", "type": 1, "fair_rental_days": 365, "personal_use_days": 0,
                     "rents": 10000, "expenses": {"repairs": 25000}, "active_participation": True,
                     "all_at_risk": True, "trade_or_business": False}],
    }
    y2 = {
        "tax_year": 2025, "facts": {"filing_status": "single", "wages": 200000},
        "rentals": [{"description": "House", "type": 1, "fair_rental_days": 365, "personal_use_days": 0,
                     "rents": 30000, "expenses": {"repairs": 10000}, "active_participation": True,
                     "all_at_risk": True, "trade_or_business": False}],
    }
    res = multiyear.simulate_years({"years": [y1, y2]}, kb)
    r2 = res["years"][1]
    assert r2["case"]["rentals"][0]["prior_unallowed"] == Decimal("15000")
    assert any("rental House" in note for note in r2["carried_in"])
    # $20,000 net rental profit offset by $15,000 carried unallowed loss -> $5,000 reported
    assert r2["work_product"].facts["provided"]["rental_passive_reported"]["value"] == 5000

    # Stating prior_unallowed again in year 2 is refused by name
    y2_dup = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 200000},
              "rentals": [{**y2["rentals"][0], "prior_unallowed": 15000}]}
    with pytest.raises(ValueError, match="prior_unallowed carries from 2024"):
        multiyear.simulate_years({"years": [y1, y2_dup]}, kb)

    # Dropping carried rental in year 2 is refused by name
    with pytest.raises(ValueError, match="rental 'House' carries"):
        multiyear.simulate_years({"years": [y1, {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 200000}}]}, kb)


def test_multiyear_2026_to_2027_does_not_crash(kb):
    res = multiyear.simulate_years({"years": [
        {"tax_year": 2026, "facts": {"filing_status": "single", "wages": 50000, "federal_withholding": 5000}},
        {"tax_year": 2027, "facts": {"filing_status": "single", "wages": 50000, "federal_withholding": 5000}},
    ]}, kb)
    assert [y["tax_year"] for y in res["years"]] == [2026, 2027]
    assert res["years"][0]["not_figured"] == []
    assert res["years"][1]["work_product"].classification == "unsupported"
    assert not res["years"][1]["work_product"].releasable


def test_carryforward_round_half_up_and_precision(kb):
    # Verify round_half_up behavior directly (10.005 -> 10.01, not banker's rounding 10.00)
    assert round_half_up(Decimal("10.005"), 2) == Decimal("10.01")
    # High-precision Decimal preserved via WorkProduct.facts_raw
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": Decimal("123456789012345.6789")}}, kb)
    assert wp.facts_raw["wages"].value == Decimal("123456789012345.6789")


# ------------------------------------------------------------------ 6. planner.py
def test_planner_business_purpose_false_forward_after_and_max_actions_cap(kb, tmp_path):
    base = {"kind": "transaction", "years": [2024, 2024], "authority": ["f1040-2024"]}
    # Action 'second' listed BEFORE its prerequisite 'first', plus business-purpose action
    (tmp_path / "acts.json").write_text(json.dumps({"actions": [
        {**base, "id": "needs-purpose", "title": "Purpose step", "requires_business_purpose": True,
         "set": {"itemized_deductions": "40000"}},
        {**base, "id": "second", "title": "Second step", "after": ["first"],
         "set": {"itemized_deductions": "45000"}},
        {**base, "id": "first", "title": "First step",
         "set": {"deduction_method": "'itemize'"}},
    ]}), encoding="utf-8")

    case = {"tax_year": 2024, "facts": {"filing_status": "mfj", "wages": 150000, "federal_withholding": 20000,
                                        "itemized_deductions": 32000, "business_purpose_documented": False}}
    t0 = time.perf_counter()
    res = planner.plan(case, kb, max_actions=500000, actions_dir=tmp_path)
    elapsed = time.perf_counter() - t0
    assert elapsed < 5.0  # capped at len(applicable), no CPU DoS

    rejected = {tuple(r["actions"]): r["reason"] for r in res.rejected}
    assert ("needs-purpose",) in rejected and "business purpose" in rejected[("needs-purpose",)]
    # Forward `after` combo succeeds without crashing and orders `first` before `second`
    combo = next(c for c in res.ranked if len(c["actions"]) == 2)
    assert [a["id"] for a in combo["actions"]] == ["first", "second"]


def test_planner_propagates_undetermined_guards_and_rejects_guarded_plans(kb, tmp_path):
    guard = parse_rule({
        "id": "test.guard.planner_undet", "kind": "guard", "version": "1", "status": "validated",
        "years": [2024, 2024], "authorities": ["f1040-2024"], "provision": "Planner test guard",
        "message": "not built", "todo": "0.0", "affects": ["total_tax"],
        "inputs": {"planner_guard_flag": {"type": "bool", "description": "Flag?"}},
        "condition": "planner_guard_flag",
    })
    reg2 = Registry(list(kb.registry.rules.values()) + [guard])
    reg2.bind_authorities(kb.store.authorities)
    kb2 = dataclasses.replace(kb, registry=reg2)
    (tmp_path / "acts.json").write_text(json.dumps({"actions": [{
        "id": "bump", "title": "Increase itemized", "kind": "transaction", "years": [2024, 2024],
        "authority": ["f1040-2024"], "set": {"itemized_deductions": "40000"},
    }]}), encoding="utf-8")
    case = {"tax_year": 2024, "facts": {"filing_status": "mfj", "wages": 150000, "federal_withholding": 20000,
                                        "itemized_deductions": 32000}}
    res = planner.plan(case, kb2, max_actions=1, actions_dir=tmp_path)
    # Baseline carries guards_undetermined; guarded candidate is rejected
    assert res.ranked[0]["guards_undetermined"][0]["rule"] == "test.guard.planner_undet"
    assert res.ranked[0]["guarded"] is True
    assert any(r["actions"] == ["bump"] and "guarded" in r["reason"] for r in res.rejected)


def test_planner_decimal_comparison_and_input_validation(kb, tmp_path):
    (tmp_path / "acts.json").write_text(json.dumps({"actions": [{
        "id": "same-dec", "title": "Same amount", "kind": "transaction", "years": [2024, 2024],
        "authority": ["f1040-2024"], "set": {"itemized_deductions": "32000.00"},
    }]}), encoding="utf-8")
    res = planner.plan({"tax_year": 2024, "facts": {"filing_status": "mfj", "wages": 150000,
                                                    "federal_withholding": 20000, "itemized_deductions": 32000}},
                       kb, max_actions=1, actions_dir=tmp_path)
    assert not [c for c in res.ranked if c["actions"]]
    with pytest.raises(ValueError, match="facts must be a mapping"):
        planner.plan({"tax_year": 2024, "facts": "bad"}, kb)


# ------------------------------------------------------------------ 7. documents.py
def test_documents_malformed_box_box12_none_why_xfa_and_pdftotext(tmp_path, monkeypatch):
    # WHY key for 1099-NEC box 1 and 1a both exist
    assert ("1099-NEC", "1") in documents.WHY and ("1099-NEC", "1a") in documents.WHY

    # _copy records malformed box amounts instead of dropping, and handles None in W-2 Box 12 sort
    res = documents._copy("W-2", {
        "f1": ("1. Wages, tips, other compensation.", "50 000"),
        "f2": ("2. Federal income tax withheld.", "4,000.00"),
        "f12a_amt": ("12a. Amount.", "500"),
        "f12b_code": ("12b. Code.", "D"),
        "f12b_amt": ("12b. Amount.", "3000"),
    }, "w2.pdf")
    assert res["boxes"] == {"2": Decimal("4000.00")}
    assert res["malformed"] == [("1", "50 000")]
    assert len(res["box12"]) == 2

    # facts_from surfaces malformed box amounts in not_placed
    monkeypatch.setattr(documents, "read_fields", lambda p: {"form": "W-2", **res})
    out = documents.facts_from([{"path": str(tmp_path / "w2.pdf")}])
    assert any(n["box"] == "1" and "malformed" in n["why"] for n in out["not_placed"])

    # captions() handles single-stream /XFA + html.unescape() + size cap
    class FakeStream:
        def __init__(self, data: bytes):
            self._data = data
        def get_object(self):
            return self
        def get_data(self):
            return self._data

    class FakeReader:
        def __init__(self, xfa):
            self.trailer = {"/Root": {"/AcroForm": FakeStream(b"")}}
            self._xfa = xfa
            class Acro(dict):
                def get_object(self_inner):
                    return self_inner
            self.trailer["/Root"] = {"/AcroForm": Acro({"/XFA": xfa})}

    xml = b'<xdp><template><field name="f1"><speak>1. Wages &amp; tips&#39;s</speak></field></template></xdp>'
    assert documents.captions(FakeReader(FakeStream(xml))) == {"f1": "1. Wages & tips's"}

    monkeypatch.setattr(documents, "MAX_XFA_BYTES", 10)
    with pytest.raises(documents.DocumentError, match="safety limit"):
        documents.captions(FakeReader(FakeStream(xml)))

    # document_text passes -- to pdftotext and converts TimeoutExpired to DocumentError
    pdf = tmp_path / "-leading.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    called = []
    monkeypatch.setattr(documents.shutil, "which", lambda cmd: "pdftotext")

    def fake_run(argv, **kw):
        called.append(argv)
        raise subprocess.TimeoutExpired(argv, 120)

    monkeypatch.setattr(documents.subprocess, "run", fake_run)
    with pytest.raises(documents.DocumentError, match="timed out"):
        documents.document_text(pdf)
    assert called and "--" in called[0]


# ------------------------------------------------------------------ 8. bench.py & integrations.py
def test_bench_fails_on_empty_or_missing_dir_and_forwards_case_keys(kb, tmp_path):
    with pytest.raises(ValueError, match="does not exist"):
        bench.run(tmp_path / "missing", kb, include_tax_table=False)
    with pytest.raises(ValueError, match="no benchmark cases"):
        bench.run(tmp_path, kb, include_tax_table=False)
    empty_ok = bench.run(tmp_path, kb, include_tax_table=False, allow_empty=True)
    assert empty_ok["metrics"]["cases_run"] == 0

    # run_case forwards positions and client_decisions
    c = {
        "id": "pos-fwd", "tax_year": 2025,
        "facts": {"filing_status": "single", "wages": 50000, "federal_withholding": 5000},
        "positions": [{"description": "Risky", "authority": "reasonable_basis"}],
        "expect": {"values": {"total_tax": 3875}},
    }
    res = bench.run_case(c, kb)
    assert res["ok"]


def test_integrations_csv_injection_and_irontrace_status(kb):
    # Workproduct with a synthetic trace entry carrying formula payloads
    wp_2027 = resolve({"tax_year": 2027, "facts": {"filing_status": "single", "wages": 50000}}, kb)
    lines_2027 = [json.loads(x) for x in integrations.to_irontrace(wp_2027, ts=1766600000.0).splitlines()]
    assert lines_2027[-1]["data"]["status"] == "unsupported"

    wp_ok = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000,
                                                 "federal_withholding": 5000}}, kb)
    lines_ok = [json.loads(x) for x in integrations.to_irontrace(wp_ok, ts=1766600000.0).splitlines()]
    assert lines_ok[-1]["data"]["status"] == "success"

    # Inject dangerous CSV formula prefixes into trace dict copy
    wp_ok.calculation["trace"].append({
        "rule": "=CMD|' /C calc'!A0", "version": "1", "step": "+1+1", "line": "-2+3",
        "expr": "@SUM(1+1)", "used": {}, "result": "=1+1", "authorities": [],
        "note": "\t=evil", "exception": "\r=evil2",
    })
    rows = list(csv.reader(io.StringIO(integrations.to_workpaper_csv(wp_ok))))
    last = rows[-1]
    for idx in (1, 3, 4, 5, 7, 9):
        assert last[idx].startswith("'"), (idx, last[idx])
