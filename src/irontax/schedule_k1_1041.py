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
    box10    estate tax deduction on income in respect of a decedent: Schedule A line 16 (2026: line 17e), with the
             other itemized deductions
    box11c   short-term capital loss carryover on termination (a positive amount): Schedule D line 5, as a loss
    box11d   long-term capital loss carryover on termination (a positive amount): Schedule D line 12, as a loss, and
             line 5 of the 28% Rate Gain Worksheet and line 16 of the Unrecaptured Section 1250 Gain Worksheet
    box11e   NOL carryover on termination (a positive amount): Schedule 1 line 8a, with the NOL carried to the year
             (asked: nol_from_years_after_2017; false, a loss from before 2018 with its own 20-year period, is
             refused by name)
    box11f   ATNOL carryover on termination (a positive amount): Form 6251 line 2f, with the ATNOL carryovers
    box12a   adjustment for minimum tax purposes (signed): Form 6251 line 2j, with the other AMT adjustments; codes B-F
             (the parts of code A that are capital gain items) refigure Form 6251 Part III and are refused by name, as
             are codes G-J
    box13a   credit for estimated taxes: a payment of estimated tax (Form 1040 line 26) made on January 15 of the next
             year, the fourth Form 2210 due date, so it joins estimated_payments and est_payment_q4
    box13b   backup withholding: Form 1040 line 25c, with the federal income tax withheld
    box14h   net investment income tax adjustment, when positive: Form 8960 line 7, which also increases MAGI on
             line 13 (a negative amount, with its MAGI adjustment from the trust's statement, is refused by name)

The amounts are positive (box 12 code A is signed). Every other box is refused by name: 6-8 (business and rental income, which the passive activity rules may limit), 9,
11 codes A and B (excess deductions on termination), 12 other than code A, 13 other than codes A and B, and 14 other than code H.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

TODO = "TODO 13.18"
# Box -> the fact its amount is added to.
BOXES = {"box5": "estate_trust_income", "box1": "taxable_interest", "box2a": "ordinary_dividends", "box2b": "qualified_dividends",
         "box3": "schedule_d_line5", "box4a": "schedule_d_line12", "box4b": "collectibles_gain_reported",
         "box4c": "unrecaptured_1250_reported", "box10": "other_itemized_deductions", "box12a": "amt_other_adjustments", "box13a": "estimated_payments", "box13b": "federal_withholding", "box14h": "f8960_k1_1041_adjustment",
         "box11c": "schedule_d_line5", "box11d": "schedule_d_line12", "box11e": "nol_carryover",
         "box11f": "amt_atnol_carryover"}
# Boxes whose amount is a loss on its line.
LOSSES = ("box11c", "box11d")
REFUSED = {
    "box6": "box 6 (ordinary business income)", "box7": "box 7 (net rental real estate income)",
    "box8": "box 8 (other rental income)", "box9": "box 9 (directly apportioned deductions)",
    "box11": "box 11 codes A and B (excess deductions on termination)", "box12": "box 12 other than code A (alternative minimum tax items: codes B-F refigure Form 6251 Part III)",
    "box13": "box 13 (credits other than codes A and B, estimated taxes and backup withholding)", "box14": "box 14 other than code H (other information)",
}
FACTS = tuple(dict.fromkeys(BOXES.values())) + ("beneficiary_lt_loss_carryover", "est_payment_q4")


def _d(value, what: str) -> Decimal:
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{what} must be a number, not {value!r}") from None
    if not d.is_finite():
        raise ValueError(f"{what} must be a number, not {value!r}")
    return d


def prepare(k1s: list, year: int) -> dict:
    """The facts the K-1s add to, and one row per K-1."""
    if not isinstance(k1s, list):
        raise ValueError("estate_trust_k1s must be a list of Schedule K-1 (Form 1041) entries")
    if not 2024 <= int(year) <= 2026:
        raise ValueError(f"Schedule K-1 (Form 1041) is supported for 2024-2026, not {year}")
    facts = {name: Decimal(0) for name in FACTS}
    rows = []
    for n, k1 in enumerate(k1s, 1):
        if not isinstance(k1, dict):
            raise ValueError(f"estate_trust_k1s entry {n} must be an object")
        name = k1.get("estate_or_trust")
        if not name:
            raise ValueError(f"estate_trust_k1s entry {n} needs estate_or_trust, the name of the estate or trust")
        what = f"Schedule K-1 (Form 1041) {n} ({name})"
        for key in k1:
            if key in ("estate_or_trust", "nol_from_years_after_2017") or key in BOXES:
                continue
            # box11a, box13a, box14 ... : the longest refused box the key starts with
            base = next((b for b in sorted(REFUSED, key=len, reverse=True) if key.startswith(b)), None)
            if base:
                raise ValueError(f"{what}: {REFUSED[base]} is not supported ({TODO})")
            raise ValueError(f"{what}: unknown key {key!r}; the supported boxes are {', '.join(BOXES)}")
        a = {box: _d(k1.get(box, 0), f"{what} {box}") for box in BOXES}
        for box, value in a.items():
            if box == "box12a":   # signed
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
        for box, fact in BOXES.items():
            facts[fact] += -a[box] if box in LOSSES else a[box]
        facts["beneficiary_lt_loss_carryover"] += a["box11d"]
        facts["est_payment_q4"] += a["box13a"]
        rows.append({"estate_or_trust": name, **{box: value for box, value in a.items() if value}})
    return {"facts": facts, "rows": rows}
