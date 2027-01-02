"""Form 8814 for each child whose interest and dividends the parent reports (more than one Form 8814, line C).

A case may list the children instead of stating the child_*_8814 facts:

    {"tax_year": 2025, "facts": {...},
     "form_8814_children": [{"name": "A", "taxable_interest": 1500, "ordinary_dividends": 3000,
                             "qualified_dividends": 2000, "capital_gain_distributions": 500},
                            {"name": "B", "taxable_interest": 4000}]}

"A separate Form 8814 must be filed for each child whose income you choose to report on your return" (Instructions
for Form 8814). Each child's form is figured by rule fed.ind.form_8814 on its own; with line C checked, lines 9, 10,
12 and 15 of all the forms are added (the line 12 and line 15 instructions), and so is each child's line 1b
tax-exempt interest (EIC investment income). The first child is the return's own child_*_8814 facts; the others are
totaled into the f8814_more_* facts. Alaska Permanent Fund dividends with more than one child are refused by the rule.

For a California resident (ca_resident) each child also has a form FTB 3803 ("File a separate form FTB 3803 for each
child"), figured by ca.ind.form_540 with the child's ca_interest_difference: the other children's line 9 taxes
(ca_3803_more_line9, "Add the amount of tax from each form FTB 3803, line 9") and the Schedule CA line 8z difference
of each child's FTB 3803 line 6 from its federal Form 8814 line 6 (ca_3803_more_subtraction, ca_3803_more_addition).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from .engine import Evaluation, Fact
from .money import D

KEYS = {"name": None, "taxable_interest": "child_taxable_interest_8814",
        "tax_exempt_interest": "child_tax_exempt_interest_8814", "ordinary_dividends": "child_ordinary_dividends_8814",
        "qualified_dividends": "child_qualified_dividends_8814",
        "capital_gain_distributions": "child_capital_gain_distributions_8814", "alaska_pfd": "child_alaska_pfd_8814",
        "ca_interest_difference": "ca_child_interest_difference_3803"}
SIGNED = {"ca_child_interest_difference_3803"}   # California-taxable less federally taxable interest: either sign
STATED = ("files_form_8814", "form_8814_more_than_one", *[v for v in KEYS.values() if v])
CA = ("ca_3803_more_line9", "ca_3803_more_subtraction", "ca_3803_more_addition")
LINES = {"form_8814_line9": "f8814_more_line9", "form_8814_line10": "f8814_more_line10",
         "form_8814_line12": "f8814_more_line12", "form_8814_tax": "f8814_more_tax"}


def _d(value: Any, what: str, signed: bool = False) -> Decimal:
    try:
        d = D(value)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what} must be a finite amount, not {value!r}") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what} must be an amount, not {value!r}") from None
    if d < 0 and not signed:
        raise ValueError(f"{what} can't be negative")
    return d


def prepare(children: list, year: int, registry, california: bool = False) -> dict:
    """The facts for the return: the first child's lines and the other children's totals."""
    if not isinstance(children, list) or not children:
        raise ValueError("form_8814_children must be a list with one entry for each child")
    rows = []
    for i, child in enumerate(children, 1):
        where = f"form_8814_children[{i}]"
        if not isinstance(child, dict):
            raise ValueError(f"{where} must be an object")
        unknown = set(child) - set(KEYS)
        if unknown:
            raise ValueError(f"{where}: unknown {', '.join(sorted(unknown))}; valid keys: {sorted(KEYS)}")
        rows.append({**{v: Decimal(0) for v in KEYS.values() if v},   # an amount not given is 0
                     **{KEYS[k]: _d(v, f"{where} {k}", KEYS[k] in SIGNED) for k, v in child.items() if KEYS[k]}})
    if not california and any(r["ca_child_interest_difference_3803"] != 0 for r in rows):
        raise ValueError("ca_interest_difference is for California form FTB 3803 (give ca_resident: true)")
    more = len(rows) > 1
    facts = {"files_form_8814": True, "form_8814_more_than_one": more, "f8814_listed": True,
             "f8814_any_alaska": more and any(r["child_alaska_pfd_8814"] > 0 for r in rows),
             **rows[0], **{v: Decimal(0) for v in LINES.values()}, "f8814_more_tax_exempt": Decimal(0)}
    if california:
        facts.update({k: Decimal(0) for k in CA})
    else:
        facts.pop("ca_child_interest_difference_3803")
    for i, row in enumerate(rows[1:], 2):
        given = {"files_form_8814": True, **row}
        targets = list(LINES) + (["ca_3803_tax", "ca_3803_subtraction", "ca_3803_addition"] if california else [])
        r = Evaluation(registry, year, {k: Fact.of(v) for k, v in given.items()}).run(targets, guards=False)
        if r.abstained or r.unresolved:
            detail = "; ".join(map(str, r.abstained.values())) if r.abstained else f"missing {', '.join(sorted(r.missing))}"
            raise ValueError(f"form_8814_children[{i}]: {detail}")
        for line, total in LINES.items():
            facts[total] += Decimal(str(r.values[line]))
        facts["f8814_more_tax_exempt"] += row["child_tax_exempt_interest_8814"]
        if california:
            for line, total in (("ca_3803_tax", "ca_3803_more_line9"), ("ca_3803_subtraction", "ca_3803_more_subtraction"),
                                ("ca_3803_addition", "ca_3803_more_addition")):
                facts[total] += Decimal(str(r.values[line]))
    return {"facts": facts, "children": len(rows)}
