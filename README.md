# IronTax

**A tax engine that shows its work, cites its sources, and says so when it doesn't know.**

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab)
![runtime deps: 0](https://img.shields.io/badge/runtime%20deps-0-brightgreen)
![tax years](https://img.shields.io/badge/federal%201040-2024%20%C2%B7%202025%20%C2%B7%202026-1f6feb)
[![CI](https://github.com/RealDealCPA-VR/IronTax/actions/workflows/ci.yml/badge.svg)](https://github.com/RealDealCPA-VR/IronTax/actions/workflows/ci.yml)
![benchmark](https://img.shields.io/badge/benchmark-528%2F528-brightgreen)
![offline](https://img.shields.io/badge/runs-fully%20offline-555)

Most tax software gives you a number. IronTax gives you the number, the line-by-line trace that produced
it, the official text behind every figure (quoted from a stored, hashed copy of the IRS document), a
classification of how far you can rely on it, and a list of what a preparer still has to check. When it
can't do something, it says so. It does not guess.

* 🧾 **Every figure has a source.** No amount, citation or quote enters the knowledge base from memory.
  Each one is quoted from an official document stored with its SHA-256, and re-verified on every run.
* 🔍 **Every result has a trace.** Each step names its form line, its expression, its value and its authority.
* ⚖️ **Every conclusion is classified:** *established*, *conditional*, *uncertain* or *unsupported*, with the reasons.
* 🛑 **No silent gaps.** A provision that isn't built yet is a *guard*. If it may apply, or can't be ruled
  out, the affected results are marked and a preparer escalation is raised. Where a different method is
  required, the engine abstains instead of guessing.
* 🧪 **Proven against the published tables.** Every row of the IRS Tax Table and every cell of the EIC Table,
  for every supported year, is re-run through the full engine on every benchmark run.
* 🔌 **Zero runtime dependencies.** Pure Python standard library, fully offline. CLI, Python SDK, MCP
  server, REST API and a local GUI.

## By the numbers

| | |
|---|---|
| IRS Tax Table values reproduced exactly | **24,744 / 24,744** (8,248 rows × 2024, 2025, 2026) |
| EIC Table cells reproduced exactly | **32,966 / 32,966** (10,712 + 10,998 + 11,256) |
| California Tax Table values reproduced exactly | **6,006 / 6,006** (1,001 rows × 3 columns × 2024, 2025) |
| Benchmark cases (expected values from outside the engine) | **528 / 528**, false certification **0.0** |
| Executable rules & coverage guards | **212** (177 calculation rules, 35 coverage guards) |
| Authority excerpts verified against stored sources | **1,395 / 1,395**, 0 unverified |
| Official source snapshots, hash-checked | **711** |
| Tests | **2,766** passing; CI runs them on Linux and Windows, Python 3.11–3.13 |
| Language-model calls needed | **0** |

## See it work

A 2026 joint return with two children, $98,000 in wages and $1,500 given to charity without itemizing:

```
$ irontax calc --year 2026 --target total_tax --target refund --trace \
    --facts '{"filing_status":"mfj","wages":98000,"federal_withholding":6100,
              "qualifying_children_under_17":2,"taxpayer_valid_ssn":true,
              "nonitemizer_cash_contributions":1500}'
total_tax: 2823
refund: 3277

trace (excerpt):
  fed.ind.deduction Form 1040, line 12f (from 2026): 0 if uses_itemized else (nonitemizer_charitable_deduction if form_has_line_12f else 0) = 1500
  fed.ind.taxable_income Form 1040, line 15: max(0, taxable_income_before_floor) if adoption_part3_ok else 0 = 64300.00
  fed.ind.regular_tax Form 1040, line 16: ... = 7223
  fed.ind.total_tax Form 1040, line 24 (2026: line 24a): income_tax_after_credits + other_taxes_total = 2823.00
  fed.ind.payments Form 1040, line 34: max(0, total_payments - tax_line24c) = 3277.00
```

`irontax resolve` turns a case into a full **work product**. Running `irontax resolve examples/mfj-two-children.json`
(a 2024 joint return with $150,000 of wages and two children) resolves as **conditional** (`releasable: yes`):
`$12,066` total tax, `$66` owed, with 235 stated default conditions listed for the preparer to confirm with the client.

When a coverage guard fires — for example, a 2025 single filer under age 50 who contributes `$9,000` to a
traditional IRA (above the `$7,000` statutory limit) without Form 5329 Part III — the work product comes back
*not releasable* and explains why:

```
| ira_deduction | $7,000 | Supported subject to specified conditions |
| total_tax     | $7,515 | Uncertain or dependent on additional facts |
| refund        | $4,485 | Uncertain or dependent on additional facts |

- [required] unsupported provision: A preparer must evaluate Excess contributions to traditional IRAs
  (IRC §4973, Form 5329 Part III): Traditional IRA contributions (combined with any Roth IRA contributions)
  exceed the annual statutory contribution limit ($7,000, or $8,000 age 50+, for 2024-2025; ...) ...
- [required] policy no-release-with-uncertain: Uncertain conclusions must be resolved (facts obtained,
  provisions computed by a preparer) before release.
```

The work product also contains the cited authorities with their verification status, an independent
re-computation that the result must survive, the elections the client could make, and the full trace.

## How it thinks

* **Forward (compliance):** facts → issues → governing rules → traced calculation → authority →
  independent challenge → validation → classified conclusions and escalations.
* **Backward (planning):** an objective → permitted elections and actions, each simulated by the
  engine, ranked, and always reported as **proposed**, never as done. Steps are ordered by
  prerequisites and deadlines. Filing due dates come from the case's `calendar`, never guessed,
  and a step whose deadline has passed (`as_of`) is rejected. Retirement actions (2024-2026) propose the
  deductible traditional IRA contribution (yours and your spouse's) and the maximum SEP-IRA contribution
  from the Pub. 560 worksheet, with the amount each sets.

A language model is **optional** and kept on a short leash. It can propose facts (its quotes are checked
against the case text), point to issues in the catalog and raise reviewer questions. It never
computes tax and never certifies a result.

## What it covers today

**Federal individual income tax (Form 1040), tax years 2024, 2025 and 2026.** One rule per provision,
with year-keyed parameters. A return cites only the authorities in effect for its year.

| | 2024 | 2025 | 2026 |
|---|---|---|---|
| Amounts from | Rev. Proc. 2023-34 | Rev. Proc. 2024-40 + Pub. L. 119-21 | Rev. Proc. 2025-32 + Pub. L. 119-21 |
| Standard deduction (single / MFJ / HOH) | $14,600 / $29,200 / $21,900 | $15,750 / $31,500 / $23,625 | $16,100 / $32,200 / $24,150 |
| Child tax credit | $2,000 | $2,200, filer SSN required | $2,200, filer SSN required |
| Schedule 1-A (tips, overtime, car-loan interest, seniors) | — | ✓ | ✓ |
| Line 12f charitable deduction for non-itemizers | — | — | ✓ (up to $1,000 / $2,000 joint, included when deciding whether to itemize) |
| Tax Table / EIC Table match | 100% / 100% | 100% / 100% | 100% / 100% |

All three years include:
* **Income and AGI:** wages, interest, dividends, and capital gains and losses. Schedule D is computed from its
  lines or from a list of sales (Form 8949 with the Pub. 550 holding period and each year's check boxes), with the
  §1211(b) loss limit, the capital loss carryover into the year, and the carryover to next year. Section 1256
  contracts (futures, nonequity options) go through Form 6781 Part I: 40% short-term, 60% long-term.
* **Self-employment tax:** Schedule SE, with each year's Social Security wage base.
* **QBI deduction:** Form 8995, and Form 8995-A above the threshold for up to eight trades or businesses (filled from the case's Schedules K-1, with the return's own Schedule C or F as one more column) (the W-2 wage
  and UBIA limit, the phased-in reduction, the Schedule A applicable percentage for a specified service business, and
  Schedule C loss netting with the carryforward),
  with REIT/PTP income, both loss carryforwards and the income limitation. For 2026: the $75,000 / $150,000
  phase-in range and the $400 minimum deduction for active QBI. A QBI deduction from a prepared form can still
  be given instead.
* **Deduction:** standard or itemized. Schedule A is computed from its lines: the 7.5% medical floor, the SALT
  limit ($10,000 for 2024; from 2025 the $40,000/$40,400 limit with its MAGI phasedown worksheet), and for 2026
  the mortgage insurance premiums worksheet, the 0.5% charitable floor and the overall limitation. For 2024 and 2025
  it also runs Pub. 936 Table 1 (the mortgage debt limits) and Pub. 526 Worksheet 2 (the charitable percentage limits
  and the amount to carry over). Gambling winnings go on Schedule 1 line 8b and gambling losses are itemized only up
  to the winnings (from 2026, only 90% of the losses, P.L. 119-21 §70114). Form 4952 (2024-2026) limits investment interest to net investment income for
  line 9 and carries the rest forward. A Schedule A total can still be supplied instead.
* **Tax:** the Tax Table, the Tax Computation Worksheet, the Qualified Dividends and Capital Gain Tax Worksheet, and
  the Schedule D Tax Worksheet (28% rate gain, unrecaptured section 1250 gain, Form 4952 line 4g), each checked against
  an independent IRC §1(h) computation.
* **Other taxes:** Additional Medicare Tax (Form 8959, wages, self-employment income and RRTA compensation, with the
  withholding reconciliation to line 25c) and the net investment income tax (Form 8960).
* **Alternative minimum tax:** Form 6251 for 2024–2026, including the 2026 phase-out reset ($500,000 / $1,000,000 at 50%), the married-filing-separately add-back, Part III capital-gain rates reusing the regular-tax worksheets, the senior deduction add-back, and the AMT foreign tax credit, claimed without Form 1116 or figured on an AMT Form 1116 under the simplified limitation election (with the AMT Worksheet for Line 18); itemizers who give only a total are asked for Schedule A taxes only when AMT is possible.
* **Kiddie tax:** Form 8615 for 2024–2026: the child's net unearned income taxed at the parent's rate (with other children's share on line 12b) against the child's own tax, whichever is larger, with qualified dividends and capital gains split by the Line 5 Worksheets and taxed through the Qualified Dividends and Capital Gain Tax Worksheet at each filing status.
* **Child's interest and dividends on the parent's return:** Form 8814 for 2024–2026, with the child's qualified dividends and capital gain distributions kept at their preferential rates on the parent's Form 1040 lines 3a and 7, the rest on Schedule 1, the 10% tax on line 16, and the amounts carried into the NIIT, the QBI limit and Form 6251.
* **Form 5329, all parts:** early distributions, the 10% tax on Coverdell, QTP and ABLE distributions, the 6% taxes on excess contributions to IRAs, Roth IRAs, Coverdell ESAs, Archer MSAs, HSAs and ABLE accounts (capped by the year-end value, with last year's excess carried in), excess accumulation, and from 2026 the Trump account taxes (Parts X and XI; the final 2026 form caps Part X at the account's year-end value too).
* **IRA basis and Roth IRAs:** Form 8606 Parts I-III. Basis is prorated across distributions, conversions and the year-end value (a backdoor Roth comes out to 0 taxable). Line 14 carries the basis to next year, and nonqualified Roth distributions are ordered by contribution basis, then conversion basis. Contribute and take a distribution or convert in the same year while covered by a workplace plan, and Pub. 590-B Worksheet 1-1 figures the nontaxable part (the publication's own Rose Green example is a source-proven benchmark case), with modified AGI for the IRA deduction using its taxable part. On a joint return where both spouses have basis, each gets their own Form 8606.
* **Pensions with after-tax contributions:** the Simplified Method Worksheet (lines 1-11, Tables 1 and 2) figures the tax-free part of each payment and the cost recovered so far (line 10, needed next year). The General Rule (Pub. 939) abstains.
* **Farmland installments (2026):** Form 1062. The net income tax on a sale of qualified farmland to a qualified farmer is refigured without the gain (Tax Table, Tax Computation Worksheet or the capital gain worksheet). The first 25% goes on line 24b, and the full liability goes on Schedule 3 line 13e. IronTax abstains where the refigure needs a method or credit it can't redo.
* **Federal public benefit (2026):** Schedule 3-A from the IRS draft: the refunded part of the EIC, ACTC, refundable AOTC and refundable adoption credit goes on line 32b when the filer declines it or neither spouse is a U.S. citizen, U.S. national or qualified alien, while the credits still offset the tax.
* **Lump-sum distributions:** Form 4972 for 2024–2026, the 20% capital gain election and the 10-year tax option with its minimum distribution allowance, annuity and estate tax lines, on line 16 and kept out of Form 6251 line 10; the other line 16 taxes (section 962, education credit recapture, Form 8621, Form 8978, section 965(i)) are carried onto line 16 when stated.
* **Foreign earned income:** the Form 2555 exclusion and housing deduction on Schedule 1, and the Foreign Earned Income Tax Worksheet that taxes the rest at the rate it would have had without the exclusion (with the capital gain excess rule for qualified dividends); the exclusions are added back wherever a modified AGI calls for them, the NIIT included.
* **Estimated tax penalty:** Form 2210 for 2024 and 2025: the $1,000 tests, the 90% / 100% / 110% safe harbors, the four installments, and the Penalty Worksheet day by day across each rate period, with withholding spread over the due dates and payments applied to the oldest shortfall first. The penalty comes off the refund or adds to the balance due (line 38). The prior-year tax is asked only when a penalty is possible.
* **Dependent care:** Form 2441 credit (with the 2026 50% schedule and second phase-down) and Part III benefits: excluded amount, taxable amount on line 1e, and the reduced expense base.
* **Depreciation (Form 4562), 2024-2025:** give the case an `assets` list (and `depreciation.profit_before_depreciation` to get Schedule C net profit): section 179 with the dollar limit, phase-out, SUV cap and business income limit; the special allowance by acquisition date (60% for 2024; 40%, or 100% after January 19, 2025); MACRS from the Pub. 946 percentage tables, extracted from the stored publication and checked to total 100%, with half-year, mid-quarter and mid-month conventions; listed property (the more-than-50% test, ADS, the passenger automobile limits); and section 197 amortization. Sell an asset by giving it a `disposed` entry: it takes the year-of-disposition depreciation (half-year, the quarter's percentage, or mid-month), its depreciation allowed or allowable to date comes from the same tables, and the sale goes straight to Form 4797 with section 1245 recapture or, for 15-year section 1250 property, the depreciation over straight line. Short years and listed-property recapture are refused by name, not guessed.
* **Sales of business property (Form 4797), 2024-2026:** give the case a `property_sales` list: each sale is placed in Part I, II or III by the instructions, section 1245 depreciation is recaptured as ordinary income, straight-line MACRS real property carries its unrecaptured section 1250 gain to the Schedule D worksheet, and the section 1231 net gain or loss is netted against the 5-year lookback (checked against the Pub. 544 example). The results flow to Schedule D line 11, Schedule 1 line 4 and Form 8960. Casualties are refused by name.
* **Partnership K-1s (Form 1065) with at-risk and passive-loss limits, 2024-2026:** give the case a `partnership_k1s` list, one entry per Schedule K-1: IronTax completes the partner's Worksheet for Adjusting the Basis of a Partner's Interest (contributions, the change in your share of liabilities, income, tax-exempt income, nondeductible expenses, distributions) and limits the losses to basis under section 704(d), pro rata by class, carrying the rest forward. Then every box goes where the Partner's Instructions say: Schedule E Part II (passive or nonpassive), royalties, interest and dividends, Schedule D lines 5 and 12, the 28% and unrecaptured section 1250 worksheets, Form 4797 line 2, charitable contributions (box 13 codes A-G, limited by basis on worksheet line 15j) on Pub. 526 Worksheet 2 by their AGI limits, investment interest, income and expenses (box 13 code H, box 20 codes A and B) on Form 4952, foreign taxes (box 21) through the basis limit, royalty deductions (box 13 code I) on Schedule E line 19, section 1256 contracts (box 11 code C) on Form 6781, cancellation of debt (box 11 code E) on Schedule 1 line 8c, gambling gains and losses (box 11 code K) on Schedule 1 line 8b and Schedule A, involuntary conversions (box 11 code B) on Form 4684 line 34, non-portfolio capital gain (box 11 code S) on Schedule D lines 5 and 12, AMT items (box 17 codes A-C) on Form 6251 lines 2l, 2k and 2d, Schedule SE line 2, QBI from box 20 code Z, Form 8960 and the EIC investment income worksheet. Box 1 is held to the amount at risk on Form 6198 when some of your share isn't at risk, with the rest carried forward; give Part III's lines and the larger of the two computations applies. A section 179 deduction (box 12) goes through Form 4562 Part I to Schedule E for a nonpassive activity fully at risk. Partnership box 15 and S corporation box 13 credits go to the Form 3800 Part III lines the K-1 instructions name (low-income housing, work opportunity, research, the production and clean-energy credits, employer credits and more; the empowerment zone credit on Form 8844; other rental credits, codes F and G, on the line the partnership's statement names), and backup withholding (code O) to line 25c; passive credits go through Form 8582-CR (below). Box 14 codes B and C are taken as information (the optional methods are asked and refused by name). Passive activities run through Form 8582. Passive losses offset passive income, and the $25,000 special allowance for rental real estate you actively manage phases out from $100,000 to $150,000 of modified AGI ($12,500 and $75,000 if married filing separately and you lived apart all year; none if you didn't). Parts VI-VII then split the allowed and unallowed loss by activity. The report ends with a carryforward table: each partner's ending basis, the losses suspended by basis, the at-risk carryforward and each activity's unallowed passive loss, ready for next year. The Pub. 541 Juan and Teresa example and all three Pub. 925 passive-loss examples are source-proven benchmark cases. When business losses could pass the Form 461 threshold, Form 461 figures the excess business loss: it goes on Schedule 1 line 8p and into the NOL carried to next year, and its qualified-business part comes out of QBI.
* **S corporation K-1s (Form 1120-S) with Form 7203, 2024-2026:** give the case an `s_corporation_k1s` list. IronTax completes Form 7203 for each K-1. Distributions come out of stock basis before nondeductible expenses, and those before losses; a distribution over stock basis becomes a capital gain on Form 8949. Losses beyond stock basis run against your loan's debt basis, which a later year's net increase restores first; repaying a note with reduced basis is partly a capital gain. Part III allocates the allowed losses and deductions pro rata (charitable contributions from box 12 codes A-G included, on to Pub. 526 Worksheet 2) and carries the rest forward. Every box then follows the partnership path (passive activities share one Form 8582) with no self-employment tax; box 11's section 179 deduction takes Form 7203 line 41 and Form 4562 (2024-2025). Box 10 codes E and F (GILTI or net CFC tested income, and subpart F inclusions) go on Schedule 1 lines 8o and 8n, added to anything figured from your own CFCs. An officer who takes distributions with less in wages is flagged for a reasonable compensation review, citing the Form 1120-S instructions. A shareholder with amounts not at risk gets the Form 6198 limit on box 1, and the disallowed loss carries forward.
* **Estate and trust K-1s (Form 1041), 2024-2026:** give the case an `estate_trust_k1s` list, one entry per beneficiary's Schedule K-1. Interest, tax-exempt interest, ordinary and qualified dividends, net investment income for Form 4952, other portfolio and nonbusiness income (Schedule E line 33, and net investment income), business and rental income (passive on Form 8582, or nonpassive) with the directly apportioned depreciation, depletion and amortization, net short- and long-term capital gain (with the 28% rate and unrecaptured section 1250 parts), the estate tax deduction on income in respect of a decedent, capital loss, NOL and ATNOL carryovers and excess deductions on termination (section 67(e) expenses on Schedule 1 line 24k, itemized deductions on their Schedule A lines) (the long-term capital loss also on the 28% and unrecaptured section 1250 gain worksheets), the credit for estimated taxes (a January 15 payment on Form 2210), backup withholding, the net investment income tax adjustment (Form 8960 line 7 and MAGI) the AMT items (code A on Form 6251 line 2j, codes G-I with the other AMT adjustments; codes B-F flag Part III's refigured capital gains, reported as not implemented when the AMT applies) and the section 199A information (the QBI deduction, with section 199A dividends) land on the lines the beneficiary instructions name. Foreign taxes are accepted once they are on the return's Form 1116 lines (the K-1 gives no categories). Credits whose Form 3800 Part III line the K-1 instructions name (codes C, D, E, H, L, S and T) go to the general business credit, or through Form 8582-CR when they come from a passive activity; the rest are refused by name.
* **C corporations (Form 1120), 2024-2026:** give the case `"return": "1120"` and the corporation's lines. IronTax runs only the corporate rules, issues and guards: total income, the charitable contribution limit (10% of taxable income, after the NOL deduction when there is a carryover, with the 5-year carryover and, for 2026, the new 1% floor), the dividends-received deduction at 50%, 65% and 100% (domestic, debt-financed under section 246A from a `debt_financed_stock` list with the line 3 statement, public utility preferred, foreign, FSC and small business investment company lines, the section 245A deduction) and the section 250 deduction for GILTI and the section 247 deduction for a public utility's preferred dividends with the section 246(b) taxable income limit from the Worksheet for Schedule C (lifted in a loss year), the NOL deduction with pre-2018 NOLs first and post-2017 NOLs held to 80%, the 21% tax on Schedule J, and the amount owed or overpaid. NOL and charitable carryovers come out for next year, and the firm's review policies read the corporation's balance due. Add a `distributions` list and IronTax figures current earnings and profits on the Form 5452 worksheet and splits each distribution the way Pub. 542 does: current E&P pro rata (after the preferred stock, when a distribution names its class), accumulated E&P in date order, and the rest a nondividend distribution, with a Form 5452 table.
* **Estates and trusts (Form 1041), 2024-2026:** give the case `"return": "1041"` and the entity type. IronTax figures distributable net income and the income distribution deduction on Schedule B (with the tax-exempt interest adjustment), the exemption for an estate, a simple or complex trust or a qualified disability trust, the tax on the compressed trust brackets with Schedule D Part V for qualified dividends and capital gains, the 3.8% net investment income tax on undistributed income above the top bracket, a loss year's net operating loss on Form 172, and the alternative minimum tax on Schedule I (the adjustments, the income distribution deduction on a minimum tax basis, the exemption phase-out, the 26%/28% rates and Part IV's capital gain rates and the ATNOLD with its 90% limit; the AMT foreign tax credit is refused by name when line 50 is more than line 53). Give the case its `beneficiaries` (income required, the first tier, and other amounts, the second) and the classes making up DNI, and `irontax simulate` (`examples/trust-beneficiaries.json`) builds each beneficiary's Schedule K-1 under sections 652 and 662: each first-tier beneficiary's share of DNI, the second tier's share of what is left, and each amount split by class in DNI's proportions; depreciation, depletion and amortization (box 9 codes A-C) are shared on the trust income allocable to each beneficiary, after any reserve. In the final year, excess deductions on termination and the capital loss and NOL carryovers (box 11) go to the beneficiaries succeeding to the property, on their share of the burden. With separate shares (section 663(c), `separate_shares`), each share's DNI is figured on its own, for its beneficiaries' K-1s and the distribution deduction. An electing small business trust (`fid_esbt`) has its S portion taxed separately on the ESBT Tax Worksheet at 37%, on Schedule G line 4. Each beneficiary's Form 1040 then takes its K-1. Treas. Reg. 1.652(c)-4 and 1.662(c)-4 are the tests. The 2026 tables come from Rev. Proc. 2025-32, not the stale draft instructions.
* **Passive credits, limited the way Form 8582-CR limits them:** a K-1 credit (partnership, S corporation, estate or trust) from an activity you don't materially participate in no longer stops the return. IronTax puts it on Form 8582-CR line 4 and figures line 6, the tax attributable to your net passive income (the tax with it less the tax without it, by the Tax Table, the Tax Computation Worksheet, the Qualified Dividends and Capital Gain Tax Worksheet or the Schedule D Tax Worksheet). It allows the smaller of the credit or that tax on Form 3800 and carries the rest to next year's line 4b. Specified and other credits share the limit as Worksheets 8 and 9 do. Credits from rental real estate you actively participate in get the Part II special allowance (up to $25,000 of income, phased out from $100,000 of modified AGI). Low-income housing credits for property placed in service after 1989 get the Part IV allowance (2025 and 2026). Pre-1990 housing and rehabilitation credits are still refused by name.
* **Partnership cash that outruns your basis:** when a K-1's distributions (or a drop in your share of its debt) exceed your basis, the partner basis worksheet's line 11b becomes a capital gain on Form 8949, long- or short-term by how long you've held the interest, instead of a refusal. On the S corporation side, repaying an open-account shareholder loan whose basis losses reduced now gives the ordinary Form 4797 gain the Form 7203 instructions call for. Nondeductible expenses that outrun stock basis now draw down debt basis (line 28) instead of stopping the return. And a shareholder with several loans to the company gets each one its own Form 7203 column, restored and reduced in the order Regulations section 1.1367-2 sets.
* **Rental properties and royalties on Schedule E:** list each rental house, apartment building or commercial unit with its rents and expenses. IronTax figures line 21 for each property and runs one Form 8582 across the rentals and any K-1s: the $25,000 special allowance with its phase-out, passive income absorbing passive losses, and prior-year losses coming back. Each property's allowed loss lands on line 22 and what's left is carried forward by property. Royalties count as net investment income. Rent a building to your own S corporation, or rent out bare land, and the net income is recharacterized as nonpassive the way Pub. 925 says, so it can't soak up other passive losses. Use the lake cabin yourself for a few weeks? Give the personal-use days and IronTax divides the expenses by days, applies the 14-day / 10% home test, and leaves a home rented under 15 days off Schedule E entirely. Real estate professionals who materially participate deduct the whole rental loss, with Schedule E line 43 filled in. Mark a rental as a trade or business and its income flows into the 20% QBI deduction, while a suspended passive loss stays out of QBI until it is allowed. Short-term rentals with stays averaging a week or less follow the Form 8582 rule that they are not rental activities: no $25,000 allowance, unless you materially participate and the loss is nonpassive. A vacation home you also live in gets Pub. 527 Worksheet 5-1: expenses capped at the rents in the IRS order, with the leftovers carried to next year. Rolling a year forward now carries every rental property with its unallowed passive loss and worksheet carryovers. And when you become a real estate professional, the old suspended losses come back the way the Form 8582 instructions say: against that property's income first, the rest still passive. Two blind spots are now flagged instead of silent: a prior-year commercial revitalization deduction, and the Form 8960 line 5c adjustment on S corporation stock gains when the NIIT is owed. Short-term rentals with real hospitality (stays of 30 days or less with significant personal services) are treated as the business they are, and a short-term rental you also use as a home follows the vacation-home rules instead of the passive ones. A loss with amounts not at risk (seller financing, say) goes through Form 6198 first, and the part it disallows carries forward.
* **Rebuild after a fire or storm, and pay tax only on what you didn't reinvest:** give a casualty property's replacement cost and IronTax postpones the gain the way Pub. 547 does. Only the unspent part of the insurance reaches Form 4684 and Schedule D, and the replacement property's reduced basis is shown.
* **Condemnations and the section 1033 replacement election:** mark a business property sale as a condemnation and give what the replacement property cost. IronTax reports gain only up to the unspent award, carries the rest into the replacement property's basis, and limits section 1245 recapture the way Pub. 544's examples do. Replacement property bought from a relative is checked against section 1033(i): once the year's involuntary-conversion gains top $100,000, nothing is postponed unless the relative bought it from an outsider within the replacement period. Depreciated real property takes the section 1250(d)(4) limit, so swapping a building for land still recaptures the excess depreciation.
* **Ponzi-scheme theft losses and stolen collectibles:** IronTax figures the Revenue Procedure 2009-20 safe harbor on Form 4684 Section C (95% or 75% of the qualified investment, less recoveries), with no $100 floor or 10%-of-AGI cut. An insured gain on a stolen painting or coin collection is taxed as 28% collectibles gain.
* **Insurance gains on depreciated business property:** when insurance pays more than a destroyed building's or machine's basis, IronTax runs the gain through Form 4797 Part III. Recapture is ordinary income, the rest is Form 4684 line 33 section 1231 gain, and the unrecaptured section 1250 gain is tracked.
* **Qualified disaster losses:** mark a casualty as a qualified disaster and IronTax applies the $500 floor with no 10%-of-AGI cut. It adds the net loss to the standard deduction for a filer who does not itemize, and leaves it out of the AMT add-back, as the Form 4684 instructions direct.
* **Multi-property exchanges:** swap one building for two buildings plus furniture and IronTax applies Regulations section 1.1031(j)-1. The furniture and cash are boot, and each property you receive gets its own basis.
* **Selling a business car:** the year-of-sale depreciation is cut by the convention and then capped by the luxury-auto limit, as Pub. 463 directs. Listed property on the alternative system is sold the same way.
* **Section 1250 recapture for any recovery period:** when you sell a farm building or land improvement, IronTax compares the depreciation taken with straight line, under either the half-year or the mid-quarter convention, and figures straight line the way Pub. 946 chapter 4 describes. The excess is ordinary income on Form 4797.
* **Selling goodwill and other intangibles, and related-party follow-ups:** a section 197 intangible you sell has its amortization recaptured as ordinary income, and the rest of the gain is section 1231. A loss on one sold while you keep others from the same purchase is not recognized: it raises the kept intangibles' bases in proportion (Regulations section 1.197-2(g)(1)), amortized over the rest of their 15 years and carried to next year. If a related party sells exchanged property within two years, the gain you deferred is reported as a sale in the year they sell it, with the depreciation recapture that sale would have carried.
* **Mixed-use sales and boot given up:** an asset you used partly for personal purposes is sold in two parts, as Pub. 544 directs. The business share goes to Form 4797 with its recapture. The personal share's gain goes to Schedule D, and its loss is not deductible. In a like-kind exchange, other property you give up (Form 8824 lines 12-14) is reported as a sale, and its value counts on lines 15 and 18.
* **Large installment sales: the pledge rule and section 453A interest:** two rules apply to sales over $150,000. If the obligation secures a loan, the loan proceeds count as a payment. If this year's obligations total more than $5 million, IronTax figures the interest on the deferred tax as Pub. 537 lays it out: the unrecognized gain at the top rate, times the applicable percentage, times the December underpayment rate. That interest goes on Schedule 2 (2024-2026; the December 2026 rate, 7%, is from Rev. Rul. 2026-15).
* **Related-party sales and exchanges (Form 6252 Part III, Form 8824 Part II), 2024-2026:** an installment sale to a related party (`"related_party": true`) is handled as follows. If the buyer resells within two years and no line 29 exception applies, the resale accelerates the gain on lines 30-37. The deemed payment counts as received next year. A sale of depreciable property to a related person is refused with the direction to report it as a sale, as section 453(g) requires. A like-kind exchange with a related party records its Part II answers; a disposition within two years with no exception is refused with the same direction.
* **Casualties and thefts (Form 4684 Sections A and B), 2024-2026:** list each event in `casualties` (`examples/casualty-4684.json`) with its properties' basis, insurance and fair market values. IronTax figures each property's gain or loss, the $100 reduction per event, and Worksheet 1-1, where a loss outside a declared disaster offsets only casualty gains. It then takes 10% of AGI and puts the deduction on Schedule A. A net casualty gain goes to Schedule D instead, short-term or long-term by holding period. Mark a property `"use": "business"` or `"income_producing"` and it goes to Section B instead. There its losses and gains net into Form 4797: an ordinary loss, or a section 1231 gain. Losses on income-producing property go to Schedule A.
* **Excise taxes (Forms 2290, 720 and 8849), 2024-2026:** `"return": "2290"` with a `vehicles` list (`examples/excise-2290.json`) figures each truck's heavy highway vehicle use tax from its taxable gross weight category. A vehicle first used in July pays the annual tax (the logging rate for logging vehicles); one first used later pays the Partial-Period Table I amount for its month (Table II for logging vehicles); a used truck bought from a seller who already paid pays only from the month after the sale; a `weight_increases` list figures the line 3 additional tax when a truck moves up a category, and a `credits` list the line 5 credit for a truck sold, destroyed, stolen or driven under the mileage limit; a suspended vehicle under the 5,000-mile (7,500 agricultural) limit pays nothing. `"return": "720"` (`examples/excise-720.json`) figures the abstracts from their bases: gasoline, diesel, kerosene, aviation fuels and alternative fuels by the gallon (or gallon equivalent), other fuels (IRS No. 79) at the table rate for each fuel, the biofuel and biodiesel credit recaptures (IRS Nos. 51 and 117), retail trucks, air passengers (7.5% plus the year's domestic segment tax), air freight, international and Alaska or Hawaii departures, ship passengers, communications, sport fishing equipment, fishing rods (with the $10 an article cap), bows and arrow shafts, coal, truck tires by load capacity, vaccines by the dose, foreign insurance premiums, remittance transfers (2026), inland waterways fuel, electric outboard motors, tackle boxes, indoor tanning and the PCOR fee at the year's two rates; an `automobiles` list figures Form 6197's gas guzzler tax by fuel economy rating, and Form 6627's petroleum superfund tax by the barrel and `chemicals`, `odcs`, `odc_products` and `odc_floor_stocks` lists its taxes on chemicals by the ton and ozone-depleting chemicals by the pound. An `imported_substances` list adds Part III (imported chemical substances, IRS No. 17), figured by each taxable chemical's conversion factor, by an IRS-provided rate the claimant states, or at 10% of the appraised entry value. The designated drug tax (IRS No. 142, section 5000D) is the tax whose share of tax plus price is 65% to 95% by the day of the noncompliance period. Form 7208 figures the 1% excise tax on a public company's stock buybacks (IRS No. 150): repurchases less the exceptions, retirement plan contributions and stock issued, with nothing due at $1 million or less (for an applicable specified affiliate of a foreign corporation, measured on all such affiliates' repurchases together). A `fuel_claims` list figures Schedule C claims for fuel used or sold tax-free (gallons times the rate printed on each line, with the bus rates for alternative fuel and the minimum claim amounts checked). Schedule A totals the semimonthly liability boxes and Schedule T reports two-party exchange gallons, checked against the Form 720 lines that must include them. It then completes Part III's balance due or overpayment. Not filing Form 720? The same `fuel_claims` list on `"return": "8849"` is a Schedule 1 (Form 8849) refund claim for fuel used tax-free: every line at the rate printed on Schedule 1, the bus rates on lines 6 and 7a, the allowable types of use and the $750 minimum checked, and the total on line 1a. The instructions' $805.62 LPG bus example is a source-proven benchmark case. Registered ultimate vendors (`"form_8849_schedule": 2`), fuel mixture and alternative fuel credit claims for 2024 (`3`; those credits expired after 2024), section 4081(e) and 6435 claims for a second or prior tax paid (`5`, at the Form 720 rate for each fuel; both of the instructions' examples are source-proven benchmark cases), other claims by CRN (`6`: stated refunds, with diesel-water fuel emulsion blending figured at $.046 a gallon) and registered credit card issuers (`8`) get their schedules too, each with its own minimum claims.
* **CFCs and foreign partnerships (Forms 5471, 8992 and 8865), 2024-2026:** list each controlled foreign corporation in a case's `cfcs` (`examples/cfc-8992.json`) with the shareholder's pro rata Schedule A (Form 8992) amounts and the Form 5471 Schedule I total. IronTax figures Form 8992: for 2024-2025, GILTI is net CFC tested income less the deemed tangible income return (10% of QBAI, less specified interest expense); for 2026, the December 2026 form's net CFC tested income. That goes on Schedule 1 line 8o and the Schedule I inclusions on line 8n. A foreign partnership's Schedule K-1 (Form 8865) runs through the same basis, at-risk and passive engine as a domestic K-1.
* **PFICs (Form 8621), 2024-2026:** list each passive foreign investment company in a case's `pfics` (`examples/pfic-8621.json`) as a qualified electing fund or mark-to-market stock. IronTax completes Parts III and IV for each fund: QEF ordinary earnings to Schedule 1 line 8z and its net capital gain to Schedule D Part II, taxed at capital gain rates; mark-to-market gains as ordinary income, and losses only up to the unreversed inclusions, at year end or on a sale. The work papers carry a row per fund. A section 1291 fund's line 16e tax is stated, not figured.
* **Foreign tax credit, FBAR and Form 8938, 2024-2026:** set `has_foreign_taxes` and give each category's foreign income, deductions and taxes (`examples/foreign-tax-credit.json`), and IronTax completes Form 1116 for passive and general category income. Line 3a uses the standard deduction or the listed itemized deductions, apportioned by the line 3f ratio to four decimal places. The limitation is line 18's taxable income (from 2025 adding back the seniors deduction) and line 20's regular tax, and the smaller of the taxes or the limitation goes to Schedule 3 line 1 ahead of the other credits, with the excess shown as available to carry. A high-taxed group of passive income (foreign tax above 37% of its net income, the high-tax kickout of Treas. Reg. 1.904-4(c)) moves to the general category with its taxes. A foreign loss in one category reduces the other's income before any U.S. income, a U.S. loss is spread across the categories by their foreign income (line 16), and prior-year overall foreign, separate limitation and overall domestic loss accounts are recaptured in the instructions' order, with each account's balance rolled into next year's facts. Foreign qualified dividends and capital gains are adjusted for their lower rates, with the instructions' Worksheets A and B for a Schedule D filer's foreign capital gains. Up to $300 ($600 joint) of passive foreign tax can be claimed without the form. The return also says whether FinCEN Form 114 (over $10,000 in foreign accounts at any time) and Form 8938 (by filing status and whether the taxpayer lives abroad) must be filed.
* **Exempt organizations (Form 990-T and the Form 990 series), 2024-2026:** give a Form 990-T case (`examples/exempt-990t.json`) its `unrelated_trades` and IronTax fills in one Schedule A per trade. A trade can give its totals or its Schedule A lines: cost of goods sold, rents, debt-financed property (with the debt/basis percentage capped at 100%), payments from controlled organizations, a club's investment income, an exploited exempt activity, periodical advertising (with excess readership costs limited to the advertising gain), officers and Part II deductions. Each trade carries its own post-2017 NOL, capped at 80% of that trade's income, and a loss in one trade never offsets another. Part I then applies the charitable deduction (10% for a corporation, 50%/30% for a trust, figured after the NOL deduction), pre-2018 NOLs, the $1,000 specific deduction and, for a trust in 2025-2026, the section 199A deduction (Form 8995 against line 7 less line 8, or Form 8995-A over the threshold, with the W-2 wage and UBIA limit and the phase-in for one business). When an organization has both kinds of NOL, IronTax spreads the pre-2018 NOLs across the trades in the way that leaves the most post-2017 NOL usable, as Treas. Reg. 1.512(a)-6(h)(2) requires, and shows each trade's share. The tax is 21% for a corporation or the Tax Rate Schedule for Trusts (or Schedule D (Form 1041) Part V for a trust with capital gains or qualified dividends), followed by the proxy tax on lobbying dues left out of member notices (21%), payments, the balance due and the $1,000 gross-income filing test. The same return type tells an organization whether it must file Form 990, may file 990-EZ, or can submit the 990-N e-Postcard (the $200,000 / $500,000 thresholds and the normally-$50,000 test by age).
* **Gift and estate taxes (Forms 709 and 706), 2024-2026:** give a Form 709 case (`examples/gift-709.json`) a list of `gifts` and IronTax builds Schedule A by donee. Present interests get the annual exclusion ($18,000 for 2024, $19,000 for 2025 and 2026; up to $194,000 for a spouse who is not a U.S. citizen in 2026). Future interests get none, charities are deducted after their exclusion, and outright gifts to a U.S. citizen spouse stay off the schedule. With gift splitting, half of every gift either spouse made counts as yours. Part II then figures the tax on the Table for Computing Gift Tax, net of prior gifts, and applies the applicable credit on the basic exclusion ($13,610,000, $13,990,000, $15,000,000) plus any DSUE, reporting how much credit is left. Direct skips to a grandchild or to a trust (`direct_skip`, `in_trust`) get Schedule D's GST tax, with the GST exemption allocated as stated or automatically. Indirect skips to GST trusts (`indirect_skip`) take the exemption automatically under section 2632(c), in date order, unless the donor elects out. Prior returns go in `prior_periods`, and IronTax recalculates the credit used in each one with the Worksheet for Schedule B, Column (c), at current rates. On Form 706, `lifetime_gifts` fills Part II lines 4 and 7 and Part VI Section C line 2 through the Line 4 and Line 7 Worksheets. Schedule R figures the GST tax on direct skips at death, both where the property bears the tax and where it doesn't, and reconciles the GST exemption. Each trust's Schedule R-1 (`schedule_r1`) gives the trustee's own GST tax. A Form 706 case (`examples/estate-706.json`) runs the Recapitulation, the tentative tax on Table A, the applicable credit with DSUE received, the filing requirement, and the DSUE amount the executor can pass to a surviving spouse by electing portability.
* **Employment taxes (Forms 941, 941-X, 943, 944, 944-X, 940, 945, CT-1, W-2/W-3 and Schedule H), 2024-2026:** `irontax payroll examples/payroll-employer.json` takes each employee's pay by quarter and does the payroll year-end in one pass. It stops social security at the year's wage base (wages first, then tips), starts Additional Medicare Tax withholding at $200,000, and counts only the first $7,000 toward FUTA. From there it produces the four quarterly Forms 941 (or one Form 944), with the fractions-of-cents adjustment from what was actually withheld; Form 940 for a successor employer (the predecessor's wages count toward the $7,000, and toward the social security wage base and the $200,000 threshold too), with the line 10 worksheet for state unemployment tax paid late or wages excluded from it, the Schedule A credit reduction for wages in a credit reduction state (state by state for an employee who moved, less wages excluded from the state's unemployment tax) (California and the Virgin Islands for 2025, California for 2026) and the quarterly FUTA liability; each employee's W-2 boxes 1-7 and the W-3; and the W-3 reconciliation with the returns, against the W-3 you actually filed if you give it. A local employer in American Samoa, Guam or the Northern Mariana Islands (`"american_employer": false`) gets its Forms 941 and the statutory answer for FUTA tax: no Form 940, because none of the service is FUTA employment under IRC 3306(c) and (j). A household employer gets Schedule H instead (`examples/payroll-household.json`): the line A test per employee, the $1,000-a-quarter FUTA test, and the tax carried into the Form 1040. Pay your
  spouse, your 19-year-old or your mom to help around the house? Mark them as family and Schedule H leaves their
  wages out exactly as lines A, C and 15 say, including the parent and under-18 exceptions. Paid unemployment
  contributions to two states? Section B figures the credit state by state (up to six line 17 rows, three on the form and three on the attached statement), with the
  90% rule for late contributions and the California credit reduction. Each of Forms 941, 944 and 940 also resolves on its own from stated lines (`"return": "941"`), and so do Form 943 for
  farmworkers (`"return": "943"`), Form CT-1 for railroads (`"return": "CT1"`, Tier 1 and Tier 2) and Form 945 for withholding on pensions, IRAs, gambling winnings and backup withholding (`"return": "945"`), with the
  monthly liability summary checked against line 3. Found a mistake on a filed Form 941? Form 941-X (`"return": "941X"`, or 944-X, 943-X for agricultural employers and CT-1 X for railroads)
  turns each line's difference into the tax correction and the amount you owe or your credit, including the section 3509 rates for workers reclassified as employees. Monthly schedule
  depositors can give the Form 941 line 16 and
  Form 944 line 13 liability by month, and IronTax checks it against the return's total tax; semiweekly depositors
  get the same check for Schedule B (Form 941), Form 945-A (Forms 944, 945 and CT-1) and Form 943-A.
* **California Form 540, the first state (2024-2025):** add `"ca_resident": true` to an individual case and the same run prepares the California resident return from the federal one. Line 13 is the federal AGI IronTax just figured, so every federal provision carries over. Schedule CA (540) takes taxable social security off automatically (California doesn't tax it), with the state refund, unemployment compensation and the other adjustments stated. Then come the California standard deduction or itemized deductions (when married filing separately, both spouses make the same choice), the personal, blind, senior and dependent exemption credits with the AGI Limitation Worksheet, and the Tax Table or Tax Rate Schedules. The 1% tax over $1 million (Mental Health Services Tax for 2024, Behavioral Health Services Tax for 2025) is added too. The nonrefundable renter's credit is figured from the Qualification Record (the California AGI test and the $60 or $120 by filing status), and the return runs through payments, use tax and the individual shared responsibility penalty to the refund or the amount you owe. Every published row of the FTB's 2024 and 2025 Tax Tables comes out exactly, all 6,006 of them, and the booklet's own rate-schedule example is a source-proven benchmark case. A filer someone else can claim as a dependent gets the California Standard Deduction Worksheet for Dependents and no personal credit; on a joint return where only one spouse can be claimed, the other keeps one personal credit and their own blind and senior credits. A parent who reports a child's interest and dividends on federal Form 8814 gets form FTB 3803 too: its 1% tax on line 31, and any difference in line 6 on Schedule CA line 8z. A child who files federal Form 8615 gets form FTB 3800: net unearned income taxed at the parent's California rate. Schedule CA (540) Part I takes out U.S. obligation interest and adds back what California does not follow (other states' bond interest, HSA contributions and deductions, educator expenses). Schedule P (540) figures the California AMT on line 61. The joint custody head of household, dependent parent and senior head of household credits are figured from their booklet worksheets. Schedule S gives a resident the other state tax credit for net income tax paid to one of the 40 states and possessions the FTB lists (the smaller of the two ratio limits, each to four places). Form FTB 5805's short method figures the underpayment of estimated tax penalty on line 113 when you ask for it (otherwise the FTB bills it). Schedule CA (540) Part II is figured from a line-by-line federal Schedule A: state income taxes out, the federal SALT cap undone, the 2% miscellaneous deductions back in, and the high-income limitation worksheet. Line 40, the child and dependent care credit, is figured on form FTB 3506 from federal Form 2441. Lines 75-77 come from form FTB 3514: the California EITC read from the FTB's published EITC Table (every cell checked against the source), the Young Child Tax Credit and the Foster Youth Tax Credit. Refused by name: registered domestic partners (a pro forma federal return), form FTB 3800 when the parent files Form 540NR, a California filing status that differs from the federal one, and 2026, whose figures the FTB has not published (its 2026 Form 540-ES still points to the 2025 table). Part-year residents and nonresidents get Form 540NR instead (`"ca_part_year_or_nonresident": true` plus the California AGI from Schedule CA (540NR) column E): the same computation on income from all sources, then Schedule CA (540NR) Part IV prorates the deduction, the tax rate is rounded to four places as the FTB does, and the exemption credits are prorated after the AGI Limitation Worksheet. The renter's credit follows the chart by full months of residence, and the 1% tax applies to California taxable income. Form FTB 5805's short method works there too. The joint custody, dependent parent and senior head of household credits are prorated there by the exemption credit percentage; Schedule P (540NR) figures the AMT there too: the total tentative minimum tax sets a California AMT rate that applies to California AMTI (stated AMT adjustments still mean a stated AMT). Part-year residents get the CalEITC, the Young Child Tax Credit and the Foster Youth Tax Credit times the exemption credit percentage (line 38). Schedule S works on Form 540NR too: a nonresident gets the credit for tax paid to an Arizona, Guam, Oregon or Virginia home state, and a part-year resident follows the resident rules for the California part of the year and the nonresident rules for the rest, with a separate Schedule S for each of up to two states. The other special credits and the motion picture credit are stated.
* **Multiyear simulation:** `irontax multiyear years.json` runs consecutive returns as one story. Each year's carryovers, K-1 basis and suspended losses, depreciating assets and installment sales flow into the next year's case automatically, and a later year that tries to restate or drop carried state is refused by name.
* **Net operating losses and year-to-year carryovers (2024-2026):** Form 172 figures an individual's NOL in a loss year; the next year takes the NOL deduction on Schedule 1 line 8a (losses from before 2018 in full, with their 20-year clock; later losses held to 80%); in a year with a capital loss, what carries on comes from Form 172 Part II modified taxable income and adds it back for the AMT. The AMT net operating loss (ATNOL) works the same way: a loss year figures its own ATNOL, with the section 172(d) modifications redone for the AMT, and the next year deducts it on Form 6251 line 2f, capped at 90% of AMTI. `irontax rollforward case.json --out next.json` carries every carryover IronTax figures (capital losses, charitable, QBI losses, individual and corporate NOLs, the ATNOL) and each K-1's ending basis and suspended losses into next year's case, and lists anything it could not figure.
* **Partnerships and S corporations, entity to owner in one run (2024-2026):** `irontax simulate case.json` takes a Form 1065 or Form 1120-S case with its `owners`, computes the entity's ordinary business income, splits every Schedule K line into each owner's K-1 (special allocations from the partnership agreement included, guaranteed payments and self-employment earnings for partners, pro rata shares for shareholders, weighted by day when a shareholder's stock or, under the proration method of Treas. Reg. 1.706-4 (or split at one interim closing), a partner's interest changes during the year: give `holdings` periods instead of `share`; an S corporation's section 1377(a)(2) or qualifying disposition election splits the year in two with `closing_of_books`; the built-in gains tax passes through as a deemed loss by character; charitable contributions by K-1 code, investment interest, income and expenses, foreign taxes, royalty deductions, section 1256 contracts, cancellation of debt and an S corporation's GILTI and subpart F inclusions), figures the S corporation's own tax and payments (lines 23a-27, with the excess net passive income tax worksheet and its reduction of the interest, dividends and royalties passed through, IRC 1366(f)(3)) or the partnership's tax and payment lines (Form 1065 lines 24-32), and resolves each individual owner's Form 1040 (an estate, trust, corporation, exempt organization or IRA owner, `owner_type`, gets its K-1 without box 14 code A) with that K-1, basis and passive limits included. One file in, the entity's return and every owner's return out.
* **Like-kind exchanges (Form 8824), 2024-2026:** give the case a `like_kind_exchanges` list of real property exchanges: liabilities and cash netted as the instructions require, section 1245 real property recapture, the 45- and 180-day limits checked, the recognized gain sent to Form 4797 or Schedule D, the deferred gain and the basis of the property received, and the unrecaptured section 1250 gain in the boot from IRC section 1(h)(6). The instructions' Taylor and Finley example is reproduced line for line. A former main home exchanged as investment or business property takes its section 121 exclusion (`section_121_exclusion`) the way the instructions' Property Used as Home steps say: the boot is reduced by the exclusion, and the exclusion is added back to the new basis. Section 1250 property with depreciation over straight line (`additional_depreciation`) gets the instructions' section 1250 rule on line 21, and any additional depreciation left over carries to the property received. An exchange that also brings an installment note (`installment_note`) reports its recognized gain on Form 6252 under section 453(f)(6): the like-kind property comes out of the contract price and the postponed gain out of the gross profit, and the sale carries to next year's payments. Pub. 537's example (75% gross profit, nothing taxed until the note pays) is reproduced.
* **Installment sales (Form 6252), 2024-2026:** give the case an `installment_sales` list, for the year of sale or any later year: the gross profit percentage, the debt over basis treated as a payment, depreciation recapture taxed in the year of sale, unrecaptured section 1250 gain reported first, and line 26 sent to Form 4797 or Schedule D. Four Pub. 537 examples are benchmark cases. Related-party sales (with a second disposition in Part III), the pledge rule and section 453A interest are figured too, and so is a price the buyer and seller reduce in a later year (Pub. 537 Worksheet B, `reduced_selling_price`, 2024-2025). Section 1252, 1254 and 1255 recapture goes on line 25 (`line_25_recapture`), never more than line 24, with the excess carried to next year. A contingent payment sale with a stated maximum selling price (`contingent_payments`) uses that maximum as the selling price, as Temporary Regulations section 15a.453-1(c)(2) directs, and both of its examples are tests. Without a stated maximum, the basis is recovered in equal yearly amounts over the fixed payment period, or over 15 years when there is none, with any unrecovered basis carried forward ((c)(3) and (4)).
* **Education credits:** Form 8863 with a per-student Part III (give the case a `students` list): American opportunity credit, its refundable 40% and the under-24 bar, lifetime learning credit, the MAGI phase-out and the 2026 SSN requirement.
* **IRA deduction:** the IRA Deduction Worksheet with each year's limits and phase-outs, both columns on a joint return, married-filing-separately coverage through the spouse, the $10 rounding and $200 minimum.
* **Social Security:** the Social Security Benefits Worksheet (line 6b), married-filing-separately rules, repayments, and the nontaxable part added back to premium-tax-credit MAGI; the lump-sum election for earlier-year benefits (Pub. 915 Worksheets 2 and 4), the Form 2555, 4563 and 8815 add-backs, and the Pub. 590-A Appendix B worksheets for benefits with traditional IRA contributions.
* **Self-employed retirement plans:** SEP, profit-sharing and solo 401(k) through Pub. 560's Rate Table and Deduction Worksheet for Self-Employed (deferrals, catch-up including ages 60–63, designated Roth), SIMPLE IRA with the match or 2% nonelective contribution; the deduction flows into AGI and QBI. Matches the IRS's own filled-in worksheet to the dollar.
* **Retirement distributions:** IRA and pension amounts on lines 4a-5b, the Form 5329 10% early-distribution tax (25% for a SIMPLE IRA in its first two years) and the missed-RMD tax (10% or 25%, with a reasonable-cause waiver).
* **Premium tax credit:** Form 8962 from the Form 1095-A totals: household income against each year's poverty line, the applicable figure (checked against every row of the IRS table), net PTC or the excess advance payment with the Table 5 cap, the alternative calculation for the year of marriage (Part V, Pub. 974 Worksheets I-V, 2024-2025), and the 2026 changes (400% limit back, repayment cap gone).
* **Saver's credit:** Form 8880 with each year's rate table and the credit limit worksheet (Schedule 3 line 4).
* **Child credits:** child tax credit, credit for other dependents and ACTC (Schedule 8812 Parts I, II-A and II-B, the three-or-more-children
  computation from withheld social security and Medicare taxes).
* **Residential clean energy credit (Form 5695 Part I, 2024-2026):** 30% of solar, wind, geothermal and battery costs,
  plus fuel cell property capped by its kilowatt capacity (with the joint-occupant cost split the instructions show),
  held to the tax left after the credits ahead of it, with the unused part carried to next year (2026 takes only the
  carryforward). With a qualifying child, Schedule 8812 Credit Limit Worksheet B takes the energy credit ahead of the
  refundable child tax credit, so the family keeps both.
* **Mortgage interest credit (Form 8396, 2024-2026):** the Mortgage Credit Certificate rate times the interest (at most
  $2,000 over 20%, prorated when someone else also owns the home; after a refinance, no more than the original
  certificate would have allowed), held to tax in its place on Schedule 3, with the three-year carryforward tracked year by year
  (this year's credit first, then the oldest) and the Schedule A mortgage interest reduced by line 3.
* **Adoption credit (Form 8839 Part II, 2024-2026):** per child (up to six, on two Forms 8839), the limit (or your agreed share of it
  when someone else also paid for the same child) against the qualified expenses (the full limit for a special needs
  adoption), phased out over modified AGI; from 2025 up to $5,000 per
  child ($5,120 for 2026) is refundable on Form 1040 line 30, and the rest is held to tax with a five-year carryforward
  used oldest first.
* **Credit for prior year minimum tax (Form 8801, 2024-2026):** last year's AMT less the net minimum tax on exclusion
  items (Part I, with the Part III capital gain rates and last year's exemption amounts, and the Foreign Earned Income Tax
  Worksheet after a Form 2555 exclusion, with Part III on its line 3 less the AMT capital gain excess), plus the
  carryforward, held to
  this year's regular tax over the tentative minimum tax, with the rest carried forward; rollforward carries the credit
  and this year's AMT.
* **Foreign tax carryover by year (Schedule B (Form 1116)):** for the passive and general categories, the carryover
  is used oldest first, up to the excess limitation. The 10-year-old remainder expires, and this year's unused
  foreign tax (less any carryback) joins next year's columns, which rollforward fills in.
* **General business credit (Form 3800, 2024-2026):** the credit allowed after the tax liability limit (tentative
  minimum tax or 25% of net regular tax over $25,000), with specified credits against the tentative minimum tax and the
  empowerment zone employment credit (Form 8844, Section B) against 75% of it, taken before the prior year minimum tax
  credit; credits sold under a section 6418 transfer election leave column (g), and an elective payment election
  (section 6417) pays what tax does not use on Schedule 3 line 13c; on an amended return a carryback from the next
  year is used last; carryforwards are used earliest first over 20 years, and rollforward
  carries them by year.
* **Earned income credit:** eligibility steps, Worksheets A and B, the EIC Table method, and the Pub. 596 investment income worksheets (royalties, rentals, passive activities, Form 4797, Form 8814).
* **Bottom line:** total tax, refund or balance due.

**What it does when it can't compute something:**
* **Guards.** When a provision IronTax doesn't implement yet may apply (K-1s, the estimated tax penalty without the prior-year tax, a net qualified
  disaster loss, the home mortgage interest and charitable limits where IronTax can't run Pub. 936 or Pub. 526, and from 2026,
  when Schedule A is given
  as a total, the 0.5% charitable floor and the overall limitation on itemized deductions),
  the affected results become **uncertain** and a preparer escalation is raised. The
  same happens when a guard can't be decided because a fact is missing: the missing fact is listed and the
  provision is reported as "cannot be ruled out".
* **Abstention.** Where a different method is required, the engine abstains: 28% rate or unrecaptured section 1250
  gain given only as a yes/no with Form 1040 line 7 (the Schedule D lines are needed),
  the Schedule D Tax Worksheet with Form 2555 or Form 8615, more than one Form 8814, Form 4972 for several recipients, Form 8995-A for nine or more businesses or a cooperative patron's specified service business above the threshold, and, from 2025, a child tax credit
  claimed by a filer without a valid SSN. Years before 2024 and after 2026 also abstain.
* **2026 drafts.** The final 2026 Form 1040 instructions are not published yet. Every 2026 amount comes from
  a final document. The Tax Table, the worksheet layouts and Schedule 3-A come from the IRS
  early-release draft. They are cited as `form_draft` authorities, ranked below final forms, until the
  final release replaces them (TODO 12.19).

The full list of capabilities is generated from the rule registry, never written by hand:
[docs/CAPABILITIES.md](docs/CAPABILITIES.md). It ends with a coverage map of every federal tax type (individual,
business and entity, employment, estate and gift, excise, exempt organizations, international) and the California slice: what is computed,
what is detected and flagged, and what is out of scope with the TODO item that would add it. Validation fails if a
rule or guard is missing from the map. The work queue is [TODO.md](TODO.md), and the reasoning
behind the design choices is in [docs/DECISIONS.md](docs/DECISIONS.md).

## Conclusions are classified

| Class | Meaning |
|---|---|
| **established** | Validated rules, verified authority and stated facts, with nothing open |
| **conditional** | Holds if the stated assumptions hold (for example a default fact the client hasn't confirmed), or relies on authority not yet verified against a stored source |
| **uncertain** | Facts are missing or conflict, a provision IronTax doesn't implement may apply or can't be ruled out, or a rule isn't validated |
| **unsupported** | IronTax abstained (unsupported year or method), or an independent challenge contradicted the result |

The most serious problem decides the class. Firm policies (`knowledge/policies/`) decide what blocks
release and what needs review. A client's acknowledgment is recorded, but it never upgrades a class.

List the return's `positions` with the level of authority you found for each, and the default policies apply
Circular 230 section 10.34 and section 6694(a)(2). A position without a reasonable basis, or an unreasonable one,
blocks release. A disclosed position sends the Form 8275 or 8275-R attachment to review, and so does missing
penalty advice to the client.

## The chain of trust

```
official document ──► knowledge/sources/  (text + SHA-256 of the original bytes)    irontax sources check
        │
        ▼
authority record   ──► an exact quote, a locator, a type and rank, years in effect   irontax authorities verify
        │
        ▼
rule (JSON IR)     ──► parameters and steps, each citing its authorities             irontax rules validate
        │
        ▼
benchmark case     ──► expected values from the source or worked by hand, never     irontax bench
                       from running IronTax
```

**Court decisions know where they bind.** A case record carries its court, decision date, docket, whether it is
precedent, and its subsequent history (affirmed, reversed, vacated, overruled, a regulation upheld or held invalid).
Each history entry quotes the later decision, and `authorities verify` checks that quote against the stored opinion.
`irontax authorities conflict <ids> --state FL` finds the taxpayer's circuit from 28 U.S.C. 41 (appeals follow
IRC 7482(b)(1)) and applies the Golsen rule: the Tax Court follows the court of appeals where the case would go.
The worked example is the conservation-easement proceeds regulation, Treas. Reg. 1.170A-14(g)(6)(ii). In Florida it
falls (Hewitt, 11th Cir.). In Tennessee it stands (Oakbrook, 6th Cir.). In Colorado the Tax Court's own Valley Park
Ranch controls. The opinions are stored from govinfo and the Tax Court's public API.

**States rank their own authority.** California records carry jurisdiction `US-CA` and a hierarchy of their own: the Revenue and Taxation Code, Title 18 regulations, precedential Office of Tax Appeals opinions (and Board of Equalization ones from before 2018), FTB Legal Rulings, FTB Notices, then nonprecedential opinions, forms and publications. Each rank rests on a quote: the FTB says a Legal Ruling "is equivalent to an IRS Revenue Ruling", and OTA's own regulation says an opinion is not precedential unless OTA designates it. `irontax authorities conflict ... --jurisdiction US-CA` ranks California authority and sets federal records aside.

An omitted fact that has a default is recorded as an **assumption** and shown to the reviewer. An omitted
fact without a default is reported as missing. Nothing is guessed.

## Install

```
pip install -e .            # runtime: standard library only
pip install -e ".[dev]"     # + pytest
pip install -e ".[llm]"     # + the official anthropic SDK, only for the optional Claude provider
pip install -e ".[crypto]"  # + cryptography, only to encrypt client workspaces at rest (IRONTAX_KEY)
pip install -e ".[pdf]"     # + pypdf, only to read W-2, 1098 and 1099 PDFs (irontax extract)
pip install -e ".[server]"  # + gunicorn>=22, only for multi-worker WSGI / Docker deployment
```

Python 3.11 or later. The tests also run without installing: `python -m pytest -q`.

## Use

```
irontax resolve examples/single-w2.json           # ten-stage work product (Markdown; --json / --compact)
irontax resolve examples/stock-sales.json         # Form 8949 from sales, Schedule D, the carryover to next year
irontax resolve case.json --ask --save-case case.json   # asks for each missing fact, then resolves again
irontax extract w2.pdf 1099-int.pdf --spouse w2-spouse.pdf --ira 1099-r.pdf --case case.json  # facts from forms
irontax calc --year 2024 --facts '{"filing_status":"single","wages":50000}' --target total_tax --trace
irontax plan examples/mfj-two-children.json       # ranked, proposed alternatives
irontax doctor [--json] [--check-llm] [--url ...] # KB health, fingerprint, extras, env & LLM/server diagnostics
irontax rules list | show <id> | validate
irontax rules tree <id>                           # the rule as if/then/else branches, for a human reviewer
irontax rules constraints [<id>]                  # every predicate, and when a rule abstains
irontax sources list | check | impact <id>        # snapshots; what a changed source affects
irontax sources add <file|url> --id <id> --title "<title>" --url <official url> [--replace] [--mode layout|flow|raw]
irontax watch [--only <id>...] [--no-probe] [--report [DIR]] [--json]  # re-fetch every source; new finals and years
irontax newlaw [--bulletins N] [--year Y] [--report [DIR]]  # new IRB items and title 26 laws, mapped to rules
irontax research "<question>" [--top N] [--model M]  # stored-source passages; optional synthesis, quotes verified
irontax knowledge mine [--min-count N] [--write]   # recurring research questions proposed as draft rules
irontax authorities list | show <id> | verify | conflict <id> <id> --year 2024 [--circuit N | --state XX]
irontax bench [--no-table]                        # benchmark metrics (full IRS/CA tables, or --no-table for fast run)
irontax capabilities --write                      # regenerate docs/CAPABILITIES.md
irontax export examples/single-w2.json --format irontrace|workpaper|html
irontax knowledge save <case> --issue <id> --verified-by "<name>" | list | regress
irontax client init <id> | list | show <id> | keygen | rotate <id>  # per-client folders under clients/ (git-ignored)
irontax resolve case.json --client <id>           # also store the case and work product there
irontax signoff <name> --client <id> --reviewer "<name>" --decision approved|changes_requested|rejected
irontax signoff <name> --client <id> --status     # sign-offs go stale if the work product changes
irontax memo <name> --client <id> --out memo.html # printable memo with its sign-offs
irontax serve                                     # REST API + Streamable HTTP MCP (/mcp) + local GUI on 127.0.0.1:8765
irontax mcp                                       # MCP server over stdio
```

Exit codes: `0` ok · `1` error · `2` validation problem or failed benchmark · `3` work product not releasable.

Facts can be plain values or `{"value": ..., "source": "document|client_statement|assumption|computed|user", "ref": "..."}`.
`irontax extract` reads Forms W-2, W-2G, 1098, 1098-E, 1099-INT, 1099-DIV, 1099-G, 1099-MISC, 1099-NEC and 1099-R filled in on the IRS's own fillable PDFs. It takes each
box from the caption the form itself carries, adds documents together, and gives every fact the source `document` with
its form, box and file. It lists boxes it does not place (a W-2 box 12 code D, a 1099-R box 2a) rather than dropping
them. A scan or flattened PDF has no fields: with `--model` its text is read by the language model, and a value is kept
only when its quote is in the text, as a proposal to confirm. The sale on a Form 1099-B becomes a transaction for
Form 8949 (dates, proceeds, basis, a wash sale as code W, box 2's term, box 12's basis reporting); a sale it cannot
place (ordinary, market discount, no basis, a QOF, section 1256 contracts) is listed with the reason. Images are not read. Over MCP the same reading is the `irontax_extract` tool; over REST it is `POST /api/extract`, which the local GUI's document picker uses.
The `irontax_fact_schema` MCP tool (or `GET /api/facts`) lists every fact the rules understand. An omitted fact with a default is recorded as an **assumption**. Omitted facts without one are reported as
missing, never guessed.

### Python

```python
import irontax

r = irontax.calculate(2024, {"filing_status": "single", "wages": 50000}, ["total_tax"])
print(r.values["total_tax"], [s.to_dict() for s in r.trace][:2])

wp = irontax.resolve({"tax_year": 2024, "facts": {...}, "question": "..."})
print(wp.classification, wp.releasable)
print(wp.to_markdown())

p = irontax.plan({"tax_year": 2024, "facts": {...}}, objective="minimize_total_tax")
```

### MCP

Install from the repository (no dependencies; Python 3.11 or later), then register the server:

```
pip install "git+https://github.com/RealDealCPA-VR/IronTax.git"
claude mcp add irontax -- irontax mcp                     # Claude Code
```

Without installing, `uvx` runs it from the repository:
`uvx --from "git+https://github.com/RealDealCPA-VR/IronTax.git" irontax mcp`.

Claude Desktop (`claude_desktop_config.json`):

```json
{ "mcpServers": { "irontax": { "command": "irontax", "args": ["mcp"] } } }
```

**20 MCP tools** (available over both stdio `irontax mcp` and authenticated Streamable HTTP `POST /mcp`):
* **Computation & simulation:** `irontax_calculate`, `irontax_resolve` (supports `compact: true` to trim default assumptions and full trace for lean agent context), `irontax_plan`, `irontax_extract`, `irontax_simulate`, `irontax_payroll`, `irontax_multiyear`, `irontax_rollforward`.
* **Schema, rules & explanation:** `irontax_fact_schema`, `irontax_rules`, `irontax_explain`, `irontax_constraints`, `irontax_authority`, `irontax_capabilities`, `irontax_kb_status`, `irontax_sources`, `irontax_research`, `irontax_authorities_verify`.
* **Tax-law watch (on-demand network checks):** `irontax_watch`, `irontax_newlaw`.

Schema, rule, authority, and source listing tools support filtering and pagination (`return_type`, `search`, `prefix`, `limit`, `offset`). The server also exposes read-only MCP `resources` (`irontax://kb/status`, `irontax://capabilities/summary`, `irontax://facts/{return_type}`) and workflow `prompts` (`prepare_return`, `review_work_product`).
`irontax_resolve` takes the whole case, the same JSON as a case file: facts plus lists such as `partnership_k1s`,
`s_corporation_k1s`, `estate_trust_k1s`, `rentals` and `assets`. The server's instructions tell the agent to
ask the user for every missing fact IronTax reports and never to guess one.

### REST and GUI

`irontax serve` binds to `127.0.0.1`, refuses non-local `Host` headers (DNS rebinding), supports optional Bearer
authentication (`IRONTAX_API_KEY` / `IRONTAX_REQUIRE_AUTH=1`), GZip compression (`Accept-Encoding: gzip`), ETag
caching, and `HEAD` requests, and serves a single-page GUI at `/`. For multi-worker production serving, mount the
WSGI application `irontax.rest:wsgi_app` under Gunicorn (`pip install -e ".[server]"`).

Endpoints:
* **Discovery & health:** `GET /api`, `GET /api/openapi.json`, `GET /api/health` (liveness), `GET /api/ready` (readiness + KB SHA-256).
* **Inspection:** `GET /api/capabilities`, `GET /api/facts`, `GET /api/rules`, `GET /api/rules/<id>`, `GET /api/explain/<id>`, `GET /api/authorities`, `GET /api/authorities/<id>`.
* **Computation & ops:** `POST /api/calculate`, `POST /api/resolve`, `POST /api/plan`, `POST /api/extract`, `POST /api/simulate`, `POST /api/payroll`, `POST /api/multiyear`, `POST /api/rollforward`, `POST /api/research`, `POST /api/admin/reload`, and Streamable HTTP `POST /mcp`.

`POST /api/resolve` takes the whole case, the same JSON as a case file (plus optional `compact`, `include_trace`, and `include_excerpts`). The GUI takes the case lists too (paste them or load a case file) and opens its work product with the questions IronTax needs answered, each with an input; answer them and resolve again.

### Server & Docker deployment (Ubuntu / RTX 6000 Ada)

IronTax ships with a hardened non-root `Dockerfile`, `docker-compose.yml` (Gunicorn WSGI + optional scheduled
`irontax-watch` service), and `.env.example` designed for Ubuntu Linux servers paired with a local NVIDIA RTX 6000
Ada GPU running vLLM or Ollama:

```bash
cp .env.example .env && chmod 600 .env   # set IRONTAX_API_KEY and IRONTAX_KEY
docker compose up -d irontax             # hardened REST + Streamable HTTP MCP on 127.0.0.1:8765
docker compose --profile watch up -d     # optional daily IRS / IRB / Title 26 watchdog
```

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for the full production guide, MCP client configs (Claude Code,
Claude Desktop, Cursor, Antigravity, OpenWebUI), RTX 6000 Ada vLLM/Ollama + UFW setup, Caddy/Nginx TLS snippets,
key rotation, and troubleshooting.

## Optional language model

```
irontax ask "I'm single and earned $62,500 in wages" --model ollama:llama3.1         # Ollama on this machine
irontax ask "I'm single and earned $62,500 in wages" --model vllm:Qwen/Qwen2.5-32B-Instruct  # local vLLM
IRONTAX_ALLOW_REMOTE=1 irontax resolve case.json --model anthropic                   # Claude (claude-opus-5-5)
```

* **Local first.** `ollama:<model>`, `vllm:<model>`, `local:<model>` (`IRONTAX_LOCAL_URL`), and `openai:<model>`
  talk to OpenAI-compatible `/v1` endpoints (`IRONTAX_LLM_TIMEOUT` and `IRONTAX_LLM_MAX_TOKENS` configure request
  limits). Any non-loopback or cloud provider must be enabled explicitly with `IRONTAX_ALLOW_REMOTE=1`.
* **Redaction.** SSNs/ITINs, EINs, emails, phone and account numbers are replaced before any call.
  Every remote call is appended, as sent, to `.irontax/audit.jsonl`.
* **No repeat inference.** Answers are cached by a hash of the request in `.irontax/cache/`.
* **Validated output.** Model-proposed facts must name a known input, quote the case text and pass
  type checks; they enter the case as assumptions, and the default policy sends the work product to review.
* **Claude credentials & zero data retention:** `ant auth login` (or set `ANTHROPIC_API_KEY`).
  The default model under `make_model("anthropic")` is **`claude-opus-5-5`**, which complies with
  `IRONTAX_ZERO_DATA_RETENTION=1` (on by default in server/Docker mode; models requiring 30-day retention such as
  `claude-opus-5-6` are refused while zero data retention is enforced). Requests opt in to Anthropic's server-side
  refusal fallback.

## Benchmarks

`benchmarks/cases/` holds cases whose expected values come from outside the engine: quoted from a stored
IRS source (and checked against that snapshot), or worked by hand with the derivation written down.
`irontax bench` reports:
* calculation accuracy and appropriate abstention;
* false certification;
* issue coverage;
* citation validity and tax-year applicability;
* inference calls.

It also re-runs every row of the 2024, 2025 and 2026 IRS Tax Tables, every cell of the 2024, 2025 and
2026 EIC Tables, and every row of the 2024 and 2025 California Tax Tables (63,716 published table cells in total)
through the full engine. The 2026 Tax Table comes from the IRS draft instructions, and the 2026 EIC Table from the
final Pub. 596. For quick local iteration across all 528 cases without the 63,716 table cells, run
`irontax bench --no-table` (~9s); full `irontax bench` (~49s) checks every case, evidence quote, and published table cell and
exits with code 2 if any check fails. CI runs it, with the tests and every validator, on each push.

## Layout

```
src/irontax/
  expr.py engine.py rules.py          safe expression language, lazy traced evaluator, rule IR
  authority.py knowledge.py           authority store (hierarchy, conflicts, verification), loader
  issues.py compliance.py positions.py issue spotting, conflicts, classification, policies, Cir. 230
  pipeline.py planner.py              ten-stage resolution; backward planning over a transaction graph
  carryforward.py multiyear.py        year-to-year carryovers and consecutive multiyear simulation
  flowthrough.py payroll.py rentals.py entity-to-owner K-1s, Form 941/940/Sch H payroll, Schedule E
  documents.py research.py mining.py  fillable PDF extraction, BM25 source search, draft-rule mining
  watch.py newlaw.py sources.py       source watchdog, IRB/Title 26 law watch, source ingestion/impact
  bench.py capabilities.py explain.py benchmarks, generated capability matrix, rule trees/constraints
  llm.py assets.py integrations.py    optional model; verified knowledge assets; IronTrace/IronXL export
  workspace.py review.py              encrypted client workspaces (MultiFernet/HKDF); sign-off & memo
  cli.py mcp_server.py rest.py ui/    CLI, stdio & Streamable HTTP MCP, WSGI/REST API, local GUI
  knowledge/                          sources, authorities, rules, issues, policies, planning, coverage
benchmarks/  docs/  examples/  tests/
```

Contributors and agents: read [CLAUDE.md](CLAUDE.md) before adding anything to `knowledge/`.

> IronTax supports professional judgment and does not replace it. Nothing it produces is tax advice
> until a qualified preparer has reviewed it.
