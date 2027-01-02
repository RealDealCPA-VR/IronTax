"""Tax return positions checked against the Circular 230 and section 6694 standards (TODO 6.5).

A case may list the positions its return takes (``positions``), each with the level of authority the preparer has
found for it:

* ``more_likely_than_not``: reasonable to believe it would more likely than not be sustained on its merits;
* ``substantial_authority``: there is or was substantial authority for it;
* ``reasonable_basis``: it has a reasonable basis;
* ``none``: it lacks a reasonable basis.

and whether it is ``disclosed`` (Form 8275, or Form 8275-R for a position ``contrary_to_regulation``), whether it
concerns a ``tax_shelter`` or reportable transaction, and whether the client was ``client_informed`` of the penalties
that may apply. The standards, quoted in the authority records:

* Circular 230 section 10.34(a): a practitioner may not sign a return with a position that lacks a reasonable basis
  or is an unreasonable position as described in section 6694(a)(2);
* section 6694(a)(2): a position is unreasonable unless there is substantial authority for it; a disclosed position
  unless it has a reasonable basis; a tax shelter or reportable transaction position unless it is reasonable to believe
  it would more likely than not be sustained (disclosure does not help);
* Circular 230 section 10.34(c): the client must be told of penalties reasonably likely to apply and of any
  opportunity to avoid them by disclosure;
* the Instructions for Form 8275: disclose on Form 8275, or on Form 8275-R for a position contrary to a regulation.

The level of authority is the preparer's judgment, stated in the case; IronTax only applies the standards to it.
"""
from __future__ import annotations

LEVELS = ("none", "reasonable_basis", "substantial_authority", "more_likely_than_not")
AUTHORITIES = ["circ230-10-34", "irc-6694-a-2", "irc-6662-d-2-b", "i8275"]


def _opt_bool(p: dict, key: str, idx: int) -> bool:
    val = p.get(key, False)
    if not isinstance(val, bool):
        raise ValueError(f"position {idx}: {key} must be a boolean (true/false), got {val!r}")
    return val


def assess(positions: list[dict] | None) -> tuple[list[dict], dict]:
    """(one finding row per position, the counts the firm policies read)."""
    if positions is not None and not isinstance(positions, list):
        raise ValueError(f"positions must be a list, got {type(positions).__name__}")
    rows = []
    for i, p in enumerate(positions or [], 1):
        if not isinstance(p, dict) or not str(p.get("description", "")).strip():
            raise ValueError(f"position {i}: give a description")
        level = p.get("authority")
        if level not in LEVELS:
            raise ValueError(f"position {i}: authority must be one of {', '.join(LEVELS)}")
        unknown = set(p) - {"description", "authority", "disclosed", "contrary_to_regulation", "tax_shelter",
                            "client_informed"}
        if unknown:
            raise ValueError(f"position {i}: unknown keys {', '.join(sorted(unknown))}")
        rank = LEVELS.index(level)
        shelter = _opt_bool(p, "tax_shelter", i)
        disclosed = _opt_bool(p, "disclosed", i)
        contrary = _opt_bool(p, "contrary_to_regulation", i)
        client_informed = _opt_bool(p, "client_informed", i)
        row = {"description": p["description"], "authority": level, "disclosed": disclosed, "tax_shelter": shelter,
               "contrary_to_regulation": contrary, "findings": [],
               "no_reasonable_basis": False, "unreasonable": False, "form": None, "penalty_advice_missing": False}
        if rank == 0:
            row["no_reasonable_basis"] = row["unreasonable"] = True
            row["findings"].append("lacks a reasonable basis: Circular 230 section 10.34(a)(1)(i)(A)")
        elif shelter and rank < 3:
            row["unreasonable"] = True
            row["findings"].append("tax shelter or reportable transaction without more-likely-than-not support: "
                                   "unreasonable under section 6694(a)(2)(C), whether or not disclosed")
        elif rank < 2 and not disclosed:
            row["unreasonable"] = True
            row["findings"].append("below substantial authority and not disclosed: unreasonable under section "
                                   "6694(a)(2)(A); disclosure with a reasonable basis would meet section 6694(a)(2)(B)")
        elif rank < 2:
            row["findings"].append("reasonable basis and disclosed: not unreasonable under section 6694(a)(2)(B)")
        if contrary and not disclosed:
            row["unreasonable"] = True
            row["findings"].append("contrary to a Treasury regulation and not disclosed: requires a good-faith "
                                   "challenge to the validity of the regulation disclosed on Form 8275-R "
                                   "(Treas. Reg. section 1.6662-3(b)(2) and section 1.6694-2(d)(3)(ii))")
        if disclosed:
            row["form"] = "Form 8275-R" if contrary else "Form 8275"
            row["findings"].append(f"attach {row['form']} (Instructions for Form 8275)")
        if (rank < 2 or shelter or (contrary and not disclosed)) and not client_informed:
            row["penalty_advice_missing"] = True
            row["findings"].append("a penalty may apply: inform the client of it and of any opportunity to avoid it "
                                   "by disclosure (Circular 230 section 10.34(c))")
        rows.append(row)
    summary = {"positions_without_reasonable_basis": sum(r["no_reasonable_basis"] for r in rows),
               "positions_unreasonable": sum(r["unreasonable"] for r in rows),
               "positions_to_disclose": sum(1 for r in rows if r["form"]),
               "positions_penalty_advice_missing": sum(r["penalty_advice_missing"] for r in rows)}
    return rows, summary
