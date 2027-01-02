"""Entity-level to owner-level flow-through in one simulation.

A Form 1065 or Form 1120-S case lists its owners. The entity's page 1 and Schedule K come from rules fed.pship.income or
fed.scorp.income; each Schedule K line is split by the owner's share (Form 1065 instructions, How Income Is Shared
Among Partners; Form 1120-S instructions, item G), the partnership's guaranteed payments go to the partner they were
paid to, as do its distributions of money (distributions, box 19 code A) and of other property at its adjusted basis
(property_distributions, box 19 code C), and box 14 code A follows the Worksheet for Figuring Net Earnings (Loss) From Self-Employment. Each owner's
Schedule K-1 then joins that owner's Form 1040 case (partnership_k1s or s_corporation_k1s), which is resolved as usual.

An S corporation shareholder whose stock changed during the year gives "holdings" instead of "share": periods of the
calendar tax year, each {"from", "to", "share"} with both dates included. Items are allocated on a daily basis
(section 1377(a)(1)); item G is each shareholder's percentage weighted for the days it was held (Form 1120-S
instructions, item G), and a shareholder who disposes of stock is a shareholder for the day of disposition, so the
buyer's period starts the next day. Every day's shares must add up to 100%. A partner's interest that varies during
the year (section 706(d)) is shared the same way under the proration method with the calendar day convention (Treas.
Reg. 1.706-4(a)(3), (c)): the case gives "varying_interests": {"method": "proration", "extraordinary_items": false},
the partners' agreement to proration and the absence of extraordinary items, which may not be prorated. Under the
interim closing method (the default) with one variation and the calendar day convention, the case gives
"varying_interests": {"method": "interim_closing", "convention": "calendar_day", "extraordinary_items": false,
"date", "first_part_facts"}: the first segment ends at the close of that date, each segment is a separate
distributive share period (Treas. Reg. 1.706-4(a)(3)(vi)-(vii)), and each partner's interest is constant within it.

With a section 1377(a)(2) terminating election or a qualifying disposition election, the year is treated as two tax
years, the first ending at the close of the election's date (Form 1120-S instructions, Special Rules): the case gives
"closing_of_books": {"election": "section_1377a2" or "qualifying_disposition", "date", "first_part_facts"}, the
first part's facts; the second part is the year less the first, and each part is shared by day among its holders.

The entity's credits (Form 1065 Schedule K lines 15a-15f, Form 1120-S Schedule K lines 13a-13g) are given as
"k1_credits", by Schedule K-1 code: {"box15p": amount, ...} for a partnership (box 15) or {"box13p": amount, ...} for
an S corporation (box 13), the codes the owner's Schedule K-1 takes, as the entity figures them. Each is split by
share like the Schedule K lines ("Report in box 15 of Schedule K-1 each partner's distributive share", Form 1065
instructions, line 15a; "each shareholder's pro rata share", Form 1120-S instructions, line 13a); what the owner needs
besides the amount (for example the Form 3800 line of box 15 code F) is given in the owner's "k1". Credits with
special allocations or a closing of the books are refused by name.

A partner's "allocations" give the partnership agreement's special allocations: percentages for any of boxes 1, 2,
3, 5, 6a, 7, 8, 9a, 10 and 18a-18c, given by every partner for that box and adding up to 100% (Form 1065
instructions, How Income Is Shared Among Partners). Qualified dividends follow box 6a, boxes 9b and 9c follow box
9a, and the self-employment base follows box 1 (worksheet lines 3b and 4b are allocated like line 23).

An owner that is not an individual ("owner_type" estate, trust, corporation, exempt_organization or ira) gets its
Schedule K-1, without box 14 code A for a partner (Form 1065 instructions, line 14a: not for an estate, a trust, a
corporation, an exempt organization or an IRA); its own return is not figured here, so it has no "case".
"""
from __future__ import annotations

import copy
import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from .engine import Evaluation, Fact
from .knowledge import KnowledgeBase, load_knowledge
from .money import D

TODO = "TODO 13.19"
CENT = Decimal("0.01")
OWNER_TYPES = ("individual", "estate", "trust", "corporation", "exempt_organization", "ira")
ALLOCABLE = ("box1", "box2", "box3", "box5", "box6a", "box7", "box8", "box9a", "box10", "box18a", "box18b", "box18c")
FOLLOWS = {"box6b": "box6a", "box9b": "box9a", "box9c": "box9a", "se_base": "box1"}
OWNER_KEYS = {"name", "share", "holdings", "owner_type", "allocations", "general_partner", "guaranteed_payments_services", "guaranteed_payments_capital",
              "distributions", "property_distributions", "k1", "case"}
# Schedule K-1 box -> the entity's Schedule K amount it shares in.
PARTNERSHIP_BOXES = {"box1": "pship_line23", "box2": "pship_k_rental_real_estate", "box3": "pship_k_other_rental",
                     "box5": "pship_k_interest", "box6a": "pship_k_ordinary_dividends",
                     "box6b": "pship_k_qualified_dividends", "box7": "pship_k_royalties", "box8": "pship_k_short_term",
                     "box9a": "pship_k_long_term", "box9b": "pship_k_collectibles", "box9c": "pship_k_unrecaptured_1250",
                     "box10": "pship_k_section_1231", "box18a": "pship_k_tax_exempt_interest",
                     "box18b": "pship_k_other_tax_exempt", "box18c": "pship_k_nondeductible", "se_base": "pship_se_base",
                     **{f"box13{c}": f"pship_k_contributions_{c}" for c in "abcdefg"}, "box13h": "pship_k_investment_interest",
                     "box20a": "pship_k_investment_income", "box20b": "pship_k_investment_expenses",
                     "box21": "pship_k_foreign_taxes", "box13i": "pship_k_royalty_deductions", "box13l": "pship_k_line13e_code_l", "box13ab": "pship_k_line13e_code_ab",
                     "box13ae": "pship_k_line13e_code_ae",
                     "box11c": "pship_k_section_1256", "box11e": "pship_k_cancellation_of_debt",
                     "box11k_gains": "pship_k_gambling_gains", "box11k_losses": "pship_k_gambling_losses",
                     "box11b_business_loss": "pship_k_casualty_business_loss",
                     "box11b_income_producing_loss": "pship_k_casualty_income_producing_loss",
                     "box11b_gain": "pship_k_casualty_gain",
                     "box11s_short_term": "pship_k_nonportfolio_short_term",
                     "box11s_long_term": "pship_k_nonportfolio_long_term",
                     "box17a": "pship_k_amt_depreciation", "box17b": "pship_k_amt_adjusted_gain",
                     "box17c": "pship_k_amt_depletion", "box14b": "pship_k_line14b", "box14c": "pship_k_line14c",
                     "box12": "pship_k_line12"}
S_CORPORATION_BOXES = {"box1": "scorp_line22", "box2": "scorp_k_rental_real_estate", "box3": "scorp_k_other_rental",
                       "box4": "scorp_k_interest_passed", "box5a": "scorp_k_ordinary_dividends_passed",
                       "box5b": "scorp_k_qualified_dividends", "box6": "scorp_k_royalties_passed", "box7": "scorp_k_short_term_passed",
                       "box8a": "scorp_k_long_term_passed", "box8b": "scorp_k_collectibles", "box8c": "scorp_k_unrecaptured_1250",
                       "box9": "scorp_k_section_1231", "box16a": "scorp_k_tax_exempt_interest",
                       "box16b": "scorp_k_other_tax_exempt", "box16c": "scorp_k_nondeductible",
                       "box16d": "scorp_k_distributions", **{f"box12{c}": f"scorp_k_contributions_{c}" for c in "abcdefg"},
                       "box12h": "scorp_k_investment_interest", "box17a": "scorp_k_investment_income",
                       "box17b": "scorp_k_investment_expenses", "box16f": "scorp_k_foreign_taxes",
                       "box12i": "scorp_k_royalty_deductions", "box12l": "scorp_k_line12e_code_l", "box12ab": "scorp_k_line12e_code_ab", "box10c": "scorp_k_section_1256",
                       "box10e": "scorp_k_section_951a_inclusion", "box10f": "scorp_k_subpart_f_inclusion",
                       "box10k_gains": "scorp_k_gambling_gains", "box10k_losses": "scorp_k_gambling_losses",
                       "box10b_business_loss": "scorp_k_casualty_business_loss",
                       "box10b_income_producing_loss": "scorp_k_casualty_income_producing_loss",
                       "box10b_gain": "scorp_k_casualty_gain",
                       "box15a": "scorp_k_amt_depreciation", "box15b": "scorp_k_amt_adjusted_gain",
                       "box15c": "scorp_k_amt_depletion", "box11": "scorp_k_line11"}


def _d(value, what: str) -> Decimal:
    try:
        return D(value)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what} must be a finite number, not {value!r}") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what} must be a number, not {value!r}") from None


def split(amount: Decimal, shares: list[Decimal], total: Decimal = Decimal(100)) -> list[Decimal]:
    """``amount`` times each share of ``total`` (percent by default), to the cent; rounding remainders are adjusted
    so the parts add up without flipping any share's sign."""
    if not shares:
        return []
    sign = Decimal(-1) if amount < 0 else Decimal(1)
    mag = abs(amount)
    parts = [(mag * s / total).quantize(CENT, ROUND_HALF_UP) for s in shares]
    target = mag.quantize(CENT, ROUND_HALF_UP)
    diff = target - sum(parts, Decimal(0))
    if diff < 0:
        for i in sorted(range(len(parts)), key=lambda j: (parts[j], shares[j], -j), reverse=True):
            if diff >= 0:
                break
            take = min(-diff, parts[i])
            if take > 0:
                parts[i] -= take
                diff += take
    elif diff > 0:
        parts[shares.index(max(shares))] += diff
    return [sign * p for p in parts]


def _date(value, what: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        raise ValueError(f"{what} must be a date (YYYY-MM-DD), not {value!r}") from None


def _holdings(case: dict, owners: list[dict]) -> list[dict]:
    """Daily-basis allocation (section 1377(a)(1)): each owner's share-days, checked to add up to 100% on every day.

    Returns copies of the owners with "share" (item G, the day-weighted percentage) and "weight" (share-days)."""
    vi = case.get("varying_interests")
    if vi is not None and not isinstance(vi, dict):
        raise ValueError("varying_interests must be an object")
    vi = vi or {}
    interim = (vi.get("method") == "interim_closing" and vi.get("convention") == "calendar_day"
               and vi.get("extraordinary_items") is False and set(vi) == {"method", "convention", "extraordinary_items",
                                                                          "date", "first_part_facts"})
    if case["return"] != "1120S" and vi != {"method": "proration", "extraordinary_items": False} and not interim:
        raise ValueError("a partner's interest that changes during the year (section 706(d)) is figured under the "
                         'proration method: give "varying_interests": {"method": "proration", "extraordinary_items": '
                         "false}, the partners' agreement to proration (without it the interim closing method applies), "
                         "or for one variation under the interim closing method {\"method\": \"interim_closing\", "
                         "\"convention\": \"calendar_day\", \"extraordinary_items\": false, \"date\", "
                         "\"first_part_facts\"} (Treas. Reg. 1.706-4); other conventions, more than one interim closing and "
                         f"extraordinary items are not figured ({TODO})")
    year = int(case["tax_year"])
    first, last = datetime.date(year, 1, 1), datetime.date(year, 12, 31)
    days = (last - first).days + 1
    per_day = [Decimal(0)] * days
    out = []
    for o in owners:
        o = dict(o)
        if "holdings" not in o:
            o["holdings"] = [{"from": first.isoformat(), "to": last.isoformat(), "share": o.get("share")}]
        elif "share" in o:
            raise ValueError(f"owner {o['name']}: give share or holdings, not both")
        if not isinstance(o["holdings"], list) or not o["holdings"]:
            raise ValueError(f"owner {o['name']}: holdings must be a non-empty list of {{from, to, share}}")
        weight, held = Decimal(0), set()
        for h in o["holdings"]:
            if not isinstance(h, dict):
                raise ValueError(f"owner {o['name']}: each holding period must be an object {{from, to, share}}")
            unknown = set(h) - {"from", "to", "share"}
            if unknown:
                raise ValueError(f"owner {o['name']}: unknown holdings keys {sorted(unknown)}; "
                                 "valid keys: ['from', 'share', 'to']")
            start, end = _date(h.get("from"), f"owner {o['name']} holdings from"), _date(h.get("to"), f"owner {o['name']} holdings to")
            if not first <= start <= end <= last:
                raise ValueError(f"owner {o['name']}: each holding period must fall in the calendar tax year {year}, "
                                 "from on or before to")
            share = _d(h.get("share"), f"owner {o['name']} holdings share")
            if not 0 < share <= 100:
                raise ValueError(f"owner {o['name']}: a holding's share must be a percentage above 0 and at most 100")
            for d in range((start - first).days, (end - first).days + 1):
                if d in held:
                    raise ValueError(f"owner {o['name']}: holding periods overlap on {first + datetime.timedelta(d)}")
                held.add(d)
                per_day[d] += share
            weight += share * ((end - start).days + 1)
        o["weight"] = weight
        o["share"] = weight / days
        out.append(o)
    for d, total in enumerate(per_day):
        if total != 100:
            raise ValueError(f"the owners' shares add up to {total}% on {first + datetime.timedelta(d)}, not 100%")
    return out


def _allocations(case: dict, owners: list[dict]) -> None:
    """Check the special allocations: partnerships only, known boxes, and each allocated box given by every partner
    and adding up to 100%."""
    if case["return"] != "1065":
        raise ValueError("special allocations (allocations) are for partnerships")
    if any("holdings" in o for o in owners):
        raise ValueError(f"special allocations together with a change in a partner's interest are not figured ({TODO})")
    boxes = set()
    for o in owners:
        a = o.get("allocations") or {}
        if not isinstance(a, dict) or set(a) - set(ALLOCABLE):
            raise ValueError(f"owner {o['name']}: allocations take percentages for {', '.join(ALLOCABLE)}")
        for box, pct in a.items():
            if not 0 <= _d(pct, f"owner {o['name']} allocations {box}") <= 100:
                raise ValueError(f"owner {o['name']}: allocations {box} must be a percentage from 0 to 100")
        boxes |= set(a)
    for box in sorted(boxes):
        if any(box not in (o.get("allocations") or {}) for o in owners):
            raise ValueError(f"special allocation {box}: every partner needs a percentage for it")
        total = sum(_d(o["allocations"][box], box) for o in owners)
        if total != 100:
            raise ValueError(f"special allocation {box}: the partners' percentages add up to {total}%, not 100%")


def _owners(case: dict) -> list[dict]:
    owners = case.get("owners")
    if not isinstance(owners, list) or not owners:
        raise ValueError("a flow-through simulation needs the case's owners list")
    names = set()
    for i, o in enumerate(owners, 1):
        if not isinstance(o, dict):
            raise ValueError(f"owner {i}: must be an object")
        unknown = set(o) - OWNER_KEYS
        if unknown:
            raise ValueError(f"owner {i}: unknown keys {sorted(unknown)}; valid keys: {sorted(OWNER_KEYS)} ({TODO})")
        if not o.get("name") or o["name"] in names:
            raise ValueError(f"owner {i} needs a name of its own")
        names.add(o["name"])
        if o.get("owner_type", "individual") not in OWNER_TYPES:
            raise ValueError(f"owner {o['name']}: owner_type must be one of {', '.join(OWNER_TYPES)}")
        if o.get("owner_type", "individual") != "individual" and "case" in o:
            raise ValueError(f"owner {o['name']}: the Schedule K-1 of an owner that is not an individual is figured, but "
                             f"not its own return, so it takes no case ({TODO})")
        if "holdings" not in o:
            share = _d(o.get("share"), f"owner {o['name']} share")
            if not 0 < share <= 100:
                raise ValueError(f"owner {o['name']}: share must be a percentage above 0 and at most 100")
        if case["return"] == "1120S" and {"general_partner", "guaranteed_payments_services",
                                          "guaranteed_payments_capital", "distributions",
                                          "property_distributions"} & set(o):
            raise ValueError(f"owner {o['name']}: general partners, guaranteed payments and per-owner distributions "
                             "are for partnerships; an S corporation's distributions are scorp_k_distributions, "
                             "shared pro rata")
        if "general_partner" in o and not isinstance(o["general_partner"], bool):
            raise ValueError(f"owner {o['name']}: general_partner must be true or false")
        if case["return"] == "1065" and "general_partner" not in o and o.get("owner_type", "individual") == "individual":
            raise ValueError(f"owner {o['name']}: say whether the partner is a general partner (general_partner), "
                             "which decides self-employment earnings (box 14, code A)")
        for field in ("guaranteed_payments_services", "guaranteed_payments_capital",
                      "distributions", "property_distributions"):
            if field in o and _d(o[field], f"owner {o['name']} {field}") < 0:
                raise ValueError(f"owner {o['name']}: {field} cannot be negative")
    if any("allocations" in o for o in owners):
        _allocations(case, owners)
    if any("holdings" in o for o in owners):
        return _holdings(case, owners)
    total = sum(_d(o["share"], "share") for o in owners)
    if total != 100:
        raise ValueError(f"the owners' shares add up to {total}%, not 100%")
    return owners


def _credit_parts(case: dict, owners: list[dict], closing, weights: list[Decimal], total: Decimal) -> dict:
    """The case's "k1_credits" (the entity's credits by Schedule K-1 code), split by share."""
    from .schedule_k1s import SCORP_CREDITS

    credits = case.get("k1_credits") or {}
    if not isinstance(credits, dict):
        raise ValueError('k1_credits takes the entity\'s credits by Schedule K-1 code, e.g. {"box15p": 1000}')
    allowed = set(SCORP_CREDITS.values()) if case["return"] == "1065" else set(SCORP_CREDITS)
    unknown = sorted(set(credits) - allowed)
    if unknown:
        form = "box 15 codes of Schedule K-1 (Form 1065)" if case["return"] == "1065" else "box 13 codes of Schedule K-1 (Form 1120-S)"
        raise ValueError(f"k1_credits: {unknown} are not {form} that the owner's return takes ({TODO})")
    out = {}
    for box, amount in credits.items():
        amount = _d(amount, f"k1_credits {box}")
        if amount < 0:
            raise ValueError(f"k1_credits {box}: a credit is zero or more")
        if not amount:
            continue
        if closing is not None:
            raise ValueError(f"k1_credits with a closing of the books (each part's credits) are not supported ({TODO})")
        if any("allocations" in o for o in owners):
            raise ValueError(f"k1_credits with special allocations (a credit follows the allocation of the expenditures "
                             f"or receipts it comes from) are not supported ({TODO})")
        out[box] = split(amount, weights, total)
    return out


def simulate(case: dict, kb: KnowledgeBase | None = None) -> dict:
    """Resolve the entity's return, build each owner's Schedule K-1 and resolve each owner's Form 1040 case.

    Returns {"entity": WorkProduct, "owners": [{"name", "share", "k1", "work_product"}]}."""
    from .pipeline import resolve   # the pipeline imports this module's callers, not this module

    kb = kb or load_knowledge()
    rt = str(case.get("return", ""))
    if rt == "1041":
        return _simulate_1041(case, kb)
    if rt not in ("1065", "1120S"):
        raise ValueError('a flow-through simulation is for a partnership ("return": "1065"), an S corporation '
                         '("return": "1120S") or an estate or trust ("return": "1041")')
    owners = _owners(case)
    year = int(case["tax_year"])
    entity_name = case.get("entity_name") or case.get("id") or ("partnership" if rt == "1065" else "S corporation")
    facts = dict(case.get("facts") or {})
    if rt == "1065":
        if "pship_guaranteed_payments" in facts:
            raise ValueError("give guaranteed payments on the owners (guaranteed_payments_services and "
                             "guaranteed_payments_capital), not as pship_guaranteed_payments")
        facts["pship_guaranteed_payments"] = sum(
            (_d(o.get("guaranteed_payments_services", 0), "guaranteed payments")
             + _d(o.get("guaranteed_payments_capital", 0), "guaranteed payments") for o in owners), Decimal(0))
    entity_case = {k: v for k, v in case.items() if k not in ("owners", "k1_credits")}
    entity_case["facts"] = facts
    entity = resolve(entity_case, kb)

    boxes = PARTNERSHIP_BOXES if rt == "1065" else S_CORPORATION_BOXES
    targets = sorted(set(boxes.values()) | ({"scorp_enpi_tax"} if rt == "1120S" else set()))
    v = Evaluation(kb.registry, year, {k: Fact.of(x) for k, x in facts.items()}).run(
        targets, guards=False).values
    missing = sorted(n for n in set(boxes.values()) if n not in v)
    out = {"entity": entity, "owners": [], "missing": missing}
    if missing:   # the entity's work product says what it needs; no K-1 is built from a partial Schedule K
        return out
    if "weight" in owners[0]:   # daily basis: share-days of the year's total
        weights = [o["weight"] for o in owners]
        total = Decimal(100 * ((datetime.date(year, 12, 31) - datetime.date(year, 1, 1)).days + 1))
    else:
        weights, total = [_d(o["share"], "share") for o in owners], Decimal(100)
    closing = case.get("closing_of_books")
    if rt == "1065" and (case.get("varying_interests") or {}).get("method") == "interim_closing":
        closing = case["varying_interests"]
    if closing is not None:
        parts = _closed_parts(case, owners, facts, v, boxes, kb, year)
    else:
        parts = {}
        for box, name in boxes.items():
            key = FOLLOWS.get(box, box)
            if any(key in (o.get("allocations") or {}) for o in owners):
                parts[box] = split(Decimal(v[name]), [_d(o["allocations"][key], key) for o in owners])
            else:
                parts[box] = split(Decimal(v[name]), weights, total)
    credit_parts = _credit_parts(case, owners, closing, weights, total)
    k1s = []
    for n, o in enumerate(owners):
        k1 = {box: parts[box][n] for box in boxes if box != "se_base"}
        k1.update({box: part[n] for box, part in credit_parts.items()})
        if rt == "1065":
            services = _d(o.get("guaranteed_payments_services", 0), "guaranteed payments")
            capital = _d(o.get("guaranteed_payments_capital", 0), "guaranteed payments")
            # Schedule K line 19a (money) and 19b (other property, at the partnership's adjusted basis) are each
            # partner's own; they go to box 19 codes A and C.
            k1.update(box4a=services, box4b=capital, box19a=_d(o.get("distributions", 0), "distributions"),
                      box19c=_d(o.get("property_distributions", 0), "property_distributions"))
            # Worksheet lines 3c and 4c: a general partner's share of line 3a and guaranteed payments; a limited
            # partner's guaranteed payments for services only.
            # Not for a partner that is an estate, a trust, a corporation, an exempt organization or an IRA.
            k1["box14a"] = (Decimal(0) if o.get("owner_type", "individual") != "individual"
                            else (parts["se_base"][n] + services + capital) if o["general_partner"] else services)
            # Schedule K lines 14b and 14c: each individual partner's share of the gross farming or fishing and gross
            # nonfarm income from self-employment (box 14 codes B and C); a limited partner's share is not
            # self-employment income (worksheet line 3c), which the instructions do not address for these lines.
            if o.get("owner_type", "individual") != "individual":
                k1["box14b"] = k1["box14c"] = Decimal(0)
            elif not o["general_partner"] and (k1["box14b"] or k1["box14c"]):
                raise ValueError(f"owner {o['name']}: Schedule K lines 14b and 14c for a limited partner are not "
                                 f"supported: the instructions give each individual partner's share, but a limited "
                                 f"partner's distributive share is not self-employment income ({TODO})")
            # A section 179 deduction (box 12) with box 14 code A: the K-1 says whether the partner is general.
            if k1["box12"] and o.get("owner_type", "individual") == "individual" and "general_partner" not in (o.get("k1") or {}):
                k1["general_partner"] = bool(o["general_partner"])
        k1 = {key: value for key, value in k1.items() if value or key == "general_partner"}
        extra = dict(o.get("k1") or {})
        clash = set(extra) & set(k1)
        if clash:
            raise ValueError(f"owner {o['name']}: {sorted(clash)} come from the entity's return, not the owner's k1")
        k1 = {("partnership" if rt == "1065" else "corporation"): entity_name, **k1, **extra}
        k1s.append(k1)
    entity.owner_k1s = [{"name": o["name"], "share": _item_g(o), "k1": k} for o, k in zip(owners, k1s)]
    for o, k1 in zip(owners, k1s):
        if o.get("owner_type", "individual") != "individual":
            out["owners"].append({"name": o["name"], "share": _item_g(o), "k1": k1, "work_product": None,
                                  "owner_type": o["owner_type"]})
            continue
        owner_case = copy.deepcopy(o.get("case") or {})
        if owner_case.get("tax_year", year) != year:
            raise ValueError(f"owner {o['name']}: the owner's case is for {owner_case['tax_year']}, the entity's for {year}")
        owner_case["tax_year"] = year
        owner_case.setdefault("id", f"{case.get('id', entity_name)}:{o['name']}")
        key = "partnership_k1s" if rt == "1065" else "s_corporation_k1s"
        owner_case[key] = list(owner_case.get(key) or []) + [k1]
        try:
            wp = resolve(owner_case, kb)
        except ValueError as exc:
            raise ValueError(f"owner {o['name']}: {exc}") from None
        out["owners"].append({"name": o["name"], "share": _item_g(o), "k1": k1, "work_product": wp})
    return out


def _simulate_1041(case: dict, kb: KnowledgeBase) -> dict:
    """An estate's or trust's return, each beneficiary's Schedule K-1 (Form 1041) by tier and class of income
    (fiduciary_k1), and each individual beneficiary's Form 1040 case with it in estate_trust_k1s."""
    from . import fiduciary_k1
    from .pipeline import resolve

    bens = fiduciary_k1.beneficiaries(case)
    year = int(case["tax_year"])
    name = case.get("entity_name") or case.get("id") or "estate or trust"
    facts = dict(case.get("facts") or {})
    if "fid_income_required" in facts or "fid_other_distributions" in facts:
        raise ValueError("give the distributions on the beneficiaries (income_required and other_amounts), not as "
                         "fid_income_required or fid_other_distributions")
    facts["fid_income_required"] = sum((b["income_required"] for b in bens), Decimal(0))
    facts["fid_other_distributions"] = sum((b["other_amounts"] for b in bens), Decimal(0))
    entity_case = {k: v for k, v in case.items() if k not in ("beneficiaries", "dni_classes", "depreciation",
                                                              "depletion", "amortization", "final_year",
                                                              "separate_shares",
                                                              "governing_instrument_allocates_classes")}
    entity_case["facts"] = facts
    wanted = ["fid_sch_b_line7", "fid_sch_a_line7"] + (["fid_line17", "fid_nol_generated"] if case.get("final_year")
                                                        is not None else [])
    v = Evaluation(kb.registry, year, {k: Fact.of(x) for k, x in facts.items()}).run(wanted, guards=False).values
    missing = sorted(n for n in wanted if n not in v)
    if missing:
        return {"entity": resolve(entity_case, kb), "owners": [], "missing": missing}
    v = {**v, **{k: facts.get(k, 0) for k in ("fid_adjusted_tax_exempt_interest", "fid_estate_tax_deduction",
                                              "fid_nol_deduction")}}
    rows = fiduciary_k1.allocate(case, v)
    if case.get("separate_shares") is not None:   # section 663(c): the deduction is figured share by share
        if "fid_separate_shares" in facts or "fid_separate_share_idd" in facts:
            raise ValueError("with separate_shares, the separate-share deduction is figured from the shares: don't "
                             "give fid_separate_shares or fid_separate_share_idd")
        facts["fid_separate_shares"] = True
        facts["fid_separate_share_idd"] = fiduciary_k1.separate_share_idd(case, v)
    entity = resolve(entity_case, kb)
    out = {"entity": entity, "owners": [], "missing": missing}
    dni = Decimal(str(v["fid_sch_b_line7"]))
    entity.owner_k1s = []
    for b, r in zip(bens, rows):
        share = (r["included"] * 100 / dni).quantize(Decimal("0.01"), ROUND_HALF_UP) if dni > 0 else Decimal(0)
        k1 = {"estate_or_trust": name, **{k: x for k, x in r["k1"].items() if x}}
        extra = dict(b.get("k1") or {})
        clash = set(extra) & (set(k1) | {"estate_or_trust"})
        if clash:
            raise ValueError(f"beneficiary {b['name']}: {sorted(clash)} come from the return, not the beneficiary's k1")
        k1.update(extra)
        entity.owner_k1s.append({"name": b["name"], "share": share, "k1": k1, "first_tier": r["first"],
                                 "second_tier": r["second"]})
        if b.get("owner_type", "individual") != "individual":
            out["owners"].append({"name": b["name"], "share": share, "k1": k1, "work_product": None,
                                  "owner_type": b["owner_type"]})
            continue
        own = copy.deepcopy(b.get("case") or {})
        if own.get("tax_year", year) != year:
            raise ValueError(f"beneficiary {b['name']}: the beneficiary's case is for {own['tax_year']}, the "
                             f"return's for {year}")
        own["tax_year"] = year
        own.setdefault("id", f"{case.get('id', name)}:{b['name']}")
        own["estate_trust_k1s"] = list(own.get("estate_trust_k1s") or []) + [k1]
        try:
            wp = resolve(own, kb)
        except ValueError as exc:
            raise ValueError(f"beneficiary {b['name']}: {exc}") from None
        out["owners"].append({"name": b["name"], "share": share, "k1": k1, "work_product": wp})
    return out


def _closed_parts(case: dict, owners: list[dict], facts: dict, v: dict, boxes: dict, kb: KnowledgeBase,
                  year: int) -> dict:
    """Each box split as two tax years: the first part's amount from first_part_facts, the second the rest, each by
    share-days within its part."""
    partnership = case["return"] == "1065"
    if partnership:
        if "closing_of_books" in case:
            raise ValueError("closing_of_books is for an S corporation's section 1377(a)(2) or qualifying disposition "
                             "election; a partnership's interim closing is given in varying_interests")
        c = case["varying_interests"]
    else:
        c = case["closing_of_books"]
        if not isinstance(c, dict):
            raise ValueError('closing_of_books must be an object with "election", "date" and "first_part_facts"')
        unknown = set(c) - {"election", "date", "first_part_facts"}
        if unknown or c.get("election") not in ("section_1377a2", "qualifying_disposition"):
            raise ValueError('closing_of_books takes "election" (section_1377a2 or qualifying_disposition), "date" and '
                             '"first_part_facts"')
    first, last = datetime.date(year, 1, 1), datetime.date(year, 12, 31)
    end = _date(c.get("date"), "closing_of_books date")
    if not first <= end < last:
        raise ValueError(f"the closing_of_books date must fall in {year} before December 31")
    if "weight" not in owners[0]:
        raise ValueError("closing_of_books needs the shareholders' holdings, which show the change in ownership")
    if not partnership and c["election"] == "section_1377a2" and not any(
            max(_date(h["to"], "to") for h in o["holdings"]) == end for o in owners):
        raise ValueError("a section 1377(a)(2) election is for a shareholder who terminates the entire interest: no "
                         "shareholder's holdings end on the closing_of_books date")
    if v.get("scorp_enpi_tax") or _d(facts.get("scorp_builtin_gains_tax", 0), "scorp_builtin_gains_tax"):
        raise ValueError("the excess net passive income tax or the built-in gains tax with a closing of the books is "
                         f"not figured ({TODO})")
    raw_pf = c.get("first_part_facts")
    if raw_pf is not None and not isinstance(raw_pf, dict):
        raise ValueError("first_part_facts must be an object of facts for the first segment")
    part_facts = dict(raw_pf or {})
    if partnership:
        total_gp = _d(facts.get("pship_guaranteed_payments", 0), "pship_guaranteed_payments")
        if total_gp > 0:
            if "pship_guaranteed_payments" not in part_facts:
                raise ValueError("varying_interests first_part_facts must give pship_guaranteed_payments "
                                 f"(the part of the year's {total_gp} guaranteed payments in the first segment)")
            part_gp = _d(part_facts["pship_guaranteed_payments"], "first_part_facts pship_guaranteed_payments")
            if not Decimal(0) <= part_gp <= total_gp:
                raise ValueError(f"first_part_facts pship_guaranteed_payments ({part_gp}) must be between 0 and the "
                                 f"year's total guaranteed payments ({total_gp})")
        elif "pship_guaranteed_payments" in part_facts and _d(
                part_facts["pship_guaranteed_payments"], "first_part_facts pship_guaranteed_payments") != 0:
            raise ValueError("first_part_facts pship_guaranteed_payments must be 0 when the partnership has no "
                             "guaranteed payments for the year")
    ev = Evaluation(kb.registry, year, {k: Fact.of(x) for k, x in part_facts.items()}).run(
        sorted(set(boxes.values())), guards=False)
    missing = sorted(n for n in set(boxes.values()) if n not in ev.values)
    if missing:
        raise ValueError(f"closing_of_books first_part_facts do not give {', '.join(missing)}")
    cut = (end - first).days + 1
    w1, w2 = [], []
    for o in owners:
        a = b = Decimal(0)
        shares1, shares2 = set(), set()
        for h in o["holdings"]:
            s, e = (_date(h["from"], "from") - first).days, (_date(h["to"], "to") - first).days + 1
            share = _d(h["share"], "share")
            a += share * max(0, min(e, cut) - s)
            b += share * max(0, e - max(s, cut))
            if s < cut:
                shares1.add(share)
            if e > cut:
                shares2.add(share)
        if partnership and (len(shares1) > 1 or len(shares2) > 1 or (a and a != max(shares1) * cut)
                            or (b and b != max(shares2) * ((last - first).days + 1 - cut))):
            raise ValueError(f"owner {o['name']}: under the interim closing method a partner's interest is constant "
                             f"within each segment; more than one variation is not figured ({TODO})")
        w1.append(a)
        w2.append(b)
    days = (last - first).days + 1
    out = {}
    for box, name in boxes.items():
        one = Decimal(ev.values[name])
        p1 = split(one, w1, Decimal(100 * cut))
        p2 = split(Decimal(v[name]) - one, w2, Decimal(100 * (days - cut)))
        out[box] = [x + y for x, y in zip(p1, p2)]
    return out


def _item_g(owner: dict) -> Decimal:
    """Item G: the stated share, or the day-weighted percentage to four places."""
    share = _d(owner["share"], "share")
    if "weight" not in owner:
        return share
    g = share.quantize(Decimal("0.0001"), ROUND_HALF_UP)
    return g.quantize(Decimal(1)) if g == g.to_integral_value() else g


def render_markdown(result: dict) -> str:
    parts = [result["entity"].to_markdown()]
    who = "Beneficiary" if result["entity"].meta.get("return") == "1041" else "Owner"
    for o in result["owners"]:
        if o["work_product"] is None:
            boxes = ", ".join(f"{k} {v}" for k, v in o["k1"].items() if k.startswith("box"))
            parts.append(f"\n\n---\n\n# {who}: {o['name']} ({o['share']}%, {o['owner_type'].replace('_', ' ')})\n\n"
                         f"Schedule K-1: {boxes}. The {who.lower()}'s own return is not figured here.")
            continue
        parts.append(f"\n\n---\n\n# {who}: {o['name']} ({o['share']}%)\n\n" + o["work_product"].to_markdown())
    return "".join(parts)


def to_dict(result: dict) -> dict[str, Any]:
    return {"entity": result["entity"].to_dict(), "missing": result["missing"],
            "owners": [{"name": o["name"], "share": str(o["share"]), "k1": {k: str(x) if isinstance(x, Decimal) else x
                                                                             for k, x in o["k1"].items()},
                        "work_product": o["work_product"].to_dict() if o["work_product"] else None,
                        **({"owner_type": o["owner_type"]} if "owner_type" in o else {})} for o in result["owners"]]}
