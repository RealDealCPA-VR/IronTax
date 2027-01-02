"""Schedule K-1 (Form 1041): a beneficiary's share of an estate's or trust's items on Form 1040 (TODO 13.18).

A case's ``estate_trust_k1s`` lists the K-1s, one entry each: {"estate_or_trust": name, box: amount, ...}. Following
the Instructions for Schedule K-1 (Form 1041) (2024-2026), the amounts are added to these lines:

    box1     taxable interest: Form 1040 line 2b (Schedule B line 1)
    box2a    ordinary dividends: Form 1040 line 3b (Schedule B line 5)
    box2b    qualified dividends: Form 1040 line 3a (at most box 2a)
    box3     net short-term capital gain: Schedule D line 5
    box4a    net long-term capital gain: Schedule D line 12
    box4b    28% rate gain: line 4 of the 28% Rate Gain Worksheet (part of box 4a)
    box4c    unrecaptured section 1250 gain: line 11 of the Unrecaptured Section 1250 Gain Worksheet (part of box 4a;
             line 11 is for estates and trusts, line 5 for partnerships and S corporations)
    box5     other portfolio and nonbusiness income (royalties, annuities, income in respect of a decedent):
             Schedule E line 33 column (f), nonpassive, and so on Form 8960 line 4a (box 14 code H adjusts any part
             that is not net investment income); it also asks EIC Worksheet 1, since it can include royalties
    box6     ordinary business income (a positive amount): Schedule E line 33 column (d) when passive, (f) when not
             (asked: material_participation). Passive income goes on Form 8582 line 2a (Part V), where it is net
             investment income and frees other passive losses; nonpassive income is not net investment income
             (asked: trading_business; true, a business of trading financial instruments or commodities, is refused
             by name)
    box7     net rental real estate income (a positive amount): Schedule E line 33 column (d), a rental activity and so
             passive: Form 8582 line 1a with active participation (Part IV), else line 2a (asked:
             active_participation, real_estate_professional; true, a nonpassive rental, is refused by name)
    box8     other rental income (a positive amount): Schedule E line 33 column (d), Form 8582 line 2a
             An estate or trust passes a loss to its beneficiaries only in its final year (box 11), so boxes 6-8 are
             income; their passive income also asks EIC Worksheet 1.
    box9     directly apportioned deductions (depreciation, depletion and amortization, codes A-C), an object of the
             trust's statement amounts by the box of the activity they belong to: {"box7": 1200}. Each is Schedule E
             line 33 column (c) or (e) (Form 8582 for a passive activity) against that activity, so it is netted
             with its box; more than the box's income would be a loss, which is refused by name
    box10    estate tax deduction on income in respect of a decedent: Schedule A line 16 (2026: line 17e), with the
             other itemized deductions
    box11a   excess deductions on termination, section 67(e) expenses (a positive amount): Schedule 1 line 24k, an
             adjustment to income, with the other adjustments (Form 8960 takes none of it unless stated as
             niit_investment_expenses)
    box11b   excess deductions on termination that are non-miscellaneous itemized deductions: "the applicable line
             of Schedule A", from the trust's statement, as an object by the Schedule A fact the line is:
             salt_income_or_sales_taxes (line 5a), salt_real_estate_taxes (5b), salt_personal_property_taxes (5c),
             other_deductible_taxes (6) or other_itemized_deductions (16; 2026: 17z); each is added to that line, where
             the SALT cap and the other limits apply (any other line is refused by name)
    box11c   short-term capital loss carryover on termination (a positive amount): Schedule D line 5, as a loss
    box11d   long-term capital loss carryover on termination (a positive amount): Schedule D line 12, as a loss, and
             line 5 of the 28% Rate Gain Worksheet and line 16 of the Unrecaptured Section 1250 Gain Worksheet
    box11e   NOL carryover on termination (a positive amount): Schedule 1 line 8a, with the NOL carried to the year
             (asked: nol_from_years_after_2017; false, a loss from before 2018 with its own 20-year period, is
             refused by name)
    box11f   ATNOL carryover on termination (a positive amount): Form 6251 line 2f, with the ATNOL carryovers
    box12a   adjustment for minimum tax purposes (signed): Form 6251 line 2j, with the other AMT adjustments
    box12b-f the parts of code A attributable to qualified dividends, net short- and long-term capital gain,
             unrecaptured section 1250 gain and 28% rate gain (signed): they refigure the capital gains for Form 6251
             Part III (Instructions for Form 6251, lines 13-15, statement 3), so they set amt_gains_refigured, which
             IronTax reports as not implemented when the AMT is figured; shown on the K-1's row
    box12g   accelerated depreciation, box12h depletion, box12i amortization (signed): the applicable line of Form 6251
             (lines 2d, 2l, 2o, 2q, 2r, 2t or 3), which IronTax takes with the other AMT adjustments; they are not part
             of code A
    box12j   exclusion items: information for next year's Form 8801 (asked there, with the other exclusion items),
             shown on the K-1's row
    box13a   credit for estimated taxes: a payment of estimated tax (Form 1040 line 26) made on January 15 of the next
             year, the fourth Form 2210 due date, so it joins estimated_payments and est_payment_q4
    box13b   backup withholding: Form 1040 line 25c, with the federal income tax withheld
    box14i   section 199A information, an object: amount (the qualified business income or loss, signed), w2_wages,
             ubia and sstb for the trade or business (used when it is the return's only one), and
             section_199a_dividends (Form 8995 line 6, with the qualified REIT dividends); amount joins k1_qbi
    box13c-t credits whose Form 3800 Part III line the instructions name ("If your only source for the credit is a
             pass-through entity, such as an estate or trust, you can report the amount directly on Form 3800, Part
             III, line ..."): codes C (line 4d) and H (4c; 2026: 4z) are specified credits (gbc_specified_current);
             D (1b), E (1gg), L (1q), S (1cc) and T (1u) are not (gbc_current_nonpassive). Asked:
             credits_from_passive_activity; true sends them to Form 8582-CR (rule fed.ind.form_8582cr): code C to
             line 3a (Part IV), or line 2a (Part III) when low_income_housing_before_1990, the others
             to line 1a when active_participation is true and passive_credits_from_rental_real_estate (Part II),
             else line 4a. Codes F, G, I-K, M-R and ZZ, whose line
             depends on their source form or the trust's statement, are refused by name
    box14a   tax-exempt interest: Form 1040 line 2a (page 2 of the K-1), with the other tax-exempt interest
    box14b   foreign taxes: Schedule 3 line 1 (the foreign tax credit) or Schedule A line 6. The credit needs Form
             1116's categories of income, which the K-1 does not give, so box14b is accepted only with
             foreign_taxes_given_on_return: true, saying the taxes are on the return's Form 1116 lines
             (ftc_passive_taxes, ftc_general_taxes), in the credit taken without Form 1116 or with the deducted
             taxes; shown on the K-1's row
    box14e   net investment income: Form 4952 line 4a, with the K-1 investment income
    box14f   gross farming and fishing income (part of box 6): Schedule E line 42, information for the Form 2210
             farmer or fisherman test (farmer_or_fisherman_2210f); shown on the K-1's row
    box14h   net investment income tax adjustment, when positive: Form 8960 line 7, which also increases MAGI on
             line 13 (a negative amount, with its MAGI adjustment from the trust's statement, is refused by name)

The amounts are positive (box 12 codes A and G-I are signed). Every other box is refused by name: 11 codes other than A-F, 12 codes other than A-J, 13 codes F, G, I-K, M-R and ZZ, and 14 other than codes A, B, E, F, H and I.
"""

from __future__ import annotations

from decimal import Decimal

from .money import D

TODO = "TODO 13.18"
# Box -> the fact its amount is added to.
BOXES = {"box5": "estate_trust_income", "box1": "taxable_interest", "box2a": "ordinary_dividends", "box2b": "qualified_dividends",
         "box3": "schedule_d_line5", "box4a": "schedule_d_line12", "box4b": "collectibles_gain_reported",
         "box4c": "unrecaptured_1250_reported", "box10": "other_itemized_deductions", "box12a": "amt_other_adjustments", "box12g": "amt_other_adjustments",
         "box12h": "amt_other_adjustments", "box12i": "amt_other_adjustments", "box13a": "estimated_payments", "box13b": "federal_withholding", "box14a": "tax_exempt_interest",
         "box14e": "f4952_k1_line4a", "box14h": "f8960_k1_1041_adjustment",
         "box11a": "other_adjustments", "box11c": "schedule_d_line5", "box11d": "schedule_d_line12", "box11e": "nol_carryover",
         "box11f": "amt_atnol_carryover"}
# Boxes whose amount is a loss on its line.
LOSSES = ("box11c", "box11d")
REFUSED = {
    "box9": "box 9 by code (give box9 as an object of the deductions by the box of their activity, box5-box8)",
    "box11": "box 11 codes other than A-F", "box12": "box 12 codes other than A-J",
    "box13": "box 13 codes F, G, I-K, M-R and ZZ (credits whose Form 3800 line depends on their source form or the trust's statement)", "box14": "box 14 other than codes A, B, E, F, H and I (other information)",
}
# Box 11 code B: the Schedule A lines the trust's statement can name.
SCHEDULE_A = ("salt_income_or_sales_taxes", "salt_real_estate_taxes", "salt_personal_property_taxes",
              "other_deductible_taxes", "other_itemized_deductions")
# Box 13: credits by the Form 3800 Part III line the beneficiary instructions give (line 4: specified credits).
CREDITS = {"box13c": "gbc_specified_current", "box13h": "gbc_specified_current", "box13d": "gbc_current_nonpassive",
           "box13e": "gbc_current_nonpassive", "box13l": "gbc_current_nonpassive", "box13s": "gbc_current_nonpassive",
           "box13t": "gbc_current_nonpassive"}
# Box 12 codes B-F: the capital gain parts of code A (Form 6251 Part III refigured).
AMT_GAIN_PARTS = ("box12b", "box12c", "box12d", "box12e", "box12f")
# Boxes 6-8: business and rental income, placed by whether it is passive.
ACTIVITY = ("box6", "box7", "box8")
FLAGS = ("nol_from_years_after_2017", "material_participation", "trading_business", "active_participation",
         "real_estate_professional", "foreign_taxes_given_on_return", "credits_from_passive_activity",
         "low_income_housing_before_1990", "passive_credits_from_rental_real_estate")
ASK = {"material_participation": "you materially participated in the trade or business in box 6",
       "trading_business": "the box 6 trade or business is trading in financial instruments or commodities",
       "active_participation": "you actively participated in the rental real estate in box 7",
       "real_estate_professional": "you qualified as a real estate professional and materially participated in the "
                                   "rental real estate in box 7",
       "credits_from_passive_activity": "the box 13 credits come from a passive activity of yours",
       "low_income_housing_before_1990": "the box 13 code C low-income housing credit is for property placed in "
                                         "service, or an interest in the estate or trust acquired, before 1990 "
                                         "(Form 8582-CR line 2, Part III)",
       "passive_credits_from_rental_real_estate": "the passive box 13 credits come from the rental real estate in "
                                                  "which you actively participated (Form 8582-CR line 1)",
       "foreign_taxes_given_on_return": "the box 14 code B foreign taxes are given on the return's Form 1116 lines "
                                        "(ftc_passive_taxes, ftc_general_taxes), in the credit taken without Form 1116 "
                                        "or with the deducted taxes"}
FACTS = tuple(dict.fromkeys(BOXES.values())) + ("beneficiary_lt_loss_carryover", "est_payment_q4",
                                                "k1_nonpassive_income", "f8582_line1a", "f8582_line2a", "k1_qbi",
                                                "qualified_reit_ptp_income", "gbc_specified_current",
                                                "gbc_current_nonpassive", "f8582cr_line1a_other",
                                                "f8582cr_line1a_specified", "f8582cr_line3a_other",
                                                "f8582cr_line2a_other", "f8582cr_line2a_specified",
                                                "f8582cr_line3a_specified", "f8582cr_line4a_other",
                                                "f8582cr_line4a_specified") + SCHEDULE_A[:4]
QBI_KEYS = ("amount", "w2_wages", "ubia", "sstb", "section_199a_dividends")
ACCEPTED = set(BOXES) | set(ACTIVITY) | set(CREDITS) | set(AMT_GAIN_PARTS) | set(FLAGS) | {
    "estate_or_trust", "box9", "box11b", "box12j", "box14b", "box14f", "box14i"}


def _flag(k1: dict, key: str, what: str) -> bool:
    if not isinstance(k1.get(key), bool):
        raise ValueError(f"{what}: say whether {ASK[key]} ({key}: true or false)")
    return k1[key]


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


def prepare(k1s: list, year: int) -> dict:
    """The facts the K-1s add to, and one row per K-1."""
    if not isinstance(k1s, list):
        raise ValueError("estate_trust_k1s must be a list of Schedule K-1 (Form 1041) entries")
    if not 2024 <= int(year) <= 2026:
        raise ValueError(f"Schedule K-1 (Form 1041) is supported for 2024-2026, not {year}")
    facts = {name: Decimal(0) for name in FACTS}
    rows, passive, qbi, gains_refigured = [], Decimal(0), [], False
    for n, k1 in enumerate(k1s, 1):
        if not isinstance(k1, dict):
            raise ValueError(f"estate_trust_k1s entry {n} must be an object")
        name = k1.get("estate_or_trust")
        if not name:
            raise ValueError(f"estate_trust_k1s entry {n} needs estate_or_trust, the name of the estate or trust")
        what = f"Schedule K-1 (Form 1041) {n} ({name})"
        for key in k1:
            if key in ACCEPTED:
                continue
            # box11a, box13a, box14 ... : the longest refused box the key starts with
            base = next((b for b in sorted(REFUSED, key=len, reverse=True) if key.startswith(b)), None)
            if base:
                raise ValueError(f"{what}: {REFUSED[base]} is not supported ({TODO})")
            raise ValueError(f"{what}: unknown key {key!r}; valid keys: {sorted(ACCEPTED)}")
        a = {box: _d(k1.get(box, 0), f"{what} {box}") for box in BOXES}
        for box, value in a.items():
            if box in ("box12a", "box12g", "box12h", "box12i"):   # signed
                continue
            if value < 0 and box == "box14h":
                raise ValueError(f"{what}: a negative net investment income tax adjustment (box 14 code H) comes with the "
                                 f"trust's statement of the MAGI adjustment it needs, which is not supported ({TODO})")
            if value < 0:
                raise ValueError(f"{what}: {box} can't be negative")
        if a["box2b"] > a["box2a"]:
            raise ValueError(f"{what}: qualified dividends (box 2b) are part of the ordinary dividends (box 2a)")
        if a["box4b"] + a["box4c"] > a["box4a"]:
            raise ValueError(f"{what}: the 28% rate gain (box 4b) and unrecaptured section 1250 gain (box 4c) are "
                             "part of the net long-term capital gain (box 4a)")
        if a["box11e"]:
            after_2017 = k1.get("nol_from_years_after_2017")
            if not isinstance(after_2017, bool):
                raise ValueError(f"{what}: say whether the NOL carryover (box 11 code E) arose in tax years beginning "
                                 "after 2017 (nol_from_years_after_2017: true or false)")
            if not after_2017:
                raise ValueError(f"{what}: an NOL carryover (box 11 code E) from a tax year before 2018 has its own "
                                 f"20-year period, which the K-1 does not give; it is not supported ({TODO})")
        act = {box: _d(k1.get(box, 0), f"{what} {box}") for box in ACTIVITY}
        for box, value in act.items():
            if value < 0:
                raise ValueError(f"{what}: {box} can't be negative: an estate or trust passes a loss to its beneficiaries "
                                 "only in its final year (box 11)")
        box9 = k1.get("box9")
        if box9 is not None:
            if not isinstance(box9, dict):
                raise ValueError(f"{what}: box9 must be an object of the directly apportioned deductions by the box of "
                                 "their activity (box5, box6, box7 or box8)")
            for box, amount in box9.items():
                if box not in ("box5",) + ACTIVITY:
                    raise ValueError(f"{what}: box9 {box!r}: directly apportioned deductions belong to an activity in "
                                     "box5, box6, box7 or box8")
                d = _d(amount, f"{what} box9 {box}")
                if d < 0:
                    raise ValueError(f"{what}: box9 {box} can't be negative")
                income = a["box5"] if box == "box5" else act[box]
                if d > income:
                    raise ValueError(f"{what}: the box 9 deductions for {box} are more than its income: the activity's "
                                     f"loss (on Form 8582 when passive) is not supported ({TODO})")
                if box == "box5":
                    a["box5"] -= d
                else:
                    act[box] -= d
        if act["box6"]:
            if not _flag(k1, "material_participation", what):
                facts["f8582_line2a"] += act["box6"]
                passive += act["box6"]
            elif _flag(k1, "trading_business", what):
                raise ValueError(f"{what}: nonpassive income from a business of trading financial instruments or "
                                 f"commodities (box 6) is net investment income on Form 8960 line 4c, which is not "
                                 f"figured for a trust's K-1 ({TODO})")
            else:
                facts["k1_nonpassive_income"] += act["box6"]
        if act["box7"]:
            if _flag(k1, "real_estate_professional", what):
                raise ValueError(f"{what}: a real estate professional's nonpassive rental real estate income (box 7) "
                                 f"is not supported ({TODO})")
            facts["f8582_line1a" if _flag(k1, "active_participation", what) else "f8582_line2a"] += act["box7"]
            passive += act["box7"]
        facts["f8582_line2a"] += act["box8"]
        passive += act["box8"]
        a.update(act)
        for flag in ("active_participation", "passive_credits_from_rental_real_estate"):
            if flag in k1 and not isinstance(k1[flag], bool):
                raise ValueError(f"{what}: say whether {ASK[flag]} ({flag}: true or false)")
        credits = {box: _d(k1.get(box, 0), f"{what} {box}") for box in CREDITS}
        if any(v < 0 for v in credits.values()):
            raise ValueError(f"{what}: box 13 credits can't be negative (recapture is code R)")
        if any(credits.values()):
            to = {}
            if _flag(k1, "credits_from_passive_activity", what):
                # Form 8582-CR: line 3a (Part IV) for the low-income housing credit, line 1a (Part II) for rental real
                # estate with active participation, line 4a for all other passive activity credits.
                hl = "2a" if credits["box13c"] and _flag(k1, "low_income_housing_before_1990", what) else "3a"
                general_passive = any(v for b, v in credits.items() if b != "box13c")
                line = "4a"
                if general_passive:
                    if k1.get("passive_credits_from_rental_real_estate") is True:
                        line = "1a" if _flag(k1, "active_participation", what) else "4a"
                    elif k1.get("active_participation") is True:
                        line = "1a" if _flag(k1, "passive_credits_from_rental_real_estate", what) else "4a"
                to = {b: {"gbc_current_nonpassive": f"f8582cr_line{hl if b == 'box13c' else line}_other",
                          "gbc_specified_current": f"f8582cr_line{hl if b == 'box13c' else line}_specified"}[fact]
                      for b, fact in CREDITS.items()}
            for box, value in credits.items():
                facts[to.get(box, CREDITS[box])] += value
            a.update({box: value for box, value in credits.items() if value})
        b11 = k1.get("box11b")
        if b11 is not None:
            if not isinstance(b11, dict):
                raise ValueError(f"{what}: box11b must be an object of the trust's statement amounts by Schedule A line: "
                                 f"{', '.join(SCHEDULE_A)}")
            for line, amount in b11.items():
                if line not in SCHEDULE_A:
                    raise ValueError(f"{what}: box11b {line!r}: excess deductions on termination on a Schedule A line other "
                                     f"than {', '.join(SCHEDULE_A)} are not supported ({TODO})")
                d = _d(amount, f"{what} box11b {line}")
                if d < 0:
                    raise ValueError(f"{what}: box11b {line} can't be negative")
                facts[line] += d
        q = k1.get("box14i")
        if q is not None:
            if not isinstance(q, dict):
                raise ValueError(f"{what}: box14i (section 199A information) must be an object with amount, w2_wages, "
                                 "ubia, sstb and section_199a_dividends")
            for key in q:
                if key not in QBI_KEYS:
                    raise ValueError(f"{what}: box14i {key} is not supported; give {', '.join(QBI_KEYS)} ({TODO})")
            for key in ("w2_wages", "ubia", "section_199a_dividends"):
                if key in q and _d(q[key], f"{what} box14i {key}") < 0:
                    raise ValueError(f"{what}: box14i {key} can't be negative")
            if "sstb" in q and not isinstance(q["sstb"], bool):
                raise ValueError(f"{what}: box14i sstb must be true or false")
            facts["k1_qbi"] += _d(q.get("amount", 0), f"{what} box14i amount")
            facts["qualified_reit_ptp_income"] += _d(q.get("section_199a_dividends", 0), f"{what} box14i section_199a_dividends")
            if "amount" in q or any(k in q for k in ("w2_wages", "ubia", "sstb")):
                qbi.append(dict(q))
        for box, fact in BOXES.items():
            facts[fact] += -a[box] if box in LOSSES else a[box]
        facts["beneficiary_lt_loss_carryover"] += a["box11d"]
        facts["est_payment_q4"] += a["box13a"]
        row = {"estate_or_trust": name, **{box: value for box, value in a.items() if value}}
        if k1.get("box12j") is not None:
            row["box12j"] = _d(k1["box12j"], f"{what} box12j")   # exclusion items (signed): for next year's Form 8801
        for box in ("box14b", "box14f"):
            if k1.get(box) is not None:
                amount = _d(k1[box], f"{what} {box}")
                if amount < 0:
                    raise ValueError(f"{what}: {box} can't be negative")
                if amount and box == "box14b" and not _flag(k1, "foreign_taxes_given_on_return", what):
                    raise ValueError(f"{what}: the box 14 code B foreign taxes are credited on Form 1116 by category of "
                                     f"income, which the K-1 does not give: put them on the return's Form 1116 lines "
                                     f"(ftc_passive_taxes, ftc_general_taxes), in the credit taken without Form 1116, "
                                     f"or with the deducted taxes, and say so (foreign_taxes_given_on_return: true)")
                if amount:
                    row[box] = amount
        for box in AMT_GAIN_PARTS:
            if box in k1:
                part = _d(k1[box], f"{what} {box}")
                if part:
                    row[box] = part
                    gains_refigured = True
        rows.append(row)
    return {"facts": facts, "rows": rows, "passive": passive, "qbi": qbi, "amt_gains_refigured": gains_refigured}
