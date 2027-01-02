"""Schedule K-1 (Form 1065): a partner's share of partnership items, limited by the partner's basis.

For each K-1 this module completes the Worksheet for Adjusting the Basis of a Partner's Interest in the
Partnership (Partner's Instructions for Schedule K-1 (Form 1065)): Part I (lines 1-11), the nondeductible
expenses of Part II (lines 12 and 14) and the pro rata allocation of losses and deductions to the remaining basis
(lines 15-18, section 704(d)); what basis does not allow is suspended and carried forward by category. It then
places each box where the Partner's Instructions say: boxes 1-4 on Schedule E Part II, box 5 on Form 1040 line 2b,
boxes 6a-6b on lines 3b and 3a, box 7 on Schedule E line 4, box 8 on Schedule D line 5, box 9a on line 12, box 9b
on the 28% Rate Gain Worksheet line 4, box 9c on the Unrecaptured Section 1250 Gain Worksheet line 5, box 10 on
Form 4797 line 2 and box 14 code A on Schedule SE.

Box 13 codes A-G (box13a ... box13g, positive amounts), charitable contributions, are deductions on worksheet line
15j, limited by basis with the other losses and deductions; what basis allows goes to Pub. 526 Worksheet 2 by its
AGI limit: code A (cash, 60%) on line 10, codes B and D (cash and noncash, 30%) on line 7, code C (noncash, 50%) on
line 9, code E (capital gain property to a 50% organization, 30%) on line 8, code F (capital gain property, 20%) on
line 6, and code G (qualified conservation contributions of property used in agriculture or livestock production)
on line 1 for a qualified farmer or rancher (asked: qualified_farmer), else line 2 (the 50% limit). They are not
passive activity deductions (Form 8582). Line 15j takes the K-1 amounts, as the worksheet directs; for property
(codes C-G) asked: property_basis_equals_amount (the partnership's statement shows the property's adjusted basis
equal to the amount deducted). Refused by name: property whose adjusted basis differs (the basis reduction then
follows the property's adjusted basis, which is not figured), and a basis limit that reduces contributions under
more than one code (worksheet line 15j is one line; how its allowed part divides among the codes is not given).

Box 13 code H (box13h), investment interest expense, is a deduction on worksheet line 15k, limited by basis like the
others (suspended as investment_interest); what basis allows goes to Form 4952 line 1 (fed.ind.form_4952, which then
asks line 4a). With amounts not at risk it is refused by name (Form 6198 line 4). Box 20 codes A and B (box20a,
box20b), investment income and investment expenses, go to Form 4952 lines 4a and 5 as the Partner's Instructions say
(f4952_k1_line4a, f4952_k1_line5); they do not change basis.

Box 13 code I (box13i), deductions allocable to royalty income, is a deduction on worksheet line 15l, limited by basis
(suspended as royalty_deductions); what basis allows goes on Schedule E line 19 against the box 7 royalties, outside
Form 8582 (Partner's Instructions, code I), and reduces the royalties in net investment income (Form 8960). With
amounts not at risk it is refused by name (Form 6198).
Box 13 code AB (box13ab), the penalty on early withdrawal of savings, is a deduction on worksheet line 15p (all other),
limited by basis (suspended as early_withdrawal_penalty); what basis allows goes on Schedule 1 line 18 (added to
other_adjustments). Box 13 code AE (box13ae), deductions allocable to portfolio income, "were formerly deductible by
individuals under section 67 subject to the 2% AGI floor" (the 2026 instructions: "For taxpayers other than
individuals, deduct..."): they reduce basis on worksheet line 15o (suspended as portfolio_deductions) and are deducted
nowhere. Box 13 code L (box13l), deductions allocable to portfolio income (other): "Generally, you should report these
amounts on Schedule A (Form 1040), line 16" (2024-2025). They reduce basis on worksheet line 15o too (suspended as
portfolio_other); what basis allows is added to other_itemized_deductions. They are outside Form 8582. The 2026 draft
says the code "doesn't apply to Form 1040 filers", so a 2026 amount is refused by name.

Box 13 code AC (box13ac), interest expense allocated to debt-financed distributions, "depends on your use of the
distributed debt proceeds" (asked: debt_financed_distribution_use). Used in an investment activity, it is reported on
Form 4952, so it joins box 13 code H (worksheet line 15k, Form 4952 line 1); used for personal purposes it "is
generally not deductible", so it only reduces basis (worksheet line 15p, suspended as personal_interest); used in a
trade or business (Schedule E line 28, with the material participation and Form 8582 rules) it is refused by name.
Box 13 code AD (box13ad), interest expense on a working interest in oil or gas: without material participation it
"is investment interest expense and should be reported on Form 4952", so it joins code H; with material
participation (Schedule E line 28, column (i)) it is refused by name.

Box 11 code C (box11c), the net gain or (loss) from section 1256 contracts, goes on Form 6781 line 1 (Partner's
Instructions, code C; rule fed.ind.form_6781 splits it 40% short-term, 60% long-term): a gain increases basis
(worksheet line 4k), a loss is limited by basis with the other losses (line 15h, suspended as other_loss). It is not a
passive activity amount. With amounts not at risk it is refused by name (Form 6198).

Box 13 code N (box13n), educational assistance benefits: "deduct your educational assistance benefits on a separate
line of Schedule E (Form 1040), line 28, up to the $5,250 limitation" (rule fed.ind.schedule_e_partnerships takes the
limit). They reduce basis on worksheet line 15p (all other; suspended as educational_assistance), and what basis
allows is k1_educational_assistance. From a passive activity (Form 8582) they are refused by name. The excess over the
limit "you may be able to use ... on Form 8863": give it with the case's students.

Box 13 code M (box13m), amounts paid for medical insurance: "On Schedule 1 (Form 1040), line 17, you may be allowed to
deduct such amounts"; added to f7206_premiums (Form 7206 line 1), whose rule puts what line 14 does not deduct on
Schedule A line 1. It does not change basis.

Box 13 code R, pensions and IRAs, payments the partnership made on your behalf: box13r_ira, to your traditional
IRA, "See the instructions for Schedule 1 (Form 1040), line 20, to figure your IRA deduction" (added to
ira_contributions_you, the IRA Deduction Worksheet line 11a, whose limits then apply); box13r_plan, to a qualified
plan, SEP or SIMPLE IRA plan ("Enter payments ... on Schedule 1 (Form 1040), line 16"), is refused by name, since
the deduction limit for a partner's own plan contributions comes from box 14 code A earnings, which the
self-employed plan worksheet (fed.ind.self_employed_plan, a Schedule C or F business) does not take. Neither changes
basis.

Box 11 code R (box11r), specially allocated ordinary gain: "Report this amount on Form 4797, Part II, line 10" (2026:
line 11; added to f4797_ordinary), and it increases basis (worksheet line 4k). With material participation it is
nonpassive, and outside a trading business it comes out of net investment income on Form 8960 line 5b; a passive gain
(Form 8582) and a loss (limited by basis) are refused by name. Box 11 code L (box11l), "Any income, gain, or loss to the
partnership from a distribution under section 751(b)", goes to the same line and is treated the same way.

Box 11 code Q (box11q_short_term, box11q_long_term), gain or loss on Fannie Mae or Freddie Mac qualified preferred
stock: "If the partner isn't a financial institution, report the gain or loss on Schedule D (Form 1040), line 5 or 12"
(the statement gives the dates, so the term), so it is added to box 8 or box 9a (asked: financial_institution; true,
Form 4797 under Rev. Proc. 2008-64, is refused by name).

Box 11 code E (box11e), cancellation of debt, is included in gross income on Schedule 1 line 8c (Partner's
Instructions, code E; added to other_income) and increases basis (worksheet line 4k). It is nonpassive income when
the debt was not allocable to passive activities when discharged (Instructions for Form 8582): asked
cod_debt_allocable_to_passive, and true is refused by name; asked cod_excluded_under_section_108, and an exclusion
(Form 982) is refused by name.

Box 11 code J (box11j), recoveries of tax benefit items: "Report this amount on Schedule 1 (Form 1040), line 8z,
to the extent it reduced your tax in the prior tax year" (Partner's Instructions, code J). box11j_taxable gives that
part (the tax benefit rule figured for the prior year; required with box11j, at most box11j) and is added to
other_income; all of box11j increases basis (worksheet line 4k). Asked tax_benefit_recovery_passive: a recovery of a
passive activity deduction (Form 8582) is refused by name.

Box 11 code K, gambling gains and losses, is given as box11k_gains and box11k_losses (positive amounts, from the
partnership's statement). When the partnership was not in the trade or business of gambling (asked:
gambling_trade_or_business), the
gains go on Schedule 1 line 8b and the losses on Schedule A (Partner's Instructions, code K; added to
gambling_winnings and gambling_losses, which fed.ind.schedule_a holds to the winnings and, from 2026, to 90%). The
gains increase basis (worksheet line 4k); the losses are limited by basis with the other box 11 losses (line 15h,
suspended as gambling_losses). When it was (and you materially participate), the gains go in Schedule E line 28
column (k) and the losses, to the extent of the gains (from 2026, "allowable" losses: 90%), in column (i):
k1_gambling_business_winnings and k1_gambling_business_losses, which fed.ind.schedule_e_partnerships nets; a passive
gambling business is refused by name.

Box 11 code B, involuntary conversions due to casualty or theft, is given as the partnership statement's amounts for
Form 4684 Part II line 34 (Partner's Instructions, code B): box11b_business_loss (column (b)(i), trade or business,
rental or royalty property), box11b_income_producing_loss (column (b)(ii)) and box11b_gain (column (c)), as positive
amounts. The gain increases basis (worksheet line 4k); the losses are limited by basis with the other box 11 losses
(line 15h, suspended as casualty_business_loss and casualty_income_loss). What basis allows joins the case's own
Section B on Form 4684 line 34 (irontax.casualty): lines 38a and 39 go to Form 4797, line 38b to Schedule A. Asked:
involuntary_conversion_passive (true is refused by name: Form 8582) and, with a gain,
involuntary_conversion_gain_from_income_producing_property (true is refused by name: the Form 8960 split of column
(c) is not given). A nonpassive, non-trading partner's line 34 gain and trade or business loss come out of net
investment income on Form 8960 line 5b. With amounts not at risk it is refused by name (Form 6198). The
information a partnership gives for personal-use property goes in the case's casualties.

Box 11 code S, non-portfolio capital gain (loss), is given as box11s_short_term and box11s_long_term (signed): the
totals go on Schedule D lines 5 and 12 (Partner's Instructions, code S), so they are added to box 8 and box 9a and
limited by basis with them (worksheet lines 4h-4i and 15e-15f). The owner is asked material_participation (false,
a passive activity, is refused by name) and trading_business; a non-trading owner's gains come out of net
investment income on Form 8960 line 5b. Refused by name: an amount of the opposite sign to box 8 or 9a, and a
non-trading owner's loss (its Form 8960 line 5b adjustment with the capital loss limit is not figured).

Box 17 codes A, B and C (box17a, box17b, box17c; signed), the post-1986 depreciation adjustment, the adjusted gain
or loss and the depletion adjustment (other than oil and gas), go on Form 6251 lines 2l, 2k and 2d (Partner's
Instructions, box 17): they are added to amt_other_adjustments and do not change basis. Refused by name, since the
adjustment then belongs on line 2m or 2n (Instructions for Form 6251, line 2l): a K-1 with a passive activity, one
whose losses basis limits or with amounts not at risk. Code B asks box17b_capital_or_section_1231 (the adjusted gain
or loss is on property whose gain or loss is capital or section 1231, which refigures Form 6251 Part III): true is
refused by name.

Box 19 code C (box19c), the partnership's adjusted basis in property other than money distributed to you, reduces
basis on worksheet line 8c (the partnership's adjusted basis, or if less your remaining outside basis); your basis in
the property is that amount (Partner's Instructions, code C; report the distribution on Form 7217). Asked:
liquidating_distribution (true is refused by name: the basis then follows the partnership interest). Refused by name:
property whose basis is more than the outside basis left after the cash and deemed distributions (lines 8a and 9c),
which section 732(c) allocates among the properties.

Box 19 code D (box19d; 2025 and later), deemed distributions of money from a net decrease in the partner's share of
liabilities, is worksheet line 9c, which is figured from item K1 (liabilities_begin, liabilities_end; lines 3d and 9b
are not given): box19d is accepted when it equals line 9c and refused otherwise, asking for the liabilities.

Box 20 code N (box20n), business interest expense, is information only: it was already deducted on another line of
the K-1 and is needed only when basis limits the losses (section 704(d)), where it is a separate loss class
(Regulations section 1.163(j)-6(h)); with basis-limited losses it is refused by name.

Box 20 codes V (box20v), unrelated business taxable income, and AY (box20ay), Form 8990 Schedule A for foreign
partners, are information for other partners: code V is "for a partner that's a tax-exempt organization", code AY for
partners that are foreign corporations or nonresident aliens. Codes AE (box20ae) and AF (box20af), excess taxable
income and excess business interest income, go on Form 8990 "if you're required to file Form 8990", and AG (box20ag),
gross receipts for section 448(c), serves its small business test: they are accepted as information when
form_8990_required is false, and refused by name when it is true (Form 8990 is not figured). Code AN (box20an), the
farming or fishing business's income and deductions, serves section 1301 farm income averaging (Schedule J): it is
information when farm_income_averaging is false; when it is true the return elects Schedule J (schedule_j_elected, rule
fed.ind.schedule_j) and the partner's share is part of the stated elected farm income (sj_elected_farm_income); code
AO (box20ao) is information a partner that is a PTP needs for the section 7704(c)(2) test. Code AQ (box20aq),
conservation reserve program payments: a partner who received social security retirement or disability benefits
(asked: social_security_benefits_received) subtracts them on Schedule SE line 1b, so they come off k1_se_earnings;
otherwise they are information. Code X (box20x), payment obligations such as guarantees and deficit restoration
obligations, shows "a payment obligation with respect to the partnership's liabilities" (the liability share is item
K); code AA (box20aa), section 704(c) information, covers items "included elsewhere in other income or deduction items
on Schedule K-1"; code AX (box20ax; box 15 code AX, box15ax, is the carbon oxide sequestration credit recapture:
"Report this amount on Form 8933, Part III", then Form 4255 line 2a column (h); box15ax_carryover, the part that
reduces a carryover (column (i)), is asked and refused by name when not 0, and the rest, column (j), is Schedule 2
line 1y "NEPE8933", f4255_8933_recapture), corporate alternative minimum tax, is for a corporate partner's adjusted
financial statement income. All three are information on an individual's return. Code AI (box20ai), interest and
additional tax on deferred compensation that fails section 409A, is reported "on Schedule 2 (Form 1040), Part II,
line 17h" (2026: line 13h); the income itself is already in box 4a or 4b. It is added to other_taxes. Code AJ
(box20aj), the statement of aggregate business income and deductions for the excess business loss limitation
(section 461(l), Form 461), is information: the Form 461 screen (fed.ind.schedule_e) already counts every business loss
the K-1s pass through and refuses by name when they could exceed the threshold. Code S (box20s; S corporation box
17 code Q), capital construction fund nonqualified withdrawals, is "taxed separately from your other gross income" with
interest, figured on an attached statement (Pub. 595) and included "on Schedule 2 (Form 1040), Part II, line 17z"
(2026: line 13z): the K-1 states that figure as ccf_tax_and_interest, which is added to other_taxes; without it the
withdrawal is refused by name.

Box 21 (box21), foreign taxes paid or accrued, reduces basis and is limited to it (worksheet line 15d, suspended as
foreign_taxes). The credit is figured from Schedule K-3, not from box 21 (Partner's Instructions, box 21), so
when box 21 is allowed the return asks foreign_taxes_from_k3_given: the K-3 amounts are in the Form 1116 lines (or
the credit taken without Form 1116, or the deduction) given for the return; false is refused by name. Refused by
name: foreign taxes the basis limit reduces or that were suspended in earlier years (how the K-3 amounts by
category are reduced or carried is not figured), and with amounts not at risk (Form 6198).

A foreign partnership's Schedule K-1 (Form 8865) is given the same way with "form": "8865": the Instructions for
Form 8865 place its boxes and codes as on Schedule K-1 (Form 1065) (international items on Schedules K-2 and K-3
are not figured).

A K-1 is a dict. Money keys (default 0): box1, box2, box3, box4a, box4b, box5, box6a, box6b, box7, box8, box9a,
box9b, box9c, box10, box11b_business_loss, box11b_income_producing_loss, box11b_gain, box11c (signed), box11e, box11k_gains,
box11k_losses, box11s_short_term, box11s_long_term, box14a, box17a, box17b, box17c (signed), box18a, box18b, box18c (as a positive amount), box19a, box21, contributions,
liabilities_begin, liabilities_end. beginning_basis is required. prior_suspended may give the losses suspended by
basis in earlier years (positive amounts) under ordinary, rental_real_estate, other_rental, short_term, long_term,
section_1231 and nondeductible. qbi (box 20 code Z) may give amount, w2_wages, ubia and sstb.

Asked only when they matter: material_participation (box 1 or box 10 not zero), trading_business (a nonpassive box
1 or box 10: a trade or business of trading financial instruments or commodities, whose income is net investment
income), box4b_net_investment_income (box 4b not zero), all_at_risk (a loss or deduction is allowed after the basis
limit) and active_participation (a box 2 rental real estate amount).

At risk (Form 6198): when all_at_risk is false, at_risk gives nonrecourse_begin and nonrecourse_end, the partner's
share of nonrecourse liabilities other than qualified nonrecourse financing (item K1), and prior_at_risk any box 1
loss the at-risk rules disallowed in earlier years. Box 1 is limited to the amount at risk from the simplified
computation (Part II, lines 6-10b), or the larger of that and Part III (line 19b) when at_risk gives part_iii; the
rest is carried forward.

Passive activities (Form 8582): box 1 without material participation, box 2 and box 3 are passive activities (one
activity per box per K-1); prior_passive gives their unallowed losses from earlier years under ordinary,
rental_real_estate and other_rental. This module sorts them into Form 8582 Part IV (rental real estate with active
participation) and Part V (all other) and gives lines 1a-2c; rule fed.ind.form_8582 figures the special allowance
and the loss allowed, and allocate_8582 the unallowed loss carried forward by activity.

Distributions in excess of basis (worksheet line 11b) are gain from the sale or exchange of the partnership interest
(Partner's Instructions, box 19 code A): a capital gain on Form 8949 (box C or F), long-term when
interest_held_over_one_year. Asked then: unrealized_receivables_or_inventory (true, ordinary income under section 751,
is refused by name) and material_participation (true is refused by name: the Form 8960 line 5c adjustment for the
disposition of an interest in a nonpassive trade or business is not figured).

Box 12 (box12), the section 179 deduction, is worksheet line 15i ("Include your share of the partnership's section
179 expense deduction for the year even if you can't deduct all of it"), limited by basis with the other losses.
It goes to Form 4562 Part I line 6 ("from Schedule K-1 (Form 1065)", fed.ind.form_4562, which asks line 11's
business income) and then to Schedule E line 28 column (j) as a nonpassive deduction; with box 14 code A it asks
general_partner (true: Schedule SE takes box 14 code A less the deduction). Refused by name: a section 179 deduction
that basis limits or that was suspended in an earlier year, from a passive activity or with amounts not at risk, one
alongside your own section 179 property or carryover (Form 4562 line 12 would be divided among them), and one Form
4562 line 12 does not allow in full (the carryover on line 13).

Box 14 codes B and C (box14b, box14c), gross farming or fishing income and gross nonfarm income, are information:
code B goes on Schedule E line 42 (the return must then state farmer_or_fisherman_2210f, the two-thirds test for
Form 2210-F), and both serve only the Schedule SE optional methods (asked: se_optional_method). With
se_optional_method true, code B is added to se_gross_farm_income and code C to se_gross_nonfarm_income, and box 14
code A of a farm partnership (asked: farm_partnership) to k1_se_farm_earnings: it is a net farm profit (Schedule SE
line 1a), the rest net nonfarm profits (line 2), as the Instructions for Schedule SE define them for the optional
methods.

Not computed and refused by name: real estate professionals, a passive box 10 amount alongside passive losses
(Form 8582 Part IX), Form 6198 for amounts other than box 1, any other box or code, and the QBI or
self-employment loss of a K-1 whose losses are limited.
"""
from __future__ import annotations

import re
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

from .money import D

MONEY = ("box1", "box2", "box3", "box4a", "box4b", "box5", "box6a", "box6b", "box7", "box8", "box9a", "box9b",
         "box9c", "box10", "box11b_business_loss", "box11b_income_producing_loss", "box11b_gain", "box11c", "box11e", "box11j", "box11j_taxable", "box11k_gains", "box11k_losses", "box11s_short_term", "box11s_long_term", "box11r", "box11l",
         "box11q_short_term", "box11q_long_term", "box13a", "box13b", "box13c", "box13d", "box13e", "box13f", "box13g", "box13h", "box13i", "box13ab", "box13ae", "box13l", "box13m", "box13n", "box13r_ira", "box13r_plan", "box13ac", "box13ad", "box14a", "box14b", "box14c", "box17a", "box17b", "box17c",
         "box18a", "box18b", "box18c", "box19a", "box19c", "box19d", "box20a", "box20b", "box20n", "box20v", "box20ae",
         "box20af", "box20ag", "box20ay", "box20an", "box20ao", "box20aq",
         "box20x", "box20aa", "box20ax", "box20ai", "box20aj",
         "box20s", "ccf_tax_and_interest", "box21", "box12", "box15a", "box15b", "box15c", "box15d", "box15i", "box15j",
         "box15k", "box15m", "box15n", "box15o", "box15h", "box15ac", "box15f", "box15g", "box15ap", "box15aq", "box15ar",
         "box15as", "box15at", "box15au", "box15bc", "box15e", "box15ax", "box15ax_carryover", "box20d", "contributions",
         "liabilities_begin",
         "liabilities_end", "beginning_basis")
BOOLS = ("material_participation", "trading_business", "box4b_net_investment_income", "all_at_risk",
         "rehabilitation_credit_period", "rehabilitation_transition_rule",
         "small_agri_biodiesel_statement", "passive_credits_from_rental_real_estate", "low_income_housing_before_1990",
         "active_participation", "interest_held_over_one_year", "unrealized_receivables_or_inventory",
         "qualified_farmer", "property_basis_equals_amount", "foreign_taxes_from_k3_given",
         "cod_debt_allocable_to_passive", "cod_excluded_under_section_108", "gambling_trade_or_business",
         "tax_benefit_recovery_passive",
         "involuntary_conversion_passive", "involuntary_conversion_gain_from_income_producing_property",
         "box17b_capital_or_section_1231", "liquidating_distribution", "general_partner",
         "se_optional_method", "farm_partnership", "credits_from_passive_activity", "research_credit_eligible_small_business",
         "form_8990_required", "farm_income_averaging", "social_security_benefits_received", "financial_institution",
         "transferred_credit_bc_passive")
OTHER = ("partnership", "form", "prior_suspended", "prior_suspended_qbi", "qbi", "at_risk", "prior_at_risk",
         "prior_at_risk_qbi",
         "prior_passive", "prior_passive_qbi",
         "debt_financed_distribution_use", "rental_credit_f_form_3800_line", "rental_credit_g_form_3800_line",
         "creb_taxable_income", "transferred_credit_bc_form_3800_line")
# Box 15 codes F (other rental real estate credits) and G (other rental credits): "The partnership will identify the
# type of credit", so its Form 3800 Part III line is stated: lines 1a-1zz, or 4a-4z ("4 Specified credits").
# Box 15 code BC, eligible credits from transferors under section 6418: "Report this amount on Form 3800", the line of
# the credit the statement identifies; the partner applies sections 38 and 469 (Instructions for Form 3800), so
# whether it is a passive activity credit is asked (transferred_credit_bc_passive) and a passive one goes to Form
# 8582-CR line 4a.
RENTAL_CREDIT_LINE = {"box15f": "rental_credit_f_form_3800_line", "box15g": "rental_credit_g_form_3800_line",
                      "box15bc": "transferred_credit_bc_form_3800_line"}
# Box 15 codes AP-AU, bond credits: "Report this amount on Form 8912" (rule fed.ind.form_8912). The partnership already
# reports the credit as interest income in box 5 (Instructions for Form 1065, line 5). A CREB credit (code AP) is
# limited per interest, so each one keeps its interest's taxable income (creb_taxable_income); a QZAB (code AS) is kept
# apart because its unused credit may be deductible instead of carried forward.
BOND_CREDITS = {"box15aq": "f8912_k1_credits", "box15ar": "f8912_k1_credits", "box15at": "f8912_k1_credits",
                "box15au": "f8912_k1_credits", "box15as": "f8912_k1_qzab"}
CREB_SLOTS = 3
# Worksheet Part II line 15 loss classes this module carries, with the box that feeds each.
CLASSES = {"ordinary": "box1", "rental_real_estate": "box2", "other_rental": "box3", "short_term": "box8",
           "long_term": "box9a", "section_1231": "box10", "other_loss": "box11c"}
# Worksheet line 15j, charitable contributions, one class per box 13 code, and the Pub. 526 Worksheet 2 input of each.
CONTRIBUTIONS = {f"contributions_{c}": f"box13{c}" for c in "abcdefg"}
CHARITY = {"box13a": "charity_cash_50pct_org", "box13b": "charity_other_non_50pct_org",
           "box13c": "charity_noncash_50pct_org", "box13d": "charity_other_non_50pct_org",
           "box13e": "charity_cg_property_50pct_org_fmv", "box13f": "charity_cg_property_non_50pct_org"}
# Worksheet line 15k: investment interest expense (box 13 code H), to Form 4952 line 1.
INVESTMENT_INTEREST = {"investment_interest": "box13h"}
# Worksheet line 15d: foreign taxes paid or accrued (box 21), which reduce basis and are limited to it; line 15l:
# deductions allocable to royalty income (box 13 code I), to Schedule E line 19.
# Line 15h (with the box 11 losses): gambling losses (box 11 code K), to Schedule A.
# Line 15p, all other: the penalty on early withdrawal of savings (box 13 code AB), to Schedule 1 line 18. Line 15o:
# portfolio deductions (box 13 code AE), which reduce basis but which an individual can't deduct.
DEDUCTIONS = {**CONTRIBUTIONS, **INVESTMENT_INTEREST, "foreign_taxes": "box21", "royalty_deductions": "box13i",
              "early_withdrawal_penalty": "box13ab", "portfolio_deductions": "box13ae", "portfolio_other": "box13l",
              "personal_interest": "box13ac_personal", "educational_assistance": "box13n",
              "gambling_losses": "box11k_losses", "casualty_business_loss": "box11b_business_loss",
              "casualty_income_loss": "box11b_income_producing_loss", "section_179": "box12"}
QBI_KEYS = ("amount", "w2_wages", "ubia", "sstb")
# Box 15 credits whose Form 3800 Part III line the Partner's Instructions name ("you can report this credit directly
# in Form 3800, Part III"; the same letters and lines as S corporation box 13): line 4 holds the specified credits
# (Part III line 5), lines 1a-1zz the others (line 2). Code I is line 4c (2026: 4z); code M is line 4i when you and the
# partnership are eligible small businesses, else 1c; code L is Form 8844 line 3 (Form 3800 Part III line 3). V 1b, W 1gg, X 1q, Y 1g, Z 1h, AA 1t, AB 1f, AD 1i, AE 1j, AF 1dd, AG 1ee, AH 1k, AI 1m, AJ 4g, AK 1bb, AL 1n, AM 1p, AO 1s, AV 1w, AW 1x, AY 1y, AZ 1aa, BA 4h, BB 4j.
# Codes P-U, unused investment credits allocated from cooperatives, go on the Form 3468 line that each Part adds into
# its total for Form 3800 Part III: P (Part II line 6) 1a, Q (Part III line 2) 1d, R (Part IV line 2) 1o, S (Part V
# line 10) 1v, T (Part VI line 31) 4a and U (Part VII line 2) 4k, a specified credit.
CREDITS = {"box15p": "gbc_current_nonpassive", "box15q": "gbc_current_nonpassive", "box15r": "gbc_current_nonpassive",
           "box15s": "gbc_current_nonpassive", "box15t": "gbc_specified_current", "box15u": "gbc_specified_current",
           "box15a": "gbc_current_nonpassive", "box15b": "gbc_current_nonpassive", "box15c": "gbc_specified_current",
           "box15d": "gbc_specified_current", "box15i": "gbc_specified_current", "box15j": "gbc_specified_current",
           "box15k": "gbc_current_nonpassive", "box15n": "gbc_specified_current", "box15l": "ez_passthrough",
           "box15aj": "gbc_specified_current", "box15ba": "gbc_specified_current", "box15bb": "gbc_specified_current",
           "box15v": "gbc_current_nonpassive", "box15w": "gbc_current_nonpassive", "box15x": "gbc_current_nonpassive", "box15y": "gbc_current_nonpassive", "box15z": "gbc_current_nonpassive", "box15aa": "gbc_current_nonpassive", "box15ab": "gbc_current_nonpassive", "box15ad": "gbc_current_nonpassive", "box15ae": "gbc_current_nonpassive", "box15af": "gbc_current_nonpassive", "box15ag": "gbc_current_nonpassive", "box15ah": "gbc_current_nonpassive", "box15ai": "gbc_current_nonpassive", "box15ak": "gbc_current_nonpassive", "box15al": "gbc_current_nonpassive", "box15am": "gbc_current_nonpassive", "box15ao": "gbc_current_nonpassive", "box15av": "gbc_current_nonpassive", "box15aw": "gbc_current_nonpassive", "box15ay": "gbc_current_nonpassive", "box15az": "gbc_current_nonpassive"}
MONEY = MONEY + tuple(k for k in CREDITS if k not in MONEY)
MONEY = MONEY + ("box13ac_personal",)   # box 13 code AC for personal purposes (fold_debt_financed_interest)
TODO = "TODO 13.16"


def _d(v, what: str = "amount") -> Decimal:
    try:
        return D(v)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what}: {v!r} is not a finite number") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what}: {v!r} is not a number") from None


def _cents(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _pro_rata_cents(wanted: dict, limit: Decimal) -> dict:
    """Allocate ``limit`` over ``wanted`` in proportion to cents (ROUND_HALF_UP), adjusting remainders without
    driving any share below 0 or above its wanted amount."""
    total = sum(wanted.values(), Decimal(0))
    if total <= limit:
        return dict(wanted)
    out = {c: _cents(v * limit / total) for c, v in wanted.items()}
    target = limit.quantize(Decimal("0.01"), rounding=ROUND_FLOOR)
    diff = target - sum(out.values(), Decimal(0))
    if diff < 0:
        for c in sorted(out, key=lambda k: (out[k], wanted[k]), reverse=True):
            if diff >= 0:
                break
            take = min(-diff, out[c])
            if take > 0:
                out[c] -= take
                diff += take
    elif diff > 0:
        for c in sorted(out, key=lambda k: (wanted[k] - out[k], wanted[k]), reverse=True):
            if diff <= 0:
                break
            give = min(diff, max(Decimal(0), wanted[c] - out[c]))
            if give > 0:
                out[c] += give
                diff -= give
    return out


def _flag(k1: dict, key: str, what: str) -> bool:
    if not isinstance(k1.get(key), bool):
        raise ValueError(f"{what}: {key} must be given as true or false")
    return k1[key]


def basis(k1: dict, what: str = "K-1") -> dict:
    """The Worksheet for Adjusting the Basis of a Partner's Interest, lines 1-18, for one K-1."""
    a = {k: _d(k1.get(k, 0), f"{what} {k}") for k in MONEY}
    prior = {k: _d(v, f"{what} prior_suspended {k}") for k, v in (k1.get("prior_suspended") or {}).items()}
    for k, v in prior.items():
        if k not in CLASSES and k not in DEDUCTIONS and k != "nondeductible":
            raise ValueError(f"{what}: prior_suspended {k} is not supported ({TODO})")
        if v < 0:
            raise ValueError(f"{what}: prior_suspended {k} must be a positive amount")
    for k in ("beginning_basis", "contributions", "liabilities_begin", "liabilities_end", "box5", "box6a",
              "box6b", "box7", "box18a", "box18b", "box18c", "box19a", "box19c", "box19d", "box4a", "box4b", "box11b_gain", "box11e", "box11j", "box11j_taxable", "box11k_gains", "box20a", "box20b", "box20n", *DEDUCTIONS.values()):
        if a[k] < 0:
            raise ValueError(f"{what}: {k} can't be negative")
    line3c = a["liabilities_end"] - a["liabilities_begin"]
    line3e = max(Decimal(0), line3c)
    increases = {"4a": max(Decimal(0), a["box1"]), "4b": max(Decimal(0), a["box2"]),
                 "4c": max(Decimal(0), a["box3"]), "4d": a["box5"], "4e": a["box6a"], "4g": a["box7"],
                 "4h": max(Decimal(0), a["box8"]), "4i": max(Decimal(0), a["box9a"]),
                 "4j": max(Decimal(0), a["box10"]), "4k": max(Decimal(0), a["box11c"]) + a["box11b_gain"] + a["box11e"] + a["box11j"] + a["box11k_gains"] + a["box11r"] + a["box11l"], "4l": a["box18a"] + a["box18b"]}
    line4o = sum(increases.values(), Decimal(0))
    line7 = a["beginning_basis"] + a["contributions"] + line3e + line4o
    line9c = max(Decimal(0), -line3c)
    # Line 8c: other property (box 19 code C), at the partnership's adjusted basis when the outside basis left after
    # the cash and deemed distributions covers it; otherwise section 732(c) allocates the basis.
    line8c = a["box19c"]
    if line8c:
        if _flag(k1, "liquidating_distribution", what):
            raise ValueError(f"{what}: a distribution of property in liquidation of the partnership interest (box 19 "
                             f"code C) takes the basis of the interest, which is not supported ({TODO})")
        if line8c > line7 - a["box19a"] - line9c:
            raise ValueError(f"{what}: property distributed (box 19 code C) whose basis is more than the outside basis "
                             f"left after the cash and deemed distributions takes a basis allocated under section "
                             f"732(c), which is not supported ({TODO})")
    line8d = a["box19a"] + line8c
    if a["box19d"] and a["box19d"] != line9c:
        raise ValueError(f"{what}: box 19 code D (deemed distributions of money, {a['box19d']}) is worksheet line 9c, "
                         f"figured as {line9c} from item K1: give liabilities_begin and liabilities_end (individual "
                         f"liabilities the partnership assumed, line 9b, are not supported; {TODO})")
    line10 = line8d + line9c
    line11a = max(Decimal(0), line7 - line10)
    line11b = max(Decimal(0), line10 - line7)
    # Part II line 12: nondeductible expenses (box 18 code C), then line 14.
    line12c = a["box18c"] + prior.get("nondeductible", Decimal(0))
    line12d = min(line12c, line11a)
    line14 = line11a - line12d
    # Lines 15a-15t: each loss class, current year (column A) plus suspended (column B), allowed pro rata (column D).
    col_c = {c: max(Decimal(0), -a[box]) + prior.get(c, Decimal(0)) for c, box in CLASSES.items()}
    col_c.update({c: a[box] + prior.get(c, Decimal(0)) for c, box in DEDUCTIONS.items()})
    if any(a[f"box13{c}"] for c in "cdefg") and not _flag(k1, "property_basis_equals_amount", what):
        raise ValueError(f"{what}: a contribution of property (box 13 codes C-G) whose adjusted basis differs from the "
                         f"amount deducted reduces basis by the adjusted basis, which is not supported ({TODO})")
    allowed = _pro_rata_cents(col_c, line14)
    line16 = sum(allowed.values(), Decimal(0))
    return {"line1": a["beginning_basis"], "line2": a["contributions"], "line3e": line3e, "line4o": line4o,
            "line7": line7, "line8c": line8c, "line8d": line8d, "line9c": line9c, "line10": line10, "line11a": line11a,
            "line11b": line11b,
            "line12d": line12d, "line14": line14, "line15c": col_c, "line15d": allowed, "line16": line16,
            "line18": line14 - line16,
            "line15j": sum((allowed[c] for c in CONTRIBUTIONS), Decimal(0)), "line15k": allowed["investment_interest"],
            "foreign_taxes_allowed": allowed["foreign_taxes"], "line15l": allowed["royalty_deductions"],
            "line15o": allowed["portfolio_deductions"] + allowed["portfolio_other"], "line15p": allowed["early_withdrawal_penalty"] + allowed.get("educational_assistance", Decimal(0)),
            "suspended": {**{c: col_c[c] - allowed[c] for c in (*CLASSES, *DEDUCTIONS)},
                          "nondeductible": line12c - line12d}}


def excess_distribution_sale(k1: dict, w: dict, year: int, what: str) -> dict | None:
    """The Form 8949 row (box C or F) for worksheet line 11b, distributions in excess of basis, or None."""
    gain = w["line11b"]
    if not gain:
        return None
    for key in ("unrealized_receivables_or_inventory", "material_participation", "interest_held_over_one_year"):
        if not isinstance(k1.get(key), bool):
            raise ValueError(f"{what}: distributions exceed basis by {gain} (worksheet line 11b): give {key} true or "
                             f"false")
    if k1["unrealized_receivables_or_inventory"]:
        raise ValueError(f"{what}: a distribution over basis from a partnership with unrealized receivables or "
                         f"inventory items (ordinary income, section 751) is not supported ({TODO})")
    if k1["material_participation"]:
        raise ValueError(f"{what}: a distribution over basis from a partnership in which you materially participate "
                         f"(the Form 8960 line 5c adjustment) is not supported ({TODO})")
    name = k1.get("partnership") or "partnership"
    return {"description": f"{name}: distributions in excess of basis (worksheet line 11b)", "date_acquired": "VARIOUS",
            "term": "long" if k1["interest_held_over_one_year"] else "short", "date_sold": f"{year}-12-31",
            "proceeds": str(gain), "cost": "0", "reported_on": "none", "digital_asset": False}


def _fold_k1(k1: dict, what: str) -> tuple[dict, Decimal]:
    """Fold code S, code Q, box 13 code AC and box 13 code AD into their destination boxes before basis()."""
    k1, code_s_nii = fold_code_s(k1, what, ("box11s_short_term", "box11s_long_term", "box8", "box9a"))
    k1 = fold_debt_financed_interest(k1, what, "box13ac", "box13h")
    k1 = fold_code_q(k1, what)
    if _d(k1.get("box13ad", 0), f"{what} box13ad"):   # box 13 code AD: oil and gas working interest interest
        if _d(k1["box13ad"], f"{what} box13ad") < 0:
            raise ValueError(f"{what}: box13ad (interest on a working interest in oil or gas) can't be negative")
        if _flag(k1, "material_participation", what):
            raise ValueError(f"{what}: box 13 code AD with material participation is trade or business interest "
                             f"on Schedule E line 28, which is not supported ({TODO})")
        k1 = {**{k: v for k, v in k1.items() if k != "box13ad"},
              "box13h": _d(k1.get("box13h", 0), f"{what} box13h") + _d(k1["box13ad"], f"{what} box13ad")}
    return k1, code_s_nii


def excess_distribution_sales(k1s: list, year: int) -> list:
    """Form 8949 rows for every partnership K-1 whose distributions exceed basis (line 11b)."""
    rows = []
    for i, k1 in enumerate(k1s, 1):
        what = f"K-1 {i} ({k1.get('partnership', 'partnership')})"
        folded, _ = _fold_k1(k1, what)
        sale = excess_distribution_sale(folded, basis(folded, what), year, what)
        if sale:
            rows.append(sale)
    return rows


PART_III = ("line15", "line16", "line18")


def part_iii(at: dict, line10b: Decimal, what: str) -> dict:
    """Form 6198 Part III when at_risk gives "part_iii" {"line15" (the amount at risk at the effective date, or the
    prior year's line 19b), "line16" (increases since), "line18" (decreases since)}: lines 17-19b and line 20, the
    larger of line 10b or line 19b. Without it, line 20 is line 10b."""
    p3 = at.get("part_iii")
    if p3 is None:
        return {"line20": line10b}
    if not isinstance(p3, dict) or set(p3) - set(PART_III) or "line15" not in p3:
        raise ValueError(f"{what}: at_risk part_iii gives line15 (the amount at risk at the effective date, or the "
                         "prior year's line 19b), line16 (increases) and line18 (decreases)")
    v = {k: _d(p3.get(k, 0), f"{what} at_risk part_iii {k}") for k in PART_III}
    if min(v.values()) < 0:
        raise ValueError(f"{what}: at_risk part_iii amounts are not negative")
    line17 = v["line15"] + v["line16"]
    line19a = line17 - v["line18"]
    line19b = max(Decimal(0), line19a)
    return {**v, "line17": line17, "line19a": line19a, "line19b": line19b, "line20": max(line10b, line19b)}


def form_6198(k1: dict, a: dict, ordinary: Decimal, what: str) -> dict:
    """Form 6198 Parts I, II and IV for a K-1 that has amounts not at risk: box 1 (after the basis limit, plus the
    ordinary loss the at-risk rules disallowed before) against the simplified amount at risk (lines 6-10b)."""
    for key in ("box5", "box6a", "box7", "box8", "box9a", "box10", "box11b_gain", "box11c", "box11e", "box11j",
                "box11k_gains", "box11r", "box11l", "box2",
                "box3", *DEDUCTIONS.values()):
        if a[key]:
            raise ValueError(f"{what}: Form 6198 with amounts other than box 1 ({key}) is not supported ({TODO})")
    prior_susp = k1.get("prior_suspended") or {}
    for cls, box in DEDUCTIONS.items():
        if _d(prior_susp.get(cls, 0), f"{what} prior_suspended {cls}"):
            raise ValueError(f"{what}: Form 6198 with amounts other than box 1 ({box}) is not supported ({TODO})")
    at = k1.get("at_risk")
    if not isinstance(at, dict) or set(at) - {"nonrecourse_begin", "nonrecourse_end", "part_iii"}:
        raise ValueError(f"{what}: at_risk must give nonrecourse_begin and nonrecourse_end, the partner's share of "
                         "nonrecourse liabilities other than qualified nonrecourse financing (item K1)")
    nr_begin = _d(at.get("nonrecourse_begin", 0), f"{what} at_risk nonrecourse_begin")
    nr_end = _d(at.get("nonrecourse_end", 0), f"{what} at_risk nonrecourse_end")
    if not (0 <= nr_begin <= a["liabilities_begin"] and 0 <= nr_end <= a["liabilities_end"]):
        raise ValueError(f"{what}: the nonrecourse share must be between zero and the share of liabilities")
    prior = _d(k1.get("prior_at_risk", 0), f"{what} prior_at_risk")
    if prior < 0:
        raise ValueError(f"{what}: prior_at_risk can't be negative")
    line1 = ordinary - prior
    change = (a["liabilities_end"] - nr_end) - (a["liabilities_begin"] - nr_begin)   # recourse and QNF
    line6 = a["beginning_basis"]
    line7 = a["contributions"] + a["box18a"] + a["box18b"] + max(Decimal(0), change)
    line9 = nr_begin + a["box18c"] + a["box19a"] + a["box19c"] + max(Decimal(0), -change)
    line10b = max(Decimal(0), line6 + line7 - line9)
    p3 = part_iii(at, line10b, what)
    line21 = max(line1, -p3["line20"]) if line1 < 0 else line1
    return {"line1": line1, "line5": line1, "line6": line6, "line7": line7, "line9": line9, "line10b": line10b,
            **p3, "line21": line21, "carryforward": line21 - line1}


def _adjust_cents(items: list[dict], key: str, diff: Decimal, cap_fn) -> None:
    """Distribute rounding remainder ``diff`` across eligible items without driving ``item[key]`` below 0 or above
    ``cap_fn(item)``."""
    if diff < 0:
        for r in sorted(items, key=lambda x: (x[key], cap_fn(x)), reverse=True):
            if diff >= 0:
                break
            take = min(-diff, r[key])
            if take > 0:
                r[key] -= take
                diff += take
    elif diff > 0:
        for r in sorted(items, key=lambda x: (cap_fn(x) - x[key], cap_fn(x)), reverse=True):
            if diff <= 0:
                break
            give = min(diff, max(Decimal(0), cap_fn(r) - r[key]))
            if give > 0:
                r[key] += give
                diff -= give


def allocate_8582(activities: list, line3: Decimal, line9: Decimal) -> list:
    """Form 8582 Parts VI-VIII: the special allowance (line 9) goes to the rental real estate activities with
    active participation in proportion to their losses, and the unallowed loss (the loss on line 3 less line 9) to
    every activity with an overall loss in proportion to what is left of its loss."""
    rows = [dict(x, overall=x["income"] - x["loss"] - x["prior"]) for x in activities]
    if line3 >= 0:
        return [dict(r, allowed=r["loss"] + r["prior"], unallowed=Decimal(0)) for r in rows]
    losers = [r for r in rows if r["overall"] < 0]
    part4 = [r for r in losers if r["part"] == "IV"]
    total4 = sum((-r["overall"] for r in part4), Decimal(0))
    for r in rows:
        r["special"] = _cents(-r["overall"] * line9 / total4) if r in part4 and total4 else Decimal(0)
    if part4 and line9:
        diff = line9 - sum((r["special"] for r in part4), Decimal(0))
        if diff:
            _adjust_cents(part4, "special", diff, lambda r: -r["overall"])
    left = {id(r): -r["overall"] - r["special"] for r in losers}
    total_left = sum(left.values(), Decimal(0))
    unallowed_total = -line3 - line9
    for r in rows:
        share = left.get(id(r), Decimal(0))
        r["unallowed"] = _cents(share * unallowed_total / total_left) if total_left else Decimal(0)
    if losers and total_left:
        diff = unallowed_total - sum((r["unallowed"] for r in losers), Decimal(0))
        if diff:
            _adjust_cents(losers, "unallowed", diff, lambda r: left[id(r)])
    return [dict(r, allowed=r["loss"] + r["prior"] - r["unallowed"]) for r in rows]


FACTS = ("k1_nonpassive_income", "k1_educational_assistance", "k1_royalties", "k1_business_losses", "k1_se_earnings", "k1_se_farm_earnings", "se_gross_farm_income", "se_gross_nonfarm_income", "k1_gambling_business_winnings", "k1_gambling_business_losses", "k1_qbi", "f8960_line4_k1",
         "taxable_interest", "tax_exempt_interest", "ordinary_dividends", "qualified_dividends", "schedule_d_line5",
         "schedule_d_line12", "collectibles_gain_reported", "unrecaptured_1250_k1", "f4797_section_1231",
         "f4797_ordinary", "f8960_line5b", "eic_ws1_royalty_rental_income", "f8582_line1a", "f8582_line1b", "f8582_line1c",
         "f8582_line2a", "f8582_line2b", "f8582_line2c", "charity_cash_50pct_org", "charity_other_non_50pct_org",
         "charity_noncash_50pct_org", "charity_cg_property_50pct_org_fmv", "charity_cg_property_non_50pct_org",
         "charity_qcc_farmer_100pct", "charity_qcc_other", "f4952_line1",
         "f4952_k1_line4a", "f4952_k1_line5", "f6781_k1_line1", "other_income", "section_951a_inclusion",
         "section_951_inclusion", "gambling_winnings", "gambling_losses", "f4684_k1_business_loss",
         "f4684_k1_income_loss", "f4684_k1_gain", "amt_other_adjustments", "gbc_current_nonpassive",
         "gbc_specified_current", "f8582cr_line4a_other", "f8582cr_line4a_specified", "f8582cr_line1a_other",
         "f8582cr_line1a_specified", "f8582cr_line3a_other", "f8582cr_line3a_specified", "f8582cr_line2a_other",
         "f8582cr_line2a_specified", "federal_withholding",
         "other_refundable_credits", "ez_passthrough", "other_taxes", "f4255_8933_recapture", "other_adjustments",
         "f8912_k1_credits",
         "f8912_k1_qzab", *(f"f8912_creb{n}_{x}" for n in range(1, CREB_SLOTS + 1) for x in ("credit", "taxable_income")),
         "other_itemized_deductions", "f7206_premiums", "ira_contributions_you")


def ccf(t: dict, k1: dict, withdrawals: Decimal, tax: Decimal, code: str, what: str) -> None:
    """Capital construction fund nonqualified withdrawals: the stated tax and interest go on Schedule 2 line 17z."""
    if withdrawals < 0 or tax < 0:
        raise ValueError(f"{what}: {code} withdrawals and ccf_tax_and_interest can't be negative")
    if withdrawals and "ccf_tax_and_interest" not in k1:
        raise ValueError(f"{what}: {code}, capital construction fund nonqualified withdrawals, is taxed separately "
                         f"with interest (Pub. 595), which is not figured: state ccf_tax_and_interest ({TODO})")
    if tax and not withdrawals:
        raise ValueError(f"{what}: ccf_tax_and_interest is given without {code} withdrawals")
    t["facts"]["other_taxes"] += tax


def new_totals() -> dict:
    """What prepare() and irontax.schedule_k1s.prepare() add up: the facts, the QBI entries and the passive
    activities of every K-1 (partnership and S corporation), so one Form 8582 covers them all."""
    return {"facts": {k: Decimal(0) for k in FACTS}, "qbi": [], "passive": [], "passive_box10": [],
            "section_179": Decimal(0), "gross_farming": Decimal(0), "farm_income_averaging": False}


# The loss classes a K-1's QBI loss may come from when basis limits it: box 1, box 10 and the section 179 deduction.
QBI_BASIS_CLASSES = ("ordinary", "section_1231", "section_179")


def qbi_after_basis(k1: dict, what: str, allowed: dict, col_c: dict, amount: Decimal, year) -> tuple:
    """A K-1's QBI when the basis limit applies (Regulations section 1.199A-3(b)(1)(iv)): the losses allowed this year
    come first from the suspended losses, oldest first by the QBI Loss Tracking Worksheet rows (prior_suspended_qbi),
    whose QBI part is a loss from a separate trade or business on Form 8995 line 3; the rest is the year's loss, whose
    QBI counts in proportion. Returns (this year's QBI, the pending record with the prior QBI allowed and the rows
    still suspended)."""
    prior = {k: _d(v, f"{what} prior_suspended {k}") for k, v in (k1.get("prior_suspended") or {}).items()}
    if any(v for c, v in col_c.items() if c not in QBI_BASIS_CLASSES) or \
            any(v for c, v in prior.items() if c not in QBI_BASIS_CLASSES):
        raise ValueError(f"{what}: QBI from a K-1 whose losses basis limits is figured when the losses are only box 1, "
                         f"box 10 and the section 179 deduction; other losses or deductions are not supported ({TODO})")
    p = sum((prior.get(c, Decimal(0)) for c in QBI_BASIS_CLASSES), Decimal(0))
    current = sum((col_c[c] for c in QBI_BASIS_CLASSES), Decimal(0)) - p
    total_allowed = sum((allowed[c] for c in QBI_BASIS_CLASSES), Decimal(0))
    return _qbi_oldest_first(k1, what, amount, current, p, total_allowed, year, "prior_suspended", "basis limits")


def qbi_after_at_risk(k1: dict, what: str, a: dict, at_risk: dict, amount: Decimal, year, basis=None) -> tuple:
    """A K-1's QBI when Form 6198 applies (box 1 only; Regulations section 1.199A-3(b)(1)(iv)): the losses allowed
    (the year's loss and the prior at-risk carryover, less what line 21 disallows) come first from the carryover,
    oldest first by the QBI Loss Tracking Worksheet rows (prior_at_risk_qbi); the rest of the year's QBI loss counts in
    proportion. With ``basis`` (the box 1 loss basis allows, and the earlier rows basis frees), Form 6198 takes the
    loss basis allows, and the rows basis frees keep their year among the at-risk carryover's."""
    p = _d(k1.get("prior_at_risk", 0), f"{what} prior_at_risk")
    if basis:
        allowed, freed = basis
        current = allowed - sum((r["amount"] for r in freed), Decimal(0))
        total_allowed = p + allowed - at_risk["carryforward"]
    else:
        current, freed = max(Decimal(0), -a["box1"]), []
        total_allowed = p + current - at_risk["carryforward"]
    return _qbi_oldest_first(k1, what, amount, current, p, total_allowed, year, "prior_at_risk",
                             "the at-risk rules limit", freed)


def _qbi_oldest_first(k1: dict, what: str, amount: Decimal, current: Decimal, p: Decimal, total_allowed: Decimal,
                      year, key: str, limit: str, extra=()) -> tuple:
    """The QBI of a year's loss ``current`` and a carried loss ``p`` of which ``total_allowed`` is allowed, oldest
    first (Regulations section 1.199A-3(b)(1)(iv)(A))."""
    from .rentals import _qbi_tracking, fifo_qbi
    if current and (amount > 0 or -amount > current):
        raise ValueError(f"{what}: QBI from a K-1 whose losses {limit} is figured when the QBI is a loss no larger "
                         f"than the year's losses; other cases are not supported ({TODO})")
    tracking = _qbi_tracking(k1.get(f"{key}_qbi"), p, year, what, f"{key}_qbi", f"the {key} total",
                             "a K-1 with QBI") if p else []
    if not p and f"{key}_qbi" in k1:
        raise ValueError(f"{what}: {key}_qbi is for a K-1 with QBI and a {key} loss")
    if extra:   # earlier losses an earlier limit frees this year, with their year
        tracking = sorted(tracking + list(extra), key=lambda r: r["year"])
        p += sum((r["amount"] for r in extra), Decimal(0))
    prior_allowed = min(p, total_allowed)
    current_allowed = total_allowed - prior_allowed
    included = _cents(amount * current_allowed / current) if current else amount
    qbi, nxt = fifo_qbi(tracking, prior_allowed)
    # The rows allowed this year, as fifo_qbi takes them (for a passive K-1 they go on to Form 8582 with their year).
    freed, left = [], prior_allowed
    for r in tracking:
        take = min(left, r["amount"])
        if take:
            part = r["qbi"] if take == r["amount"] else \
                (take * r["qbi"] / r["amount"]).quantize(Decimal("0.01"), ROUND_HALF_UP)
            freed.append({"year": r["year"], "amount": take, "qbi": part})
        left -= take
    if current - current_allowed > 0:
        nxt.append({"year": year, "amount": current - current_allowed, "qbi": included - amount})
    return included, {"prior_qbi_allowed": qbi, "tracking_next": nxt, "freed": freed}


def place(t: dict, k1: dict, what: str, a: dict, allowed: dict, col_c: dict, at_risk_rule) -> dict:
    """Put one K-1 on the return after its basis limit: the at-risk limit (at_risk_rule), the passive activities for
    Form 8582, and every box's line. ``a`` uses the Schedule K-1 (Form 1065) box names (an S corporation K-1 is
    mapped onto them); ``allowed`` and ``col_c`` are the losses by class after and before the basis limit."""
    f, activities = t["facts"], t["passive"]
    limited = sum(allowed.values(), Decimal(0)) < sum(col_c.values(), Decimal(0))
    prior_passive = {k: _d(v, f"{what} prior_passive {k}") for k, v in (k1.get("prior_passive") or {}).items()}
    for k, v in prior_passive.items():
        if k not in ("ordinary", "rental_real_estate", "other_rental") or v < 0:
            raise ValueError(f"{what}: prior_passive {k} must be ordinary, rental_real_estate or other_rental, "
                             "as a positive amount")
    net = {c: max(Decimal(0), a[box]) - allowed[c] for c, box in CLASSES.items()}
    s179 = col_c.get("section_179", Decimal(0))
    mp = _flag(k1, "material_participation", what) if (a["box1"] or a["box10"] or allowed["ordinary"] or s179
                                                        or allowed["section_1231"]
                                                        or prior_passive.get("ordinary")) else None
    other_ded = sum((allowed.get(c, Decimal(0)) for c in DEDUCTIONS if c != "section_179"), Decimal(0))
    at_risk = at_risk_rule(net, sum((allowed[c] for c in CLASSES), Decimal(0)), other_ded)
    if at_risk:
        net["ordinary"] = at_risk["line21"]
    # Passive activities (section 469, Form 8582): box 1 without material participation, and the rental boxes.
    passive = []
    if mp is False and (net["ordinary"] or prior_passive.get("ordinary")):
        passive.append(("ordinary", "V", net["ordinary"]))
    if net["rental_real_estate"] or prior_passive.get("rental_real_estate"):
        active = _flag(k1, "active_participation", what)
        passive.append(("rental_real_estate", "IV" if active else "V", net["rental_real_estate"]))
    if net["other_rental"] or prior_passive.get("other_rental"):
        passive.append(("other_rental", "V", net["other_rental"]))
    for cls, part, amount in passive:
        act = {"partnership": k1.get("partnership") or k1.get("corporation"), "k1": what, "class": cls, "part": part,
               "income": max(Decimal(0), amount), "loss": max(Decimal(0), -amount),
               "prior": prior_passive.get(cls, Decimal(0))}
        activities.append(act)
        line = "1" if part == "IV" else "2"
        f[f"f8582_line{line}a"] += act["income"]
        f[f"f8582_line{line}b"] += act["loss"]
        f[f"f8582_line{line}c"] += act["prior"]
    if mp is False and net["section_1231"]:
        t["passive_box10"].append(what)
    trading = _flag(k1, "trading_business", what) if mp and (net["ordinary"] or net["section_1231"]) else False
    if a["box14a"] < 0 and (limited or (at_risk and at_risk["carryforward"])):
        raise ValueError(f"{what}: a self-employment loss (box 14 code A) from a K-1 whose losses basis or the "
                         f"at-risk rules limit is not supported ({TODO})")
    if (a["box9b"] or a["box9c"]) and allowed["long_term"] < col_c["long_term"]:
        raise ValueError(f"{what}: collectibles or unrecaptured section 1250 gain with a long-term loss that basis "
                         f"limits is not supported ({TODO})")
    if mp:
        f["k1_nonpassive_income"] += net["ordinary"]
    f["k1_nonpassive_income"] += a["box4a"] + a["box4b"]
    # Box 7 royalties less the royalty deductions (box 13 code I) basis allows: Schedule E lines 4 and 19.
    royalty_deductions = allowed.get("royalty_deductions", Decimal(0))
    # Box 13 code AB (S corporation box 12 code AB): the penalty on early withdrawal of savings, Schedule 1 line 18.
    f["other_adjustments"] += allowed.get("early_withdrawal_penalty", Decimal(0))
    # Box 13 code L (S corporation box 12 code L): deductions allocable to portfolio income (other), Schedule A line 16.
    f["other_itemized_deductions"] += allowed.get("portfolio_other", Decimal(0))
    f["f7206_premiums"] += a.get("box13m", Decimal(0))   # box 13 code M: Form 7206 line 1
    if a.get("box13r_ira", Decimal(0)) < 0 or a.get("box13r_plan", Decimal(0)) < 0:
        raise ValueError(f"{what}: box 13 code R payments (box13r_ira, box13r_plan) can't be negative")
    if a.get("box13r_plan"):   # box 13 code R: Schedule 1 line 16
        raise ValueError(f"{what}: payments the partnership made on your behalf to a qualified plan, SEP or SIMPLE IRA "
                         f"plan (box 13 code R) go on Schedule 1 line 16 within limits figured from your box 14 code A "
                         f"earnings, which is not supported ({TODO})")
    f["ira_contributions_you"] += a.get("box13r_ira", Decimal(0))   # box 13 code R: IRA Deduction Worksheet line 11a
    education = allowed.get("educational_assistance", Decimal(0))   # box 13 code N: Schedule E line 28
    if education:
        if not _flag(k1, "material_participation", what):
            raise ValueError(f"{what}: educational assistance benefits (box 13 code N) from a passive activity go "
                             f"through Form 8582, which is not supported ({TODO})")
        f["k1_educational_assistance"] += education
    f["k1_royalties"] += a["box7"] - royalty_deductions
    f["k1_business_losses"] += max(Decimal(0), -net["ordinary"]) + allowed["rental_real_estate"] + allowed["other_rental"] \
        + allowed["section_1231"]
    f["k1_se_earnings"] += a["box14a"]
    if a["box14b"] or a["box14c"]:   # box 14 codes B and C: Schedule E line 42 and the Schedule SE optional methods
        if a["box14b"] < 0 or a["box14c"] < 0:
            raise ValueError(f"{what}: box 14 codes B and C (gross farming or fishing income, gross nonfarm income) "
                             "are gross income, zero or more")
        if _flag(k1, "se_optional_method", what):   # Instructions for Schedule SE, Part II: the optional methods
            f["se_gross_farm_income"] += a["box14b"]
            f["se_gross_nonfarm_income"] += a["box14c"]
            if a["box14a"] and _flag(k1, "farm_partnership", what):
                f["k1_se_farm_earnings"] += a["box14a"]
        t["gross_farming"] += a["box14b"]
    if s179:   # box 12: worksheet line 15i, Form 4562 line 6, Schedule E line 28 column (j)
        box = "partnership box 12, S corporation box 11"
        if allowed["section_179"] < s179 or s179 != a["box12"]:
            raise ValueError(f"{what}: a section 179 deduction ({box}) that basis limits or that was suspended in an "
                             f"earlier year is not supported ({TODO})")
        if not mp:
            raise ValueError(f"{what}: a section 179 deduction ({box}) from a passive activity goes on Form 8582, "
                             f"which is not supported ({TODO})")
        if not _flag(k1, "all_at_risk", what):
            raise ValueError(f"{what}: a section 179 deduction ({box}) with amounts not at risk goes on Form 6198, "
                             f"which is not supported ({TODO})")
        f["k1_nonpassive_income"] -= s179
        f["k1_business_losses"] += s179
        t["section_179"] += s179
        if a["box14a"] and _flag(k1, "general_partner", what):
            f["k1_se_earnings"] -= s179
    f["taxable_interest"] += a["box5"]
    f["tax_exempt_interest"] += a["box18a"]
    f["ordinary_dividends"] += a["box6a"]
    f["qualified_dividends"] += a["box6b"]
    f["schedule_d_line5"] += net["short_term"]
    f["schedule_d_line12"] += net["long_term"]
    f["collectibles_gain_reported"] += a["box9b"]
    f["unrecaptured_1250_k1"] += a["box9c"]
    f["f4797_section_1231"] += net["section_1231"]
    for key, code, name in (("box11r", "R", "specially allocated ordinary"), ("box11l", "L", "section 751(b) distribution")):
        if not a[key]:   # codes R and L: Form 4797 Part II line 10 (2026: 11)
            continue
        if a[key] < 0:
            raise ValueError(f"{what}: a {name} loss (box 11 code {code}) is limited by basis with the other losses, "
                             f"which is not supported ({TODO})")
        if not _flag(k1, "material_participation", what):
            raise ValueError(f"{what}: a {name} gain (box 11 code {code}) from a passive activity goes through Form "
                             f"8582, which is not supported ({TODO})")
        f["f4797_ordinary"] += a[key]
        if not _flag(k1, "trading_business", what):   # a nonpassive trade or business gain is not NII (line 5b)
            f["f8960_line5b"] -= a[key]
    if a["box11e"]:   # box 11 code E: cancellation of debt, Schedule 1 line 8c
        if _flag(k1, "cod_excluded_under_section_108", what):
            raise ValueError(f"{what}: cancellation of debt (box 11 code E) excluded from income under section 108 "
                             f"(Form 982) is not supported ({TODO})")
        if _flag(k1, "cod_debt_allocable_to_passive", what):
            raise ValueError(f"{what}: cancellation of debt (box 11 code E) on debt allocable to passive activities is "
                             f"passive activity income, which is not supported ({TODO})")
        f["other_income"] += a["box11e"]
    if a["box11j"] or a["box11j_taxable"]:   # partnership box 11 / S corporation box 10 code J: Schedule 1 line 8z
        key = "box10j_taxable" if "box10j" in k1 else "box11j_taxable"
        if k1.get(key) is None:
            raise ValueError(f"{what}: recoveries of tax benefit items (code J) are income only to the extent they "
                             f"reduced your tax in the prior year: give {key}, that part (at most code J)")
        if not 0 <= a["box11j_taxable"] <= a["box11j"]:
            raise ValueError(f"{what}: {key} is from 0 up to the code J amount")
        if _flag(k1, "tax_benefit_recovery_passive", what):
            raise ValueError(f"{what}: a recovery of a deduction from a passive activity (code J) goes through Form "
                             f"8582, which is not supported ({TODO})")
        f["other_income"] += a["box11j_taxable"]
    if a["box11k_gains"] or col_c.get("gambling_losses"):   # box 11 code K: Schedule 1 line 8b and Schedule A
        if _flag(k1, "gambling_trade_or_business", what):   # Schedule E line 28, columns (k) and (i)
            if not _flag(k1, "material_participation", what):
                raise ValueError(f"{what}: gambling gains and losses (partnership box 11 code K, S corporation box 10 "
                                 f"code K) of a gambling business in which you don't materially participate go through "
                                 f"Form 8582, which is not supported ({TODO})")
            f["k1_gambling_business_winnings"] += a["box11k_gains"]
            f["k1_gambling_business_losses"] += allowed["gambling_losses"]
        else:
            f["gambling_winnings"] += a["box11k_gains"]
            f["gambling_losses"] += allowed["gambling_losses"]
    casualty_losses = col_c.get("casualty_business_loss", Decimal(0)) + col_c.get("casualty_income_loss", Decimal(0))
    if a["box11b_gain"] or casualty_losses:   # box 11 code B (S corporation box 10 code B): Form 4684 line 34
        if _flag(k1, "involuntary_conversion_passive", what):
            raise ValueError(f"{what}: involuntary conversions (partnership box 11 code B, S corporation box 10 code B) "
                             f"of property used in a passive activity go through Form 8582, which is not supported "
                             f"({TODO})")
        if a["box11b_gain"] and _flag(k1, "involuntary_conversion_gain_from_income_producing_property", what):
            raise ValueError(f"{what}: an involuntary conversion gain (Form 4684 line 34, column (c)) from "
                             f"income-producing property is net investment income while one from trade or business "
                             f"property may not be; that split is not supported ({TODO})")
        f["f4684_k1_business_loss"] += allowed["casualty_business_loss"]
        f["f4684_k1_income_loss"] += allowed["casualty_income_loss"]
        f["f4684_k1_gain"] += a["box11b_gain"]
        if not _flag(k1, "trading_business", what):   # Form 8960 line 5b: nonpassive, non-trading business property
            f["f8960_line5b"] -= a["box11b_gain"] - allowed["casualty_business_loss"]
    if a.get("box20n") and limited:   # box 20 code N: information only, unless basis limits the losses
        raise ValueError(f"{what}: business interest expense (box 20 code N) is a separate loss class when basis limits "
                         f"the losses (section 704(d); Regulations section 1.163(j)-6(h)), which is not supported "
                         f"({TODO})")
    amt = a["box17a"] + a["box17b"] + a["box17c"]
    if a["box17a"] or a["box17b"] or a["box17c"]:   # box 17 codes A-C (S corporation box 15): Form 6251
        if passive or mp is False or limited or at_risk:
            raise ValueError(f"{what}: AMT items (partnership box 17, S corporation box 15, codes A-C) from a passive "
                             f"activity, or with losses that basis or the at-risk rules limit, go on Form 6251 line 2m "
                             f"or 2n, which is not supported ({TODO})")
        if a["box17b"] and _flag(k1, "box17b_capital_or_section_1231", what):
            raise ValueError(f"{what}: an adjusted gain or loss (box 17 code B, S corporation box 15 code B) on capital "
                             f"or section 1231 property refigures Form 6251 Part III, which is not supported ({TODO})")
        f["amt_other_adjustments"] += amt
    f["f6781_k1_line1"] += net["other_loss"]   # box 11 code C (S corporation box 10 code C) to Form 6781 line 1
    # Charitable contributions (box 13 codes A-G) after the basis limit, to Pub. 526 Worksheet 2.
    given = [c for c in CONTRIBUTIONS if col_c.get(c)]
    if len(given) > 1 and any(allowed[c] < col_c[c] for c in given):
        raise ValueError(f"{what}: the basis limit reduces charitable contributions under more than one code "
                         f"(partnership box 13, S corporation box 12); how they divide the allowed amount is not supported ({TODO})")
    for c in given:
        box = CONTRIBUTIONS[c]
        name = CHARITY.get(box) or ("charity_qcc_farmer_100pct" if _flag(k1, "qualified_farmer", what)
                                    else "charity_qcc_other")
        f[name] += allowed[c]
    f["f4952_line1"] += allowed.get("investment_interest", Decimal(0))
    f["f4952_k1_line4a"] += a["box20a"]
    # Foreign taxes (partnership box 21, S corporation box 16 code F): the credit comes from Schedule K-3.
    ft = col_c.get("foreign_taxes", Decimal(0))
    if ft:
        if ft != a["box21"] or allowed["foreign_taxes"] < ft:
            raise ValueError(f"{what}: foreign taxes the basis limit reduces or carries from an earlier year (partnership "
                             f"box 21, S corporation box 16 code F) are not supported: how the Schedule K-3 amounts by "
                             f"category are reduced is not figured ({TODO})")
        if not _flag(k1, "foreign_taxes_from_k3_given", what):
            raise ValueError(f"{what}: foreign taxes (partnership box 21, S corporation box 16 code F) are credited from "
                             f"Schedule K-3, not from the K-1: give the K-3 amounts on the return's Form 1116 lines "
                             f"(ftc_passive_taxes, ftc_general_taxes) or the credit taken without Form 1116 ({TODO})")
    f["f4952_k1_line5"] += a["box20b"]
    # Form 8960: Schedule 1 line 5 is line 4a; nonpassive, non-trading business income comes out on line 4b,
    # and a nonpassive section 1231 amount comes out of line 5a on line 5b. The passive amounts Form 8582 allows
    # are added by rule fed.ind.form_8960 (k1_passive_reported).
    nii = a["box7"] - royalty_deductions + (net["ordinary"] - s179 if trading else 0)
    if a["box4b"] and _flag(k1, "box4b_net_investment_income", what):
        nii += a["box4b"]
    f["f8960_line4_k1"] += nii
    if mp and not trading:
        f["f8960_line5b"] -= net["section_1231"]
    f["eic_ws1_royalty_rental_income"] += a["box7"]
    q = k1.get("qbi")
    if q is not None:
        if not isinstance(q, dict):
            raise ValueError(f"{what}: qbi must be an object with {', '.join(QBI_KEYS)}")
        for key in q:
            if key not in QBI_KEYS:
                raise ValueError(f"{what}: qbi {key} is not supported ({TODO})")
        for key in ("w2_wages", "ubia"):
            if key in q and _d(q[key], f"{what} qbi {key}") < 0:
                raise ValueError(f"{what}: qbi {key} can't be negative")
        if "sstb" in q and not isinstance(q["sstb"], bool):
            raise ValueError(f"{what}: qbi sstb must be true or false")
        amount, entry = _d(q.get("amount", 0), f"{what} qbi amount"), dict(q)
        basis_qbi = None
        by_basis = limited or any(_d(v, f"{what} prior_suspended {k}") for k, v in (k1.get("prior_suspended") or {}).items())
        # A passive K-1: the losses basis or the at-risk rules allow go on to Form 8582, and the earlier losses they
        # free keep their QBI Loss Tracking Worksheet year there (Regulations section 1.199A-3(b)(1)(iv)(A): a loss
        # counts in the year it is allowed under all of sections 465, 469, 704(d) and 1366(d)).
        passive_k1 = bool(passive) or mp is False
        freed = []
        if at_risk:
            chain = None
            if by_basis:   # section 704(d) first, then section 465 on the loss basis allows
                if any(v for c, v in list(col_c.items()) + [
                        (c, _d(v, f"{what} prior_suspended {c}")) for c, v in (k1.get("prior_suspended") or {}).items()] if c != "ordinary"):
                    raise ValueError(f"{what}: QBI from a K-1 whose losses both basis and the at-risk rules limit is "
                                     f"figured when box 1 is the only loss; other losses are not supported ({TODO})")
                amount, by_704d = qbi_after_basis(k1, what, allowed, col_c, amount, t.get("year"))
                chain = (allowed["ordinary"], by_704d["freed"])
            amount, basis_qbi = qbi_after_at_risk(k1, what, a, at_risk, amount, t.get("year"), chain)
            basis_qbi["key"] = "prior_at_risk_qbi"
            if chain:
                basis_qbi["more"] = {"prior_suspended_qbi": by_704d["tracking_next"]}
            entry["amount"] = amount
        elif "prior_at_risk_qbi" in k1:
            raise ValueError(f"{what}: prior_at_risk_qbi is for a K-1 with QBI and an at-risk carryover")
        if by_basis and not at_risk:
            if passive_k1 and any(v for c, v in list(col_c.items()) + [(c, _d(v, f"{what} prior_suspended {c}")) for c, v in
                                                                   (k1.get("prior_suspended") or {}).items()]
                                  if c != "ordinary"):
                raise ValueError(f"{what}: QBI from a passive K-1 whose losses basis limits is figured when the losses "
                                 f"are box 1 only; other losses or deductions are not supported ({TODO})")
            amount, basis_qbi = qbi_after_basis(k1, what, allowed, col_c, amount, t.get("year"))
            basis_qbi["key"] = "prior_suspended_qbi"
            entry["amount"] = amount
        elif "prior_suspended_qbi" in k1 and not by_basis:
            raise ValueError(f"{what}: prior_suspended_qbi is for a K-1 with QBI and losses suspended by basis")
        if basis_qbi:
            # Freed losses that box 1 income of the same activity absorbs leave Form 8582 no loss: allowed this year.
            if passive_k1 and net["ordinary"] < 0:
                freed = basis_qbi["freed"]
                # Box 1 income of the same activity absorbs the oldest freed losses; the rest goes to Form 8582.
                absorbed = sum((r["amount"] for r in freed), Decimal(0)) + net["ordinary"]
                if absorbed > 0:
                    from .rentals import fifo_qbi
                    qbi_absorbed, freed = fifo_qbi(freed, absorbed)
                    t["qbi_prior_allowed"] = t.get("qbi_prior_allowed", Decimal(0)) + qbi_absorbed
            else:
                t["qbi_prior_allowed"] = t.get("qbi_prior_allowed", Decimal(0)) + basis_qbi["prior_qbi_allowed"]
        carried = sum((r["amount"] for r in freed), Decimal(0))
        losses = [-x for _, _, x in passive if x < 0]
        priors = sum((prior_passive.get(cls, Decimal(0)) for cls, _, _ in passive), Decimal(0))
        if losses or priors:
            # Regulations section 1.199A-3(b)(1)(iv): only the part of the loss allowed is QBI this year (in
            # proportion, Example 1); the prior losses allowed are QBI by the QBI Loss Tracking Worksheet, a loss from
            # a separate trade or business. Figured after Form 8582 (irontax.pipeline).
            loss = sum(losses, Decimal(0)) - carried   # this year's loss; the freed earlier losses are tracked
            if losses and (any(x > 0 for _, _, x in passive) or (amount > 0 and loss > 0) or -amount > loss):
                raise ValueError(f"{what}: QBI from a K-1 whose passive loss Form 8582 may limit is figured when each "
                                 f"of its passive activities has a loss and its QBI is a loss no larger than those "
                                 f"losses; other cases are not supported ({TODO})")
            from .rentals import _qbi_tracking
            tracking = _qbi_tracking(k1.get("prior_passive_qbi"), priors, t.get("year"), what, "prior_passive_qbi",
                                     "the prior_passive total", "a K-1 with QBI") if priors else []
            tracking = sorted(tracking + freed, key=lambda r: r["year"])
            pending = {"k1": what, "entry": entry, "amount": amount, "loss": loss, "tracking": tracking,
                       "carried": carried}
            t.setdefault("qbi_passive", []).append(pending)
        elif "prior_passive_qbi" in k1:
            raise ValueError(f"{what}: prior_passive_qbi is for a K-1 with QBI and a prior passive loss")
        f["k1_qbi"] += amount
        t["qbi"].append(entry)
    return {"material_participation": mp, "net": net, "form_6198": at_risk,
            "at_risk_carryforward": at_risk["carryforward"] if at_risk else Decimal(0),
            **({"qbi_passive": t["qbi_passive"][-1]} if q is not None and t.get("qbi_passive")
               and t["qbi_passive"][-1]["k1"] == what else {}),
            **({"qbi_basis": basis_qbi} if q is not None and basis_qbi else {})}


def fold_debt_financed_interest(k1: dict, what: str, code: str, investment_box: str) -> dict:
    """Box 13 code AC (S corporation box 12 code AC), interest expense allocated to debt-financed distributions, by the
    use of the proceeds: investment interest (added to ``investment_box``) or personal interest (``code`` + "_personal",
    which only reduces basis). Returns the K-1 with ``code`` folded in."""
    amount = _d(k1.get(code, 0), f"{what} {code}")
    if not amount:
        return k1
    if amount < 0:
        raise ValueError(f"{what}: {code} (interest expense allocated to debt-financed distributions) can't be negative")
    use = k1.get("debt_financed_distribution_use")
    if use not in ("investment", "personal", "business"):
        raise ValueError(f"{what}: {code}, interest expense allocated to debt-financed distributions, depends on the use "
                         f"of the distributed debt proceeds: give debt_financed_distribution_use as investment, "
                         f"personal or business")
    if use == "business":
        raise ValueError(f"{what}: {code} for proceeds used in a trade or business goes on Schedule E line 28 with the "
                         f"material participation and passive activity rules, which is not supported ({TODO})")
    folded = {k: v for k, v in k1.items() if k != code}
    key = investment_box if use == "investment" else code + "_personal"
    folded[key] = _d(k1.get(key, 0), f"{what} {key}") + amount
    return folded


def fold_code_q(k1: dict, what: str) -> dict:
    """Box 11 code Q, Fannie Mae or Freddie Mac qualified preferred stock: Schedule D line 5 or 12, as boxes 8 and 9a."""
    st = _d(k1.get("box11q_short_term", 0), f"{what} box11q_short_term")
    lt = _d(k1.get("box11q_long_term", 0), f"{what} box11q_long_term")
    if not (st or lt):
        return k1
    if _flag(k1, "financial_institution", what):
        raise ValueError(f"{what}: a financial institution reports box 11 code Q under the Instructions for Form 4797 "
                         f"and Rev. Proc. 2008-64, which is not supported ({TODO})")
    for amount, box in ((st, "box8"), (lt, "box9a")):
        other = _d(k1.get(box, 0), f"{what} {box}")
        if amount and other and (amount > 0) != (other > 0):
            raise ValueError(f"{what}: box 11 code Q of the opposite sign to {box} is not supported: how basis limits "
                             f"the netted amount is not given ({TODO})")
    folded = {k: v for k, v in k1.items() if k not in ("box11q_short_term", "box11q_long_term")}
    folded["box8"] = _d(k1.get("box8", 0), f"{what} box8") + st
    folded["box9a"] = _d(k1.get("box9a", 0), f"{what} box9a") + lt
    return folded


def fold_code_s(k1: dict, what: str, boxes: tuple) -> tuple:
    """Partnership box 11 code S or S corporation box 10 code S, non-portfolio capital gain (loss): the short-term and
    long-term totals go on Schedule D lines 5 and 12, as boxes 8 and 9a (S corporation 7 and 8a) do, so they are added
    to those boxes. ``boxes`` is (code S short-term key, code S long-term key, short-term box, long-term box). Returns
    the K-1 with them added and the amount Form 8960 line 5b takes out of net investment income."""
    s_st, s_lt, st_box, lt_box = boxes
    st, lt = _d(k1.get(s_st, 0), f"{what} {s_st}"), _d(k1.get(s_lt, 0), f"{what} {s_lt}")
    if not (st or lt):
        return k1, Decimal(0)
    for amount, box in ((st, st_box), (lt, lt_box)):
        other = _d(k1.get(box, 0), f"{what} {box}")
        if amount and other and (amount > 0) != (other > 0):
            raise ValueError(f"{what}: a non-portfolio capital gain (loss) (code S) of the opposite sign to {box} is "
                             f"not supported: how basis limits the netted amount is not given ({TODO})")
    if not _flag(k1, "material_participation", what):
        raise ValueError(f"{what}: a non-portfolio capital gain (loss) (code S) from a passive activity goes through "
                         f"Form 8582, which is not supported ({TODO})")
    trading = _flag(k1, "trading_business", what)
    if not trading and (st < 0 or lt < 0):
        raise ValueError(f"{what}: a non-portfolio capital loss (code S) from a trade or business that is not trading "
                         f"comes out of Form 8960 on line 5b with the capital loss limit, which is not supported ({TODO})")
    folded = {k: v for k, v in k1.items() if k not in (s_st, s_lt)}
    folded[st_box] = _d(k1.get(st_box, 0), f"{what} {st_box}") + st
    folded[lt_box] = _d(k1.get(lt_box, 0), f"{what} {lt_box}") + lt
    return folded, (Decimal(0) if trading else st + lt)


def finish(t: dict, rows: list) -> dict:
    if t["passive_box10"] and any(x["loss"] or x["prior"] for x in t["passive"]):
        raise ValueError(f"{', '.join(t['passive_box10'])}: a passive section 1231 amount with passive losses needs "
                         f"Form 8582 Part IX (losses on more than one form), which is not supported ({TODO})")
    return {"rows": rows, "facts": t["facts"], "qbi": t["qbi"], "passive": t["passive"],
            "qbi_passive": t.get("qbi_passive", []), "qbi_prior_allowed": t.get("qbi_prior_allowed", Decimal(0)),
            "section_179": t["section_179"], "gross_farming": t["gross_farming"],
            "farm_income_averaging": t["farm_income_averaging"]}


def credits(f: dict, k1: dict, a: dict, what: str, year: int) -> dict:
    """Box 15 codes on Form 3800 Part III (CREDITS, and code M), code O (backup withholding) on Form 1040 line 25c,
    code H (taxes paid on undistributed capital gains by a RIC or REIT) on Schedule 3 line 13a, code AC (biodiesel,
    renewable diesel or sustainable aviation fuels) through Form 8864 line 10 to Form 3800 Part III line 1l or 1ff.
    Credits from a passive activity go to Form 8582-CR (rule fed.ind.form_8582cr): line 1a when they come from a
    rental real estate activity with active participation (passive_credits_from_rental_real_estate, asked when
    active_participation is true), otherwise line 4a (all other passive activity credits); low-income housing credits
    (codes A-D) go to line 3a, for property placed in service and an interest acquired after 1989 (Part IV), or to
    line 2a before 1990 (Part III). The empowerment zone credit (code L) is refused by name. Codes AP-AU, bond
    credits, go on Form 8912 (BOND_CREDITS; code AP with its interest's taxable income, creb_taxable_income).
    Code E and box 20 code D, qualified rehabilitation expenditures (rental real estate, and other), are combined on
    Form 3468 Part VII line 1g; line 1j is 4% of them in each year of the 5-year period beginning with the year the
    building was placed in service (rehabilitation_credit_period), a specified credit (line 3, Form 3800 Part III
    line 4k). From a passive activity, code E goes to Form 8582-CR line 2a and code D to line 4a. The 2024
    transition rule (lines 1h and 1i) is refused by name."""
    amounts = {b: a[b] for b in (*CREDITS, "box15m", "box15o", "box15h", "box15ac", "box15f", "box15g", "box15ap",
                                 *BOND_CREDITS, "box15bc", "box15e", "box20d") if a[b]}
    if not amounts:
        return {}
    if any(v < 0 for v in amounts.values()):
        raise ValueError(f"{what}: box 15 credits can't be negative")
    for box, fact in BOND_CREDITS.items():
        f[fact] += a[box]
    if a["box15ap"]:
        if "creb_taxable_income" not in k1:
            raise ValueError(f"{what}: box 15 code AP (clean renewable energy bond credit) needs creb_taxable_income, the "
                             f"taxable income for the year attributable to this interest (Form 8912, line 12 limitation)")
        free = [n for n in range(1, CREB_SLOTS + 1) if not f[f"f8912_creb{n}_credit"]]
        if not free:
            raise ValueError(f"{what}: clean renewable energy bond credits from more than {CREB_SLOTS} interests are "
                             f"not figured ({TODO})")
        f[f"f8912_creb{free[0]}_credit"] = a["box15ap"]
        f[f"f8912_creb{free[0]}_taxable_income"] = _d(k1["creb_taxable_income"], f"{what} creb_taxable_income")
    for flag in ("active_participation", "passive_credits_from_rental_real_estate"):
        if flag in k1 and not isinstance(k1[flag], bool):
            raise ValueError(f"{what}: {flag} must be given as true or false")
    passive = bool(set(amounts) - {"box15o", "box15h", "box15ap", "box15bc", *BOND_CREDITS}) and _flag(
        k1, "credits_from_passive_activity", what)
    before_1990 = False
    if passive:
        if set(amounts) & {"box15a", "box15b", "box15c", "box15d"}:
            before_1990 = _flag(k1, "low_income_housing_before_1990", what)   # line 2a (Part III), else line 3a
        if a["box15l"]:
            raise ValueError(f"{what}: the empowerment zone employment credit from a passive activity (Form 3800 line "
                             f"24) is not figured ({TODO})")
    # Form 8582-CR line 1a (rental real estate with active participation) or line 4a ("All Other Passive Activity
    # Credits"), by the Form 3800 line they are allowed on.
    general_passive = bool(set(amounts) - {"box15o", "box15h", "box15ap", "box15bc", *BOND_CREDITS,
                                           "box15a", "box15b", "box15c", "box15d", "box15e", "box15f", "box15g", "box20d"})
    line = "4a"
    if passive and general_passive:
        if k1.get("passive_credits_from_rental_real_estate") is True:
            line = "1a" if _flag(k1, "active_participation", what) else "4a"
        elif k1.get("active_participation") is True:
            line = "1a" if _flag(k1, "passive_credits_from_rental_real_estate", what) else "4a"
    to = {"gbc_current_nonpassive": f"f8582cr_line{line}_other",
          "gbc_specified_current": f"f8582cr_line{line}_specified"} if passive else {}
    hl = "2a" if before_1990 else "3a"
    housing = {"gbc_current_nonpassive": f"f8582cr_line{hl}_other",
               "gbc_specified_current": f"f8582cr_line{hl}_specified"} if passive else {}
    for box, fact in CREDITS.items():
        f[(housing if box in ("box15a", "box15b", "box15c", "box15d") else to).get(fact, fact)] += a[box]
    if a["box15m"]:
        small = _flag(k1, "research_credit_eligible_small_business", what)
        fact = "gbc_specified_current" if small else "gbc_current_nonpassive"
        f[to.get(fact, fact)] += a["box15m"]
    if a["box15e"] or a["box20d"]:
        # Form 3468 Part VII: line 1g (code E and box 20 code D combined) x 4% on line 1j, "allowed ratably over a
        # 5-year period beginning in the tax year that the qualified rehabilitated building is placed in service".
        if year == 2024 and _flag(k1, "rehabilitation_transition_rule", what):
            raise ValueError(f"{what}: qualified rehabilitation expenditures under the transition rule (Form 3468 "
                             f"lines 1h and 1i, the 10% and 20% credits) are not figured ({TODO})")
        if _flag(k1, "rehabilitation_credit_period", what):
            for box, line in (("box15e", "2a"), ("box20d", "4a")):
                if a[box]:
                    fact = f"f8582cr_line{line}_specified" if passive else "gbc_specified_current"
                    f[fact] += _cents(a[box] * Decimal("0.04"))
    f["federal_withholding"] += a["box15o"]
    f["other_refundable_credits"] += a["box15h"]   # Schedule 3 line 13a (Form 1040 line 31)
    if a["box15ac"]:
        # Instructions for Form 8864 (Rev. December 2025), line 11: line 1l, or 1ff for the SAF credit; both are
        # Part III lines 1a-1zz. The small agri-biodiesel producer credit (its 15-million-gallon limitation) is not
        # figured, and the revision for 2024 is not stored.
        if year < 2025:
            raise ValueError(f"{what}: box 15 code AC (S corporation box 13 code AC) for {year}: the Form 8864 "
                             f"instructions for that year are not stored ({TODO})")
        if _flag(k1, "small_agri_biodiesel_statement", what):
            raise ValueError(f"{what}: box 15 code AC with a small agri-biodiesel producer credit statement: the "
                             f"15-million-gallon limitation (Form 8864, line 10) is not figured ({TODO})")
        f[to.get("gbc_current_nonpassive", "gbc_current_nonpassive")] += a["box15ac"]
    for box, key in RENTAL_CREDIT_LINE.items():
        if not a[box]:
            continue
        stated = str(k1.get(key, "")).strip().lower()
        if not re.fullmatch(r"1[a-z]{1,2}|4[a-z]", stated):
            raise ValueError(f"{what}: {box} (S corporation box 13 code {box[5:].upper()}): give {key}, the Form "
                             f"3800 Part III line of the credit the statement identifies (1a-1zz, or 4a-4z for a "
                             f"specified credit); a credit not on Form 3800 Part III is not supported ({TODO})")
        fact = "gbc_specified_current" if stated.startswith("4") else "gbc_current_nonpassive"
        if box == "box15bc":
            if _flag(k1, "transferred_credit_bc_passive", what):
                fact = {"gbc_current_nonpassive": "f8582cr_line4a_other",
                        "gbc_specified_current": "f8582cr_line4a_specified"}[fact]
        elif passive:
            # Form 8582-CR: code F is rental real estate (line 1a with active participation, else line 4a); code G,
            # other rental credits, is line 4a.
            rre = box == "box15f" and _flag(k1, "active_participation", what)
            fact = {"gbc_current_nonpassive": f"f8582cr_line{'1a' if rre else '4a'}_other",
                    "gbc_specified_current": f"f8582cr_line{'1a' if rre else '4a'}_specified"}[fact]
        f[fact] += a[box]
    return amounts


def prepare(k1s: list, year: int, totals: dict | None = None) -> dict:
    """Partner K-1s -> per-K-1 rows, the passive activities for Form 8582, and the facts they give the return.
    ``totals`` (from new_totals) lets S corporation K-1s already placed share the facts and Form 8582."""
    t = totals or new_totals()
    t["year"] = year
    rows, sales = [], []
    for i, k1 in enumerate(k1s, 1):
        what = f"K-1 {i} ({k1.get('partnership', 'partnership')})"
        for key in k1:
            if key not in MONEY + BOOLS + OTHER or key == "box13ac_personal":
                raise ValueError(f"{what}: {key} is not supported ({TODO})")
        form = str(k1.get("form", "1065"))
        if form not in ("1065", "8865"):
            raise ValueError(f"{what}: form is '1065' (a domestic partnership) or '8865' (a foreign partnership, whose "
                             "Schedule K-1 boxes are placed as on Schedule K-1 (Form 1065))")
        if "beginning_basis" not in k1:
            raise ValueError(f"{what}: beginning_basis (worksheet line 1, the basis at the end of the prior year) "
                             "is required")
        k1, code_s_nii = _fold_k1(k1, what)
        a = {k: _d(k1.get(k, 0), f"{what} {k}") for k in MONEY}
        if a["box13n"] < 0:
            raise ValueError(f"{what}: box13n (educational assistance benefits) can't be negative")
        if a["box13m"] < 0:
            raise ValueError(f"{what}: box13m (amounts paid for medical insurance) can't be negative")
        if a["box13l"] and year >= 2026:
            raise ValueError(f"{what}: box 13 code L (deductions, portfolio income (other)) \"doesn't apply to Form 1040 "
                             f"filers\" from 2026 ({TODO})")
        if a["box19d"] and year < 2025:
            raise ValueError(f"{what}: box 19 code D (deemed distributions of money) is on Schedule K-1 from 2025")
        if a["box6b"] > a["box6a"]:
            raise ValueError(f"{what}: box6b (qualified dividends) can't exceed box6a")
        w = basis(k1, what)
        sale = excess_distribution_sale(k1, w, year, what)
        if sale:
            sales.append(sale)

        def at_risk_rule(net, loss_allowed, other_ded=Decimal(0), k1=k1, a=a, what=what):
            # At risk (section 465, Form 6198): applies to the losses the basis limit allows.
            if loss_allowed or _d(k1.get("prior_at_risk", 0), f"{what} prior_at_risk") or (other_ded and k1.get("all_at_risk") is False):
                if not _flag(k1, "all_at_risk", what):
                    return form_6198(k1, a, net["ordinary"], what)
                if "at_risk" in k1 or k1.get("prior_at_risk"):
                    raise ValueError(f"{what}: all_at_risk is true, so at_risk and prior_at_risk can't be given")
            elif "all_at_risk" in k1 and not isinstance(k1["all_at_risk"], bool):
                raise ValueError(f"{what}: all_at_risk must be given as true or false")
            return None
        placed = place(t, k1, what, a, w["line15d"], w["line15c"], at_risk_rule)
        placed["credits"] = credits(t["facts"], k1, a, what, year)
        ccf(t, k1, a["box20s"], a["ccf_tax_and_interest"], "box 20 code S", what)
        if a["box15ax"] or a["box15ax_carryover"]:   # box 15 code AX: Form 8933 recapture through Form 4255
            if a["box15ax"] < 0 or not 0 <= a["box15ax_carryover"] <= a["box15ax"]:
                raise ValueError(f"{what}: box15ax (carbon oxide sequestration credit recapture) can't be negative, and "
                                 "box15ax_carryover is from 0 to box15ax")
            if "box15ax_carryover" not in k1:
                raise ValueError(f"{what}: box 15 code AX goes on Form 4255 line 2a column (h): give box15ax_carryover, "
                                 "the part that reduces your Form 8933 credit carryover (column (i)); the rest recaptures "
                                 "credit applied against tax (column (j), Schedule 2 line 1y)")
            if a["box15ax_carryover"]:
                raise ValueError(f"{what}: box15ax_carryover reduces a general business credit carryover, which is not "
                                 f"tracked here: reduce the carryover yourself and state Form 4255 column (j) ({TODO})")
            t["facts"]["f4255_8933_recapture"] += a["box15ax"] - a["box15ax_carryover"]
        if a["box20ai"]:   # box 20 code AI: section 409A interest and additional tax, Schedule 2 line 17h
            if a["box20ai"] < 0:
                raise ValueError(f"{what}: box20ai (section 409A interest and additional tax) can't be negative")
            t["facts"]["other_taxes"] += a["box20ai"]
        if a["box20aq"]:   # box 20 code AQ: Schedule SE line 1b
            if a["box20aq"] < 0:
                raise ValueError(f"{what}: box20aq (conservation reserve program payments) can't be negative")
            if _flag(k1, "social_security_benefits_received", what):
                t["facts"]["k1_se_earnings"] -= a["box20aq"]
        if a["box20an"] and _flag(k1, "farm_income_averaging", what):
            t["farm_income_averaging"] = True   # the partner's share for Schedule J line 2a (sj_elected_farm_income)
        if (a["box20ae"] or a["box20af"] or a["box20ag"]) and _flag(k1, "form_8990_required", what):
            raise ValueError(f"{what}: box 20 codes AE, AF and AG are for Form 8990 (the business interest expense "
                             f"limit), which is not figured ({TODO})")
        t["facts"]["f8960_line5b"] -= code_s_nii   # code S gains of a nonpassive, non-trading business
        rows.append({"partnership": k1.get("partnership"), "form": form, "worksheet": w, **placed,
                     "ending_basis": w["line18"], "suspended": w["suspended"]})
    return {**finish(t, rows), "sales": sales}
