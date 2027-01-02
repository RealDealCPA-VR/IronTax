"""Carry one year's results into the next year's facts.

``roll_forward(case)`` resolves a return and lists what next year's return needs from it: each carryover the rules
figured (capital losses, charitable contributions, the QBI and REIT/PTP losses, net operating losses, disallowed
section 179) under the input
name next year's rule reads, each K-1's ending basis and suspended losses (basis, at risk, passive) under the keys
next year's K-1 takes, and each Schedule E Part I property with its unallowed passive loss (prior_unallowed) and
Pub. 527 Worksheet 5-1 carryovers (lines 7a and 7b). A carryover the rules could not figure is listed with what it
needs, never dropped.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from . import form4562, form6252, form8824
from .engine import Evaluation, Fact
from .knowledge import KnowledgeBase, load_knowledge
from .money import D, round_half_up, to_jsonable

CENT = Decimal("0.01")

# (this year's output, next year's input) by return.
CARRY = {
    "1040": [("short_term_loss_carryover_next_year", "schedule_d_line6"),
             ("long_term_loss_carryover_next_year", "schedule_d_line14"),
             ("charitable_ws2_carryover", "charitable_carryover"),
             ("qbi_loss_carryforward_next_year", "qbi_loss_carryforward"),
             ("reit_ptp_loss_carryforward_next_year", "reit_ptp_loss_carryforward"),
             ("nol_carryover_next_year", "nol_carryover"),
             ("nol_pre2018_carryover_next_year", "nol_carryover_pre2018"),
             ("amt_atnol_carryover_next_year", "amt_atnol_carryover"),
             ("f8582cr_unallowed_other_line4", "f8582cr_line4b_other"),
             ("f8582cr_unallowed_specified_line4", "f8582cr_line4b_specified"),
             ("f8582cr_unallowed_other_line1", "f8582cr_line1b_other"),
             ("f8582cr_unallowed_specified_line1", "f8582cr_line1b_specified"),
             ("f8582cr_unallowed_other_line2", "f8582cr_line2b_other"),
             ("f8582cr_unallowed_specified_line2", "f8582cr_line2b_specified"),
             ("f8582cr_unallowed_other_line3", "f8582cr_line3b_other"),
             ("f8582cr_unallowed_specified_line3", "f8582cr_line3b_specified"),
             ("residential_energy_carryforward_next_year", "residential_energy_carryforward"),
             ("mortgage_credit_carryforward_3yr_next_year", "mortgage_credit_carryforward_3yr"),
             ("mortgage_credit_carryforward_2yr_next_year", "mortgage_credit_carryforward_2yr"),
             ("mortgage_credit_carryforward_1yr_next_year", "mortgage_credit_carryforward_1yr"),
             ("adoption_credit_carryforward_5yr_next_year", "adoption_credit_carryforward_5yr"),
             ("adoption_credit_carryforward_4yr_next_year", "adoption_credit_carryforward_4yr"),
             ("adoption_credit_carryforward_3yr_next_year", "adoption_credit_carryforward_3yr"),
             ("adoption_credit_carryforward_2yr_next_year", "adoption_credit_carryforward_2yr"),
             ("adoption_credit_carryforward_1yr_next_year", "adoption_credit_carryforward_1yr"),
             ("mtc_carryforward_next_year", "mtc_prior_carryforward"),
             ("f8912_carryforward_next", "f8912_carryforward"),
             ("gbc_carryforward_1yr_next_year", "gbc_carryforward_1yr"),
             ("gbc_carryforward_2yr_next_year", "gbc_carryforward_2yr"),
             ("gbc_carryforward_3yr_next_year", "gbc_carryforward_3yr"),
             ("gbc_carryforward_4yr_next_year", "gbc_carryforward_4yr"),
             ("gbc_carryforward_5yr_next_year", "gbc_carryforward_5yr"),
             ("gbc_carryforward_6yr_next_year", "gbc_carryforward_6yr"),
             ("gbc_carryforward_7yr_next_year", "gbc_carryforward_7yr"),
             ("gbc_carryforward_8yr_next_year", "gbc_carryforward_8yr"),
             ("gbc_carryforward_9yr_next_year", "gbc_carryforward_9yr"),
             ("gbc_carryforward_10yr_next_year", "gbc_carryforward_10yr"),
             ("gbc_carryforward_11yr_next_year", "gbc_carryforward_11yr"),
             ("gbc_carryforward_12yr_next_year", "gbc_carryforward_12yr"),
             ("gbc_carryforward_13yr_next_year", "gbc_carryforward_13yr"),
             ("gbc_carryforward_14yr_next_year", "gbc_carryforward_14yr"),
             ("gbc_carryforward_15yr_next_year", "gbc_carryforward_15yr"),
             ("gbc_carryforward_16yr_next_year", "gbc_carryforward_16yr"),
             ("gbc_carryforward_17yr_next_year", "gbc_carryforward_17yr"),
             ("gbc_carryforward_18yr_next_year", "gbc_carryforward_18yr"),
             ("gbc_carryforward_19yr_next_year", "gbc_carryforward_19yr"),
             ("gbc_carryforward_20yr_next_year", "gbc_carryforward_20yr"),
             ("gbc_specified_carryforward_1yr_next_year", "gbc_specified_carryforward_1yr"),
             ("gbc_specified_carryforward_2yr_next_year", "gbc_specified_carryforward_2yr"),
             ("gbc_specified_carryforward_3yr_next_year", "gbc_specified_carryforward_3yr"),
             ("gbc_specified_carryforward_4yr_next_year", "gbc_specified_carryforward_4yr"),
             ("gbc_specified_carryforward_5yr_next_year", "gbc_specified_carryforward_5yr"),
             ("gbc_specified_carryforward_6yr_next_year", "gbc_specified_carryforward_6yr"),
             ("gbc_specified_carryforward_7yr_next_year", "gbc_specified_carryforward_7yr"),
             ("gbc_specified_carryforward_8yr_next_year", "gbc_specified_carryforward_8yr"),
             ("gbc_specified_carryforward_9yr_next_year", "gbc_specified_carryforward_9yr"),
             ("gbc_specified_carryforward_10yr_next_year", "gbc_specified_carryforward_10yr"),
             ("gbc_specified_carryforward_11yr_next_year", "gbc_specified_carryforward_11yr"),
             ("gbc_specified_carryforward_12yr_next_year", "gbc_specified_carryforward_12yr"),
             ("gbc_specified_carryforward_13yr_next_year", "gbc_specified_carryforward_13yr"),
             ("gbc_specified_carryforward_14yr_next_year", "gbc_specified_carryforward_14yr"),
             ("gbc_specified_carryforward_15yr_next_year", "gbc_specified_carryforward_15yr"),
             ("gbc_specified_carryforward_16yr_next_year", "gbc_specified_carryforward_16yr"),
             ("gbc_specified_carryforward_17yr_next_year", "gbc_specified_carryforward_17yr"),
             ("gbc_specified_carryforward_18yr_next_year", "gbc_specified_carryforward_18yr"),
             ("gbc_specified_carryforward_19yr_next_year", "gbc_specified_carryforward_19yr"),
             ("gbc_specified_carryforward_20yr_next_year", "gbc_specified_carryforward_20yr"),
             ("ftc_passive_carryover_1yr_next_year", "ftc_passive_carryover_1yr"),
             ("ftc_passive_carryover_2yr_next_year", "ftc_passive_carryover_2yr"),
             ("ftc_passive_carryover_3yr_next_year", "ftc_passive_carryover_3yr"),
             ("ftc_passive_carryover_4yr_next_year", "ftc_passive_carryover_4yr"),
             ("ftc_passive_carryover_5yr_next_year", "ftc_passive_carryover_5yr"),
             ("ftc_passive_carryover_6yr_next_year", "ftc_passive_carryover_6yr"),
             ("ftc_passive_carryover_7yr_next_year", "ftc_passive_carryover_7yr"),
             ("ftc_passive_carryover_8yr_next_year", "ftc_passive_carryover_8yr"),
             ("ftc_passive_carryover_9yr_next_year", "ftc_passive_carryover_9yr"),
             ("ftc_passive_carryover_10yr_next_year", "ftc_passive_carryover_10yr"),
             ("ftc_general_carryover_1yr_next_year", "ftc_general_carryover_1yr"),
             ("ftc_general_carryover_2yr_next_year", "ftc_general_carryover_2yr"),
             ("ftc_general_carryover_3yr_next_year", "ftc_general_carryover_3yr"),
             ("ftc_general_carryover_4yr_next_year", "ftc_general_carryover_4yr"),
             ("ftc_general_carryover_5yr_next_year", "ftc_general_carryover_5yr"),
             ("ftc_general_carryover_6yr_next_year", "ftc_general_carryover_6yr"),
             ("ftc_general_carryover_7yr_next_year", "ftc_general_carryover_7yr"),
             ("ftc_general_carryover_8yr_next_year", "ftc_general_carryover_8yr"),
             ("ftc_general_carryover_9yr_next_year", "ftc_general_carryover_9yr"),
             ("ftc_general_carryover_10yr_next_year", "ftc_general_carryover_10yr"),
             ("ftc_passive_carryover_next_year", "ftc_passive_carryover"),
             ("ftc_general_carryover_next_year", "ftc_general_carryover"),
             ("ftc_passive_ofl_balance_next", "ftc_passive_ofl_balance"),
             ("ftc_general_ofl_balance_next", "ftc_general_ofl_balance"),
             ("ftc_passive_sll_balance_next", "ftc_passive_sll_balance"),
             ("ftc_general_sll_balance_next", "ftc_general_sll_balance"),
             ("ftc_passive_odl_balance_next", "ftc_passive_odl_balance"),
             ("ftc_general_odl_balance_next", "ftc_general_odl_balance"),
             ("amt", "mtc_prior_amt"),
             ("form_4562_line13", "f4562_line10"),
             ("schedule_f_unallowed_next", "schedule_f_prior_unallowed")],
    "1120": [("corp_nol_pre2018_left", "corp_nol_carryover_pre2018"),
             ("corp_nol_post2017_left", "corp_nol_carryover_post2017"),
             ("corp_charitable_carryover_out", "corp_charitable_carryover")],
    "1041": [], "1065": [], "1120S": [],
}
REVIEW = {
    "1040": ["A charitable contribution carryover is carried as one total: IronTax does not track the year each amount "
             "arose or its percentage-limit category, so check each amount's carryover period (Pub. 526). Next year "
             "the Schedule A charitable guard reports the carryover where the percentage limits apply.",
             "The alternative tax NOL (ATNOL) is carried as one total, like the NOL: an ATNOL from a loss the 90% "
             "limit does not apply to is reported next year by name.",
             "General business credit carryforwards (Form 3800) are carried by year, specified credits apart, but "
             "not by credit: list each credit on next year's Form 3800 Part IV. Passive activity credits not "
             "allowed stay suspended on Form 8582-CR and are not carried here (TODO 13.21).",
             "Form 8801 next year also needs this year's Form 6251 lines 1b and 2e, the exclusion items (lines 2a-2d, "
             "2g, 2h), line 10, and the tax worksheet lines for Part III: they are asked for, not carried."],
    "1120": ["NOLs from tax years before 2018 are carried as one total: check each year's carryover period.",
             "A charitable contribution carryover is carried as one total: check each year's carryover period."],
    "1041": ["Form 1041 carryovers are not carried: a loss year's NOL is figured (fid_nol_generated, Form 172 Part I), "
             "but next year's NOL deduction is stated as fid_nol_deduction, and capital loss carryovers are not "
             "figured (TODO 13.20)."],
    "1065": ["A partnership's carryovers belong to its partners: run `irontax simulate` and roll each owner's return "
             "forward."],
    "1120S": ["An S corporation's carryovers belong to its shareholders: run `irontax simulate` and roll each "
              "owner's return forward."],
}


def _carry_names(return_type: str) -> list[str]:
    if return_type == "1120":
        return ["corp_nol_carryover_pre2018", "corp_nol_pre2018_used", "corp_nol_carryover_post2017",
                "corp_nol_post2017_used", "corp_nol_generated", "corp_charitable_carryover_out"]
    return [out for out, _ in CARRY.get(return_type, [])]


def _corporate(values: dict) -> dict:
    """Form 1120: split the NOL carried on into pre-2018 (used first) and post-2017 (plus this year's NOL)."""
    out = {}
    if all(n in values for n in ("corp_nol_carryover_pre2018", "corp_nol_pre2018_used")):
        out["corp_nol_pre2018_left"] = values["corp_nol_carryover_pre2018"] - values["corp_nol_pre2018_used"]
    if all(n in values for n in ("corp_nol_carryover_post2017", "corp_nol_post2017_used", "corp_nol_generated")):
        out["corp_nol_post2017_left"] = (values["corp_nol_carryover_post2017"] - values["corp_nol_post2017_used"]
                                         + values["corp_nol_generated"])
    if "corp_charitable_carryover_out" in values:
        out["corp_charitable_carryover_out"] = values["corp_charitable_carryover_out"]
    return out


def _k1s(summary: dict) -> tuple[list[dict], list[dict]]:
    """Next year's K-1 carry keys from this year's K-1 carryforward summary (WorkProduct.schedule_k1)."""
    passive: dict[str, dict] = {}
    for act in (summary.get("form_8582") or {}).get("activities", []):
        if act["unallowed"]:
            cls = passive.setdefault(act["partnership"], {})
            cls[act["class"]] = cls.get(act["class"], Decimal(0)) + act["unallowed"]
    names = [r["partnership"] for r in summary.get("partnerships", [])] + \
            [r["corporation"] for r in summary.get("s_corporations", [])]
    if passive and len(set(names)) != len(names):
        raise ValueError("two K-1s share a name, so the passive losses carried forward cannot be matched to them: "
                         "give each partnership or corporation its own name")
    partnerships = []
    for r in summary.get("partnerships", []):
        k1 = {"partnership": r["partnership"], **({"form": r["form"]} if r.get("form") else {}),
              "beginning_basis": r["ending_basis"]}
        if r["suspended_by_basis"]:
            k1["prior_suspended"] = dict(r["suspended_by_basis"])
            if r.get("prior_suspended_qbi"):   # the QBI Loss Tracking Worksheet rows still suspended
                k1["prior_suspended_qbi"] = r["prior_suspended_qbi"]
        if r.get("at_risk_carryforward"):
            k1["prior_at_risk"] = r["at_risk_carryforward"]
            if r.get("prior_at_risk_qbi"):
                k1["prior_at_risk_qbi"] = r["prior_at_risk_qbi"]
        if r["partnership"] in passive:
            k1["prior_passive"] = passive[r["partnership"]]
            if r.get("qbi_tracking_next"):   # the QBI Loss Tracking Worksheet rows still suspended
                k1["prior_passive_qbi"] = r["qbi_tracking_next"]
        partnerships.append(k1)
    s_corps = []
    for r in summary.get("s_corporations", []):
        k1 = {"corporation": r["corporation"], "beginning_stock_basis": r["ending_stock_basis"]}
        loans = r.get("ending_loans")
        if loans:   # an open account over 25,000 at year end is a formal note next year (Form 7203 instructions)
            k1["loan"] = loans[0] if len(loans) == 1 else loans
        elif r.get("ending_loan_balance"):
            k1["loan"] = {"balance_begin": r["ending_loan_balance"], "debt_basis_begin": r["ending_debt_basis"]}
        if r["suspended_by_basis"]:
            k1["prior_suspended"] = dict(r["suspended_by_basis"])
            if r.get("prior_suspended_qbi"):
                k1["prior_suspended_qbi"] = r["prior_suspended_qbi"]
        if r.get("at_risk_carryforward"):
            k1["prior_at_risk"] = r["at_risk_carryforward"]
            if r.get("prior_at_risk_qbi"):
                k1["prior_at_risk_qbi"] = r["prior_at_risk_qbi"]
        if r["corporation"] in passive:
            k1["prior_passive"] = passive[r["corporation"]]
            if r.get("qbi_tracking_next"):
                k1["prior_passive_qbi"] = r["qbi_tracking_next"]
        s_corps.append(k1)
    return partnerships, s_corps


# The keys of a rental property that describe it rather than one year's amounts.
RENTAL_KEEP = ("description", "type", "active_participation", "all_at_risk", "trade_or_business",
               "less_than_30_percent_depreciable", "net_investment_income", "real_estate_professional",
               "average_stay_7_days_or_less", "significant_personal_services", "material_participation")


def _rentals(properties: list, schedule_e: dict) -> tuple[list[dict], list[dict]]:
    """Next year's rentals (Schedule E Part I) with their carry keys, and what could not be figured: each property
    keeps its descriptive keys; its unallowed loss (Form 8582) becomes prior_unallowed, its Worksheet 5-1 lines 7a
    and 7b the operating and depreciation carryovers, and the loss Form 6198 did not allow prior_at_risk. Next year's rents, expenses and days are left to fill in."""
    descs = [str(p.get("description", f"Property {chr(64 + n)}")) for n, p in enumerate(properties, 1)]
    if len(set(descs)) != len(descs):
        raise ValueError("two rental properties share a description, so their carryforwards cannot be matched: "
                         "give each property its own description")
    rows = {r["description"]: r for r in schedule_e.get("rows", [])}
    out, not_figured = [], []
    for name, p in zip(descs, properties):
        nxt = {k: p[k] for k in RENTAL_KEEP if k in p}
        nxt.setdefault("description", name)
        row = rows.get(name)
        if row is not None and row["type"] != 6 and not row.get("nonpassive") and "unallowed" not in row:
            not_figured.append({"carryover": f"rental {name}: unallowed passive loss", "into": "prior_unallowed",
                                "rental": name, "needs": ["Form 8582"]})
        elif row is not None and row.get("unallowed"):
            nxt["prior_unallowed"] = row["unallowed"]
            if row.get("qbi_loss_tracking_next"):   # the QBI Loss Tracking Worksheet rows still suspended
                nxt["prior_unallowed_qbi"] = row["qbi_loss_tracking_next"]
        ws = (row or {}).get("worksheet_5_1") or {}
        if ws.get("line7a"):
            nxt["prior_operating_carryover"] = ws["line7a"]
        if ws.get("line7b"):
            nxt["prior_depreciation_carryover"] = ws["line7b"]
        if (row or {}).get("at_risk_carryforward"):   # Form 6198: the loss not allowed, into next year's line 1
            nxt["prior_at_risk"] = row["at_risk_carryforward"]
        out.append(nxt)
    return out, not_figured


def _carry_rule_active(prod, into: str, facts: dict[str, Fact], case: dict) -> bool:
    """True when a carryforward rule that does not cover this tax year has relevant inputs in the case."""
    if into in facts:
        return True
    if prod is not None and (set(prod.inputs) & set(facts)):
        return True
    if prod is not None and prod.id == "fed.ind.form_4562" and case.get("assets"):
        return True
    if prod is not None and prod.id == "fed.ind.pub526_worksheet2":
        if any(k.startswith(("gifts_", "charity_")) for k in facts):
            return True
    return False


def roll_forward(case: dict, kb: KnowledgeBase | None = None) -> dict[str, Any]:
    """Resolve ``case`` and return {"work_product", "next_year": {tax_year, return, facts, partnership_k1s,
    s_corporation_k1s}, "carried": [...], "not_figured": [...], "review": [...]}."""
    from .pipeline import _skip_guards, resolve

    kb = kb or load_knowledge()
    wp = resolve(case, kb)
    return_type = str(case.get("return", "1040"))
    year = int(case["tax_year"])
    facts = dict(wp.facts_raw) if getattr(wp, "facts_raw", None) else {
        k: Fact.of(v) for k, v in wp.facts["provided"].items()
    }
    names = _carry_names(return_type)
    eval_names = [n for n in names if (n in kb.registry.inputs
                                       or (n in kb.registry.producers and kb.registry.producers[n].covers(year)))]
    if eval_names:
        cf_ev = Evaluation(kb.registry, year, facts, trace=False)
        src_ev = getattr(wp, "_eval", None)
        if src_ev is not None and not wp.facts.get("model_proposed") and src_ev.tax_year == year:
            cf_ev._values = dict(src_ev._values)
            cf_ev._failed = dict(src_ev._failed)
            cf_ev._steps = dict(src_ev._steps)
            cf_ev._step_failed = dict(src_ev._step_failed)
            cf_ev._applies = dict(src_ev._applies)
        result = cf_ev.run(eval_names, guards=False, skip_guards=_skip_guards(return_type))
    else:
        result = None
    values = {n: round_half_up(D(v), 2) for n, v in (result.values if result else {}).items() if n in eval_names}
    if return_type == "1120":
        values = _corporate(values)
    next_facts, carried, not_figured = {}, [], []
    corp_sources = {
        "corp_nol_pre2018_left": ("corp_nol_carryover_pre2018", "corp_nol_pre2018_used"),
        "corp_nol_post2017_left": ("corp_nol_carryover_post2017", "corp_nol_post2017_used", "corp_nol_generated"),
    }
    for out, into in CARRY.get(return_type, []):
        if out not in values:
            srcs = corp_sources.get(out, (out,)) if return_type == "1120" else (out,)
            uncovered = [kb.registry.producers[s] for s in srcs
                         if s in kb.registry.producers and not kb.registry.producers[s].covers(year)]
            if uncovered:
                if not any(_carry_rule_active(p, into, facts, case) for p in uncovered):
                    continue
                p = uncovered[0]
                reason = f"rule {p.id} is written for tax years {p.years[0]}-{p.years[1]}, not {year}; IronTax does not extrapolate"
                not_figured.append({"carryover": out, "into": into, "needs": [], "reason": reason})
                continue
            needs = sorted({m for s in srcs for m in (result.unresolved.get(s, []) if result else [])})
            reasons = [result.abstained[s] for s in srcs if result and s in result.abstained]
            reason = "; ".join(reasons) if reasons else None
            not_figured.append({"carryover": out, "into": into, "needs": needs,
                                **({"reason": str(reason)} if reason else {})})
            continue
        if values[out]:
            next_facts[into] = values[out]
            carried.append({"from": out, "into": into, "value": values[out]})
    partnerships, s_corps = _k1s(wp.schedule_k1 or {})
    rentals, missing = _rentals(case.get("rentals") or [], wp.schedule_e or {})
    not_figured += missing
    assets, finished = [], []
    if case.get("assets"):
        status = facts["filing_status"].value if "filing_status" in facts else None
        prepared = form4562.prepare(case["assets"], year, kb.registry, filing_status=status,
                                    elect_40_percent=bool((case.get("depreciation") or {}).get("elect_40_percent")))
        assets, done = form4562.next_year(case["assets"], prepared, year, kb.registry)
        finished += [{"kind": "asset", **d} for d in done]
    installments = []
    sales_6252 = list(case.get("installment_sales") or [])
    if case.get("like_kind_exchanges"):   # an exchange with an installment note continues on Form 6252
        sales_6252 += form8824.prepare(case["like_kind_exchanges"], year)["installment_sales"]
    if sales_6252:
        installments, done = form6252.next_year(sales_6252, form6252.prepare(sales_6252, year))
        finished += [{"kind": "installment sale", **d} for d in done]
    next_year = {"tax_year": year + 1, **({"return": return_type} if return_type != "1040" else {}), "facts": next_facts,
                 **({"partnership_k1s": partnerships} if partnerships else {}),
                 **({"s_corporation_k1s": s_corps} if s_corps else {}),
                 **({"rentals": rentals} if rentals else {}),
                 **({"assets": assets} if assets else {}),
                 **({"installment_sales": installments} if installments else {})}
    review = list(REVIEW.get(return_type, []))
    if installments:
        review.append("Each installment sale carried forward needs next year's payments (principal received).")
    if "nol_carryover_pre2018" in next_facts:
        review.append("NOLs from tax years before 2018 are carried as one total: state next year's "
                      "nol_carryover_pre2018_expiring (the part from the tax year 20 years earlier, in its last year).")
    if rentals:
        review.append("Each rental property carried forward needs next year's rents, expenses and days (and "
                      "itemizes_deductions when Pub. 527 Worksheet 5-1 applies).")
    return {"work_product": wp, "next_year": next_year, "carried": carried, "not_figured": not_figured,
            "finished": finished, "review": review}


def to_dict(result: dict) -> dict:
    return to_jsonable({k: v for k, v in result.items() if k != "work_product"})


def render_markdown(result: dict) -> str:
    ny = result["next_year"]
    lines = [f"# Carried to {ny['tax_year']}", "", "| From this year | Into next year | Amount |", "|---|---|---|"]
    lines += [f"| {c['from']} | {c['into']} | {c['value']} |" for c in result["carried"]] or ["| (nothing) | | |"]
    for key, label in (("partnership_k1s", "Partnership K-1 carry keys"), ("s_corporation_k1s", "S corporation K-1 carry keys")):
        for k1 in ny.get(key, []):
            name = k1.get("partnership") or k1.get("corporation")
            rest = ", ".join(f"{k} {v}" for k, v in to_jsonable(k1).items() if k not in ("partnership", "corporation"))
            lines.append(f"\n**{label}, {name}:** {rest}")
    for r in ny.get("rentals", []):
        rest = ", ".join(f"{k} {v}" for k, v in to_jsonable(r).items() if k not in ("description", "type"))
        lines.append(f"\n**Rental property, {r['description']}:** type {r.get('type')}" + (f", {rest}" if rest else ""))
    for key, label in (("assets", "Assets depreciated next year"), ("installment_sales", "Installment sales still due")):
        for item in ny.get(key, []):
            lines.append(f"\n**{label}:** {item.get('description', '')}"
                         + (f" (prior payments {item['prior_payments']})" if "prior_payments" in item else ""))
    if result.get("finished"):
        lines += ["", "## Finished this year", ""]
        lines += [f"- {f['kind']} {f['description']}: {f['reason']}" for f in result["finished"]]
    if result["not_figured"]:
        lines += ["", "## Not figured", ""]
        lines += [f"- {n['carryover']} (into {n['into']})" + (f": needs {', '.join(n['needs'])}" if n["needs"] else "")
                  + (f": {n['reason']}" if n.get("reason") else "") for n in result["not_figured"]]
    if result["review"]:
        lines += ["", "## Review", ""] + [f"- {r}" for r in result["review"]]
    return "\n".join(lines) + "\n"
