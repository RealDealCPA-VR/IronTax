"""Payroll returns from each employee's pay.

An employer case gives each employee's pay by quarter. IronTax applies the year's limits per employee, in order
through the year (fed.f941.employee_quarter: the social security wage base, the $200,000 Additional Medicare Tax
withholding threshold and the $7,000 FUTA wage base), then figures:

* the four quarterly Forms 941 (or one Form 944 with "employer_return": "944");
* Form 940, with the Schedule A (Form 940) credit reduction for wages in a credit reduction state and the quarterly
  FUTA liability (lines 16a-16d);
* each employee's Form W-2 boxes 1-7 and the Form W-3 totals; and
* the reconciliation of Form W-3 with the year's Forms 941 or Form 944, against the W-3 as filed ("w3") if given.

    {"tax_year": 2025, "employer_return": "941", "state": "TX",
     "employees": [{"name": "Ann", "state": "CA",
                    "quarters": [{"wages": 30000, "tips": 0, "withholding": 4000}, {...}, {...}, {...}]}],
     "quarter_facts": [{"f941_line13": 9000}, {...}, {...}, {...}],   # other Form 941 lines, by quarter
     "annual_facts": {...},                                           # other Form 944 lines
     "futa_facts": {"f940_line13": 42},                               # other Form 940 lines
     "w3": {"box2": ..., "box3": ..., "box4": ..., "box5": ..., "box6": ..., "box7": ...}}

A quarter's keys: wages (subject to social security and Medicare tax, before payroll deductions, not including tips),
tips, withholding (federal income tax withheld), box1_wages (wages, tips and other compensation for income tax;
default wages + tips), futa_exempt (the part of wages and tips exempt from FUTA tax), fica_exempt (the part of the
wages exempt from social security and Medicare tax under Pub. 15, section 15: left out of Form 941 lines 5a-5d and
W-2 boxes 3-6, still on line 2; Form 941 line 4, or Form 944 line 3, is checked when none of a return's wages, tips
and other compensation are subject to those taxes) and ss_withheld /
medicare_withheld (employee tax actually withheld; default the tax at the statutory rates). Line 7 of Form 941 (the
fractions-of-cents part of Form 944 line 6) is what was withheld less the employee share figured on lines 5a-5d.

An employee's "predecessor_wages" are wages a predecessor paid them earlier in the year, before you acquired the
business, when you are a successor employer and the predecessor was required to file Form 940 (not counting payments
exempt from FUTA tax). They go on your Form 940 line 3 and count toward the $7,000 FUTA wage base, so the line 5
excess includes them (Instructions for Form 940, line 5, Example for Successor Employers). An employee's
"predecessor_medicare_wages" are the Medicare wages and tips the predecessor paid them (its Form W-2 box 5): they count
toward the social security wage base and the $200,000 Additional Medicare Tax withholding threshold (Pub. 15,
section 9, Successor employer). Without them, an employee whose predecessor and own wages together could pass either
is refused.

A quarter may also be a list of the quarter's payments in order, each with its own "state" when the employee worked
in more than one state (the $7,000 is used up in order); a payment's "suta_excluded" is the part of its FUTA taxable
wages excluded from that state's unemployment tax. Schedule A (Form 940) takes the FUTA taxable wages paid in each
credit reduction state less those excluded (Instructions for Schedule A, Example 2 and Step 2).

An employee who is the employer's family member (Pub. 15, section 3, Family Employees) gives "family":
child_under_18, child_18_to_20 (a child of the employer), spouse or parent (the employer's), and "family_business":
true when the employer is that family member's own sole proprietorship (for a child, also a partnership in which each
partner is a parent of the child). A corporation, another partnership or an estate is not: then all taxes apply
(Covered services of a child or spouse). With family_business true, a child under 18 is exempt from social security,
Medicare and FUTA tax, and a child of 18 to 20, a spouse or a parent from FUTA tax only. Their pay stays in Form 941
line 2 and W-2 box 1. Exempt payments go on Form 940 line 4, and exempt wages are left out of lines 5a-5d and W-2
boxes 3-7. A child also gives "turned_18_or_21_in_year"; a birthday in the year that changes the exemption is
refused.

An employer in American Samoa, Guam or the Northern Mariana Islands (the case's or an employee's or payment's
"state" AS, GU or MP) gives "american_employer" (IRC 3306(j)(3): a U.S. resident individual, a partnership two-thirds
of whose partners are U.S. residents, a trust whose trustees all are, or a corporation organized under federal or
State law; for FUTA tax "State" and "United States" include only the States, the District of Columbia, Puerto Rico and
the U.S. Virgin Islands) and, for an American employer, each employee's "us_citizen". When every payment is for
service there and none is by a U.S. citizen for an American employer, none of it is FUTA employment (IRC 3306(c)):
there is no Form 940. Otherwise guard fed.f940.guard.territory reports the Form 940: the Instructions for Form 940
don't say how such payments are reported.

A household employer ("household": true) gets Schedule H instead (fed.ind.schedule_h_employee), with "case" the
employer's Form 1040 case to resolve with it. A household employee who is family gives "family": spouse,
child_under_21, parent or under_18 (Instructions for Schedule H, line A; Schedule H line C and line 15). Their cash
wages are left out of social security and Medicare wages, except a parent with "parent_exception": true (both
conditions of the Exception for parents) and an employee under 18 with "under_18_exception": true (not a student,
and household work is the principal occupation). A spouse's, child's under 21 or parent's wages are also left out of
the line C quarters and the FUTA wages; an employee under 18 counts for FUTA.
"""
from __future__ import annotations

import copy
from decimal import Decimal
from typing import Any

from .engine import Evaluation, Fact
from .knowledge import KnowledgeBase, load_knowledge
from .money import D, round_half_up, to_jsonable

TODO = "TODO 13.28"
NO_FORM_940 = {"AS", "GU", "MP"}   # American Samoa, Guam, Northern Mariana Islands: guard fed.f940.guard.territory
NOT_FUTA_EMPLOYMENT = (
    "No Form 940: every payment is for service in American Samoa, Guam or the Northern Mariana Islands, which are "
    "outside the United States as IRC 3306(j)(2) defines it for FUTA tax, and none is by a citizen of the United "
    "States as an employee of an American employer (IRC 3306(c)(B) and (j)(3)), so none of it is employment for FUTA "
    "tax. This assumes none of the service is on or in connection with an American vessel or American aircraft "
    "(IRC 3306(c)(A)(ii)).")
QUARTER_KEYS = {"wages", "tips", "withholding", "box1_wages", "futa_exempt", "fica_exempt", "ss_withheld",
                "medicare_withheld", "state", "suta_excluded"}
HOUSEHOLD_KEYS = {"wages", "withholding"}
EMPLOYEE_KEYS = {"name", "state", "quarters", "family", "parent_exception", "under_18_exception", "family_business",
                 "turned_18_or_21_in_year", "predecessor_wages", "predecessor_medicare_wages", "us_citizen"}
CASE_KEYS = {"id", "tax_year", "employer_return", "state", "employees", "quarter_facts", "annual_facts",
             "futa_facts", "w3", "household", "american_employer"}
HOUSEHOLD_CASE_KEYS = {"id", "tax_year", "household", "employees", "prior_year_quarter_1000", "case",
                       "schedule_h_facts"}
W3_BOXES = ("box1", "box2", "box3", "box4", "box5", "box6", "box7")
FIGURED_941 = {"f941_line2", "f941_line3", "f941_line5a", "f941_line5b", "f941_line5c", "f941_line5d", "f941_line7"}
FIGURED_944 = {"f944_line1", "f944_line2", "f944_line4a", "f944_line4b", "f944_line4c", "f944_line4d", "f944_line6"}
FIGURED_940 = {"f940_line3", "f940_line4", "f940_line5", "f940_line11", "f940_line16a", "f940_line16b", "f940_line16c"}
ZERO = Decimal(0)


def _d(value: Any, what: str) -> Decimal:
    try:
        return D(value)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what} must be a finite number, not {value!r}") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what} must be a number, not {value!r}") from None


def _calc(kb: KnowledgeBase, year: int, facts: dict, targets: list[str], what: str) -> dict:
    res = Evaluation(kb.registry, year, {k: Fact.of(v) for k, v in facts.items()}).run(targets, guards=False)
    if res.unresolved or res.abstained:
        detail = ("; ".join(map(str, res.abstained.values())) if res.abstained
                  else f"missing {', '.join(sorted(res.missing))}")
        raise ValueError(f"{what}: could not figure {', '.join(sorted(res.unresolved) + sorted(res.abstained))} "
                         f"({detail})")
    return res.values


def _employees(case: dict, keys: set[str]) -> list[dict]:
    employees = case.get("employees")
    if not isinstance(employees, list) or not employees:
        raise ValueError("a payroll case needs employees: [{name, quarters: [q1, q2, q3, q4]}]")
    names = set()
    for i, e in enumerate(employees):
        if not isinstance(e, dict) or not e.get("name") or e["name"] in names:
            raise ValueError(f"employee {i} needs a name of its own")
        names.add(e["name"])
        extra = set(e) - EMPLOYEE_KEYS
        if extra:
            raise ValueError(f"employee {e['name']}: unknown keys {sorted(extra)}; valid keys: {sorted(EMPLOYEE_KEYS)}")
        if "us_citizen" in e and not isinstance(e["us_citizen"], bool):
            raise ValueError(f"employee {e['name']}: us_citizen is true or false")
        quarters = e.get("quarters")
        if not isinstance(quarters, list) or not 1 <= len(quarters) <= 4:
            raise ValueError(f"employee {e['name']}: quarters is a list of up to four quarters, January-March first")
        split = "state" in keys   # an employer's quarter may be a list of payments, each in its own state
        for q, row in enumerate(quarters, 1):
            if split and isinstance(row, list) and row:
                rows = row
            elif isinstance(row, dict):
                rows = [row]
            else:
                raise ValueError(f"employee {e['name']} quarter {q}: give a quarter as an object (use {{}} for none)"
                                 + (" or a list of the quarter's payments in order" if split else ""))
            for sub in rows:
                if not isinstance(sub, dict):
                    raise ValueError(f"employee {e['name']} quarter {q}: each payment is an object")
                unknown = set(sub) - keys
                if unknown:
                    raise ValueError(f"employee {e['name']} quarter {q}: unknown keys {sorted(unknown)} "
                                     f"(a quarter takes {', '.join(sorted(keys))})")
                for k, v in sub.items():
                    if k == "state":
                        if not isinstance(v, str) or not v:
                            raise ValueError(f"employee {e['name']} quarter {q}: state is a two-letter abbreviation")
                    elif _d(v, f"employee {e['name']} quarter {q} {k}") < 0:
                        raise ValueError(f"employee {e['name']} quarter {q}: {k} cannot be negative")
    return employees


def _payments(e: dict, q: int) -> list[dict]:
    """An employer's quarter as its payments in order (a quarter given as one object is one payment)."""
    row = _quarter(e, q)
    return row if isinstance(row, list) else [row]


def _quarter(e: dict, q: int) -> dict:
    rows = e["quarters"]
    return rows[q - 1] if q <= len(rows) else {}


def figure(case: dict, kb: KnowledgeBase | None = None) -> dict:
    """Figure the employer's payroll returns: see the module docstring. Returns a result for to_dict/render."""
    from .pipeline import resolve   # the pipeline is imported lazily, as in irontax.flowthrough

    kb = kb or load_knowledge()
    if not isinstance(case, dict) or "tax_year" not in case or isinstance(case["tax_year"], bool) \
            or not isinstance(case["tax_year"], int):
        raise ValueError("payroll case needs an integer tax_year")
    year = case["tax_year"]
    household = case.get("household", False)
    if not isinstance(household, bool):
        raise ValueError("household must be true or false")
    if household:
        return _household(case, kb, year)
    form = str(case.get("employer_return", "941"))
    if form not in ("941", "944"):
        raise ValueError('employer_return is "941" (quarterly) or "944" (annual)')
    unknown = set(case) - CASE_KEYS
    if unknown:
        raise ValueError(f"unknown payroll case keys {sorted(unknown)}; valid keys: {sorted(CASE_KEYS)}")
    employees = _employees(case, QUARTER_KEYS)
    if "american_employer" in case and not isinstance(case["american_employer"], bool):
        raise ValueError("american_employer is true or false (IRC 3306(j)(3))")
    exemptions = {e["name"]: _business_family(e) for e in employees}
    quarter_facts = case.get("quarter_facts") or [{}, {}, {}, {}]
    if form == "944" and case.get("quarter_facts"):
        raise ValueError("quarter_facts are Form 941 lines; a Form 944 filer gives annual_facts")
    if not isinstance(quarter_facts, list) or len(quarter_facts) != 4:
        raise ValueError("quarter_facts is a list of four objects, one per quarter")
    figured = FIGURED_941 if form == "941" else FIGURED_944
    for stated in [*quarter_facts, case.get("annual_facts") or {}]:
        clash = figured & set(stated)
        if clash:
            raise ValueError(f"{sorted(clash)} are figured from the employees' pay; leave them out (to state the "
                             "lines yourself, resolve the return with `irontax resolve`)")
    clash = FIGURED_940 & set(case.get("futa_facts") or {})
    if clash:
        raise ValueError(f"{sorted(clash)} are figured from the employees' pay; leave them out of futa_facts")
    limits = kb.registry.rules["fed.f941.employee_quarter"].params
    ss_base = limits["ss_wage_base"].by_year.get(year)
    addl_threshold = limits["additional_medicare_threshold"].by_year.get(year)
    if ss_base is None or addl_threshold is None:
        raise ValueError(f"payroll returns are not supported for {year}")
    employer_state = case.get("state")
    reductions = kb.registry.rules["fed.f940.schedule_a"].params["credit_reduction_rates"].by_year.get(year)
    if reductions is None:
        raise ValueError(f"no Schedule A (Form 940) credit reduction rates for {year}")

    quarters = [dict.fromkeys(("line2", "line3", "line5a", "line5b", "line5c", "line5d", "withheld", "futa", "subject"),
                              ZERO)
                for _ in range(4)]
    w2s, futa_by_state = [], {}
    line3_940 = line4_940 = ZERO
    for e in employees:
        state = e.get("state") or employer_state
        prior = _d(e.get("predecessor_wages", 0), f"employee {e['name']} predecessor_wages")
        if prior < 0:
            raise ValueError(f"employee {e['name']}: predecessor_wages cannot be negative")
        prior_medicare = _d(e.get("predecessor_medicare_wages", 0), f"employee {e['name']} predecessor_medicare_wages")
        if prior_medicare < 0:
            raise ValueError(f"employee {e['name']}: predecessor_medicare_wages cannot be negative")
        # Pub. 15 section 9: the predecessor's wages count toward the social security wage base and the threshold.
        ytd = {"ss": prior_medicare, "medicare": prior_medicare, "futa": prior}
        line3_940 += prior
        w2 = dict.fromkeys(W3_BOXES, ZERO)
        futa_wages = ZERO
        ss_exempt, futa_exempt = exemptions[e["name"]]
        for q in range(1, 5):
            for row in _payments(e, q):
                wages, tips = _d(row.get("wages", 0), "wages"), _d(row.get("tips", 0), "tips")
                exempt = _d(row.get("futa_exempt", 0), "futa_exempt")
                if exempt > wages + tips:
                    raise ValueError(f"employee {e['name']} quarter {q}: futa_exempt is more than the wages and tips")
                if futa_exempt:   # Pub. 15 section 3: the family member's pay is exempt from FUTA tax
                    if "futa_exempt" in row:
                        raise ValueError(f"employee {e['name']} quarter {q}: futa_exempt is figured for a family "
                                         "employee (all of the pay is exempt from FUTA tax); leave it out")
                    exempt = wages + tips
                fica = _d(row.get("fica_exempt", 0), "fica_exempt")
                if fica > wages:
                    raise ValueError(f"employee {e['name']} quarter {q}: fica_exempt is more than the wages")
                if ss_exempt and "fica_exempt" in row:
                    raise ValueError(f"employee {e['name']} quarter {q}: fica_exempt is figured for a child under 18 "
                                     "in a parent's business (none of the pay is taxed); leave it out")
                # A child under 18 is also exempt from social security and Medicare tax: none of the pay is taxed.
                # Pub. 15 section 15: the exempt part of the wages is left out of social security and Medicare wages.
                taxed_wages, taxed_tips = (ZERO, ZERO) if ss_exempt else (wages - fica, tips)
                v = _calc(kb, year, {"emp_wages": taxed_wages, "emp_tips": taxed_tips, "emp_ss_ytd": ytd["ss"],
                                     "emp_medicare_ytd": ytd["medicare"], "emp_futa_ytd": ytd["futa"],
                                     "emp_futa_exempt": ZERO if ss_exempt else exempt},
                          ["emp_ss_wages", "emp_ss_tips", "emp_medicare_wages", "emp_addl_medicare_wages",
                           "emp_futa_wages", "emp_ss_tax", "emp_medicare_tax"], f"employee {e['name']} quarter {q}")
                if fica and not ss_exempt:
                    # Pub. 15 section 15: FICA-exempt wages stay in wages + tips for FUTA unless also in futa_exempt.
                    v.update(_calc(kb, year, {"emp_wages": wages, "emp_tips": tips, "emp_ss_ytd": ytd["ss"],
                                              "emp_medicare_ytd": ytd["medicare"], "emp_futa_ytd": ytd["futa"],
                                              "emp_futa_exempt": exempt},
                                   ["emp_futa_wages"], f"employee {e['name']} quarter {q}"))
                ytd["ss"] += v["emp_ss_wages"] + v["emp_ss_tips"]
                ytd["medicare"] += v["emp_medicare_wages"]
                ytd["futa"] += v["emp_futa_wages"]
                ss_withheld = _d(row["ss_withheld"], "ss_withheld") if "ss_withheld" in row else v["emp_ss_tax"]
                med_withheld = (_d(row["medicare_withheld"], "medicare_withheld") if "medicare_withheld" in row
                                else v["emp_medicare_tax"])
                box1 = _d(row["box1_wages"], "box1_wages") if "box1_wages" in row else wages + tips
                withholding = _d(row.get("withholding", 0), "withholding")
                t = quarters[q - 1]
                t["line2"] += box1
                t["subject"] += taxed_wages + taxed_tips
                t["line3"] += withholding
                t["line5a"] += v["emp_ss_wages"]
                t["line5b"] += v["emp_ss_tips"]
                t["line5c"] += v["emp_medicare_wages"]
                t["line5d"] += v["emp_addl_medicare_wages"]
                t["withheld"] += ss_withheld + med_withheld
                t["futa"] += v["emp_futa_wages"]
                w2["box1"] += box1
                w2["box2"] += withholding
                w2["box3"] += v["emp_ss_wages"]
                w2["box4"] += ss_withheld
                w2["box5"] += v["emp_medicare_wages"]
                w2["box6"] += med_withheld
                w2["box7"] += v["emp_ss_tips"]
                futa_wages += v["emp_futa_wages"]
                line3_940 += wages + tips
                line4_940 += exempt
                paid_in = row.get("state") or state
                excluded = _d(row.get("suta_excluded", 0), "suta_excluded")
                if excluded > v["emp_futa_wages"]:
                    raise ValueError(f"employee {e['name']} quarter {q}: suta_excluded is more than the payment's FUTA "
                                       f"taxable wages ({v['emp_futa_wages']})")
                # Schedule A (Form 940): FUTA taxable wages paid in the state, less those excluded from its unemployment tax
                if paid_in in reductions and v["emp_futa_wages"] - excluded:
                    futa_by_state[paid_in] = futa_by_state.get(paid_in, ZERO) + v["emp_futa_wages"] - excluded
        if prior and "predecessor_medicare_wages" not in e and prior + w2["box5"] > min(ss_base, addl_threshold):
            raise ValueError(f"employee {e['name']}: with the predecessor's wages the year's pay may pass the social "
                             "security wage base or the Additional Medicare Tax withholding threshold; give "
                             "predecessor_medicare_wages (the predecessor's Form W-2 box 5) to count them (Pub. 15, "
                             "section 9)")
        w2s.append({"name": e["name"], **w2})

    # ── Forms 941 (or Form 944)
    returns: list[dict] = []
    if form == "941":
        for q, t in enumerate(quarters, 1):
            facts = dict(quarter_facts[q - 1])
            facts.update(f941_line2=t["line2"], f941_line3=t["line3"], f941_line5a=t["line5a"],
                         f941_line5b=t["line5b"], f941_line5c=t["line5c"], f941_line5d=t["line5d"])
            share = _calc(kb, year, facts, ["f941_employee_share"], f"Form 941 quarter {q}")["f941_employee_share"]
            line8 = _d(facts.get("f941_line8", 0), "f941_line8")
            line9 = _d(facts.get("f941_line9", 0), "f941_line9")
            facts["f941_line7"] = round_half_up(t["withheld"] - share - line8 - line9, 2)
            returns.append({"form": f"Form 941, quarter {q}", "case": {"tax_year": year, "return": "941",
                                                                        "id": f"{case.get('id', 'payroll')}:941-Q{q}",
                                                                        "facts": facts},
                            "employee_share": share, "adjustments": facts["f941_line7"] + line8 + line9,
                            "no_wages_subject": t["line2"] > 0 and t["subject"] == 0})
    else:
        facts = dict(case.get("annual_facts") or {})
        tot = {k: sum((t[k] for t in quarters), ZERO) for k in quarters[0]}
        facts.update(f944_line1=tot["line2"], f944_line2=tot["line3"], f944_line4a=tot["line5a"],
                     f944_line4b=tot["line5b"], f944_line4c=tot["line5c"], f944_line4d=tot["line5d"])
        share = _calc(kb, year, facts, ["f944_employee_share"], "Form 944")["f944_employee_share"]
        facts["f944_line6"] = round_half_up(tot["withheld"] - share, 2)
        returns.append({"form": "Form 944", "case": {"tax_year": year, "return": "944",
                                                     "id": f"{case.get('id', 'payroll')}:944", "facts": facts},
                        "employee_share": share, "adjustments": facts["f944_line6"],
                        "no_wages_subject": tot["line2"] > 0 and tot["subject"] == 0})
    for r in returns:
        r["work_product"] = resolve(r["case"], kb)

    # ── Form 940 with Schedule A
    schedule_a = []
    for state in sorted(futa_by_state):
        cr = _calc(kb, year, {"sa_state": state, "sa_futa_wages": futa_by_state[state]}, ["sa_credit_reduction"],
                   f"Schedule A (Form 940) {state}")["sa_credit_reduction"]
        schedule_a.append({"state": state, "futa_wages": futa_by_state[state], "rate": reductions[state],
                           "credit_reduction": cr})
    futa_facts = dict(case.get("futa_facts") or {})
    has_pay = lambda r: bool(r) and (_d(r.get("wages", 0), "wages") + _d(r.get("tips", 0), "tips")) > 0
    places = {r.get("state") or e.get("state") or employer_state
              for e in employees for q in range(1, 5) for r in _payments(e, q) if has_pay(r)}
    paid_employees = [e for e in employees if any(has_pay(r) for q in range(1, 5) for r in _payments(e, q))]
    # IRC 3306(c) and (j): service in AS, GU or MP is FUTA employment only when a U.S. citizen performs it for an
    # American employer. When no payment is FUTA employment there is no Form 940.
    no_940 = bool(places) and places <= NO_FORM_940 and (
        case.get("american_employer") is False
        or (case.get("american_employer") is True and all(e.get("us_citizen") is False for e in paid_employees)))
    if no_940:
        if case.get("futa_facts"):
            raise ValueError("futa_facts are Form 940 lines, and there is no Form 940: no payment is FUTA employment")
        if any(e.get("predecessor_wages") for e in employees):
            raise ValueError("predecessor_wages count toward a Form 940, and there is no Form 940: no payment is "
                             "FUTA employment")
        form_940 = {"form": "Form 940", "not_required": NOT_FUTA_EMPLOYMENT, "case": None, "schedule_a": [],
                    "work_product": None}
    elif (places & NO_FORM_940) or (not places and employer_state in NO_FORM_940):
        futa_facts["f940_employer_as_gu_mp"] = True   # reported by guard fed.f940.guard.territory
    if not no_940:
        form_940 = _form_940(kb, year, case, futa_facts, quarters, schedule_a, line3_940, line4_940)
    return _finish(kb, year, case, form, employees, quarters, returns, form_940, w2s, no_940)


def _form_940(kb, year, case, futa_facts, quarters, schedule_a, line3_940, line4_940) -> dict:
    from .pipeline import resolve
    total_futa = sum((t["futa"] for t in quarters), ZERO)
    futa_facts.update(f940_line3=line3_940, f940_line4=line4_940, f940_line5=line3_940 - line4_940 - total_futa,
                      f940_line11=sum((s["credit_reduction"] for s in schedule_a), ZERO))
    for q, key in ((1, "f940_line16a"), (2, "f940_line16b"), (3, "f940_line16c")):
        futa_facts[key] = _calc(kb, year, {"f940_quarter_futa_wages": quarters[q - 1]["futa"],
                                           "f940_all_excluded": futa_facts.get("f940_all_excluded", False)},
                                ["f940_quarter_liability"], f"Form 940 quarter {q}")["f940_quarter_liability"]
    case_940 = {"tax_year": year, "return": "940", "id": f"{case.get('id', 'payroll')}:940", "facts": futa_facts}
    return {"form": "Form 940", "case": case_940, "schedule_a": schedule_a, "work_product": resolve(case_940, kb)}


def _finish(kb, year, case, form, employees, quarters, returns, form_940, w2s, no_940) -> dict:
    # ── W-3 and its reconciliation with the returns
    w3_figured = {b: sum((w[b] for w in w2s), ZERO) for b in W3_BOXES}
    stated = case.get("w3")
    if stated is not None:
        if not isinstance(stated, dict):
            raise ValueError("w3 must be an object with box2, box3, box4, box5, box6 and box7 (box1 optional)")
        unknown = set(stated) - set(W3_BOXES)
        if unknown or not {"box2", "box3", "box4", "box5", "box6", "box7"} <= set(stated):
            raise ValueError(f"w3 gives the W-3 as filed: box2, box3, box4, box5, box6 and box7 (box1 optional); "
                             f"valid keys: {sorted(W3_BOXES)}")
        w3 = {b: _d(stated[b], f"w3 {b}") for b in stated}
        if any(v < 0 for v in w3.values()):
            raise ValueError("w3 box amounts cannot be negative")
    else:
        w3 = w3_figured
    years = {k: sum((t[k] for t in quarters), ZERO) for k in ("line3", "line5a", "line5b", "line5c")}
    employee_tax = sum((r["employee_share"] + r["adjustments"] for r in returns), ZERO)
    recon = _calc(kb, year, {"w3_box2": w3["box2"], "w3_box3": w3["box3"], "w3_box4": w3["box4"],
                             "w3_box5": w3["box5"], "w3_box6": w3["box6"], "w3_box7": w3["box7"],
                             "year_withholding": years["line3"], "year_ss_wages": years["line5a"],
                             "year_ss_tips": years["line5b"], "year_medicare_wages": years["line5c"],
                             "year_employee_tax": employee_tax},
                  ["recon_box2", "recon_box3", "recon_box5", "recon_box7", "recon_taxes"], "W-3 reconciliation")
    return {"kind": "employer", "tax_year": year, "form": form, "returns": returns, "form_940": form_940,
            "w2s": w2s, "w3": w3, "w3_stated": stated is not None, "w3_figured": w3_figured,
            "reconciliation": {k: recon[k] for k in ("recon_box2", "recon_box3", "recon_box5", "recon_box7",
                                                     "recon_taxes")},
            "authorities": [f"iw2w3-{year}", f"f940sa-{year}"]
            + ([f"p15-{year}-successor"] if any("predecessor_medicare_wages" in e for e in employees) else [])
            + ([f"p15-{year}-family"] if any(e.get("family") for e in employees) else [])
            + ([f"p15-{year}-exempt"] if any("fica_exempt" in r for e in employees for q in range(1, 5)
                                             for r in _payments(e, q)) else [])
            + ([f"i941-{year}-line4" if form == "941" else f"i944-{year}-line3"]
               if any(r["no_wages_subject"] for r in returns) else [])
            + (["irc-3306-c-j"] if no_940 else [])}


FAMILY = ("spouse", "child_under_21", "parent", "under_18")
BUSINESS_FAMILY = ("child_under_18", "child_18_to_20", "spouse", "parent")


def _business_family(e: dict) -> tuple[bool, bool]:
    """Whether a business employer's family member is exempt from social security and Medicare tax, and from FUTA tax
    (Pub. 15, section 3, Family Employees)."""
    if "parent_exception" in e or "under_18_exception" in e:
        raise ValueError(f"employee {e['name']}: parent_exception and under_18_exception are for a household "
                         "employee (Schedule H)")
    fam = e.get("family")
    if fam is None:
        if "family_business" in e or "turned_18_or_21_in_year" in e:
            raise ValueError(f"employee {e['name']}: family_business and turned_18_or_21_in_year go with family")
        return False, False
    if fam not in BUSINESS_FAMILY:
        raise ValueError(f"employee {e['name']}: for a business employer family is one of "
                         f"{', '.join(BUSINESS_FAMILY)} (Pub. 15, section 3; a child of 21 or older is not exempt)")
    if not isinstance(e.get("family_business"), bool):
        raise ValueError(f"employee {e['name']}: give family_business true or false: whether the employer is the "
                         f"{'parent' if fam.startswith('child') else fam}'s sole proprietorship"
                         + (" or a partnership in which each partner is a parent of the child" if fam.startswith("child")
                            else "") + " (a corporation, another partnership or an estate is not)")
    if fam.startswith("child"):
        if not isinstance(e.get("turned_18_or_21_in_year"), bool):
            raise ValueError(f"employee {e['name']}: give turned_18_or_21_in_year true or false (whether the child "
                             "turned 18 or 21 during the year)")
        if e["turned_18_or_21_in_year"] and e["family_business"]:
            raise ValueError(f"employee {e['name']}: pay before and after an 18th or 21st birthday in the year is "
                             f"taxed differently, which is not figured ({TODO})")
    elif "turned_18_or_21_in_year" in e:
        raise ValueError(f"employee {e['name']}: turned_18_or_21_in_year is for a child")
    if not e["family_business"]:
        return False, False   # covered services: the child or spouse works for the corporation, partnership or estate
    return fam == "child_under_18", True


def _family(e: dict) -> tuple[bool, bool]:
    """Whether a household employee's cash wages count for social security and Medicare (Schedule H line A) and for
    FUTA (line C and line 15)."""
    fam = e.get("family")
    for key, who in (("parent_exception", "parent"), ("under_18_exception", "under_18")):
        if key in e and fam != who:
            raise ValueError(f"employee {e['name']}: {key} is for family: {who}")
    if fam is None:
        return True, True
    if fam not in FAMILY:
        raise ValueError(f"employee {e['name']}: family is one of {', '.join(FAMILY)} (Instructions for Schedule H, "
                         f"line A)")
    if fam == "parent":
        if not isinstance(e.get("parent_exception"), bool):
            raise ValueError(f"employee {e['name']}: give parent_exception true or false: whether both conditions of "
                             f"the Exception for parents hold (a child under 18 or needing care lived with you, and "
                             f"you were divorced and not remarried, widowed, or married to a spouse unable to care "
                             f"for the child)")
        return e["parent_exception"], False
    if fam == "under_18":
        if not isinstance(e.get("under_18_exception"), bool):
            raise ValueError(f"employee {e['name']}: give under_18_exception true or false: whether the employee was "
                             f"not a student and household work was the employee's principal occupation")
        return e["under_18_exception"], True
    return False, False


def _household(case: dict, kb: KnowledgeBase, year: int) -> dict:
    from .pipeline import resolve

    unknown = set(case) - HOUSEHOLD_CASE_KEYS
    if unknown:
        raise ValueError(f"unknown household payroll case keys {sorted(unknown)}; valid keys: {sorted(HOUSEHOLD_CASE_KEYS)}")
    employees = _employees(case, HOUSEHOLD_KEYS)
    if any("family_business" in e or "turned_18_or_21_in_year" in e for e in employees):
        raise ValueError("family_business and turned_18_or_21_in_year are for a business employer; a household "
                         "employee who is family gives family (and parent_exception or under_18_exception)")
    if any("predecessor_wages" in e or "predecessor_medicare_wages" in e for e in employees):
        raise ValueError("predecessor_wages are for a successor employer's Form 940; Schedule H counts only the "
                         "household employer's own cash wages")
    counted = {e["name"]: _family(e) for e in employees}
    futa_employees = [e for e in employees if counted[e["name"]][1]]
    quarter_totals = [sum((_d(_quarter(e, q).get("wages", 0), "wages") for e in futa_employees), ZERO)
                      for q in range(1, 5)]
    if "prior_year_quarter_1000" in case and not isinstance(case["prior_year_quarter_1000"], bool):
        raise ValueError("prior_year_quarter_1000 is true or false")
    this_year = any(t >= 1000 for t in quarter_totals)
    if not this_year and "prior_year_quarter_1000" not in case:
        raise ValueError(f"Schedule H line C: no quarter of {year} had $1,000 of cash wages; say whether one in "
                         f"{year - 1} did (prior_year_quarter_1000)")
    futa_applies = this_year or bool(case.get("prior_year_quarter_1000"))
    rows, totals = [], dict.fromkeys(("sch_h_ss_wages", "sch_h_medicare_wages", "sch_h_addl_medicare_wages",
                                      "sch_h_withholding", "sch_h_futa_wages"), ZERO)
    for e in employees:
        cash = sum((_d(_quarter(e, q).get("wages", 0), "wages") for q in range(1, 5)), ZERO)
        withheld = sum((_d(_quarter(e, q).get("withholding", 0), "withholding") for q in range(1, 5)), ZERO)
        ss_counted, futa_counted = counted[e["name"]]
        v = _calc(kb, year, {"hh_cash_wages": cash if ss_counted else ZERO, "hh_futa_applies": False},
                  ["hh_covered", "hh_ss_wages", "hh_medicare_wages", "hh_addl_medicare_wages"],
                  f"household employee {e['name']}")
        v.update(_calc(kb, year, {"hh_cash_wages": cash if futa_counted else ZERO, "hh_futa_applies": futa_applies},
                       ["hh_futa_wages"], f"household employee {e['name']}"))
        row = {"name": e["name"], "cash_wages": cash, "covered": v["hh_covered"], "ss_wages": v["hh_ss_wages"],
               "medicare_wages": v["hh_medicare_wages"], "futa_wages": v["hh_futa_wages"], "withholding": withheld}
        if e.get("family"):
            row.update(family=e["family"], ss_medicare_counted=ss_counted, futa_counted=futa_counted)
        rows.append(row)
        totals["sch_h_ss_wages"] += v["hh_ss_wages"]
        totals["sch_h_medicare_wages"] += v["hh_medicare_wages"]
        totals["sch_h_addl_medicare_wages"] += v["hh_addl_medicare_wages"]
        totals["sch_h_withholding"] += withheld
        totals["sch_h_futa_wages"] += v["hh_futa_wages"]
    sch_h_facts = {k: x for k, x in totals.items() if x}
    extra = dict(case.get("schedule_h_facts") or {})
    clash = set(extra) & set(totals)
    if clash:
        raise ValueError(f"{sorted(clash)} are figured from the household employees' pay; leave them out")
    sch_h_facts.update(extra)
    out = {"kind": "household", "tax_year": year, "employees": rows, "futa_applies": futa_applies,
           "schedule_h_facts": sch_h_facts, "work_product": None}
    if any(e.get("family") for e in employees):
        out["authorities"] = [f"f1040sh-{year}", f"i1040sh-{year}"]
    if case.get("case") is not None:
        c = copy.deepcopy(case["case"])
        if int(c.get("tax_year", year)) != year:
            raise ValueError(f"the Form 1040 case is for {c['tax_year']}, the payroll for {year}")
        if str(c.get("return", "1040")) != "1040":
            raise ValueError("a household employer's case is a Form 1040 case")
        c["tax_year"] = year
        facts = dict(c.get("facts") or {})
        clash = set(facts) & (set(totals) | set(extra))
        if clash:
            raise ValueError(f"{sorted(clash)} come from the household payroll; leave them out of the Form 1040 facts")
        facts.update(sch_h_facts)
        c["facts"] = facts
        out["work_product"] = resolve(c, kb)
    return out


def work_products(result: dict) -> list:
    if result["kind"] == "household":
        return [result["work_product"]] if result["work_product"] is not None else []
    return [r["work_product"] for r in result["returns"]] + ([result["form_940"]["work_product"]]
                                                             if result["form_940"]["work_product"] else [])


def reconciled(result: dict) -> bool:
    return result["kind"] == "household" or not any(result["reconciliation"].values())


def _money(x: Any) -> str:
    return f"{abs(x) if x == 0 else x:,.2f}" if isinstance(x, Decimal) else str(x)


def render_markdown(result: dict) -> str:
    if result["kind"] == "household":
        lines = [f"# Household payroll — {result['tax_year']} (Schedule H)", "",
                 "| Employee | Cash wages | Line A test | Social security | Medicare | FUTA | Withheld |",
                 "|---|---:|---|---:|---:|---:|---:|"]
        for r in result["employees"]:
            lines.append(f"| {r['name']} | {_money(r['cash_wages'])} | {'met' if r['covered'] else 'not met'} | "
                         f"{_money(r['ss_wages'])} | {_money(r['medicare_wages'])} | {_money(r['futa_wages'])} | "
                         f"{_money(r['withholding'])} |")
        lines += ["", f"FUTA (line C): {'applies' if result['futa_applies'] else 'does not apply'}", "",
                  "Schedule H facts: " + (", ".join(f"{k} {_money(v)}" for k, v in result["schedule_h_facts"].items())
                                          or "none")]
        text = "\n".join(lines)
        if result["work_product"] is not None:
            text += "\n\n---\n\n" + result["work_product"].to_markdown()
        return text
    no_940 = result["form_940"].get("not_required")
    lines = [f"# Payroll — {result['tax_year']} (Form {result['form']}{'' if no_940 else ', Form 940'}, Forms W-2 "
             "and W-3)", "",
             "## Forms W-2", "", "| Employee | Box 1 | Box 2 | Box 3 | Box 4 | Box 5 | Box 6 | Box 7 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for w in result["w2s"] + [{"name": "**W-3 (figured)**", **result["w3_figured"]}]:
        lines.append(f"| {w['name']} | " + " | ".join(_money(w[b]) for b in W3_BOXES) + " |")
    rec = result["reconciliation"]
    lines += ["", "## W-3 reconciliation" + (" (W-3 as filed)" if result["w3_stated"] else " (W-3 figured here)"), "",
              "| Comparison | W-3 less returns |", "|---|---:|",
              f"| Box 2 vs income tax withheld | {_money(rec['recon_box2'])} |",
              f"| Box 3 vs social security wages | {_money(rec['recon_box3'])} |",
              f"| Box 5 vs Medicare wages and tips | {_money(rec['recon_box5'])} |",
              f"| Box 7 vs social security tips | {_money(rec['recon_box7'])} |",
              f"| Boxes 4 + 6 vs employee tax with adjustments | {_money(rec['recon_taxes'])} |", "",
              "Reconciled." if reconciled(result) else
              "**Not reconciled:** find the reason for each difference before filing (General Instructions for "
              "Forms W-2 and W-3)."]
    if result["form_940"]["schedule_a"]:
        lines += ["", "## Schedule A (Form 940)", "", "| State | FUTA wages | Rate | Credit reduction |",
                  "|---|---:|---:|---:|"]
        for s in result["form_940"]["schedule_a"]:
            lines.append(f"| {s['state']} | {_money(s['futa_wages'])} | {s['rate']} | {_money(s['credit_reduction'])} |")
    if no_940:
        lines += ["", "## Form 940", "", no_940]
    parts = ["\n".join(lines)]
    for r in result["returns"] + ([] if no_940 else [result["form_940"]]):
        box = ("\n\n**Line 4 is checked:** no wages, tips and other compensation on line 2 are subject to social "
               "security or Medicare tax." if r.get("no_wages_subject") and r["form"].startswith("Form 941") else
               "\n\n**Line 3 is checked:** no wages, tips and other compensation on line 1 are subject to social "
               "security or Medicare tax." if r.get("no_wages_subject") else "")
        parts.append(f"\n\n---\n\n# {r['form']}{box}\n\n" + r["work_product"].to_markdown())
    return "".join(parts)


def to_dict(result: dict) -> dict[str, Any]:
    if result["kind"] == "household":
        return to_jsonable({**{k: v for k, v in result.items() if k != "work_product"},
                            "work_product": result["work_product"].to_dict() if result["work_product"] else None})
    return to_jsonable({**{k: v for k, v in result.items() if k not in ("returns", "form_940")},
                        "reconciled": reconciled(result),
                        "returns": [{"form": r["form"], "facts": r["case"]["facts"],
                                     "no_wages_subject": r["no_wages_subject"],
                                     "work_product": r["work_product"].to_dict()} for r in result["returns"]],
                        "form_940": ({"not_required": result["form_940"]["not_required"]}
                                     if result["form_940"].get("not_required") else
                                     {"facts": result["form_940"]["case"]["facts"],
                                      "schedule_a": result["form_940"]["schedule_a"],
                                      "work_product": result["form_940"]["work_product"].to_dict()})})
