"""Schedule K-1 (Form 1120-S): the shareholder's stock and debt basis (Form 7203) and where each box goes.

A case's ``s_corporation_k1s`` is a list, one entry per K-1:

    corporation              name (for the report)
    beginning_stock_basis    Form 7203 line 1: stock basis at the beginning of the corporation's tax year (required)
    contributions            line 2: capital contributions and stock acquired during the year
    box1 ... box9            Schedule K-1 (Form 1120-S) boxes 1 (ordinary business income or loss), 2 (net rental
                             real estate), 3 (other net rental), 4 (interest), 5a and 5b (dividends), 6 (royalties),
                             7 (net short-term capital gain or loss), 8a (net long-term), 8b (collectibles 28%),
                             8c (unrecaptured section 1250 gain), 9 (net section 1231 gain or loss)
    box12a ... box12g        box 12 codes A-G, charitable contributions (positive amounts): Form 7203 line 42, then
                             Pub. 526 Worksheet 2 as for partnership box 13 codes A-G (qualified_farmer asked for
                             code G; property_basis_equals_amount for codes C-G, since a property contribution
                             adjusts stock basis by the property's adjusted basis: one that differs is refused)
    box12h                   box 12 code H, investment interest expense: Form 7203 line 43 (suspended as
                             investment_interest), then Form 4952 line 1
    box12i                   box 12 code I, deductions allocable to royalty income: Form 7203 line 45 (suspended
                             as royalty_deductions), then Schedule E line 19, as for partnership box 13 code I
    box12l                   box 12 code L, deductions allocable to portfolio income (other): Form 7203 line 45
                             (suspended as portfolio_other), then Schedule A line 16 (2026: line 17), as for
                             partnership box 13 code L (2024-2026)
    box17a, box17b           box 17 codes A and B, investment income and expenses: Form 4952 lines 4a and 5
    box11                    box 11, the section 179 deduction: Form 7203 line 41 (suspended as section_179), then
                             Form 4562 Part I and Schedule E line 28 column (j), as for partnership box 12 (2024-2025)
    box16a ... box16d        box 16 codes A (tax-exempt interest), B (other tax-exempt income), C (nondeductible
                             expenses) and D (distributions)
    box10c                   box 10 code C, the net gain or (loss) from section 1256 contracts: a gain on Form 7203
                             line 3i, a loss on line 40 (suspended as other_loss); then Form 6781 line 1
    box10e, box10f, box10g   box 10 codes E, F and G, the section 951A(a) inclusion (GILTI; net CFC tested income
                             from 2026), the subpart F inclusion (section 951(a)(1)(A)) and the section 951(a)(1)(B)
                             inclusion (the section 956 amount): Form 7203 line 3i, then Schedule 1 line 8o (E) or
                             8n (F and G: "subpart F income and its amount determined under section 956"), added to
                             any amount figured from the case's cfcs
    box10b_business_loss,    box 10 code B, involuntary conversions due to casualty or theft: the corporation's
    box10b_income_producing_loss, statement amounts for Form 4684 line 34 columns (b)(i), (b)(ii) and (c), as
    box10b_gain              positive amounts: the gain on Form 7203 line 3i, the losses on line 40 (suspended as
                             casualty_business_loss and casualty_income_loss); then as for partnership box 11 code B.
                             Code B is a net loss (a net gain is on Form 4797 line 3 of the corporation, so in
                             box 9): box10b_gain must be less than the losses
    box10s_short_term,       box 10 code S, non-portfolio capital gain (loss) (signed): added to box 7 and box 8a
    box10s_long_term         (Schedule D lines 5 and 12), as for partnership box 11 code S
    box10j, box10j_taxable   box 10 code J, recoveries of tax benefit items: on Schedule 1 line 8z "to the extent it
                             reduced your tax in the prior year" (box10j_taxable, required, at most box10j), as for
                             partnership box 11 code J; all of box10j is on Form 7203 line 3i
    box10k_gains,            box 10 code K, gambling gains and losses (positive amounts, from the corporation's
    box10k_losses            statement): gains on Form 7203 line 3i, losses on line 40 (suspended as gambling_losses);
                             then Schedule 1 line 8b and Schedule A, as for partnership box 11 code K (asked:
                             gambling_trade_or_business; true is refused by name)
    box15a, box15b, box15c   box 15 codes A-C, AMT items (signed): Form 6251 lines 2l, 2k and 2d, as for partnership
                             box 17 codes A-C (box17b_capital_or_section_1231 asked for code B)
    box16e                   box 16 code E, repayment of loans from shareholders: the repayments are figured from
                             the loans (Form 7203 line 19), so box16e must equal their total; a repayment of a
                             loan with reduced basis is then partly a return of basis and partly income
    box16f                   box 16 code F, foreign taxes paid or accrued: Form 7203 line 46 (suspended as
                             foreign_taxes); the credit comes from Schedule K-3 (asked: foreign_taxes_from_k3_given,
                             as for partnership box 21)
    loan                     a loan from the shareholder to the corporation (Form 7203 Part II, one column), or
                             a list of them: balance_begin (line 16), debt_basis_begin (line 21), advances (line
                             17), repayment (line 19), formal_note (true: a written note; false: an open
                             account), held_over_one_year (a formal note repaid with reduced basis; else the
                             K-1's note_held_over_one_year)
    prior_suspended          losses and deductions carried over from earlier years for lack of basis (Form 7203
                             Part III column (b)), under ordinary, rental_real_estate, other_rental, short_term,
                             long_term and section_1231
    prior_passive            unallowed passive losses from earlier years, as for partnership K-1s
    qbi                      box 17 code V: {"amount", "w2_wages", "ubia", "sstb"}
    wages_from_corporation   the shareholder's Form W-2 wages from this corporation (already in the return's
                             wages; used only for the reasonable compensation flag)

Asked only when they matter: material_participation (box 1 or box 9), trading_business, active_participation
(box 2), all_at_risk (a loss allowed after the basis limit), officer_services (box 16 code D: you performed
services for the corporation as an officer or employee), stock_held_over_one_year (a distribution in excess of
stock basis) and note_held_over_one_year (a repayment of a formal note with reduced basis).

Form 7203 (Rev. December 2022): stock basis is increased by income (Part I lines 3a-3k) and reduced by
distributions (line 6), then nondeductible expenses (lines 8a-9), then losses and deductions (line 11); a
distribution over stock basis is a capital gain on Form 8949 and Schedule D. Losses beyond stock basis reduce debt
basis (line 30); a net increase restores reduced debt basis first (line 23); a repayment of a loan with reduced
basis is partly gain (lines 25-26, 32-34): capital for a formal note (Form 8949), ordinary for an open account
(Form 4797 line 10, through the f4797_ordinary fact). Part III allocates the allowed losses pro rata
by class (columns (c) and (d)) and carries the rest forward (column (e)). The amounts then go to the return as the
Shareholder's Instructions say, through the same at-risk, passive (Form 8582) and line placement as partnership
K-1s (irontax.schedule_k1.place). S corporation income is not self-employment income.

Reasonable compensation: when an officer receives distributions and less in wages, the work product flags it for
review (Instructions for Form 1120-S, lines 7 and 8): it is not computed, because what is reasonable is a judgment.

Nondeductible expenses beyond stock and debt basis reduce debt basis to zero (line 28) and the rest is not carried
forward (Instructions for Form 7203, line 28); asked then: section_1367_1g_election (Item E; true is refused by name,
since the election changes the order and carries the excess forward).

With more than one loan (Regulations section 1.1367-2): the net increase restores first the reduced basis of
loans repaid in the year, then the other loans in proportion to their reductions (line 23); the line 28 and line 30
reductions are prorated by each loan's basis (line 27). Refused by name: a net increase too small to restore two or
more loans repaid in the year.

At risk (Form 6198): with all_at_risk false, at_risk gives the simplified computation's line 6 (adjusted basis on the
first day of the year, figured as the Instructions for Form 1120-S direct), line 7 (increases) and line 9 (decreases,
including amounts on line 6 not at risk), and prior_at_risk any box 1 loss the at-risk rules disallowed in earlier
years. Box 1 (after the basis limit, plus that prior loss) is limited to the amount at risk; the rest carries forward.
at_risk may add part_iii (Form 6198 Part III, as for partnerships). As for partnerships, Form 6198 with other boxes
is refused by name.

Not computed and refused by name: the Regulations section 1.1367-1(g) election, a basis limit that reduces
contributions under more than one box 12 code, and boxes 10 (other than codes B, C, E, F, K and S), 12 (other than codes A-I), 13, 14, 15 (other than codes
A-C), 17 (other than codes
A, B and V).
"""
from __future__ import annotations

from decimal import Decimal

from .schedule_k1 import ccf, fold_debt_financed_interest, CREDITS, MONEY as K1065_MONEY, _cents, _d, _flag, _pro_rata_cents, credits, fold_code_s, new_totals, part_iii, place

TODO = "TODO 13.16"
MONEY = ("box1", "box2", "box3", "box4", "box5a", "box5b", "box6", "box7", "box8a", "box8b", "box8c", "box9", "box10b_business_loss", "box10b_income_producing_loss",
         "box10b_gain", "box10c", "box10e", "box10f", "box10g", "box10k_gains", "box10j", "box10j_taxable", "box10s_short_term", "box10s_long_term", "box10k_losses", "box11", "box12a", "box12b", "box12c", "box12d", "box12e", "box12f", "box12g", "box12h", "box12i", "box12l", "box12ab", "box12ac", "box12ac_personal", "box15a", "box15b", "box15c", "box17a", "box17b", "box17c",
         "box16a", "box16b", "box16c", "box16d", "box16e", "box16f", "beginning_stock_basis", "contributions",
         "wages_from_corporation", "box17aa", "box17ab", "box17ac", "box17an", "box17aj",
         "box17q", "ccf_tax_and_interest")
BOOLS = ("material_participation", "trading_business", "active_participation", "all_at_risk", "officer_services",
         "rehabilitation_credit_period", "rehabilitation_transition_rule",
         "transferred_credit_bc_passive",
         "small_agri_biodiesel_statement", "passive_credits_from_rental_real_estate", "low_income_housing_before_1990",
         "qualified_farmer", "property_basis_equals_amount", "foreign_taxes_from_k3_given",
         "stock_held_over_one_year", "note_held_over_one_year", "section_1367_1g_election",
         "gambling_trade_or_business", "involuntary_conversion_passive", "tax_benefit_recovery_passive",
         "involuntary_conversion_gain_from_income_producing_property", "box17b_capital_or_section_1231",
         "credits_from_passive_activity", "research_credit_eligible_small_business", "form_8990_required")
OTHER = ("corporation", "loan", "prior_suspended", "prior_suspended_qbi", "prior_passive", "prior_passive_qbi", "qbi",
         "at_risk", "prior_at_risk", "prior_at_risk_qbi",
         "debt_financed_distribution_use", "rental_credit_f_form_3800_line", "rental_credit_g_form_3800_line",
         "creb_taxable_income", "transferred_credit_bc_form_3800_line")
AT_RISK = ("adjusted_basis_begin", "increases", "decreases", "part_iii")
LOAN_KEYS = ("balance_begin", "debt_basis_begin", "advances", "repayment", "formal_note", "held_over_one_year")
# Form 7203 Part III lines for the loss classes (the boxes that feed them use Schedule K-1 (Form 1120-S) numbers).
BOXES = {"ordinary": "box1", "rental_real_estate": "box2", "other_rental": "box3", "short_term": "box7",
         "long_term": "box8a", "section_1231": "box9", "other_loss": "box10c"}
# Schedule K-1 (Form 1120-S) box -> the Schedule K-1 (Form 1065) box with the same line on the return.
AS_1065 = {"box12ab": "box13ab", "box12l": "box13l", "box12ac_personal": "box13ac_personal", "box1": "box1", "box2": "box2", "box3": "box3", "box4": "box5", "box5a": "box6a", "box5b": "box6b",
           "box6": "box7", "box7": "box8", "box8a": "box9a", "box8b": "box9b", "box8c": "box9c", "box9": "box10", "box10c": "box11c",
           "box10k_gains": "box11k_gains", "box10k_losses": "box11k_losses", "box10b_gain": "box11b_gain",
           "box10j": "box11j", "box10j_taxable": "box11j_taxable",
           "box10b_business_loss": "box11b_business_loss", "box10b_income_producing_loss": "box11b_income_producing_loss",
           "box16a": "box18a", "box16f": "box21", "box17a": "box20a", "box17b": "box20b", "box17c": "box20d",
           "box15a": "box17a", "box15b": "box17b", "box15c": "box17c", "box11": "box12",
           **{f"box12{c}": f"box13{c}" for c in "abcdefghi"}}
# Box 13 credits: the same codes and Form 3800 lines as partnership box 15 (Instructions for Schedule K-1 (Form 1120-S)).
SCORP_CREDITS = {"box13" + box[5:]: box for box in (*CREDITS, "box15m", "box15o", "box15h", "box15ac", "box15f",
                                                    "box15g", "box15ap", "box15aq", "box15ar", "box15as", "box15at",
                                                    "box15au", "box15bc", "box15e")}
MONEY = MONEY + tuple(SCORP_CREDITS)
AS_1065.update(SCORP_CREDITS)
# Form 7203 line 42, charitable contributions: one class per box 12 code (named as for partnership box 13).
CONTRIBUTIONS = {f"contributions_{c}": f"box12{c}" for c in "abcdefg"}
# Form 7203 line 43, investment interest expense (box 12 code H).
# Form 7203 line 46, foreign taxes paid or accrued (box 16 code F).
# Form 7203 line 45, other deductions: deductions allocable to royalty income (box 12 code I) and the penalty on
# early withdrawal of savings (box 12 code AB, to Schedule 1 line 18) and box 12 code AC interest for personal
# purposes (only reducing basis; investment use joins box 12 code H: fold_debt_financed_interest).
# Form 7203 line 40, with the box 10 losses: gambling losses (box 10 code K).
DEDUCTIONS = {**CONTRIBUTIONS, "investment_interest": "box12h", "foreign_taxes": "box16f", "royalty_deductions": "box12i",
              "early_withdrawal_penalty": "box12ab", "personal_interest": "box12ac_personal", "portfolio_other": "box12l",
              "gambling_losses": "box10k_losses", "casualty_business_loss": "box10b_business_loss",
              "casualty_income_loss": "box10b_income_producing_loss", "section_179": "box11"}


def _pro_rata(wanted: dict, limit: Decimal) -> dict:
    """Allocate ``limit`` over ``wanted`` in proportion, rounded to cents without negative shares."""
    return _pro_rata_cents(wanted, limit)


def loans_of(k1: dict, what: str) -> list:
    """The K-1's loans (Form 7203 Part II columns): one dict or a list of dicts."""
    loans = k1.get("loan") or []
    loans = [loans] if isinstance(loans, dict) else loans
    if not isinstance(loans, list) or not all(isinstance(x, dict) for x in loans):
        raise ValueError(f"{what}: loan must be a loan or a list of loans")
    for loan in loans:
        for k in loan:
            if k not in LOAN_KEYS:
                raise ValueError(f"{what}: loan {k} is not supported ({TODO})")
    return loans


def _restore(cols: list, net: Decimal, what: str) -> None:
    """Form 7203 line 23 by column: the net increase restores reduced debt basis, first that of loans repaid in the
    year (enough to offset their gain: the whole reduction), then the others in proportion to their reductions, each
    at most to the face of the loan (Regulations section 1.1367-2(c))."""
    for c in cols:
        c["line23"] = Decimal(0)
    cut = {n: c["line16"] - c["line21"] for n, c in enumerate(cols)}
    repaid = [n for n, c in enumerate(cols) if c["line19"] and cut[n]]
    need = sum((cut[n] for n in repaid), Decimal(0))
    if 0 < net < need and len(repaid) > 1:
        raise ValueError(f"{what}: a net increase smaller than the reduced basis of two or more loans repaid in the "
                         f"year (Regulations section 1.1367-2(c)(2)) is not supported ({TODO})")
    for n in repaid:
        cols[n]["line23"] = min(cut[n], net)
    rest = net - sum((cols[n]["line23"] for n in repaid), Decimal(0))
    others = {n: cut[n] for n in cut if n not in repaid and cut[n]}
    if rest and others:
        for n, v in _pro_rata(others, rest).items():
            cols[n]["line23"] = v


def form_6198(k1: dict, a: dict, ordinary: Decimal, what: str) -> dict:
    """Form 6198 Parts I, II and IV for an S corporation shareholder with amounts not at risk: box 1 (after the basis
    limit, plus the ordinary loss the at-risk rules disallowed before) against the simplified amount at risk, lines
    6 + 7 - 9 as the shareholder gives them (Instructions for Form 6198)."""
    for key in ("box5", "box6a", "box7", "box8", "box9a", "box10", "box11b_gain", "box11c", "box11j", "box11k_gains", "box2",
                "box3", *(AS_1065[box] for box in DEDUCTIONS.values())):
        if a[key]:
            raise ValueError(f"{what}: Form 6198 with amounts other than box 1 ({key}) is not supported ({TODO})")
    prior_susp = k1.get("prior_suspended") or {}
    for cls, box in DEDUCTIONS.items():
        if _d(prior_susp.get(cls, 0), f"{what} prior_suspended {cls}"):
            raise ValueError(f"{what}: Form 6198 with amounts other than box 1 ({box}) is not supported ({TODO})")
    at = k1.get("at_risk")
    if not isinstance(at, dict) or set(at) - set(AT_RISK) or "adjusted_basis_begin" not in at:
        raise ValueError(f"{what}: some amounts are not at risk, so give at_risk {{\"adjusted_basis_begin\" (Form 6198 "
                         f"line 6), \"increases\" (line 7), \"decreases\" (line 9), and \"part_iii\" for Part III}}")
    v = {k: _d(at.get(k, 0), f"{what} at_risk {k}") for k in AT_RISK[:3]}
    if v["increases"] < 0 or v["decreases"] < 0:
        raise ValueError(f"{what}: at_risk increases and decreases are positive amounts")
    prior = _d(k1.get("prior_at_risk", 0), f"{what} prior_at_risk")
    if prior < 0:
        raise ValueError(f"{what}: prior_at_risk is a positive amount")
    line1 = ordinary - prior
    line6 = max(Decimal(0), v["adjusted_basis_begin"])
    line10b = max(Decimal(0), line6 + v["increases"] - v["decreases"])
    p3 = part_iii(at, line10b, what)
    line21 = max(line1, -p3["line20"]) if line1 < 0 else line1
    return {"line1": line1, "line5": line1, "line6": line6, "line7": v["increases"], "line9": v["decreases"],
            "line10b": line10b, **p3, "line21": line21, "carryforward": line21 - line1}


def form_7203(k1: dict, what: str = "K-1") -> dict:
    """Form 7203 Parts I-III for one S corporation K-1."""
    a = {k: _d(k1.get(k, 0), f"{what} {k}") for k in MONEY}
    for k in ("beginning_stock_basis", "contributions", "box4", "box5a", "box5b", "box6", "box16a", "box16b",
              "box16c", "box16d", "box16e", "wages_from_corporation", "box17a", "box17b", "box10b_gain", "box10e", "box10f", "box10g", "box10k_gains", "box10j", "box10j_taxable", *DEDUCTIONS.values()):
        if a[k] < 0:
            raise ValueError(f"{what}: {k} can't be negative")
    if a["box10b_gain"] and a["box10b_gain"] >= a["box10b_business_loss"] + a["box10b_income_producing_loss"]:
        raise ValueError(f"{what}: box 10 code B is a net loss from involuntary conversions (a net gain is on the "
                         f"corporation's Form 4797 line 3, so in box 9): box10b_gain must be less than the losses")
    prior = {k: _d(v, f"{what} prior_suspended {k}") for k, v in (k1.get("prior_suspended") or {}).items()}
    for k, v in prior.items():
        if (k not in BOXES and k not in DEDUCTIONS) or v < 0:
            raise ValueError(f"{what}: prior_suspended {k} must be one of {', '.join((*BOXES, *DEDUCTIONS))}, "
                             "as a positive amount")
    if any(a[f"box12{c}"] for c in "cdefg") and not _flag(k1, "property_basis_equals_amount", what):
        raise ValueError(f"{what}: a contribution of property (box 12 codes C-G) adjusts stock basis by the property's "
                         f"adjusted basis; one that differs from the amount deducted is not supported ({TODO})")
    loans = loans_of(k1, what)
    # Part I, lines 1-10.
    line3 = {"3a": max(Decimal(0), a["box1"]), "3b": max(Decimal(0), a["box2"]), "3c": max(Decimal(0), a["box3"]),
             "3d": a["box4"], "3e": a["box5a"], "3f": a["box6"],
             "3g": max(Decimal(0), a["box7"]) + max(Decimal(0), a["box8a"]), "3h": max(Decimal(0), a["box9"]),
             "3i": max(Decimal(0), a["box10c"]) + a["box10b_gain"] + a["box10e"] + a["box10f"] + a["box10g"] + a["box10k_gains"] + a["box10j"], "3k": a["box16a"] + a["box16b"]}
    line4 = sum(line3.values(), Decimal(0))
    line5 = a["beginning_stock_basis"] + a["contributions"] + line4
    line6 = a["box16d"]
    excess_distribution = max(Decimal(0), line6 - line5)
    line7 = max(Decimal(0), line5 - line6)
    line9 = a["box16c"]
    line10 = max(Decimal(0), line7 - line9)
    nondeductible_excess = max(Decimal(0), line9 - line7)
    # Part III columns (a) and (b).
    col_a = {c: max(Decimal(0), -a[box]) for c, box in BOXES.items()}
    col_a.update({c: a[box] for c, box in DEDUCTIONS.items()})
    col_b = {c: prior.get(c, Decimal(0)) for c in col_a}
    wanted = {c: col_a[c] + col_b[c] for c in col_a}
    # Part II, lines 16-27, one column per loan.
    cols = []
    for n, loan in enumerate(loans, 1):
        c = {"line16": _d(loan.get("balance_begin", 0), f"{what} loan {n} balance_begin"),
             "line17": _d(loan.get("advances", 0), f"{what} loan {n} advances"),
             "line19": _d(loan.get("repayment", 0), f"{what} loan {n} repayment")}
        c["line18"] = c["line16"] + c["line17"]
        c["line21"] = _d(loan.get("debt_basis_begin", loan.get("balance_begin", 0)), f"{what} loan {n} debt_basis_begin")
        if min(c["line16"], c["line17"], c["line19"], c["line21"]) < 0 or c["line21"] > c["line16"] or \
                c["line19"] > c["line18"]:
            raise ValueError(f"{what}: loan {n}: the amounts must be zero or more, debt_basis_begin at most "
                             "balance_begin, and the repayment at most the balance plus advances")
        cols.append(c)
    repaid = sum((c["line19"] for c in cols), Decimal(0))
    if a["box16e"] and a["box16e"] != repaid:
        raise ValueError(f"{what}: box 16 code E (repayment of loans from shareholders) is {a['box16e']}, but the "
                         f"loans' repayments (Form 7203 line 19) total {repaid}: give each loan with its repayment")
    net_increase = line4 - line6 - line9 - sum(col_a.values(), Decimal(0)) - sum(col_b.values(), Decimal(0))
    _restore(cols, max(Decimal(0), net_increase), what)
    for c in cols:
        c["line24"] = c["line21"] + c["line17"] + c["line23"]
        c["line26"] = min(c["line24"], _cents(c["line24"] / c["line18"] * c["line19"])) if c["line18"] else Decimal(0)
        c["line27"] = c["line24"] - c["line26"]
    total = lambda k: sum((c[k] for c in cols), Decimal(0))
    line16, line17, line18, line19, line21 = (total(k) for k in ("line16", "line17", "line18", "line19", "line21"))
    line23, line24, line26, line27 = (total(k) for k in ("line23", "line24", "line26", "line27"))
    if nondeductible_excess > line27 and _flag(k1, "section_1367_1g_election", what):
        raise ValueError(f"{what}: the Regulations section 1.1367-1(g) election (losses before nondeductible "
                         f"expenses, the excess carried forward) is not supported ({TODO})")
    # Line 28: the smaller of the nondeductible expenses over stock basis or line 27; the rest does not carry forward.
    line28 = min(nondeductible_excess, line27)
    line29 = max(Decimal(0), line27 - line28)
    # Part III columns (c), (d) and (e).
    col_c = _pro_rata(wanted, line10) if line10 else {c: Decimal(0) for c in wanted}
    rest = {c: wanted[c] - col_c[c] for c in wanted}
    col_d = _pro_rata(rest, line29) if line29 else {c: Decimal(0) for c in wanted}
    col_e = {c: wanted[c] - col_c[c] - col_d[c] for c in wanted}
    line11 = sum(col_c.values(), Decimal(0))
    line30 = sum(col_d.values(), Decimal(0))
    line15 = max(Decimal(0), line10 - line11 - line23)
    line31 = max(Decimal(0), line29 - line30)
    # Lines 28 and 30 are prorated to the loans by their bases (line 27); lines 31 and 34 by column.
    cut = _pro_rata({n: c["line27"] for n, c in enumerate(cols)}, line28 + line30) if cols else {}
    for n, c in enumerate(cols):
        c["line31"] = c["line27"] - cut[n]
        c["line34"] = c["line19"] - c["line26"]
        c["formal_note"] = loans[n].get("formal_note")
        c["held_over_one_year"] = loans[n].get("held_over_one_year")
    line34 = line19 - line26
    return {"line1": a["beginning_stock_basis"], "line2": a["contributions"], "line3": line3, "line4": line4,
            "line5": line5, "line6": line6, "excess_distribution": excess_distribution, "line7": line7,
            "line9": line9, "line10": line10, "line11": line11, "line12": line23, "line15": line15,
            "line16": line16, "line17": line17, "line18": line18, "line19": line19, "line21": line21,
            "line23": line23, "line24": line24, "line26": line26, "line27": line27, "line28": line28,
            "nondeductible_not_carried": nondeductible_excess - line28,
            "line29": line29, "line30": line30, "line31": line31, "line34": line34, "loans": cols,
            "column_a": col_a, "column_b": col_b, "column_c": col_c, "column_d": col_d, "column_e": col_e,
            "line42": {"a": sum((col_a[c] for c in CONTRIBUTIONS), Decimal(0)),
                       "c": sum((col_c[c] for c in CONTRIBUTIONS), Decimal(0)),
                       "d": sum((col_d[c] for c in CONTRIBUTIONS), Decimal(0))},
            "line43": {"a": col_a["investment_interest"], "c": col_c["investment_interest"],
                       "d": col_d["investment_interest"]},
            "line40": {k: col["other_loss"] + col["gambling_losses"] + col["casualty_business_loss"]
                       + col["casualty_income_loss"] for k, col in (("a", col_a), ("c", col_c), ("d", col_d))},
            "line41": {"a": col_a["section_179"], "c": col_c["section_179"], "d": col_d["section_179"]},
            "line45": {k: col["royalty_deductions"] + col["early_withdrawal_penalty"] + col["personal_interest"]
                       + col["portfolio_other"]
                       for k, col in (("a", col_a), ("c", col_c), ("d", col_d))},
            "line46": {"a": col_a["foreign_taxes"], "c": col_c["foreign_taxes"], "d": col_d["foreign_taxes"]},
            "allowed": {c: col_c[c] + col_d[c] for c in wanted}, "wanted": wanted}


def _sale(description: str, gain: Decimal, long_term: bool, year: int) -> dict:
    """A Form 8949 row (box C or F: not reported on Form 1099-B) for a gain Form 7203 sends to Form 8949."""
    return {"description": description, "date_acquired": "VARIOUS", "term": "long" if long_term else "short",
            "date_sold": f"{year}-12-31", "proceeds": str(gain), "cost": "0", "reported_on": "none",
            "digital_asset": False}


def prepare(k1s: list, year: int, totals: dict | None = None) -> dict:
    """S corporation K-1s -> per-K-1 Form 7203 rows, the Form 8949 sales Form 7203 sends there, the reasonable
    compensation flags, and the facts (added to ``totals``, which partnership K-1s may share)."""
    t = totals if totals is not None else new_totals()
    t["year"] = year
    rows, sales, flags = [], [], []
    for i, k1 in enumerate(k1s, 1):
        name = k1.get("corporation", "S corporation")
        what = f"S corporation K-1 {i} ({name})"
        for key in k1:
            if key not in MONEY + BOOLS + OTHER or key == "box12ac_personal":
                raise ValueError(f"{what}: {key} is not supported ({TODO})")
        if "beginning_stock_basis" not in k1:
            raise ValueError(f"{what}: beginning_stock_basis (Form 7203 line 1, the stock basis at the beginning of "
                             "the corporation's tax year) is required")
        k1, code_s_nii = fold_code_s(k1, what, ("box10s_short_term", "box10s_long_term", "box7", "box8a"))
        k1 = fold_debt_financed_interest(k1, what, "box12ac", "box12h")
        a7 = {k: _d(k1.get(k, 0), f"{what} {k}") for k in MONEY}
        if a7["box12l"] and year >= 2027:
            raise ValueError(f"{what}: box 12 code L (deductions, portfolio income (other)) is supported for "
                             f"2024-2026 (Schedule K-1 (Form 1120-S) instructions for {year} are not stored)")
        if a7["box5b"] > a7["box5a"]:
            raise ValueError(f"{what}: box5b (qualified dividends) can't exceed box5a")
        w = form_7203(k1, what)
        if w["excess_distribution"]:
            held = _flag(k1, "stock_held_over_one_year", what)
            sales.append(_sale(f"{name}: distributions in excess of stock basis (Form 7203 line 6)",
                               w["excess_distribution"], held, year))
        for n, c in enumerate(w["loans"], 1):
            if not c["line34"]:
                continue
            if not isinstance(c["formal_note"], bool):
                raise ValueError(f"{what}: loan formal_note must be given as true or false")
            if c["formal_note"]:
                held = c["held_over_one_year"] if isinstance(c["held_over_one_year"], bool) else \
                    _flag(k1, "note_held_over_one_year", what)
                label = "" if len(w["loans"]) == 1 else f" {n}"
                sales.append(_sale(f"{name}: repayment of loan{label} with reduced basis (Form 7203 line 34)",
                                   c["line34"], held, year))
            else:   # Instructions for Form 7203, line 34: an open account gives ordinary gain on Form 4797
                t["facts"]["f4797_ordinary"] += c["line34"]
        a = {k: Decimal(0) for k in K1065_MONEY}
        for box, same in AS_1065.items():
            a[same] = a7[box]

        def at_risk_rule(net, loss_allowed, other_ded=Decimal(0), k1=k1, a=a, what=what):
            # At risk (section 465, Form 6198): applies to the losses the basis limit allows.
            if loss_allowed or _d(k1.get("prior_at_risk", 0), f"{what} prior_at_risk") or (other_ded and k1.get("all_at_risk") is False):
                if not _flag(k1, "all_at_risk", what):
                    for box in ("box10e", "box10f", "box10g"):
                        if a7[box]:
                            raise ValueError(f"{what}: Form 6198 with amounts other than box 1 ({box}) is not "
                                             f"supported ({TODO})")
                    return form_6198(k1, a, net["ordinary"], what)
                if "at_risk" in k1 or k1.get("prior_at_risk"):
                    raise ValueError(f"{what}: all_at_risk is true, so at_risk and prior_at_risk can't be given")
            elif "all_at_risk" in k1 and not isinstance(k1["all_at_risk"], bool):
                raise ValueError(f"{what}: all_at_risk must be given as true or false")
            return None
        placed = place(t, k1, what, a, w["allowed"], w["wanted"], at_risk_rule)
        placed["credits"] = {"box13" + b[5:]: v for b, v in credits(t["facts"], k1, a, what, year).items()}
        # Box 17 codes AA-AC: Form 8990 "if you are required to file Form 8990" (and its section 448(c) test).
        if (a7["box17aa"] or a7["box17ab"] or a7["box17ac"]) and _flag(k1, "form_8990_required", what):
            raise ValueError(f"{what}: box 17 codes AA, AB and AC are for Form 8990 (the business interest expense "
                             f"limit), which is not figured ({TODO})")
        ccf(t, k1, a7["box17q"], a7["ccf_tax_and_interest"], "box 17 code Q", what)
        # Box 17 code AN: farming and fishing income, information on Schedule E line 42 (the Form 2210-F test).
        if a7["box17an"] < 0:
            raise ValueError(f"{what}: box17an (farming and fishing income) can't be negative")
        t["gross_farming"] += a7["box17an"]
        t["facts"]["f8960_line5b"] -= code_s_nii   # code S gains of a nonpassive, non-trading business
        # Box 10 codes E, F and G: the section 951A(a), subpart F and section 951(a)(1)(B) inclusions, Schedule 1
        # lines 8o and 8n.
        t["facts"]["section_951a_inclusion"] += a7["box10e"]
        t["facts"]["section_951_inclusion"] += a7["box10f"] + a7["box10g"]
        if a7["box16d"] and _flag(k1, "officer_services", what) and a7["wages_from_corporation"] < a7["box16d"]:
            flags.append({"level": "review", "kind": "reasonable compensation",
                          "action": f"{name}: you received {a7['box16d']} of distributions and "
                                    f"{a7['wages_from_corporation']} of wages for services as an officer. "
                                    "Distributions and other payments by an S corporation to a corporate officer must "
                                    "be treated as wages to the extent they are reasonable compensation for services "
                                    "(Instructions for Form 1120-S, lines 7 and 8): a preparer must review whether "
                                    "the wages are reasonable."})
        # Form 8960 line 5c (Regulations section 1.1411-7) is not figured: the gain on stock of a corporation in
        # whose trade or business you materially participate stays net investment income, flagged for review when
        # the return owes the NIIT.
        line_5c = bool(w["excess_distribution"]) and k1.get("material_participation") is True
        rows.append({"corporation": name, "form_7203": w, **placed, "ending_stock_basis": w["line15"],
                     **({"line_5c_not_figured": w["excess_distribution"]} if line_5c else {}),
                     "ending_debt_basis": w["line31"],
                     "ending_loans": [{"balance_begin": c["line18"] - c["line19"], "debt_basis_begin": c["line31"],
                                       **({"formal_note": c["formal_note"] or c["line18"] - c["line19"] > 25000}
                                          if isinstance(c["formal_note"], bool) else {})}
                                      for c in w["loans"] if c["line18"] - c["line19"]],
                     "suspended": {c: v for c, v in w["column_e"].items() if v}})
    return {"rows": rows, "sales": sales, "flags": flags, "totals": t}

