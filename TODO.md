# IronTax — Master TODO

The ordered work queue and the source of truth for what is **done**. A box is checked only when
the code exists, tests pass, and the acceptance criterion is met. Anything unchecked is **not
supported**, and IronTax must say so at runtime rather than guess.

Legend: `[x]` done and verified · `[~]` partially done (the note says what is missing) · `[ ]` not started

Global acceptance rules (apply to every task):

- `python -m pytest -q` passes with only the standard library and pytest installed.
- No tax figure enters `src/irontax/knowledge/` unless it was read from a stored source snapshot,
  and the snapshot is referenced by an authority record (`irontax authorities verify` passes).
- No mock implementations. If something is not built, it is listed here unchecked and the engine
  abstains or reports it as unsupported.

---

## Phase 0 — Foundations

- [x] 0.1 Inspect sibling projects and reuse conventions (IronTools CONVENTIONS, IronTrace, IronXL MCP pattern)
- [x] 0.2 Repo, `.gitignore`, `pyproject.toml` (Python ≥ 3.11, zero runtime dependencies), src layout
- [x] 0.3 `README.md`, `TODO.md`, `CLAUDE.md` (session operating guide), `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`
- [x] 0.4 Test harness (`tests/conftest.py` puts `src/` on the path; no install step required)
- [x] 0.5 CI workflow (GitHub Actions: Windows + Linux, Python 3.11–3.13)
  (`.github/workflows/ci.yml` runs the tests, `rules validate`, `authorities verify`, `sources check`, `bench` and a
  `CAPABILITIES.md` drift check; Linux installs poppler's pdftotext; first green run 2026-12-26, all six jobs)

## Phase 1 — Authority knowledge infrastructure

- [x] 1.1 Source snapshots: verbatim text of each fetched official document + SHA-256 of the original bytes + URL + retrieval date (`knowledge/sources/`)
- [x] 1.2 Authority record model: citation, type, jurisdiction, binding/interpretive, effective dates, source locator, verbatim excerpt, amendment history, verification status
- [x] 1.3 Authority hierarchy (statute > regulations > rulings/procedures > cases by court > forms/instructions > publications) and binding vs. interpretive classification
- [x] 1.4 Conflict resolution: filter by jurisdiction and date, then rank by hierarchy, then later-in-time; return controlling authority plus the reasoning
- [x] 1.5 Citation verification: every excerpt must appear in its source snapshot (whitespace-normalized); unknown/unverified authorities fail validation
- [x] 1.6 Record source errata found during verification (e.g. Rev. Proc. 2023-34 misprints "$191,150")
- [x] 1.7 Ingestion tool: `irontax sources add <url|file>` stores the snapshot + hash (PDF text via optional `pypdf`)
- [x] 1.8 Amendment tracking: when a source changes (hash differs), list every affected authority, rule and knowledge asset
- [x] 1.9 Judicial decisions: case records with court, circuit, precedential status, subsequent history (affirmed/reversed/overruled)
  Done 2026-12-27: Authority gains court, decided, docket, precedential and subsequent_history (affirmed, upheld,
  reversed, vacated, overruled, held_invalid). Each entry names a verified case record and quotes its words, and
  `authorities verify` checks them. Records: the proceeds regulation, Oakbrook (154 T.C. 180), Hewitt (11th Cir.),
  Oakbrook (6th Cir.) and Valley Park Ranch (162 T.C. No. 6), from govinfo and the Tax Court's public API. Sources
  can now be HTML pages, and a Tax Court download link is followed by `sources add` and `watch`.
- [x] 1.10 Circuit-aware precedent (Golsen rule): Tax Court follows the taxpayer's circuit
  Done 2026-12-27: irontax.courts reads 28 U.S.C. 41 from its authority record (state or territory -> circuit;
  appeal venue IRC 7482(b)(1)). resolve_conflict(place=...) drops other circuits' decisions, or all of them when
  the circuit is unknown, and drops what a later binding decision reversed or invalidated. A Tax Court overruling
  yields where the taxpayer's own circuit decided the other way (Golsen, as stated in Valley Park Ranch).
  `irontax authorities conflict ... --state XX` and the MCP tool's `state`. tests/test_courts.py.
- [x] 1.11 State authority records (first state: California) with state-specific hierarchy
  Done 2026-12-27: irontax.authority.STATE_TYPES["US-CA"] ranks California types like their federal
  equivalents: ca_statute 100, ca_regulation 90, ota_precedential and boe_precedential 80, ftb_legal_ruling 70,
  ftb_notice 65, ota_nonprecedential 40, ftb_form(_instructions) 30, ftb_publication 20. Each rank is backed by a
  quoted record in knowledge/authorities/state-ca.json: the FTB pages on Legal Rulings ("equivalent to an IRS
  Revenue Ruling") and Notices, and 18 CCR 30502(b) and 30504 (OTA's Rules for Tax Appeals). There are also
  substantive records for Legal Ruling 2022-01 and Appeal of Savage, 2020-OTA-328P. A state type outside its
  state fails `authorities verify`. A later precedential OTA opinion takes out what it overrules. California
  conflicts exclude federal records. R&TC statute text is not stored: leginfo.legislature.ca.gov is behind a bot
  challenge, and its bulk files exceed the source size limit (now part of 14.1). tests/test_state_ca_authorities.py.

## Phase 2 — Executable rule compiler (IR → Python)

- [x] 2.1 Safe expression language (Python-syntax subset parsed with `ast`, whitelist of nodes and functions, Decimal arithmetic, no `eval`)
- [x] 2.2 Compile expressions once into closures that record a trace of every value used
- [x] 2.3 Rule IR: definitions, inputs (typed facts, defaults flagged as assumptions, elections), parameters by tax year with their authority, steps, exceptions with nested `unless` (exceptions to exceptions), outputs, applicability, forms, documentation, timing, dependencies
- [x] 2.4 Rule validator: unknown names, type conflicts between rules, missing parameter years, unknown authorities, duplicate outputs, dependency cycles
- [x] 2.5 Bracket schedules validated against the published base amounts (catches source errata and typos)
- [x] 2.6 Rule versioning (`version` + `status`: draft / validated / deprecated); only `validated` rules can produce an "established" conclusion
- [x] 2.7 Decision-tree export of a rule (for review by a human preparer)
- [x] 2.8 Constraint-expression export of a rule's predicates (for the planner's solver)

## Phase 3 — Calculation engine

- [x] 3.1 Lazy dataflow evaluation: a name resolves to a fact, a rule output, or a declared default; only facts actually needed are demanded
- [x] 3.2 Fact provenance (document / client statement / assumption / computed) carried through to conclusions
- [x] 3.3 Missing facts are reported, never guessed; outputs that depend on them are unresolved
- [x] 3.4 Tax-year selection: a rule or parameter that is not effective for the year makes the engine abstain (no extrapolation)
- [x] 3.5 Inspectable mathematical trace: each step's expression, the values it used, its result, and its authorities
- [x] 3.6 Collect forms, documentation and substantiation requirements, and elections from every rule that applied
- [x] 3.7 Multiyear simulation: carry state (carryforwards, basis, holding periods) from one year's result into the next year's facts
  (done 2026-12-26: `irontax multiyear` (irontax.multiyear) runs {"years": [case, ...]} in order; each year is rolled
  forward (13.8) and the next year's case gets the carryovers as facts, each K-1's ending basis and suspended losses,
  the assets still being depreciated with their placed-in-service dates, first-year convention and special allowance
  rate (fully deducted or sold assets drop out), and the installment sales still due with their prior payments and
  original dates. A later year may add to the state but never silently replace it: restating a carried fact or K-1
  key, leaving out a carried K-1 or installment sale, or relisting a carried asset other than to give its disposition
  is refused by name, and a carryover the year before could not figure must be stated. The bench runs multiyear cases
  with per-year expectations)
- [x] 3.8 Federal/state interaction (state starts from federal AGI with modifications)
  Done 2026-12-27: state rules sit in the same registry as federal ones (knowledge/rules/state/ca), so a state line
  reads a federal output directly. California Form 540 line 13 is fed.ind.agi, and the same run resolves both
  returns. A state issue catalog (knowledge/issues/state-ca-individual.json) is spotted from a state fact
  (ca_resident) on the 1040 return. The modifications (Schedule CA (540) lines 14 and 16) are stated; figuring
  them is 14.1 and 14.2. tests/test_ca_540.py.

## Phase 4 — Vertical slice 1: TY2024 Form 1040 core (individual)

- [x] 4.1 Filing status, gross income from wages, taxable interest, ordinary (non-qualified) dividends, Schedule C net profit, other income
- [x] 4.2 Self-employment tax (Schedule SE Part I, lines 3–13) incl. SS wage base coordination with W-2 wages
  Gap closed 2026-12-29: both spouses self-employed on a joint return was refused; now each figures a separate
  Schedule SE (Instructions for Schedule SE, 2024-2026, stored), with the spouse's parts of Schedule C and box 14 code
  A and the spouse's own line 8a wages; the tax and the deduction add both schedules, and Form 8959 line 8 combines
  both lines 6. A deduction taken from one person's Schedule SE (Form 7206, the self-employed plan worksheet,
  SIMPLE compensation) is refused by name with two. Still not modeled: Forms 4137/8919 wages (farm income: 13.31
  part 1; church employee income and CRP payments: part 2; the optional methods: part 3).
- [x] 4.3 Deduction for one-half of SE tax; AGI
- [x] 4.4 Standard deduction incl. aged/blind additions, dependent limitation, MFS-spouse-itemizes exception
- [x] 4.5 Itemized deductions accepted as a documented total (Schedule A itself is not computed — see 12.3)
- [x] 4.6 Regular tax: Tax Table method (< $100,000) and Tax Computation (≥ $100,000)
- [x] 4.7 Child tax credit, credit for other dependents, MAGI phaseout, Credit Limit Worksheet A, additional child tax credit (Schedule 8812 Part II-A)
- [x] 4.8 Payments (withholding, estimated tax) → refund or amount owed
- [x] 4.9 Coverage guards: the engine flags provisions that may apply but are not implemented (QBI deduction, qualified dividends/capital gains, EITC, Additional Medicare Tax, NIIT, Part II-B ACTC)
- [x] 4.10 Benchmarks from the IRS 2024 Tax Table, checked independently of the engine

## Phase 5 — Case resolution pipeline and work product

- [x] 5.1 Ten-stage pipeline: facts → issues → authority → rules → missing/conflicting facts → calculations → alternatives → challenge → validation → work product
- [x] 5.2 Deterministic issue spotting from facts (issue catalog with triggers)
- [x] 5.3 Alternatives: evaluate elections (itemize vs. standard) and report both outcomes
- [x] 5.4 Independent challenge: recompute regular tax by a second method (published base amounts), invariants (credits ≤ tax, no negative tax), unsupported-provision guards
- [x] 5.5 Validation: every cited authority exists, is verified, and is effective for the year; every rule used is validated
- [x] 5.6 Work product as JSON and Markdown (issues, authorities, calculations with traces, missing facts, conclusions, escalations, unsupported items)
- [x] 5.7 Work product as a PDF/HTML memo for client files

## Phase 6 — Professional compliance and risk engine

- [x] 6.1 Conclusion classes: established / supported subject to conditions / uncertain / unsupported
- [x] 6.2 Escalations for missing facts, unsupported provisions, assumptions, and unvalidated rules
- [x] 6.3 Firm policies as data (`knowledge/policies/`): conditions that require reviewer approval or block release
- [x] 6.4 Client decision log: informed decisions recorded with what was disclosed; never changes a classification
- [ ] 6.5 Circular 230 / AICPA SSTS checklist encoded as policies (reasonable basis, substantial authority, disclosure on Form 8275)
  (Part 1 done 2026-12-27: the Circular 230 checklist. A case lists its `positions`, each with the preparer's level of
  authority (none, reasonable basis, substantial authority, more likely than not), whether it is disclosed, contrary to a
  regulation, a tax shelter or reportable transaction, and whether the client was informed of penalties.
  `irontax.positions` applies Circular 230 section 10.34(a) and (c), section 6694(a)(2), section 6662(d)(2)(B)-(C) and
  the Form 8275 instructions. Four firm policies with their authorities: block a position without a reasonable basis,
  block an unreasonable position, review the Form 8275 or 8275-R attachment, and review the penalty advice. Open: the
  AICPA SSTS (sections 1.1 and 2.1 since 1/1/2024) is not stored; its text is behind AICPA's download pages, and no
  figure or quote can come from memory (CLAUDE.md rule 1).)
- [x] 6.6 Reviewer sign-off workflow (who approved what, when) stored with the work product

## Phase 7 — Interfaces

- [x] 7.1 Python SDK (`irontax.calculate`, `irontax.resolve`, `irontax.plan`, `irontax.load_knowledge`)
- [x] 7.2 CLI (`irontax calc | resolve | plan | rules | authorities | bench | capabilities | serve | mcp`) with `--json`
- [x] 7.3 MCP server (JSON-RPC over stdio, dependency-free)
- [x] 7.4 REST API (stdlib `http.server`, local-only bind)
- [x] 7.5 Local-first GUI (single HTML page served by the REST server): ask a question / submit facts → work product
- [ ] 7.6 Document upload: W-2 / 1099 PDF and image extraction into facts with provenance (optional `pypdf`; LLM-assisted for unstructured documents)
  Part 1 done 2026-12-30: `irontax extract` and irontax.documents (optional pypdf). Forms W-2, 1099-INT, 1099-DIV
  and 1099-R filled in on the IRS's fillable PDFs are read with no guessing: each box comes from the caption in the
  form's XFA template ("1. Wages, tips, other compensation."), the copies must agree, documents add up, and each fact
  is source "document" with form, box and file (--case adds them to a case and refuses one it already states). Boxes
  not placed are listed (W-2 box 12 codes other than Q and T, 1099-R box 2a, which needs rollovers and QCDs). A PDF
  without fields goes to the model with --model, kept only with its quote, as an assumption to confirm. Tests
  tests/test_documents.py fill the blank IRS forms (tests/fixtures/irs-forms, with URLs and SHA-256). Still open:
  images (OCR), other forms (1099-B, 1099-NEC, 1098, SSA-1099), substitute statements printed by payers, and the
  MCP, REST and GUI routes.
  Part 2 done 2026-12-30: MCP tool irontax_extract (local PDF paths, owner and the 1099-R IRA flag): the same facts
  with document provenance and the boxes not placed, ready for irontax_resolve; a scan is refused, and the tool says
  to read it and confirm with the user. Test in tests/test_documents.py. Still open: images (OCR), other forms,
  substitute statements, and the REST and GUI routes (an upload).
  Part 3 done 2026-12-30: POST /api/extract (base64 PDFs, up to 25 MB; written to a temporary folder only while
  read, and no server path comes back) and a GUI document picker (owner, the 1099-R IRA box) that adds the facts to
  More facts and shows the boxes not placed; a fact already given is refused. An unreadable PDF is refused by name.
  Test posts a filled W-2 over HTTP; checked in a browser (an uploaded W-2 with wages 52,000 and 4,100 withheld gives
  total tax 4,115 and 15 owed for 2025; box 12 code D listed as not placed). Still open: images (OCR), other forms
  (1099-B, 1099-NEC, 1098, SSA-1099) and substitute statements printed by payers.
  Part 4 done 2026-12-30: Forms 1098 (boxes 1 and 6 on Schedule A line 8a), 1099-G (box 1 unemployment
  compensation as other_income, box 4 withholding) and 1099-NEC (box 4 withholding), from the IRS's fillable PDFs
  (fixtures with URLs and SHA-256). Listed as not placed, with why: 1098 box 2 (Pub. 936), box 4 (a refund of
  interest deducted earlier) and box 5 (mortgage insurance premiums, deductible from 2026 only); 1099-G box 2 (the
  tax benefit rule); 1099-NEC box 1a (Schedule C or other income). Still open: images (OCR), Form 1099-B (each sale
  through Form 8949), SSA-1099 (not an IRS fillable form) and substitute statements printed by payers.
  Part 5 done 2026-12-30: Form 1099-B (the IRS fillable PDF; fixture with URL and SHA-256): the sale becomes a
  Form 8949 transaction (1a description, 1b/1c dates as MM/DD/YYYY, 1d proceeds, 1e cost, 1g wash sale as a code W
  adjustment, box 2 short/long as the term where 1b is blank or VARIOUS, box 3 collectibles, box 12 basis reported),
  box 4 is withholding; through irontax extract (--case adds the transactions), MCP, REST and the GUI (added to the case
  lists). Not placed, each with why: box 2 Ordinary, 1f market discount, no basis in 1e, box 3 QOF, box 7, boxes 8-11
  (Form 6781), box 13 bartering. Checked end to end: an extracted long-term sale of 10,000 less 6,000 with wages 60,000
  for 2025 gives taxable income 48,250 and total tax 5,075 (the 4,000 gain at 0%). Still open: images (OCR), SSA-1099,
  substitute statements printed by payers (a broker's composite statement).
  Part 6 done 2026-12-31: Forms W-2G (box 1 reportable winnings as gambling_winnings, box 4 withholding), 1099-MISC
  (box 4 withholding) and 1098-E, from the IRS's fillable PDFs (fixtures with URLs and SHA-256), through extract, MCP,
  REST and the GUI. Listed as not placed, with why: W-2G box 7 (identical wagers), 1099-MISC boxes 1 and 2 (Schedule E
  or C with expenses) and 3 (other income or Schedule C), 1098-E box 1 (the Schedule 1 line 21 worksheet limits it:
  state student_loan_interest_deduction). Test in tests/test_documents.py. Still open: images (OCR), SSA-1099 and
  substitute statements printed by payers.
  Part 7 done 2026-12-31: Form 1098-E box 1 now points to student_loan_interest_paid, which the new Student Loan
  Interest Deduction Worksheet figures (12.9); box 1 is what the lender received, and whether a loan is qualified is the
  taxpayer's to state. Still open: images (OCR), SSA-1099 and substitute statements printed by payers.
- [ ] 7.7 Package the MCP server for others to install: a one-command install (`pip install irontax` / `uvx irontax mcp`), a
  config snippet for Claude Desktop and Claude Code, tool descriptions that walk an agent through asking for missing
  facts, a listing in the MCP registry, and a test that drives the server over stdio exactly as a client would
  Part 1 done 2026-12-30: irontax_resolve takes the whole case over MCP (facts plus the case lists, such as
  partnership_k1s, rentals and assets, which were dropped before) and irontax_plan takes as_of and calendar; the
  initialize result carries instructions (ask the user for missing_facts, never assume one, a refusal is not to be
  worked around) and the tool descriptions say the same. README: install from the repository with pip or uvx, the
  Claude Code `claude mcp add` line and the Claude Desktop config. Test tests/test_mcp_cases.py drives `irontax mcp`
  over stdio with a K-1 case (hand-worked: taxable income 64,250, credit 3,980). Still open: a PyPI release (`pip
  install irontax`, `uvx irontax mcp`) and the MCP registry listing, which need the user's accounts.
  Part 2 done 2026-12-30: the REST API had the same gap: POST /api/resolve now takes the whole case and POST
  /api/plan as_of and calendar (tests/test_mcp_cases.py posts the K-1 case: 64,250 and 3,980).
  Part 3 done 2026-12-30: the GUI (7.5) takes whole cases too: a "Case lists (JSON)" box and a case-file loader (the
  JSON `irontax resolve` reads) send the K-1s, rentals and the rest with the facts, and the work product starts with
  "Questions to answer": each missing fact with its description, what it is needed for and an input typed from the
  fact schema, then "Add answers and resolve again". Checked in a browser (the K-1 case gives taxable income 64,250;
  answering taxpayer_valid_ssn gives total tax 2,875 = 9,055 - 3,980 - 2,200).
  Part 4 done 2026-12-30: the CLI interview, `irontax resolve CASE --ask [--save-case FILE]`: each missing fact is
  asked in the terminal with its description, what it is needed for and its type (yes/no, a listed value or a
  number; a bad answer is asked again, a blank one skips), recorded as a client statement, and the case is resolved
  again until nothing is missing or nothing is answered. Questions go to stderr so --json stays clean. Tests
  tests/test_cli_ask.py (answered: total tax 2,875; unanswered: the fact stays missing).
  Part 5 done 2026-12-30: release check. A wheel built from the repository (`pip wheel .`) holds all 818 tracked
  package files; installed into a clean virtual environment with no repository on the path, `irontax rules
  validate`, `authorities verify` and `sources check` pass and `irontax mcp` answers initialize, tools/list and
  irontax_resolve over stdio. Test tests/test_packaging.py keeps the pyproject package-data patterns covering every
  data file (a new knowledge folder cannot drop out of the wheel). The MCP server now names an unknown tool or a
  missing required argument instead of a bare KeyError. Still open: the PyPI release and the MCP registry listing
  (the user's accounts).
- [ ] 7.8 Serve MCP over the tailnet from the office AI server (Ubuntu Linux, local network, no VPS): the MCP streamable
  HTTP transport (stdlib only) bound to the Tailscale address, never 0.0.0.0. Access through `tailscale serve` with
  tailnet identity headers and Tailscale ACLs limiting which devices may connect, plus a token as a fallback. The
  allowed-hosts check accepts the box's tailnet name and still rejects every other Host. One client workspace per
  request (16.2), and the audit log records which agent or device called which tool. Runs under systemd as a dedicated
  non-root user with a restart policy, with the 11.6 watchdog as a systemd timer beside it. Comes with an install
  script and docs for Ubuntu, and a test that connects over HTTP the way a remote agent would

## Phase 8 — Benchmarks and measurement

- [x] 8.1 Benchmark case format with independently sourced expected values (each value names its source)
- [x] 8.2 Runner and metrics: calculation accuracy, abstention correctness, false-certification rate, issue completeness, citation validity, deterministic coverage, inference calls
- [x] 8.3 `docs/CAPABILITIES.md` generated from the rule registry (never hand-written claims)
- [ ] 8.4 Grow the corpus: IRS publication worked examples (Pub 17, Pub 334, Pub 501, Pub 972 successor), prior-year returns reviewed by a professional
- [ ] 8.5 Historical tax-law cases (pre-TCJA, sunsets) and conflicting-authority cases
- [ ] 8.6 Multiyear planning scenarios with professionally reviewed expected outcomes

## Phase 9 — Transaction graph and planner (backward reasoning)

- [x] 9.1 Graph model: entities, assets, transactions, ownership, events, obligations; each transaction is `completed` or `proposed` (never conflated)
- [x] 9.2 Planning action catalog as data: preconditions, effects on facts, mutual exclusions, deadlines, substance/business-purpose requirements, authority
- [x] 9.3 Bounded search over action combinations; each candidate is simulated by the engine
- [x] 9.4 Ranking by tax result, complexity, documented risk, cost, compliance burden; infeasible or impermissible candidates are reported with the reason, never ranked
- [x] 9.5 Order-of-operations and timing (deadlines relative to the tax year; prerequisites)
- [x] 9.6 Retirement-contribution actions (SEP-IRA, traditional IRA) — needs Pub 560 / Notice snapshots and the deduction worksheets
  (Done 2026-12-27: planning actions contribute-traditional-ira, contribute-spousal-ira and contribute-sep-ira for
  2024-2026.
  - The IRA actions propose the smaller of IRA Deduction Worksheet line 7a (7b) and line 10, due by the return due date
    without extensions (IRC 219(f)(3)).
  - The SEP action sets a 25% plan rate and the Pub. 560 worksheet step 21 maximum, due by the due date with
    extensions (IRC 404(h)(1)(B), Pub. 560).
  - The planner resolves a rule output from the facts when an action names one (outputs ira_line7a, ira_line7b,
    ira_line10, sep_step21). Facts the worksheets need, such as plan coverage, are asked for, never assumed.
  - Contributions for eligible employees are not modeled (noted on the action).)
- [ ] 9.7 Entity-structure actions (S election, partnership) — needs the entity slices (Phase 13)

## Phase 10 — LLM layer (optional, pluggable)

- [x] 10.1 `Model` protocol; `NullModel` default (no inference, engine abstains where it would be needed)
- [~] 10.2 Providers: Anthropic Messages API (official `anthropic` SDK, optional extra `irontax[llm]`) and any OpenAI-compatible local server (Ollama, LM Studio, vLLM) over stdlib HTTP. Code and offline tests done; open until each provider has one live run on a real server
- [x] 10.3 Confidentiality: remote providers require explicit opt-in; identifiers (SSN, EIN, ITIN, account numbers, emails, phones) are redacted before any remote call
- [x] 10.4 Response cache keyed by content hash, so a resolved question never consumes inference twice; inference counter
- [x] 10.5 LLM uses: fact extraction from free text, issue discovery, and adversarial challenge; every LLM output is validated against known fact names / issue ids and can only add questions, never certify
- [x] 10.6 Research synthesis over stored source snapshots for questions no rule covers (cites only stored authorities, verified by substring match)
  (Done 2026-12-27: `irontax research "<question>" [--top N] [--model M]`, module `irontax.research`.
  - Retrieval: passages of the stored sources ranked by a BM25 word score plus a phrase bonus, each with the authority
    records that quote its source.
  - Synthesis, with a model: `Assistant.research` writes a short answer citing passages by number with exact quotes.
    Each quote is checked by substring match against the stored passage it cites; failures are dropped and listed.
  - An answer with no verified quote is dropped, leaving the passages. The result is marked research, never
    certified, and feeds no computation.)

## Phase 11 — Continuous knowledge accumulation

- [x] 11.1 Knowledge asset: fact pattern, issue, authorities, executable rule ids, conclusion, counterexamples, regression test, applicability window
- [x] 11.2 An asset is saved as verified only with a named human verifier (the engine cannot certify its own output)
- [x] 11.3 `irontax knowledge regress` re-runs every asset and reports drift
- [x] 11.4 Pattern mining: recurring LLM-resolved questions proposed as new draft rules
  (Done 2026-12-27: `irontax research --model` logs each answer synthesized with verified quotes to
  `IRONTAX_HOME/research.jsonl`.
  - Grouping: `irontax knowledge mine [--min-count N] [--write]` groups the logged questions that share most of their
    words (Jaccard at least 0.5) or quote the same passage.
  - Proposals: each group asked at least N times (default 3) gets a draft-rule skeleton with status draft. It carries
    the stored authorities the answers quoted, the questions, the answers, the verified quotes and a todo.
  - Proposals are written under `IRONTAX_HOME/proposals/`, outside `knowledge/`, so the registry never loads one. A
    person writes the rule from stored sources and validates it.)
- [x] 11.5 Revalidation trigger when a cited authority is amended (ties to 1.8)
- [x] 11.6 Starter watchdog: `irontax watch` re-fetches every stored source URL and the IRS early-release, prior-year and
  current-form indexes on a schedule. It reports a changed hash (feeding 1.8), a new revision or year of a form,
  publication or instruction IronTax cites, a draft replaced by a final release (12.19) and a placeholder page that now
  holds the real document. It changes nothing in `knowledge/`: a human reviews and ingests through `sources add`
  (CLAUDE.md rule 1)
  (Done 2026-12-27: `irontax watch [--only ID...] [--no-probe] [--json]`, module `irontax.watch`. Each stored source is
  re-fetched and compared with its recorded SHA-256. A change carries the `sources impact` report (authorities, rules,
  planning actions) and the excerpts the new text breaks. A PDF URL that now serves a page is a placeholder; a near-empty
  snapshot whose document is now full is marked `placeholder_filled`. Each `irs-dft` draft is checked against its
  `irs-pdf` final, which counts as released when its first lines name the draft's year. Each `irs-prior` document is
  probed for the year after the latest stored. Exit code 2 when anything needs review. Scheduling is the caller's
  (cron, Task Scheduler or CI; 11.8 covers the CI run and the dated report).)
- [x] 11.7 New-law watch: track IRS newsroom and Internal Revenue Bulletin releases (revenue procedures, notices,
  inflation adjustments) and enacted public laws amending Title 26. Map each item to the rules and TODO items it may
  affect, and open a review entry
  (Done 2026-12-27: `irontax newlaw [--bulletins N] [--year Y] [--report [DIR]]`, module `irontax.newlaw`.
  - Bulletins: the latest bulletins on the Internal Revenue Bulletin index (irs.gov/irb), split into the items of
    each one's "Highlights of this issue".
  - Public laws: the laws the Office of the Law Revision Counsel's classification table for the session
    (uscode.house.gov) lists against title 26, with the sections they amend, add or repeal.
  - Mapping: each item's Code sections and forms are matched to the rules (cited statutes, "section N" in titles,
    forms) and to open TODO items.
  - Output: each item becomes a review entry with status open, written to `new-law-<date>.json` and `.md`. The weekly
    workflow runs it too.
  The IRS newsroom is not read: its releases point to the bulletin items and forms that carry the law.)
- [x] 11.8 Watchdog report and alerts: a dated report under `knowledge/watch/` (what changed, which rules, authorities
  and benchmark cases are affected) and an optional scheduled run, for example in CI, that fails or opens an issue when
  a cited source has changed
  (Done 2026-12-27: `irontax watch --report [DIR]` writes `<date>.json` and `<date>.md` (default `knowledge/watch/`).
  For each changed source they give the authorities, the rules, the excerpts the new text breaks, and the benchmark
  cases that are source-proven from it or expect a value one of those rules computes. `.github/workflows/watch.yml`
  runs it every Monday and on demand; the job fails when anything needs review, and the report is kept as an
  artifact.)

## Phase 12 — Individual coverage expansion (federal)

- [x] 12.1 TY2025 parameters (Rev. Proc. 2024-40) **and** Pub. L. 119-21 (July 4, 2025) changes: standard deduction, CTC $2,200, new deductions (tips, overtime, car-loan interest, seniors) — each from source snapshots
  (every federal individual rule covers 2024–2025; Schedule 1-A computed from preparer-entered qualifying
  amounts on lines 6, 14c and 23; 2025 Tax Table 8,248/8,248 and EIC Table 10,998/10,998; a 2025 CTC claimed by a
  filer without a valid SSN abstains, because the ODC treatment of those children is not modeled)
- [x] 12.2 TY2026 parameters (Rev. Proc. 2025-32)
  (every federal individual rule covers 2024–2026; all amounts from the final Rev. Proc. 2025-32, Pub. L. 119-21 and
  the final 2026 forms and Pub. 596; new line 12f charitable deduction for non-itemizers; Schedule 1-A extended to
  2026; 2026 Tax Table 8,248/8,248 (from the IRS draft instructions) and EIC Table 11,256/11,256 (final Pub. 596);
  Schedule 3-A was a guard until 12.18 computed it; draft-sourced records are typed `form_draft` (12.19))
- [x] 12.3 Schedule A itemized deductions (SALT cap by year, medical 7.5% floor, mortgage interest limits, charitable limits)
  (Schedule A from its lines for 2024–2026: medical floor, SALT limit with the 2025–2026 MAGI phasedown worksheet,
  2026 mortgage insurance premiums worksheet, 2026 0.5% charitable floor and overall limitation; Pub. 936 Table 1
  (qualified loan limit) and Pub. 526 Worksheet 2 (percentage limits, amount to carry over) for 2024 and 2025. A
  Schedule A total is still accepted. Guarded: Pub. 936 and Pub. 526 for 2026 (not yet published, see 12.19), debt
  above the home's value or proceeds not used for the home, applying a prior-year charitable carryover (13.8), and a
  net qualified disaster loss claimed with the standard deduction)
- [x] 12.4 Qualified Dividends and Capital Gain Tax Worksheet; Schedule D / Form 8949; holding periods; §1211 loss limit and carryforward
  (the worksheet; Schedule D from its lines; Form 8949 from a case's sales with the Pub. 550 holding period and the
  check boxes by year, 1099-DA boxes from 2025; the §1211(b) limit; the Capital Loss Carryover Worksheet into the
  year and the §1212(b) carryover out of it; the Schedule D Tax Worksheet is 12.21)
- [x] 12.5 QBI deduction (Form 8995, then 8995-A with W-2/UBIA limits and SSTB phase-in)
  (one trade or business, or an aggregation, above the threshold; several separate businesses, Schedule C and
  Schedule D of Form 8995-A and SSTB income from a PTP abstain; the QBI of a sole proprietorship is Schedule C profit
  less the deductible part of SE tax and other stated deductions, or is given directly)
  Done 2026-12-31: several trades or businesses and the loss carryforward above the threshold (fed.ind.qbi_form_8995
  1.7.0; the Instructions for Form 8995-A 2024-2026 and Schedule C (Rev. December 2022) stored). Up to three columns
  (qbi_b1_ to qbi_b3_: QBI, W-2 wages, UBIA, SSTB) with Schedule A per business; Schedule C nets the losses and the
  carryforward against the others in proportion to their QBI, W-2 wages and UBIA are zero where the adjusted QBI is
  zero, and line 6 is carried to next year. The columns must add up to the QBI. Still refused: four or more
  businesses. Tests: 20,000; 17,589.21; 14,000; 0 with
  50,000 carried.
  Done 2026-12-31: SSTB income from a PTP (Schedule A (Form 8995-A) Part II, lines 17-24; fed.ind.qbi_form_8995
  1.8.0): above the threshold ptp_sstb_income counts at the applicable percentage on line 28. Tests: 1,593.20; 800;
  2,000 below the threshold.
  Done 2026-12-31: cooperative patrons (Schedule D (Form 8995-A), Rev. December 2022, stored; fed.ind.qbi_form_8995
  1.9.0). A patron used to be refused above the threshold and, below it, given the Form 8995 amount without the
  patron reduction. Now Form 8995-A applies at any taxable income: the patron reduction (the smaller of 9% of the QBI
  allocable to qualified payments and 50% of the W-2 wages allocable to them) comes off each column's line 13, not
  below zero, and the DPAD allocated from the cooperative goes on line 38, up to line 33 minus line 37. Still refused:
  a patron's specified service business above the threshold, and four or more businesses. Tests: 11,000 (below and
  above the threshold), 14,000 with a DPAD, 34,250 with the line 38 cap, 7,000 for two businesses.
  Done 2026-12-31: up to eight columns and the columns filled from a case's Schedules K-1 (fed.ind.qbi_form_8995
  1.10.0; pipeline _qbi_columns). qbi_business_count (2 to 8) replaces the three-column flags. qbi_own_column makes
  the return's own Schedule C or F business one column: it takes the QBI less the other columns, and its W-2 wages,
  UBIA and SSTB status are the single-business facts. With several trades or businesses, each K-1's section 199A
  information (amount, W-2 wages, UBIA, SSTB) fills a column, and a Schedule C or F is the last column. This is left
  to the user when the columns are stated, with both Schedule C and F or rental QBI (rental real estate enterprises
  are trades or businesses of their own), or when a partnership K-1 with QBI has SE
  earnings (box 14): the deductible part of SE tax then reduces that partnership's QBI, and how to divide it is not
  given. Tests in tests/test_qbi_k1_columns.py: four K-1s 21,000; with a Schedule C 22,131.88. Still refused: nine or
  more businesses.
- [x] 12.6 Additional Medicare Tax (Form 8959) and NIIT (Form 8960)
  (Form 8959 Parts I-V with the 2026 draft's new order; Form 8960 lines 1-17 for individuals, with the investment part
  of other income asked for above the threshold; CFC/PFIC adjustments abstain; Schedule 1 line 4 is in line 5a and a
  sale's net_investment_income flag gives line 5b)
- [x] 12.7 Earned income credit (incl. investment-income limit)
- [x] 12.8 ACTC Part II-B (three or more children)
  (lines 21-26 with the Additional Medicare Tax and RRTA Tax Worksheet lines 1-7; tier 1 RRTA taxes abstain;
  bona fide residents of Puerto Rico are not modeled)
  Done 2026-12-31: tier 1 RRTA taxes on line 21 (worksheet lines 8-15, 2024-2026 instructions; fed.ind.child_tax_credit
  1.9.0). With RRTA compensation the engine asks whether it is as an employee of a railroad (W-2 box 14, 2026 box 14a:
  Tier 1 tax and Medicare tax, plus the Form 8959 RRTA Additional Medicare Tax) or an employee representative
  (one-half of each, from Forms CT-2 lines 1 and 2). Compensation of both kinds is refused by name (rrta_both_kinds):
  the worksheet splits the Form 8959 amount between lines 10 and 14 without saying how. Hand-worked test in
  tests/test_actc_part_iib.py (306 and 320).
- [x] 12.9 Education credits, dependent care credit, saver's credit, premium tax credit
  (Forms 8880, 2441 with Part III benefits, 8863 with a per-student Part III, and 8962 for 2024–2026, in Schedule 3
  order against Form 1040 line 18. Abstain: Form 2441 Part III for benefits from your own business; Form 8962 Parts
  IV-V, amounts that change by month, a filer who can be claimed as a dependent, and the 2026 income-based special
  enrollment period)
  2026-12-30: Form 2441 Part III for married filing separately (fed.ind.form_2441_benefits 1.4.0): line 19 is your
  own earned income with the lived-apart exception (considered unmarried) and your spouse's otherwise, when line 21
  is half the limit ($2,500; $3,750 for 2026). Hand-worked tests in tests/test_credits.py.
  2026-12-31: Form 2441 Part III line 22, benefits from your own sole proprietorship or partnership
  (dependent_care_benefits_own_business, an amount in place of the flag that was refused; Form 2441 and its
  instructions, 2024-2026; fed.ind.form_2441_benefits 1.5.0, fed.ind.form_2441 1.2.0): line 24 deductible benefits
  the smallest of lines 20-22, line 25 the smaller of lines 20 and 21 less line 24, line 26 line 15 less line 22
  less line 25, and line 28 (lines 24 and 25) in lines 27-31. Line 24 is reported (dc_line24) for Schedule C line
  14, Schedule E or Schedule F; the stated business profit is taken as already reduced by it. Hand-worked tests in
  tests/test_credits.py (credits 400, 400, 200).
  2026-12-31: Form 8962 lines 12-23 with amounts that change from month to month (Instructions for Form 8962,
  2024-2026, Lines 12 Through 23; fed.ind.form_8962 1.2.0): each month's column (e) is the lesser of the premium
  (ptc_jan_premium ...) or the SLCSP (ptc_jan_slcsp ...) less line 8b, a month with both blank left blank, and line
  24 is their sum. A QSEHRA (Form W-2 box 12 code FF), which no rule handled, is now refused by name (affordability
  follows Pub. 974, not stored). Hand-worked test in tests/test_ptc.py (net PTC 955 and 253).
  2026-12-31: a filer who can be claimed as a dependent, which was refused (fed.ind.form_8962 1.3.0; Instructions for
  Form 8962, 2024-2026, Who Must File and Who Can Take the PTC): no PTC ("No one can claim you as a dependent" is a
  condition), and when someone does claim you (ptc_claimed_by_another) that person reconciles the APTC, so this
  return has neither credit nor repayment. Without advance payments nothing is asked. Refused by name: someone who
  can be claimed but is not, with advance payments (the instructions do not say who reconciles them).
  Hand-worked test in tests/test_ptc.py.
  2026-12-31: Form 8962 Part IV, one allocation of policy amounts (fed.ind.form_8962 1.4.0; Instructions for Form
  8962, 2024-2026, Part IV—Allocation of Policy Amounts): with ptc_allocation, the line 30 months (columns (c)-(d))
  take the policy's monthly premium and SLCSP times columns (e) and (f) (1 when column (f) is left blank and the
  SLCSP given is your own), and line 25 the policy's APTC for those months times column (g); lines 12-23 are
  required (line 10 No). Married filing separately without an exception repays the allocated APTC up to the line 28
  limit. Refused by name: more than one allocation line, and Part V (the alternative calculation for year of
  marriage). Hand-worked tests in tests/test_ptc.py (net PTC 469 and 350; repayment 750).
  2026-12-31: the QSEHRA, which was refused (fed.ind.form_8962 1.5.0; Pub. 974 for 2024-2025 stored): Worksheet N
  decides affordability (Form 8962 line 3 times .0839 / .0902, over 12, against the self-only SLCSP premium less the
  monthly self-only permitted benefit), and Worksheet Q Part III gives each QSEHRA month -0- when affordable or
  column (e) less the monthly permitted benefit (box 12 code FF over the months). Monthly amounts (lines 12-23) are
  required. Refused by name: 2026 (no 2026 Pub. 974), and a changed SLCSP, a second employer or mixed self-only and
  family benefits (separate Worksheets N). Hand-worked tests in tests/test_ptc.py (3,000; 0; 4,200).
  2026-12-31: Form 8962 Part V, the alternative calculation for year of marriage, which was refused
  (fed.ind.form_8962 1.6.0; Instructions for Form 8962 Table 4 and Worksheet 3, Pub. 974 Worksheets I-V for
  2024-2025). With ptc_allocation_or_marriage and monthly amounts, Table 4 (both unmarried on January 1, a joint
  return, coverage before the first full month of marriage, APTC paid) and Worksheet 3 (excess APTC) decide
  eligibility. Each spouse's alternative monthly contribution comes from half the household income and that spouse's
  alternative family size, and replaces line 8b for the pre-marriage months (through the month of marriage). It is
  used when Worksheet V column A is more than column B, and then line 26 is zero. Tests in
  tests/test_ptc_year_of_marriage.py and the source-proven benchmark p974-paulette-quentin-year-of-marriage (Pub. 974's
  example: 400 and 148, 5,026 against 3,486, line 24 7,021, repayment 1,402). Refused by name: 2026 (no 2026 Pub.
  974), Part V with Part IV or a QSEHRA, and amounts not given month by month.
  Added 2026-12-31: Schedule 1 line 21, the Student Loan Interest Deduction Worksheet for 2024-2026 (2026 from the
  draft; fed.ind.agi 1.5.0). student_loan_interest_paid (capped at $2,500) is phased out over $80,000 / $85,000
  ($165,000 / $170,000 / $175,000 joint) of worksheet line 4 by $15,000 ($30,000 joint), line 7 to three places; none
  when married filing separately or claimed as a dependent; refused by name with Form 2555, Form 4563 or excluded
  Puerto Rico income (the instructions send those to Pub. 970); a deduction already figured is still taken as stated.
  Tests tests/test_student_loan_interest.py (1,334.00; 1,667.50 joint; 666.00 for 2024; 1,250.00 for 2026).
  Done 2026-12-31: with Form 2555, Form 4563 or excluded Puerto Rico income, which was refused, Pub. 970 (2024,
  2025, stored) Worksheet 4-1 adds Form 2555 lines 45 and 50 and the excluded income to line 4 (fed.ind.agi 1.7.0).
  2026 stays refused until the 2026 Pub. 970. Tests: 666.00 (2024, Puerto Rico); 0 (Form 2555).
- [x] 12.10 Retirement: IRA deduction phaseouts, SEP/SIMPLE/solo 401(k), RMDs, early-distribution penalty
  (lines 4a-5b, Form 5329 Parts I and IX, the IRA Deduction Worksheet, and Schedule 1 line 16 from Pub. 560.
  Abstains: defined benefit plans, SARSEP deferrals, plan rates over 25%, SECURE 2.0 section 117 SIMPLE limits;
  basis and the other Form 5329 parts are 12.22)
  Done 2026-12-31: Pub. 590-A (2024, 2025) stored. Covered by a plan with Form 2555, Form 8815 or excluded adoption
  benefits, which was refused, now follows Worksheet 1-1: line 5 adds back Form 2555 line 45, Form 8815 line 14 and
  Form 8839 line 30 (fed.ind.ira_deduction 1.4.0). 2026 stays refused until the 2026 Pub. 590-A. Fixed: worksheet
  line 4 (Schedule 1 lines 11 through 19a) left out the HSA deduction, line 13, overstating line 5. Tests in
  tests/test_ira_magi.py (2,100 three ways; 2,800).
  Done 2026-12-31: social security benefits with traditional IRA contributions while covered by a plan, which was
  refused: Pub. 590-A Appendix B (2024, 2025) Worksheet 1 adds line 17's taxable benefits to modified AGI, Worksheet 2
  is the reduced deduction, and Worksheet 3 is the social security worksheet with the deduction subtracted
  (fed.ind.ira_deduction 1.5.0). 2026 stays refused. Tests: the Appendix B Comprehensive Example's worksheets (7,120;
  10,200) and 3,850 / 8,500 single.
  Done 2026-12-31: joint returns with line 10 under the two IRA limits or with Roth IRA contributions, which were
  refused: Pub. 590-A's Kay Bailey Hutchison Spousal IRA Limit and Worksheet 1-2 line 5 give the lower-paid spouse
  the other's compensation less that spouse's traditional and Roth contributions (ira_compensation_spouse,
  ira_roth_you, ira_roth_spouse asked only then; fed.ind.ira_deduction 1.6.0). 2026 stays refused. Tests: 9,000;
  10,000; 6,000 with a Roth contribution.
- [x] 12.11 Social Security benefits taxability worksheet
  (Form 1040 lines 6a-6b for 2024-2026; Form 8962 Worksheet 1-1 line 4. Abstains where the instructions send the
  filer to Pub. 915 or Pub. 590-A: lump-sum election, Forms 2555/4563/8815, IRA contributions while covered)
  Done 2026-12-31: the lump-sum election (Form 1040 line 6c; fed.ind.social_security 1.2.0; Pub. 915 for 2024-2026
  stored): Worksheet 2 for one or two earlier years after 1993 (that year's benefits plus the lump-sum payment, AGI,
  exclusions, tax-exempt interest, the taxable benefits previously reported, filing status) and Worksheet 4 for this
  year's benefits less the lump-sum payments; line 21 is used when smaller than Worksheet 1 line 19. The Pub. 915
  Terry Jackson example is a source-proven benchmark case (2,500 against 3,000); hand-worked tests in
  tests/test_social_security.py (7,100; 9,100 with two earlier years; 5,350 when the election is not lower).
  Refused by name: a year before 1994 (Worksheet 3) and more than two earlier years.
  Done 2026-12-31: Forms 2555, 4563 and 8815, excluded adoption benefits and Puerto Rico income with benefits, which
  were refused (fed.ind.social_security 1.3.0): Pub. 915 Worksheet 1 line 5 adds Form 8839 line 30 (line 28 for 2024),
  Form 2555 lines 45 and 50, and Form 4563 and Puerto Rico income (magi_additions); line 3 uses Schedule B line 2
  with Form 8815 (form_8815_exclusion added back). Hand-worked tests in tests/test_social_security.py (3,000;
  17,000; 9,600). IRA contributions while covered by a plan: see 12.10 (Pub. 590-A Appendix B; 2026 refused).
  Fixed 2026-12-31: Worksheet 1 line 6 (Schedule 1 lines 11 through 20, 23 and 25) now includes the HSA deduction
  (line 13) and Form 2555 line 50 (line 24j), which were left out (fed.ind.social_security 1.3.1).
- [x] 12.12 AMT (Form 6251)
  (Parts I-III for 2024-2026: final 2026 Form 6251, 2026 draft instructions. Lines 2b, 2g, 2i and the rest of lines
  2c-3 are preparer inputs. Abstains: AMT foreign tax credit, gains refigured for the AMT, REMIC residual interest)
  Done 2026-12-31: the REMIC residual interest floor (Instructions for Form 6251, 2024-2026, line 4 special rule;
  fed.ind.form_6251 1.15.0): line 4 is at least Schedule E line 38, column (c) (amt_remic_line38c, asked only with
  amt_remic_residual_interest), compared after the married-filing-separately addition; the no-AMT screen is skipped.
  Hand-worked test in tests/test_amt.py (line 4 200,000, AMT 25,219).
  Done 2026-12-31: Form 6251 line 7 with Form 2555 (Instructions for Form 6251, 2024-2026, Foreign Earned Income Tax
  Worksheet—Line 7; fed.ind.form_6251 1.17.0): line 3 is line 6 plus line 2c (as for the regular tax), and line 7 is
  the 26%/28% tax on line 3 less the tax on line 2c. With qualified dividends or a net capital gain (Part III with
  the Form 2555 modifications) it is refused by name. Hand-worked test in tests/test_foreign_earned_income.py (AMT
  52,762.25).
  Done 2026-12-31: Part III with gains refigured for the AMT (Form 6251 and its instructions, 2024-2026, lines 13-15;
  fed.ind.form_6251 1.18.0): lines 13 and 14 are the AMT worksheet line 4 or 13 and the AMT Schedule D line 19
  (amt_refigured_line13 and amt_refigured_line14), and line 15 is limited to the AMT Schedule D Tax Worksheet line 10
  when one was completed for the regular tax or the AMT; lines 20 and 27 keep the regular amounts. It replaces the
  refusal (and covers Schedule K-1 (Form 1041) box 12 codes B-F). Hand-worked test in tests/test_amt.py (AMT 25,527).
  Done 2026-12-31: line 7 with Form 2555 and Part III (Instructions for Form 6251, 2024-2026, Foreign Earned Income
  Tax Worksheet—Line 7 and Form 2555 under lines 13-15, 20 and 27; fed.ind.form_6251 1.19.0): line 12 is the
  worksheet line 3, line 13 is the AMT worksheet line 4 less the AMT capital gain excess (modifications 1 and 2),
  lines 20 and 27 are the regular QDCG worksheet line 5 as figured inside the Foreign Earned Income Tax Worksheet,
  and the worksheet line 4 is line 40. With gains refigured for the AMT it is refused by name. Hand-worked tests in
  tests/test_foreign_earned_income.py (line 7 132,900 and AMT 52,762.25; with an AMT capital gain excess, line 7
  13,785).
- [x] 12.13 Estimated tax penalty (Form 2210) and safe harbors
  (Part I with the $1,000 tests, 90% / 100% / 110% safe harbors and the no-prior-return rule; Part III Section A; the
  Penalty Worksheet for 2024 and 2025 with each rate period. Withholding is spread over the four due dates and payments
  go to the earliest underpayment (IRC 6654(b)(3), (g)(1)). Line 38 reduces the refund or adds to line 37. Abstains:
  waiver, Schedule AI, box D, Form 2210-F, late estimated payments, `other_taxes`, and 2026 until the 2026 instructions
  give the rates through April 15, 2027 (see 12.19). The guard still fires when the prior-year tax is not given)
  Done 2026-12-31: estimated payments on their actual dates (Instructions for Form 2210, 2024-2025, line 11
  Table 1 and Section B; fed.ind.form_2210 1.5.0, fed.ind.form_2210_penalty 1.1.0). With
  estimated_payments_on_due_dates false, each payment and its date (est_paid_1 and est_paid_1_date, up to eight, a
  new date input type) goes in the line 11 column for its period, and the Penalty Worksheet runs each part of an
  underpayment from its due date to the day paid, payments going first to the earliest underpayment, by rate period
  (irontax.underpayment); a payment on the next weekday after a weekend due date counts as on time. 2026 waits for
  the rate periods. Hand-worked test in tests/test_estimated_tax_penalty.py (the 10,000 paid July 15: 284.94).
  Done 2026-12-31: box D, withholding on the dates it was actually withheld (Instructions for Form 2210, line 11:
  "unless you can show otherwise"; fed.ind.form_2210 1.6.0, fed.ind.form_2210_penalty 1.2.0). With
  form_2210_actual_withholding_dates, each amount withheld and its date (wh_paid_1 and wh_paid_1_date, up to eight,
  adding up to line 6) goes in its line 11 column and the Penalty Worksheet runs by date. Hand-worked test: 20,000
  withheld April 15, 2025 gives 335.52 (605.23 by default). Still refused: 2026.
  Done 2026-12-31: Schedule AI, the annualized income installment method (box C), 2024-2025 (Form 2210 Schedule AI
  and its instructions; fed.ind.form_2210 1.7.0). Line 27 gives each column's line 10 installment. Columns (a)-(c) take
  the period amounts stated (f2210_ai_agi_a and the like: AGI, itemized deductions, QBI deduction, self-employment
  profit, social security wages, other taxes and credits, each asked only when the year has it); column (d) is the
  year's return. Part II figures the annualized self-employment tax. Refused by name: line 14 with qualified
  dividends or capital gain (each period's worksheet) or another tax method, Schedule 1-A deductions (2025), Schedule
  2 line 1 and line 16 box 3 taxes, Schedule J, a Form 4684 line 15 standard deduction, and Part II with two
  Schedules SE, an optional method, church employee income or CRP payments; 2026 waits for its instructions. The
  dated-payment ledger now takes the four installments. Hand-worked tests: 120,000 of interest earned late, 365.16
  (748.60 by the regular method); Schedule C 80,000, 547.63. The expression language now joins text with + for
  refusal messages that name a value (Schedule J's line 4 refusal raised an error before).
  Fixed 2026-12-31: Form 2210 line 2 left out household employment taxes (Schedule 2 line 9, Schedule H), which the
  instructions list ("If you're a household employer, include your household employment taxes on line 2"). They now
  count (fed.ind.form_2210 1.8.0, and Schedule AI column (d) line 16), except when no federal income tax was withheld
  and estimated payments would not be required without them (f2210_estimates_required_without_household_tax, asked
  only then). Hand-worked test: a 20,000 household employee, penalty 750.20 (621.96 without Schedule H).
  Done 2026-12-31: Schedule AI line 14 with qualified dividends or net capital gain (fed.ind.form_2210 1.9.0). The
  Form 2210 instructions name the Qualified Dividends and Capital Gain Tax Worksheet for line 14; Pub. 505 (2024, 2025;
  now stored) Worksheet 2-8 annualizes each period's qualified dividends and net capital gain by the period's
  annualization amount (f2210_ai_qd_a / f2210_ai_cg_a and the like, asked only then). Column (d) uses the year's
  amounts. Still refused: a period with a 28% rate gain or unrecaptured section 1250 gain, or with preferential income
  the year lacks (f2210_ai_period_rate_gains, assumed false and reported), and the Schedule D Tax Worksheet, Foreign
  Earned Income Tax Worksheet and Form 8615 methods. Hand-worked test: 40,000 of qualified dividends, penalty 280.48.
- [x] 12.14 Kiddie tax (Form 8615)
  (lines 1-18 for 2024-2026 with the itemizing child's line 2, other children's line 7 and the 12b share; lines 9,
  10 and 15 use the Tax Table, the Tax Computation Worksheet or the Qualified Dividends and Capital Gain Tax
  Worksheet; Line 5 Worksheets #1 and #3 split the child's qualified dividends and net capital gain. Abstains: 28%
  rate gain or unrecaptured section 1250 gain (Schedule D Tax Worksheet), a parent using Schedule J or Form 2555, a
  child with qualified dividends or net capital gain who itemizes or has a Form 4952 line 4g election, and a child
  filing Form 2555)
- [x] 12.15 Foreign Earned Income Tax Worksheet (Form 2555)
  (the Form 2555 line 45 exclusion on Schedule 1 line 8d and the line 50 housing deduction on line 24j; the worksheet
  lines 1-6 with the Tax Table, Tax Computation Worksheet or the QDCG worksheet and its capital gain excess
  footnote; the exclusions added back to the modified AGI of Schedule 8812, Form 8863, Form 8962, Schedule 1-A and
  the Form 8960 MAGI Worksheet. Form 2555 itself (the exclusion amounts) is a preparer input. Abstains: the
  Schedule D Tax Worksheet, Form 8615, and the AMT when line 6 is above zero (the AMT's own worksheet))
  Done 2026-12-31: the worksheet with Form 8615 for a child with ordinary income (fed.ind.regular_tax 1.21.0): Form
  8615 line 4 is the worksheet's line 3 ("Child files Form 2555"), line 17 the tax on it, and the worksheet's line 4
  is Form 8615 line 18. Refused by name: the child's qualified dividends or net capital gain (the line 14 capital gain
  excess) and Schedule J. Tests tests/test_feitw_form_8615.py (2,240).
- [x] 12.16 Other Form 1040 line 16 taxes (Form 8814, Form 4972, section 962, education credit recapture, Form 8621)
  (part 1: Form 8814 for one child, lines 1a-15, with line 9 on Form 1040 lines 3a and 3b, line 10 on line 7
  or Schedule D line 13, line 12 on Schedule 1 line 8z and in net investment income, and line 15 in the new
  Form 1040 line 16 total that Form 6251 line 10 and line 18 use. Abstains: more than one Form 8814, line 4 at the
  gross income limit, line 10 with a stated capital loss, and Alaska Permanent Fund dividends when the NIIT applies;
  part 2: Form 4972 for one recipient, Parts II and III with the Tax Rate Schedule, on line 16 and subtracted on
  Form 6251 line 10; multiple recipients abstain; part 3: the box 3 taxes the line 16 instructions have the
  preparer figure on other forms or statements (section 962 net of Form 1118, education credit recapture, Form 8621
  line 16e, Form 8978 line 14, section 965(i)) are taken as stated behind one question and added to line 16; a
  negative Form 8978 line 14 (Schedule 3 line 6l) abstains)
  Done 2026-12-31: a negative Form 8978 line 14 (Instructions for Form 1040, 2024-2026, Negative Form 8978
  Adjustment Worksheets): kept off line 16; Schedule 3 line 6l is the negative amount but not more than Form 1040
  line 18 (f8978_sch3_line6l, a nonrefundable credit), and what it cannot use reduces Schedule 2 line 17z (13z for
  2026) by up to the chapter 1 taxes in Part II, stated as form_8978_sch2_chapter1_taxes (fed.ind.form_1040_line_16
  1.5.0, fed.ind.total_tax 1.14.0). Form 2210 line 2 with that Schedule 2 adjustment is refused by name. Hand-worked
  test in tests/test_line16_other.py; bench case other-line16-negative-8978-credit-2026 replaces the abstention.
  Done 2026-12-31: Form 4972 for multiple recipients (Form 4972 instructions, 2024-2026, Multiple recipients of a
  lump-sum distribution; fed.ind.form_4972 1.1.0). With a recipient that is not a trust, lines 8 and 11 are the
  whole-distribution amounts (box 2a, or box 2a less box 3, and box 8 divided by the percentages) and line 29 is the
  Step 5 worksheet, line 25 less line 28 times the box 9a percentage (form_4972_box9a_percent); trusts sharing only
  with trusts figure the tax on the total lump sum and take their percentage of it
  (form_4972_all_recipients_trusts). Hand-worked tests in tests/test_form_4972.py (2,349.60 and 3,149.60).
- [x] 12.17 Pub. 596 Worksheet 1 (EIC investment income with rents, royalties, passive activities, Form 8814, Form 4797)
  (lines 1-14 for 2024-2026, with Form 8814 lines 1b, 9, 10 and 12 taken from the computed Form 8814 and Worksheet 2
  for a child's Alaska Permanent Fund dividend; the royalty, rental, passive activity and Form 4797 lines are asked
  together only when eic_worksheet1_items is true. The engine no longer abstains for them)
- [x] 12.18 Schedule 3-A (2026): federal public benefit — the refunded part of the EIC, ACTC, refundable AOTC and
  refundable adoption credit (Form 1040 line 32b); a guard flags it until the final form is published
  (computed from the IRS draft, typed `form_draft` until 12.19: lines 1a-8, with line 4 from Form 8959 line 12, Form
  5329 line 55 and the stated Section B part of other taxes; line 32b reduces total payments in the new
  fed.ind.payments rule. In 2026 decline_actc is the line 7 answer, as the 2026 Form 1040 has no ACTC box. The guard
  is removed)
- [ ] 12.19 Replace the 2026 IRS early-release drafts (Form 1040 instructions, Schedule 8812 instructions,
  Schedule 3-A, Schedule A and its instructions) with the final releases, re-verify the `form_draft` records and re-run
  `irontax bench`; add Pub. 936 and Pub. 526 (2026) when published so Table 1 and Worksheet 2 cover 2026
  (checked 2026-12-26: the drafts are unchanged and the final URLs still serve the 2025 editions); add the 2026
  Instructions for Form 2210 and the Penalty Worksheet rates when published (the 2026 Form 2210 is a draft; the posted
  draft instructions are still the 2025 edition); replace the 2026 Form 990-T, Schedule A (Form 990-T) and Form 990
  and 990-T instruction drafts (13.12) and settle the 2026 corporate charitable limit on Form 990-T
  Part 1 done 2026-12-28: the final 2026 Instructions for Schedule 8812 (revised Dec 23, 2026) are posted at
  irs-pdf/i1040s8.pdf (snapshot irs-i1040s8-2026). Records i1040s8-2026, -eiw, -amt-rrta and -clwb now cite it as
  form_instructions; all 22 excerpts are unchanged from the draft (the final differs only in layout and a What's New
  note on Schedule 3-A), and bench case ctc-filer-without-ssn-abstains-2026 now quotes the final. Checked the same
  day: the Form 1040 instructions, Schedule A and its instructions, Pub. 936, Pub. 526, the Instructions for Form
  2210 and the Form 990-T, Schedule A (Form 990-T) and Form 990 instructions at the final URLs are still the 2025
  editions, and Schedule 3-A has no final URL yet.
  Part 2 done 2026-12-28: 15 more early-release drafts now have final 2026 releases at irs-pdf/ and are replaced
  (snapshots irs-<form>-2026, 21 records moved off form_draft): Forms 8959, 8960, 8880, 2441, 8863, 8962, 5329,
  1041, Schedule D (Form 1041), 1065, 1120-S and 4952 and the Instructions for Forms 8959, 2441 and 5329. Each was
  word-diffed against its draft. The one change in substance: final Form 5329 line 61 taxes 6% of the smaller of
  line 60 or the Trump account's value on December 31, 2026 (the draft taxed all of line 60), so fed.ind.form_5329
  1.4.0 asks f5329_trump_value when line 60 is more than zero. Nine Form 5329 excerpts were requoted for reworded
  lines (14, 22, 30, 38, 46, 59-62). Still drafts: the rest of the 2026 irs-dft snapshots, whose final URLs still
  serve the 2025 editions.
  Checked 2026-12-30: the final URLs of all 42 draft snapshots still cited (and of Pub. 936, Pub. 526, Pub. 537, the
  Instructions for Form 2210 and Form 2210-F and Form 2210-F) still serve the 2025 editions; the Instructions for
  Form 8606 URL is a placeholder page and Schedule 3-A has no final URL. Nothing to replace yet.
  Part 3 done 2027-01-01: eight more finals are posted and replace their drafts (18 records moved off form_draft):
  Forms 8995 and 8995-A, Schedule A (Form 8995-A), Schedule A (Form 990-T), the Instructions for Forms 6251, 8995
  and 8995-A, and the Instructions for Form 8992 (Rev. December 2026, snapshot irs-i8992-2026-12). The forms and
  the Form 6251, 8992 and 8995-A instructions match their drafts word for word. One quote was requoted for spacing
  ("12e,12f,"). The Instructions for Form 8995 add a definition for the line 16 minimum deduction, and the
  Instructions for Form 8995-A already had it for line 40. Aggregate active QBI is the net QBI or loss from the
  businesses in which the taxpayer materially participates, including a prior-year loss carryforward attributable to
  an active business. fed.ind.qbi_minimum_deduction 1.1.0 now follows that definition. With every business active,
  the aggregate is the QBI taken into account less the carryforward; otherwise the aggregate is asked
  (qbi_active_income). Participation is asked when the total is at least $1,000 or a source of QBI is a loss. Tests in
  tests/test_qbi_minimum_2026.py. Still drafts: the rest, whose final URLs serve the 2025 editions (Form 1040
  instructions, Schedule A, Schedule 3-A, Forms 1120, 2210, 4797, 8615, 8814, 8949, 990-T and CT-1, and most
  instructions).
- [x] 12.20 Form 1062 (2026): section 1062 installment of the tax on a sale of qualified farmland property to a
  qualified farmer (Form 1040 line 24b, Schedule 3 line 13e) — a guard flags it
  (computed: fed.ind.form_1062 lines 1-15; line 24b, line 24c and Schedule 3 line 13e in fed.ind.payments; abstains
  for the Schedule D Tax Worksheet, Form 8615, Form 2555, line 2 additions and stated Schedule 3 credits; the guard is removed)
- [x] 12.21 Schedule D Tax Worksheet: 28% rate gain (collectibles, §1202 exclusion) and unrecaptured section 1250 gain
  worksheets, and the Form 4952 line 4g election
  (lines 1-9 of the §1250 worksheet come from Forms 4797 and 6252 when a case gives `property_sales` or
  `installment_sales` (13.2 parts 1 and 2))
- [x] 12.22 Form 8606 (nondeductible IRA basis, Roth distributions and conversions), the Simplified Method Worksheet for
  pensions, and Form 5329 Parts II-VIII (education and ABLE distributions, excess contributions) — guards flag them
  (Simplified Method Worksheet done for 2024-2026: lines 1-11 with Tables 1 and 2; the General Rule and several
  partially taxable pensions abstain. Form 8606 Parts I-III done for 2024-2026 (one form; the Pub. 590-B special
  computation, several Forms 8606 and Form 8915-F amounts abstain). Form 5329 Parts II-VIII done for 2024-2026: the
  10% tax on education and ABLE distributions and the 6% excess-contribution taxes, capped by the year-end value; Part
  II counts on Form 2210 line 2 and, for 2026, Parts III-VIII are in Schedule 3-A line 4. The guards are removed)
  Done 2026-12-31: the Pub. 590-B special computation, which was refused (fed.ind.form_8606 1.1.0; Pub. 590-B 2024
  and 2025 stored): with a distribution or conversion and traditional IRA contributions that may not be fully
  deductible, Worksheet 1-1 figures the nontaxable part (all the year's contributions, f8606_ws_line2, in the basis).
  When Form 8606 line 5 is at least its line 8, lines 13, 15a and 18 come from the worksheet; otherwise lines 6-15c
  as usual. Modified AGI for the IRA deduction uses the worksheet's taxable part (fed.ind.ira_deduction 1.7.0).
  Fixed: a conversion alone (line 8, no line 7) skipped this computation. The Pub. 590-B Rose Green example is a
  source-proven benchmark case (4,540 taxable; line 14 340). Refused by name: 2026 (no 2026 Pub. 590-B), and QCDs or
  an HSA funding distribution in the year.
  Done 2026-12-31: a separate Form 8606 for each spouse on a joint return (f8606_spouse_form; the spouse's lines are
  the f8606s_ facts in fed.ind.form_8606_spouse 1.0.0, with its own Pub. 590-B Worksheet 1-1). Both forms' taxable
  amounts go on line 4b and both count against line 4a. Forms 8606 for inherited IRAs with basis stay refused.
  Done 2026-12-31: other pensions, annuities or rollovers on line 5a beside the annuity with after-tax contributions
  (fed.ind.retirement_income 1.3.0): the worksheet runs on that annuity's own payments (sm_annuity_payments) and the
  stated taxable part of the others (pension_other_taxable) is added on line 5b, as the Simplified Method Worksheet's
  "More than one pension or annuity" directs. A second partially taxable annuity and the General Rule stay refused.
  Done 2026-12-31: a second partially taxable annuity gets its own Simplified Method Worksheet (the sm2_ facts,
  fed.ind.retirement_income 1.4.0), its line 9 added on line 5b and its line 10 reported (sm2_line10). More than two
  such annuities and the General Rule stay refused.
- [x] 12.23 Form 5329 Part X (2026): the additional tax on excess contributions to a Trump account during the growth
  period — a guard flags it
  (computed from the 2026 draft with Part XI, the 100% tax on distributed earnings; Part XI makes the 2026 Form 2210
  abstain until its instructions are published; the guard is removed)
- [x] 12.24 Gambling winnings and losses: Schedule 1 line 8b, and Schedule A line 16 (2026: line 17a) only to the
  extent of the winnings, with the 2026 limit to 90% of the losses (P.L. 119-21 §70114, IRC §165(d))
  (done 2026-12-28 for 2024-2026: gambling_winnings in fed.ind.income 1.13.0; gambling_losses in fed.ind.schedule_a
  1.7.0, step gambling_loss_deduction with param gambling_loss_rate 1, 1 and 0.9; a stated gambling_losses chooses
  the Schedule A path (fed.ind.schedule_a_selection 1.2.0). Before this, winnings could only go in other_income and
  losses in other_itemized_deductions, which for 2026 would have allowed all of the losses on line 17z. Winnings
  and losses of a gambling trade or business stay on Schedule C as stated.)

- [ ] 12.25 Form 8889, health savings accounts: the HSA deduction (Schedule 1 line 13), taxable distributions and
  testing-period income (line 8f), and the additional 20% and 10% taxes (Schedule 2 lines 17c-17d; 13c-13d for 2026)
  Part 1 done 2026-12-31: fed.ind.form_8889 for 2024-2026 from Form 8889 and its instructions (stored). Line 3 is the
  full-year amount (4,150 / 4,300 / 4,400 self-only; 8,300 / 8,550 / 8,750 family) plus $1,000 at 55 when unmarried or
  self-only, or the Line 3 Limitation Chart by months with the last-month rule (the greater of the chart and December's
  coverage); line 7 the additional contribution amount for a married filer 55 or older with family coverage (its
  worksheet by months); lines 4, 9 and 10 reduce the limit; line 13 is none for someone else's dependent. Part II
  lines 14a-17b with the death, disability and age-65 exceptions; Part III lines 18-21 as stated amounts. Wired into
  AGI, Schedule 1 line 8f (and the NIIT question for other income), Schedule 2, Form 2210 line 2 and Schedule AI line
  16, and Schedule CA (540) lines 8f and 13 column B (California does not recognize HSAs; a funding distribution or
  Part III income is refused there). fed.ind.guard.hsa_excess flags excess contributions for Form 5329 Part VII.
  Tests tests/test_hsa.py. Still open: both spouses with HSAs on a joint return (two Forms 8889 and the line 6
  allocation), a married filer 55 or older with both self-only and family months, and Form 5329 Part VII line 47
  figured from Form 8889.
  Part 2 done 2026-12-31: both spouses with HSAs (fed.ind.form_8889 1.1.0). On a joint return a second Form 8889 is
  figured from the hsa_spouse_ facts and the totals go on Schedule 1 and Schedule 2. When both are eligible and either
  has family coverage, both use only the family plan and line 6 divides line 5 equally, or as agreed
  (hsa_family_limit_you); filing separately, your form takes your share. Refused by name: sharing family coverage for
  part of the year (line 6 steps 1-4) or with Archer MSA contributions. Tests: 7,275; 10,550 at 55; 10,600 both
  self-only; 8,550 by agreement; 4,275 filing separately; the spouse's distributions. Still open: a married filer 55
  or older with both self-only and family months, line 6 for a partial year, and Form 5329 Part VII line 47 figured
  from Form 8889.
  Part 3 done 2026-12-31: Form 5329 Part VII from Form 8889 (fed.ind.form_5329 1.5.0, fed.ind.form_8889 1.2.0):
  lines 43, 44 and 47 are figured from your Form 8889 unless stated (line 47: line 2 over line 12, less excess
  withdrawn by the due date, hsa_excess_withdrawn, plus excess employer contributions), Part VII applies by itself when
  there is an excess, and last year's excess deductible this year (the smaller of line 43 or line 42 over line 44)
  is added to Form 8889 line 13, as the Form 5329 line 43 instructions direct. The guard now flags only a spouse's
  excess (the spouse's own Form 5329) and excess employer contributions (other income unless on Form W-2). Tests:
  42.00; none when withdrawn; 1,000 of last year's excess deducted; 102.00. Still open: a married filer 55 or older
  with both self-only and family months, and line 6 for spouses sharing family coverage for part of the year.
  Both stay refused by name because the sources leave them unsettled (checked 2026-12-31 against the Instructions for
  Form 8889 and Pub. 969 for 2025). For the first, the Line 3 Limitation Chart gives a filer 55 or older $5,300 for a
  self-only month, but the line 3 Note puts the whole additional amount on line 7 for a married filer with family
  coverage at any time, and line 7 counts months with family coverage. For the second, line 6 Step 1 refigures line 5
  from "the total of the worksheet amounts" for the family months without saying whether that total is divided by 12.
  Done 2027-01-01: your spouse's Form 5329 Part VII on a joint return (Instructions for Form 5329, 2024-2026, "Joint
  returns ... complete a separate form for each of you", the combined tax on Schedule 2): lines 43, 44 and 47 from
  your spouse's Form 8889, with your spouse's prior-year excess (f5329_spouse_line42, also deducted on their line 13),
  excess withdrawn by the due date (hsa_spouse_excess_withdrawn) and HSA value (f5329_spouse_hsa_value);
  fed.ind.form_8889 1.3.0, fed.ind.form_5329 1.6.0. Hand-worked tests in tests/test_hsa_spouse_5329.py (43.50; 30.00;
  43.50; 0). Guard fed.ind.guard.hsa_excess 1.2.0 now covers only excess employer contributions as other income.
  Done 2027-01-01: excess employer HSA contributions (Instructions for Form 8889, 2024-2026, Excess Employer
  Contributions): not withdrawn by the due date (hsa_employer_excess_withdrawn, treated as not contributed) and not
  included on Form W-2 (hsa_employer_excess_in_wages), they are other income on Schedule 1 line 8z
  (f8889_employer_excess_income, fed.ind.income 1.18.0); Form 5329 line 47 takes the excess not withdrawn
  (fed.ind.form_8889 1.4.0); each spouse's separately. Guard fed.ind.guard.hsa_excess is retired. California refuses
  by name the excess in federal other income with Schedule CA line 1h column C (ca.ind.form_540 2.27.0). Hand-worked
  tests in tests/test_hsa_employer_excess.py (AGI 80,700 and 42.00; 80,000; 0).
## Phase 13 — Business, entity, and property coverage

- [x] 13.1 Depreciation: MACRS tables, conventions, §179, bonus by placed-in-service date, listed property; amortization (§197)
  (done for 2024-2025: `irontax.form4562` prepares a case's `assets` with rule fed.ind.form_4562, whose parameters are
  the Pub. 946 Appendix A tables (A-1 to A-8, extracted from the stored text by script, every column totaling 100%),
  the section 179 limits, the special allowance rates (by acquisition date, with the 2025 40% election) and the
  passenger automobile limits. Refused by name: dispositions (13.2), recapture, ADS with the mid-quarter convention,
  automobiles with section 179, a 100% allowance or past the recovery period, qualified real property, and a
  current-year election cut by the business income limit. 2026 is guarded until the 2026 Pub. 946 is out (12.19))
- [x] 13.2 Property transactions: basis tracking, §1231, recapture (§1245/§1250), like-kind exchanges (§1031), installment sales
  (part 1 done for 2024-2026: `irontax.form4797` places a case's `property_sales` in Form 4797 Parts I-III (section 1245
  recapture, straight-line MACRS real property with its unrecaptured section 1250 gain, held 1 year or less in Part II),
  and rule fed.ind.form_4797 nets section 1231 with the 5-year lookback into Schedule D line 11, Schedule 1 line 4, the
  Unrecaptured Section 1250 Gain Worksheet and Form 8960 lines 5a-5b. Part 2 done for 2024-2026: `irontax.form6252`
  figures Form 6252 lines 5-26 for a case's `installment_sales` (year-of-sale recapture, debt over basis as a payment,
  the 4-digit gross profit percentage, unrecaptured section 1250 gain reported first) and sends line 26 to Form 4797
  line 4 or 10 or Schedule D line 4 or 11; related-party sales, the pledge rule and section 453A interest are refused
  by name. Part 3 done for 2024-2026: `irontax.form8824` figures Form 8824 lines 15-25 for a case's
  `like_kind_exchanges` of real property (liabilities netted as in the instructions' Taylor and Finley example, section
  1245 real property recapture, the 45- and 180-day limits), sends line 21 to Form 4797 line 16 (2026: 17) and line 22
  to Form 4797 line 5 or Schedule D, and figures the unrecaptured section 1250 gain in line 22 from section 1(h)(6)
  (the Schedule D worksheet has no Form 8824 line). Part 4 done for 2024-2025: a Form 4562 asset with a `disposed`
  entry takes the year-of-disposition depreciation (half-year, mid-quarter by quarter, mid-month) and its
  depreciation allowed or allowable to date from the tables, and its sale goes to Form 4797; 15-year section 1250
  property recaptures its depreciation over straight line (Table A-8) on line 26a-26b. What is left is TODO 13.15)
- [x] 13.3 Partnerships (Form 1065): K-1 items, outside basis, at-risk and passive limits (§465, §469), §704(d)
  (part 1 done for 2024-2026: a case's `partnership_k1s` are run through the Partner's Instructions' Worksheet for
  Adjusting the Basis of a Partner's Interest, losses are limited to basis pro rata by class with the rest carried
  forward (section 704(d)), and boxes 1-10, 14A, 18A-C, 19A and 20Z go to Schedule E Part II, Form 1040 lines
  2a-3b, Schedule D lines 5 and 12, the 28% and 1250 worksheets, Form 4797 line 2, Schedule SE line 2, Form 8995,
  Form 8960 and Pub. 596 Worksheet 1; a Form 461 screen refuses business losses over the threshold. Part 2 done for
  2024-2026: Form 6198 Parts I, II and IV limit box 1 to the simplified amount at risk (lines 6-10b, from the
  partner's nonrecourse share in item K1) with the rest carried forward; box 1 without material participation and
  boxes 2 and 3 are passive activities on Form 8582 (Part IV with active participation, Part V otherwise), whose
  rule figures modified adjusted gross income, the $25,000 special allowance and its phase-out (MFS: $12,500 and
  $75,000, none if the spouses lived together) and the losses allowed (line 11); Parts VI-VII allocate the allowed
  and unallowed losses by activity, and the report shows each partner's ending basis and every carryforward. The
  three Pub. 925 examples are source-proven cases. What is left is TODO 13.16)
- [x] 13.4 S corporations (Form 1120-S): shareholder basis and debt basis, distributions, reasonable compensation flag
  (done for 2024-2026 at the shareholder level: a case's `s_corporation_k1s` run through Form 7203 (Rev. December
  2022): stock basis with distributions before nondeductible expenses before losses, a distribution over stock basis
  as a capital gain on Form 8949, losses beyond stock basis against debt basis, debt basis restored by a net increase
  first, a repayment of a formal note with reduced basis partly a capital gain, and Part III's pro rata allocation
  with the rest carried forward. Boxes 1-9, 16A-D and 17V go to the return through the same passive (Form 8582) and
  line placement as partnership K-1s, without self-employment tax. An officer who takes distributions and less in
  wages is flagged for review (Instructions for Form 1120-S, lines 7 and 8). The K-1 guard now covers estate and
  trust K-1s only (TODO 13.6), and what 13.4 refuses by name is in TODO 13.16)
- [x] 13.5 C corporations (Form 1120): 21% rate, dividends-received deduction, NOLs (80% limit), E&P
  (done 2026-12-26: a case with `"return": "1120"` runs the `fed.corp.*` rules, the corporation issue catalog
  and only the corporation guards. Form 1120 lines 1a-36 for 2024-2026: total income (line 8 never a loss), the
  charitable contribution limit at 10% of taxable income before contributions and special deductions with the
  5-year carryover, and for 2026 the 1% floor (the part under it carried only when contributions pass the 10%
  ceiling); Schedule C lines 1, 2, 11 and 20 with the Worksheet for Schedule C, Lines 9 and 22 (the section 246(b)
  limit, lifted in a year with an NOL); the NOL deduction with pre-2018 NOLs first and post-2017 NOLs limited to 80%;
  the 21% tax and Schedule J; payments, section 1062 lines from 2025, and the amount owed or overpaid. Guards report
  other Schedule C dividends and inclusions, sections 382 and 384, and consolidated returns and special computations;
  the firm policies read the corporation's balance due and overpayment. Current year earnings and profits come from
  the Form 5452 worksheet (line 28, less federal income taxes and other debits, plus credits), and a `distributions`
  list is split by Pub. 542: current E&P pro rata, accumulated E&P in date order, and with a deficit the part
  prorated to each date (stated by the preparer) reducing the balance available then; the dividend, nondividend and
  year-end accumulated E&P follow, with a Form 5452 table. The three Pub. 542 examples and the Form 5452 worksheet
  example are source-proven cases. The guarded items, distributions on more than one class of stock and the
  charitable limit with an NOL carryover are TODO 13.17)
- [x] 13.6 Estates and trusts (Form 1041): DNI, distribution deduction, compressed brackets (Table 5 already snapshotted)
  (done 2026-12-26: a case with `"return": "1041"` runs the `fed.fid.*` rules, issues and guards for 2024-2026 from the
  stored Forms 1041, their instructions, Schedule D (Form 1041) and Form 8960 (2026 drafts). Total and adjusted total
  income, the Schedule A charitable deduction, Schedule B (line 1 with the loss rules, DNI, the tax-exempt interest
  adjustment on line 12, the distribution deduction), the exemption ($600, $300, $100, and the qualified disability
  trust amount from the Rev. Procs., $5,300 for 2026 where the draft instructions still print $5,100), the tax on
  the Table 5 brackets with Schedule D Part V for qualified dividends and capital gains, the trust net investment
  income tax (Form 8960 Part III, screened by an upper bound on AGI), payments, section 1062 lines from 2025, and the
  amount owed or overpaid. Refused by name: a net operating loss, the Schedule D Tax Worksheet, Schedule A for a
  simple trust, corpus distributions by a simple trust; guards report special filers (grantor trusts, ESBTs and
  others) and the separate share, accumulation distribution and other-tax-exempt-income rules. What is left is TODO 13.18)
- [x] 13.7 Entity-level ↔ owner-level flow-through in one simulation
  (done 2026-12-26: `irontax simulate` (irontax.flowthrough.simulate) runs a partnership (`"return": "1065"`) or S
  corporation (`"return": "1120S"`) case with its `owners`. Rules fed.pship.income and fed.scorp.income compute page 1
  ordinary business income from the stored 2024-2026 Forms 1065 and 1120-S, and the Schedule K items are split by
  each owner's share (Form 1065 instructions, How Income Is Shared Among Partners; Form 1120-S instructions, item G),
  rounded to the cent with the remainder on the largest share. Partners get their own guaranteed payments and
  distributions, and box 14 code A from the self-employment worksheet (general partners: share of line 3a plus
  guaranteed payments; limited partners: guaranteed payments for services). Each K-1 joins the owner's Form 1040 case,
  which is resolved through the existing K-1 paths. Guards report the Schedule K items not carried, special allocations,
  changes in ownership and entity-level taxes; the rest is TODO 13.19)
- [x] 13.8 Carryforwards/carrybacks across years (NOL, capital loss, charitable, credit carryforwards)
  (done 2026-12-26: individual NOLs from the stored Form 172 (Rev. December 2024) and its instructions and IRC §172:
  Part I figures the year's NOL (rule fed.ind.form_172, asking for the business and nonbusiness amounts only in a loss
  year); rule fed.ind.nol_deduction takes the NOL carried from years after 2017 on Schedule 1 line 8a, at most 80% of
  taxable income figured without the NOL and QBI deductions (a pipeline first pass); fed.ind.nol_carryover carries
  the rest plus the year's NOL (§172(b)(2), refused by name when a capital loss deduction or section 1202 exclusion
  needs Part II modified taxable income); Form 6251 adds the NOL back on line 2e and asks for the ATNOLD (line 2f)
  only when the AMT could apply. `irontax rollforward` (irontax.carryforward) carries every carryover the rules figure
  into next year's input names (capital loss, charitable, QBI and REIT/PTP losses, individual and corporate NOLs split
  pre-2018/post-2017, corporate charitable) and each K-1's ending basis, basis-suspended, at-risk and passive losses
  into next year's K-1 keys; a carryover it cannot figure is listed with what it needs. Credits with carryforwards are
  not computed at all, so their carryforwards move with them to 13.21; pre-2018 NOLs, carrybacks and Part II to 13.20)
- [x] 13.9 Coverage map of every federal tax type, with what is computed, guarded or out of scope: individual income,
  business and entity income, employment taxes, estate and gift, excise, exempt organizations, international
  information returns. Kept current by `irontax capabilities`
  (`knowledge/coverage/federal.json`, checked by `irontax rules validate`: every rule and guard must be mapped and
  every name must exist; the capability matrix renders it with each item's years)
- [x] 13.10 Employment taxes: Forms 941, 940 and 944, Schedule H household employers, and W-2/W-3 reconciliation
  (done 2026-12-26: Forms 941, 944 and 940 resolve as returns from stated lines; `irontax payroll` figures them from
  each employee's pay by quarter with the year's social security wage base, the $200,000 Additional Medicare Tax
  withholding threshold and the $7,000 FUTA wage base, the Schedule A (Form 940) credit reduction, the quarterly
  FUTA liability, Forms W-2 and W-3 and the W-3 reconciliation; a household employer gets Schedule H, carried into
  Schedule 2 and the 2026 Schedule 3-A; what is not figured is guarded, TODO 13.22)
- [x] 13.11 Estate and gift taxes: Form 709 (annual exclusion, lifetime exemption, gift splitting) and Form 706
  (gross estate, deductions, unified credit, portability/DSUE) (done 2026-12-26: `"return": "709"` with a `gifts` list
  figures Schedule A by donee, with the annual exclusion for present interests, gift splitting, a spouse who is not a
  U.S. citizen and charity, then Part II with prior gifts, the applicable credit and DSUE; `"return": "706"` figures
  the Recapitulation, the tax on Table A, the credit with DSUE received, the filing requirement and the DSUE amount
  portable to a surviving spouse, for 2024 (Rev. August 2019) and 2025-2026 (Rev. August 2025); what is not figured is
  guarded, TODO 13.23)
- [x] 13.12 Exempt organizations: Form 990-T unrelated business income tax and the Form 990-series filing threshold
  (done 2026-12-26: `"return": "990T"` with an `unrelated_trades` list figures each Schedule A (Form 990-T) with
  its post-2017 NOL (80% of the trade's line 16), Part I line 1 from the positive trades only, the charitable
  deduction (10% for corporations, 50%/30% for trusts), pre-2018 NOLs, the $1,000 specific deduction, the 21% rate or
  the Tax Rate Schedule for Trusts, Part III and the $1,000 filing requirement, for 2024-2026 (2026 from the IRS
  drafts, typed `form_draft`); and which of Form 990, 990-EZ or 990-N an organization files; refusals are TODO 13.24)
- [x] 13.13 International: foreign tax credit (Form 1116), FBAR/Form 8938 thresholds, and the Forms 5471/8865 and PFIC
  (8621) guards turned into computations
  (part 1 done 2026-12-26: Form 1116 for passive and general category income, with the election to claim the credit
  without the form, feeds Schedule 3 line 1 and the credit limits; the AMT is refused for a foreign tax credit only
  when Form 6251 line 7 is more than line 10; the FBAR and Form 8938 filing requirements for 2024-2026. Part 2 done
  2026-12-26: Form 8621 Parts III and IV from a case's `pfics` list, QEF ordinary earnings and mark-to-market amounts
  on Schedule 1 line 8z and QEF net capital gain in Part II of Schedule D. Part 3 done 2026-12-26: a case's `cfcs`
  list figures Form 8992 for an individual U.S. shareholder (GILTI with the deemed tangible income return for
  2024-2025, net CFC tested income for 2026) on Schedule 1 line 8o and the Form 5471 Schedule I inclusions on line 8n;
  a foreign partnership's Schedule K-1 (Form 8865) runs through the K-1 engine with "form": "8865". What is refused
  or guarded is TODO 13.25)
- [x] 13.14 Excise taxes: Form 720 (common abstracts) and Form 2290
  (done 2026-12-26: `"return": "2290"` with a `vehicles` list figures each vehicle's tax from its weight category,
  the annual tax (column (1)(a), or (1)(b) for a logging vehicle used in July) or Partial-Period Table I for its first
  month, suspended vehicles under the 5,000/7,500-mile limits, and Part I lines 2-6, for the periods beginning July
  2024, 2025 and 2026; `"return": "720"` figures IRS Nos. 22, 29, 33, 41, 42, 60, 62, 114, 133 (the PCOR fee at the
  year's two rates) and 140 from their bases, the Part I and II totals with the other abstracts stated, and Part III;
  what is refused or stated is TODO 13.26)
- [x] 13.15 The property transactions 13.2 refuses by name: Form 4684 casualties and thefts, related-party installment
  sales (Form 6252 Part III) and exchanges (Form 8824 Part II), the pledge rule and section 453A interest, multi-asset
  exchanges and other property given up, dispositions of listed property, section 197 intangibles and partly personal
  assets, and the straight-line comparison for mid-quarter or 20-year section 1250 property
  (part 1 done 2026-12-26: a `casualties` list figures Form 4684 Section A for 2024-2026: each property's gain
  (line 4) or loss (lines 5-9), the $100 reduction per event, Worksheet 1-1 for losses not attributable to a declared
  disaster, lines 16-18 with 10% of AGI to Schedule A, and a net gain to Schedule D lines 4 and 11 by holding period.
  Part 2 done 2026-12-27: business and income-producing property in the same list figures Section B, Part I lines
  20-27 (totally destroyed or stolen: the basis) and Part II lines 29-39, to Form 4797 lines 3 and 14 (2026: 15),
  Schedule A and Form 8960 line 5b. Still open: casualty gains on depreciated property (line 33, Form 4797 Part III),
  employee property, Section C and condemnations (guarded), qualified disaster losses ($500 reduction, with the
  standard deduction, guarded), collectibles gains on the 28% worksheet, and the rest of this item.
  Part 3 done 2026-12-27: related-party installment sales figure Form 6252 Part III (a second disposition within 2
  years, lines 30-37, the line 29 exceptions, and line 34 as next year's deemed payment), and section 453(g) sales
  of depreciable property are refused with the direction to report a sale; related-party exchanges take the Form
  8824 Part II answers and, with a disposition and no line 11 exception, are refused with the direction to report a
  sale. Part 4 done 2026-12-27: the pledge rule (net proceeds of a secured debt are a payment, up to the unpaid
  contract price) and the section 453A interest on deferred tax (Pub. 537: applicable percentage from the year of
  sale, unrecognized gain at the maximum ordinary or capital gain rate, the December underpayment rate from the
  Instructions for Form 2210) to Schedule 2 for 2024 and 2025; 2026 waits on the December 2026 rate (12.19) and
  section 1250 property is refused. Parts 5-6 done 2026-12-27: other property given up in a like-kind exchange
  (Form 8824 lines 12-14, with its FMV netted on lines 15 and 18 and line 14 reported as a sale) and the sale of an
  asset used partly for personal purposes, listed property included (Pub. 544: price, expense and basis split by
  business use, the business part to Form 4797, a personal gain to Schedule D, a personal loss not deductible).
  Part 7 done 2026-12-27: a section 197 intangible sold (section 1245 recapture of the allowable amortization; a loss
  while other intangibles from the same transaction are kept, and several sold together, are refused) and the year
  after a related-party exchange in which the property is disposed of within 2 years (the deferred gain reported as a
  sale; depreciated property refused). Part 8 done 2026-12-27: the straight-line comparison for section 1250 property
  with no stored Table A-8 column or with the mid-quarter convention, figured without the tables (Pub. 946 chapter 4:
  a full year is the basis over the recovery period; the first year and the year of disposition take the convention).
  Part 9 done 2026-12-27: passenger automobiles sold (the year-of-disposition amount reduced by the convention, then
  capped by the limit, Pub. 463; the depreciation before this year as stated) and listed property on ADS sold (it
  raised a KeyError after part 6: the half-year now applies and the prior depreciation is figured). Part 10 done
  2026-12-27: the deferred gain of depreciated property in the later related-party year takes the recapture a sale
  would have had (section 1245 and unrecaptured section 1250 gain), less what the exchange year reported. Part 11 done
  2026-12-27: multi-asset exchanges (Regulations section 1.1031(j)-1, stored from govinfo): since 2018 only real
  property is like kind, so the real property received is one exchange group and money and other property received
  are the residual group; each property received gets its basis (line 25 allocated by FMV; other property its FMV).
  Part 12 done 2026-12-27: qualified disaster losses for 2024-2026 (an event's qualified_disaster: $500 on line 11
  when its line 10 is more than the gains on line 4 of all events, line 15 the net qualified disaster loss with no
  10% of AGI reduction, on Schedule A line 16 or added to the standard deduction, and not added back for AMT); the
  guard now reports only a loss stated without a casualties list or the preceding-year election. Part 13 done
  2026-12-27: a casualty gain on depreciated property held more than 1 year goes through Form 4797 Part III (section
  1245 or 1250 recapture as ordinary income, unrecaptured section 1250 gain) and the rest to Form 4684 line 33. Part 14
  done 2026-12-27: property used as an employee is shown with its loss not deducted or netted (a gain on it is
  refused). Parts 15-16 done 2026-12-27: Section C for a qualified investor under Revenue Procedure 2009-20 (lines
  40-51, 95% or 75%, recoveries; line 51 an income-producing loss on Section B line 28) and collectibles: a
  long-term personal-use collectible's line 4 gain goes to the 28% Rate Gain Worksheet line 3 when Form 4684 has a
  net gain. Part 17 done 2026-12-27: condemned business property in property_sales (condemnation: true, the net
  award as the price) is an involuntary conversion on Form 4797, and replacement_cost elects to postpone the gain
  (section 1033: the gain reported up to the unspent award, the replacement basis its cost less the postponed gain,
  section 1245 recapture limited to that gain plus the FMV of other replacement property; Pub. 544 Examples 1 and 2).
  Part 18 done 2026-12-27: a casualty property (Section A or B) with replacement_cost postpones its gain the same way
  (Pub. 547: only the gain up to the unspent reimbursement is on Form 4684 and Schedule D; the section 1245 limit as
  for condemnations), through one shared function (form4797.section_1033). Part 19 done 2026-12-27: replacement
  property bought from a related person (section 1033(i); Pubs. 544 and 547): nothing is postponed when the year's
  realized gain on all involuntary conversions with a gain (casualties, thefts and condemnations, losses not netted)
  is more than $100,000, unless the related person bought it from an unrelated person within the replacement period.
  Part 20 done 2026-12-27: the section 1250(d)(4) limit for a postponed gain on depreciated section 1250 property
  (the recapture limited to the greater of the gain recognized plus stock bought or the recapture less the cost of
  section 1250 property bought, recapture over the gain recognized recognized too, the section 1(h)(6) figure the
  same way with all depreciation, and the additional depreciation carried over), for condemnations and casualties.
  Part 21 done 2026-12-27: a casualty gain on property used as an employee is a column (c) gain like any other
  (only a loss is kept out of the netting). 13.15 is ticked; what it still refuses moves to 13.30.)
- [ ] 13.16 What 13.3 and 13.4 refuse by name: Schedule E Part I rentals held directly, real estate professionals,
  Form 8582 Part IX (a passive section 1231 amount alongside passive losses), commercial revitalization deductions,
  Form 6198 for amounts other than partnership box 1, Part III, and for S corporation shareholders, partnership
  distributions in excess of basis (worksheet line 11b), the QBI or self-employment loss of a K-1 whose losses are
  limited, more than one shareholder loan, open-account repayment gains (Form 4797), nondeductible expenses beyond
  stock and debt basis, the Regulations section 1.1367-1(g) election, and K-1 boxes other than partnership 1-10, 14A,
  18A-C, 19A and 20Z and S corporation 1-9, 16A-D and 17V
  (part 1 done 2026-12-27: a `rentals` list figures Schedule E Part I for rental real estate (types 1, 2, 4 and 8)
  and royalties (type 6) held directly, 2024-2026: lines 3-21 by property; each rental a passive activity on the
  same Form 8582 as the K-1s (Part IV with active participation, Part V without, prior unallowed losses in column
  (c)), line 22 the loss Form 8582 allows, lines 23a-26 to Schedule 1 line 5; royalties nonpassive and net investment
  income. Refused by name: types 3, 5 and 7, personal-use days (section 280A), a rental that is a QBI trade or
  business, and a loss not all at risk. Part 2 done 2026-12-27: land with less than 30% of its basis depreciable
  (type 5) and self-rentals (type 7) are recharacterized as Pub. 925 directs: net income after the prior unallowed
  loss is nonpassive and stays off Form 8582 (land is net investment income; a self-rental asks), a net loss stays
  passive. Part 3 done 2026-12-27: dwelling units (types 1, 2 and 8) with personal-use days: expenses divided by
  days (to the cent); not used as a home, a passive rental; used as a home and rented under 15 days, left off Schedule
  E; rented 15 days or more with net income, nonpassive net investment income. Part 4 done 2026-12-27: a real estate
  professional's rental with material participation is nonpassive (line 22 the whole loss, line 43, the loss in the
  Form 461 screen; net investment income asked). Part 5 done 2026-12-27: a rental that is a trade or business for
  the QBI deduction adds what is included in taxable income to QBI (line 21 income, or the loss Form 8582 allows).
  Part 6 done 2026-12-27: type 3 vacation and short-term rentals: an average stay of 7 days or less is not a rental
  activity (passive in Part V without the special allowance, or nonpassive with material participation); longer
  stays are rentals. Still open: a net loss on a unit used as a home (Pub. 527 Worksheet 5-1), a former passive
  activity's prior loss, a QBI rental's prior unallowed loss (QBI Loss Tracking Worksheet), short-term rentals with
  significant personal services or used as a home, Form 6198 and the rest of this item (all refused by name). Part 7
  done 2026-12-27: partnership distributions in excess of basis (worksheet line 11b) are a capital gain on Form 8949
  (box C or F by the interest's holding period); section 751 property and a partner who materially participates (the
  Form 8960 line 5c adjustment) are refused by name. The S corporation side (Form 7203 line 6) takes the whole gain
  as net investment income without the line 5c adjustment: open. Part 8 done 2026-12-27: the gain on repaying an
  S corporation open-account loan with reduced basis (Form 7203 line 34) is ordinary gain on Form 4797. Part 9 done
  2026-12-27: nondeductible expenses beyond stock basis reduce debt basis (Form 7203 line 28) and the rest does not
  carry forward; the Regulations section 1.1367-1(g) election is asked and, when made, refused by name. Part 10 done
  2026-12-27: more than one shareholder loan (Regulations section 1.1367-2): restoration first to loans repaid in the
  year, then by the reductions; lines 28 and 30 prorated by the loans' bases; a gain per loan; an open account over
  25,000 at year end carried forward as a formal note. Refused by name: a net increase too small for two or more
  repaid loans. Part 11 done 2026-12-27: Pub. 527 Worksheet 5-1 for a unit used as a home whose expenses exceed its
  rents (standard or itemizing as stated, flagged when the return's choice differs; carryovers in and out), and
  `direct_expenses` (expenses only for the rental, not divided by days). Casualty losses on the worksheet (lines 2c
  and 6a) and a worksheet carryover on a unit no longer used as a home are open (refused by name). Part 12 done
  2026-12-27: `irontax carryforward` carries each rental property into next year with its unallowed passive loss
  (prior_unallowed) and Worksheet 5-1 lines 7a and 7b; before, rentals were dropped from the rolled case. Part 13
  done 2026-12-27: a real estate professional's rental with a prior unallowed loss is a former passive activity
  (Instructions for Form 8582): the prior loss and the year's income up to it on Form 8582, the rest nonpassive.
  Part 14 done 2026-12-27: prior-year unallowed commercial revitalization deductions, which had no input, are now a
  guard (fed.ind.guard.crd) that reports them as not figured. Part 15 done 2026-12-27: an S corporation gain on
  distributions over stock basis with material participation is escalated for review when the return owes the NIIT
  (the Form 8960 line 5c adjustment is not figured). Part 16 done 2026-12-27: a short-term rental averaging 30 days
  or less with significant personal services is not a rental activity (Instructions for Form 8582, Exceptions 1b),
  like one averaging 7 days or less. Part 17 done 2026-12-27: a short-term rental used as a home is figured like any
  unit used as a home (not a passive activity whatever the average stay, Instructions for Form 8582, item 4 of the
  activities that are not passive), instead of being refused. Part 18 done 2026-12-27: Form 6198 for rentals and
  royalties held directly (Parts I, II and IV: line 21 less the prior at-risk loss, the simplified amount at risk,
  the deductible loss on Schedule E line 21 and the rest carried forward by `irontax carryforward`). Part 19 done
  2026-12-27: Form 6198 for S corporation shareholders (box 1 after the basis limit, the shareholder's lines 6, 7
  and 9, the loss carried forward). Part 20 done 2026-12-27: Form 6198 Part III (lines 15-19b, line 20 the larger
  of line 10b or line 19b) for rentals, partners and shareholders. K-1 amounts other than box 1 stay refused by name.
  Part 21 done 2026-12-28: partnership box 13 codes A-G, charitable contributions (Partner's Instructions for
  Schedule K-1 (Form 1065), 2024-2026): deductions on basis worksheet line 15j, limited by basis with the other losses
  (suspended per code and carried forward as prior_suspended contributions_a ... contributions_g), then to Pub. 526
  Worksheet 2 by AGI limit: A line 10, B and D line 7, C line 9, E line 8, F line 6, G (agricultural qualified
  conservation contributions) line 1 for a qualified farmer or rancher, else line 2. Not passive activity deductions.
  Refused by name: property (codes C-G) whose adjusted basis differs from the amount deducted (asked:
  property_basis_equals_amount), a basis limit that reduces contributions under more than one code, and Form 6198
  with them.
  Still open: the S corporation side (box 12 codes A-G) and the other K-1 boxes.
  Part 22 done 2026-12-28: S corporation box 12 codes A-G (Shareholder's Instructions for Schedule K-1 (Form
  1120-S), 2024-2026): Form 7203 line 42 in Part III (columns (a)-(e) per code, stock basis then debt basis, carried
  forward as prior_suspended contributions_a ... contributions_g), then Pub. 526 Worksheet 2 as for partnership box
  13. A property contribution adjusts stock basis by the property's adjusted basis, so codes C-G ask
  property_basis_equals_amount and refuse one that differs. Still open: the other K-1 boxes.
  Part 23 done 2026-12-28 (for the K-1 investment interest boxes): Form 4952, 2024-2026 (new rule fed.ind.form_4952):
  lines 1-8 from the stated lines (line 4a asked; lines 4b, 4e and 4g checked against their limits), line 8 on
  Schedule A line 9 (fed.ind.schedule_a 1.6.0) and line 7 carried forward; Schedule A line 9 as stated is refused
  alongside the Form 4952 lines. Still open: the K-1 boxes themselves (partnership box 13 code H, S corporation box 12
  code H) and the other K-1 boxes.
  Part 24 done 2026-12-28: investment interest from K-1s: partnership box 13 code H (basis worksheet line 15k) and S
  corporation box 12 code H (Form 7203 line 43), limited by basis with the other deductions (suspended as
  investment_interest), then Form 4952 line 1 (Instructions, code H: include on Form 4952 line 1); refused by name
  with amounts not at risk. Still open: the other K-1 boxes (partnership 11, 12, 13 codes I-ZZ, 15-17, 20 other than
  Z; S corporation 10, 11, 12 codes I-ZZ, 13-15, 16E-F, 17 other than V).
  Part 25 done 2026-12-28: partnership box 20 codes A and B and S corporation box 17 codes A and B (investment income
  and expenses) to Form 4952 lines 4a and 5, as the K-1 instructions say (fed.ind.form_4952 1.1.0 adds them to the
  stated lines, which leave them out; line 4a is still asked). They do not change basis. Still open: partnership
  11, 12, 13 codes I-ZZ, 15-17, 20 other than A, B and Z; S corporation 10, 11, 12 codes I-ZZ, 13-15, 16E-F, 17 other
  than A, B and V.
  Part 26 done 2026-12-28: foreign taxes paid or accrued, partnership box 21 (worksheet line 15d) and S corporation
  box 16 code F (Form 7203 line 46), reduce basis and are limited to it (suspended as foreign_taxes). The K-1
  instructions say not to use them for Form 1116 (Schedule K-3 gives the credit), so the return asks
  foreign_taxes_from_k3_given and refuses false by name; foreign taxes the basis limit reduces or that carry from an
  earlier year are refused by name. Still open: partnership 11, 12, 13 codes I-ZZ, 15-17, 20 other than A, B and Z;
  S corporation 10, 11, 12 codes I-ZZ, 13-15, 16E, 17 other than A, B and V; figuring Form 1116 from Schedule K-3.
  Part 27 done 2026-12-28: deductions allocable to royalty income, partnership box 13 code I (worksheet line 15l)
  and S corporation box 12 code I (Form 7203 line 45), limited by basis (suspended as royalty_deductions), then
  Schedule E line 19 against the box 7 / box 6 royalties, outside Form 8582 (K-1 instructions, code I), and out of
  net investment income with them. Also fixed: an S corporation Form 6198 with box 16 code F was not refused; it is
  now, with every Form 7203 deduction line. Still open: partnership 11, 12, 13 codes J-ZZ, 15-17, 20 other than A,
  B and Z; S corporation 10, 11, 12 codes J-ZZ, 13-15, 16E, 17 other than A, B and V; Form 1116 from Schedule K-3.
  Part 28 done 2026-12-28 (for box 11 code C): Form 6781 Part I, section 1256 contracts marked to market (2024-2026,
  from the stored forms and their instructions; new rule fed.ind.form_6781): line 1 gains and losses (and Schedule
  K-1 amounts), line 4 Form 1099-B adjustments, the box D carryback on line 6 as stated (checked against the line 5
  loss), line 8 (40%) to Schedule D line 4 and line 9 (60%) to line 11 (fed.ind.schedule_d 1.3.0). Part II
  (straddles), Part III and the mixed straddle elections stay on the stated Schedule D lines.
  Part 29 done 2026-12-28: section 1256 contracts from K-1s, partnership box 11 code C and S corporation box 10 code C
  (K-1 instructions: report on Form 6781): a gain increases basis (worksheet line 4k, Form 7203 line 3i), a loss is
  limited by basis with the other losses (line 15h, Form 7203 line 40; suspended as other_loss), and the net goes on
  Form 6781 line 1 (f6781_k1_line1). Not passive; refused by name with amounts not at risk. Still open: partnership
  11 (other than code C), 12, 13 codes J-ZZ, 15-17, 20 other than A, B and Z; S corporation 10 (other than code C),
  11, 12 codes J-ZZ, 13-15, 16E, 17 other than A, B and V; Form 1116 from Schedule K-3.
  Part 30 done 2026-12-28: partnership box 11 code E, cancellation of debt, on Schedule 1 line 8c (Partner's
  Instructions, code E; added to other_income) and in basis (worksheet line 4k). Nonpassive when the debt was not
  allocable to passive activities (Instructions for Form 8582): asked cod_debt_allocable_to_passive and
  cod_excluded_under_section_108; true is refused by name (passive COD income; Form 982). Still open: partnership 11
  (other than codes C and E), 12, 13 codes J-ZZ, 15-17, 20 other than A, B and Z; S corporation 10 (other than code
  C), 11, 12 codes J-ZZ, 13-15, 16E, 17 other than A, B and V; Form 1116 from Schedule K-3.
  Part 31 done 2026-12-28: S corporation box 10 codes E and F, the section 951A(a) inclusion (GILTI; net CFC tested
  income from 2026, when the corporation elected entity treatment) and the subpart F inclusion: Form 7203 line 3i,
  then Schedule 1 lines 8o and 8n (Shareholder's Instructions, codes E and F), added to any amounts figured from the
  case's cfcs. The CFC stock held through the corporation sets owns_cfc_or_pfic, so Form 8960 line 6 is raised, not
  assumed away. Still open: partnership 11 (other than codes C and E), 12, 13 codes J-ZZ, 15-17, 20 other than A, B
  and Z; S corporation 10 (other than codes C, E and F), 11, 12 codes J-ZZ, 13-15, 16E, 17 other than A, B and V;
  Form 1116 from Schedule K-3.
  Part 32 done 2026-12-28: partnership box 11 code K and S corporation box 10 code K, gambling gains and losses
  (box11k_gains/box11k_losses, box10k_gains/box10k_losses): when the entity was not in the trade or business of
  gambling (asked gambling_trade_or_business; true is refused by name, Schedule E line 28), the gains go to
  gambling_winnings (Schedule 1 line 8b) and the losses basis allows to gambling_losses (Schedule A, held to the
  winnings and from 2026 to 90%, 12.24). Gains raise basis (worksheet line 4k, Form 7203 line 3i); losses are limited
  with the box 11 or box 10 losses (worksheet line 15h, Form 7203 line 40). Gap closed: Form 6198 is now refused by
  name when the K-1 also has box 11 code E (part 30) or S corporation box 10 codes E and F (part 31), which the
  simplified amount at risk would leave out. Still open: partnership 11 (other than codes C, E and K), 12, 13 codes
  J-ZZ, 15-17, 20 other than A, B and Z; S corporation 10 (other than codes C, E, F and K), 11, 12 codes J-ZZ, 13-15,
  16E, 17 other than A, B and V; Form 1116 from Schedule K-3.
  Part 33 done 2026-12-28: partnership box 11 code B and S corporation box 10 code B, involuntary conversions due
  to casualty or theft, given as the statement's Form 4684 line 34 amounts (box11b_business_loss, column (b)(i);
  box11b_income_producing_loss, (b)(ii); box11b_gain, (c); S corporation box10b_*). The gain raises basis (worksheet
  line 4k, Form 7203 line 3i); the losses are limited by basis (line 15h, Form 7203 line 40; suspended as
  casualty_business_loss and casualty_income_loss). What basis allows joins the case's own Form 4684 Section B on
  line 34 (irontax.casualty, which now runs from K-1 amounts alone): lines 38a and 39 to Form 4797, 38b to Schedule
  A. A nonpassive, non-trading owner's line 34 business amounts come out of Form 8960 on line 5b. Refused by name:
  a passive owner (involuntary_conversion_passive), a column (c) gain from income-producing property
  (involuntary_conversion_gain_from_income_producing_property) and amounts not at risk. Still open: partnership 11
  (other than codes B, C, E and K), 12, 13 codes J-ZZ, 15-17, 20 other than A, B and Z; S corporation 10 (other than
  codes B, C, E, F and K), 11, 12 codes J-ZZ, 13-15, 16E, 17 other than A, B and V; Form 1116 from Schedule K-3.
  Part 34 done 2026-12-28: partnership box 11 code S and S corporation box 10 code S, non-portfolio capital gain
  (loss) (box11s_short_term/box11s_long_term, box10s_*): added to box 8 and box 9a (S corporation 7 and 8a), so on
  Schedule D lines 5 and 12 and limited by basis with them (irontax.schedule_k1.fold_code_s). Asked
  material_participation (a passive activity is refused by name) and trading_business; a non-trading owner's gain
  comes out of Form 8960 on line 5b. Refused by name: an amount of the opposite sign to box 8 or 9a, and a
  non-trading owner's loss (the line 5b adjustment with the capital loss limit). Still open: partnership 11 (other
  than codes B, C, E, K and S), 12, 13 codes J-ZZ, 15-17, 20 other than A, B and Z; S corporation 10 (other than
  codes B, C, E, F, K and S), 11, 12 codes J-ZZ, 13-15, 16E, 17 other than A, B and V; Form 1116 from Schedule K-3.
  Part 35 done 2026-12-28: partnership box 17 codes A-C and S corporation box 15 codes A-C, the AMT post-1986
  depreciation adjustment, adjusted gain or loss and depletion (other than oil and gas): Form 6251 lines 2l, 2k and
  2d (added to amt_other_adjustments). Refused by name, since they then go on line 2m or 2n (Instructions for Form
  6251, line 2l): a K-1 with a passive activity, losses basis limits or amounts not at risk; and code B on capital or
  section 1231 property (box17b_capital_or_section_1231; Form 6251 Part III). Still open: partnership 11 (other than
  codes B, C, E, K and S), 12, 13 codes J-ZZ, 15, 16, 17 codes D-F, 20 other than A, B and Z; S corporation 10 (other
  than codes B, C, E, F, K and S), 11, 12 codes J-ZZ, 13, 14, 15 codes D-F, 16E, 17 other than A, B and V; Form 1116
  from Schedule K-3.
  Part 36 done 2026-12-28: S corporation box 16 code E, repayment of loans from shareholders (box16e): the
  repayments are figured from the K-1's loans (Form 7203 line 19, with the reduced-basis gain already figured), so
  box16e is accepted and must equal their total; without the loans it is refused with that request. Still open:
  partnership 11 (other than codes B, C, E, K and S), 12, 13 codes J-ZZ, 15, 16, 17 codes D-F, 20 other than A, B
  and Z; S corporation 10 (other than codes B, C, E, F, K and S), 11, 12 codes J-ZZ, 13, 14, 15 codes D-F, 17 other
  than A, B and V; Form 1116 from Schedule K-3.
  Part 37 done 2026-12-28: partnership box 19 code C, a nonliquidating distribution of other property (box19c):
  worksheet line 8c reduces basis by the partnership's adjusted basis in the property, which is then the partner's
  basis in it. Asked liquidating_distribution (true is refused by name); property whose basis is more than the outside
  basis left after the cash and deemed distributions (section 732(c) allocation) is refused by name. Box 19 codes B
  and D-G stay refused by name with the other unsupported boxes.
  Part 38 done 2026-12-28: partnership box 19 code D (2025 and later), deemed distributions of money from a net
  decrease in the share of liabilities (box19d): worksheet line 9c is figured from item K1, so box19d is accepted when
  it equals line 9c and refused otherwise, asking for the liabilities (line 9b, individual liabilities the partnership
  assumed, is not supported); a 2024 K-1 has no code D. Box 19 codes B and E-G stay refused by name.
  Part 39 done 2026-12-28: partnership box 20 code N, business interest expense (box20n): information only, since it
  was already deducted on another line of the K-1 (Partner's Instructions, code N, 2024-2026); when basis limits the
  losses it is a separate loss class (section 704(d), Regulations section 1.163(j)-6(h)) and is refused by name.)
  Part 40 done 2026-12-29: partnership box 12, the section 179 deduction (box12, 2024-2025): worksheet line 15i with
  the other losses ("even if you can't deduct all of it"), Form 4562 Part I line 6 ("from Schedule K-1 (Form 1065)",
  fed.ind.form_4562 1.4.0) and Schedule E line 28 column (j) for a nonpassive activity; general_partner is asked with
  box 14 code A (Schedule SE takes it less the deduction). Refused by name: 2026 (no 2026 Instructions for Form
  4562 stored), a deduction basis limits or suspended earlier, a passive activity, amounts not at risk, alongside
  your own section 179 property or carryover, and a Form 4562 line 12 that does not allow it in full.
  Part 41 done 2026-12-29: S corporation box 11, the section 179 deduction (box11, 2024-2025): Form 7203 line 41
  (its own Part III class, suspended as section_179), then the same Form 4562 line 6 and Schedule E line 28 column
  (j) path and refusals as partnership box 12 (Shareholder's Instructions, box 11: "after applying the basis and
  at-risk limitations on losses").
  Part 42 done 2026-12-29: partnership box 14 codes B and C (box14b, box14c) as information: code B on Schedule E
  line 42 (the return must state farmer_or_fisherman_2210f, the Form 2210-F two-thirds test), and both only for the
  Schedule SE optional methods (asked: se_optional_method; true is refused by name).
  Part 43 done 2026-12-29: partnership box 15 credits on the Form 3800 Part III lines the Partner's Instructions
  name ("you can report this credit directly in Form 3800, Part III"), 2024-2026: codes C and D (line 4d), I (4c;
  2026: 4z), J (4b) and N (4f) are specified credits (gbc_specified_current); A (1u), B (1cc) and K (1e) are not
  (gbc_current_nonpassive); M is line 4i when you and the partnership are eligible small businesses (asked:
  research_credit_eligible_small_business) and 1c otherwise; code O, backup withholding, joins Form 1040 line 25c.
  Asked: credits_from_passive_activity; true needs Form 8582-CR and is refused by name. Codes E-H, L and P-ZZ stay
  refused by name with the other unsupported boxes.
  Part 44 done 2026-12-29: the other credit codes whose Form 3800 Part III line the K-1 instructions name in all of
  2024-2026 (V 1b, W 1gg, X 1q, Y 1g, Z 1h, AA 1t, AB 1f, AD 1i, AE 1j, AF 1dd, AG 1ee, AH 1k, AI 1m, AJ 4g, AK 1bb,
  AL 1n, AM 1p, AO 1s, AV 1w, AW 1x, AY 1y, AZ 1aa, BA 4h, BB 4j; line 4 is a specified credit), for partnership box
  15 and S corporation box 13 (the same letters and lines: box 13 codes A-D, I-K, M-O and these, with the same
  questions). Still refused by name: codes E-H, L, P-U, AC, AN, AP-AU, AX, BC and ZZ.
  Part 45 done 2026-12-29: code L, the empowerment zone employment credit (partnership box 15 and S corporation box
  13): Form 8844 line 3 (ez_passthrough), as both K-1 instructions say, 2024-2026; with the same passive-credit
  question. Still refused by name: codes E-H, P-U, AC, AN, AP-AU, AX, BC and ZZ.
  Part 46 done 2026-12-29: partnership box 20 codes V (unrelated business taxable income, "for a partner that's a
  tax-exempt organization") and AY (Form 8990 Schedule A for foreign partners) as information for other partners;
  codes AE and AF (go on Form 8990 "if you're required to file Form 8990") and AG (gross receipts for its section
  448(c) test) as information when form_8990_required is false, refused by name when it is true. 2024-2026.
  Part 47 done 2026-12-29: S corporation box 17 codes AA, AB and AC (the same Form 8990 information as partnership
  codes AE-AG, with the same question) and AN (farming and fishing income: "as an item of information, on Schedule E
  (Form 1040), Part V, line 42. Don't report this income elsewhere", so the return states the Form 2210-F test, as
  for partnership box 14 code B). 2024-2026.
  Part 48 done 2026-12-29: partnership box 20 code AN (the farming or fishing business's income and deductions, "See
  section 1301": information for farm income averaging; asked farm_income_averaging, true refused by name since
  Schedule J is not figured) and code AO (information a partner that is a PTP needs for the section 7704(c)(2)
  test). 2024-2026.
  Part 49 done 2026-12-29: partnership box 20 code AQ, conservation reserve program payments. A partner who received
  social security retirement or disability benefits (asked: social_security_benefits_received) enters them on
  Schedule SE line 1b ("listed on Schedule K-1 (Form 1065), box 20, code AQ"), so they come off the K-1
  self-employment earnings; otherwise they are information. 2024-2026.
  Part 50 done 2026-12-29: partnership box 20 codes X (payment obligations: "a payment obligation with respect to the
  partnership's liabilities", whose share is item K), AA (section 704(c) items "included elsewhere in other income or
  deduction items on Schedule K-1") and AX (corporate alternative minimum tax, a corporate partner's adjusted
  financial statement income) as information on an individual's return. 2024-2026.
  Part 51 done 2026-12-29: partnership box 20 code AI, interest and additional tax on deferred compensation that fails
  section 409A, reported "on Schedule 2 (Form 1040), Part II, line 17h" (2026 draft: line 13h; the income is already
  in box 4a or 4b): added to other_taxes, on top of any stated amount. 2024-2026.
  Part 52 done 2026-12-29: partnership box 20 code AJ and S corporation box 17 code AJ, the statement of aggregate
  business income and deductions for the excess business loss limitation ("See section 461(l)"), as information: the
  Form 461 screen already counts every business loss the K-1s pass through and refuses by name above the threshold.
  Part 53 done 2026-12-29: partnership box 20 code S and S corporation box 17 code Q, capital construction fund
  nonqualified withdrawals ("taxed separately from your other gross income", with the tax and interest on Schedule 2
  line 17z; 2026 draft: line 13z): the tax and interest figured per Pub. 595 are stated on the K-1 as
  ccf_tax_and_interest and added to other_taxes; a withdrawal without it is refused by name. 2024-2026.
  Part 54 done 2026-12-29: partnership box 13 code AB and S corporation box 12 code AB, the penalty on early
  withdrawal of savings ("Report this amount on Schedule 1 (Form 1040), Part II, line 18"): a deduction limited by
  basis on worksheet line 15p (all other) or Form 7203 line 45 (other deductions), suspended as
  early_withdrawal_penalty; what basis allows is added to other_adjustments. 2024-2026.
  Part 55 done 2026-12-29: partnership box 13 code AE, deductions allocable to portfolio income, which "were formerly
  deductible by individuals under section 67 subject to the 2% AGI floor" (2026: "For taxpayers other than
  individuals, deduct..."): they reduce basis on worksheet line 15o, limited by it (suspended as
  portfolio_deductions), and are deducted nowhere. 2024-2026.
  Part 56 done 2026-12-29: partnership box 13 code AC and S corporation box 12 code AC, interest expense allocated to
  debt-financed distributions, by the use of the proceeds (asked: debt_financed_distribution_use): investment use
  joins code H (worksheet line 15k / Form 7203 line 43, then Form 4952 line 1); personal use "is generally not
  deductible" and only reduces basis (line 15p / Form 7203 line 45, suspended as personal_interest); business use
  (Schedule E line 28 with the material participation and Form 8582 rules) is refused by name. 2024-2026.
  Part 57 done 2026-12-29: partnership box 13 code AD, interest on a working interest in oil or gas: without material
  participation it "is investment interest expense and should be reported on Form 4952", so it joins code H (line 15k,
  Form 4952 line 1); with material participation (Schedule E line 28, column (i)) it is refused by name. 2024-2026.
  Part 58 done 2026-12-29: partnership box 11 code R, specially allocated ordinary gain ("Report this amount on Form
  4797, Part II, line 10"; 2026 draft: line 11): added to f4797_ordinary and to basis (worksheet line 4k); with
  material participation outside a trading business it comes out of net investment income on Form 8960 line 5b. A
  passive gain (Form 8582) and a loss (limited by basis) are refused by name. 2024-2026.
  Part 59 done 2026-12-29: partnership box 11 code Q, gain or loss on Fannie Mae or Freddie Mac qualified preferred
  stock ("If the partner isn't a financial institution, report the gain or loss on Schedule D (Form 1040), line 5 or
  12"): box11q_short_term and box11q_long_term are added to boxes 8 and 9a (asked: financial_institution; true, Form
  4797 under Rev. Proc. 2008-64, and an amount of the opposite sign to the box are refused by name). 2024-2026.
  Part 60 done 2026-12-29: partnership box 11 code L, "Any income, gain, or loss to the partnership from a
  distribution under section 751(b)" ("Report this amount on Form 4797, Part II, line 10"; 2026 draft: line 11),
  treated as code R: f4797_ordinary, basis line 4k, out of net investment income with material participation outside
  a trading business; a passive gain and a loss are refused by name. 2024-2026.
  Part 61 done 2026-12-29: S corporation box 10 code G, the section 951(a)(1)(B) inclusion ("Report this amount on
  your Form 1040"): with code F on Schedule 1 line 8n, which takes a shareholder's "subpart F income and its amount
  determined under section 956" (new records i1040gi-2024/2025/2026-8n), and on Form 7203 line 3i. 2024-2026.
  Part 62 done 2026-12-29: partnership box 13 code L and S corporation box 12 code L, deductions allocable to
  portfolio income (other): "Generally, you should report these amounts on Schedule A (Form 1040), line 16" (S
  corporation 2026 draft: line 17), outside Form 8582. They are limited by basis (worksheet line 15o, Form 7203 line
  45; suspended as portfolio_other), and what basis allows is added to other_itemized_deductions. The 2026
  partnership draft says the code "doesn't apply to Form 1040 filers", so a 2026 partnership amount is refused by
  name.
  Part 63 done 2026-12-29: Form 7206, the self-employed health insurance deduction on Schedule 1 line 17 (rule
  fed.ind.form_7206, 2024-2026; the first step towards box 13 code M). One plan and business: line 3 is the premiums
  (f7206_premiums) plus qualified long-term care (f7206_ltc_premiums, stated after the age limits). Line 7 is the
  deductible part of self-employment tax times line 4 over line 5. Line 9 is stated, and line 11 is the S corporation
  Medicare wages for a more-than-2% shareholder (f7206_s_corporation). Line 14 joins the Schedule 1 adjustments:
  AGI, the social security, IRA and Form 8582 modified AGI worksheets that subtract other_adjustments. It also
  reduces qualified business income ("self-employment health insurance deduction", instructions for Form 8995).
  Refused by name: marketplace coverage (Form 1095-A, Pub. 974), Form 2555 (line 12), a line 5 under line 4, and a
  line 9 over Schedule 1 line 16. New sources irs-f7206 and irs-i7206 2024-2026. Box 13 code M itself (the partnership's
  premiums as guaranteed payments) is still refused with the other unsupported boxes.
  Done 2026-12-31: Form 7206 line 12 with Form 2555, which was refused: f7206_line12, the part of Form 2555 line
  45 attributable to the business, comes off line 10 or 11 (fed.ind.form_7206 1.3.0); it must be from 0 up to line 45.
  Part 64 done 2026-12-29: partnership box 13 code M, amounts paid for medical insurance ("On Schedule 1 (Form 1040),
  line 17, you may be allowed to deduct such amounts"): added to f7206_premiums (Form 7206 line 1), with no basis
  effect. What line 14 leaves of line 3 is a medical expense on Schedule A line 1 ("If you do itemize deductions,
  enter on Schedule A (Form 1040), line 1, any amounts not deducted on Schedule 1 (Form 1040), line 17"; federal and
  California). fed.ind.form_7206 1.1.0. 2024-2026.
  Part 65 done 2026-12-29: partnership box 13 code N, educational assistance benefits ("deduct your educational
  assistance benefits on a separate line of Schedule E (Form 1040), line 28, up to the $5,250 limitation"), 2024-2026.
  It reduces basis on worksheet line 15p (all other), and what basis allows is deducted from Schedule E nonpassive
  income up to the limit (fed.ind.schedule_e_partnerships 1.14.0). From a passive activity it is refused by name; the
  excess "you may be able to use ... on Form 8863" with the case's students.
  Part 66 done 2026-12-30: partnership box 15 code H and S corporation box 13 code H, the undistributed capital gains
  credit ("taxes paid on undistributed capital gains by a RIC or REIT. Report these taxes on Schedule 3 (Form 1040),
  ... line 13a", 2024-2026): added to other_refundable_credits (Schedule 3 line 15, Form 1040 line 31), with no
  passive activity question. Still refused by name in box 15 (S corporation box 13): codes E-G, P-U, AC, AN,
  AP-AU, AX, BC and ZZ.
  Part 67 done 2026-12-30: codes P-U, unused investment credits allocated from cooperatives (2024-2026, both K-1s):
  each goes on the Form 3468 line its Part adds into the total for Form 3800 Part III (Form 3468 2024-2026 stored and
  quoted as f3468-YYYY): P line 1a, Q 1d, R 1o, S 1v (other credits), T 4a and U 4k (specified credits), with the
  same Form 8582-CR refusal for a passive activity. Still refused by name: codes E-G, AC, AN, AP-AU, AX, BC and ZZ.
  Part 68 done 2026-12-30: code AC, the biodiesel, renewable diesel or sustainable aviation fuels credit (2025-2026,
  both K-1s): Form 8864 line 10, then line 11 to Form 3800 Part III line 1l, or 1ff for the SAF credit (Form 8864 and
  its instructions, Rev. December 2025, stored and quoted). With a small agri-biodiesel producer credit statement (the
  15-million-gallon limitation) and for 2024 (no Form 8864 revision for 2024 is stored: the Rev. January 2023
  instructions name only the 2022 Form 3800 line) it is refused by name. A K-1 with code AC must say
  small_agri_biodiesel_statement. Still refused by name: codes E-G, AN, AP-AU, AX, BC, ZZ and AC for 2024.
  Part 69 done 2026-12-30: Form 8582-CR for passive activity credits on line 4 (all other passive activity credits;
  new rule fed.ind.form_8582cr, 2024-2026; Form 8582-CR Rev. December 2024 and its 2024-2026 instructions stored and
  quoted). K-1 credits with credits_from_passive_activity go to line 4a by their Form 3800 line (other or specified)
  instead of being refused; prior-year unallowed credits are line 4b (rolled forward by `irontax carryforward`). Line
  6, the tax attributable to net passive income, is the tax on taxable income less the tax on it without Form 8582
  line 3 (Tax Table or Tax Computation Worksheet; rule fed.ind.regular_tax 1.11.0), zero with a net passive loss;
  line 37 is the smaller of lines 5 and 6, added to Form 3800 line 3 or 33. Refused by name: passive low-income
  housing credits (codes A-D, Parts III-IV), the empowerment zone credit (code L), credits with active participation
  (line 1, Part II), both kinds of credit together (Worksheets 5-9), stated passive credits allowed alongside, an
  entire disposition with an overall loss, line 6 with the QDCG or Schedule D worksheets, and Form 1041 K-1 passive
  credits.
  Part 70 done 2026-12-30: Form 8582-CR with both specified and other line 4 credits: Worksheet 8 shares the unallowed
  credit (line 5 less line 37) by each kind's ratio of line 5, and Worksheet 9 allows the rest (fed.ind.form_8582cr
  1.1.0), instead of a refusal.
  Part 71 done 2026-12-30: Form 8582-CR line 6 with the Qualified Dividends and Capital Gain Tax Worksheet ("use ...
  other appropriate method you used to figure your tax"): line D runs the worksheet on taxable income without net
  passive income (steps crqd_*, fed.ind.regular_tax 1.12.0); a hand-worked test gives 9,805 - 5,210 = 4,595. Line 6
  with the Schedule D Tax Worksheet, Form 8615 or the Foreign Earned Income Tax Worksheet stays refused by name.
  Part 72 done 2026-12-30: Form 8582-CR Part II, the special allowance for rental real estate credits with active
  participation (fed.ind.form_8582cr 1.2.0): K-1 credits with active_participation and
  passive_credits_from_rental_real_estate go to line 1a (prior-year line 1b); lines 8-16 with $150,000/$75,000 and
  $25,000/$12,500 (married filing separately living apart; living together gets no allowance), line 10 the Form 8582
  modified AGI, line 13 Form 8582 line 9, and line 15 the tax attributable to line 14 by the return's method (rule
  fed.ind.regular_tax 1.13.0). Worksheet 5 shares line 16 among the line 1 credits and Worksheet 8 the unallowed
  credit over line 4 and the rest of line 1; carryforwards by line and kind. Hand-worked tests (line 15 2,400; 2,640).
  Refused by name: a GILTI inclusion with line 1 credits (line 10's modified AGI leaves it out), and Parts III-IV.
  Part 73 done 2026-12-30: Form 8582-CR Part IV, low-income housing credits for property placed in service (and a
  pass-through interest acquired) after 1989 (fed.ind.form_8582cr 1.3.0): passive K-1 codes A-D go to line 3a when
  low_income_housing_before_1990 is false; lines 31-36 (no active participation or modified AGI test), line 35 by the
  line A-J worksheet with Form 8582 line 9 and the return's tax method (fed.ind.regular_tax 1.14.0); Worksheet 7 and
  Worksheet 8 by kind, carryforward to line 3b. Hand-worked tests (line 36 3,000; Part IV after Part II 0). Refused
  by name: Part III (line 2, pre-1990 housing and rehabilitation credits) and Part IV for 2024, whose instructions
  figure line 35 from Form 8582 lines 10 and 14.
  Part 74 done 2026-12-30: passive credits on Schedule K-1 (Form 1041) go through Form 8582-CR instead of being
  refused (irontax.schedule_k1_1041): code C to line 3a (Part IV; low_income_housing_before_1990 true stays refused as
  Part III), the other mapped codes to line 1a with active participation in rental real estate
  (passive_credits_from_rental_real_estate) or line 4a. Hand-worked tests (no passive income: 0 allowed; 20,000 of
  passive box 6 income: 3,980 of 5,000).
  Part 75 done 2026-12-30: Form 8582-CR lines 6, 15 and 35 with the Schedule D Tax Worksheet (fed.ind.regular_tax
  1.15.0): the worksheet's lines 14-47 run again on taxable income less net passive income, less line 14 and less
  line 35's line E (steps crsd_, cr15sd_, cr35sd_), each against the Tax Table or rate schedule tax on that amount;
  only Form 8615 and the Foreign Earned Income Tax Worksheet stay refused by name. Hand-worked tests (a collectibles
  gain: line 6 9,495 - 5,315 = 4,180; line 15 4,715 - 2,315 = 2,400).
  Part 76 done 2026-12-30: partnership box 15 and S corporation box 13 codes F (other rental real estate credits) and G
  (other rental credits): "The partnership will identify the type of credit", so the K-1 states the Form 3800 Part
  III line (rental_credit_f_form_3800_line, rental_credit_g_form_3800_line): 1a-1zz other credits, 4a-4z specified
  credits ("4 Specified credits"). Passive: code F goes to Form 8582-CR line 1a with active participation, else 4a;
  code G to line 4a. A credit not on Form 3800 Part III stays refused by name. Still refused by name: codes E, AN,
  AP-AU, AX, BC and ZZ.
  Part 77 done 2026-12-30: partnership box 15 and S corporation box 13 codes AP-AU, bond credits, on Form 8912 (Rev.
  December 2024, stored with its instructions; new rule fed.ind.form_8912): line 2 from the K-1s, line 3 the
  carryforward of qualified tax credit bond and build America bond credits, line 11 the regular tax and AMT less every
  other nonrefundable credit, line 12 the smallest of line 4, line 11 and, for a CREB (code AP), line 11 times the
  interest's share of taxable income (creb_taxable_income, asked; up to three interests). The credit goes to
  Schedule 3 line 6k; the unused qualified tax credit bond or BAB credit carries forward through irontax
  carryforward. The entity already reports the credit as interest income, so nothing is added to income; bond credits
  are not Form 8582-CR credits. Refused by name: the unused CREB or QZAB credit (deductible, by trial and error) and
  K-1 bond credits together with a stated Schedule 3 line 6k credit. Hand-worked tests (code AQ 1,000 against line 11
  13,675; code AU 1,000 against 126, 874 carried forward; a CREB limit of 13,675 x 1,000 / 85,250 = 160.41). Still
  refused by name: codes E, AN, AX, BC and ZZ.
  Part 78 done 2026-12-30: partnership box 15 and S corporation box 13 code BC, eligible credits from transferors
  under section 6418: "Report this amount on Form 3800", on the Part III line of the credit the statement identifies
  (transferred_credit_bc_form_3800_line: 1a-1zz other credits, 4a-4z specified credits). The partner applies sections
  38 and 469 (Instructions for Form 3800), so whether the credit is a passive activity credit is asked
  (transferred_credit_bc_passive); a passive one goes to Form 8582-CR line 4a. Tests in tests/test_k1_code_bc.py.
  Still refused by name: codes E (qualified rehabilitation expenditures, Form 3468), AN (reserved), AX (carbon oxide
  sequestration credit recapture, Form 8933 Part III) and ZZ (other information).
  Part 79 done 2026-12-30: Form 8582-CR line 2 and Part III (2024-2026): rehabilitation credits from rental real
  estate and low-income housing credits for property placed in service (or an interest acquired) before 1990, other
  and specified (f8582cr_line2a_*, 2b_* carried from f8582cr_unallowed_*_line2). Line 19 (line 7 less 16), line 20,
  lines 21-26 ($250,000, $125,000 married filing separately living apart; 50%, no more than $25,000 or $12,500; less
  Form 8582 line 9), line 27 by the instructions' worksheet with the method used for the return (Tax Table, Tax
  Computation Worksheet, Qualified Dividends and Capital Gain Tax Worksheet or Schedule D Tax Worksheet, as line 15),
  line 30; Part IV now starts from line 19 less line 30, and line 35 subtracts lines 16 and 30. No Part III for married
  filing separately living together. Pre-1990 low-income housing credits from partnership, S corporation and
  estate or trust K-1s go to line 2a instead of being refused. Tests in tests/test_form_8582cr_part3.py (hand-worked:
  4,000 credit, taxable income 44,250 -> 3,000 allowed; modified AGI 210,000 -> 4,800 of 6,000; 260,000 -> none).
  Part 80 done 2026-12-30: partnership box 15 code E and box 20 code D (S corporation box 13 code E and box 17 code
  C), qualified rehabilitation expenditures: combined on Form 3468 Part VII line 1g, line 1j is 4% of them ("the 4%
  credit ... allowed ratably over a 5-year period", stored Instructions for Form 3468 2024 and 2025, records
  i3468-2024 and i3468-2025), asked whether this year is in the 5-year period (rehabilitation_credit_period), a
  specified credit (Form 3800 Part III line 4k). From a passive activity code E goes to Form 8582-CR line 2a (Part
  III) and code D to line 4a. Refused by name: the 2024 transition rule (lines 1h and 1i). Tests in
  tests/test_k1_code_e.py. Still refused by name in 13.16: codes AN (reserved), AX and ZZ.
  Part 81 done 2026-12-30: partnership box 11 code J and S corporation box 10 code J, recoveries of tax benefit items:
  "Report this amount on Schedule 1 (Form 1040), line 8z, to the extent it reduced your tax in the prior tax year"
  (Partner's and Shareholder's Instructions). box11j_taxable (box10j_taxable), the part that reduced last year's tax,
  is required and goes to other_income; all of code J raises basis (worksheet line 4k, Form 7203 line 3i). A recovery
  of a passive activity deduction (tax_benefit_recovery_passive) is refused by name (Form 8582). Tests in
  tests/test_schedule_k1.py and tests/test_schedule_k1s.py.
  Part 82 done 2026-12-30: partnership box 13 code R, pensions and IRAs paid on your behalf: payments to your
  traditional IRA (box13r_ira) follow "the instructions for Schedule 1 (Form 1040), line 20" and join
  ira_contributions_you (IRA Deduction Worksheet line 11a, with its limits). Payments to a qualified plan, SEP or
  SIMPLE IRA (box13r_plan, Schedule 1 line 16) are refused by name: the limit comes from box 14 code A earnings, which
  the self-employed plan worksheet does not take. Test in tests/test_schedule_k1.py (AGI 63,000).
  Part 83 done 2026-12-30: the Schedule SE optional methods with partnership K-1s (fed.ind.se_tax 1.7.0,
  fed.ind.earned_income 1.5.0). With se_optional_method, box 14 code B is added to gross farm income and code C to
  gross nonfarm income (the partner's share of gross income), and box 14 code A of a farm partnership (asked:
  farm_partnership) is a net farm profit (Schedule SE line 1a; k1_se_farm_earnings), the rest net nonfarm profits
  (line 2), as the Instructions for Schedule SE define them; the method limits, lines 15 and 17 and the Schedule 8812
  Earned Income Worksheet line 2c follow. Hand-worked tests in tests/test_schedule_se_optional.py (nonfarm: line 17
  6,000, SE tax 918, AGI 1,541; farm partnership: line 15 6,000, AGI 2,541; a farm partnership profit of 8,000 makes
  the farm method unavailable). Two Schedules SE with an optional method stay refused.
  Part 84 done 2026-12-30: the optional methods with two Schedules SE (fed.ind.se_tax 1.8.0, fed.ind.earned_income
  1.6.0): each spouse may elect them on the spouse's own Schedule SE (spouse_se_farm_optional_method,
  spouse_se_nonfarm_optional_method, with the spouse's own gross income, regular self-employment and prior uses), under
  the same limits; the spouse's lines 15-17, 4b and 4c feed line 6, and EIC Worksheet B adds the spouse's line 4b.
  Hand-worked tests in tests/test_schedule_se_two.py (the spouse's line 17 4,000, SE tax 2,024.96, AGI 9,987.52; an
  ineligible spouse election refused by name). Refused by name: two Schedules SE with an optional method and
  partnership box 14 earnings, and the Schedule 8812 line 2d with two Schedules SE and the farm method.
  Part 85 done 2026-12-30: box 11 code K (S corporation box 10 code K) from a partnership or corporation in the trade
  or business of gambling (fed.ind.schedule_e_partnerships 1.16.0): the winnings go in Schedule E line 28 column (k)
  and the losses basis allows, to the extent of the winnings (2026: "allowable" losses, 90%), in column (i), as the
  Partner's Instructions for code K say (k1_gambling_business_winnings, k1_gambling_business_losses). Hand-worked
  tests in tests/test_schedule_k1.py (2025: 5,000 of winnings with 3,000 or 7,000 of losses, AGI 102,000 or
  100,000; 2026: 102,300 or 100,000). A passive gambling business is refused by name.
  Part 86 done 2026-12-31: box 15 code AX, carbon oxide sequestration credit recapture ("Report this amount on Form
  8933, Part III", line 7 for 2024 and line 10 from 2025; Form 8933 sends it to Form 4255 line 2a column (h)). The
  part that recaptures credit applied against tax (column (j)) is Schedule 2 line 1y "NEPE8933" (f4255_8933_recapture,
  also stated), added in the new rule fed.ind.schedule_2_line_1z to line 1z, which Form 1040 line 18, Forms 3800,
  6251, 8801, 8912 and 1116 line 20 now read; Form 1062 still refuses any line 1z amount. The part that reduces a
  credit carryover (column (i), box15ax_carryover) is asked and refused by name when not 0. Sources stored: the
  Instructions for Forms 8933 and 4255 for 2024-2026. Hand-worked test in tests/test_schedule_k1.py (total tax up
  900). Still refused by name in 13.16: codes AN (reserved) and ZZ.
  Part 87 done 2026-12-31: Schedule SE line 1b (CRP payments) and line 5a (church employee income) with two Schedules
  SE, which were refused by name: each spouse's own amounts on that spouse's Schedule SE (se_crp_payments and
  church_employee_income for the taxpayer, spouse_se_crp_payments and spouse_church_employee_income for the spouse;
  fed.ind.se_tax 1.9.0). Hand-worked tests in tests/test_schedule_se_two.py (6,358.30 and 9,890.69).
  Part 88 done 2026-12-31: Form 461, the excess business loss limitation (section 461(l)), which the Form 461 screen
  refused by name above the threshold (new rule fed.ind.form_461, 2024-2026; sources: the Instructions for Form 461
  for 2024-2026). Lines 2-6 come from Schedule 1 lines 3-6 and Form 1040 line 7 after the at-risk and passive limits;
  line 8 and the amounts not from a trade or business (lines 10-11) are asked only when the screen fails; a capital
  loss on line 3 is added back on line 11, and a capital gain beyond business capital gain net income goes on line 10.
  The excess goes on Schedule 1 line 8p (after Form 8582, whose modified AGI does not see it), into the NOL carried to
  next year (the Form 172 NOL Carryover with an Excess Business Loss Worksheet), and its qualified-business part
  (f461_qbi_disallowed) out of qualified business income (Instructions for Form 8995). California refuses it by name
  (Schedule CA line 8p and form FTB 3461), and a guard says the ATNOL carryover leaves it out. Hand-worked tests in
  tests/test_form_461.py (the 2026 instructions' example, 94,000; 74,000 with an investment gain; 87,000 with a
  capital loss; 137,000 with a line 8 loss).
  Part 89 done 2027-01-01: a prior unallowed loss on a rental that is a trade or business for the QBI deduction, which
  was refused by name. The QBI Loss Tracking Worksheet (Instructions for Form 8995) is given by year
  (prior_unallowed_qbi: year, amount, qbi; pre-2018 losses non-QBI). The prior loss allowed is used first, oldest
  first (Regulations section 1.199A-3(b)(1)(iv)(A), stored as cfr-26-1.199a-3-2024, record reg-1.199a-3). Its QBI
  part, by each year's percentage, is a loss from a separate trade or business added to Form 8995 line 3
  (qbi_loss_carryforward). The rental's own QBI is this year's income or allowed loss, and the rows still suspended,
  with this year's unallowed loss, roll forward. A short-term rental with material participation and a prior loss (a
  former passive activity) is refused by name. Hand-worked tests in tests/test_rental_qbi_loss_tracking.py (QBI
  deduction 520; 840 with 2,000 of the 2023 loss left, 1,600 of it QBI).
  Part 90 done 2027-01-01: a prior unallowed loss on a dwelling unit used as a home, which was refused by name. The
  unit is not a passive activity this year (Instructions for Form 8582, item 4), so it is a former passive activity:
  the prior loss and the year's net income up to it go on Form 8582, in Part IV or V by active_participation, and the
  rest of the income is nonpassive. Hand-worked tests in tests/test_rental_home_former_passive.py (AGI 58,600; 60,000
  with 1,400 carried). A Worksheet 5-1 carryover on a unit not used as a home this year stays refused by name: Pub. 527
  says the limit still applies but not how.
  Part 91 done 2027-01-01: a short-term rental (not a rental activity, a trade or business) in which you now
  materially participate, with a prior unallowed loss, which Part 89 refused by name: a former passive activity too.
  The prior loss and the income up to it go on Form 8582 line 2, and the rest is nonpassive. Its QBI part follows the
  QBI Loss Tracking Worksheet. Hand-worked tests in tests/test_short_term_rental_former_passive.py (AGI 74,000 and QBI
  deduction 800; AGI 70,000 and 600 with 2,000 of 2022's loss carried).
  Part 92 done 2027-01-01: QBI from a partnership or S corporation K-1 whose passive loss Form 8582 limits, or that
  has prior passive losses (Regulations section 1.199A-3(b)(1)(iv)). The year's QBI loss counts in proportion to the
  part of the loss allowed. The prior losses allowed (oldest first, prior_passive_qbi rows) go on Form 8995 line 3, and
  the rows still suspended carry forward. Figured when each of the K-1's passive activities has a loss and its QBI is a
  loss no larger than those losses, or when there is no loss this year; other mixes stay refused by name, as does QBI
  from a K-1 that basis or the at-risk rules limit. Hand-worked tests in tests/test_k1_passive_qbi.py.
  Part 93 done 2027-01-01: QBI from a partnership or S corporation K-1 whose losses basis limits (the partner's
  basis worksheet, Form 7203), or with losses suspended by basis (Regulations section 1.199A-3(b)(1)(iv)). The losses
  allowed come first from the suspended ones, oldest first by prior_suspended_qbi rows, whose QBI part goes on Form
  8995 line 3; the rest of the year's QBI loss counts in proportion, and the rows still suspended carry forward.
  Figured when the losses are box 1, box 10 and the section 179 deduction on a nonpassive K-1; a passive K-1 that basis
  limits, other loss classes, and the at-risk limit stay refused by name. Hand-worked tests in
  tests/test_k1_basis_qbi.py (QBI deductions 3,000, 600 and 3,600).
  Part 94 done 2027-01-01: QBI from a K-1 whose box 1 loss the at-risk rules limit (Form 6198), or with an at-risk
  carryover: the losses allowed come first from the carryover, oldest first by prior_at_risk_qbi rows (Form 8995 line
  3); the rest of the year's QBI loss counts in proportion, and the rows still disallowed carry forward. A K-1 that
  the at-risk rules and also basis or the passive activity rules limit stays refused by name. Hand-worked tests in
  tests/test_k1_at_risk_qbi.py (QBI deductions 2,000 and 400).
  Part 95 done 2027-01-01: QBI from a passive K-1 whose box 1 loss basis or the at-risk rules limit first
  (Regulations section 1.199A-3(b)(1)(iv)(A): a loss counts in the year all of sections 465, 469, 704(d) and
  1366(d) allow it). The loss they allow goes on to Form 8582; this year's part is QBI in proportion to what Form
  8582 allows, and the earlier losses they free keep their QBI Loss Tracking Worksheet year, used before this year's
  loss (Form 8995 line 3 when allowed). Hand-worked tests in tests/test_k1_passive_limited_qbi.py (QBI deductions
  3,360, 3,850 and 3,360). Still refused by name: basis and the at-risk rules together, a passive K-1 whose basis
  limit reaches losses other than box 1, and freed losses netted with box 1 income.
  Part 96 done 2027-01-01: QBI from a K-1 whose box 1 loss both basis and the at-risk rules limit: Form 6198 takes
  the loss basis allows (section 704(d) first), each limit uses its carried losses oldest first, and the earlier
  losses basis frees keep their year among the at-risk carryover's; a passive K-1 goes on to Form 8582 as in part 95.
  Hand-worked tests in tests/test_k1_basis_at_risk_qbi.py (QBI deductions 3,040 and 3,520). Still refused by name:
  basis and the at-risk rules with box 1 income or with losses other than box 1.
  Part 97 done 2027-01-01: a passive K-1 whose box 1 income absorbs the earlier losses basis or the at-risk rules
  free: the activity nets to zero or more, so Form 8582 has no loss and the freed losses' QBI part is on Form 8995
  line 3 (hand-worked test in tests/test_k1_passive_limited_qbi.py, QBI deduction 4,300).
  Part 98 done 2027-01-01: box 1 income smaller than the losses freed: the income absorbs the oldest freed losses
  (their QBI on Form 8995 line 3) and the rest is the activity's Form 8582 loss, used before this year's losses with
  its year (hand-worked test in tests/test_k1_passive_limited_qbi.py, QBI deduction 3,660).
  Part 99 done 2027-01-01: basis and the at-risk rules together with box 1 income: Form 6198's loss includes the
  earlier losses basis frees, and the income absorbs the oldest of them and of the at-risk carryover (hand-worked
  test in tests/test_k1_basis_at_risk_qbi.py, QBI deduction 4,040). Still refused by name for QBI with basis and the
  at-risk rules: losses other than box 1.
- [ ] 13.17 What 13.5 refuses or guards: Form 1120 Schedule C lines 3-8, 10, 12-22 (debt-financed stock, public
  utility preferred stock, foreign dividends, subpart F and GILTI inclusions, the section 250 deduction), the
  charitable contribution limit of a corporation with an NOL carryover (section 170(d)(2)(B)), the section 382 and 384
  limits, consolidated returns, insurance companies, RICs, REITs and the tonnage tax, and distributions on more than
  one class of stock (preferred stock first, as in the Form 5452 example) (Part 1 done 2026-12-27: a distribution
  names its class; preferred distributions take current earnings and profits first and the rest is shared pro rata
  among the common ones, as in the Form 5452 XYZ Corporation example, a source-proven case. Current earnings and
  profits below the preferred distributions stay refused by name. Part 2 done 2026-12-27: Schedule C lines 4-8, 10,
  12, 14, 16b, 16c, 18 and 19, with the worksheet's lines 2, 5, 16 and 19 summing them. Part 3 done 2026-12-27:
  line 13 (section 245A), 16a (section 964(e)(4)), 17 (GILTI) and 22 (the section 250 deduction stated from Form
  8993, limited by the full worksheet, lines 6-15 and 20-30). Part 4 done 2026-12-27: line 3 for domestic
  debt-financed portfolio stock (section 246A: the rate times 100% minus the average indebtedness percentage, the
  reduction capped at the allocable interest), and the 80% NOL limit figured without the section 250 deduction.
  Line 3 for foreign corporations and line 21 stay guarded. Part 5 done 2026-12-27: the 10% charitable limit (and
  the 2026 1% floor) with an NOL carryover uses taxable income after the NOL deduction when the carryovers are used
  in full; an NOL carryover left over (sections 172(b)(2) and 170(d)(2)(B)) stays refused by name. Part 6 done
  2026-12-27: line 3 from a debt_financed_stock list, figured stock by stock (foreign corporations on the U.S.-source
  portion, section 245(a)(1)), with the per-stock statement in the work paper. Part 7 done 2026-12-27: line 21, the
  section 247 deduction (40% of the smaller of preferred dividends paid or taxable income without it; refused by name
  with an NOL carryover), and guard fed.corp.guard.other_dividends removed: every Schedule C line is computed. Part 8 done
  2026-12-30: the section 382 limitation in a post-change year (26 U.S.C. 382(a), (b)(1)-(2), (c)(1), (d)(1),
  (e)(1), stored as usc-26-382-2023): the value of the old loss corporation times the long-term tax-exempt rate (both
  stated), plus the unused limitation carried in, caps the pre-2018 and then the post-2017 NOLs used (with the 80%
  limit); zero when the business enterprise was not continued; the unused limitation is carried out
  (corp_s382_unused_limitation_out). Refused by name: the year that includes the change date (382(b)(3)), built-in
  gains or losses (382(h)), carryovers not all pre-change losses, and 382(c)(2). Guard fed.corp.guard.ownership_change
  became fed.corp.guard.section_384 (input corp_section_384_acquisition), still open.)
  Part 9 done 2026-12-30: section 384 (26 U.S.C. 384, stored as usc-26-384-2023; records irc-384-a to -e): after an
  acquisition of control or an A, C or D reorganization with a gain corporation, income attributable to recognized
  built-in gains (the year's gains up to the net unrealized built-in gain less earlier years', 384(c)(1)(C)) is not
  offset by preacquisition losses of the other corporation; those losses offset only the rest, with the 80% and
  section 382 limits still applying, and the unused losses carry forward (384(e)(1)). Computed when every NOL
  carryover is limited or none is (the gain corporation's own, or the 384(b) common-control exception). Refused by
  name: some carryovers limited (the 384(e)(2) ordering by loss year), and excess credits, net capital losses or
  recognized built-in losses (384(c)(3)(B), (d)). Guard fed.corp.guard.section_384 removed. Tests in
  tests/test_section_384.py. Still open from the heading: consolidated returns, insurance companies, RICs, REITs and
  the tonnage tax (fed.corp.guard.consolidated_return).
  Part 10 done 2026-12-30: section 382 in the year that includes the change date (section 382(b)(3);
  fed.corp.taxable_income 1.6.0), replacing its refusal. Taxable income is allocated ratably to each day: the part on or
  before the change date is not limited, and the limitation for the rest is prorated by the days after the change date
  over the days in the year (corp_section_382_days_after_change, corp_section_382_days_in_year). Pre-change losses
  offset the pre-change part first; the unused limitation carried out is the prorated limitation less what offset the
  rest. Hand-worked tests in tests/test_form_1120.py (150,000 of income, 146 of 365 days after: 90,000 unlimited, a
  14,000 limitation, 104,000 deducted). Refused by name: an allocation other than by day under the regulations, and
  an unused limitation carried into the change year.
  Part 11 done 2026-12-30: the section 382(c)(2) exception (fed.corp.taxable_income 1.7.0): when the business
  enterprise was not continued, the limitation is zero except for the part of the unused limitation carried in that
  came from recognized built-in gains or section 338 gain ("shall not be less than the sum of ... any increase ...
  under subsection (b)(2) for amounts described in subparagraph (A)"), asked as corp_section_382_unused_builtin_in.
  Hand-worked test: 20,000 carried in, 8,000 of it from built-in gains, gives an 8,000 limitation.
  Part 12 done 2026-12-30: a net unrealized built-in gain (section 382(h)(1)(A); fed.corp.taxable_income 1.8.0, new
  record irc-382-h): the limitation is increased by the year's recognized built-in gains, at most the net unrealized
  built-in gain less recognized built-in gains for prior years in the recognition period (corp_section_382_nubig,
  _rbig, _prior_rbig), also when business continuity is broken (382(c)(2)(A)). Hand-worked tests: 60,000 NUBIG,
  45,000 earlier, 30,000 this year: increase 15,000, limitation 50,000 (15,000 with continuity broken). Refused by
  name: a net unrealized built-in loss (382(h)(1)(B)), section 338 gain (382(h)(1)(C)) and built-in items in the
  change year (382(h)(5)).
  Part 13 done 2026-12-30: section 338 gain (section 382(h)(1)(C); fed.corp.taxable_income 1.9.0): with the net
  unrealized built-in gain zero only by the 382(h)(3)(B) threshold, the limitation for the year the election's gain is
  recognized increases by the lesser of that gain and the net unrealized built-in gain figured without the threshold.
  Hand-worked test: 40,000 of gain, 25,000 NUBIG, increase 25,000, limitation 60,000.
  Part 14 done 2026-12-30: a net unrealized built-in loss (section 382(h)(1)(B) and (4); new rule
  fed.corp.section_382_built_in_loss 1.0.0, fed.corp.income 1.2.0, fed.corp.taxable_income 1.10.0; new source
  cfr-26-1.383-1-2024 and record reg-1.383-1-d). Recognized built-in losses that are not capital losses, up to the net
  unrealized built-in loss less earlier years', absorb the section 382 limitation before the NOL carryovers (26 CFR
  1.383-1(d)(2)(iii) before (v)); the allowed part is deducted on line 27, the rest carries forward
  (corp_s382_rbil_carryover_out), and the NOLs get what is left. Hand-worked tests: 30,000 recognized against a
  35,000 limitation leaves 5,000 for NOLs; a 20,000 limitation deducts 20,000 and carries 10,000. Refused by name:
  recognized built-in capital losses, a disallowed built-in loss carried in, and the change year (382(h)(5)).
  Part 15 done 2026-12-30: NOL carryovers that are not all pre-change losses (section 382(d)(1);
  fed.corp.taxable_income 1.11.0): the post-2017 carryovers that arose after the change date (corp_nol_post_change)
  are not limited; carried to the earliest year first (section 172(b)(2)), the older pre-change losses are used
  first and absorb the limitation. Hand-worked tests: 60,000 post-change with a 35,000 limitation deducts 95,000; with
  a 150,000 limitation the 80% cap is filled by pre-change losses and 20,000 of limitation carries. Refused by name:
  a post-change carryover into the change year.
- [ ] 13.18 What 13.6 refuses or guards: Schedule K-1 (Form 1041) for each beneficiary (DNI by class of income, and
  the beneficiary side, now guarded by fed.ind.guard.k1), the Schedule D Tax Worksheet, Schedule I alternative
  minimum tax (stated today), the net operating loss of an estate or trust, grantor trusts, ESBTs and other special
  filers, the separate share rule, Schedule J accumulation distributions, and tax-exempt income other than interest
  Part 1 done 2026-12-28: the Schedule D Tax Worksheet (Instructions for Schedule D (Form 1041), 2024 and 2025)
  on Schedule G line 1a, used when Schedule D line 18b or 18c, column (2), is more than zero, line 2b(1) and Form
  4952 line 4g are, or Form 4952 lines 4e and 4g are, except when line 18a or 19, column (2), or line 23 is zero or
  less. Line 18c is asked when lines 18b and 18c are given, and Form 4952 line 4e when line 4g is. 2026 is refused
  by name until the 2026 instructions are published.
  Part 2 done 2026-12-28: the beneficiary side of Schedule K-1 (Form 1041), 2024-2026: a case's estate_trust_k1s
  (schedule_k1_1041.py). Boxes 1, 2a, 2b, 3, 4a, 4b, 4c, 10 and 13 code B go to Form 1040 lines 2b, 3b and 3a,
  Schedule D lines 5 and 12, the 28% Rate Gain and Unrecaptured Section 1250 Gain Worksheets, Schedule A line 16
  (2026: line 17e) and line 25c, as the Instructions for Schedule K-1 (Form 1041) say. Boxes 5-9, 11, 12, 13 other
  than code B, and 14 are refused by name; guard fed.ind.guard.k1 1.4.0 reports them when they are only stated.
  Part 3 done 2026-12-28: box 11 codes C and D, the capital loss carryovers on termination: code C on Schedule D line
  5 and code D on line 12 as losses, and code D also on line 5 of the 28% Rate Gain Worksheet and line 16 of the
  Unrecaptured Section 1250 Gain Worksheet (input beneficiary_lt_loss_carryover; rules fed.ind.rate_28_gain_worksheet
  and fed.ind.unrecaptured_1250_worksheet 1.1.0). Box 11 codes A, B, E and F stay refused by name.
  Part 4 done 2026-12-28: box 11 codes E and F, the NOL and ATNOL carryovers on termination: code E joins the NOL
  carried to the year (Schedule 1 line 8a, with the 80% limit; asked nol_from_years_after_2017, false refused by name
  since the K-1 gives no 20-year period) and code F the ATNOL carryovers (Form 6251 line 2f). Box 11 codes A and B
  (excess deductions on termination) stay refused by name.
  Part 5 done 2026-12-29: box 13 code A, the credit for estimated taxes: an estimated tax payment (Form 1040 line 26)
  made on January 15 of the next year, so it joins estimated_payments and Form 2210's fourth installment; with no
  other estimated tax stated, installments 1-3 are zero. Guard fed.ind.guard.k1 1.5.0 lists only the boxes still
  not computed: 5-9, 11 codes A and B, 12, 13 other than codes A and B, and 14.
  Part 6 done 2026-12-29: box 14 code H, the net investment income tax adjustment, when positive: Form 8960 line 7,
  and MAGI on line 13 increased by the same amount (Instructions for Form 8960, line 7, 2024-2026; input
  f8960_k1_1041_adjustment, rule fed.ind.form_8960 1.8.0). A negative amount, whose MAGI adjustment the trust's
  statement gives, is refused by name.
  Part 7 done 2026-12-29: box 12 code A, the adjustment for minimum tax purposes (signed): Form 6251 line 2j, with
  the other AMT adjustments (Form 6251 line 2j; Instructions for Schedule K-1 (Form 1041), box 12). Codes B-F (the
  parts of code A that refigure Form 6251 Part III) and G-J stay refused by name.
  Part 8 done 2026-12-29: box 5, other portfolio and nonbusiness income: Schedule E line 33 column (f) (Schedule
  K-1 (Form 1041) page 2, 2024-2026, now stored as sources), nonpassive, so on Schedule 1 line 5 and Form 8960 line
  4a (input estate_trust_income; rules fed.ind.schedule_e_partnerships 1.13.0 and fed.ind.form_8960 1.9.0). It
  asks EIC Worksheet 1, since box 5 can include royalties. The NIIT issue now triggers on box 5 and box 14 code H,
  so the NIIT is shown for them.
  Part 9 done 2026-12-29: boxes 6-8, business and rental income: Schedule E line 33 column (d) or (f) (Schedule
  K-1 (Form 1041) page 2). Passive income goes on Form 8582 (box 7 on line 1a with active participation, the rest
  on line 2a), where it is net investment income and frees other passive losses; box 6 with material
  participation is nonpassive (k1_nonpassive_income, not net investment income). Asked: material_participation,
  trading_business, active_participation, real_estate_professional; a trading business and a real estate
  professional's rental are refused by name, as are negative amounts (a trust passes losses only in its final
  year, box 11).
  Part 10 done 2026-12-29: box 14 code I, section 199A information, as a box14i object: amount joins k1_qbi,
  section_199a_dividends joins qualified_reit_ptp_income (Form 8995 line 6), and w2_wages, ubia and sstb fill the
  Form 8995-A facts when the trust's business is the return's only one; with partnership QBI or a Schedule C it
  sets qbi_multiple_businesses (rule fed.ind.qbi_form_8995 1.4.0).
  Part 11 done 2026-12-29: box 11 code A, excess deductions on termination that are section 67(e) expenses:
  Schedule 1 line 24k, an adjustment to income, added to other_adjustments (rule fed.ind.agi 1.4.0). Code B, the
  non-miscellaneous itemized deductions the trust's statement places on Schedule A lines, stays refused by name.
  Part 12 done 2026-12-29: box 9, directly apportioned deductions (depreciation, depletion, amortization), as an
  object by the box of their activity (box5-box8): each is Schedule E line 33 column (c) or (e), or Form 8582,
  against that activity, so it is netted with its box (Schedule K-1 (Form 1041) page 2). More than the box's
  income would be a loss and is refused by name.
  Part 13 done 2026-12-29: box 12 codes G-I (accelerated depreciation, depletion, amortization; signed): "the
  applicable line of Form 6251", which IronTax takes with the other AMT adjustments (they are not part of code A,
  whose parts are codes B-F). Code J, exclusion items, is shown on the K-1's row for next year's Form 8801.
  Part 14 done 2026-12-29: box 12 codes B-F, the capital gain parts of code A: the Instructions for Form 6251
  (lines 13-15, statement 3) refigure Part III's capital gains, so they set amt_gains_refigured, which the AMT rule
  reports as not implemented when the AMT is figured (a return below the AMT is figured as usual).
  Part 15 done 2026-12-29: box 14 code A, tax-exempt interest (Form 1040 line 2a), and code E, net investment
  income (Form 4952 line 4a, rule fed.ind.form_4952 1.2.0), from page 2 of the K-1.
  Part 16 done 2026-12-29: box 14 code B, foreign taxes: Form 1116 needs categories of income the K-1 does not
  give, so it is accepted only with foreign_taxes_given_on_return: true (the taxes are on the return's Form 1116
  lines, the credit without Form 1116 or the deducted taxes), as partnership foreign taxes need the K-3 given;
  code F, gross farming and fishing income (part of box 6), is information for the Form 2210 farmer test. Both are
  shown on the K-1's row.
  Part 17 done 2026-12-29: box 11 code B, excess deductions on termination that are non-miscellaneous itemized
  deductions ("the applicable line of Schedule A"), as an object of the trust's statement by Schedule A fact (lines
  5a, 5b, 5c, 6 and 16/17z), each added to its line so the SALT cap and the other limits apply; other lines are
  refused by name. Also corrects guard fed.ind.guard.k1 (1.17.0) and the module docstring, where earlier edits had
  left box 9, box 11 code B and the AMT capital gain items listed as not computed.
  Part 18 done 2026-12-29: box 13 credits whose Form 3800 Part III line the Instructions for Schedule K-1 (Form
  1041) name for a credit whose only source is a pass-through entity: codes C (line 4d) and H (4c; 2026: 4z) are
  specified credits (gbc_specified_current), D (1b), E (1gg), L (1q), S (1cc) and T (1u) are not
  (gbc_current_nonpassive); rule fed.ind.form_3800_part1 1.5.0. credits_from_passive_activity is asked; true needs
  Form 8582-CR and is refused by name. Still open in 13.18: box 13 codes F, G, I-K, M-R and ZZ (the line depends
  on the credit's source form or the trust's statement; R is recapture), box 14 codes C, D, G and J-ZZ (credit
  information), and the items listed in the heading.
  Part 19 done 2026-12-29: Schedule I (Form 1041) Parts I-IV, 2024-2026 (rule fed.fid.schedule_i through line 49,
  and lines 50-83 in fed.fid.tax, from the stored 2024, 2025 and 2026 Schedules I and their instructions), replacing
  the stated fid_amt: Part I's adjustments and
  preferences (each stated, default zero), with line 1 from Form 1041 line 17, line 6 the NOL deduction and the
  section 199A deduction as a negative line 21; Part II's income distribution deduction on a minimum tax basis
  (lines 28-42, line 29 taken from Schedule B line 2 unless stated as different); the exemption with its phase-out
  (25% in 2024-2025, 50% in 2026); the 26%/28% tax on line 50, or Part IV's maximum capital gains rates (0%, 15%,
  20% and 25%, reusing Schedule D Part V or the Schedule D Tax Worksheet lines the form names) when there are
  qualified dividends or a gain on Schedule D lines 18a and 19; and line 54 = line 52 less Schedule G line 1a, on
  Schedule G line 1c. Refused by name: the ATNOLD (line 22), the AMT foreign tax credit (line 51), capital gains
  that differ for the AMT (an AMT Schedule D, including a line 11 disposition adjustment with a capital gain or
  loss), and Part IV when Form 1041 line 23 is zero or less. Still open: the ATNOLD and the AMT foreign tax credit.
  Part 20 done 2026-12-29: Schedule I line 22, the ATNOLD: the ATNOL carryovers and carrybacks stated
  (fid_si_atnol_carryovers), limited to 90% of lines 1-21 combined, as the 2024-2026 instructions direct. Refused by
  name: an ATNOL attributable to qualified disaster or similar losses (not subject to the 90% limit). Still open:
  the AMT foreign tax credit.
  Part 21 done 2026-12-29: Schedule I line 53 is Schedule G line 1a less the foreign tax credit (line 2a); when line
  50 is not more than line 53 the estate or trust owes no AMT whatever its AMT foreign tax credit (Instructions for
  Schedule I, line 51), so a foreign tax credit is refused only when line 50 is more than line 53. Still open: the
  AMT foreign tax credit itself (an AMT Form 1116 for each category; Form 1041's own Form 1116 is stated today).
  Part 22 done 2026-12-29: Schedule K-1 (Form 1041) for each beneficiary, the trust side (irontax.fiduciary_k1 through
  `irontax simulate` with "return": "1041"): the case's beneficiaries give the income required to be distributed
  currently (first tier) and the other amounts (second tier), which become Schedule B lines 9 and 10; its dni_classes
  give DNI by K-1 box after the fiduciary allocates the deductions (checked against Schedule B lines 7 and 2, no
  negative class). Each first-tier beneficiary includes its share of DNI, each second-tier beneficiary its share of
  DNI less the first tier, and each amount has DNI's proportion of every class (sections 652 and 662; Treas. Reg.
  1.652(b)-2, 1.662(a)-2, 1.662(a)-3, 1.662(b)-1, stored from the 2024 CFR). Each individual beneficiary's Form 1040
  case then takes the K-1 through estate_trust_k1s. The tests are the regulation's examples (1.652(c)-4: 8,537.50,
  25,000 and 12,012.50 each; 1.662(c)-4: W 13,882, 26,515, 5,303 and 10,200, D 6,668, 12,735, 2,547 and 4,900).
  Refused by name: classes allocated to particular beneficiaries by the instrument or local law, a first tier larger
  than DNI with a charitable deduction, box 9 (directly apportioned deductions) and box 11 (final year). Still open
  from the heading: grantor trusts, ESBTs and other special filers, the separate share rule, Schedule J and
  tax-exempt income other than interest; box 9 and the final year's box 11 on the trust side.
  Part 23 done 2026-12-29: box 9 code A on the trust side: the case's depreciation {amount, box, accounting_income,
  reserve} is apportioned between the income beneficiaries and the trustee on the trust (or estate) income allocable
  to each (each beneficiary's accounting_income), after income set aside for a depreciation reserve, which takes the
  deduction first (Treas. Reg. 1.167(h)-1(b) and (c), stored). The beneficiary's Form 1040 nets it with its box.
  Tests: the regulation examples' $2,500 each (1.652(c)-4) and W's $5,000 (1.662(c)-4). Still open on the trust
  side: box 9 codes B and C (depletion and amortization) and the final year's box 11.
  Part 24 done 2026-12-29: ESBTs (rule fed.fid.esbt, 2024-2026): with fid_esbt, the S portion is a separate trust
  figured on the ESBT Tax Worksheet (Instructions for Form 1041; section 641(c), stored): the S corporation items, the
  allocated administrative expenses and state and local taxes, interest to acquire the stock and the charitable
  deduction; no exemption or distribution deduction, no capital loss beyond capital gains; 37% of taxable income on
  Schedule G line 4, added to line 24. The return's other items are the non-S portion. Refused by name: qualified
  dividends or a capital gain in the S portion (the section 1(h) maximum tax) and an ESBT with net investment income
  (Form 8960's ESBT rules); line 14b (the S portion's AMT) is stated. Guard fed.fid.guard.special_entities 1.1.0 no
  longer covers ESBTs.
  Part 25 done 2026-12-29: box 9 codes B and C on the trust side: the case's depletion is apportioned on the trust
  income from the mineral or timber property allocable to each beneficiary (its allocable, by name), after any
  depletion reserve (Treas. Reg. 1.611-1(c)(4), stored); amortization on the depreciation principles (Treas. Reg.
  1.642(f)-1, stored). Each beneficiary's shares are added by the box of their activity. Still open from the heading:
  grantor trusts and the other special filers, the separate share rule, Schedule J, tax-exempt income other than
  interest, the ESBT's S portion with qualified dividends or capital gain, and the final year's box 11.
  Part 26 done 2026-12-29: box 11 on the trust side, the final year (section 642(h)): the case's final_year gives the
  excess deductions on termination by character as the fiduciary allocated deductions to income (box11a section 67(e)
  expenses, box11b non-miscellaneous itemized deductions by Schedule A fact) and the capital loss, NOL and ATNOL
  carryovers (box11c-box11f); the excess deductions are checked against the return (deductions other than the
  exemption, the charitable deduction and an NOL carryover deduction, less gross income, less the year's own NOL), and
  every amount is allocated on each beneficiary's succeeding_share (Treas. Reg. 1.642(h)-1, -2, -4, stored). Tests:
  the regulation's examples (1.642(h)-5: E $8,250 and F $2,750; B and the trust $3,650 and $1,000 of NOL each).
  Refused by name: a final year with a section 691(c) deduction, and an NOL carryover in the last year of its
  carryover period.
  Part 27 done 2026-12-29: the separate share rule (section 663(c)): a simulation's separate_shares give each share's
  beneficiaries and DNI classes; each share is a separate trust or estate for DNI only (Treas. Reg. 1.663(c)-1, -2,
  stored), so its beneficiaries' tiers and classes are figured against its own DNI, and the return's income
  distribution deduction is the total of each share's Schedule B line 15 (fid_separate_shares with
  fid_separate_share_idd, the "separate sheet"; fed.fid.distribution_deduction 1.1.0, at most the deduction for the
  whole). The guard fed.fid.guard.distribution_rules 1.1.0 no longer covers separate shares. Tests: Treas. Reg.
  1.663(c)-5 Examples 1 (A includes 5,000 of the 12,000; deduction 5,000, taxable income 9,900) and 2 (7,200 and
  4,800; deduction 12,000). Refused by name: separate shares with a charitable deduction and a beneficiary in more
  than one share. Still open from the heading: grantor trusts and the other special filers, Schedule J, tax-exempt
  income other than interest, the ESBT's S portion with qualified dividends or capital gain, and the AMT foreign tax
  credit.
  Part 28 done 2026-12-30: a wholly grantor type trust (fid_wholly_grantor_trust; fed.fid.income 1.1.0,
  fed.fid.taxable_income 1.2.0): Form 1041 carries the entity information only ("Don't show any dollar amounts on the
  form itself", Instructions for Form 1041, Grantor Type Trusts, 2024-2026), so lines 17, 21, 23 and 24 are zero and
  amounts given as the trust's are refused by name (they go on the attachment and the grantor's own return). The
  guard fed.fid.guard.special_entities 1.2.0 now covers a trust only partly grantor type. Tests in
  tests/test_form_1041_grantor_trust.py. Still open: partly grantor trusts and the other special filers, Schedule J,
  tax-exempt income other than interest, the ESBT's S portion with qualified dividends or capital gain, and the AMT
  foreign tax credit.
  Part 29 done 2026-12-31: distributions with tax-exempt income other than tax-exempt interest (Instructions for Form
  1041, Schedule B line 12, 2024-2026: "subtracting the total of the following from tax-exempt income included on line
  11"): with fid_other_tax_exempt_distributed, line 12 is the tax-exempt income included on line 11
  (fid_tax_exempt_in_distributions) less the charitable deduction and expenses allocable to it, as the fiduciary
  states them (fed.fid.distribution_deduction 1.2.0); more than line 11 is refused by name. Guard
  fed.fid.guard.distribution_rules 1.2.0 now covers only Schedule J. Hand-worked test in tests/test_form_1041.py (line
  15 19,500). Still open: partly grantor trusts and the other special filers, Schedule J, the ESBT's S portion with
  qualified dividends or capital gain, and the AMT foreign tax credit.
  Part 30 done 2026-12-31: the net investment income tax of an ESBT (Instructions for Form 8960, 2024-2026, special
  computational rules for ESBTs), which Part 24 refused when the non-S portion had net investment income and missed
  when only the S portion had it. Form 8960 takes the non-S portion's items, adds the S portion's undistributed NII on
  line 7 (esbt_s_undistributed_nii) and its net income or loss on line 19a (esbt_s_agi), and compares the combined
  undistributed NII with the excess of that AGI over the section 1(e) threshold (fed.fid.tax 1.6.0, fed.fid.esbt
  1.1.0). The S portion's own Form 8960 worksheet amounts are stated. Hand-worked tests in tests/test_form_1041.py
  (1,140, 165.30 and 0). Still open: partly grantor trusts and the other special filers, Schedule J, the ESBT's S
  portion with qualified dividends or capital gain, and the AMT foreign tax credit.
  Part 31 done 2026-12-31: Schedule I line 22 with an ATNOL attributable to qualified disaster or similar losses,
  which Part 20 refused (Instructions for Schedule I (Form 1041), 2024-2026, line 22; fed.fid.schedule_i 1.3.0): the
  limit is the smaller of the other ATNOL or 90% of AMTI without the ATNOLD, plus the smaller of the special ATNOL
  (fid_si_atnol_disaster_amount, asked only with fid_si_atnol_disaster) or 100% of that AMTI less the first part.
  Hand-worked tests in tests/test_form_1041.py (line 23 20,000 and 0).
  Part 32 done 2026-12-31: the $3,000 capital loss limitation (Schedule D (Form 1041), 2024-2026, Part IV line 20):
  fid_capital_gain is Schedule D line 19 column (3) and Form 1041 line 4 (fid_line4) is a loss limited to $3,000, used
  by line 9, Schedule B lines 1 and 7, Form 172 line 16 and Schedule I lines 28 and 35 (fed.fid.income 1.2.0). It
  replaces the refusal asking for the limited loss. Hand-worked tests in tests/test_form_1041.py (line 9 7,000).
  Part 33 done 2027-01-01: a simple or complex trust only part of which is a grantor type trust (Instructions for Form
  1041, 2024-2026, Grantor Type Trusts: the non-grantor part "is reported on Form 1041, under normal reporting rules",
  the grantor part only on an attachment): fid_partly_grantor_trust (fed.fid.income 1.3.0) says the amounts given
  are the non-grantor part's; with an estate or qualified disability trust, or with fid_wholly_grantor_trust, it is
  refused by name. Guard fed.fid.guard.special_entities 1.3.0 keeps an ESBT with a grantor portion. Hand-worked tests
  in tests/test_form_1041_partly_grantor.py (taxable income 10,900, tax 2,175). Still open: the other special filers,
  Schedule J, the ESBT's S portion with qualified dividends or capital gain, and the AMT foreign tax credit.
  Part 34 done 2027-01-01: a qualified subchapter S trust (Instructions for Form 1041, 2024-2026, QSSTs: the income
  allocated to its S corporation stock is the income beneficiary's, reported like a grantor type trust's, and a
  disposition of the stock is the trust's): fid_qsst (fed.fid.income 1.4.0) says the amounts given are the trust's
  other items; an estate or qualified disability trust, or a wholly grantor type trust, is refused by name. Guard
  fed.fid.guard.special_entities 1.4.0 updated. Hand-worked tests in tests/test_form_1041_qsst.py (tax 2,175).
- [ ] 13.20 What 13.8 refuses or guards: individual NOLs from tax years before 2018 (20-year carryforward), NOL
  carrybacks (farming losses, Form 1045), Form 172 Part II modified taxable income (an NOL carryover in a year with a
  capital loss deduction or a section 1202 exclusion), the ATNOL and its carryover, and estate and trust NOLs
  (Part 1 done 2026-12-27: individual NOLs from tax years before 2018 are deducted in full ahead of the post-2017
  80% limit (IRC §172(a)(2)(A)), absorbed earliest first by taxable income without the NOL and QBI deductions, and
  carried on less the part in its 20th year (nol_carryover_pre2018, nol_carryover_pre2018_expiring); the guard now
  covers carrybacks only. Part 2 done 2026-12-27: in a year with a capital loss deduction or a section 1202
  exclusion, the carryovers use Form 172 Part II modified taxable income (the AGI-based adjustments of lines 6-7 are
  stated as f172_agi_item_adjustments) instead of being refused.)
  Part 3 done 2026-12-28: Form 6251 line 2f, the ATNOLD, from the stated ATNOL carryovers (amt_atnol_carryover): at
  most 90% of AMTI figured without it (lines 1-3 with line 2f as zero; line 2a is asked only when the limit needs
  it). A stated amt_atnold is still taken as it is. An ATNOL from the losses the 90% limit does not apply to
  (pre-2005 disaster, GO Zone, recovery assistance, 2008-2009 extended carrybacks) is refused by name. Still open:
  carrybacks, a loss year's ATNOL, the ATNOL carried to the next year, and estate and trust NOLs.
  Part 4 done 2026-12-28: the ATNOL carried to the next year (amt_atnol_carryover_next_year, rolled forward by
  `irontax carryforward` and multiyear runs): the stated carryovers less the ATNOLD, absorbed whether or not the AMT
  applies; a stated ATNOL carryover is now deducted on line 2f in a year with no regular NOL deduction too.
  Part 5 done 2026-12-29: a loss year's ATNOL (Instructions for Form 6251, line 2f: "the excess of the deductions
  allowed for figuring AMTI (excluding the ATNOLD) over the income included in AMTI", with the section 172(d)
  modifications figured separately): AMTI without the ATNOLD plus Form 172 lines 9, 21 and 22 refigured for the AMT,
  from the new inputs amt_f172_nonbusiness_deductions and amt_f172_nonbusiness_income (asked only for the carryover);
  added to amt_atnol_carryover_next_year, which `irontax carryforward` rolls forward. A loss year with a section 1202
  exclusion, and an AMT loss in a year with no regular NOL, are refused by name.
  Part 6 done 2026-12-29: an estate's or trust's NOL for a loss year (rule fed.fid.form_172, Form 172 Part I): line 1
  is taxable income increased by the charitable deduction, the income distribution deduction and the exemption
  (Form 1041 line 23 without lines 13, 18 and 21), with the nonbusiness and capital loss modifications (line 16 the
  Schedule D (Form 1041) net loss before the $3,000 limit); it replaces the refusal by name. Still open: carrybacks,
  an estate's or trust's NOL deduction in a later year (taken as stated, fid_nol_deduction, without the 80% limit)
  and its carryover.
  Part 16 done 2026-12-31: Form 6251 line 2f with an ATNOL from the losses outside the 90% limit (pre-2005
  disaster, GO Zone, recovery assistance, 2008-2009 extended carrybacks), which Part 3 refused (Instructions for Form
  6251, 2024-2026, line 2f; fed.ind.form_6251 1.16.0): the smaller of the other ATNOL or 90% of AMTI without the
  ATNOLD, plus the smaller of the special ATNOL (amt_atnol_special_carryover) or 100% of that AMTI less the first
  part; the carryover to the next year follows. Hand-worked tests in tests/test_carryforward.py (100,000 with 5,000
  carried; 95,000).
- [x] 13.21 Credits that carry forward, with their carryforwards: general business credit (Form 3800), residential
  clean energy credit (Form 5695), prior-year minimum tax credit (Form 8801), adoption credit (Form 8839), mortgage
  interest credit (Form 8396) and the foreign tax credit carryover (Form 1116, with 13.13)
  (Part 1 done 2026-12-27: Form 5695 Part I, the residential clean energy credit, with its carryforward and the
  Residential Clean Energy Credit Limit Worksheet, and Schedule 8812 Credit Limit Worksheet B; 2026 takes only the
  carryforward. Fuel cell property is refused by name. Part 2 done 2026-12-27: Form 8396, the mortgage interest
  credit, with its 3-year carryforward by year, the Schedule A interest reduced by line 3, and Worksheet B; a
  refinanced mortgage with a reissued certificate and the $2,000 limit shared with another owner are refused. Part 3
  done 2026-12-27: Form 8839 Part II, the adoption credit for up to three children, with the refundable part from 2025
  (Form 1040 line 30, Schedule 3-A), the nonrefundable part held to tax and the 5-year carryforward worksheet;
  employer-provided benefits (Part III), more than three children and a shared limit are refused by name. Part 4
  done 2026-12-27: Form 8801 Parts I-III, the credit for prior year minimum tax, from last year's Form 6251 figures
  (married filing separately add-back and Part III included), limited by this year's Form 6251 line 9, with its
  carryforward; a Form 2555 exclusion last year and the AMT foreign tax credit are refused by name. Part 5 done
  2026-12-27: Schedule B (Form 1116), the foreign tax carryover by year for the passive and general categories, used
  oldest first up to the excess limitation, with the expired 10-year-old part, this year's unused tax less any
  carryback, and the carryover to next year by column; a carryover not given by year is refused by name. Part 6
  done 2026-12-27: Form 3800 Parts I-II, the general business credit allowed after the tax liability limit
  (tentative minimum tax or 25% of net regular tax over $25,000, $12,500 married filing separately) with specified
  credits apart, and the 20-year carryforward by year, earliest first. What 13.21 refuses by name is 13.27.)
- [x] 13.22 What 13.10 guards: Form 941 Part 2 and Schedule B (the deposit schedule and liability record), Form 944
  Part 2 and Form 945-A, corrections (Forms 941-X and 944-X), Forms 943, 945 and CT-1, the Form 940 line 10
  worksheet, successor employers and multi-state wage splits, Schedule H Section B, household employees who are
  family members, and employers in U.S. territories
  (Part 1 done 2026-12-27: household employees who are family members: a spouse, a child under 21, a parent or an
  employee under 18 is left out of social security and Medicare wages (Schedule H line A), with the exceptions for
  parents and for employees under 18 who are not students; a spouse, child under 21 or parent is also left out of the
  line C quarters and the FUTA wages. Part 2 done 2026-12-27: the Form 940 line 10 worksheet (some taxable FUTA
  wages excluded from state unemployment tax, or state unemployment tax paid late), reproducing the instructions'
  example ($859.80); the guard now covers successor employers and multi-state wage splits only. Part 3 done
  2026-12-27: Schedule H Section B (contributions to more than one state, or FUTA wages not all taxable for the
  state) with up to three line 17 rows. Part 4 done 2026-12-27: line 23 from Worksheet 1 (contributions paid late,
  90% credit) and Worksheet 2 (credit reduction states at the rates printed on the year's worksheet), Worksheet 1
  first; only more than three line 17 rows is guarded. Part 5 done 2026-12-27: a successor employer's Form 940
  (an employee's predecessor_wages go on line 3 and count toward the $7,000, as in the instructions' Susan Jones
  example); counting them toward the social security wage base or the $200,000 threshold is refused when it could
  matter. Part 6 done 2026-12-27: Form 945 (return "945", 2024-2026): lines 1-6a and the line 7 monthly summary,
  which must equal line 3; a semiweekly depositor's Form 945-A is guarded. Part 7 done 2026-12-27: Form 941 Part 2
  line 16 and Form 944 Part 2 line 13 for a monthly schedule depositor (the months must total line 12 or line 9);
  Schedule B (Form 941) and Form 945-A for a semiweekly depositor are guarded. Part 8 done 2026-12-27: Form 943
  (return "943", 2024-2026) from stated lines, with the line 17 monthly summary; Forms 943-A and 943-X are guarded.
  Part 9 done 2026-12-27: Form 941-X (return "941X", Rev. April 2026) Part 3 lines 7, 8, 11-16, 23 and 27 from
  column 3, with the employer-share-only rates; the COVID-era credit lines and section 3509 rates are guarded.
  Part 10 done 2026-12-27: Form 944-X (return "944X") the same way: lines 7, 8, 11-15, 22 and 27. Part 11 done
  2026-12-27: Form CT-1 (return "CT1", 2024-2026, the 2026 form from the IRS draft) from stated compensation at the
  printed Tier 1 and Tier 2 rates, with the Part II monthly summary. Part 12 done 2026-12-27: employers in U.S.
  territories file Form 941 or 944 itself (Forms 941-SS and 941-PR ended after 2023), with federal income tax withheld
  only for employees subject to U.S. withholding; Puerto Rico and the U.S. Virgin Islands earn the Form 940 credit,
  and Form 940 for American Samoa, Guam and the CNMI is guarded. Part 13 done 2026-12-27: a semiweekly schedule
  depositor's Schedule B (Form 941), Form 945-A (with Forms 944, 945 and CT-1) and Form 943-A from the month totals
  of the daily liabilities, which must add up to the return. Part 14 done 2026-12-27: a successor employer counts
  the predecessor's Medicare wages (predecessor_medicare_wages) toward the social security wage base and the $200,000
  Additional Medicare Tax withholding threshold, as in Pub. 15's successor employer example. Part 15 done
  2026-12-27: multi-state wage splits: a quarter may list its payments, each with its state and the wages excluded
  from that state's unemployment tax, and Schedule A takes each credit reduction state's FUTA taxable wages (the
  Mary Smith example); the Form 940 guard is gone. What 13.22 guards or refuses by name is 13.28.)
- [ ] 13.23 What 13.11 guards or takes as stated: generation-skipping transfer tax (Form 709 Schedule D, Form 706
  Schedule R), QTIP and QDOT elections and terminable interests, the section 529 5-year election, sections 2701-2702
  and 2032A valuations, nonresident donors and decedents (Form 706-NA), the Worksheet for Schedule B column (c) and
  the Form 706 Line 7 Worksheet from the donor's prior returns, and the Form 706 schedules behind each total
  Part 1 done 2026-12-27: the section 529(c)(2)(B) 5-year election (Schedule A line B) from a gift's "qtp_election":
  gift splitting first, then this year's gift is the donor's share less the amount elected plus one-fifth of it; the
  work paper lists the fifth to report on each of the next four years' Forms 709 and the explanation to attach. An
  election over five times the annual exclusion, on a share not over the exclusion, or on a gift that is not a
  present interest to an individual is refused by name.
  Part 2 done 2026-12-28: the GST tax on outright direct skips (Form 709 Schedule D) from gifts marked "direct_skip"
  with their dates and the case's "gst_exemption_used" (Part 2 line 2). Part 1 lists each direct skip in date order
  with its nontaxable portion (the donee's annual exclusion allocated gift by gift) and net transfer; Part 3 takes the
  GST exemption as stated, none with the section 2632(b)(3) election out, or the unused exemption allocated
  automatically under IRC 2632(b)(1) and Reg. 26.2632-1(b)(1); column (d) to three decimals, the inclusion ratio,
  40% rate and tax (rule fed.gift.gst_direct_skip), totaled on Schedule A line 10 and Part II line 16. Direct skips
  to trusts, a 5-year election on a direct skip and mixed gifts to one skip person are refused by name; indirect
  skips, ETIPs, Part 2 lines 5-6 and Form 706 Schedule R stay with guard fed.gift.guard.other.
  Part 3 done 2026-12-29: direct skips to a trust (in_trust). A future interest, as in a trust that is itself a skip
  person, has no exclusion and so no nontaxable portion; a present interest in trust has its annual exclusion as the
  nontaxable portion only when both section 2642(c)(2) conditions hold (trust_2642c2; Instructions for Form 709,
  "subject to the GST tax unless"), else the whole gift is a net transfer. Hand-worked tests: 19,000 with an election
  out, GST tax 7,600 or 0; 100,000 to a skip-person trust covered by the automatic allocation. Still open: a 5-year
  election on a direct skip, mixed gifts to one skip person, indirect skips, ETIPs, Part 2 lines 5-6, Form 706
  Schedule R and the rest of the heading.
  Part 4 done 2026-12-29: indirect skips (Schedule A Part 3; indirect_skip with its date): no GST tax now; the unused
  GST exemption is allocated automatically to make the inclusion ratio zero (section 2632(c); Schedule D Part 2 line
  5), in date order with the direct skips, unless an election out (column (n), elections 1-2) or a stated gst_exemption
  (line 6), with the case's gst_late_allocations (Notice of Allocation) also on line 6; line 7 is lines 4-6 and is
  checked against line 3. The work paper lists the indirect skips. Guard fed.gift.guard.other 1.2.0 now covers only
  ETIPs, QTIP elections, nonresident donors and sections 2701-2702. Hand-worked tests: 490,000 allocated
  automatically to a 1,000,000 gift; 200,000 stated plus 50,000 late allocations; a January indirect skip taking
  50,000 before a March direct skip's 10,000. Still open: a 5-year election on a direct skip, mixed gifts to one skip
  person, ETIPs, Form 706 Schedule R and the rest of the heading.
  Part 5 done 2026-12-29: a section 529 5-year election on a direct skip: this year's gift (the donor's share less the
  amount elected plus one-fifth of it) is the direct skip on Schedule D, with the annual exclusion as its nontaxable
  portion; each later year's fifth is that year's direct skip (Instructions for Form 709, Line B: report the fifth in
  Part 2 of Schedule A for gifts to skip persons). Hand-worked test: 100,000, 95,000 elected: 24,000 this year, net
  transfer 5,000 (GST tax 0 with the automatic allocation, 2,000 elected out). Still open: ETIPs, Form 706 Schedule R
  and the rest of the heading.
  Part 6 done 2026-12-29: the Worksheet for Schedule B, Column (c) from the case's prior_periods (period, taxable
  gifts, DSUE and restored exclusion; one pre-1977 row with its specific exemption and the late-1976 part, 20% of
  which comes off column K): Schedule B line 3 and line 1 column (c) are figured row by row (columns B-N) with the
  Table of Basic Exclusion and Credit Amounts stored as fed.gift.form_709 1.1.0 param prior_exclusion_table (parsed
  from each year's instructions), and the work paper shows the worksheet. Prior gifts of $500,000 or less (the credit
  actually applied), a specific exemption over $30,000 (line 2), DSUE before 2011 and quarters outside 1977-1981 are
  refused by name. Source-proven tests: the instructions' Examples 1-4 (345,800; 211,340; 3,545,800; 1,945,800, with
  Example 4's row figures). Still open: ETIPs, the Form 706 Line 7 Worksheet, Form 706 Schedule R and the rest of
  the heading.
  Part 7 done 2026-12-29: the Form 706 Line 4 and Line 7 Worksheets from the case's lifetime_gifts (the Form 709
  worksheet's periods plus Worksheet TG columns c-f: gifts included in the gross estate, special-treatment split gifts,
  the gift tax paid on those, and the spouse's gift tax on gifts in column c): Part A rows (b)-(n) at date-of-death
  rates (the same worksheet code as Schedule B, now shared) and row (o) = (g) - (n) for gifts after 1976; Part B lines
  1-5 give Part II line 7, and the Line 4 Worksheet gives Part II line 4. The Table of Basic Exclusion Amounts is
  stored as fed.estate.form_706 1.1.0 param prior_exclusion_table, parsed from each year's i706 and checked equal to
  the Form 709 table. Rows (q) and (r) (Part B line 6, Part VI Section C line 2) are not figured. Hand-worked tests:
  o = 0 and 40,000 on gifts of 800,000 (2004) and 300,000 (2007); with pre-1977 gifts and the split-gift columns,
  Part B line 5 74,700 and Line 4 line 5 730,100; the figured lines give the same Part II as the stated facts.
  Still open: ETIPs, Part B line 6, Form 706 Schedule R and the rest of the heading.
  Part 8 done 2026-12-29: Line 7 Worksheet rows (p)-(r) and Part B line 6: row (p) is row (f) less row (o); row (q)
  the taxable amount whose Table A tax is row (p) (the Taxable Gift Amount Table, Table A read backward); row (r) row
  (d) less row (q) when row (o) is positive. Line 6 feeds estate_gifts_tax_paid_value (Part VI Section C line 2, the
  DSUE computation; fed.estate.form_706 1.2.0). Hand-worked tests: 100,000 of gifts taxed when 40,000 is payable at
  40%; 51,891.89 and 152,564.10 across the 37%/39% brackets (line 6 204,455.99); the inverse table matches the
  instructions' columns A and C. Still open: ETIPs, Form 706 Schedule R and the rest of the heading.
  Part 9 done 2026-12-29: Schedule R (Form 706) Parts I-III (new rule fed.estate.schedule_r; source Schedule R (Form
  706) (August 2025) added as irs-f706sr-2025-08, and the August 2019 revision's Schedule R for 2024): Part II's tax
  is line 8 divided by 3.5 (property bears the tax), Part III's 40% of line 8; line 11 is estate_gst_tax (the input
  left fed.estate.form_706 1.3.0; a stated value still wins). Part I reconciles lines 1-11 against the year's GST
  exemption. Refused by name: an allocation over line 6 or line 1, charges over the value, and unused exemption left
  while a direct skip at death is taxed (the section 2632(e) deemed allocation). Guard fed.estate.guard.other 1.1.0 no
  longer covers Schedule R; coverage updated for parts 3-9. Hand-worked tests: 200,000 (Part II) + 40,000 (Part III)
  for 2025; 40,000 for 2024. Still open: ETIPs, Schedule R-1 (the trustee's GST tax), QTIP and QDOT elections,
  sections 2701-2702 and 2032A, Form 706-NA and the schedules behind each Form 706 total.
  Part 10 done 2026-12-29: Schedule R-1 (Form 706), one per trust in the case's schedule_r1 (new rule
  fed.estate.schedule_r1, run per trust; sources Schedule R-1 (Rev. August 2025) and (September 2019) added): line 9,
  the trustee's GST tax, is line 8 divided by 3.5 and stays off Form 706 Part II (section 2603(a)(2)); the exemption
  allocated goes to Schedule R Part I line 6 and the direct skips still taxed to the section 2632(e) check
  (fed.estate.schedule_r 1.1.0). Property that will not bear the GST tax is refused by name: the instructions' "multiply
  line 9 by 40%" does not say how line 9 is then figured. Hand-worked tests: 750,000 less 50,000 of charges and
  350,000 allocated leaves a trustee's tax of 100,000; exemption left over is refused. Still open: ETIPs, R-1 property
  not bearing the tax, QTIP and QDOT elections, sections 2701-2702 and 2032A, Form 706-NA and the schedules behind
  each Form 706 total.
  Part 11 done 2026-12-31: the section 2632(e) deemed allocation (stored statute; Instructions for Form 706, 2024-2026,
  Schedule R line 9), which Part 9 refused. GST exemption left unallocated after Part I lines 7 and 10 goes first to
  the direct skips at death: when it covers Parts II and III both are untaxed, and when only one of them has a direct
  skip it takes up to its line 8 (fed.estate.schedule_r 1.2.0; estate_sr_deemed_p2 and estate_sr_deemed_p3 report
  the amounts, which belong on Part II or III line 7). Refused by name: an amount too small for direct skips on both
  Parts (the statute shares it by nonexempt portions, Regulations section 26.2632-1(d) by chapter 11 value) and
  unused exemption with Schedules R-1 (the trustee's tax would change). Hand-worked tests in tests/test_gift_estate.py
  (0; 500,000 / 3.5 = 142,857.14; 40% of 700,000 = 280,000; 0).
- [ ] 13.24 What 13.12 refuses or takes as stated: charitable contributions with an NOL carryover, a 2024 trust's
  contribution limit (the 2024 Instructions for Form 990-T have no readable text layer), the 2026 corporate limit until
  the final instructions settle the 1% floor, pre-2018 NOLs alongside post-2017 carryovers, Schedule D (Form 1041)
  rates for a trust, the proxy tax, the section 199A deduction of a trust, Schedule A Parts III-X, the guarded
  organizations (private foundations and Form 990-PF, supporting and sponsoring organizations, consolidated returns)
  Part 1 done 2026-12-27: charitable contributions with an NOL carryover (the limit applies to UBTI after the
  pre-2018 NOL deduction; post-2017 NOLs are already off line 1, trade by trade) and pre-2018 NOLs alongside
  post-2017 carryovers (from the case's unrelated_trades: allocated among the trades first, where they leave the
  most post-2017 NOL usable, Regulations section 1.512(a)-6(g)-(h)). Stated totals with both kinds of NOL are
  still refused. The rest of this item is open.
  Parts 2-3 done 2026-12-27: Schedule D (Form 1041) Part V for a trust with net capital gain or qualified
  dividends in Part I (the Schedule D Tax Worksheet, for 28% rate or unrecaptured section 1250 gain, is refused),
  and the proxy tax (21% of the dues not included in the notices, section 6033(e)(2)(A)). A trust that claims the
  increased limit for cash contributions under section 170(b)(1)(G) is now refused instead of capped at 50%.
  Still open: a 2024 trust's limit, the 2026 corporate limit, the section 170(b)(1)(G) limit, the Schedule D Tax
  Worksheet, a trust's section 199A deduction, Schedule A Parts III-X and the guarded organizations.
  Part 4 done 2026-12-28: a trust's 2025 cash contributions under section 170(b)(1)(G) (eo_trust_cash_170bg_amount,
  the cash part of eo_contributions): at most 60% of UBTI figured without the deduction, which reduces the 50% limit
  for the other section 170(b)(1)(A) contributions and counts with them in the (B)(ii) limit for others (IRC
  §170(b)(1)(G)(iii), 2023 text). 2026, under the Public Law 119-21 amendments, is refused by name. Still open: a
  2024 trust's limit, the 2026 corporate limit, the 2026 section 170(b)(1)(G) limit, the Schedule D Tax Worksheet, a
  trust's section 199A deduction, Schedule A Parts III-X and the guarded organizations.
  Part 5 done 2026-12-28: a trust's Schedule D Tax Worksheet on Form 990-T for 2024 and 2025 (Instructions for
  Schedule D (Form 1041); the same lines as Form 1041's, TODO 13.18 part 1), when Schedule D lines 18b or 18c or
  Form 4952 lines 4e and 4g call for it; line 18c (eo_sd_line18c) and Form 4952 line 4e (eo_sd_form4952_line4e) are
  asked only then. 2026 is refused by name. Still open: a 2024 trust's limit, the 2026 corporate limit, the 2026
  section 170(b)(1)(G) limit, the 2026 worksheet, a trust's section 199A deduction, Schedule A Parts III-X and the
  guarded organizations.
  Part 6 done 2026-12-28: a 2024 trust's contribution limit, figured as for 2025. The 2024 Instructions for Form
  990-T have no readable text, so it rests on Pub. 598 (Rev. March 2021, still current in 2024: an exempt trust gets
  an individual's limits, measured against UBTI without the deduction) and IRC 170(b)(1)(A), (B) and (G) (2023
  text), with the section 170(b)(1)(G) cash limit for 2024 too (fed.eo.form_990t 1.6.0). Still open: the 2026
  corporate limit, the 2026 section 170(b)(1)(G) limit, the 2026 worksheet, a trust's section 199A deduction,
  Schedule A Parts III-X and the guarded organizations.
  Part 7 done 2026-12-28: a trust's section 199A deduction (Part I line 9) for 2025 and 2026 from eo_trust_qbi
  (Form 8995: 20% of QBI less the loss carryforward, limited to 20% of line 7 less line 8 less net capital gain, per
  the Instructions for Form 990-T, Line 9), with the loss carried to next year (fed.eo.form_990t 1.7.0). Refused by
  name: over the Form 8995 threshold (Form 8995-A), 2024 (no readable instructions: stated), and a 2026 result under
  the $400 minimum deduction. Still open: the 2026 corporate limit, the 2026 section 170(b)(1)(G) limit, the 2026
  worksheet, Form 8995-A for a trust, Schedule A Parts III-X and the guarded organizations.
  Part 8 done 2026-12-29: Schedule A (Form 990-T) from a trade's lines instead of its totals (schedule_a): Part I
  lines 1a-5 and 12, Part III cost of goods sold, Part IV rents by property, Part V debt-financed income by property
  (new rule fed.eo.debt_financed: line 6 is average acquisition debt over average adjusted basis, at most 100% per IRC
  514(a)(1), 2023 text added as usc-26-514-2023, and the instructions), Part X officers and Part II lines 1-14 (new
  rule fed.eo.schedule_a_lines); the totals feed fed.eo.schedule_a 1.2.0 as before. Parts VI-IX (controlled
  organizations, section 501(c)(7) investment income, exploited activities, advertising) are refused by name.
  Source-proven test: Part V Example 2 of the 2025 instructions (60%, 12,000, 3,600). Hand-worked: a trade with
  COGS, rents, officers and Part II lines; the 100% cap. Still open: the 2026 corporate limit, the 2026 section
  170(b)(1)(G) limit, the 2026 worksheet, Form 8995-A for a trust, Schedule A Parts VI-IX and the guarded
  organizations.
  Part 9 done 2026-12-29: Schedule A Parts VII-IX from lines. Part VII totals a section 501(c)(7), (9) or (17)
  organization's investment income and deductions (set-asides refused: their section 512(a)(3)(E) limit is not
  figured); Part VIII figures one exploited activity's excess exempt expenses (line 6 less line 5, at most line 4,
  only for a gain) for Part II line 12; Part IX figures each periodical's excess readership costs allowed (new rule
  fed.eo.periodical: the lesser of the advertising gain and readership costs over circulation income) for Part II
  line 13. Hand-worked tests: exploited activity capped at its gain, two periodicals (one with a loss), a social
  club's investment income; refusals. Still open: Part VI (controlled organizations), Part VII set-asides, the 2026
  corporate limit, the 2026 section 170(b)(1)(G) limit, the 2026 worksheet, Form 8995-A for a trust and the guarded
  organizations.
  Part 10 done 2026-12-29: Schedule A Part VI from its lines: each controlled organization (exempt: columns 3-6;
  nonexempt: columns 7-11) gives its specified payments, the part included (which the preparer determines from the
  controlled entity's net unrelated income) and the directly connected deductions; columns 5 + 10 go to Part I line 8
  column (A) and 6 + 11 to column (B). Included above the specified payments is refused. Hand-worked test: two
  controlled organizations. Still open: Part VII set-asides, the 2026 corporate limit, the 2026 section 170(b)(1)(G)
  limit, the 2026 worksheet, Form 8995-A for a trust and the guarded organizations.
  Part 11 done 2026-12-29: Part VII set-asides. A section 501(c)(7) organization's are taken as stated (section
  512(a)(3)(E)(i) limits only (9) and (17) organizations; 26 U.S.C. 512, 2023 text, added as usc-26-512-2023); a (9)
  or (17) organization's are taken as stated when substantially all of its contributions are made by tax-exempt
  employers (exempt_employers: true, section 512(a)(3)(E)(iii)), and otherwise refused by name (the section 419A
  account limit is not figured). Hand-worked tests: a social club's set-aside; a VEBA under clause (iii); the refusal.
  Still open: the section 419A account limit, the 2026 corporate limit, the 2026 section 170(b)(1)(G) limit, the 2026
  worksheet, Form 8995-A for a trust and the guarded organizations.
  Part 12 done 2026-12-29: Form 8995-A for a trust over the threshold (2025 and 2026), for one trade or business:
  taxable income is Part I line 7 less line 8; the phase-in uses the "other" range (50,000; 75,000 for 2026); a
  specified service trade or business keeps its applicable percentage; the W-2 wages and UBIA limit and the
  phased-in reduction follow Form 8995-A lines 2-15; the deduction is limited to 20% of taxable income less net
  capital gain. Several businesses or a loss carryforward above the threshold are refused by name. Hand-worked tests:
  a non-SSTB trust in the phase-in (26,920), an SSTB (9,314.32) and an SSTB past the phase-in (0). Still open: the
  section 419A account limit, the 2026 corporate limit, the 2026 section 170(b)(1)(G) limit, the 2026 worksheet and
  the guarded organizations.
  Done 2027-01-01: a trust's qualified business net loss carryforward above the threshold, which was refused by name
  (fed.eo.form_990t 1.9.0). Schedule C (Form 8995-A) nets it against the one business's QBI (the applicable share for
  a specified service business) before Form 8995-A line 2, and what is left carries to next year. Hand-worked tests
  in tests/test_990t_trust_qbi_carryforward.py: 23,460; none with 50,000 carried; an SSTB 7,930.32; 30,800 carried.
  Still refused by name: several businesses, and the 2026 minimum deduction for a trust.
  Done 2027-01-01: several trades or businesses, which were refused by name (fed.eo.form_990t 1.10.0). Up to four
  Form 8995-A columns (eo_trust_qbi_business_count, eo_trust_qbi_bN_income, _w2_wages, _ubia, _sstb) that add up to
  eo_trust_qbi. Each column gets its applicable percentage and Schedule C (Form 8995-A) nets the losses and the
  carryforward pro rata against the columns with income. Each column has its own wage and UBIA limit and phase-in,
  line 16 is their total, and the loss left over carries forward. Hand-worked tests in
  tests/test_990t_trust_qbi_columns.py (33,460.00; 31,384.00 with a 30,000 carryforward; 10,000 carried). Still
  refused by name: five or more businesses, and the 2026 minimum deduction for a trust.
  Done 2027-01-01: five to eight trades or businesses, which were refused by name (fed.eo.form_990t 1.11.0, columns
  5-8 like columns 1-4). Hand-worked test in tests/test_990t_trust_qbi_columns.py (five columns: line 16
  34,111.50). Refused by name: nine or more businesses.
  Done 2027-01-01: the 2026 minimum deduction for a trust, which was refused by name (fed.eo.form_990t 1.12.0):
  Form 8995 line 16 (Form 8995-A line 40) is $400 when the trust's active qualified business income, from businesses
  in which it materially participates (section 469(h)), is at least $1,000 (eo_trust_qbi_active_income, asked only
  when the figured deduction is under $400), and line 9 takes the greater (Instructions for Form 8995 and 8995-A,
  2026: "Form 990-T, line 9"). Hand-worked tests in tests/test_990t_trust_qbi_minimum.py (400; 100; 2025 100;
  several businesses netting to 0: 400; below-threshold net QBI 500 or 0 with active QBI supplied: 400).
- [ ] 13.25 What 13.13 refuses or guards: foreign source losses on Form 1116 (separate limitation loss allocation and
  the overall foreign loss recapture), foreign qualified dividends and capital gains that need adjusting (the Worksheet
  for Line 18), the categories other than passive and general (section 951A, foreign branch, section 901(j), treaty
  re-sourced, lump-sum), the high-tax kickout, the section 960(c) increase, the boycott reduction, the AMT foreign tax
  credit (Form 6251 line 8) and other Form 1040 line 16 taxes on Form 1116 line 20; Form 8621 Part V (section 1291 fund excess
  distributions and dispositions, now stated as the line 16e tax), Election B (the deferred tax, lines 8-9) and a
  mark-to-market disposition loss beyond the unreversed inclusions (line 14c); Form 5471 Worksheets A and B (Schedule I
  is stated), the section 962 election, Schedule B (Form 8992) for consolidated groups, Schedules K-2 and K-3 (Form
  8865) and the Form 5471 and 8865 filer categories
  Part 1 done 2026-12-28: foreign qualified dividends on Form 1116 line 1a (x 0.4054 at 15%, x 0.5405 at 20%, left
  out at 0%; capital gain distributions too when Schedule D is not filed) and the Worksheet for Line 18 (lines 2-12
  from the QD/CG worksheet or the Schedule D Tax Worksheet), whenever QD/CG worksheet line 5 (Schedule D Tax
  Worksheet line 18) is more than zero and its tax is less than the regular tax and the adjustment exception is not
  met: also with no foreign dividends, where line 18 had been the taxable income. The foreign amounts' rate is
  figured when the worldwide ones are at one rate, otherwise asked (ftc_*_qdcg_at_0 and _at_20); fed.ind.form_1116
  1.2.0, fed.ind.regular_tax 1.8.0. Refused by name: a Schedule D filer's foreign capital gains (Worksheets A and B,
  line 5), dividends with a Form 4952 line 4g election, and the Foreign Earned Income Tax Worksheet or Form 8615 with
  foreign dividends. The rest of this item is open.
  Part 2 done 2026-12-28: the boycott reduction (Instructions for Form 1116, line 12; Schedule C (Form 5713) line
  2a): taxes specifically attributable to boycott operations stay a line 12 reduction, and otherwise line 34 is line
  33 times the international boycott factor from Schedule A (Form 5713) line 3 (ftc_boycott_factor), line 35 = 33 -
  34 (fed.ind.form_1116 1.3.0). A factor outside 0 to 1, and a factor with the election to claim the credit without
  Form 1116, are refused by name; guard fed.ind.guard.foreign_tax_other (1.1.0) no longer covers it.
  Part 3 done 2026-12-28: the high-tax kickout for one group of passive income (Treas. Reg. 1.904-4(c), stored from
  the April 2024 CFR; Instructions for Form 1116, High-taxed income and line 13). The group (ftc_htko_income, its
  deductions and taxes, inside the passive amounts) is high-taxed when its foreign taxes exceed the highest section 1
  rate, 37% (section 1(j)(2), kept from 2026 by P.L. 119-21 section 70101), times its income after deductions. Its
  line 1a and line 6 amounts then move from passive to general (the HTKO column) and its taxes go on line 13
  (fed.ind.form_1116 1.4.0). Refused by name: a group whose deductions reach its income (the Reg. 1.904-4(c)(2)(ii)
  loss-group reallocation), the election without Form 1116, and adjusted foreign qualified dividends or capital gains
  in passive income. More than one group, or a reclassification to a category other than general, stays with guard
  fed.ind.guard.foreign_tax_other (1.2.0).
  Part 4 done 2026-12-28: Form 1116 line 16 adjustments 2 and 3 for passive and general (2024-2026 instructions).
  The stated ftc_*_adjustments come first (adjustment 1, section 461(l)). A loss on one category's line 15 reduces the
  other category's income; any excess reduces U.S. source income. A net U.S. loss (the line 15 total over line 18) is
  allocated in proportion to each category's foreign income. Line 17 is no longer refused for a foreign loss
  (fed.ind.form_1116 1.5.0). The separate limitation loss, overall foreign loss and overall domestic loss amounts
  created are outputs for next year's accounts. Recapturing prior-year accounts (adjustments 4-6, with the section
  904(f)(3) dispositions) is now named by guard fed.ind.guard.foreign_tax_other (1.3.0); before, it went unreported.
  Part 5 done 2026-12-28: Form 1116 line 16 adjustments 4-6 for passive and general (fed.ind.form_1116 1.6.0).
  Overall foreign loss accounts (ftc_*_ofl_balance) are recaptured by each account's maximum potential recapture,
  together at most 50% of foreign taxable income (or the elected share, ftc_ofl_recapture_pct). Separate limitation
  loss accounts (ftc_*_sll_balance) move the loss category's income, up to the balance, to the other category.
  Overall domestic loss accounts (ftc_*_odl_balance) treat up to 50% of U.S. source taxable income as foreign, shared
  by the balances. Every account's year-end balance is an output and rolls into next year's facts (carryforward). Refused
  by name: a section 904(f)(3) disposition, netting offsetting separate limitation loss accounts, the section
  904(g)(5) election, and an overall domestic loss recapture in a year with a new overall foreign loss. The guard no
  longer covers prior-year accounts.
  Part 6 done 2026-12-30: netting offsetting separate limitation loss accounts (Treas. Reg. 1.904(g)-3(d)(1), stored
  from govinfo as cfr-26-1.904g-3-2024; the Form 1116 line 16 instructions, 2024-2026). When one category's loss
  reduces the other's income and that category has a prior account with respect to the loss category, the new account
  and the prior one offset (ftc_*_sll_netted) before the prior account's recapture is figured; year-end balances
  carry the net (fed.ind.form_1116 1.7.0). Refused by name: a prior account larger than the new loss, whose rest would
  be recaptured into this year's loss category (that category then starts from zero, Example 6). Still open: that
  case, a section 904(f)(3) disposition, the section 904(g)(5) election, and an overall domestic loss recapture in a
  year with a new overall foreign loss.
  Part 7 done 2026-12-30: a loss category that receives recharacterized income in the year of its loss starts from
  zero (Treas. Reg. 1.904(g)-3(k)(6) Example 6, where the passive category ends with $400x): line 16 restores the loss
  allocated to the other category (ftc_*_loss_restored, on the line 16 statement), and the overall domestic loss base
  counts that category's recaptured income as foreign (fed.ind.form_1116 1.8.0). This was a silent error for an overall
  domestic loss recapture into a loss category (line 17 stayed negative, so the recapture gave no credit) and lifts the
  part 6 refusal. Still open: a section 904(f)(3) disposition, the section 904(g)(5) election, and an overall domestic
  loss recapture in a year with a new overall foreign loss.
  Part 8 done 2026-12-30: the section 904(g)(5) election (26 U.S.C. 904, stored from govinfo; Instructions for Form
  1116 caution, 2024-2026): ftc_odl_recapture_pct, more than 50% and up to 100%, replaces 50% of U.S. source taxable
  income when every overall domestic loss balance is a pre-2018 unused loss (ftc_odl_all_pre2018, asked only with the
  election; fed.ind.form_1116 1.9.0). Refused by name: the election with balances that are not all pre-2018 (the
  statute does not say how the two shares combine). Still open: that case, a section 904(f)(3) disposition, and an
  overall domestic loss recapture in a year with a new overall foreign loss (Treas. Reg. 1.904(g)-2(c) and
  1.904(g)-3(h) leave open whether the 50% applies before or after the new loss reduces U.S. income).
  Part 9 done 2026-12-31: foreign qualified dividends elected on Form 4952 line 4g (Instructions for Form 1116, line
  1a, 2024-2026: "Don't adjust the amount of any foreign source qualified dividends that you elected to include on
  Form 4952, line 4g"; they are also ignored for the adjustment exception). The part of each category's foreign
  qualified dividends and gains elected (ftc_passive_qdcg_4g, ftc_general_qdcg_4g, asked only with the election) goes
  on line 1a at full value and the rest takes the 0.4054/0.5405 adjustment (fed.ind.form_1116 1.11.0); more than
  each category's amount or than line 4g together is refused by name. Hand-worked test in tests/test_foreign.py
  (line 7 23,965.32). Still open: Worksheets A and B (foreign capital gains of a Schedule D filer), a section
  904(f)(3) disposition and the cases above.
  Part 10 done 2026-12-31: Worksheet A (Instructions for Form 1116, 2024-2026). A Schedule D filer's foreign capital
  gains (ftc_qdcg_schedule_d_gains) used to go on line 1a unadjusted when no adjustment was made to foreign qualified
  dividends; now Worksheet A reduces them by the U.S. capital loss adjustment: line 1 per category
  (ftc_passive_capital_gain, ftc_general_capital_gain, asked only then), line 3 Schedule D line 16 (zero or less: 0),
  line 4 = line 2 - line 3; one category positive takes all of line 4 (line 5), two share it by line 1 / line 2 to
  four places (lines 6-8) (fed.ind.form_1116 1.12.0). Refused by name: a loss on line 1 (it goes on line 5 of that
  Form 1116) and a Form 4952 line 4g election (the net capital gain part is not stated). Hand-worked tests in
  tests/test_foreign.py (line 7 7,265.92; 4,666.90 and 2,333.10). Still open: Worksheet B and Pub. 514 (adjusted
  foreign qualified dividends with foreign capital gains), a section 904(f)(3) disposition and the cases above.
  Part 11 done 2027-01-01: Worksheet B and its Line 2 Worksheet (Instructions for Form 1116, 2024-2026; records
  i1116-Y-wsb; fed.ind.form_1116 1.13.0, fed.ind.regular_tax 1.22.0 exposes QD/CG worksheet lines 3 and 23).
  Worksheet B is used when foreign qualified dividends are adjusted, the foreign amounts include a Schedule D filer's
  capital gains, and Worksheet A does not apply: Schedule D lines 15 and 16 are gains, QD/CG worksheet line 3 is more
  than zero, line 5 is not zero, and line 23 is less than line 24. Each category's short- and long-term gains
  (ftc_passive_st_gain, ftc_passive_lt_gain and the general ones) are asked. The Line 2 Worksheet spreads the U.S.
  capital loss adjustment; line 4 is the net U.S. long-term loss (Schedule D line 15 less the foreign long-term
  gains); lines 7-14 give each long-term amount, and line 15 gives the short-term gain. Line 1a = qualified dividends
  x 0.4054 plus those amounts. Refused by name: a foreign loss (line 5 and the Line 15 Worksheet), gains at 0% or 20%
  (Pub. 514), a Form 4952 line 4g election, the Schedule D Tax Worksheet, Worksheet A with adjusted dividends, and a
  line 7 of zero or less. Hand-worked tests in tests/test_form_1116_worksheet_b.py (line 7 13,075.85; 11,860.03 and
  1,888.54). Still open: those refusals, a section 904(f)(3) disposition and the cases above.
  Part 12 done 2027-01-01: Worksheet A with adjusted foreign qualified dividends, which Part 11 still refused
  (fed.ind.form_1116 1.14.0). Under the QD/CG worksheet, when Worksheet B's tests are not met, Worksheet A's are:
  line 1 is each category's short- and long-term gains combined, and line 1a = qualified dividends x 0.4054 plus the
  gains less the Worksheet A adjustment. A category with only capital gains is no longer skipped before the
  worksheets. Hand-worked test in tests/test_form_1116_worksheet_b.py (line 7 9,182.10). Still refused by name:
  foreign losses, gains at 0% or 20% (Pub. 514), a Form 4952 line 4g election with adjusted dividends, the Schedule D
  Tax Worksheet with adjusted dividends, a section 904(f)(3) disposition and the cases above.
  Part 13 done 2027-01-01: foreign capital losses in Worksheets A and B, which were refused by name (fed.ind.form_1116
  1.15.0). A category's net loss on Worksheet A line 1 comes out of line 1a and goes on line 5 as is; a long-term loss
  on Worksheet B line 1 goes on line 5 times 0.4054 (line 15), and the Line 2 Worksheet and lines 3-14 take only the
  gains. Hand-worked tests in tests/test_form_1116_worksheet_b.py (Worksheet A: line 7 7,488 and 6,740; Worksheet B:
  13,286.90 and 7,996.30). Still refused by name: a short-term loss on Worksheet B (the Line 15 Worksheet), gains at 0%
  or 20% (Pub. 514), a Form 4952 line 4g election with adjusted dividends, the Schedule D Tax Worksheet with adjusted
  dividends, a section 904(f)(3) disposition and the cases above.
  Part 14 done 2027-01-01: the Line 15 Worksheet for a short-term loss on Worksheet B (fed.ind.form_1116 1.16.0).
  Line 1 is the U.S. net short-term gain (Schedule D line 7 less the foreign short-term amounts). With one category
  losing, lines 5-10 take the loss up to line 3 as is and the rest times 0.4054. With both losing, line 11 applies
  (times 0.4054 when line 1 is zero), or lines 12-22 (unadjusted when line 16 is zero or less, otherwise each
  category's share of line 18). The result goes on line 5. Hand-worked tests in tests/test_form_1116_worksheet_b.py
  (line 7 7,811.60; both losing 12,001.16 and 7,926.02). Still refused by name: gains at 0% or 20% (Pub. 514), a Form
  4952 line 4g election with adjusted dividends, the Schedule D Tax Worksheet with adjusted dividends, a section
  904(f)(3) disposition and the cases above.
  Part 15 done 2027-01-01: Worksheet A line 3 with a Form 4952 line 4g election, which was refused by name
  (fed.ind.form_1116 1.17.0). Schedule D line 16 less the portion of net capital gain on line 4g, which is line 4g up
  to line 4e or the smaller amount on its dotted line (Form 4952 line 4g Note: attributable first to net capital
  gain, then to qualified dividends; records f4952-2024 to 2026). Hand-worked test in tests/test_foreign.py (line 7
  6,765.92; 6,965.92 with line 4e at 300).
  Part 16 done 2027-01-01: Worksheet A with adjusted dividends when the tax is figured on the Schedule D Tax
  Worksheet, including the usual case, a Form 4952 line 4g election. Worksheet A applies when Schedule D line 15 or
  16 is zero or a loss, or when that worksheet's line 18 is zero, its line 9 is zero or less, or its line 45 is at
  least line 46. Before the worksheet, each foreign long-term gain is reduced by the part elected on line 4g
  (ftc_passive_lt_gain_4g, ftc_general_lt_gain_4g), and the amounts elected go on line 1a without adjustment
  (fed.ind.form_1116 1.18.0; fed.ind.regular_tax 1.23.0 exposes lines 9, 18 and 45). Hand-worked test in
  tests/test_form_1116_worksheet_b.py (line 7 18,222.60). Still refused by name: Worksheet B with the Schedule D Tax
  Worksheet or a line 4g election, gains at 0% or 20% (Pub. 514), a section 904(f)(3) disposition and the cases
  above.
  Part 17 done 2027-01-01: foreign capital gains taxed at 0% or 20% by Pub. 514, with the QD/CG worksheet and no
  capital loss from any source (fed.ind.form_1116 1.19.0; Pub. 514 for 2024 and 2025 stored as irs-p514-2024/2025,
  quoted in p514-2024/2025-capital-gains). With no loss there is no U.S. capital loss adjustment, so the foreign
  qualified dividends and long-term gain are adjusted whole: left out at 0%, times 0.4054 at 15% and 0.5405 at 20%
  (the stated ftc_{c}_qdcg_at_0/_at_20 with mixed rates); short-term gains are not adjusted. Hand-worked tests in
  tests/test_form_1116_pub514.py (line 7 21,749.02; line 1a 1,000 and 5,824.26). Refused by name: 2026 (Pub. 514
  for 2026 not out), and with 0% or 20% gains, capital losses (the U.S. capital loss adjustment and rate-group
  netting), the 25% and 28% groups (the Schedule D Tax Worksheet) and the cases above.
  Part 18 done 2027-01-01: Pub. 514 with U.S. capital losses (fed.ind.form_1116 1.20.0): no foreign capital loss,
  one worldwide rate (0%, 15% or 20%) and no line 4g election. The U.S. capital loss adjustment (the foreign capital
  gain over Schedule D line 16) is apportioned to the categories and then to their short- and long-term groups by
  net gain; the U.S. long-term loss adjustment amount (with a U.S. net long-term loss and short-term gains) stays
  unadjusted, and the rest of the long-term gain takes the rate differential. At 15% these steps give Worksheet B's
  16,594.40 on its one-category case. Hand-worked tests in tests/test_form_1116_pub514.py (20%: line 1a 21,458,
  line 7 20,561.82; 0%: 1,000). Still refused by name: foreign capital losses (rate-group netting), mixed rates with
  losses, a line 4g election with losses, the 25% and 28% groups, and 2026.
- [x] 13.26 What 13.14 refuses or takes as stated: Form 2290 Table II (logging vehicles first used after July), used
  vehicles bought from a private seller (prorated tax), the line 3 additional tax and line 5 credits (stated); Form
  720 abstracts other than the common ones (their tax is stated), the fishing rod $10 cap (IRS No. 110), air
  transportation (IRS Nos. 26-28), Schedules A, C and T, Forms 6197 and 6627, and Form 8849 claims
  (Part 1 done 2026-12-27: Form 2290 Table II for logging vehicles first used after July, a used vehicle bought from a
  seller who paid the tax (the full period's tax times the months from the month after the sale, the instructions'
  $412.50 example) and the line 3 worksheet for a weight increase (weight_increases).)
  (Part 2 done 2026-12-27: Form 720 IRS Nos. 26-28 (air transportation: 7.5% plus the calendar year's domestic
  segment tax, the international and Alaska or Hawaii rates, 6.25% on property) and IRS No. 110 (fishing rods, 10%
  with the $10 an article cap).)
  (Part 3 done 2026-12-27: Form 6197, the gas guzzler tax by fuel economy rating from a Form 720 case's
  automobiles, Form 720 IRS No. 40.)
  (Part 4 done 2026-12-27: Form 6627 Parts I and II: the petroleum superfund tax (2024-2025 $0.17, 2026 $0.18 a
  barrel) and oil spill tax ($0.09, expired after 2025) and the 42 chemicals other than ODCs by the ton, Form 720
  IRS Nos. 16, 18, 21, 53 and 54. Form 6627 Parts III-VI (imported chemical substances and ODCs) stay stated.)
  (Part 5 done 2026-12-27: Form 6627 Parts IV-VI: ozone-depleting chemicals by the year's tax per pound (IRS No.
  98), the ODC tax on imported products by ODC weight or the 1% value method (IRS No. 19) and the floor stocks tax
  with its 400/50/1,000-pound amounts (IRS No. 20). Part III (imported chemical substances) stays stated.)
  (Part 6 done 2026-12-27: Form 720 IRS Nos. 30, 31, 36-39, 44, 64, 97, 106, 108, 109, 113, 125 and 155 from their
  bases at the rates printed on the form or stated in the instructions.)
  (Part 7 done 2026-12-27: Form 720 fuel lines printed with a rate: IRS Nos. 104, 105, 107, 119, 35, 69, 77, 111,
  13, 14, 112, 118 and 120-124, LPG and CNG in gasoline gallon equivalents and LNG in diesel gallon equivalents.)
  (Part 8 done 2026-12-27: Form 2290 line 5 credits from a credits list: the line 5 worksheet for a vehicle sold,
  destroyed or stolen before June 1 (tax paid less the partial-period tax for its months of use) and the tax paid on a
  vehicle used under the mileage limit; line 5 over line 4 is flagged as a Form 8849 refund claim.)
- [ ] 13.27 What 13.21 refuses by name: Form 5695 fuel cell property; Form 8396 with a refinanced mortgage and a
  reissued certificate or the $2,000 limit shared with another owner; Form 8839 Part III (employer-provided adoption
  benefits), more than three children and a per-child limit divided with another person; Form 8801 after a Form 2555
  exclusion last year and Form 6251 line 8 (the AMT foreign tax credit) when Form 8801 or Form 3800 needs line 9;
  Form 3800 Section B (the empowerment zone employment credit, Form 8844), elective payment and transfer elections
  (sections 6417 and 6418), carrybacks into the year (amended returns) and Part IV by credit; a Schedule B (Form
  1116) carryover not given by year
  (Part 1 done 2026-12-27: Form 5695 lines 7a-11, qualified fuel cell property for 2024 and 2025: 30% of the costs
  for the main home, at most $1,000 per kilowatt of capacity (0.5 kW or more; 2025 in half kW increments), and for
  joint occupants $1,667 per half kW shared by what each paid (the Instructions for Form 5695 example). Part 2 done
  2026-12-27: Form 8396 line 3 with the $2,000 limit allocated by the interest held, and with a refinanced mortgage
  and a reissued certificate (held to the original mortgage's scheduled interest times the original rate; in the
  year of the refinance, the part of the year under the original certificate added at its rate). Part 3 done
  2026-12-27: Form 8839 line 2 when another person also paid expenses for the same child: your agreed share of the
  per-child limit, asked only for the children claimed. Part 4 done 2026-12-27: Form 8801 line 11 after a Form 2555
  exclusion last year, by the Foreign Earned Income Tax Worksheet, when last year's tax used no capital gain
  worksheet; with a capital gain worksheet (Part III with the AMT capital gain excess modifications) it is still
  refused by name. Part 5 done 2026-12-27: Form 6251 line 8 when the foreign tax credit is claimed without Form 1116
  (the AMTFTC is the Schedule 3 line 1 credit), so line 9 feeds Forms 8801 and 3800 and line 11 subtracts it; a
  stated credit or a Form 1116 credit is still refused when it could change the AMT. Part 6 done 2026-12-27: Form
  8839 for more than three children: children 4 to 6 on a second Form 8839, combined on one form's lines 7-9 and
  12-18 (Instructions for Form 8839, More Than Three Eligible Children); more than six is refused by name.)
  Gap closed 2026-12-27: employer-provided adoption benefits with no adoption credit claimed were ignored without a
  word; guard fed.ind.guard.adoption_employer_benefits now reports them (Form 8839 Part III and line 1f stay open:
  line 1f would have to join the wages input, which every wage-based rule reads).
  Part 7 done 2026-12-28: Form 6251 line 8 with Form 1116 under the simplified limitation election
  (amt_ftc_simplified; Instructions for Form 6251, line 8, 2024-2026). There is an AMT Form 1116 for each category,
  with these lines:
  - line 17: the regular line 17;
  - line 18: Form 6251 line 4, or the AMT Worksheet for Line 18 (lines 36, 33 and 30 times 0.1071, 0.2857 and
    0.4643, plus line 23) when line 38 is below line 39, unless the adjustment exception applies with line 17 inside
    the 26% bracket;
  - line 20: Form 6251 line 7;
  - lines 9-14: with the AMTFTC carryover stated;
  - Part IV: with the boycott factor.
  This feeds line 9 (Forms 8801 and 3800). Rules fed.ind.form_6251 1.12.0 and fed.ind.form_1116 1.6.1. Still refused
  by name: the AMTFTC without the election (AMT Part I amounts), with a high-tax kickout group (tested at the AMT
  rate) or with a stated credit.
  Part 8 done 2026-12-28: Form 3800 Section B and Form 8844 (Rev. March 2020, instructions Rev. December 2021).
  Form 8844 is 20% of qualified zone wages plus pass-through credits, taken for 2024 and 2025. 2026 wages are refused
  by name, because the designations ran through December 31, 2025; the 2026 Form 3800 instructions take only the
  carryforward. The Form 3800 lines:
  - line 22: the credit plus its carryforward;
  - line 24: the passive credit allowed;
  - lines 18-21: the limit, line 11 less the greater of line 13 or 75% of the tentative minimum tax, less line 17;
  - line 26: the credit allowed, which Section C (lines 27-29) also subtracts;
  - the unused amount is reported.
  Rules fed.ind.form_3800_part1 and fed.ind.form_3800 1.1.0.
  Part 9 done 2026-12-28: Form 8801 line 11 after a Form 2555 exclusion last year with a capital gain worksheet
  (Instructions for Form 8801, Foreign Earned Income Tax Worksheet and Form 2555 under lines 28-30, 2024-2026):
  - Part III runs on line 27 = worksheet line 3;
  - the Qualified Dividends and Capital Gain Tax Worksheet's line 4 is reduced by the AMT capital gain excess (line 4
    less line 10);
  - line 11 = line 55 less the tax on line 2c.
  A Schedule D Tax Worksheet is figured when there is no excess. With an excess it is refused by name, because lines
  29 and 30 would be refigured with the Unrecaptured Section 1250 Gain Worksheet. Rule fed.ind.form_8801_part1 1.2.0.
  Part 10 done 2026-12-28: section 6418 transfer elections on Form 3800 (Instructions for Form 3800, Column (f),
  2024-2026). Credits sold (gbc_transfer_out, gbc_specified_transfer_out) leave column (g): column (e) less column
  (f) is Part I line 1 or Part II line 30, and the carryforward. A noncorporate transferee figures credits bought on
  Form 8582-CR (sections 38 and 469), so they come in through the passive credits allowed. Rules
  fed.ind.form_3800_part1 1.2.0 and fed.ind.form_3800_carryforward 1.1.0. The elective payment election (section
  6417) is still refused by name.
  Part 11 done 2026-12-28: the section 6417 elective payment election on Form 3800 for an individual: Form 8933
  Part III, Form 7210 Part IV, Form 7207 Part II or Form 3468 Part IV (gbc_epe_credit, column (h)). Column (i) is
  line 17 less the carryforwards, which are applied first. Column (j) is the smaller of column (h) or column (g)
  less column (i); it is paid on Schedule 3 line 13c (in total_payments, but not Form 2210 line 4, per the
  Instructions for Form 2210) and does not carry forward. Supported when the elected credits are all of this year's
  Part III line 1 credits; with other current credits or passive credits it is refused by name (the order in which
  credits are used). Rules fed.ind.form_3800_part1 1.3.0, fed.ind.form_3800 1.2.0,
  fed.ind.form_3800_carryforward 1.2.0, fed.ind.payments 1.3.0.
  Part 12 done 2026-12-28: carrybacks into the year on an amended return: Form 3800 lines 5 and 35
  (gbc_carryback_in, gbc_specified_carryback_in) are added to lines 6 and 36 and used last (Credit Ordering Rule:
  carryforwards, the credit earned in the year, then the carryback). The amount not allowed is reported; it stays
  with the next year's credit. The elective payment's column (i) leaves the carryback out. Rules
  fed.ind.form_3800_part1 1.4.0 and fed.ind.form_3800 1.3.0.
  Part 13 done 2026-12-29: Form 8839 Part III, employer-provided adoption benefits (W-2 box 12 code T), 2024-2026
  (lines 17-29 in 2024, 19-31 from 2025). New rule fed.ind.form_8839_part3: per child, line 21 = the maximum
  exclusion less prior-year benefits; line 24 = the smaller of line 21 or line 22 (line 21 for a special-needs child
  whose adoption became final, when the employer has a qualified adoption assistance program); line 31, taxable
  benefits (negative when line 30 is more than line 23), goes on Form 1040 line 1f: total income and the earned
  income of the EIC, Schedule 8812 and Form 2441 (line 1z). Not IRA compensation (W-2 box 1, Pub. 590-A), the
  section 179 income limit (Form 1040 line 1a) or the California EITC (wages subject to California withholding). Line 25, MAGI, is AGI plus line 30; over the phase-out start it is refused by name (lines 26-28 change
  line 31, which is in AGI). Line 30 is added back on Form 8582 line 6, and social security benefits or a covered
  IRA deduction with an exclusion are refused by name (Pub. 915, Pub. 590-A). California has no Schedule CA
  adjustment for it. Guard fed.ind.guard.adoption_employer_benefits is retired.
- [ ] 13.19 What 13.7 guards: partnership special allocations and section 704(c), changes in partners' or
  shareholders' interests during the year (section 706(d); the S corporation per-day allocation), Schedule K items
  other than Form 1065 lines 1-10, 14a and 18-19 and Form 1120-S lines 1-9 and 16a-16d, worksheet line 1b rentals,
  owners that are not individuals, and the entity-level taxes and payments (Form 1065 lines 24-32, Form 1120-S lines
  23-27)
  Part 1 done 2026-12-28: an S corporation shareholder whose stock changes during the year (section 1377(a)(1),
  Instructions for Form 1120-S, item G). In irontax simulate an owner gives "holdings" periods ({"from", "to",
  "share"}, both days included) instead of "share"; every item is split by share-days of the calendar year, item G is
  the day-weighted percentage, and every day's shares must add up to 100% (the seller keeps the day of disposition).
  Guard fed.scorp.guard.other_items (1.1.0) now covers only the section 1377(a)(2) and qualifying disposition
  elections. A partner's interest that changes during the year (section 706(d)) is refused by name. Still open:
  special allocations and section 704(c), section 706(d), the other Schedule K lines, worksheet line 1b, owners that
  are not individuals, the elections, and the entity-level taxes and payments.
  Part 2 done 2026-12-28: Form 1120-S lines 23a-27 (new rule fed.scorp.tax_and_payments, 2024-2026): the Excess
  Net Passive Income Tax Worksheet (IRC 1375, stored usc-26-1375-2023: with AE&P at year end, net passive income x
  the passive investment income over 25% of gross receipts / passive investment income, at most taxable income, x
  21%), the stated LIFO recapture installment, built-in gains tax and other line 23c taxes, payments 24a-24d, the
  penalty, and the amount owed or overpaid. The tax reduces the Schedule K interest, ordinary dividends and royalties
  passed to the K-1s in proportion (IRC 1366(f)(3), stored usc-26-1366-2023); other passive investment income or
  qualified dividends with the tax are refused by name, and so is a built-in gains tax in irontax simulate (its
  section 1366(f)(2) loss is not allocated). Still open: special allocations and section 704(c), section 706(d), the
  other Schedule K lines, worksheet line 1b, owners that are not individuals, the elections, the built-in gains tax
  pass-through, and Form 1065 lines 24-32.
  Part 3 done 2026-12-28: Form 1065 lines 24-32 (new rule fed.pship.tax_and_payment, 2024-2026): the look-back
  interest (Forms 8697 and 8866), the BBA AAR imputed underpayment and other taxes stated on lines 24-27, line 28
  their total, and line 31 or 32 against the elective payment election amount (line 29) and prepayments (line 30).
  Guard fed.pship.guard.other_items 1.1.0 no longer names the page 1 tax lines. Still open: special allocations and
  section 704(c), section 706(d), the other Schedule K lines, worksheet line 1b, owners that are not individuals,
  the S corporation elections and the built-in gains tax pass-through.
  Part 4 done 2026-12-28: owners that are not individuals in irontax simulate: "owner_type" estate, trust,
  corporation, exempt_organization or ira gets its Schedule K-1 (no box 14 code A for a partner, per the Instructions
  for Form 1065, line 14a), and its own return is not figured (no "case"; the work paper says so). Still open:
  special allocations and section 704(c), section 706(d), the other Schedule K lines, worksheet line 1b, the S
  corporation elections and the built-in gains tax pass-through.
  Part 5 done 2026-12-28: worksheet line 1b (fed.pship.income 1.1.0): pship_ws_line1b, the part of Schedule K line
  2 from a real estate dealer's rentals or rentals with services to the occupants, joins line 3a and so the general
  partners' box 14 code A. Guard fed.pship.guard.other_items 1.2.0 no longer names it. Still open: special
  allocations and section 704(c), section 706(d), the other Schedule K lines, the S corporation elections and the
  built-in gains tax pass-through.
  Part 6 done 2026-12-28: section 706(d) under the proration method (Treas. Reg. 1.706-4, stored
  cfr-26-1.706-4-2024): a partner's "holdings" in irontax simulate, with the case's "varying_interests": {"method":
  "proration", "extraordinary_items": false} (the partners' agreement; without it the interim closing method
  applies), share every item by day with the calendar day convention (fed.pship.income 1.2.0). The interim closing
  method and extraordinary items are refused by name; guard fed.pship.guard.other_items 1.3.0 says so. Still open:
  special allocations and section 704(c), the interim closing method, the other Schedule K lines, the S corporation
  elections and the built-in gains tax pass-through.
  Part 7 done 2026-12-28: the S corporation elections to close the books (Instructions for Form 1120-S, Special
  Rules: a section 1377(a)(2) terminating election or a qualifying disposition election treats the year as two tax
  years, the first ending at the close of the election's date). In irontax simulate the case gives
  "closing_of_books" with the election, the date and the first part's facts; the second part is the year less the
  first, and each part is shared by day among its holders. A section 1377(a)(2) election needs a shareholder whose
  holdings end that day; with the excess net passive income tax it is refused by name. Guard
  fed.scorp.guard.other_items 1.3.0 now covers only the other Schedule K lines. Still open: special allocations and
  section 704(c), the interim closing method, the other Schedule K lines and the built-in gains tax pass-through.
  Part 8 done 2026-12-28: special allocations in irontax simulate: a partner's "allocations" give the partnership
  agreement's percentages for boxes 1, 2, 3, 5, 6a, 7, 8, 9a, 10 and 18a-18c (every partner, adding up to 100%;
  Instructions for Form 1065, How Income Is Shared Among Partners); qualified dividends follow box 6a, boxes 9b-9c
  follow box 9a, and the self-employment base follows box 1 (worksheet lines 3b and 4b are allocated like line 23).
  Guard fed.pship.guard.other_items 1.4.0 now names what stays open: an allocation without substantial economic
  effect (section 704(b)), section 704(c), and the section 706(d)(2) cash basis and 706(d)(3) tiered partnership
  rules with a varying interest. Still open: those, the interim closing method, the other Schedule K lines and the
  built-in gains tax pass-through.
  Part 9 done 2026-12-28: the interim closing method for one variation with the calendar day convention (Treas. Reg.
  1.706-4(a)(3)(vi)-(vii)): "varying_interests": {"method": "interim_closing", "convention": "calendar_day",
  "extraordinary_items": false, "date", "first_part_facts"} makes two segments, each a separate distributive share
  period (the second is the year less the first), with each partner's interest constant within a segment. Refused by
  name: more than one variation, the semi-monthly or monthly convention, and extraordinary items (guard
  fed.pship.guard.other_items 1.5.0). Still open: those, section 704(b) substantial economic effect, section 704(c),
  sections 706(d)(2)-(3), the other Schedule K lines and the built-in gains tax pass-through.
  Part 10 done 2026-12-28: the built-in gains tax pass-through (Instructions for Schedule D (Form 1120-S), line 23:
  the tax is a loss whose character follows the net recognized built-in gains that gave rise to it). New inputs
  scorp_big_short_term, scorp_big_long_term and scorp_big_ordinary give those gains; the short-term part reduces
  Schedule K line 7, the long-term part line 8a, and the ordinary part is a line 12 deduction in line 21 (fed.scorp.income
  1.1.0, fed.scorp.tax_and_payments 1.1.0). A section 1231 built-in gain, or collectibles or unrecaptured section 1250
  gain with a long-term part, abstain by name; with a closing of the books it is refused. Still open: special
  allocations without substantial economic effect (704(b)), section 704(c), the interim closing method beyond one
  variation, sections 706(d)(2)-(3) and the other Schedule K lines.
  Part 11 done 2026-12-28: charitable contributions on Schedule K (Form 1065 lines 13a-13b, Form 1120-S lines
  12a-12b), given by K-1 code (pship_k_contributions_a ... _g, scorp_k_contributions_a ... _g; fed.pship.income
  1.3.0, fed.scorp.income 1.2.0) and split into each owner's box 13 or box 12 code, which the owner's return takes
  through the basis limit to Pub. 526 Worksheet 2 (13.16 parts 21-22). Guards fed.pship.guard.other_items 1.6.0 and
  fed.scorp.guard.other_items 1.4.0 no longer name them. Still open: the other Schedule K lines and the items listed
  in part 10.
  Part 12 done 2026-12-28: investment interest expense on Schedule K (Form 1065 line 13c, Form 1120-S line 12c;
  pship_k_investment_interest, scorp_k_investment_interest; fed.pship.income 1.4.0, fed.scorp.income 1.3.0) split
  into each owner's box 13 or box 12 code H, which the owner's return takes to Form 4952 (13.16 part 24). Guards
  fed.pship.guard.other_items 1.7.0 and fed.scorp.guard.other_items 1.5.0 no longer name it.
  Part 13 done 2026-12-28: investment income and expenses on Schedule K (Form 1065 lines 20a-20b, Form 1120-S lines
  17a-17b; pship_k_investment_income/_expenses, scorp_k_investment_income/_expenses; fed.pship.income 1.5.0,
  fed.scorp.income 1.4.0) split into each owner's box 20 or box 17 codes A and B, which go to Form 4952 (13.16 part
  25). Guards fed.pship.guard.other_items 1.8.0 and fed.scorp.guard.other_items 1.6.0 updated.
  Part 14 done 2026-12-28: foreign taxes paid or accrued on Schedule K (Form 1065 line 21, Form 1120-S line 16f;
  pship_k_foreign_taxes, scorp_k_foreign_taxes; fed.pship.income 1.6.0, fed.scorp.income 1.5.0) split into each
  owner's box 21 or box 16 code F, which reduce the owner's basis (13.16 part 26). Guards fed.pship.guard.other_items
  1.9.0 and fed.scorp.guard.other_items 1.7.0 no longer name them. Schedules K-2 and K-3 are not prepared.
  Part 15 done 2026-12-28: other deductions related to royalty income on Schedule K (Form 1065 line 13e, Form 1120-S
  line 12e; pship_k_royalty_deductions, scorp_k_royalty_deductions; fed.pship.income 1.7.0, fed.scorp.income 1.6.0)
  split into each owner's box 13 or box 12 code I, which go on the owner's Schedule E line 19 (13.16 part 27). Guards
  fed.pship.guard.other_items 1.10.0 and fed.scorp.guard.other_items 1.8.0 now name only the other deductions.
  Part 16 done 2026-12-28: section 1256 contracts on Schedule K (Form 1065 line 11 and Form 1120-S line 10, other
  income of that type: the Form 6781 line 5 amount, as Form 6781's instructions direct; pship_k_section_1256,
  scorp_k_section_1256; fed.pship.income 1.8.0, fed.scorp.income 1.7.0) split into each owner's box 11 or box 10
  code C, which go on the owner's Form 6781 (13.16 part 29). Guards fed.pship.guard.other_items 1.11.0 and
  fed.scorp.guard.other_items 1.9.0 updated.
  Part 17 done 2026-12-28: a partnership's cancellation of debt reported on Form 1099-C (Schedule K line 11,
  pship_k_cancellation_of_debt; fed.pship.income 1.9.0) split into each partner's box 11 code E, which goes on the
  partner's Schedule 1 line 8c (13.16 part 30). Guard fed.pship.guard.other_items 1.12.0 updated.
  Part 18 done 2026-12-28: an S corporation's section 951A(a) and subpart F inclusions (Schedule K line 10 codes E
  and F, Instructions for Form 1120-S; scorp_k_section_951a_inclusion, scorp_k_subpart_f_inclusion; fed.scorp.income
  1.8.0) split into each shareholder's box 10 codes E and F, which go on Schedule 1 lines 8o and 8n (13.16 part 31).
  Guard fed.scorp.guard.other_items 1.10.0 updated.
  Part 19 done 2026-12-28: gambling gains and losses (Form 1065 line 11 and Form 1120-S line 10, code K;
  pship_k_gambling_gains/losses in fed.pship.income 1.10.0, scorp_k_gambling_gains/losses in fed.scorp.income 1.9.0)
  split into each owner's box 11 or box 10 code K, which go on Schedule 1 line 8b and Schedule A (13.16 part 32). The
  statement on whether the entity is in the trade or business of gambling is asked of each owner
  (gambling_trade_or_business). Guards fed.pship.guard.other_items 1.13.0 and fed.scorp.guard.other_items 1.11.0
  updated.
  Part 20 done 2026-12-28: involuntary conversions due to casualty or theft (Form 1065 line 11 and Form 1120-S line
  10, code B), given as the Form 4684 line 34 columns (pship_k_casualty_business_loss, _income_producing_loss and
  _gain in fed.pship.income 1.11.0; scorp_k_casualty_* in fed.scorp.income 1.10.0), split into each owner's box 11 or
  box 10 code B, which go on the owner's Form 4684 line 34 (13.16 part 33). An S corporation's code B is a net loss
  (a net gain is on its Form 4797 line 3): a shareholder K-1 whose gain is not less than its losses is refused.
  Guards fed.pship.guard.other_items 1.14.0 and fed.scorp.guard.other_items 1.12.0 updated.
  Part 21 done 2026-12-28: a partnership's non-portfolio capital gain (loss) (Form 1065 Schedule K line 11 code S;
  pship_k_nonportfolio_short_term and _long_term, signed, in fed.pship.income 1.12.0) split into each partner's box 11
  code S, which goes on Schedule D lines 5 and 12 (13.16 part 34). Guard fed.pship.guard.other_items 1.15.0 updated.
  An S corporation's code S stays under fed.scorp.guard.other_items: with a built-in gains tax, which of its capital
  gains the deemed loss reduces (lines 7, 8a or code S) is not settled by the stored instructions.
  Part 22 done 2026-12-28: AMT items, Form 1065 Schedule K lines 17a-17c and Form 1120-S lines 15a-15c (the
  post-1986 depreciation adjustment, adjusted gain or loss and depletion other than oil and gas; pship_k_amt_* in
  fed.pship.income 1.13.0, scorp_k_amt_* in fed.scorp.income 1.11.0, signed, stated as the entity figures them), split
  into each owner's box 17 or box 15 codes A-C, which go on Form 6251 (13.16 part 35). Guards
  fed.pship.guard.other_items 1.16.0 and fed.scorp.guard.other_items 1.13.0 updated (lines 17d-17f and 15d-15f stay
  guarded).
  Part 23 done 2026-12-28: a partner's distributions of other property (Form 1065 Schedule K line 19b, each
  partner's own, at the partnership's adjusted basis): the owner's property_distributions is box 19 code C, which
  reduces basis on worksheet line 8c (13.16 part 37); an S corporation owner is refused (its distributions are
  scorp_k_distributions).
  Part 24 done 2027-01-01: Form 1065 Schedule K lines 14b and 14c (Instructions for Form 1065, 2024-2026): the
  partnership's gross farming or fishing income and gross nonfarm income from self-employment (pship_k_gross_farming,
  pship_k_gross_nonfarm; fed.pship.income 1.14.0) go to each individual partner's box 14 codes B and C by share, not
  to a partner that is an estate, trust, corporation, exempt organization or IRA; a limited partner's share is
  refused by name (their distributive share is not self-employment income, which the instructions leave open).
  fed.pship.guard.other_items 1.17.0 no longer names them. Hand-worked tests in tests/test_flowthrough_line14bc.py.
  Part 25 done 2027-01-01: the entity's section 179 deduction, Form 1065 Schedule K line 12 and Form 1120-S Schedule
  K line 11 (Instructions for Form 1065 and Form 1120-S, 2024-2026: figured on the entity's Form 4562 Part I and
  passed through; pship_k_section_179 in fed.pship.income 1.15.0, scorp_k_section_179 in fed.scorp.income 1.12.0,
  as the entity figures it), split by share into each owner's box 12 or box 11, which the owner's return takes (13.16;
  a partner's K-1 with box 12 carries general_partner). Guards fed.pship.guard.other_items 1.18.0 and
  fed.scorp.guard.other_items 1.14.0 updated. Hand-worked tests in tests/test_flowthrough_section_179.py.
  Part 26 done 2027-01-01: other deductions code L, deductions related to portfolio income (other), Form 1065 line
  13e and Form 1120-S line 12e (pship_k_portfolio_deductions in fed.pship.income 1.16.0, scorp_k_portfolio_deductions
  in fed.scorp.income 1.13.0), split by share into each owner's box 13 or box 12 code L, which the owner's return
  takes (13.16; a 2026 individual's code L is refused there by name). Guards fed.pship.guard.other_items 1.19.0 and
  fed.scorp.guard.other_items 1.15.0 updated. Hand-worked tests in tests/test_flowthrough_portfolio_deductions.py.
  Part 27 done 2027-01-01: other deductions code AB, the penalty on early withdrawal of savings (Form 1065 line 13e,
  Form 1120-S line 12e; pship_k_early_withdrawal_penalty, scorp_k_early_withdrawal_penalty), and a partnership's code
  AE, deductions related to portfolio income (pship_k_portfolio_deductions_section_67), split by share into each
  owner's box 13 or box 12 (fed.pship.income 1.17.0, fed.scorp.income 1.14.0); the owner's return takes them (13.16).
  Guards fed.pship.guard.other_items 1.20.0 and fed.scorp.guard.other_items 1.16.0 updated. Hand-worked tests in
  tests/test_flowthrough_code_ab_ae.py.
  Part 28 done 2027-01-01: the entity's credits, Form 1065 Schedule K line 15 and Form 1120-S Schedule K line 13,
  given as the case's "k1_credits" by Schedule K-1 code (the box 15 or box 13 codes the owner's return takes, as the
  entity figures them) and split by share (Instructions for Form 1065, line 15a: "each partner's distributive share";
  Form 1120-S, line 13a: "each shareholder's pro rata share"); with special allocations or a closing of the books,
  refused by name. Guards fed.pship.guard.other_items 1.21.0 and fed.scorp.guard.other_items 1.17.0 updated.
  Hand-worked tests in tests/test_flowthrough_credits.py.
- [ ] 13.28 What 13.22 guards or refuses by name: Forms 941-X and 944-X COVID-era credit lines (qualified sick and
  family leave wages, the COBRA premium assistance credit), section 3509 rates, a mix of employer-share-only and
  both-share corrections on one line, and a prior-year nonadministrative Additional Medicare Tax correction (line 13);
  Forms 943-X and CT-1 X; wages exempt from social security and Medicare tax on Forms 941 and 944 (and an
  employer's family members in irontax payroll); Form 940 for an employer in American Samoa, Guam or the Northern
  Mariana Islands; and Schedule H with more than three line 17 rows
  Part 1 done 2026-12-27: Schedule H line 17 takes six rows. The instructions say to attach a statement in the line
  17 format when more space is needed, so rows 4-6 are figured like rows 1-3. The guard now covers more than six rows.
  Part 2 done 2026-12-27: section 3509 rates on Form 941-X lines 19-22 and Form 944-X lines 18-21, from the
  instructions: 1.5%, 7.44%, 1.74% and 0.18% of the wages when the required information returns were filed, 3.0%,
  8.68%, 2.03% and 0.36% when they weren't, with the two kinds of workers given separately.
  Part 3 done 2026-12-27: an employer's family members in irontax payroll (Pub. 15, section 3, Family Employees):
  "family" child_under_18, child_18_to_20, spouse or parent with "family_business" (the family member's own sole
  proprietorship, or for a child a partnership of the child's parents). A child under 18 is exempt from social
  security, Medicare and FUTA tax; a child of 18 to 20, a spouse or a parent from FUTA tax only. The pay stays on Form
  941 line 2 and W-2 box 1, the exempt payments go on Form 940 line 4. A corporation, another partnership or an estate
  is covered employment; a birthday in the year that changes the exemption is refused by name. Still open: other
  wages exempt from social security and Medicare tax (Form 941 line 4), the COVID-era Form 941-X lines, mixed
  corrections, Forms 943-X and CT-1 X, and Form 940 for AS, GU and MP.
  Part 4 done 2026-12-28: wages exempt from social security and Medicare tax in irontax payroll: a payment's
  fica_exempt (the class of employment in Pub. 15 section 15, whose table treats the two taxes together) stays on
  Form 941 line 2 and W-2 box 1 and is left out of lines 5a-5d and boxes 3-6; Form 941 line 4 (Form 944 line 3) is
  checked when none of a return's pay is subject to the taxes. Guard fed.f941.guard.other still reports exempt wages
  on a return stated line by line. Still open: the COVID-era Form 941-X lines, mixed corrections, Forms 943-X and
  CT-1 X, and Form 940 for AS, GU and MP.
  Part 5 done 2026-12-28: Form 943-X ("return": "943X", rule fed.f943x.return) from the February 2026 revision used
  for every open year: lines 6, 9 and 10 at 0.124, 0.029 and 0.009 (the employer-share-only rates 0.062 and 0.0145
  on a decrease), lines 11 and 12 copied, line 13 reversed, lines 16-19 at the section 3509 rates, line 20 and line
  25 with the amount owed or the credit. The instructions' wages-counted-twice examples are a source-proven
  benchmark case. COVID-era lines and mixed corrections are reported by guard fed.f943x.guard.other, a prior-year
  nonadministrative Additional Medicare Tax correction is refused by name, and a Form 943 return with corrections
  now points to Form 943-X. Still open: the COVID-era Forms 941-X, 943-X and 944-X lines, mixed corrections, Form
  CT-1 X and Form 940 for AS, GU and MP.
  Part 6 done 2026-12-28: Form CT-1 X ("return": "CT1X", rule fed.ct1x.return) from the April 2025 revision used
  for every open year: lines 6-17 at 0.062, 0.0145 and 0.009, lines 8 and 12 at the Tier 2 rates on Form CT-1 for
  the year corrected (13.1% and 4.9%), line 18 copied, line 21 and line 26 with the amount owed or the credit. The
  instructions' 2024 compensation-counted-twice examples are a source-proven benchmark case. The COVID-era lines are
  reported by guard fed.ct1x.guard.other; a prior-year nonadministrative Additional Medicare Tax correction (lines
  11 and 17) is refused by name. Still open: the COVID-era Forms 941-X, 943-X, 944-X and CT-1 X lines, mixed
  corrections, and Form 940 for AS, GU and MP.
  Part 7 done 2026-12-28: mixed employer-share corrections. The instructions say that when you correct both shares
  for some employees and only the employer share for others, you enter "the properly calculated amount" in column 4.
  A line's employer-share-only part of column 3 (f941x_line8_employer_only and the like on Form 941-X lines 8, 11 and
  12, Form 944-X lines 8, 11 and 12 and Form 943-X lines 6 and 9) is taken at 0.062 or 0.0145 and the rest at 0.124
  or 0.029, rounded once. The COVID-era lines are settled as outside the engine's years. They correct qualified sick
  and family leave wages and COBRA premium assistance reported on returns before 2024; the 2024-2026 Forms 941, 943,
  944 and CT-1 stored here have no such lines. The four guards now say so. The 944-X guard no longer names line 18
  (a section 3509 line) as a COBRA line, and the 941-X and 944-X guards no longer name the section 3509 lines.
  Still open: Form 940 for AS, GU and MP.
  Part 8 done 2026-12-28: Form 940 for AS, GU and MP in irontax payroll, from IRC 3306(c) and (j) (stored
  usc-26-3306-2023). For FUTA tax, "State" and "United States" include only the States, DC, Puerto Rico and the U.S.
  Virgin Islands. So service in these three territories is FUTA employment only when a U.S. citizen performs it for
  an American employer. When every payment is for service there and the employer says it is not an American
  employer ("american_employer": false), or it is one whose employees there are all "us_citizen": false, the result
  is "no Form 940" with the statute. The Forms 941 and W-2s are still figured. Still guarded by
  fed.f940.guard.territory, with a clearer message: FUTA employment there (a U.S. citizen for an American employer),
  pay also for service in a State, or a case that does not say. The Instructions for Form 940 and Pub. 15 do not
  say how payments for service in these territories go on Form 940 or which unemployment fund (if any) earns the
  credit; Pub. 80, the territory guide, is no longer published. That part is blocked on IRS guidance.
  Part 9 done 2026-12-31: prior-year nonadministrative errors in Additional Medicare Tax corrections (Forms 941-X and
  944-X line 13, 943-X line 10, CT-1 X lines 11 and 17; instructions stored for each): column 3 still corrects the
  wages, but only the part related to administrative errors is multiplied by 0.009 ("Don't multiply any wages and
  tips reported in column 3 that are related to nonadministrative errors"). All of column 3 nonadministrative
  (*_prior_year_nonadministrative) leaves column 4 blank; a mix gives the nonadministrative part
  (*_nonadministrative), which must have column 3's sign and not exceed it. Hand-worked tests from the 941-X
  examples (Xavier Black 243; Sophie Rose 0; both 47,000 less 20,000, 243) in tests/test_form_941x.py and the 943-X,
  944-X and CT-1 X tests. This replaces the refusals by name.
- [ ] 13.29 What 13.26 leaves stated or refuses by name: Form 720 IRS No. 79 (other fuels), Nos. 51 and 117 (credit
  recaptures at the rate used for the credit), No. 142 (designated drugs) and No. 150 (stock repurchases, Form 7208);
  Schedule A (the semimonthly liability record), Schedule C claims and Schedule T (two-party exchange gallons); Form
  6627 Part III (imported chemical substances); the floor stocks tax when one kind of ODC is held below its amount
  beside one that meets it; and Form 8849 claims (Schedules 1-8)
  Part 1 done 2026-12-27: IRS No. 150 is figured from Form 7208 (rule fed.excise.form_7208: line 10 = line 3 less
  lines 5e, 8 and 9d, no tax when line 3 is $1 million or less; line 11 at 1% under IRC 4501(a)). An applicable
  specified affiliate and repurchases of stock of an applicable foreign corporation or covered surrogate foreign
  corporation are refused. The rest of this item is open.
  Part 2 done 2026-12-27: IRS No. 79 (other fuels) at the table rate for each of its seven fuels, No. 51 (second
  generation biofuel, $1.01 a gallon) and No. 117 (biodiesel, agri-biodiesel and renewable diesel, $1.00 a gallon
  plus $.10 for small agri-biodiesel producer gallons). No. 117 for 2026 is refused: the June 2026 instructions say
  only that the rate is the one used to figure the credit. Still open: No. 142, No. 117 for 2026, Schedules A, C and
  T, Form 6627 Part III, the mixed floor stocks case, Form 7208's special rules and Form 8849.
  Part 3 done 2026-12-27: IRS No. 142 under IRC 5000D(a) and (d): the tax T with T / (T + price) equal to 65%, 75%,
  85% or 95% by the day of the noncompliance period (price x p / (1 - p)); which sales are taxable is given.
  Part 4 done 2026-12-28: Schedule C claims from a fuel_claims list (irontax.excise_claims, rule
  fed.excise.schedule_c_claim): lines 1-10 at the claim rate printed on each line of the year's revision, line 6 with
  type of use 5 at the instructions' bus rates (the instructions' $805.62 LPG example is a source-proven benchmark
  case), type of use checked on the lines whose allowable uses the instructions list, and the minimum claims ($750
  for lines 1-6 with 14b-14d, $200 for lines 7-9, $100 for lines 8-9, $200 for lines 10-11) refused by name when
  not met. The lines whose rate the form marks to see the instructions (2a-2c, 4f, 5b, 5d, 9c, 9e, 11a, 11b, which
  the instructions do not give) and line 14 (and the 2024 lines 12-13) take their amount as stated. Claims on a
  return with no Part I or II liability are refused, and claims alone now start the Form 720 work (before, a
  stated ex_claims with nothing else figured nothing). Still open: Schedules A and T, Form 6627 Part III, the mixed
  floor stocks case, Form 7208's special rules, No. 117 for 2026 and Form 8849.
  Part 5 done 2026-12-28: Form 8849 with Schedule 1, Nontaxable Use of Fuels ("return": "8849" with the same
  fuel_claims list; irontax.excise_claims.prepare_8849, rules fed.f8849.schedule_1_claim and fed.f8849.return), from
  Schedule 1 (Rev. May 2020, its instructions printed with it) and Form 8849 (Rev. May 2026). Every line 1a-8b is
  figured at the rate printed on Schedule 1, including the lines that Form 720 marks to see the instructions; line
  6 or 7a with type of use 5 uses the bus rates ($.124 on 7a). Types of use are checked against the allowable uses
  in the instructions. The total refund goes to line 1a and must be at least $750; a smaller claim is refused by name
  as an annual claim (Form 4136). The instructions' $805.62 LPG bus example is a source-proven benchmark case.
  Schedules 2, 3, 5, 6 and 8 are reported by guard fed.f8849.guard.other. Still open: Schedules A and T, Form 6627
  Part III, the mixed floor stocks case, Form 7208's special rules, No. 117 for 2026 and Form 8849 Schedules 2, 3,
  5, 6 and 8.
  Part 6 done 2026-12-28: Form 8849 Schedules 2 (sales by registered ultimate vendors, Rev. December 2020) and 8
  (registered credit card issuers, October 2006, the posted revision), chosen with "form_8849_schedule": 2 or 8
  (rules fed.f8849.schedule_2_claim and fed.f8849.schedule_8_claim). Each line is figured at the rate printed on the
  schedule, with type_of_use checked on Schedule 2 lines 3d-3f. Schedule 2's minimums are checked by fuel: $200 for
  lines 1-3 with a diesel claim, $100 for lines 2-3 with a kerosene claim, $200 for lines 4-5. Schedule 8 must total
  $200. Form 8849 line 1a takes the one schedule attached; more than one is refused, since each is filed with its own
  Form 8849. Still open: Schedules A and T, Form 6627 Part III, the mixed floor stocks case, Form 7208's special
  rules, No. 117 for 2026 and Form 8849 Schedules 3, 5 and 6.
  Part 7 done 2026-12-28: Form 6627 Part III (imported chemical substances, IRS No. 17) from an imported_substances
  list (irontax.form6627, rule fed.excise.imported_substance). A substance is figured in one of three ways:
  tons x conversion factor x the Part II rate for each taxable chemical used to make it; tons x the IRS-provided
  rate per ton, which the claimant states and the fact's source names as stated; or 10% of the appraised entry
  value. The IRS-provided rates in the instructions' Table of Taxable Imported Chemical Substances are not held: the
  stored text lists the substances, rates and dates as separate columns, so no excerpt can tie a rate to its
  substance. Form 720 Part I line 1 now adds IRS No. 17 (ex_imported_substances_tax), which before was stated in
  ex_other_part1. Still open: Schedules A and T, the mixed floor stocks case, Form 7208's special rules, No. 117 for
  2026 and Form 8849 Schedules 3, 5 and 6.
  Part 8 done 2026-12-28: the mixed floor stocks case. Under 26 CFR 52.4682-4(e)(5) (stored from the April 1, 2024
  CFR), holding one kind of ODC at its amount makes the holder liable. Example 5 then taxes every ODC held, including
  a kind below its own amount: "Nevertheless, tax is imposed on both". Part VI line 4 is now figured in that case
  instead of refused (rule fed.excise.odc_floor_stocks 1.1.0, authority reg-52.4682-4-e). Still open: Schedules A
  and T, Form 7208's special rules, No. 117 for 2026 and Form 8849 Schedules 3, 5 and 6.
  Part 9 done 2026-12-28: Form 8849 Schedule 3 (certain fuel mixtures and the alternative fuel credit, Rev. January
  2023), "form_8849_schedule": 3 (rule fed.f8849.schedule_3_claim): lines 2a-2c at $1.00 and 3a-3i at $.50, the $200
  minimum for lines 2 and 3 unless "filed_electronically": true. Line 3d (liquefied hydrogen, before 2023 only) and
  line 2d (sustainable aviation fuel mixtures: no rate printed on the schedule or in its instructions) are refused by
  name. 2025 and 2026 claims are refused: the December 2025 Form 720 instructions say the section 6426 credits
  "expired for sales, uses, or removals after 2024" (authority i720-6426-expired). Still open: Schedules A and T,
  Form 7208's special rules, No. 117 for 2026, Form 8849 Schedules 5 and 6 and Schedule 3 line 2d.
  Part 10 done 2026-12-28: Form 8849 Schedule 5 (section 4081(e) and 6435 claims, Rev. May 2026, and its
  instructions), "form_8849_schedule": 5 (rule fed.f8849.schedule_5_claim). Each entry is one second tax paid or one
  dyed fuel removal, with its date. Its tax is figured on the gallons at the Form 720 rate for the line's fuel: IRS
  Nos. 62, 14, 60, 35, 104, 69 and 77, with lines 9 and 10 at the diesel and kerosene rates. Line 6 covers several
  fuels, so it takes the tax paid as stated. Part I adds the entries by line. One type of claim per schedule;
  lines 9 and 10 only for removals from December 31, 2025. Both of the instructions' examples ($1,840.00 gasoline,
  $1,220.00 dyed diesel) are source-proven benchmark cases. Still open: Schedules A and T, Form 7208's special
  rules, No. 117 for 2026, Form 8849 Schedule 6 and Schedule 3 line 2d.
  Part 11 done 2026-12-28: Form 8849 Schedule 6 (other claims, Rev. August 2013, with the June 2026 instructions),
  "form_8849_schedule": 6 (rule fed.f8849.schedule_6_claim). A claim for a tax in the instructions' Tax and CRN
  chart, or on Forms 2290 (CRN 365), 730 (368) or 11-C (367), is the refund the claimant figured and states. CRN
  310 (diesel-water fuel emulsion blending) is figured at $.046 a gallon, at least $750. CRN 475 (the remittance
  transfer tax) is only for 2026. Every Form 8849 schedule is now figured, so guard fed.f8849.guard.other is
  retired. Refused by name: Schedule 3 line 2d (no rate printed) and a Schedule 6 beside another schedule (the CRN
  310 minimum met with a Schedule 1 claim). Still open: Schedules A and T, Form 7208's special rules and No. 117 for
  2026.
  Part 12 done 2026-12-28: Form 7208's special rules (rule fed.excise.form_7208 1.1.0), from the June 2024
  instructions (stored from the IRS prior-revision archive, for 2024) and the December 2025 instructions. For an
  applicable specified affiliate, the $1 million threshold is measured on all such affiliates' repurchases together
  (sr_other_affiliates_line3, the attachment). An applicable specified affiliate or an expatriated entity enters -0-
  on lines 9b and 9c, so a nonzero sr_line9b_9c is refused. Line 4 Yes needs the filer to be one of the two. Line 10
  and line 11 are then figured as for a covered corporation. Still open: Schedules A and T and No. 117 for 2026.
  Part 13 done 2026-12-28: Form 720 Schedules A and T (new rule fed.excise.form_720_schedules_a_t, 2024-2026, from
  each year's Form 720 and instructions). Schedule A adds the semimonthly boxes into lines 1(b) (regular method, A-G)
  and 2(b) (alternative method, M-S); alternative method boxes on a return with none of IRS Nos. 22, 26, 28 and 27
  are refused. Schedule T reports gallons received or delivered in two-party exchanges; gallons received beyond the
  Form 720 line that must include them (IRS Nos. 60, 35/69/77/111, 62, 14) are refused. Which semimonthly period a
  liability falls in is the filer's record. Still open: No. 117 for 2026 (rate not published) and Schedule 3
  (Form 8849) line 2d (no printed rate).
- [ ] 13.30 What 13.15 still refuses by name: section 453A interest on section 1250 property (the 25% rate on
  unrecaptured gain) and for 2026 (waits on the December 2026 underpayment rate, 12.19); several section 197
  intangibles disposed of in one transaction and a loss on one while others from the same transaction are kept
  (section 197(f)(1)); Form 6252 reduced selling prices, contingent payments and line 25 recapture; and Form 8824
  exchanges with a section 121 exclusion, an installment note or additional depreciation
  Part 1 done 2026-12-27: section 453A interest for 2026, at the December 2026 underpayment rate of 7% from
  Rev. Rul. 2026-15, with the method quoted from IRC 453A(c) (Publication 537 for 2026 is not stored). The rest of
  this item is open.
  Part 2 done 2026-12-27: a Form 6252 selling price reduced after the year of sale (2024-2025), from Pub. 537's
  Selling Price Reduced and Worksheet B: the new gross profit percentage is (reduced price - line 13 - income reported
  before the reduction) / the installments still due, kept to 10 places (line 19 is "rounded to at least 4 digits"),
  and the contract price falls by the reduction. Pub. 537's example is a source-proven benchmark case ($7,000 of each
  $15,000). Refused by name: 2026 (no Publication 537 stored), and a reduction with a related party, section 1250
  property, a home exclusion, the pledge rule or section 453A interest.
  Part 3 done 2026-12-27: Form 6252 line 25 (2024-2026): the section 1252, 1254 or 1255 recapture not yet reported
  (and pre-June 7, 1984 section 1245/1250 recapture), at most line 24, to Form 4797 line 15; next_year carries the
  excess. Line 26 is line 24 less line 25. With a related party, section 1250 property, a reduced price or section
  453A interest it is refused. Still open here: section 453A interest on section 1250 property, section 197(f)(1),
  contingent payments and the Form 8824 combinations.
  Part 4 done 2026-12-27: Form 8824 for a former main home now wholly business or investment property (2024-2026,
  Instructions for Form 8824, Property Used as Home): section_121_exclusion makes line 20 the smaller of line 15 less
  the exclusion or line 19 and adds the exclusion back on line 25. Refused by name: a property used partly as a home
  (two worksheets), and an exclusion with a related party, other property given, section 1245 depreciation, or
  depreciation when line 20 is more than zero. Installment notes and additional depreciation stay refused.
  Part 5 done 2026-12-27: Form 8824 with additional depreciation on section 1250 property (2024-2026): line 21 is the
  instructions' section 1250 rule (the smaller of the recapture a sale would have had or the larger of line 20 or that
  recapture less the FMV of the section 1250 property received), figured by form4797.section_1250_d4, which also
  gives the unrecaptured section 1250 gain (section 1(h)(6)) and the additional depreciation carried to the property
  received. Refused with section 1245 depreciation, a section 121 exclusion or a holding of 1 year or less. Still open
  here: section 453A interest on section 1250 property, section 197(f)(1), Form 6252 contingent payments, and Form
  8824 installment notes and a property used partly as a home.
  Part 6 done 2026-12-28: section 453A interest on section 1250 property: the unrecaptured section 1250 gain still
  deferred (the unrecaptured gain less what has been reported, which is reported first) is priced at 25% and the
  rest at 20% (IRC 453A(c)(3), with the section 1(h) rates for gain that will be long-term capital gain;
  fed.ind.section_453a_interest 1.2.0). Still open: section 197(f)(1), Form 6252 contingent payments, and Form 8824
  installment notes and a property used partly as a home.
  Part 7 done 2026-12-29: section 197(f)(1) (2024-2025): a loss on an intangible sold while others from the same
  transaction (asset key transaction) are kept is not recognized (row loss_not_recognized, no Form 4797 sale); it
  increases each retained intangible's basis by the loss times its adjusted basis over theirs (Regulations section
  1.197-2(g)(1)(i)(A), stored as cfr-26-1.197-2-2024), amortized ratably over the rest of the 15-year period from the
  month of the sale (1.197-2(f)(2)(i), whose text covers any amount added to basis; it is headed contingent amounts),
  carried to next year as basis_increases. Refused by name: retained intangibles not given, with different
  amortization periods or earlier increases (their adjusted bases on the date are not figured), fully amortized, and
  the later sale of an intangible with a basis increase. Rev. Proc. 2005-14 (IRB 2005-7) was read for the property
  used partly as a home: the Form 8824 worksheet steps for the home part do not reproduce its replacement-residence
  basis (Example 6), so that stays refused. Still open: Form 6252 contingent payments, Form 8824 installment notes and
  a property used partly as a home.
  Part 8 done 2026-12-29: Form 8824 with an installment note (2024-2026): the note's face is other property on line
  15, and the recognized gain goes to Form 6252 instead of line 22's form (Instructions for Form 8824, line 22: "see
  section 453(f)(6)"; IRC 453(f)(6) stored as usc-26-453-2023; Pub. 537, Like-Kind Exchange): the selling price
  includes the like-kind FMV, the contract price is reduced by it, the gross profit by the postponed gain (line 24),
  and the like-kind property is not a payment. The sale carries to next year on Form 6252. Pub. 537's 2025 example is
  a test (75%; 75,000 and 525,000 later). Refused by name: with a related party, a section 121 exclusion, several
  properties received, other property given, liabilities, cash paid, exchange expenses or depreciation. Still open:
  Form 6252 contingent payments and a property used partly as a home.
  Part 9 done 2026-12-29: Form 6252 contingent payment sales with a stated maximum selling price (2024-2026): the
  maximum is the selling price on line 5 (Form 6252 instructions, line 5; Temporary Regulations section
  15a.453-1(c)(2)(i), stored as cfr-26-15a.453-1-2024), asked with adequate_stated_interest and maximum_reduced; the
  regulation's Examples (1) and (2) are tests (gross profit ratio 9/10, 90,000 of 100,000). Refused by name: no stated
  maximum (the fixed-period and 15-year basis recovery of (c)(3) and (c)(4)), interest not stated at or above the test
  rate in addition to the price ((c)(2)(ii)), a reduced maximum (the recomputed ratio), a related party and a reduced
  price. Still open: those contingent sales and a property used partly as a home.
  Part 10 done 2026-12-29: contingent payment sales with no stated maximum selling price (Form 6252 instructions, line
  5: a schedule shows the gain, the taxable part on line 24): the basis with selling expenses is recovered in equal
  annual increments over the fixed payment period, an unrecovered part carried to the next year (Temporary Regulations
  section 15a.453-1(c)(3)), or with no fixed period over 15 years from the sale, the unrecovered part reallocated in
  level amounts over the rest of the term and carried on after it ((c)(4)); the basis recovered rolls forward (next
  year). The regulation's Examples (1) and (2) are tests (gain 300,000 and 1,100,000; 900,000 then 400,000). Refused by
  name: depreciable property, debt assumed, a home exclusion, a like-kind exchange, the pledge rule, section 453A
  interest, line 25 recapture, a related party, a varying arithmetic component, a loss in the final payment year and
  payments after the fixed period. Still open: those, the other contingent sales and a property used partly as a
  home.
  Part 11 done 2026-12-30: a property used partly as a home. A main home with a business or rental part within the
  dwelling unit (a home office, a rented spare bedroom) is one sale (home_office_within_dwelling, property_type
  capital): the gain is not allocated, but the gain equal to the depreciation after May 6, 1997 can't be excluded
  (excluded_home_gain at most line 14 less the depreciation), and that depreciation is unrecaptured section 1250 gain
  reported first from each payment, on the Unrecaptured Section 1250 Gain Worksheet line 12 (Pub. 523 2024-2026
  stored, records p523-YYYY; Instructions for Schedule D, line 12 installment sales). A separate business or rental
  part (a duplex's other unit) is a sale of its own, given as another installment sale. Refused by name: home office
  depreciation other than straight-line. Hand-worked tests in tests/test_form_6252_home_office.py (line 19 0.1154;
  2025 6,000.80 all unrecaptured, regular tax 5,975; 2026 3,999.20 of 6,000.80). Still open: the contingent sales
  and the other refusals listed above.
  Part 12 done 2026-12-30: a contingent payment sale whose stated maximum selling price is reduced after the year of
  sale (Temporary Regulations section 15a.453-1(c)(2)(i)): contingent_payments adds reduced_maximum and prior_income,
  and line 19 is recomputed for this year's payments as (reduced maximum - line 13 - gain reported earlier) / (reduced
  maximum - payments of earlier years), a percentage to 5 decimal places as in the regulation; next_year carries the
  gain reported. The arithmetic of (c)(2)(iii) Example (2) is the test (60.38175%, 3,622,905 of 6,000,000; 57.18176%,
  4,704,343 of 8,227,000). Refused by name: a reduction leaving a loss (Example (5)), debt assumed, depreciation, a
  home exclusion, a like-kind exchange, the pledge rule, section 453A interest and line 25 recapture. Still open: the
  price-interest recomputation rule ((c)(2)(ii), section 483 interest components), the other contingent refusals
  above, section 197(f)(1) and Form 8824 with depreciation.
  Part 13 done 2026-12-30: the sale of a section 197 intangible whose basis was increased under section 197(f)(1)
  (irontax.form4562): its basis increases are in its cost and their amortization before this year (ratably by month
  from each increase's month, Regulations section 1.197-2(f)(2)(i)) in its depreciation, as section 1245 property.
  Hand-worked test in tests/test_section_197_sale.py (cost 37,710, depreciation 4,740, gain 7,030). Still open from
  197(f)(1): several intangibles sold in one transaction, and retained intangibles with different periods or earlier
  increases.
  Part 14 done 2026-12-31: several section 197 intangibles disposed of in one transaction or series of related
  transactions (disposed.sale, a shared label) are treated as one section 1245 property (26 U.S.C. 1245(b)(8)(A),
  usc-26-1245-2023): one Form 4797 sale with their prices, costs and amortization added; one whose adjusted basis
  exceeds its price stays a separate sale (1245(b)(8)(B)). Hand-worked test in tests/test_section_197_sale.py (price
  33,000, cost 27,000, depreciation 3,150; the covenant sold at a loss apart). Refused by name: such a group held
  one year or less, sold on different dates or with different net investment income answers. Still open: retained
  intangibles with different periods or earlier increases.
  Part 15 done 2026-12-31: a loss not recognized with retained intangibles placed in service in different months or
  with earlier basis increases: each takes the loss by its adjusted basis on the date of the disposition
  (adjusted_basis_on_disposition, the filer's figure, checked against cost plus increases; Regulations section
  1.197-2(g)(1)(i)(A)(2)), amortized over the rest of its own 15-year period (1.197-2(f)(2)(i)). Hand-worked test in
  tests/test_section_197_sale.py (shares 7,383.87 and 3,516.13 over 129 and 147 months). Refused by name: a second
  loss not recognized in one year on the same transaction's intangibles, and fully amortized retained intangibles.
  Part 16 done 2027-01-01: a passenger automobile past its recovery period, which Form 4562 refused by name (Pub.
  946, Deductions After the Recovery Period, quoted in p946-2024/2025-autos-after-recovery). Each year it deducts the
  lesser of the limit for later years or its unrecovered basis, times the business-use share, and the unrecovered
  basis goes down by the full amount (the publication's 60% example). The filer states unrecovered_basis, because
  the publication's definition ("as if ... the passenger automobile limits had not applied") conflicts with its own
  example; the carryforward then rolls it. Hand-worked tests in tests/test_auto_after_recovery.py (5,760; 3,456 at
  60%; the last 3,000). Refused by name: the sale of such an automobile.
- [x] 13.31 Farm income: Schedule F (Form 1040), Schedule J farm income averaging, the farm optional method (Schedule SE
  Part II), CRP payments on Schedule SE line 1b and Form 2210-F (farmers and fishers)
  Part 1 done 2026-12-29: Schedule F line 34 (stated, as Schedule C line 31 is) on Schedule 1 line 6 and Schedule SE
  line 1a (Instructions for Schedule F, 2024-2026, stored), and with Schedule C wherever self-employment earnings
  count: EIC, Form 2441 and IRA compensation, QBI, the Form 461 business losses, the California EITC, and with two
  Schedules SE the spouse's part (spouse_schedule_f_net_profit). New rule fed.ind.schedule_f. Refused by name: no
  material participation (line E, Form 8582), a loss not all at risk (line 36b, Form 6198), CRP payments with social
  security benefits (Schedule SE line 1b) and the self-employed plan worksheet with farm earnings. Form 2210-F stays
  refused by name (farmer_or_fisherman_2210f). Still open: Schedule J, the optional method, line 1b and Form 2210-F.
  Part 2 done 2026-12-29: Schedule SE line 1b, taxable CRP payments received while receiving social security
  retirement or disability benefits (se_crp_payments, subtracted from line 1a), and lines 5a-5b, church employee
  income (times 92.35%, 0 under $100, added to line 4c on line 6), 2024-2026 (fed.ind.se_tax 1.5.0). With two
  Schedules SE either is refused by name. Still open: Schedule J, the optional methods and Form 2210-F.
  Gap closed 2026-12-29: CRP payments on Schedule SE line 1b stayed in earned income; EIC Worksheet B line 1a is
  Schedule SE line 3 ("1a. Enter the amount from Schedule SE, Part I, line 3."), so they now come out of the earned
  income of the EIC, Schedule 8812, Form 2441, IRA compensation and the California EITC.
  Corrected 2026-12-30: FTB 3514 Worksheet 3 takes farm income from federal Schedule 1 line 6 ("Farm income or
  (loss). Enter the amount from federal Schedule 1 (Form 1040), line 6."), and the Standard Deduction Worksheet for
  Dependents counts Schedule 1 line 6 too, so CRP payments stay in the California EITC and in the dependent standard
  deduction (new output dependent_earned_income, also used for California's dependent figures).
  Part 3 done 2026-12-30: Schedule SE Part II, the optional methods, 2024-2026 (fed.ind.se_tax 1.6.0). The farm
  optional method skips lines 1a-1b and enters two-thirds of gross farm income, up to line 14, on line 15; the
  nonfarm optional method skips line 2 and enters two-thirds of gross nonfarm income, up to line 16, on line 17;
  lines 4b-4c follow. Each method's conditions (gross and net limits, 72.189%, 2 of 3 prior years, five uses, line 17
  not less than the actual nonfarm net earnings) are checked and an ineligible election is refused by name. Earned
  income follows: EIC Worksheet B and Form 2441 use Schedule SE lines 3 and 4b; the Schedule 8812 Earned Income
  Worksheet line 2e is the smaller of the farm profit and line 15. Refused by name with an optional method: two
  Schedules SE, partnership box 14 code A earnings, IRA compensation, Form 7206 and the self-employed plan worksheet.
  Part 4 done 2026-12-30: Schedule J (Form 1040), income averaging, 2024-2026 (fed.ind.schedule_j), as an election
  (schedule_j_elected). Base-year taxable incomes and taxes are stated as lines 5, 9, 13 and 19-21 say; lines 8, 12
  and 16 use the base years' Tax Rate Schedules printed in the instructions (2021-2025, checked against their printed
  base amounts) for each base year's filing status; line 4 uses the Tax Table or Tax Computation Worksheet. Line 23
  is the regular tax on Form 1040 line 16, and Form 6251 line 10 uses the tax figured without it (Instructions for
  Form 6251). The 2025 instructions misprint the 2023 married-filing-jointly base at $190,750 as 32,528.00 (32,580.00
  in the 2024 and 2026 instructions and by the brackets); the rates are applied. Refused by name: net capital gain in
  the elected farm income (lines 2b-2c), this year's or a base year's Qualified Dividends and Capital Gain, Schedule D
  or Foreign Earned Income Tax Worksheet, Form 8615, and Form 1062. Still open: those Schedule J worksheets and Form
  2210-F.
  Part 5 done 2026-12-30: Form 2210-F, 2024 and 2025 (fed.ind.form_2210f and fed.ind.form_2210f_penalty), replacing
  the farmer_or_fisherman_2210f refusal: lines 1-4 and 8 are Form 2210's; the required annual payment is the smaller
  of 66 2/3% (0.667) of this year's tax and 100% of the prior-year tax (line 7 alone without a 12-month prior-year
  return), due January 15; no penalty when the return is filed and the tax paid by the March date in the
  instructions (form_2210f_filed_by_march_1); line 16 = line 13 x line 15 days (90 to April 15 unless stated) / 365
  x 0.07. 2026: 0 when Form 2210 line 4 or line 7 is under $1,000, otherwise refused by name until the 2026 Form
  2210-F is published. 13.31 is ticked; what it still refuses by name moves to 13.32.
- [ ] 13.32 What 13.31 refuses by name: Schedule J with net capital gain in the elected farm income (lines 2b-2c), or
  with this year's or a base year's Qualified Dividends and Capital Gain, Schedule D or Foreign Earned Income Tax
  Worksheet, Form 8615 or Form 1062; Schedule F without material participation (Form 8582) or with a loss not all at
  risk (Form 6198); the self-employed plan worksheet with farm earnings; the Schedule SE optional methods with two
  Schedules SE, partnership box 14 code A earnings, IRA compensation or Form 7206; a Form 2210-F waiver (box A); and
  the 2026 Form 2210-F (12.19)
  Part 1 done 2026-12-30: penalty waiver requests (form_2210_waiver), for Form 2210 and Form 2210-F alike: Form 2210
  box A (form_2210_waiver_entire) leaves the penalty unfigured and line 38 at 0 ("you aren't required to figure the
  amount of penalty to be waived"); Form 2210 box B and Form 2210-F box A subtract the amount asked to be waived
  (form_2210_waiver_amount) from the penalty figured without it (estimated_tax_penalty_before_waiver).
  Part 2 done 2026-12-30: the self-employed plan Deduction Worksheet (Pub. 560) with a farm: step 1 is Schedule F
  line 34 less any Schedule SE line 1b CRP payments (fed.ind.self_employed_plan 1.2.0). A plan with both a Schedule C
  and a Schedule F stays refused by name (step 1 is the net profit of the business that has the plan).
  Part 3 done 2026-12-30: a farm loss with some investment not at risk (Schedule F box 36b) goes through Form 6198
  (fed.ind.schedule_f 1.2.0): line 10b is the simplified amount at risk (line 6, not below zero, plus line 7 less
  line 9), line 20 the larger of line 10b and a stated Part III line 19b, and line 34 the smaller of the loss and line
  20; the rest is schedule_f_at_risk_carryforward, a deduction allocable to the farm next year (Instructions for
  Schedule F, line 36). New issue fed.ind.schedule_f reports both. The spouse's part of such a loss on a second
  Schedule SE is refused by name. Checked for Schedule J line 4 with net capital gain in the elected farm income:
  neither the Schedule J instructions, Pub. 225 (2026; stored as irs-p225-2026) nor Treas. Reg. 1.1301-1 (stored as
  cfr-26-1.1301-1-2024) says how the election-year Qualified Dividends and Capital Gain Tax Worksheet treats line 2b,
  so it stays refused.
  Part 4 done 2026-12-30: a farm raises the issues a Schedule C does: self-employment tax and the QBI deduction
  (schedule_f_net_profit != 0) and, for a loss, the net operating loss (Form 172 already starts from AGI, which
  includes line 34). Schedule F now counts as a trade or business for the QBI deduction (irontax.pipeline): with a
  Schedule C (or a K-1 business) it sets qbi_multiple_businesses, so above the threshold Form 8995-A is refused by
  name instead of using one business's W-2 wages for both; state qbi_multiple_businesses false when they are
  aggregated (Regulations section 1.199A-4).
  Part 5 done 2026-12-30: Form 7206 with a Schedule SE optional method: lines 4 and 5 take the business's Schedule SE
  line 4b amount instead of its net profit, as the form's footnote says (fed.ind.form_7206 1.2.0; the refusal is
  lifted from se_tax_deduction_one_schedule, fed.ind.se_tax 1.6.2). The self-employed plan worksheet keeps it.
  Still refused by name in 13.32: a passive farm (Schedule F without material participation needs line 34 to join
  Form 8582, whose modified AGI excludes it, so line 34 can't be figured before Form 8582 as it is now); Schedule J
  with net capital gain in the elected farm income or with this year's or a base year's Qualified Dividends and
  Capital Gain, Schedule D or Foreign Earned Income Tax Worksheet, Form 8615 or Form 1062; the optional methods with
  two Schedules SE, partnership box 14 code A earnings, IRA compensation or the self-employed plan worksheet; a plan
  with both a Schedule C and a Schedule F; and the 2026 Form 2210-F (12.19).
  Part 6 done 2026-12-30: partnership box 20 code AN with farm_income_averaging true is no longer refused ("Schedule J
  is not figured", 13.16 part 48): the return elects Schedule J (schedule_j_elected, computed by irontax.pipeline;
  stated false is a conflict) and the partner's share is part of the stated elected farm income on line 2a
  (sj_elected_farm_income), which the code's statement serves ("See section 1301").
  Part 7 done 2026-12-30: Schedule J line 4 with this year's Qualified Dividends and Capital Gain Tax Worksheet ("Figure
  the tax on the amount on line 3 using: ... or Qualified Dividends and Capital Gain Tax Worksheet", 2024-2026): the
  worksheet runs with Schedule J line 3 on its line 1 (fed.ind.regular_tax steps sjqd_line5-25, 1.10.0). The elected
  farm income has no net capital gain here (line 2b stays refused), so the dividends and gains are as reported. Still
  refused: line 2b, the Schedule D Tax Worksheet, the Foreign Earned Income Tax Worksheet, Form 8615 and Form 1062
  with Schedule J, and base years that used a preferential-rate worksheet.
  Part 8 done 2026-12-30: Schedule J line 4 with this year's Schedule D Tax Worksheet ("The Schedule D Tax Worksheet
  in the 2025 Instructions for Schedule D", 2024-2026): the worksheet runs with Schedule J line 3 on its line 1
  (fed.ind.regular_tax 1.16.0, steps sjsd_l14-l47; fed.ind.schedule_j 1.2.0). Hand-worked test: line 4 6,500, line 23
  10,061.50, 13,195 without Schedule J. Fixed with it: the Form 8582-CR copies of the worksheet (lines 6, 15 and 35,
  13.16 part 75) used the return's own line 32 for lines 33, 39 and 42; each copy now has its own line 32, which
  matters in the 20% bracket (new tests: line 6 = 8,000 at taxable income 555,250; line 35 = 8,792.50 at 535,250).
  Still refused: line 2b, the Foreign Earned Income Tax Worksheet, Form 8615 and Form 1062 with Schedule J, and base
  years that used a preferential-rate worksheet.
  Part 9 done 2026-12-30: Schedule J base years with qualified dividends or capital gain (fed.ind.schedule_j 1.3.0,
  2024-2026): lines 8, 12 and 16 use the instructions' base-year Qualified Dividends and Capital Gain Tax Worksheets
  (lines 1-27, each base year's printed 0% and 15% limits and its Tax Rate Schedules; new records
  i1040sj-YYYY-base-qdcg). With sj_base_years_preferential each base year's qualified dividends (line 2), capital gain
  (line 3) and Form 4952 line 4g (line 5) are asked. Hand-worked test (2025: lines 8, 12 and 16 = 2,794.50, 1,580 and
  6,514.25; line 23 8,185.75). Refused by name now: a base year that needs the Schedule D Tax Worksheet
  (sj_base_years_schedule_d_worksheet) or Form 2555 (sj_base_years_form_2555). Still refused: line 2b, the Foreign
  Earned Income Tax Worksheet, Form 8615 and Form 1062 with Schedule J.
  Part 10 done 2026-12-30: Form 1062 with Schedule J (2026; fed.ind.form_1062 1.1.0): line 9 ("Calculate your
  regular income tax using line 8 as the taxable income") is Schedule J refigured with Form 1062 line 8 as its line 1:
  line 3 is line 8 less the elected farm income, line 4 the tax on it by the return's method (a Qualified Dividends and
  Capital Gain Tax Worksheet copy, rj_l5-l25), lines 8, 12, 16 and 22 unchanged, and the other line 16 taxes carried.
  The section 1062 gain is taken as outside the elected farm income: Treas. Reg. 1.1301-1(b)(1)(ii)(A), "the term
  property does not include land, but does include structures affixed to land" (new record reg-1.1301-1-property);
  a gain on structures in the elected farm income (f1062_gain_in_elected_farm_income) and elected farm income above
  line 8 are refused by name. Hand-worked test (tests/test_form_1062_schedule_j.py): line 14 23,758, line 15 5,939.50.
  Still refused: line 2b, the Foreign Earned Income Tax Worksheet and Form 8615 with Schedule J, and base years that
  needed the Schedule D Tax Worksheet or Form 2555.
  Part 11 done 2026-12-30: Schedule J with the Foreign Earned Income Tax Worksheet (2024-2026). Line 4 ("The 2025
  Foreign Earned Income Tax Worksheet") puts Schedule J line 3 on the worksheet's line 1, as the instructions' own
  base-year worksheets put Schedule J line 7, 11 or 15 there (fed.ind.regular_tax 1.17.0, sjfe_line3-6). A base year
  with Form 2555 uses the instructions' base-year Foreign Earned Income Tax Worksheet for line 8, 12 or 16 with that
  year's line 2c (sj_baseN_form_2555_excluded) and Tax Rate Schedules (fed.ind.schedule_j 1.4.0; new records
  i1040sj-YYYY-base-feitw). Hand-worked tests: line 4 4,620 and line 23 6,381.50; with 2023 Form 2555 (100,000) line
  12 4,800 and line 23 9,001.50. Refused by name: either worksheet with qualified dividends or capital gain in the
  same year (its line 4 through the Qualified Dividends and Capital Gain Tax Worksheet and the capital gain excess).
  Still refused: line 2b, Form 8615 with Schedule J, and base years that needed the Schedule D Tax Worksheet.
  Part 12 done 2026-12-30: the Foreign Earned Income Tax Worksheet with qualified dividends or capital gain under
  Schedule J (fed.ind.regular_tax 1.18.0, fed.ind.schedule_j 1.5.0). Its line 4 is a Qualified Dividends and Capital
  Gain Tax Worksheet on worksheet line 3 after the footnote's capital gain excess, measured against the worksheet's
  line 1 ("subtract the amount from your 2025 Schedule J, line 7, from line 6 of your 2022 Qualified Dividends and
  Capital Gain Tax Worksheet"), reduces its line 3 and then line 2: for this year Schedule J line 3 (sjfe_cg_excess,
  sjfe4_l4-l25), for a base year Schedule J line 7, 11 or 15 (sjbN_cg_excess, sjbN_l1). Hand-worked tests: excess 750,
  line 4 1,387.50, line 23 5,549; base-year excess 10,000, line 12 3,000, line 23 7,201.50. Still refused: line 2b,
  Form 8615 with Schedule J, and base years that needed the Schedule D Tax Worksheet.
  Part 13 done 2026-12-30: base years that needed the Schedule D Tax Worksheet (fed.ind.schedule_j 1.6.0). Each base
  year's tax on line 8, 12 or 16 is that year's own worksheet (steps sdbN_l6-l47) on Schedule J line 7, 11 or 15, with
  the line 15, 19 and 26 amounts from the 2021-2025 Instructions for Schedule D (2021-2023 newly stored) and the base
  year's Tax Rate Schedules on the two "Figure the tax" lines, as the Schedule J instructions direct (they number those
  lines 34/36, 42/44 or 44/46 by base year; in each worksheet they are 44 and 46). Hand-worked test: 2024 line 16
  66,136.50 (30,000 of 28% and unrecaptured section 1250 gain at 25% and 28%), line 23 13,008. Refused by name: a base
  year with both Form 2555 and the Schedule D Tax Worksheet (the capital gain excess goes on its Unrecaptured Section
  1250 Gain Worksheet). Still refused: line 2b and Form 8615 with Schedule J.
  Part 14 done 2026-12-30: Form 8615 with Schedule J (fed.ind.regular_tax 1.19.0, fed.ind.schedule_j 1.7.0), from the
  Form 8615 instructions' "Using Schedule J (Form 1040) for line 9 tax" and "for line 15 tax" and line 17 ("the
  child's actual Schedule J"). A parent who used Schedule J: line 9 is a worksheet Schedule J on line 8 with the
  parent's lines 2a and 5-22, and line 10 the parent's Schedule J tax (parent_uses_schedule_j_8615 and its amounts). A
  child who elects Schedule J: line 15 is a worksheet Schedule J on line 14, line 17 the child's Schedule J with line 4
  figured as without Form 8615, and Form 1040 line 16 takes line 18 (sj_tax). Hand-worked tests: the child's tax
  3,302 (3,405 without Schedule J); a parent's Schedule J brings line 13 from 1,606 to 876. Refused by name: the
  parent's line 2b, and a child's line 2a more than line 14. Still refused: line 2b, and a base year with both Form
  2555 and the Schedule D Tax Worksheet (the Unrecaptured Section 1250 Gain Worksheet). The official Schedule J and
  Schedule D instructions give no rule for removing line 2b's net capital gain from this year's line 4 worksheet.
  Part 15 done 2026-12-30: Schedule F without material participation (line E "No"; Instructions for Schedule F, line E
  and line 34). The farm is a passive activity on Form 8582 line 2: its line 34 after the at-risk rules
  (farm_at_risk_line34, so a loss not all at risk goes through Form 6198 first) and any prior-year unallowed loss
  (schedule_f_prior_unallowed) join the K-1 and rental activities, and line 34 is what Form 8582 allows the farm
  (schedule_f_passive_line34, computed by the pipeline); the unallowed loss rolls to next year
  (schedule_f_unallowed_next). The farm is kept out of the income Form 8582 line 6 starts from and out of Pub. 596
  Worksheet 1 lines 11-12 (its line 34 is earned income through Schedule SE). fed.ind.schedule_f 1.3.0,
  fed.ind.form_8582 1.2.0. Hand-worked tests: a 10,000 loss alone is all unallowed; with 7,000 of passive partnership
  income, 7,000 is allowed and 3,000 carries; a 15,000 profit frees a 10,000 prior loss (line 34 5,000). Refused by
  name: a former passive farm (material participation this year with a prior-year unallowed loss).
  Part 16 done 2026-12-30: a former passive farm (Instructions for Form 8582, Former Passive Activities, 2024-2026):
  with material participation this year and a prior-year unallowed loss, only the prior loss and the net income up to
  it go on Form 8582; the rest of the income, or a current-year loss, is not passive (fed.ind.schedule_f 1.4.0).
  Hand-worked tests with a 5,000 prior loss: net income 3,000 (line 34 0, 2,000 carries), 8,000 (line 34 3,000) and a
  2,000 loss (line 34 -2,000, 5,000 carries). The part 15 refusal is lifted.
  Part 17 done 2026-12-30: the self-employed retirement plan worksheet with a Schedule SE optional method, for SEP and
  defined contribution plans (fed.ind.self_employed_plan 1.3.0). Pub. 560's Deduction Worksheet does not change: step
  1 is the net profit and step 2 the Schedule 1 line 15 deduction, which the optional method sets ("Allowable
  deductions include ... the deductible part of your self-employment tax"). Hand-worked test: Schedule C 2,000 with the
  nonfarm optional method, step 3 1,770, step 7 354, AGI 1,416.50. Still refused by name: a SIMPLE IRA's compensation
  (Pub. 560: "line 4 of Schedule SE"; the form now has lines 4a-4c) and IRA compensation (Pub. 590-A is not stored)
  with an optional method; the plan worksheet with both Schedule C and Schedule F earnings (Pub. 560 says only that
  the earned income of the business with the plan counts, not how step 2's deduction is split).

## Phase 14 — State and local

- [ ] 14.1 State framework (conformity to federal by date, additions/subtractions); California Revenue and Taxation
  Code snapshots (1.11 could not store them: leginfo.legislature.ca.gov answers with a bot challenge)
- [x] 14.2 California resident individual (Form 540) as first state slice
  Part 1 done 2026-12-27: rule ca.ind.form_540, 2024-2025, Form 540 lines 7-64. It covers exemption credits with
  the AGI Limitation Worksheet, line 13 federal AGI, stated Schedule CA (540) subtractions and additions, the
  California standard deduction or stated itemized deductions (married filing separately follows the spouse), and
  line 31 from the Tax Table, each $100 row valued at its centre (the bench checks all 6,006 published values for
  2024 and 2025) or from the Tax Rate Schedules. Also line 62, the 1% tax over $1,000,000, and line 64. Sources are
  the FTB's 2024 and 2025 Form 540 booklets (records ftb-540-2024 and ftb-540-2025). Still open: Schedule CA (540)
  figured from the federal return; Schedule P (540) AMT (stated); credits on lines 40-46 (stated), with the renter's
  credit and the child and dependent care credit; payments, CalEITC, YCTC and FYTC, use tax, the ISR penalty and
  the refund or amount due (lines 71-115); registered domestic partners, dependent filers, forms FTB 3800 and 3803,
  and a California filing status that differs from the federal one (all refused). 2026 is guarded
  (ca.ind.form_540_2026) until the FTB publishes the 2026 booklet. Form 540NR is guarded (14.3).
  Part 2 done 2026-12-27: ca.ind.form_540 1.1.0 runs to line 115. Line 46, the nonrefundable renter's credit,
  comes from the Qualification Record: the California AGI test (question 2) and $60 or $120 by filing status
  (question 11), with the married-filing-separately and homeowner's-exemption cases. The other questions are one
  stated answer. Lines 71-73 and 91-92 are stated. Lines 74-77 (CalEITC, YCTC, FYTC, motion picture) are one
  stated amount. Lines 93-100 carry the overpayment or tax due, and lines 110-115 the contributions, penalties
  and refund or amount owed, as the line 111, 114 and 115 instructions order them. Still open from the list
  above: Schedule CA (540), Schedule P (540), the line 40-45 credits, CalEITC, YCTC and FYTC, form FTB 5805,
  registered domestic partners, dependent filers, FTB 3800 and 3803, and a different California filing status.
  Part 3 done 2026-12-27: ca.ind.form_540 1.2.0 figures line 14 as Schedule CA (540) Part I column B line 1 (state
  income tax refund, stated), line 6 (taxable social security from the federal return, rule fed.ind.social_security)
  and line 7 (unemployment compensation, stated), plus the other subtractions (ca_other_subtractions, which replaces
  ca_line14_subtractions). The rest of Schedule CA stays open.
  Part 4 done 2026-12-27: ca.ind.form_540 1.3.0 handles a filer someone else can claim as a dependent (line 6): line 7 is
  0 (single, head of household, married/RDP filing separately), with no blind or senior credit. Line 18 comes from the
  California Standard Deduction Worksheet for Dependents: line 1 is earned income plus $450 (federal worksheet line
  2), line 2 is $1,300 or $1,350. A joint return with a spouse someone else can claim stays refused.
  Part 5 done 2026-12-27: ca.ind.form_540 1.4.0 figures form FTB 3803 for one child when the parent files federal
  Form 8814. Line 4 uses the federal amounts plus a stated difference in California-taxable interest; at or over
  the limit ($13,000/$13,500) it is refused. Line 9 ($13/$14, or 1% of line 8) is added to line 31. A line 6 that
  differs from federal Form 8814 line 6 goes to Schedule CA (540) line 8z, column B or C, as the FTB 3803
  instructions direct (new line 16 step). Sources: the 2024 and 2025 forms and HTML instructions. FTB 3803 for more
  than one child stays refused.
  Part 6 done 2026-12-27: ca.ind.form_540 1.5.0 figures form FTB 3800 for a child who files federal Form 8615.
  Line 1 is California AGI less earned income (the line 1 worksheet); line 2 $2,600/$2,700, or for a child who
  itemizes the larger of that and $1,300/$1,350 plus the directly connected deductions; lines 9 and 10 use the
  parent's stated California taxable income and filing status; line 12b is rounded to four places; line 18
  replaces line 31. Line 31 tax now comes from a shared ca_tax function (Tax Table method, then Tax Rate
  Schedule). A parent who files Form 540NR stays refused.
  Part 7 done 2026-12-27: ca.ind.form_540 1.6.0 figures line 40 from form FTB 3506: federal Form 2441 line 6 (now a
  fed.ind.form_2441 output) times the line 7 decimal (.35 down to .20 by federal AGI) times the line 9 decimal (.50,
  .43, .34; no credit over $100,000), plus a stated line 11. Married filing separately takes it only under the
  Section E exception. Care outside California is refused. ca_nonrefundable_credits now means lines 43-45.
  Part 8 done 2026-12-27: ca.ind.form_540 1.7.0 figures lines 75-77 from form FTB 3514. California earned income
  (line 19) is wages and net self-employment earnings plus a stated adjustment; investment income follows Worksheet 1
  (limit $4,674/$4,814). The EITC is read from the published EITC Table (639/658 rows, carried in the ca_eitc
  parameter and checked cell by cell against the booklet), with the worksheet's smaller-of test when federal AGI
  differs. YCTC ($1,154/$1,189) and FYTC (one or both spouses) apply the $100 reductions as the form truncates and
  rounds them. The eligibility tests other than income are one stated answer (ca_eitc_qualifies), asked only when
  the income tests pass. The YCTC with zero or negative earned income and the part-year credits (540NR) stay out.
  Part 9 done 2026-12-27: ca.ind.form_540 1.8.0 figures Schedule CA (540) Part II when the federal Schedule A is
  given line by line: line 5a (state and local income or sales taxes) comes out and the federal SALT limit is
  undone (line 5e), lines 19-25 bring back the miscellaneous deductions over 2% of federal AGI, line 27 is stated,
  and the line 29 Itemized Deductions Worksheet applies 6% of AGI over the threshold, at most 80%. Other column B
  and C differences are two stated amounts. Gifts over 50% of federal AGI are refused. A stated Schedule A total
  still uses the stated California total.
  Part 10 done 2026-12-27: ca.ind.form_540 1.9.0 figures Schedule CA (540) Part I line 2 (U.S. obligation interest
  out, other states' municipal interest in, asked only when federal tax-exempt interest exists), line 1h (employer
  HSA contributions), HSA earnings, and lines 11 and 13 (the educator expense and HSA deductions California does not
  allow, asked only when the federal return has other adjustments).
  Part 11 done 2026-12-27: ca.ind.form_540 2.0.0 figures Schedule P (540) Parts I and II and Form 540 line 61 (the
  stated ca_amt is gone). AMTI adds back the standard deduction, or line 2 (the smaller of the medical deduction and
  2.5% of federal AGI), line 3 (property and other taxes), line 5 (Part II line 25) and line 18 (the line 29
  reduction), plus stated lines 4, 6-13, 16, 17 and 20. The exemption phases out at 25% (the married filing
  separately worksheet included) and is limited for certain children under 24; the tentative minimum tax is 7%.
  When there is a tentative minimum tax, the child and dependent care credit offsets only the excess of line 35 over
  it (Part III Section A1); stated special credits that would need the rest of Part III are refused.
  Part 12 done 2026-12-27: ca.ind.form_540 2.1.0 figures form FTB 5805 Part II with the short method when asked
  (ca_5805_short_method): line 1 is Form 540 lines 48, 61 and 62 plus section 453A interest; no penalty under
  $500/$250; the required annual payment is the smaller of 90% of line 1 and the prior year's tax (110% over
  $150,000/$75,000 of prior AGI; 90% only at $1,000,000/$500,000 of California AGI or with no 12-month prior
  return); line 11 uses the form's factor (.05576573 for 2024, .05028767 for 2025) less the daily rate for days paid
  before April 15. Late estimated payments, the annualized method and uneven withholding are refused. Without the
  short method line 113 stays the stated penalty (the FTB figures it in most cases). The FTB serves its 2024 form
  padded with NUL bytes after %%EOF; `sources add` now drops that padding before extraction and still hashes the
  bytes as served.
  Ticked 2026-12-27: Form 540 runs from federal AGI to the refund or amount owed for 2024 and 2025, with every line
  figured or stated and every gap refused by name. What remains moves to 14.4.
- [ ] 14.3 Multistate apportionment / credits for taxes paid to other states
  Part 1 done 2026-12-27: ca.ind.form_540 2.2.0 figures Schedule S (Other State Tax Credit) for a California
  resident and one state: line 2 is Form 540 line 48 before the credit, line 5 and line 10 are ratios rounded to
  four places and at most 1.0000, and line 12 (the smaller of line 6 and line 11) is added to line 47. The 40
  qualifying states and possessions come from General Information C. Refused by name: a state not on that list
  (and group nonresident returns), DC, NH, TN and VA (limited to certain taxes or dual residents), more than one
  state, and stated special credits alongside it. Still open: Form 540NR (part-year and nonresidents) and business
  apportionment.
  Part 2 done 2026-12-27: new rule ca.ind.form_540nr (replaces the 540NR guard) and issue, 2024-2025. Lines 7-31
  reuse the Form 540 computation on income from all sources; California AGI (Schedule CA (540NR) Part II line 27
  column E) is stated. Part IV line 3 (four places, 0 to 1.0000) prorates the deduction into line 35; line 36 rounds
  the tax rate to four digits as the FTB does; lines 38-39 prorate Form 540 line 32 (line 11 after the AGI
  Limitation Worksheet). Line 50 is the FTB 3506 credit (a nonresident needs California-source earned income), line
  61 the renter's credit by full months (6-11, checked cell by cell against the chart; 12 months refused: file Form
  540), line 72 the 1% tax on line 35, and lines 81-125 the payments, refund or amount owed. Stated: line 41,
  special credits (lines 55, 58-60), Schedule P (540NR) AMT (line 71) and lines 84-87. Refused: Schedule P (540NR)
  Part III credit limits, form FTB 5805 on Form 540NR, and a filer marked both resident and 540NR. 2026 stays guarded.
  Still open here: Schedule P (540NR), the 540NR special-credit proration and part-year CalEITC/YCTC, and business
  apportionment.
  Part 3 done 2026-12-27: ca.ind.form_540nr 2.3.0 figures Schedule P (540NR) Part II when Schedule P Part I has no
  stated adjustments: line 24 (the total TMT from Schedule P (540) on income from all sources) over line 21 gives the
  California AMT rate (line 42, four places); California AMTI (line 40) is California AGI less the AMT itemized
  deductions (AGI less AMTI) prorated by line 38; line 45 (line 43 less Form 540NR line 37) is line 71. With a
  tentative minimum tax the FTB 3506 credit offsets only line 42 less line 43 (Part III Section A1), and stated special
  credits that would need the rest of Part III are refused. With stated adjustments the AMT stays stated
  (ca_nr_amt). The 540NR special credits were done in 14.4 part 2. Still open: part-year CalEITC/YCTC/FYTC and
  business apportionment.
  Part 4 done 2026-12-27: ca.ind.form_540nr 2.4.0 figures Form 540NR lines 85-87: the form FTB 3514 CalEITC, YCTC
  and FYTC (as on Form 540, with California earned income limited to wages subject to California withholding through
  ca_eitc_earned_income_adjustment) times line 38, for filers who lived in California at least 183 days. Worksheet 4
  (negative total taxable income) is refused; line 84 (motion picture credit) is stated. Still open: business
  apportionment (Schedule R) and Schedule CA (540NR) column D/E sourcing beyond the stated California AGI.
  Part 5 done 2026-12-27: Form 540NR gave no other state tax credit and refused nothing when one was claimed.
  ca.ind.form_540nr 2.6.0 figures Schedule S for a nonresident all year whose state of residence is in General
  Information D (Arizona, Guam, Oregon or Virginia): line 2 is line 63 without the credit, line 4 California AGI (line
  32), line 9 the total AGI taxed by the state of residence; the credit (code 187, lines 58-59) is not prorated by line
  38 and, in Schedule P (540NR) Section B3, is not limited by the tentative minimum tax. Refused by name: a part-year
  resident, any other state, more than one state, and stated special credits beside it. Form 540 now refuses AZ, GU
  and OR for a resident (General Information C). Still open: part-year residents, Schedule S for more than one state
  or for DC, NH, TN and VA, business apportionment and Schedule CA (540NR) sourcing.
  Part 6 done 2026-12-27: Schedule S for a resident with tax paid to DC, New Hampshire, Tennessee or Virginia, which
  General Information C allows only for certain taxes (DC unincorporated business tax, or income tax as a dual
  resident; the NH business profits tax; the TN excise tax; VA as a dual resident on Virginia-source income): the
  stated ca_s_limited_tax_qualifies decides; a tax that qualifies is figured like any listed state, another gives no
  credit. Still open: part-year residents, more than one state, group nonresident returns, business apportionment
  and Schedule CA (540NR) sourcing.
  Part 7 done 2026-12-27: a resident's Schedule S for two states (ca.ind.form_540 2.7.0): a separate Schedule S for
  each, with the same line 2 and line 4, and the line 12 amounts added (Schedule S instructions, Credit from more than
  one state); more than two states and a second Schedule S for the same state are refused by name. Still open:
  part-year residents, more than two states, group nonresident returns, business apportionment and Schedule CA
  (540NR) sourcing.
  Part 8 done 2026-12-29: a resident's Schedule S for up to six states (ca.ind.form_540 2.16.0): with
  ca_s_more_than_two_states, ca_s_states (3 to 6) says how many, and each further state is figured on its own
  Schedule S like the second (the same line 2 and line 4), the line 12 amounts added ("Add the credits from each
  state's Schedule S, line 12"). Refused by name: more than six states and a state named twice. Still open:
  part-year residents, group nonresident returns, business apportionment and Schedule CA (540NR) sourcing.
  Part 9 done 2026-12-30: Schedule S for a part-year resident on Form 540NR (ca.ind.form_540nr 2.11.0), 2024-2025:
  General Information E ("Follow the instructions for residents for the part of the year that you were a California
  resident ...") with ca_s_part_year_period: the resident part takes the General Information C states (DC, NH, TN and
  VA only for the taxes named), the nonresident part the General Information D states; lines 2 and 4 come from Form
  540NR (lines 63 and 32), as the line instructions give them for that return. Hand-worked test (872 either way). A
  part-year resident taxed by a state for both parts of the year is two Schedules S and stays refused (more than one
  state). Still open: group nonresident returns, more than one state on Form 540NR, business apportionment and
  Schedule CA (540NR) sourcing.
  Part 10 done 2026-12-30: a second Schedule S on Form 540NR for a part-year resident (ca.ind.form_540nr 2.12.0):
  ca_other_state_2 with ca_s2_part_year_period, each state checked against General Information C or D for its part of
  the year, the same line 2 and line 4, and the line 12 amounts added ("Credit from more than one state"). Hand-worked
  test (872 + 100 = 972). Refused by name: a second state for a nonresident all year (one state of residence), the
  same state twice and more than two states on Form 540NR. Still open: group nonresident returns, business
  apportionment and Schedule CA (540NR) sourcing.
  Part 11 done 2026-12-30: Form 540NR Schedules S for up to six states for a part-year resident (ca.ind.form_540nr
  2.13.0), as Form 540 does: ca_s_states (3 to 6) with ca_other_state_3 to _6, each with its own part-year period
  (ca_s3_part_year_period to ca_s6_part_year_period) checked against General Information C or D, the same line 2
  and line 4, and the line 12 amounts added. Hand-worked test (972 + 30 = 1,002). Refused by name: more than six
  states and a state named twice. Still open: group nonresident returns, business apportionment and Schedule CA
  (540NR) sourcing.
  Part 12 done 2026-12-31: form FTB 3514 Worksheet 4 (2024 and 2025 booklets), which Part 4 refused. A part-year
  resident or nonresident with negative total taxable income (line 17 less line 18) uses Worksheet 4 line 10 on FTB
  3514 lines 21, 29 and 40 instead of Form 540NR line 38: line 3 (total taxable income), line 6 (Schedule CA (540NR)
  Part IV line 1 less line 4, negative allowed), line 9 = (line 3 - line 6) / line 3 as a positive amount, line 10 =
  1 - line 9 kept from 0 to 1 (ca.ind.form_540nr 2.16.0). The worksheet gives no rounding, so line 10 is not
  rounded. Hand-worked test in tests/test_ca_540.py (line 10 0.75: lines 85 and 86 291.75 and 891.75; a case capped
  at 1.000).
- [ ] 14.4 California Form 540 remainders (from 14.2): registered domestic partners (pro forma federal return) and a
  California filing status that differs from the federal one (both refused); the special credits on lines 43-45 and
  the rest of Schedule P (540) Part III (stated, refused when the TMT limits them); the other Schedule CA (540)
  column B and C differences (stated); a joint return with a spouse someone else can claim, FTB 3803 for more than
  one child and FTB 3800 with a Form 540NR parent (refused); form FTB 5805's regular and annualized methods
  (refused); 2026 (guarded until the FTB publishes its 2026 booklet).
  Part 1 done 2026-12-27: ca.ind.form_540 2.3.0 figures three of the lines 43-45 special credits from the booklet
  worksheets in whole dollars: joint custody head of household (code 170) and dependent parent (code 173), 30% of
  line 35 at most $592/$610 (one credit, with the filing-status limits refused by name), and senior head of household
  (code 163), 2% of line 19 at most $1,806/$1,860. Eligibility is one stated answer each. The other special credits
  stay stated.
  Part 2 done 2026-12-27: ca.ind.form_540nr 2.1.0 figures the same three credits on Form 540NR lines 51-55: line 51/52
  is 30% of line 31 less line 11 (or line n) plus line 41, line 53 2% of line 19, each capped, and line 55 prorates
  them by line 54 (line 38) with the caps again. Lines 58-60 stay stated.
  Part 3 done 2026-12-27: ca.ind.form_540nr 2.2.0 figures form FTB 5805's short method on Form 540NR line 123 (line 1
  is lines 63, 71 and 72 plus section 453A interest, line 3 lines 81 and 83, the $1,000,000 test on California AGI);
  it was refused there before. The regular and annualized methods stay refused on both forms.
  Part 4 done 2026-12-27: ca.ind.form_540 2.4.0 figures a joint return on which someone else can claim one or both
  spouses (Form 540 and 540NR line 6, refused before): line 7 is 0 when both can be claimed and 1 when only one can,
  and the blind and senior credits (lines 8-9) go only to a spouse who cannot be claimed; line 18 uses the Standard
  Deduction Worksheet for Dependents ("you (or your spouse/RDP)"). New input ca_dependent_spouses.
  Part 5 done 2026-12-27: form FTB 5805 Worksheet II, the regular method, on Form 540 line 113 and Form 540NR line 123
  (ca.ind.form_540 2.8.0, ca.ind.form_540nr 2.7.0; ca_5805_regular_method). Line 1 is Part II line 6 times 30%, 40%,
  0% and 30%; line 2 the estimated payments by due date (ca_5805_est_q1-q4) plus withholding in the same shares, or the
  actual uneven amounts (Part I question 3, ca_5805_withheld_q1-q4). Each payment goes to earlier underpayments first.
  The penalty runs to the paying installment's due date or April 15 at each period's rate (2024: 7%/366 then 8%/365;
  2025: 8% then 7%/365), with days counted as the FTB maximum-days table counts them. Refused by name: payments made
  off their due dates (subsequent-payment computations), tax paid with a return filed before February 1, choosing
  both methods, and the annualized method (still open with the rest of this item).
  Part 6 done 2026-12-29: form FTB 5805 Part III, the annualized income installment method, on Form 540 line 113
  (ca.ind.form_540 2.9.0; ca_5805_annualized with ca_5805_regular_method). Worksheet II line 1 becomes Part III
  line 23 in all four columns. Each period's California AGI (ca_5805_ai_agi_a-c; column (d) is line 17) and itemized
  deductions (asked only when the return itemizes) are annualized x4, 2.4, 1.5 and 1, less the larger of those or the
  standard deduction, and taxed with the tax table or rate schedule. The year's exemption credits come off, then the
  period's special credits (column (d): line 47), and the period's AMT and behavioral health tax are added (column
  (d): lines 61 and 62). The result times 27%, 63%, 63% and 90%, less earlier line 23 amounts, is compared with the
  regular installment plus the savings carried forward; the smaller is used. Worksheet II now carries a column (c)
  underpayment (212 days in rate period 2, 122 of them to January 15). Refused by name: the itemized deduction limit
  when federal annualized income is over the threshold in a period, a child's FTB 3800 or 3803 tax, and the
  annualized method on Form 540NR (its proration worksheet, lines A-P).
  Part 7 done 2026-12-29: the annualized method on Form 540NR line 123 (ca.ind.form_540nr 2.8.0). It uses Form
  540's Part III lines 1-10 on total AGI from all sources, then Worksheet I, Prorated Tax for Form 540NR Filers, for
  line 12. The tax rate on annualized total taxable income (line C) is applied to annualized California taxable income
  (line K: annualized California AGI, ca_5805_ai_nr_ca_agi_a-c, less the deduction prorated by line H). The exemption
  credits prorated by line N come off. Lines C, H and N are taken to four decimals, as Form 540NR lines 36 and 38.
  Line 13 for columns (a)-(c) is stated; column (d) is line 62, and line 14b column (d) is lines 71 and 72. Worksheet
  II on Form 540NR carries a column (c) underpayment too.
  Part 8 done 2026-12-29: a return filed with its tax paid before February 1 (ca.ind.form_540 2.11.0, form_540nr
  2.9.0; ca_5805_paid_before_feb_1 with ca_5805_return_payment and ca_5805_return_days after January 15). That tax
  goes in Worksheet II line 2 column (d). It pays earlier underpayments after the January 15 payments, for 199 days
  plus the days after January 15 in rate period 2, and the January 15 installment carries no penalty. Refused by
  name: a return payment that leaves column (d) short, and a day count outside 0-16. Still refused: estimated
  payments made off their due dates (the subsequent-payment computations need each payment's date).
  Part 9 done 2026-12-29 (the federal step before FTB 3803 for more than one child): federal Form 8814 for each
  child the case lists in form_8814_children ("A separate Form 8814 must be filed for each child"). The first child
  is the child_*_8814 facts; each other child's form is figured by fed.ind.form_8814 (1.2.0) on its own (new module
  irontax.form8814), and lines 9, 10, 12, 15 and 1b of all forms are added (the line 12 and line 15 instructions with
  line C checked). Line 1b of all forms is EIC investment income and in the FTB 3514 line 4. Line C stated without
  the list, Alaska Permanent Fund dividends with more than one child, and a second child at the gross income limit
  are refused by name. California still refuses FTB 3803 for more than one child.
  Part 10 done 2026-12-29: form FTB 3803 for each child ("File a separate form FTB 3803 for each child"), 2024-2025.
  For a California resident, each child after the first in form_8814_children (with its own ca_interest_difference)
  is figured by ca.ind.form_540 (2.12.0) on its own: its line 9 tax is added to line 31 ("Add the amount of tax from
  each form FTB 3803, line 9"), and the difference of its FTB 3803 line 6 from its federal Form 8814 line 6 goes to
  Schedule CA line 8z (new steps ca_3803_subtraction and ca_3803_addition, ca_3803_tax). FTB 3803 line 6 is now
  compared with federal line 6 itself (fed.ind.form_8814 1.3.0 exports f8814_line6).
  Part 11 done 2026-12-29: form FTB 3800 with a parent who files Form 540NR (ca.ind.form_540 2.13.0), 2024-2025,
  from the instructions' two Form 540NR worksheets. Line 9: C = the child's net unearned income (all of it in a
  resident child's California AGI) + the parent's Form 540NR line 32 (+ the other children's California-sourced
  net unearned income); F = line 5 + the parent's line 17 (+ the other children's); G = C / F, at most 1.0; J = C - H x
  G; K = F - H (line 18); line 9 = J x the tax on K / K, at least 0. The worksheet gives no rounding for G and M, so
  they are carried unrounded. Line 10 is the parent's Form 540NR line 37, or with FTB 3803 tax in it, line 35 x
  (line 31 - the FTB 3803 tax) / line 19.
  Part 12 done 2026-12-29: the Schedule P (540) Part III credit limitation with a tentative minimum tax (ca.ind.form_540
  2.14.0), 2024-2025. Section A credits (FTB 3506 on line 40, then the stated ca_credits_section_a: Section A2 and the
  prior year AMT credit) offset only the excess tax (line 3, line 35 less the TMT); Section B credits (joint custody,
  dependent parent, senior head of household, renter's, the rest of the stated credits, the other state tax credit)
  offset the line 11 balance. The split is asked only when the credits are more than the excess tax. Refused by
  name: stated credits over the $5,000,000 business credit limitation (2024-2026), and Section C (the solar credit
  carryovers against AMT) is not figured.
  Part 13 done 2026-12-29: the same Part III limitation on Form 540NR (ca.ind.form_540nr 2.10.0), from Schedule P
  (540NR) Part III: line 1 is Form 540NR line 42 and line 2 the prorated tentative minimum tax (Part II line 43).
  Section A (line 50, then ca_credits_section_a) offsets the excess, Section B (lines 51-55, the rest of the stated
  credits, renter's, Schedule S) the line 11 balance. Still refused by name: the limitation with a stated Schedule P
  (540NR) AMT, and credits over the $5,000,000 business credit limitation.
  Part 14 done 2026-12-29: registered domestic partners (ca.ind.form_540 2.15.0), 2024-2025. The Form 540 line 13
  instructions have RDPs "complete a federal pro forma Form 1040" and use its AGI for line 13 and the AGI
  limitations; the case states that return's facts (the California filing status, both RDPs' amounts for a joint
  return) with ca_pro_forma_federal true, and IronTax's federal figures are then that pro forma return, not the one
  filed with the IRS. An RDP case is asked ca_pro_forma_federal; false is refused by name. A California filing
  status different from the federal one for other reasons stays refused.
  Part 15 done 2026-12-30: the $5,000,000 business credit limitation (Schedule P (540) and (540NR) Part III,
  2024-2026; ca.ind.form_540 2.18.0, ca.ind.form_540nr 2.14.0). When the stated special credits are over the limit,
  the business credits among them (carryovers included; not the credits the Schedule P instructions list as outside
  it) are asked (ca_business_credits); those over $5,000,000 are disallowed, reported (ca_business_credit_disallowed,
  ca_nr_business_credit_disallowed) to carry over, and the rest of the credits run through Part III as before.
  Refused by name: the FTB 3870 election (a refundable credit in later years), business credits stated as more than
  the total, and Section A credits with credits disallowed (which ones are disallowed is not figured). Hand-worked
  tests in tests/test_ca_business_credit_limit.py (wages 100,000,000: line 35 12,260,269.54; 7,000,000 of 8,000,000
  credits are business credits: 2,000,000 disallowed, line 47 6,000,000). Still refused by name in 14.4: the
  limitation with a stated Schedule P (540NR) AMT.
  Part 16 done 2026-12-30: Schedule P (540NR) Part II with stated Part I adjustments (ca.ind.form_540nr 2.15.0), so the
  Part III credit limitation works for them too. Line 32 is California AGI plus lines 26, 27, 29 and 31 stated net
  (ca_nr_p_ca_adjustments: the column E NOL adjustment, the AMTI exclusion, the column E adjustments and preferences,
  the California AMT NOL deduction); line 35 is the itemized deductions less Part I lines 2-5 and 7, with the stated
  lines 4 and 7 (ca_nr_p_itemized_adjustments) taken out; lines 38-45 follow. The stated AMT (ca_nr_amt) and
  ca_nr_credits_limited_by_tmt are gone. Hand-worked test in tests/test_ca_540.py (10,000 of adjustments, 4,000 of
  them California: line 40 109,152, line 43 4,420.66, Form 540NR line 71 484.66). Still open in 14.4: a California
  filing status that differs from the federal one for reasons other than registered domestic partnership, 2026 (no
  FTB 2026 booklet stored), and the refusals named in the parts above (the FTB 3870 election and the rest).
  Part 17 done 2026-12-31: the form FTB 5805 Part III line 6 worksheet (2024 and 2025 instructions), which Part 6
  refused. In a period whose federal annualized income (Federal Annualized Income Worksheet line 3) is over the
  threshold for the filing status, line 6 is line 5 (Part III line 4 times line 5) less the smaller of 80% of the
  annualized itemized deductions other than federal Schedule A lines 4, 9 and 15 and gambling losses
  (ca_5805_ai_sch_a_excluded_a to _d, asked only for such a period) or 6% of the excess (ca.ind.form_540 2.19.0); a
  period under the threshold is unchanged. More excluded than Part III line 4 is refused by name. Hand-worked test in
  tests/test_ca_540.py (column (a): line 6 6,332.18, Tax Table 712, line 23 150.93).
  Part 18 done 2026-12-31: the Young Child Tax Credit with California earned income of zero or less, which 14.2
  left refused (FTB 3514 and its booklet, 2024-2025, Step 8 and lines 23a-23b; ca.ind.form_540 2.20.0). Otherwise
  allowed the CalEITC (the qualifications, the investment income and AGI limits) with a qualifying child under six,
  line 23a wages (ca_yctc_line23a) and the total net loss (ca_yctc_total_net_loss) at most $34,602 / $35,640 and
  federal AGI at most $31,950 / $32,900: line 28 is the full $1,154 / $1,189. A claim with earned income above zero
  is refused by name. Hand-worked tests in tests/test_ca_540.py.
  Part 19 done 2026-12-31: form FTB 3506 with care provided outside California (FTB 3506 and its instructions,
  2024-2025: only care provided in California qualifies): line 3 is the column (e) expenses for care in California
  (ca_3506_california_expenses), not more than $3,000 or $6,000 less the benefits (Part IV line 29) nor the federal
  Form 2441 line 31, and line 6 the smallest of lines 3-5. And the 50%-of-AGI charitable limit (Schedule CA (540)
  instructions, Part II line 11) for gifts by cash or check: the excess over 50% of federal AGI goes in column B
  (ca_part2_line11_column_b); the check now counts gifts by Pub. 526 category too, and noncash gifts, a carryover
  or category gifts over the limit stay refused by name (ca.ind.form_540 2.22.0). Tests in tests/test_ca_540.py
  (credit 172; line 18 94,000).
  Part 20 done 2026-12-31: form FTB 5805 Worksheet II with estimated payments made off their due dates (2024-2025
  instructions: line 2, Payment Application, Subsequent Payments; the weekend due-date note). With
  ca_5805_paid_on_due_dates false, each payment and its date (ca_est_paid_1 and ca_est_paid_1_date, up to eight) goes
  in the line 2 column for its period (Form 540 and Form 540NR), and line 14 runs each part of an underpayment from its due date to the day
  paid over the two rate periods, earliest underpayment first, each column's line 11 and line 13 rounded once (the
  ledger irontax.underpayment shares with Form 2210). Still refused with dated payments: tax paid with a return
  filed before February 1. Tests in tests/test_ca_540.py (1,000 paid December 1 instead of January 15: 36.88; dated
  on the due dates: 44.28, 59.81 and 5.92 as before; Form 540NR, 300 paid July 31: 3.66). The short method's
  late-payment refusal now points to the regular method with dates.
  Part 21 done 2026-12-31: form FTB 5805 Part III line 10 with a child's FTB 3803 tax (2024 and 2025 forms: "Also,
  include any tax from form FTB 3803"): the tax goes in each column's line 10 (ca.ind.form_540 2.24.0). A child's own
  return with FTB 3800 stays refused by name in Part III (the form gives no rule for it). Hand-worked test in
  tests/test_ca_540.py (line 23a 161.19; penalty 4.07).

## Phase 15 — Integrations (versioned, optional; IronTax stays usable alone)

- [x] 15.1 IronTrace (IronTools) export of every resolution run, for independent verification and workflow distillation
- [x] 15.2 IronXL workpaper export (calculation trace as a CSV/JSON workpaper)
- [ ] 15.3 LacerteMCP proposal export (map outputs to LacerteMCP's verified field dictionary; human approval required there)
- [ ] 15.4 Ironbooks import (trial balance → Schedule C facts with account-level provenance)
- [ ] 15.5 Iron-Jarvis orchestration contract (task in → work product out, via MCP)

## Phase 16 — Security and confidentiality

- [x] 16.1 Local-only by default (REST binds 127.0.0.1; no network calls unless a remote LLM is explicitly enabled)
- [x] 16.2 Client workspace separation (`clients/<id>/`, git-ignored), optional encryption at rest
- [x] 16.3 Audit log of every external inference call (what was sent after redaction, when, to which provider)

---

## Progress log

- **2026-12-25:** Phases 0–6 foundations, TY2024 federal individual slice, pipeline, compliance and
  benchmarks (20/20 cases, 8,248/8,248 Tax Table values). Interfaces (SDK, CLI, MCP, REST, GUI) tested,
  the GUI checked in a browser. Planner (graph, action catalog, bounded search, ranking) tested. Optional LLM
  layer (redaction, opt-in, cache, audit log, validated outputs) tested offline. Knowledge assets
  with a named verifier and regression added. IronTrace export validated by the IronTools Flight Recorder.
  IronXL workpaper CSV added. 116 tests pass.
  Next: live provider runs (10.2), statute snapshots (1.7) to lift "conditional" conclusions, TY2025 and
  Pub. L. 119-21 (12.1), EIC (12.7), the QD/CG worksheet (12.4).
- **2026-12-25 (offline batch):** Rule decision trees and constraint export (2.7, 2.8); planner
  deadlines and due-date ordering, with filing dates taken only from the case calendar (9.5); client
  workspaces with optional Fernet encryption (16.2); source ingestion from file or URL and change
  impact across authorities, rules, planning actions and assets (1.7, 1.8, 11.5); reviewer sign-off
  with stale detection and a printable HTML memo (5.7, 6.6). 141 tests pass.
- **2026-12-25 (sources batch):** 30 official documents snapshotted with `irontax sources add` (2024 and 2025
  IRS forms and instructions, Rev. Proc. 2024-40, Schedule D, Pub. 596, Pub. L. 119-21 and 17 U.S. Code
  sections; `--mode flow|raw` added for multi-column statutes and tables). All 20 statute records now quote
  stored text: 43 verified, 0 unverified. Earned income credit (12.7), checked against every cell of the
  2024 EIC Table (10,712 points). Qualified Dividends and Capital Gain Tax Worksheet with an independent
  IRC 1(h) check (12.4 partial). Abstentions for Form 2555, Form 8615 and the Schedule D Tax Worksheet
  close silent gaps. 36/36 benchmark cases; 159 tests pass. Next: TY2025 (12.1) from the stored 2025 sources.
- **2026-12-25 (TY2025):** TY2025 (12.1). Eight more 2025 snapshots (raw-order Form 1040 instructions with the
  Tax and EIC Tables, Schedules 1, 1-A, 2, D and EIC, Pub. 596) and 31 authority records quoting Rev. Proc. 2024-40,
  Pub. L. 119-21 §§70102-70104 and 70201-70203 and the 2025 forms. Every federal individual rule now covers
  2024–2025; the engine cites only the authorities effective for the tax year, and the validator rejects a rule
  whose authorities leave a year uncovered. Pub. L. 119-21 standard deduction, $2,200 CTC with the filer SSN test,
  and Schedule 1-A (tips, overtime, car loan interest, seniors). The 2025 Tax Table (8,248 values) and EIC Table
  (10,998 points) match in full; 56/56 benchmark cases (20 for 2025); the abstention case moved to TY2026.
  Next: TY2026 (12.2, Rev. Proc. 2025-32), Schedule A with the 2025 SALT cap (12.3).
- **2026-12-25 (TY2026):** TY2026 (12.2). Snapshots of Rev. Proc. 2025-32, the final 2026 Form 1040 and Schedules 1,
  1-A, 2, 8812, D, EIC and SE, Pub. 596 (2026), and three IRS early-release drafts (2026 Form 1040 instructions,
  Schedule 8812 instructions, Schedule 3-A); 27 authority records, plus "when to file" records for 2024–2026. Every
  federal individual rule covers 2024–2026. New for 2026: the line 12f charitable deduction for non-itemizers
  (Pub. L. 119-21 §70424) counted in the itemize-or-not choice; Form 1040 lines 13a/13b swapped; Schedule 1-A from the
  final 2026 form; a guard for Schedule 3-A (12.18). Drafts are a new authority type, `form_draft`, ranked below
  final forms. The 2026 Tax Table (8,248 values) and EIC Table (11,256 points) match in full; 83/83 benchmark
  cases (27 for 2026); the abstention case moved to TY2027.
  Fixed in the same pass: the pipeline dropped guards it could not decide (`guards_undetermined`); they now make
  the affected conclusions uncertain, list their missing facts and raise an escalation. 184 tests pass.
  Next: final 2026 instructions (12.19), Schedule A with the SALT cap (12.3).
- **2026-12-25 (guards):** Three silent gaps closed with guards, each quoting a stored source (8 new authority
  records, 112 verified excerpts): the 2026 itemized-deduction limits (Pub. L. 119-21 §§70111 and 70425, screened by
  charitable contributions or AGI above the 37% bracket start), the Form 1062 installment (2026 line 24b, TODO 12.20),
  and a net qualified disaster loss claimed with the standard deduction (2024–2026). 88/88 benchmark cases; 186 tests pass.
- **2026-12-26 (screens and CI):** Two more silent gaps closed. The NIIT screen now counts other income (rents and
  royalties are net investment income, IRC §1411(c)(1)); a new guard flags the estimated tax penalty (Form 2210,
  line 38) from each year's line 38 instructions. `irontax bench` now exits 2 when any Tax Table or EIC Table value
  differs, not only on a failed case. GitHub Actions CI (0.5) green on Linux and Windows, Python 3.11–3.13. 91/91 benchmark
  cases; 189 tests pass.
- **2026-12-26 (Schedule A):** Schedule A computed from its lines (12.3, partial). Snapshots of the 2024 and 2025
  Schedule A and instructions, the 2026 early-release drafts, and IRC §§170 and 213; 15 authority records (130
  verified excerpts). Rules for the medical floor, the SALT limit (with the 2025–2026 phasedown worksheet, half for
  married filing separately), the 2026 mortgage insurance premiums worksheet, the 2026 0.5% charitable floor and the
  2026 overall limitation. New expression form `supplied(...)`: stating any Schedule A line selects the computed
  Schedule A, otherwise the preparer's total is used as before; both at once is a conflict. Guards for the Pub. 936
  and Pub. 526 limits. 101/101 benchmark cases; 204 tests pass.
- **2026-12-26 (Pub. 936 and Pub. 526):** 12.3 done. Pub. 936 Table 1 (qualified loan limit, share rounded to three
  places) and Pub. 526 Worksheet 2 (60/50/30/20% limits, qualified conservation contributions, carryover amount) for
  2024 and 2025, each run when its inputs are stated; three Pub. 526 examples are source-quoted benchmark cases.
  2026 stays guarded until the 2026 publications exist. 106/106 benchmark cases; 215 tests pass.
- **2026-12-26 (Schedule D):** 12.4 done. Snapshots of the 2025 and 2026 (draft) Schedule D instructions, Form 8949
  for 2024–2026, Pub. 550 for 2024 and 2025, and IRC §§1212 and 1222; 14 authority records. Schedule D is computed
  from its lines (same `supplied(...)` switch as Schedule A, so a stated Form 1040 line 7 works as before), with the
  Capital Loss Carryover Worksheet for lines 6 and 14 and the §1212(b) carryover to next year. `form8949.prepare`
  turns a case's `transactions` into Form 8949 boxes and the Schedule D totals (holding period per Pub. 550; inherited
  property long-term). New example `examples/stock-sales.json`. The Pub. 550 carryover example is a source-quoted
  benchmark case. 111/111 benchmark cases; 233 tests pass.
- **2026-12-26 (Schedule D Tax Worksheet):** 12.21 done. The 28% Rate Gain Worksheet, the Unrecaptured Section 1250
  Gain Worksheet and the Schedule D Tax Worksheet (lines 1-47) for 2024–2026, including the Form 4952 line 4g
  election; collectible sales on Form 8949 feed line 18. The independent check now applies IRC §1(h)(1)(A)-(F) with the
  25% and 28% groups, the amount taxed below 25% taken from the revenue procedures' rate tables. A Schedule D line
  given as a fact is read as a number. 115/115 benchmark cases; 240 tests pass.
- **2026-12-26 (QBI deduction):** 12.5 done. Form 8995 for 2024–2026, Form 8995-A Parts II-IV for one trade or
  business above the threshold (W-2 wage and UBIA limit, the phased-in reduction) and Schedule A (Form 8995-A) for a
  specified service business, the REIT/PTP component, both loss carryforwards and the income limitation with net
  capital gain. For 2026 the $75,000 / $150,000 phase-in range and the $400 minimum deduction for active QBI
  (Pub. L. 119-21 §70105, the 2026 draft forms). Line 11 uses the deduction before the 2026 overall limitation;
  two guards flag where that choice is circular or a stated Schedule A total hides it. The QBI deduction is no longer
  a required fact. 122/122 benchmark cases; 256 tests pass.
- **2026-12-26 (Form 8959 and Form 8960):** 12.6 done. Additional Medicare Tax on Medicare wages, self-employment
  income and RRTA compensation, and the Part V withholding reconciliation (Form 1040 line 25c), for 2024–2026; the
  net investment income tax on interest, dividends, Form 1040 line 7 and the investment part of other income, less
  allocable expenses, above the MAGI threshold. Both replace their screening guards and flow into total tax and
  payments. Medicare wages default to wages and employer withholding to 0.9% over $200,000, each as a recorded
  assumption. 128/128 benchmark cases; 265 tests pass.
- **2026-12-26 (ACTC Part II-B):** 12.8 done. Schedule 8812 Part II-B for 2024–2026: line 21 from W-2 boxes 4 and 6
  adjusted for Additional Medicare Tax (Form 8959 lines 7, 22 and half of the self-employment part), line 22 from
  one-half of SE tax and Schedule 2 payroll taxes, line 24 from the EIC and excess social security withheld. The test
  is now the number of children, not the dollar amount on line 16b. Form 8959 line 22 uses W-2 box 6 whenever it is
  given. 132/132 benchmark cases; 269 tests pass.
- **2026-12-26 (saver's credit):** 12.9, first part. Form 8880 for 2024–2026 (each year's line 9 table and the credit
  limit worksheet) and a Schedule 3 chain for the credits IronTax computes, which feeds the child tax credit's limit
  and total tax. Stated Schedule 3 credits are taken first; a guard flags when that order could matter.
  135/135 benchmark cases; 286 tests pass.
- **2026-12-26 (dependent care):** 12.9, second part. Form 2441 for 2024–2026: the line 8 tables (2026: 50% down to 35%,
  then to 20% above $75,000 / $150,000 joint), earned-income limits for both spouses, the married-filing-separately
  exception, and Part III dependent care benefits ($5,000, $7,500 from 2026) with the taxable excess flowing to
  line 1e. Benefits from your own business and Part III for married filing separately abstain. The credit is taken
  before the saver's credit against the same tax limit. 141/141 benchmark cases; 308 tests pass.
- **2026-12-26 (education credits):** 12.9, third part. Form 8863 for 2024–2026. `irontax.form8863` turns a case's
  `students` list into Part III (lines 23-26 decide the American opportunity credit, else the lifetime learning
  credit) and the totals on lines 1 and 10; `fed.ind.form_8863` applies the MAGI phase-out, the refundable 40%
  (Form 1040 line 29, barred under 24 when asked), the $10,000 lifetime learning limit and the Credit Limit
  Worksheet, after the dependent care credit and before the saver's credit. Married filing separately, nonresident
  aliens, someone else's dependent and (2026) no valid SSN get no credit. 146/146 benchmark cases; 325 tests pass.
- **2026-12-26 (premium tax credit; 12.9 done):** Form 8962 for 2024–2026 from the Form 1095-A line 33 totals: modified
  AGI (Worksheet 1-1), the previous year's poverty lines (Tables 1-1 to 1-3), line 5 with its decimals dropped, the
  applicable figure (tests check every row of each year's Table 2 and Tables 1-1 to 1-3 in the stored instructions),
  line 11 or uniform months on lines 12-23, net PTC to Schedule 3 line 9 and total payments, and the excess advance
  payment (Table 5 cap in 2024–2025; in full, and no PTC above 400%, from 2026) to Schedule 2 line 1a. New
  `fed.ind.form_1040_line_18` carries it into line 18, which the credit limit worksheets now start from. The PTC
  guard is gone. 153/153 benchmark cases; 341 tests pass.
- **2026-12-26 (retirement distributions):** 12.10, first part. Form 1040 lines 4a-5b (taxable amounts from Form 1099-R,
  asked when there is a distribution) and Form 5329 Part I (10%, 25% for a SIMPLE IRA within 2 years) and Part IX
  (10% / 25% of the shortfall, less a reasonable-cause waiver) into Schedule 2 line 8 (2026: line 5). The old
  retirement guard is replaced by two narrower guards (Form 8606 / Simplified Method basis; Form 5329 Parts II-VIII),
  tracked as new item 12.22. 159/159 benchmark cases; 349 tests pass.
- **2026-12-26 (IRA deduction):** 12.10, second part. The IRA Deduction Worksheet (Schedule 1 line 20) for 2024–2026
  from the stored Form 1040 instructions: limits by age, phase-out starts by filing status and coverage, the 70%/35%
  (2026: 75%/37.5%) multipliers, $10 rounding and the $200 minimum, compensation on line 10, and the cases sent to
  Pub. 590-A abstain. Schedule 1 lines 16 and 21 are now their own inputs. 166/166 benchmark cases; 361 tests pass.
- **2026-12-26 (self-employed plans, 12.10 done):** Schedule 1 line 16 from Pub. 560 (2024, 2025, 2026 draft): the
  Rate Table / Rate Worksheet and the 21-step Deduction Worksheet for Self-Employed (SEP, profit-sharing, solo 401(k)
  with deferrals, catch-up including ages 60-63, designated Roth), SIMPLE IRA salary reduction plus match or 2%
  nonelective. The deduction reduces AGI and QBI. Pub. 560's own filled-in worksheets are benchmark cases (2024
  $14,576; 2025 $14,540). 175/175 benchmark cases; 372 tests pass.
- **2026-12-26 (Social Security, 12.11 done):** the Social Security Benefits Worksheet from the stored 2024, 2025 and
  2026 (draft) Form 1040 instructions; total income is split (lines 1z-8, then line 6b) so the worksheet can read it
  without a cycle; the IRA worksheet reads income before line 6b and abstains for the Pub. 590-A case; Form 8962 MAGI
  adds the nontaxable benefits. The old social security guard is gone. 182/182 benchmark cases; 385 tests pass.
- **2026-12-26 (AMT, 12.12 done):** Form 6251 from the stored 2024, 2025 and final 2026 forms and the 2024, 2025 and
  2026 (draft) instructions: line 1 from taxable income (from 2025 adding back the senior deduction), line 2a, the
  exemption phase-out (25%; 2026: $500,000 / $1,000,000 at 50%), the married-filing-separately add-back, Part III,
  and line 10. The AMT now flows into Form 1040 line 17/18 and every credit limit that reads line 18. Itemizers who
  give only a total are asked for Schedule A line 7 only when a sound upper bound cannot rule the AMT out. The AMT
  guard is gone. 191/191 benchmark cases; 399 tests pass.
- **2026-12-26 (estimated tax penalty, 12.13 done):** Form 2210 from the stored 2024 and 2025 forms and instructions,
  the 2026 draft form and 26 U.S.C. 6654: required annual payment, the four installments, Section A, and the Penalty
  Worksheet day by day across rate periods (2024: 8% on a 366-day year, then 7%). New outputs
  `estimated_tax_penalty`, `balance_due_with_penalty` and `refund_after_penalty`; `amount_owed` and `refund` are
  unchanged (lines 37 and 34 before line 38). The prior-year tax and the payments by due date are asked only when the
  $1,000 tests are met. 198/198 benchmark cases; 421 tests pass.
- **2026-12-26 (kiddie tax, 12.14 part 1):** Form 8615 from the stored 2024, 2025 and 2026 (draft) forms and
  instructions, inside the regular-tax rule (line 17 is the child's own tax, so a separate rule would be a cycle).
  Ordinary income only: lines 9, 10 and 15 use the Tax Table or Tax Computation Worksheet at the parent's and the
  child's filing status; the parent's facts are asked together, and only when line 5 is above zero. Returns with
  qualified dividends or net capital gain still abstain. 204/204 benchmark cases; 434 tests pass.
- **2026-12-26 (kiddie tax, 12.14 done):** qualified dividends and net capital gain on Form 8615: Line 5
  Worksheets #1 and #3 split the child's amounts between lines 5 and 14, and the Qualified Dividends and Capital
  Gain Tax Worksheet figures lines 9, 10 and 15 at the parent's or the child's filing status. The parent's
  qualified dividends and net capital gain are asked with the parent's taxable income. 206/206 benchmark cases;
  438 tests pass.
- **2026-12-26 (Form 2555, 12.15 done):** the Foreign Earned Income Tax Worksheet from the stored 2024, 2025 and
  2026 (draft) Form 1040 instructions, Schedule 1 lines 8d and 24j, and the Form 8960 and Form 6251 instructions.
  The exclusions now reduce income (they were not modeled before), are added back wherever a modified AGI needs
  them, and the EIC is ruled out before income is figured. 212/212 benchmark cases; 452 tests pass.
- **2026-12-26 (Form 8814, 12.16 part 1):** the parents' election from the stored 2024, 2025 and 2026 (draft)
  Form 8814 and its instructions, with Rev. Proc. 2025-32 section 4.02 for the 2026 amounts. Form 1040 line 16 is
  now its own total (tax_line16). The resolve pipeline no longer runs the ordinary-rate challenges on Form 8615 or
  Form 2555 returns, and checks the child tax credit against line 18. 218/218 benchmark cases; 465 tests pass.
- **2026-12-26 (Form 4972, 12.16 part 2):** the tax on lump-sum distributions from the stored 2024, 2025 and 2026
  Form 4972 (the instructions are in the form). The Tax Rate Schedule is stored as rates and a test checks it
  against every printed base amount. 223/223 benchmark cases; 476 tests pass.
- **2026-12-26 (other line 16 taxes, 12.16 done):** section 962, education credit recapture, Form 8621 line 16e,
  Form 8978 line 14 and section 965(i) on line 16 box 3, quoted from the stored Form 1040 instructions for each
  year. 225/225 benchmark cases; 480 tests pass.
- **2026-12-26 (EIC investment income, 12.17 done):** Pub. 596 Worksheets 1 and 2 from the stored 2024, 2025 and
  2026 publications. EIC investment income is now worksheet line 14 for every return. 228/228 benchmark cases;
  487 tests pass.
- **2027-01-01 (Form 990-T 2026 minimum QBI deduction, 13.24):** $400 for a trust's active QBI of $1,000 or more.
  Gate: 2,506 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 210 rules, 1,395 authorities, 712 snapshots.
- **2027-01-01 (QSSTs, 13.18):** the S corporation income is the beneficiary's; the trust's other items figured.
  Gate: 2,499 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 210 rules, 1,393 authorities, 712 snapshots.
- **2027-01-01 (partly grantor trusts, 13.18):** the non-grantor part on Form 1041 under normal rules.
  Gate: 2,497 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 210 rules, 1,390 authorities, 712 snapshots.
- **2027-01-01 (entity credits, 13.19):** Form 1065 line 15 and Form 1120-S line 13 credits to each owner's K-1 by share.
  Gate: 2,495 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 210 rules, 1,387 authorities, 712 snapshots.
- **2027-01-01 (entity other deductions codes AB and AE, 13.19):** to each owner's K-1.
  Gate: 2,492 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 210 rules, 1,381 authorities, 712 snapshots.
- **2027-01-01 (entity portfolio deductions code L, 13.19):** Form 1065 line 13e and Form 1120-S line 12e code L to each owner.
  Gate: 2,490 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 210 rules, 1,372 authorities, 712 snapshots.
- **2027-01-01 (entity section 179 deduction, 13.19):** Form 1065 line 12 and Form 1120-S line 11 to each owner's K-1.
  Gate: 2,488 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 210 rules, 1,366 authorities, 712 snapshots.
- **2027-01-01 (Form 1065 Schedule K lines 14b-14c, 13.19):** box 14 codes B and C to individual partners.
  Gate: 2,486 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 210 rules, 1,360 authorities, 712 snapshots.
- **2027-01-01 (excess employer HSA contributions, 12.25):** other income; the HSA guard retired.
  Gate: 2,483 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 210 rules, 1,357 authorities, 712 snapshots.
- **2027-01-01 (your spouse's Form 5329 Part VII, 12.25):** the spouse's excess HSA contributions.
  Gate: 2,478 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,354 authorities, 712 snapshots.
- **2027-01-01 (basis and the at-risk rules with K-1 box 1 income, 13.16):** the income refusal lifted.
  Gate: 2,473 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,354 authorities, 712 snapshots.
- **2027-01-01 (freed K-1 losses larger than passive box 1 income, 13.16):** the rest to Form 8582.
  Gate: 2,472 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,354 authorities, 712 snapshots.
- **2027-01-01 (freed K-1 losses that passive box 1 income absorbs, 13.16):** no Form 8582 loss.
  Gate: 2,472 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,354 authorities, 712 snapshots.
- **2027-01-01 (QBI from a K-1 that basis and the at-risk rules limit, 13.16):** the two limits chained.
  Gate: 2,471 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,354 authorities, 712 snapshots.
- **2027-01-01 (QBI from a passive K-1 that basis or the at-risk rules limit, 13.16):** combined limits.
  Gate: 2,469 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,354 authorities, 712 snapshots.
- **2027-01-01 (Pub. 514 with U.S. capital losses, 13.25):** the U.S. capital loss adjustment.
  Gate: 2,465 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,354 authorities, 712 snapshots.
- **2027-01-01 (a Form 990-T trust with up to eight businesses, 13.24):** columns 5-8.
  Gate: 2,463 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,354 authorities, 712 snapshots.
- **2027-01-01 (Form 1116 gains at 0% or 20% by Pub. 514, 13.25):** with no capital loss.
  Gate: 2,462 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,354 authorities, 712 snapshots.
- **2027-01-01 (a passenger automobile past its recovery period, 13.30):** its unrecovered basis.
  Gate: 2,458 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,352 authorities, 710 snapshots.
- **2027-01-01 (K-1 QBI with at-risk limits, 13.16):** the allowed part, oldest first.
  Gate: 2,453 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,350 authorities, 710 snapshots.
- **2027-01-01 (K-1 QBI with losses basis limits, 13.16):** the allowed part, oldest first.
  Gate: 2,451 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,350 authorities, 710 snapshots.
- **2027-01-01 (K-1 QBI with passive losses, 13.16):** the allowed part and the QBI Loss Tracking Worksheet.
  Gate: 2,448 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,350 authorities, 710 snapshots.
- **2027-01-01 (a short-term rental as a former passive activity, 13.16):** its prior unallowed loss.
  Gate: 2,445 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,350 authorities, 710 snapshots.
- **2027-01-01 (a home rental as a former passive activity, 13.16):** its prior unallowed loss.
  Gate: 2,443 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,350 authorities, 710 snapshots.
- **2027-01-01 (QBI Loss Tracking Worksheet for rentals, 13.16):** prior unallowed losses of a QBI rental.
  Gate: 2,441 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,350 authorities, 710 snapshots.
- **2027-01-01 (Form 1116 Worksheet A on the Schedule D Tax Worksheet, 13.25):** adjusted dividends and line 4g.
  Gate: 2,438 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,349 authorities, 709 snapshots.
- **2027-01-01 (Form 1116 Worksheet A with a line 4g election, 13.25):** the line 4g net capital gain.
  Gate: 2,437 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,349 authorities, 709 snapshots.
- **2027-01-01 (Form 990-T trust with several businesses, 13.24):** Form 8995-A columns for a trust.
  Gate: 2,437 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,349 authorities, 709 snapshots.
- **2027-01-01 (Form 1116 Line 15 Worksheet, 13.25):** short-term losses on Worksheet B.
  Gate: 2,435 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,349 authorities, 709 snapshots.
- **2027-01-01 (Form 1116 capital losses on line 5, 13.25):** Worksheets A and B losses.
  Gate: 2,434 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,349 authorities, 709 snapshots.
- **2027-01-01 (Form 1116 Worksheet A with adjusted dividends, 13.25):** the last QD/CG-worksheet case of the capital gain adjustments.
  Gate: 2,434 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,349 authorities, 709 snapshots.
- **2027-01-01 (Form 1116 Worksheet B, 13.25):** foreign capital gains with adjusted foreign qualified dividends.
  Gate: 2,433 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,349 authorities, 709 snapshots.
- **2027-01-01 (Form 990-T trust QBI carryforward, 13.24):** netted against the business above the threshold.
  Gate: 2,430 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,346 authorities, 709 snapshots.
- **2027-01-01 (2026 finals, 12.19 part 3):** eight more IRS finals replace their drafts; the minimum QBI deduction follows the final definition of aggregate active QBI.
  Gate: 2,428 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,346 authorities, 709 snapshots.
- **2026-12-31 (rental QBI with K-1 columns, 12.5):** the columns are asked, not filled.
  Gate: 2,425 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,346 authorities, 701 snapshots.
- **2026-12-31 (Form 8995-A from the K-1s, 12.5):** up to eight columns, filled from the case's Schedules K-1.
  Gate: 2,425 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,346 authorities, 701 snapshots.
- **2026-12-31 (Form 8962 Part V, year of marriage):** the alternative calculation, with Pub. 974's example as a benchmark.
  Gate: 2,422 tests pass; bench 528/528 (101 source-proven, 427 hand-worked); 211 rules, 1,346 authorities, 701 snapshots.
- **2026-12-31 (cooperative patrons, 12.5):** Schedule D (Form 8995-A) and the DPAD on line 38.
  Gate: 2,414 tests pass; bench 527/527 (100 source-proven, 427 hand-worked); 211 rules, 1,341 authorities, 701 snapshots.
- **2026-12-31 (PTP income from a specified service business, 12.5):** Schedule A (Form 8995-A) Part II.
  Gate: 2,413 tests pass; bench 527/527 (100 source-proven, 427 hand-worked); 211 rules, 1,338 authorities, 700 snapshots.
- **2026-12-31 (Form 8995-A with several businesses, 12.5):** Part II columns and Schedule C loss netting.
  Gate: 2,411 tests pass; bench 527/527 (100 source-proven, 427 hand-worked); 211 rules, 1,338 authorities, 700 snapshots.
- **2026-12-31 (a second Simplified Method Worksheet, 12.22):** two annuities with after-tax contributions.
  Gate: 2,409 tests pass; bench 527/527 (100 source-proven, 427 hand-worked); 211 rules, 1,332 authorities, 696 snapshots.
- **2026-12-31 (Foreign Earned Income Tax Worksheet with Form 8615, 12.15):** a child with excluded foreign income.
  Gate: 2,408 tests pass; bench 527/527 (100 source-proven, 427 hand-worked); 211 rules, 1,332 authorities, 696 snapshots.
- **2026-12-31 (several pensions on line 5a, 12.22):** the Simplified Method with other payments on line 5a.
  Gate: 2,406 tests pass; bench 527/527 (100 source-proven, 427 hand-worked); 211 rules, 1,329 authorities, 696 snapshots.
- **2026-12-31 (Form 7206 line 12, 13.16 part 63):** the Form 2555 exclusion attributable to the business.
  Gate: 2,405 tests pass; bench 527/527 (100 source-proven, 427 hand-worked); 211 rules, 1,326 authorities, 696 snapshots.
- **2026-12-31 (Form 8606 for each spouse, 12.22):** the second Form 8606 on a joint return.
  Gate: 2,404 tests pass; bench 527/527 (100 source-proven, 427 hand-worked); 211 rules, 1,323 authorities, 696 snapshots.
- **2026-12-31 (student loan interest with Form 2555 or 4563):** Pub. 970 Worksheet 4-1.
  Gate: 2,399 tests pass; bench 527/527 (100 source-proven, 427 hand-worked); 210 rules, 1,320 authorities, 696 snapshots.
- **2026-12-31 (Pub. 590-B Worksheet 1-1, 12.22):** IRA contributions and distributions in the same year.
  Gate: 2,399 tests pass; bench 527/527 (100 source-proven, 427 hand-worked); 210 rules, 1,318 authorities, 694 snapshots.
- **2026-12-31 (QSEHRA, 12.9):** Pub. 974 Worksheets N and Q on Form 8962.
  Gate: 2,399 tests pass; bench 526/526 (100 source-proven, 426 hand-worked); 210 rules, 1,316 authorities, 692 snapshots.
- **2026-12-31 (spousal IRA limit, 12.10):** Pub. 590-A per-spouse compensation on joint returns.
  Gate: 2,398 tests pass; bench 526/526 (100 source-proven, 426 hand-worked); 210 rules, 1,314 authorities, 690 snapshots.
- **2026-12-31 (Form 8582 line 6 fix):** modified AGI now takes the HSA deduction (Schedule 1 line 13) into account, as the instructions' "combine all the amounts used to figure adjusted gross income" requires (fed.ind.form_8582 1.2.1; test in tests/test_rentals.py, 114,000). An audit found no other step rebuilding AGI without it.
  Gate: 2,397 tests pass; bench 526/526 (100 source-proven, 426 hand-worked); 210 rules, 1,312 authorities, 690 snapshots.
- **2026-12-31 (social security recipients who contribute to a traditional IRA, 12.10-12.11):** Pub. 590-A Appendix B; the social security worksheet's line 6.
  Gate: 2,397 tests pass; bench 526/526 (100 source-proven, 426 hand-worked); 210 rules, 1,312 authorities, 690 snapshots.
- **2026-12-31 (IRA deduction modified AGI, 12.10):** Pub. 590-A Worksheet 1-1 add-backs; the HSA deduction on IRA worksheet line 4.
  Gate: 2,395 tests pass; bench 526/526 (100 source-proven, 426 hand-worked); 210 rules, 1,310 authorities, 690 snapshots.
- **2026-12-31 (social security with Forms 2555, 4563, 8815 and adoption benefits, 12.11):** Pub. 915 Worksheet 1 line 5.
  Gate: 2,393 tests pass; bench 526/526 (100 source-proven, 426 hand-worked); 210 rules, 1,305 authorities, 688 snapshots.
- **2026-12-31 (social security lump-sum election, 12.11):** Pub. 915 Worksheets 2 and 4.
  Gate: 2,392 tests pass; bench 526/526 (100 source-proven, 426 hand-worked); 210 rules, 1,302 authorities, 688 snapshots.
- **2026-12-31 (Form 8962 Part IV, 12.9):** one allocation of policy amounts with another taxpayer.
  Gate: 2,390 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 210 rules, 1,299 authorities, 685 snapshots.
- **2026-12-31 (premium tax credit for a dependent, 12.9):** no PTC; the person who claims you reconciles the APTC.
  Gate: 2,388 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 210 rules, 1,296 authorities, 685 snapshots.
- **2026-12-31 (Form 461 excess business loss, 13.16 part 88):** section 461(l) figured instead of refused.
  Gate: 2,387 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 210 rules, 1,293 authorities, 685 snapshots.
- **2026-12-31 (Form 5329 Part VII from Form 8889, 12.25 part 3):** excess HSA contributions figured.
  Gate: 2,383 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 208 rules, 1,284 authorities, 682 snapshots.
- **2026-12-31 (Form 8889 for both spouses, 12.25 part 2):** a Form 8889 for each spouse and the line 6 split.
  Gate: 2,382 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 208 rules, 1,281 authorities, 682 snapshots.
- **2026-12-31 (Form 8889 health savings accounts, 12.25 part 1):** HSA deduction, distributions and additional taxes.
  Gate: 2,382 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 208 rules, 1,278 authorities, 682 snapshots.
- **2026-12-31 (Student Loan Interest Deduction Worksheet, 12.9 and 7.6 part 7):** Schedule 1 line 21 figured.
  Gate: 2,376 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,270 authorities, 676 snapshots.
- **2026-12-31 (Form 2210 Schedule AI line 14 with qualified dividends, 12.13):** the annualized QDCG Worksheet.
  Gate: 2,373 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,267 authorities, 676 snapshots.
- **2026-12-31 (Form 2210 line 2 with household employment taxes, 12.13 fix):** Schedule H on line 2.
  Gate: 2,372 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,263 authorities, 674 snapshots.
- **2026-12-31 (Form 2210 Schedule AI, box C, 12.13):** the annualized income installment method.
  Gate: 2,371 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,261 authorities, 674 snapshots.
- **2026-12-31 (FTB 5805 Part III line 10 with FTB 3803 tax, 14.4 part 21):** the child's tax in each annualized column.
  Gate: 2,367 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,257 authorities, 674 snapshots.
- **2026-12-31 (FTB 5805 Worksheet II with payments off their due dates, 14.4 part 20):** the California subsequent-payment computations.
  Gate: 2,366 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,255 authorities, 674 snapshots.
- **2026-12-31 (Form 2210 box D, withholding on its actual dates, 12.13):** the Penalty Worksheet by withholding date.
  Gate: 2,365 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,253 authorities, 674 snapshots.
- **2026-12-31 (Form 2210 estimated payments on their actual dates, 12.13):** the Penalty Worksheet by date.
  Gate: 2,365 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,251 authorities, 674 snapshots.
- **2026-12-31 (California FTB 3506 care outside California and the 50% charitable limit, 14.4 part 19):** in
  California expenses only; cash gifts over half of AGI.
  Gate: 2,365 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,248 authorities, 674 snapshots.
- **2026-12-31 (Form 6251 line 7 with Form 2555 and Part III, 12.12):** the AMT capital gain excess.
  Gate: 2,365 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,242 authorities, 674 snapshots.
- **2026-12-31 (Negative Form 8978 line 14, 12.16):** Schedule 3 line 6l and the Schedule 2 adjustment.
  Gate: 2,365 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,239 authorities, 674 snapshots.
- **2026-12-31 (Form 8962 monthly calculation, 12.9):** lines 12-23; a QSEHRA refused by name.
  Gate: 2,365 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,236 authorities, 674 snapshots.
- **2026-12-31 (Form 6251 Part III with refigured gains, 12.12):** lines 13-15 from the AMT worksheet.
  Gate: 2,364 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,233 authorities, 674 snapshots.
- **2026-12-31 (Form 1041 capital loss limit, 13.18 part 32):** Schedule D Part IV line 20 on Form 1041 line 4.
  Gate: 2,364 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,227 authorities, 674 snapshots.
- **2026-12-31 (Form 6251 line 7 with Form 2555, 12.12):** the AMT Foreign Earned Income Tax Worksheet.
  Gate: 2,362 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,224 authorities, 674 snapshots.
- **2026-12-31 (two Schedules SE with CRP or church income, 13.16 part 87):** lines 1b and 5a per spouse.
  Gate: 2,362 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,221 authorities, 674 snapshots.
- **2026-12-31 (YCTC with no earned income, 14.4 part 18):** FTB 3514 lines 23a-23b.
  Gate: 2,361 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,221 authorities, 674 snapshots.
- **2026-12-31 (Form 2441 line 22, 12.9):** benefits from your own sole proprietorship or partnership.
  Gate: 2,357 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,217 authorities, 674 snapshots.
- **2026-12-31 (Form 4972 multiple recipients, 12.16):** the Step 5 worksheet and the trusts-only rule.
  Gate: 2,354 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,211 authorities, 674 snapshots.
- **2026-12-31 (ATNOLD with disaster losses, 13.20 part 16 and 13.18 part 31):** the two-part limit on Form 6251
  line 2f and Schedule I line 22.
  Gate: 2,353 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,208 authorities, 674 snapshots.
- **2026-12-31 (Form 6251 REMIC floor, 12.12):** line 4 at least Schedule E line 38(c).
  Gate: 2,351 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,202 authorities, 674 snapshots.
- **2026-12-31 (Schedule R deemed allocation, 13.23 part 11):** section 2632(e) for direct skips at death.
  Gate: 2,351 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,199 authorities, 674 snapshots.
- **2026-12-31 (ESBT net investment income tax, 13.18 part 30):** Form 8960 with the S portion added.
  Gate: 2,347 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,195 authorities, 674 snapshots.
- **2026-12-31 (Form 1116 Worksheet A, 13.25 part 10):** the U.S. capital loss adjustment to foreign capital gains.
  Gate: 2,345 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,192 authorities, 674 snapshots.
- **2026-12-31 (Schedule 8812 line 21 with tier 1 RRTA taxes, 12.8):** worksheet lines 8-15.
  Gate: 2,341 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,189 authorities, 674 snapshots.
- **2026-12-31 (FTB 5805 Part III line 6 worksheet, 14.4 part 17):** the annualized itemized deduction limit.
  Gate: 2,340 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,186 authorities, 674 snapshots.
- **2026-12-31 (FTB 3514 Worksheet 4, 14.3 part 12):** the part-year CalEITC, YCTC and FYTC with negative total
  taxable income.
  Gate: 2,340 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,186 authorities, 674 snapshots.
- **2026-12-31 (Form 1116 line 1a with a Form 4952 line 4g election, 13.25 part 9):** elected foreign qualified
  dividends are not adjusted.
  Gate: 2,339 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,186 authorities, 674 snapshots.
- **2026-12-31 (Additional Medicare Tax corrections with nonadministrative errors, 13.28 part 9):** Forms 941-X,
  943-X, 944-X and CT-1 X.
  Gate: 2,339 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,183 authorities, 674 snapshots.
- **2026-12-31 (trust distributions with other tax-exempt income, 13.18 part 29):** Schedule B line 12 when line 11
  includes tax-exempt income other than interest.
  Gate: 2,339 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,171 authorities, 674 snapshots.
- **2026-12-31 (K-1 box 15 code AX, 13.16 part 86):** carbon oxide sequestration credit recapture on Schedule 2
  line 1y.
  Gate: 2,338 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 206 rules, 1,168 authorities, 674 snapshots.
- **2026-12-31 (retained section 197 intangibles with different periods, 13.30 part 15):** the unrecognized loss
  goes by each retained intangible's adjusted basis on the date of the disposition.
  Gate: 2,337 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,156 authorities, 668 snapshots.
- **2026-12-31 (Forms W-2G, 1099-MISC and 1098-E, 7.6 part 6):** three more documents read box by box.
  Gate: 2,336 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,156 authorities, 668 snapshots.
- **2026-12-31 (section 1245(b)(8), 13.30 part 14):** section 197 intangibles sold in one transaction are one section
  1245 property.
  Gate: 2,335 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,156 authorities, 668 snapshots.
- **2026-12-30 (section 197 sale after a basis increase, 13.30 part 13):** an intangible whose basis was increased
  under section 197(f)(1) can be sold.
  Gate: 2,334 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,156 authorities, 668 snapshots.
- **2026-12-30 (gambling business K-1s, 13.16 part 85):** box 11 code K from a gambling business goes on Schedule E
  line 28 instead of being refused.
  Gate: 2,333 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,156 authorities, 668 snapshots.
- **2026-12-30 (optional methods with two Schedules SE, 13.16 part 84):** each spouse may use the Schedule SE
  optional methods on the spouse's own schedule.
  Gate: 2,329 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,156 authorities, 668 snapshots.
- **2026-12-30 (Schedule SE optional methods with K-1s, 13.16 part 83):** partnership box 14 codes A-C feed the
  farm and nonfarm optional methods instead of being refused.
  Gate: 2,326 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,156 authorities, 668 snapshots.
- **2026-12-30 (post-change NOLs, 13.17 part 15):** NOL carryovers that arose after the ownership change are no
  longer refused; only the pre-change losses absorb the section 382 limitation.
  Gate: 2,323 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,156 authorities, 668 snapshots.
- **2026-12-30 (section 382(h)(1)(B), 13.17 part 14):** a net unrealized built-in loss: recognized built-in losses
  absorb the section 382 limitation before NOL carryovers (26 CFR 1.383-1(d)(2)), the rest carried forward.
  Gate: 2,321 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,156 authorities, 668 snapshots.
- **2026-12-30 (section 382(h)(1)(C), 13.17 part 13):** section 338 gain increases the section 382 limitation.
  Gate: 2,317 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,155 authorities, 667 snapshots.
- **2026-12-30 (section 382(h) built-in gain, 13.17 part 12):** a net unrealized built-in gain raises the section 382
  limitation by the year's recognized built-in gains.
  Gate: 2,316 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,155 authorities, 667 snapshots.
- **2026-12-30 (section 382(c)(2), 13.17 part 11):** the built-in gain exception to a zero limitation after a broken
  business continuity is figured instead of refused.
  Gate: 2,313 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,154 authorities, 667 snapshots.
- **2026-12-30 (section 382 change year, 13.17 part 10):** a corporation's NOL deduction in the year that includes
  the ownership change date is figured under section 382(b)(3) instead of refused.
  Gate: 2,312 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,154 authorities, 667 snapshots.
- **2026-12-30 (K-1 box 13 code R, 13.16 part 82):** IRA payments a partnership made for the partner join the IRA
  Deduction Worksheet.
  Gate: 2,307 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,154 authorities, 667 snapshots.
- **2026-12-30 (K-1 code J, 13.16 part 81):** recoveries of tax benefit items from a partnership or S corporation go
  on Schedule 1 line 8z to the extent they reduced last year's tax.
  Gate: 2,306 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,154 authorities, 667 snapshots.
- **2026-12-30 (self-employed plan with an optional method, 13.32 part 17):** the Pub. 560 Deduction Worksheet is
  figured with a Schedule SE optional method for SEP and defined contribution plans.
  Gate: 2,304 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,154 authorities, 667 snapshots.
- **2026-12-30 (reduced stated maximum, 13.30 part 12):** a contingent payment sale whose stated maximum is reduced
  after the year of sale recomputes the gross profit ratio (Treas. Reg. 15a.453-1(c)(2)) instead of refusing.
  Gate: 2,303 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,154 authorities, 667 snapshots.
- **2026-12-30 (Form 2441 Part III, married filing separately):** dependent care benefits on a separate return are
  figured (line 19 and the halved line 21 limit) instead of abstaining.
  Gate: 2,296 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,154 authorities, 667 snapshots.
- **2026-12-30 (former passive farm, 13.32 part 16):** a farm with material participation and a prior-year
  unallowed loss now follows the Form 8582 former passive activity rule instead of being refused.
  Gate: 2,292 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,154 authorities, 667 snapshots.
- **2026-12-30 (passive farm, 13.32 part 15):** Schedule F without material participation goes through Form 8582 with
  the K-1 and rental activities instead of being refused; its allowed amount is Schedule F line 34 and its unallowed
  loss carries forward.
  Gate: 2,291 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,154 authorities, 667 snapshots.
- **2026-12-30 (section 904(g)(5) election, 13.25 part 8):** 26 U.S.C. 904 stored; an elected overall domestic loss
  recapture percentage up to 100% for pre-2018 unused losses, replacing the blanket refusal; mixed balances refused by name.
  Gate: 2,285 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,154 authorities, 667 snapshots.
- **2026-12-30 (loss category receiving recharacterized income, 13.25 part 7):** fixed a silent error: an overall
  domestic loss recaptured into a Form 1116 category whose own loss was allocated to the other category left its line 17
  negative, so the recapture gave no credit. Per Treas. Reg. 1.904(g)-3 Example 6 the category starts from zero; the
  rest of a netted separate limitation loss account is now recaptured the same way instead of being refused.
  Gate: 2,281 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,153 authorities, 666 snapshots.
- **2026-12-30 (netting separate limitation loss accounts, 13.25 part 6):** Treas. Reg. 1.904(g)-3 stored; a loss
  in one Form 1116 category that reduces income in the other now nets against that category's prior separate
  limitation loss account before recapture. Two hand-worked tests (passive loss against a general account, general
  loss against a passive account); the refusal narrows to a prior account larger than the new loss.
  Gate: 2,280 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,153 authorities, 666 snapshots.
- **2026-12-30 (examples resolve completely):** a check of every README example found five owing their whole tax
  with no withholding (so the estimated tax penalty guard fired) and the foreign tax credit example asked for the
  passive category's line 3d with no passive income. Form 1116 line 3f no longer asks line 3d for a category with no
  income, taxes or carryover (fed.ind.form_1116 1.6.2), the five examples have W-2 withholding, and
  tests/test_examples.py resolves all 13 `irontax resolve` examples with nothing missing, refused or guarded.
  Gate: 2,278 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,152 authorities, 665 snapshots.
- **2026-12-30 (wholly grantor type trust, 13.18 part 28):** Form 1041 with the entity information only.
  Gate: 2,264 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,152 authorities, 665 snapshots.
- **2026-12-30 (Schedule P (540NR) with stated adjustments, 14.4 part 16):** the nonresident AMT and Part III
  credit limit with stated AMT adjustments.
  Gate: 2,261 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,152 authorities, 665 snapshots.
- **2026-12-30 (installment sale of a home with a home office, 13.30 part 11):** the depreciation is not
  excluded and is reported first as unrecaptured section 1250 gain.
  Gate: 2,262 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,152 authorities, 665 snapshots.
- **2026-12-30 (California business credit limitation, 14.4 part 15):** the $5,000,000 limit, the disallowed
  credits reported for carryover.
  Gate: 2,256 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,149 authorities, 662 snapshots.
- **2026-12-30 (release check, 7.7 part 5):** the built wheel installs and runs on its own; packaging test.
  Gate: 2,252 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,149 authorities, 662 snapshots.
- **2026-12-30 (K-1 code E, 13.16 part 80):** the rehabilitation credit from K-1s on Form 3468 Part VII.
  Gate: 2,250 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,149 authorities, 662 snapshots.
- **2026-12-30 (Form 8582-CR Part III, 13.16 part 79):** rehabilitation and pre-1990 housing credits allowed.
  Gate: 2,246 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,147 authorities, 660 snapshots.
- **2026-12-30 (section 384, 13.17 part 9):** preacquisition losses kept off recognized built-in gains.
  Gate: 2,243 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,147 authorities, 660 snapshots.
- **2026-12-30 (Form 1099-B sales, 7.6 part 5):** the sale on a 1099-B becomes a Form 8949 transaction.
  Gate: 2,236 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,142 authorities, 659 snapshots.
- **2026-12-30 (Forms 1098, 1099-G and 1099-NEC, 7.6 part 4):** three more documents read box by box.
  Gate: 2,234 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,142 authorities, 659 snapshots.
- **2026-12-30 (document upload in the GUI and REST, 7.6 part 3):** POST /api/extract and a document picker.
  Gate: 2,233 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,142 authorities, 659 snapshots.
- **2026-12-30 (MCP irontax_extract, 7.6 part 2):** an agent turns the client's W-2 and 1099 PDFs into facts.
  Gate: 2,232 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,142 authorities, 659 snapshots.
- **2026-12-30 (irontax extract, 7.6 part 1):** facts from fillable IRS Forms W-2, 1099-INT, 1099-DIV and 1099-R,
  box by box from the forms' own captions, with document provenance.
  Gate: 2,231 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,142 authorities, 659 snapshots.
- **2026-12-30 (Form 540NR Schedule S for up to six states, 14.3 part 11):** a part-year resident's credits for
  taxes paid to three to six other states.
  Gate: 2,224 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,142 authorities, 659 snapshots.
- **2026-12-30 (K-1 code BC, 13.16 part 78):** section 6418 transferee credits from partnership and S corporation
  K-1s on the stated Form 3800 Part III line, passive ones on Form 8582-CR line 4a.
  Gate: 2,223 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,142 authorities, 659 snapshots.
- **2026-12-30 (Form 8912 from K-1 codes AP-AU, 13.16 part 77):** bond credits on Form 8912 lines 2-12 and Schedule 3
  line 6k, the CREB pass-through limit and the qualified bond carryforward.
  Gate: 2,219 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 205 rules, 1,142 authorities, 659 snapshots.
- **2026-12-30 (Form 8615 with Schedule J, 13.32 part 14):** lines 9, 10, 15, 17 and 18.
  Gate: 2,214 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,124 authorities, 657 snapshots.
- **2026-12-30 (Schedule J base years on the Schedule D Tax Worksheet, 13.32 part 13):** 2021-2023 Schedule D
  instructions stored; 12 authority records.
  Gate: 2,209 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,121 authorities, 657 snapshots.
- **2026-12-30 (example check):** all 16 examples resolve; `irontax resolve` on a payroll case (employees by quarter)
  now says to run `irontax payroll` instead of asking for a filing status (tests/test_mcp_cases.py).
  Gate: 2,207 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,109 authorities, 654 snapshots.
- **2026-12-30 (Schedule J, Foreign Earned Income with dividends, 13.32 part 12):** the capital gain excess.
  Gate: 2,206 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,109 authorities, 654 snapshots.
- **2026-12-30 (Schedule J with the Foreign Earned Income Tax Worksheet, 13.32 part 11):** this year and base years.
  Gate: 2,206 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,109 authorities, 654 snapshots.
- **2026-12-30 (Form 1062 with Schedule J, 13.32 part 10):** line 9 refigures Schedule J on line 8.
  Gate: 2,203 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,106 authorities, 654 snapshots.
- **2026-12-30 (Schedule J base-year worksheets, 13.32 part 9):** base years with qualified dividends or capital gain.
  Gate: 2,200 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,105 authorities, 654 snapshots.
- **2026-12-30 (Schedule J with the Schedule D Tax Worksheet, 13.32 part 8):** also fixes line 32 in the Form 8582-CR worksheet copies.
  Gate: 2,197 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,102 authorities, 654 snapshots.
- **2026-12-30 (CLI interview, 7.7 part 4):** `irontax resolve --ask` asks for missing facts.
  Gate: 2,194 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,102 authorities, 654 snapshots.
- **2026-12-30 (GUI questions and case lists, 7.7 part 3):** the GUI asks for missing facts and takes K-1s.
  Gate: 2,192 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,102 authorities, 654 snapshots.
- **2026-12-30 (K-1 codes F and G, 13.16 part 76):** other rental credits on their stated Form 3800 line.
  Gate: 2,191 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,102 authorities, 654 snapshots.
- **2026-12-30 (REST whole cases, 7.7 part 2):** POST /api/resolve takes the whole case.
  Gate: 2,189 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,102 authorities, 654 snapshots.
- **2026-12-30 (MCP whole cases and agent instructions, 7.7 part 1):** K-1s and other case lists over MCP.
  Gate: 2,188 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,102 authorities, 654 snapshots.
- **2026-12-30 (Form 8582-CR with the Schedule D Tax Worksheet, 13.16 part 75):** lines 6, 15 and 35.
  Gate: 2,186 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,102 authorities, 654 snapshots.
- **2026-12-30 (estate and trust passive credits, 13.16 part 74):** Form 1041 K-1 credits through Form 8582-CR.
  Gate: 2,185 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,102 authorities, 654 snapshots.
- **2026-12-30 (two Schedules S on Form 540NR, 14.3 part 10):** a part-year resident's credit for two states.
  Gate: 2,183 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,102 authorities, 654 snapshots.
- **2026-12-30 (Schedule S for part-year residents, 14.3 part 9):** the other state tax credit on Form 540NR.
  Gate: 2,182 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,102 authorities, 654 snapshots.
- **2026-12-30 (Form 8582-CR Part IV, 13.16 part 73):** post-1989 low-income housing credits from passive K-1s.
  Gate: 2,180 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,100 authorities, 654 snapshots.
- **2026-12-30 (Form 8582-CR Part II, 13.16 part 72):** the $25,000 special allowance for rental real estate credits.
  Gate: 2,176 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,100 authorities, 654 snapshots.
- **2026-12-30 (Form 8582-CR line 6 with the QDCG worksheet, 13.16 part 71):** the tax without net passive income.
  Gate: 2,173 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,100 authorities, 654 snapshots.
- **2026-12-30 (Form 8582-CR Worksheets 8-9, 13.16 part 70):** line 37 shared between specified and other credits.
  Gate: 2,172 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,100 authorities, 654 snapshots.
- **2026-12-30 (Form 8582-CR line 4, 13.16 part 69):** passive K-1 credits limited to the tax on net passive income.
  Gate: 2,172 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 204 rules, 1,100 authorities, 654 snapshots.
- **2026-12-30 (K-1 code AC, 13.16 part 68):** the biodiesel and SAF credit through Form 8864 to Form 3800.
  Gate: 2,160 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 203 rules, 1,094 authorities, 650 snapshots.
- **2026-12-30 (K-1 codes P-U, 13.16 part 67):** cooperative investment credits through Form 3468 to Form 3800.
  Gate: 2,160 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 203 rules, 1,090 authorities, 648 snapshots.
- **2026-12-30 (section 382 limitation, 13.17 part 8):** pre-change NOLs capped by value x long-term tax-exempt rate.
  Gate: 2,160 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 203 rules, 1,087 authorities, 645 snapshots.
- **2026-12-30 (K-1 code H, 13.16 part 66):** the undistributed capital gains credit on Schedule 3 line 13a.
  Gate: 2,152 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 203 rules, 1,083 authorities, 644 snapshots.
- **2026-12-30 (Schedule J with the QDCG worksheet, 13.32 part 7):** line 4 on Schedule J line 3.
  Gate: 2,151 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 203 rules, 1,083 authorities, 644 snapshots.
- **2026-12-30 (K-1 code AN with farm income averaging, 13.32 part 6):** elects Schedule J.
  Gate: 2,150 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 203 rules, 1,083 authorities, 644 snapshots.
- **2026-12-30 (Form 7206 with an optional method, 13.32 part 5):** Schedule SE line 4b on Form 7206 lines 4-5.
  Gate: 2,150 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 203 rules, 1,083 authorities, 644 snapshots.
- **2026-12-30 (farm issues, 13.32 part 4):** Schedule F triggers the SE, QBI and NOL issues and counts as a business.
  Gate: 2,149 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 203 rules, 1,083 authorities, 644 snapshots.
- **2026-12-30 (farm at-risk loss, 13.32 part 3):** Form 6198 for a Schedule F loss.
  Gate: 2,147 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 203 rules, 1,083 authorities, 644 snapshots.
- **2026-12-30 (farm plan worksheet, 13.32 part 2):** Pub. 560 step 1 from Schedule F.
  Gate: 2,143 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 203 rules, 1,083 authorities, 642 snapshots.
- **2026-12-30 (penalty waiver requests, 13.32 part 1):** Form 2210 boxes A-B and Form 2210-F box A.
  Gate: 2,140 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 203 rules, 1,083 authorities, 642 snapshots.
- **2026-12-30 (Form 2210-F, 13.31 done):** farmers' and fishers' estimated tax penalty; 13.31 ticked, its named
  refusals move to 13.32.
  Gate: 2,137 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 203 rules, 1,083 authorities, 642 snapshots.
- **2026-12-30 (Schedule J, 13.31 part 4):** income averaging for farming and fishing income.
  Gate: 2,132 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 201 rules, 1,079 authorities, 638 snapshots.
- **2026-12-30 (Schedule SE optional methods, 13.31 part 3):** Part II, with earned income; CRP payments kept in
  the California EITC and the dependent standard deduction.
  Gate: 2,127 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 200 rules, 1,073 authorities, 632 snapshots.
- **2026-12-29 (CRP payments out of earned income, gap under 13.31):** EIC Worksheet B line 1a is Schedule SE line 3.
  Gate: 2,120 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 200 rules, 1,073 authorities, 632 snapshots.
- **2026-12-29 (Schedule SE lines 1b and 5a, 13.31 part 2):** CRP payments and church employee income.
  Gate: 2,119 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 200 rules, 1,073 authorities, 632 snapshots.
- **2026-12-29 (Schedule F, 13.31 part 1):** net farm profit on Schedule 1 line 6 and Schedule SE line 1a.
  Gate: 2,118 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 200 rules, 1,073 authorities, 632 snapshots.
- **2026-12-29 (two Schedules SE, gap closed under 4.2):** both spouses self-employed on a joint return.
  Gate: 2,112 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 199 rules, 1,067 authorities, 626 snapshots.
- **2026-12-29 (Schedule S for up to six states, 14.3 part 8):** a separate Schedule S for each state.
  Gate: 2,109 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 199 rules, 1,064 authorities, 623 snapshots.
- **2026-12-29 (Form 8839 Part III, 13.27 part 13):** employer-provided adoption benefits on line 1f.
  Gate: 2,107 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 199 rules, 1,064 authorities, 623 snapshots.
- **2026-12-29 (partnership box 13 code N, 13.16 part 65):** educational assistance on Schedule E line 28.
  Gate: 2,105 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 199 rules, 1,064 authorities, 623 snapshots.
- **2026-12-29 (RDPs from a pro forma federal return, 14.4 part 14):** the Form 540 line 13 route for RDPs.
  Gate: 2,104 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 199 rules, 1,064 authorities, 623 snapshots.
- **2026-12-29 (Schedule P (540NR) Part III, 14.4 part 13):** the same credit limitation on Form 540NR.
  Gate: 2,103 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 199 rules, 1,064 authorities, 623 snapshots.
- **2026-12-29 (Schedule P Part III, 14.4 part 12):** special credits limited by the tentative minimum tax.
  Gate: 2,102 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 199 rules, 1,064 authorities, 623 snapshots.
- **2026-12-29 (FTB 3800 with a Form 540NR parent, 14.4 part 11):** the two Form 540NR worksheets.
  Gate: 2,101 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 199 rules, 1,064 authorities, 623 snapshots.
- **2026-12-29 (FTB 3803 for each child, 14.4 part 10):** California's form for each listed child.
  Gate: 2,101 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 199 rules, 1,064 authorities, 623 snapshots.
- **2026-12-29 (Form 8814 for more than one child, 14.4 part 9):** form_8814_children, one form each, added.
  Gate: 2,100 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 199 rules, 1,064 authorities, 623 snapshots.
- **2026-12-29 (Schedule A line 3 in cents):** the 7.5% medical floor was carried unrounded (a medical deduction of
  2,071.91725 on the part 64 case); it is now rounded to cents like the other worksheet lines (fed.ind.schedule_a 1.8.1).
  Gate: 2,095 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 199 rules, 1,064 authorities, 623 snapshots.
- **2026-12-29 (partnership box 13 code M, 13.16 part 64):** medical insurance to Form 7206, the rest to Schedule A.
  Gate: 2,095 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 199 rules, 1,064 authorities, 623 snapshots.
- **2026-12-29 (Form 7206 self-employed health insurance, 13.16 part 63):** Schedule 1 line 17 figured.
  Gate: 2,093 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 199 rules, 1,064 authorities, 623 snapshots.
- **2026-12-29 (K-1 code L portfolio deductions, 13.16 part 62):** to Schedule A line 16 after the basis limit.
  Gate: 2,086 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,058 authorities, 617 snapshots.
- **2026-12-29 (S corporation box 10 code G, 13.16 part 61):** the section 956 inclusion to Schedule 1 line 8n.
  Gate: 2,084 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,058 authorities, 617 snapshots.
- **2026-12-29 (partnership box 11 code L, 13.16 part 60):** section 751(b) distribution gain to Form 4797 line 10.
  Gate: 2,083 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,055 authorities, 617 snapshots.
- **2026-12-29 (FTB 5805 return filed before February 1, 14.4 part 8):** tax paid with the return in column (d).
  Gate: 2,082 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,055 authorities, 617 snapshots.
- **2026-12-29 (FTB 5805 annualized method on Form 540NR, 14.4 part 7):** Worksheet I into Part III line 12.
  Gate: 2,078 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,055 authorities, 617 snapshots.
- **2026-12-29 (FTB 5805 annualized method, 14.4 part 6):** Part III into Worksheet II line 1 on Form 540.
  Gate: 2,076 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,053 authorities, 617 snapshots.
- **2026-12-29 (partnership box 11 code Q, 13.16 part 59):** Fannie Mae and Freddie Mac preferred stock to Schedule D.
  Gate: 2,072 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (partnership box 11 code R, 13.16 part 58):** specially allocated ordinary gain to Form 4797 line 10.
  Gate: 2,071 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (partnership box 13 code AD, 13.16 part 57):** oil and gas working interest interest to Form 4952.
  Gate: 2,070 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (K-1 code AC, 13.16 part 56):** debt-financed distribution interest by the use of the proceeds.
  Gate: 2,069 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (partnership box 13 code AE, 13.16 part 55):** portfolio deductions reduce basis only.
  Gate: 2,067 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (K-1 code AB, 13.16 part 54):** the early withdrawal penalty to Schedule 1 line 18, limited by basis.
  Gate: 2,066 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (K-1 CCF withdrawals, 13.16 part 53):** Schedule 2 line 17z from the stated tax and interest.
  Gate: 2,064 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (K-1 code AJ, 13.16 part 52):** the excess business loss statement as information.
  Gate: 2,062 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (partnership box 20 code AI, 13.16 part 51):** section 409A tax to Schedule 2 line 17h.
  Gate: 2,062 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (partnership box 20 codes X, AA and AX, 13.16 part 50):** information codes.
  Gate: 2,061 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (partnership box 20 code AQ, 13.16 part 49):** Schedule SE line 1b.
  Gate: 2,061 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (partnership box 20 codes AN and AO, 13.16 part 48):** information codes.
  Gate: 2,060 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (S corporation box 17 codes AA-AC and AN, 13.16 part 47):** information codes.
  Gate: 2,060 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (partnership box 20 codes V, AE-AG and AY, 13.16 part 46):** information codes.
  Gate: 2,059 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (K-1 code L, 13.16 part 45):** the empowerment zone employment credit on Form 8844 line 3.
  Gate: 2,058 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (K-1 credit codes, 13.16 part 44):** S corporation box 13 and the production and employer credits.
  Gate: 2,058 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (partnership box 15 credits, 13.16 part 43):** Form 3800 Part III and line 25c.
  Gate: 2,056 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (Form 8995-A for a Form 990-T trust, 13.24 part 12):** over the threshold, one business.
  Gate: 2,050 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (Schedule A (Form 990-T) Part VII set-asides, 13.24 part 11):** section 512(a)(3)(E).
  Gate: 2,049 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,049 authorities, 617 snapshots.
- **2026-12-29 (Schedule A (Form 990-T) Part VI, 13.24 part 10):** controlled organizations.
  Gate: 2,049 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,048 authorities, 616 snapshots.
- **2026-12-29 (Schedule A (Form 990-T) Parts VII-IX, 13.24 part 9):** investment income, exploited activities, advertising.
  Gate: 2,047 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 198 rules, 1,048 authorities, 616 snapshots.
- **2026-12-29 (Schedule A (Form 990-T) lines, 13.24 part 8):** Parts I-V and X line by line.
  Gate: 2,043 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 197 rules, 1,048 authorities, 616 snapshots.
- **2026-12-29 (Schedule R-1 (Form 706), 13.23 part 10):** the trustee's GST tax on direct skips from trusts.
  Gate: 2,037 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 195 rules, 1,047 authorities, 615 snapshots.
- **2026-12-29 (Schedule R (Form 706), 13.23 part 9):** GST tax on direct skips at death.
  Gate: 2,032 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 194 rules, 1,044 authorities, 613 snapshots.
- **2026-12-29 (Line 7 Worksheet Part B line 6, 13.23 part 8):** gifts on which tax was paid, for the DSUE.
  Gate: 2,026 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 193 rules, 1,042 authorities, 612 snapshots.
- **2026-12-29 (Form 706 Line 4 and Line 7 Worksheets, 13.23 part 7):** gift tax payable at date-of-death rates.
  Gate: 2,025 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 193 rules, 1,042 authorities, 612 snapshots.
- **2026-12-29 (Worksheet for Schedule B, 13.23 part 6):** prior-period credit recalculated row by row.
  Gate: 2,018 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 193 rules, 1,042 authorities, 612 snapshots.
- **2026-12-29 (529 election on a direct skip, 13.23 part 5):** this year's fifth is the direct skip.
  Gate: 2,003 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 193 rules, 1,042 authorities, 612 snapshots.
- **2026-12-29 (indirect skips, 13.23 part 4):** Schedule D Part 2 lines 5-6 with the section 2632(c) allocation.
  Gate: 2,001 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 193 rules, 1,042 authorities, 612 snapshots.
- **2026-12-29 (direct skips to a trust, 13.23 part 3):** section 2642(c)(2) decides the nontaxable portion.
  Gate: 1,998 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 193 rules, 1,042 authorities, 612 snapshots.
- **2026-12-29 (separate shares, 13.18 part 27):** DNI and the distribution deduction are figured share by share.
  Gate: 1,993 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 193 rules, 1,042 authorities, 612 snapshots.
- **2026-12-29 (contingent sales with no stated maximum, 13.30 part 10):** basis is recovered over the fixed period or 15 years.
  Gate: 1,987 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 193 rules, 1,039 authorities, 609 snapshots.
- **2026-12-29 (final-year box 11, 13.18 part 26):** excess deductions and carryovers go to the succeeding beneficiaries.
  Gate: 1,981 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 193 rules, 1,039 authorities, 609 snapshots.
- **2026-12-29 (box 9 codes B and C, 13.18 part 25):** depletion and amortization are shared with beneficiaries.
  Gate: 1,975 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 193 rules, 1,035 authorities, 605 snapshots.
- **2026-12-29 (ESBTs, 13.18 part 24):** an ESBT's S portion is taxed at 37% on the ESBT Tax Worksheet.
  Gate: 1,974 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 193 rules, 1,033 authorities, 603 snapshots.
- **2026-12-29 (box 9 depreciation, 13.18 part 23):** beneficiaries share depreciation on the income allocable to each.
  Gate: 1,971 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 192 rules, 1,032 authorities, 602 snapshots.
- **2026-12-29 (beneficiaries' K-1s, 13.18 part 22):** a trust's DNI goes to its beneficiaries by tier and class.
  Gate: 1,968 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 192 rules, 1,031 authorities, 601 snapshots.
- **2026-12-29 (Schedule I line 53, 13.18 part 21):** a foreign tax credit no longer blocks a trust with no AMT.
  Gate: 1,955 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 192 rules, 1,025 authorities, 595 snapshots.
- **2026-12-29 (Schedule I ATNOLD, 13.18 part 20):** an estate's or trust's ATNOLD is limited to 90% of AMTI.
  Gate: 1,954 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 192 rules, 1,025 authorities, 595 snapshots.
- **2026-12-29 (Schedule I, 13.18 part 19):** an estate's or trust's AMT is figured on Schedule I Parts I-IV.
  Gate: 1,953 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 192 rules, 1,025 authorities, 595 snapshots.
- **2026-12-29 (contingent payment sales, 13.30 part 9):** a stated maximum selling price is the selling price.
  Gate: 1,945 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 191 rules, 1,019 authorities, 589 snapshots.
- **2026-12-29 (Form 8824 installment notes, 13.30 part 8):** an exchange with a note reports its gain on Form 6252 (section 453(f)(6)).
  Gate: 1,939 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 191 rules, 1,018 authorities, 588 snapshots.
- **2026-12-29 (section 197(f)(1), 13.30 part 7):** a disallowed intangible loss raises the retained intangibles' bases.
  Gate: 1,934 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 191 rules, 1,017 authorities, 587 snapshots.
- **2026-12-29 (partnership box 14 codes B and C, 13.16 part 42):** gross farming and nonfarm income as information.
  Gate: 1,932 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 191 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (S corporation section 179, 13.16 part 41):** box 11 through Form 7203 line 41 and Form 4562.
  Gate: 1,931 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 191 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (partnership section 179, 13.16 part 40):** box 12 through Form 4562 to Schedule E.
  Gate: 1,929 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 191 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (an estate's or trust's NOL, 13.20 part 6):** Form 172 Part I for Form 1041.
  Gate: 1,923 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 191 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (Schedule A medical deduction with AGI below zero):** line 4 is at most line 1 (IRC 213(a)); before, a
  negative line 3 added 7.5% of the loss to the deduction. Rule fed.ind.schedule_a 1.8.0.
  Gate: 1,921 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (a loss year's ATNOL, 13.20 part 5):** the year's ATNOL carried to next year.
  Gate: 1,918 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (estate and trust K-1 credits, 13.18 part 18):** box 13 codes C, D, E, H, L, S and T on Form 3800.
  Gate: 1,916 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (estate and trust K-1 itemized deductions on termination, 13.18 part 17):** box 11 code B on Schedule A.
  Gate: 1,913 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (estate and trust K-1 foreign taxes and farming income, 13.18 part 16):** box 14 codes B and F.
  Gate: 1,912 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (estate and trust K-1 tax-exempt interest and investment income, 13.18 part 15):** box 14 codes A and E.
  Gate: 1,911 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (estate and trust K-1 AMT capital gain parts, 13.18 part 14):** box 12 codes B-F set amt_gains_refigured.
  Gate: 1,910 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (estate and trust K-1 AMT codes G-J, 13.18 part 13):** box 12 codes G-I on Form 6251; code J for Form 8801.
  Gate: 1,909 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (estate and trust K-1 directly apportioned deductions, 13.18 part 12):** box 9 netted with its activity.
  Gate: 1,908 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (estate and trust K-1 excess deductions on termination, 13.18 part 11):** box 11 code A on Schedule 1 line 24k.
  Gate: 1,908 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (estate and trust K-1 section 199A information, 13.18 part 10):** box 14 code I to the QBI deduction.
  Gate: 1,907 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (estate and trust K-1 business and rental income, 13.18 part 9):** boxes 6-8 on Schedule E line 33 and Form 8582.
  Gate: 1,905 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (estate and trust K-1 portfolio income, 13.18 part 8):** box 5 on Schedule E line 33 and Form 8960.
  Gate: 1,896 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,016 authorities, 586 snapshots.
- **2026-12-29 (estate and trust K-1 AMT adjustment, 13.18 part 7):** box 12 code A on Form 6251 line 2j.
  Gate: 1,895 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-29 (estate and trust K-1 NIIT adjustment, 13.18 part 6):** box 14 code H on Form 8960 line 7 and MAGI.
  Gate: 1,893 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-29 (estate and trust K-1 estimated taxes, 13.18 part 5):** box 13 code A as a January 15 payment.
  Gate: 1,892 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (estate and trust K-1 NOL and ATNOL carryovers, 13.18 part 4):** box 11 codes E and F.
  Gate: 1,890 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (estate and trust K-1 capital loss carryovers, 13.18 part 3):** box 11 codes C and D, with both worksheets.
  Gate: 1,889 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (estate and trust K-1s, 13.18 part 2):** the beneficiary's Schedule K-1 (Form 1041) boxes 1-4c, 10 and 13 code B.
  Gate: 1,887 tests pass; bench 525/525 (99 source-proven, 426 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (partnership box 20 code N, 13.16 part 39):** business interest expense accepted as information.
  Gate: 1,874 tests pass; bench 524/524 (99 source-proven, 425 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (partner property distributions, 13.19 part 23):** Schedule K line 19b to each partner's box 19 code C.
  Gate: 1,873 tests pass; bench 524/524 (99 source-proven, 425 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (partnership box 19 code D, 13.16 part 38):** deemed distributions checked against worksheet line 9c.
  Gate: 1,872 tests pass; bench 523/523 (99 source-proven, 424 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (partnership box 19 code C, 13.16 part 37):** property distributions on worksheet line 8c.
  Gate: 1,871 tests pass; bench 523/523 (99 source-proven, 424 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (S corporation box 16 code E, 13.16 part 36):** loan repayments checked against Form 7203 line 19.
  Gate: 1,870 tests pass; bench 523/523 (99 source-proven, 424 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (Schedule K AMT items, 13.19 part 22):** Form 1065 lines 17a-17c and Form 1120-S lines 15a-15c split to each owner.
  Gate: 1,869 tests pass; bench 523/523 (99 source-proven, 424 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (K-1 AMT items, 13.16 part 35):** box 17 / box 15 codes A-C on Form 6251 lines 2l, 2k and 2d.
  Gate: 1,868 tests pass; bench 522/522 (99 source-proven, 423 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (Schedule K non-portfolio capital gain, 13.19 part 21):** Form 1065 line 11 code S split to each partner.
  Gate: 1,866 tests pass; bench 521/521 (99 source-proven, 422 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (K-1 non-portfolio capital gain, 13.16 part 34):** box 11 / box 10 code S on Schedule D lines 5 and 12.
  Gate: 1,865 tests pass; bench 520/520 (99 source-proven, 421 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (Schedule K involuntary conversions, 13.19 part 20):** code B split to each owner; S corporation net-loss check.
  Gate: 1,862 tests pass; bench 519/519 (99 source-proven, 420 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (K-1 involuntary conversions, 13.16 part 33):** box 11 / box 10 code B on Form 4684 line 34.
  Gate: 1,860 tests pass; bench 518/518 (99 source-proven, 419 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (Schedule K gambling gains and losses, 13.19 part 19):** Form 1065 line 11 and Form 1120-S line 10 code K split to each owner.
  Gate: 1,858 tests pass; bench 517/517 (99 source-proven, 418 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (K-1 gambling gains and losses, 13.16 part 32):** box 11 / box 10 code K to lines 8b and Schedule A; Form 6198 gaps closed.
  Gate: 1,857 tests pass; bench 516/516 (99 source-proven, 417 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (gambling winnings and losses, 12.24):** Schedule 1 line 8b; Schedule A line 16, 2026 line 17a at 90%.
  Gate: 1,853 tests pass; bench 515/515 (99 source-proven, 416 hand-worked); 190 rules, 1,013 authorities, 583 snapshots.
- **2026-12-28 (Schedule K GILTI and subpart F, 13.19 part 18):** an S corporation's inclusions to each shareholder's K-1.
  Gate: 1,849 tests pass; bench 513/513 (99 source-proven, 414 hand-worked); 190 rules, 1,003 authorities, 583 snapshots.
- **2026-12-28 (S corporation GILTI and subpart F inclusions, 13.16 part 31):** box 10 codes E and F to lines 8o and 8n.
  Gate: 1,848 tests pass; bench 512/512 (99 source-proven, 413 hand-worked); 190 rules, 1,003 authorities, 583 snapshots.
- **2026-12-28 (15 more final 2026 releases, 12.19 part 2):** drafts replaced; Form 5329 line 61 capped by the account value.
  Gate: 1,847 tests pass; bench 511/511 (99 source-proven, 412 hand-worked); 190 rules, 1,003 authorities, 583 snapshots.
- **2026-12-28 (final 2026 Schedule 8812 instructions, 12.19 part 1):** the four 8812 records leave the draft.
  Gate: 1,847 tests pass; bench 510/510 (99 source-proven, 411 hand-worked); 190 rules, 1,003 authorities, 568 snapshots.
- **2026-12-28 (Schedule K cancellation of debt, 13.19 part 17):** a partnership's COD to each partner's K-1.
  Gate: 1,847 tests pass; bench 510/510 (99 source-proven, 411 hand-worked); 190 rules, 1,003 authorities, 567 snapshots.
- **2026-12-28 (K-1 cancellation of debt, 13.16 part 30):** box 11 code E to Schedule 1 line 8c.
  Gate: 1,846 tests pass; bench 509/509 (99 source-proven, 410 hand-worked); 190 rules, 1,003 authorities, 567 snapshots.
- **2026-12-28 (Schedule K section 1256 contracts, 13.19 part 16):** entity section 1256 net to each owner's K-1.
  Gate: 1,845 tests pass; bench 508/508 (99 source-proven, 409 hand-worked); 190 rules, 1,003 authorities, 567 snapshots.
- **2026-12-28 (K-1 section 1256 contracts, 13.16 part 29):** box 11 / box 10 code C through basis to Form 6781.
  Gate: 1,844 tests pass; bench 507/507 (99 source-proven, 408 hand-worked); 190 rules, 1,003 authorities, 567 snapshots.
- **2026-12-28 (Form 6781, 13.16 part 28):** section 1256 contracts, 40% short-term and 60% long-term on Schedule D.
  Gate: 1,842 tests pass; bench 506/506 (99 source-proven, 407 hand-worked); 190 rules, 1,003 authorities, 567 snapshots.
- **2026-12-28 (Schedule K royalty deductions, 13.19 part 15):** entity royalty deductions to each owner's K-1.
  Gate: 1,833 tests pass; bench 505/505 (99 source-proven, 406 hand-worked); 189 rules, 1,000 authorities, 564 snapshots.
- **2026-12-28 (K-1 royalty deductions, 13.16 part 27):** code I to Schedule E line 19; S corporation Form 6198 fix.
  Gate: 1,832 tests pass; bench 504/504 (99 source-proven, 405 hand-worked); 189 rules, 1,000 authorities, 564 snapshots.
- **2026-12-28 (Schedule K foreign taxes, 13.19 part 14):** entity foreign taxes to each owner's K-1.
  Gate: 1,829 tests pass; bench 503/503 (99 source-proven, 404 hand-worked); 189 rules, 1,000 authorities, 564 snapshots.
- **2026-12-28 (K-1 foreign taxes, 13.16 part 26):** box 21 / box 16 code F through the basis limit; credit from K-3.
  Gate: 1,828 tests pass; bench 502/502 (99 source-proven, 403 hand-worked); 189 rules, 1,000 authorities, 564 snapshots.
- **2026-12-28 (Schedule K investment income, 13.19 part 13):** entity investment income and expenses to each owner.
  Gate: 1,826 tests pass; bench 501/501 (99 source-proven, 402 hand-worked); 189 rules, 1,000 authorities, 564 snapshots.
- **2026-12-28 (K-1 investment income and expenses, 13.16 part 25):** box 20 / box 17 codes A and B to Form 4952.
  Gate: 1,825 tests pass; bench 500/500 (99 source-proven, 401 hand-worked); 189 rules, 1,000 authorities, 564 snapshots.
- **2026-12-28 (Schedule K investment interest, 13.19 part 12):** entity investment interest to each owner's K-1.
  Gate: 1,823 tests pass; bench 499/499 (99 source-proven, 400 hand-worked); 189 rules, 1,000 authorities, 564 snapshots.
- **2026-12-28 (K-1 investment interest, 13.16 part 24):** box 13 / box 12 code H to Form 4952 line 1.
  Gate: 1,822 tests pass; bench 498/498 (99 source-proven, 399 hand-worked); 189 rules, 1,000 authorities, 564 snapshots.
- **2026-12-28 (Form 4952, 13.16 part 23):** investment interest limited to net investment income.
  Gate: 1,819 tests pass; bench 497/497 (99 source-proven, 398 hand-worked); 189 rules, 1,000 authorities, 564 snapshots.
- **2026-12-28 (Schedule K charitable contributions, 13.19 part 11):** entity contributions to each owner's K-1.
  Gate: 1,808 tests pass; bench 496/496 (99 source-proven, 397 hand-worked); 188 rules, 997 authorities, 561 snapshots.
- **2026-12-28 (S corporation K-1 charitable contributions, 13.16 part 22):** box 12 codes A-G through Form 7203 line 42.
  Gate: 1,806 tests pass; bench 495/495 (99 source-proven, 396 hand-worked); 188 rules, 997 authorities, 561 snapshots.
- **2026-12-28 (partnership K-1 charitable contributions, 13.16 part 21):** box 13 codes A-G to Pub. 526 Worksheet 2.
  Gate: 1,798 tests pass; bench 494/494 (99 source-proven, 395 hand-worked); 188 rules, 997 authorities, 561 snapshots.
- **2026-12-28 (built-in gains tax pass-through, 13.19 part 10):** the tax as a deemed loss by character.
  Gate: 1,785 tests pass; bench 493/493 (99 source-proven, 394 hand-worked); 188 rules, 997 authorities, 561 snapshots.
- **2026-12-28 (interim closing method, 13.19 part 9):** one variation, two segments.
  Gate: 1,780 tests pass; bench 492/492 (99 source-proven, 393 hand-worked); 188 rules, 994 authorities, 558 snapshots.
- **2026-12-28 (partnership special allocations, 13.19 part 8):** the partnership agreement's percentages by item.
  Gate: 1,776 tests pass; bench 491/491 (99 source-proven, 392 hand-worked); 188 rules, 994 authorities, 558 snapshots.
- **2026-12-28 (S corporation closing of the books, 13.19 part 7):** the year as two tax years on an election.
  Gate: 1,769 tests pass; bench 490/490 (99 source-proven, 391 hand-worked); 188 rules, 994 authorities, 558 snapshots.
- **2026-12-28 (section 706(d) proration method, 13.19 part 6):** a partner's interest that varies, shared by day.
  Gate: 1,764 tests pass; bench 489/489 (99 source-proven, 390 hand-worked); 188 rules, 994 authorities, 558 snapshots.
- **2026-12-28 (worksheet line 1b rentals, 13.19 part 5):** rental real estate with services in self-employment earnings.
  Gate: 1,760 tests pass; bench 488/488 (99 source-proven, 389 hand-worked); 188 rules, 993 authorities, 557 snapshots.
- **2026-12-28 (owners that are not individuals, 13.19 part 4):** K-1 only, no box 14 code A.
  Gate: 1,759 tests pass; bench 487/487 (99 source-proven, 388 hand-worked); 188 rules, 993 authorities, 557 snapshots.
- **2026-12-28 (Form 1065 tax and payment lines, 13.19 part 3):** lines 24-32.
  Gate: 1,755 tests pass; bench 486/486 (99 source-proven, 387 hand-worked); 188 rules, 993 authorities, 557 snapshots.
- **2026-12-28 (Form 1120-S tax and payments, 13.19 part 2):** the excess net passive income tax and lines 23a-27.
  Gate: 1,752 tests pass; bench 485/485 (99 source-proven, 386 hand-worked); 187 rules, 987 authorities, 557 snapshots.
- **2026-12-28 (S corporation stock held for part of the year, 13.19 part 1):** daily-basis allocation in irontax
  simulate.
  Gate: 1,747 tests pass; bench 484/484 (99 source-proven, 385 hand-worked); 186 rules, 979 authorities, 555 snapshots.
- **2026-12-28 (a trust's section 199A deduction on Form 990-T, 13.24 part 7):** Form 8995 for Part I line 9.
  Gate: 1,738 tests pass; bench 483/483 (99 source-proven, 384 hand-worked); 186 rules, 979 authorities, 555 snapshots.
- **2026-12-28 (general business credit carrybacks, 13.27 part 12):** Form 3800 lines 5 and 35 on an amended return.
  Gate: 1,735 tests pass; bench 482/482 (99 source-proven, 383 hand-worked); 186 rules, 979 authorities, 555 snapshots.
- **2026-12-28 (elective payment election, 13.27 part 11):** Form 3800 Part III columns (h)-(j) and Schedule 3 line 13c.
  Gate: 1,734 tests pass; bench 481/481 (99 source-proven, 382 hand-worked); 186 rules, 979 authorities, 555 snapshots.
- **2026-12-28 (credit transfer elections, 13.27 part 10):** Form 3800 Part III column (f) for credits sold.
  Gate: 1,732 tests pass; bench 480/480 (99 source-proven, 381 hand-worked); 186 rules, 976 authorities, 555 snapshots.
- **2026-12-28 (Form 8801 after Form 2555, 13.27 part 9):** Part III with the AMT capital gain excess.
  Gate: 1,730 tests pass; bench 479/479 (99 source-proven, 380 hand-worked); 186 rules, 976 authorities, 555 snapshots.
- **2026-12-28 (empowerment zone employment credit, 13.27 part 8):** Form 8844 and Form 3800 Section B.
  Gate: 1,729 tests pass; bench 478/478 (99 source-proven, 379 hand-worked); 186 rules, 976 authorities, 555 snapshots.
- **2026-12-28 (AMT foreign tax credit, 13.27 part 7):** the AMT Form 1116 under the simplified limitation election.
  Gate: 1,727 tests pass; bench 477/477 (99 source-proven, 378 hand-worked); 186 rules, 974 authorities, 553 snapshots.
- **2026-12-28 (Form 1116 loss account recapture, 13.25 part 5):** overall foreign, separate limitation and overall domestic loss accounts.
  Gate: 1,723 tests pass; bench 476/476 (99 source-proven, 377 hand-worked); 186 rules, 974 authorities, 553 snapshots.
- **2026-12-28 (Form 1116 line 16 loss allocation, 13.25 part 4):** foreign losses between categories and a U.S. loss across them.
  Gate: 1,712 tests pass; bench 475/475 (99 source-proven, 376 hand-worked); 186 rules, 974 authorities, 553 snapshots.
- **2026-12-28 (Form 1116 high-tax kickout, 13.25 part 3):** one high-taxed passive group moves to the general category.
  Gate: 1,710 tests pass; bench 474/474 (99 source-proven, 375 hand-worked); 186 rules, 974 authorities, 553 snapshots.
- **2026-12-28 (Form 720 Schedules A and T, 13.29 part 13):** semimonthly liability totals and two-party exchange gallons.
  Gate: 1,702 tests pass; bench 473/473 (99 source-proven, 374 hand-worked); 186 rules, 971 authorities, 552 snapshots.
- **2026-12-28 (Form 7208 special rules, 13.29 part 12):** applicable specified affiliates and expatriated entities.
  Gate: 1,693 tests pass; bench 472/472 (99 source-proven, 373 hand-worked); 185 rules, 971 authorities, 552 snapshots.
- **2026-12-28 (Form 8849 Schedule 6, 13.29 part 11):** other claims by CRN; CRN 310 at $.046 a gallon.
  Gate: 1,687 tests pass; bench 471/471 (99 source-proven, 372 hand-worked); 185 rules, 970 authorities, 551 snapshots.
- **2026-12-28 (Form 8849 Schedule 5, 13.29 part 10):** section 4081(e) and 6435 claims at the Form 720 rates.
  Gate: 1,686 tests pass; bench 470/470 (99 source-proven, 371 hand-worked); 185 rules, 964 authorities, 549 snapshots.
- **2026-12-28 (Form 8849 Schedule 3, 13.29 part 9):** fuel mixture and alternative fuel credit claims for 2024.
  Gate: 1,684 tests pass; bench 468/468 (97 source-proven, 371 hand-worked); 184 rules, 958 authorities, 547 snapshots.
- **2026-12-28 (mixed ODC floor stocks, 13.29 part 8):** every ODC is taxed once one kind meets its amount.
  Gate: 1,681 tests pass; bench 467/467 (97 source-proven, 370 hand-worked); 183 rules, 954 authorities, 546 snapshots.
- **2026-12-28 (Form 6627 Part III, 13.29 part 7):** imported chemical substances (IRS No. 17).
  Gate: 1,679 tests pass; bench 466/466 (97 source-proven, 369 hand-worked); 183 rules, 953 authorities, 545 snapshots.
- **2026-12-28 (Form 8849 Schedules 2 and 8, 13.29 part 6):** registered ultimate vendors and credit card issuers.
  Gate: 1,670 tests pass; bench 465/465 (97 source-proven, 368 hand-worked); 182 rules, 953 authorities, 545 snapshots.
- **2026-12-28 (Form 8849 Schedule 1, 13.29 part 5):** refund claims for nontaxable use of fuels.
  Gate: 1,667 tests pass; bench 465/465 (97 source-proven, 368 hand-worked); 180 rules, 947 authorities, 543 snapshots.
- **2026-12-28 (Form 940 for AS, GU and MP, 13.28 part 8):** no Form 940 without FUTA employment (IRC 3306).
  Gate: 1,663 tests pass; bench 464/464 (96 source-proven, 368 hand-worked); 177 rules, 941 authorities, 541 snapshots.
- **2026-12-28 (Mixed employer-share corrections, 13.28 part 7):** Forms 941-X, 944-X and 943-X.
  Gate: 1,660 tests pass; bench 464/464 (96 source-proven, 368 hand-worked); 177 rules, 940 authorities, 540 snapshots.
- **2026-12-28 (Form CT-1 X, 13.28 part 6):** corrections of a year's railroad retirement taxes.
  Gate: 1,650 tests pass; bench 464/464 (96 source-proven, 368 hand-worked); 177 rules, 940 authorities, 540 snapshots.
- **2026-12-28 (Form 943-X, 13.28 part 5):** corrections of a year's Form 943 for agricultural employers.
  Gate: 1,647 tests pass; bench 463/463 (95 source-proven, 368 hand-worked); 175 rules, 934 authorities, 538 snapshots.
- **2026-12-28 (Form 720 Schedule C claims, 13.29 part 4):** lines 1-10 at the printed rates with the minimum claims.
  Gate: 1,643 tests pass; bench 462/462 (94 source-proven, 368 hand-worked); 173 rules, 928 authorities, 536 snapshots.
- **2026-12-28 (International boycott reduction, 13.25 part 2):** Form 1116 line 34 by the Schedule A (Form 5713) factor.
  Gate: 1,629 tests pass; bench 461/461 (93 source-proven, 368 hand-worked); 172 rules, 922 authorities, 536 snapshots.
- **2026-12-28 (GST tax on direct skips, 13.23 part 2):** Form 709 Schedule D Parts 1-3 for outright direct skips.
  Gate: 1,626 tests pass; bench 461/461 (93 source-proven, 368 hand-worked); 172 rules, 914 authorities, 534 snapshots.
- **2026-12-28 (Form 1116 foreign qualified dividends and the Worksheet for Line 18, 13.25 part 1):** factors and worksheet.
  Gate: 1,615 tests pass; bench 460/460 (93 source-proven, 367 hand-worked); 171 rules, 906 authorities, 532 snapshots.
- **2026-12-28 (Wages exempt from social security and Medicare tax, 13.28 part 4):** Pub. 15 section 15 in payroll.
  Gate: 1,609 tests pass; bench 460/460 (93 source-proven, 367 hand-worked); 171 rules, 903 authorities, 532 snapshots.
- **2026-12-28 (A 2024 trust's Form 990-T contribution limit, 13.24 part 6):** from Pub. 598 and IRC 170(b)(1).
  Gate: 1,606 tests pass; bench 460/460 (93 source-proven, 367 hand-worked); 171 rules, 894 authorities, 532 snapshots.
- **2026-12-28 (Section 453A on section 1250 property, 13.30 part 6):** the 25% rate on deferred unrecaptured gain.
  Gate: 1,606 tests pass; bench 460/460 (93 source-proven, 367 hand-worked); 171 rules, 891 authorities, 532 snapshots.
- **2026-12-28 (Form 990-T Schedule D Tax Worksheet, 13.24 part 5):** a trust's worksheet for 2024 and 2025.
  Gate: 1,606 tests pass; bench 460/460 (93 source-proven, 367 hand-worked); 171 rules, 891 authorities, 532 snapshots.
- **2026-12-28 (Form 1041 Schedule D Tax Worksheet, 13.18 part 1):** from the stored 2024 and 2025 instructions.
  Gate: 1,605 tests pass; bench 460/460 (93 source-proven, 367 hand-worked); 171 rules, 891 authorities, 532 snapshots.
- **2026-12-28 (Trust cash contributions, 13.24 part 4):** section 170(b)(1)(G) on Form 990-T for 2025.
  Gate: 1,603 tests pass; bench 459/459 (93 source-proven, 366 hand-worked); 171 rules, 889 authorities, 530 snapshots.
- **2026-12-28 (ATNOL carryover, 13.20 part 4):** the ATNOL carried to the next year.
  Gate: 1,599 tests pass; bench 459/459 (93 source-proven, 366 hand-worked); 171 rules, 888 authorities, 530 snapshots.
- **2026-12-28 (ATNOLD with the 90% limit, 13.20 part 3):** Form 6251 line 2f from the ATNOL carryovers.
  Gate: 1,598 tests pass; bench 459/459 (93 source-proven, 366 hand-worked); 171 rules, 888 authorities, 530 snapshots.
- **2026-12-27 (Section 529 5-year election, 13.23 part 1):** Form 709 Schedule A line B from the gifts list.
  Gate: 1,596 tests pass; bench 459/459 (93 source-proven, 366 hand-worked); 171 rules, 885 authorities, 530 snapshots.
- **2026-12-27 (Payroll family employees, 13.28 part 3):** Pub. 15 section 3 exemptions.
  Gate: 1,589 tests pass; bench 458/458 (93 source-proven, 365 hand-worked); 171 rules, 882 authorities, 530 snapshots.
- **2026-12-27 (FTB 5805 regular method, 14.4 part 5):** Worksheet II on Forms 540 and 540NR.
  Gate: 1,582 tests pass; bench 458/458 (93 source-proven, 365 hand-worked); 171 rules, 879 authorities, 530 snapshots.
- **2026-12-27 (Schedule S for two states, 14.3 part 7):** each state's line 12 added.
  Gate: 1,573 tests pass; bench 457/457 (93 source-proven, 364 hand-worked); 171 rules, 877 authorities, 530 snapshots.
- **2026-12-27 (Schedule S limited states, 14.3 part 6):** DC, NH, TN and VA for the taxes named.
  Gate: 1,571 tests pass; bench 456/456 (93 source-proven, 363 hand-worked); 171 rules, 875 authorities, 530 snapshots.
- **2026-12-27 (Schedule S on Form 540NR, 14.3 part 5):** a nonresident of AZ, GU, OR or VA.
  Gate: 1,571 tests pass; bench 455/455 (93 source-proven, 362 hand-worked); 171 rules, 873 authorities, 530 snapshots.
- **2026-12-27 (Employer adoption benefits guard, 13.27):** a silent gap closed.
  Gate: 1,564 tests pass; bench 454/454 (93 source-proven, 361 hand-worked); 171 rules, 867 authorities, 530 snapshots.
- **2026-12-27 (Form 8824 additional depreciation, 13.30 part 5):** the section 1250 line 21 rule.
  Gate: 1,563 tests pass; bench 454/454 (93 source-proven, 361 hand-worked); 170 rules, 867 authorities, 530 snapshots.
- **2026-12-27 (Form 8824 with a section 121 exclusion, 13.30 part 4):** a former home exchanged.
  Gate: 1,560 tests pass; bench 453/453 (93 source-proven, 360 hand-worked); 170 rules, 867 authorities, 530 snapshots.
- **2026-12-27 (Form 6252 line 25 recapture, 13.30 part 3):** sections 1252, 1254 and 1255.
  Gate: 1,556 tests pass; bench 452/452 (93 source-proven, 359 hand-worked); 170 rules, 864 authorities, 530 snapshots.
- **2026-12-27 (Form 6252 reduced selling price, 13.30 part 2):** Pub. 537 Worksheet B.
  Gate: 1,555 tests pass; bench 451/451 (93 source-proven, 358 hand-worked); 170 rules, 861 authorities, 530 snapshots.
- **2026-12-27 (Joint return with a dependent spouse, 14.4 part 4):** Form 540 lines 6-9.
  Gate: 1,553 tests pass; bench 450/450 (92 source-proven, 358 hand-worked); 170 rules, 859 authorities, 530 snapshots.
- **2026-12-27 (Part-year CalEITC, YCTC and FYTC, 14.3 part 4):** Form 540NR lines 85-87.
  Gate: 1,553 tests pass; bench 449/449 (92 source-proven, 357 hand-worked); 170 rules, 855 authorities, 530 snapshots.
- **2026-12-27 (Schedule P (540NR), 14.3 part 3):** the California AMT for part-year residents and nonresidents.
  Gate: 1,552 tests pass; bench 448/448 (92 source-proven, 356 hand-worked); 170 rules, 853 authorities, 530 snapshots.
- **2026-12-27 (Form FTB 5805 on Form 540NR, 14.4 part 3):** the short-method penalty for nonresidents.
  Gate: 1,550 tests pass; bench 447/447 (92 source-proven, 355 hand-worked); 170 rules, 849 authorities, 526 snapshots.
- **2026-12-27 (Form 540NR special credits, 14.4 part 2):** lines 51-55 prorated.
  Gate: 1,549 tests pass; bench 446/446 (92 source-proven, 354 hand-worked); 170 rules, 847 authorities, 526 snapshots.
- **2026-12-27 (Form 540 special credits, 14.4 part 1):** joint custody head of household, dependent parent and senior head of household.
  Gate: 1,548 tests pass; bench 445/445 (92 source-proven, 353 hand-worked); 170 rules, 845 authorities, 526 snapshots.
- **2026-12-27 (Form 540NR, 14.3 part 2):** California part-year residents and nonresidents.
  Gate: 1,544 tests pass; bench 444/444 (92 source-proven, 352 hand-worked); 170 rules, 843 authorities, 526 snapshots.
- **2026-12-27 (Schedule S, 14.3 part 1):** the California other state tax credit for a resident.
  Gate: 1,536 tests pass; bench 443/443 (92 source-proven, 351 hand-worked); 170 rules, 837 authorities, 520 snapshots.
- **2026-12-27 (Form FTB 5805, 14.2 part 12; 14.2 ticked):** the short-method underpayment penalty on line 113; leftovers to 14.4.
  Gate: 1,529 tests pass; bench 442/442 (92 source-proven, 350 hand-worked); 170 rules, 833 authorities, 516 snapshots.
- **2026-12-27 (Schedule CA (540) Part I and Schedule P (540), 14.2 parts 10-11):** named Part I differences and the California AMT.
  Gate: 1,522 tests pass; bench 441/441 (92 source-proven, 349 hand-worked); 170 rules, 829 authorities, 512 snapshots.
- **2026-12-27 (Schedule CA (540) Part II, 14.2 part 9):** California itemized deductions from the federal Schedule A.
  Gate: 1,516 tests pass; bench 439/439 (92 source-proven, 347 hand-worked); 170 rules, 825 authorities, 508 snapshots.
- **2026-12-27 (Form FTB 3514, 14.2 part 8):** CalEITC, the Young Child Tax Credit and the Foster Youth Tax Credit.
  Gate: 1,513 tests pass; bench 438/438 (92 source-proven, 346 hand-worked); 170 rules, 821 authorities, 504 snapshots.
- **2026-12-27 (Form FTB 3506, 14.2 part 7):** the California child and dependent care credit on Form 540 line 40.
  Gate: 1,508 tests pass; bench 436/436 (92 source-proven, 344 hand-worked); 170 rules, 817 authorities, 500 snapshots.
- **2026-12-27 (Form FTB 3800, 14.2 part 6):** a child's net unearned income at the parent's California rate.
  Gate: 1,506 tests pass; bench 435/435 (92 source-proven, 343 hand-worked); 170 rules, 813 authorities, 496 snapshots.
- **2026-12-27 (Form FTB 3803, 14.2 part 5):** a parent's election for a child's interest and dividends on Form 540.
  Gate: 1,504 tests pass; bench 434/434 (92 source-proven, 342 hand-worked); 170 rules, 809 authorities, 492 snapshots.
- **2026-12-27 (California dependent filers, 14.2 part 4):** line 6, line 7 and the Standard Deduction Worksheet for Dependents.
  Gate: 1,500 tests pass; bench 433/433 (92 source-proven, 341 hand-worked); 170 rules, 805 authorities, 488 snapshots.
- **2026-12-27 (Schedule CA social security subtraction, 14.2 part 3):** taxable social security off California AGI.
  Gate: 1,496 tests pass; bench 432/432 (92 source-proven, 340 hand-worked); 170 rules, 805 authorities, 488 snapshots.
- **2026-12-27 (California renter's credit, payments and refund, 14.2 part 2):** Form 540 lines 46 and 71-115.
  Gate: 1,495 tests pass; bench 431/431 (92 source-proven, 339 hand-worked), every 2024 and 2025 California Tax Table value matched; 170 rules, 805 authorities, 488 snapshots.
- **2026-12-27 (California Form 540 from federal AGI, 3.8 and 14.2 part 1):** ca.ind.form_540; every 2024 and 2025 FTB Tax Table row reproduced.
  Gate: 1,485 tests pass; bench 429/429 (92 source-proven, 337 hand-worked), every 2024 and 2025 California Tax Table value matched; 170 rules, 805 authorities, 488 snapshots.
- **2026-12-27 (California authority hierarchy, 1.11):** state-ca.json and STATE_TYPES.
  Gate: 1,468 tests pass; bench 425/425 (90 source-proven, 335 hand-worked); 167 rules, 802 authorities, 485 snapshots.
- **2026-12-27 (section 3509 rates on Forms 941-X and 944-X, 13.28 part 2):** lines 19-22 and 18-21 are figured.
  Gate: 1,463 tests pass; bench 425/425 (90 source-proven, 335 hand-worked); 167 rules, 796 authorities, 480 snapshots.
- **2026-12-27 (Schedule H line 17 statement rows, 13.28 part 1):** rows 4-6 are figured.
  Gate: 1,461 tests pass; bench 424/424 (90 source-proven, 334 hand-worked); 167 rules, 796 authorities, 480 snapshots.
- **2026-12-27 (designated drugs, section 5000D, 13.29 part 3):** Form 720 IRS No. 142 is figured.
  Gate: 1,460 tests pass; bench 423/423 (90 source-proven, 333 hand-worked); 167 rules, 796 authorities, 480 snapshots.
- **2026-12-27 (Form 720 other fuels and credit recaptures, 13.29 part 2):** IRS Nos. 79, 51 and 117 are figured.
  Gate: 1,455 tests pass; bench 422/422 (90 source-proven, 332 hand-worked); 167 rules, 795 authorities, 479 snapshots.
- **2026-12-27 (stock repurchase excise, Form 7208, 13.29 part 1):** Form 720 IRS No. 150 is figured, not stated.
  Gate: 1,449 tests pass; bench 421/421 (90 source-proven, 331 hand-worked); 167 rules, 795 authorities, 479 snapshots.
- **2026-12-27 (2026 section 453A interest, 13.30 part 1):** Rev. Rul. 2026-15 gives the December 2026 rate (7%).
  Gate: 1,443 tests pass; bench 420/420 (90 source-proven, 330 hand-worked); 166 rules, 789 authorities, 476 snapshots.
- **2026-12-27 (court decisions and the Golsen rule, 1.9 and 1.10):** case records with subsequent history,
  circuits from 28 U.S.C. 41, Golsen in conflict resolution; HTML sources; Tax Court opinions from its public API.
  Gate: 1,443 tests pass; bench 419/419 (90 source-proven, 329 hand-worked); 166 rules, 787 authorities, 474 snapshots.
- **2026-12-27 (Form 990-T trust Schedule D and proxy tax, 13.24 parts 2-3):** a trust's tax on Schedule D
  (Form 1041) Part V; the proxy tax at the section 11(b) rate; a stated refusal for the section 170(b)(1)(G) limit.
  Gate: 1,434 tests pass; bench 419/419 (90 source-proven, 329 hand-worked); 166 rules, 780 authorities, 467 snapshots.
- **2026-12-27 (Form 990-T NOLs and contributions, 13.24 part 1):** pre-2018 NOLs are allocated among the trades
  before the post-2017 NOLs (Reg. 1.512(a)-6(h)(2)); the charitable limit applies after the NOL deduction.
  Gate: 1,431 tests pass; bench 417/417 (90 source-proven, 327 hand-worked); 166 rules, 778 authorities, 465 snapshots.
- **2026-12-27 (IRA and SEP planning actions, 9.6):** three actions; planner resolves rule outputs.
  Gate: 1,428 tests pass; bench 416/416 (90 source-proven, 326 hand-worked); 166 rules, 776 authorities, 464 snapshots.
- **2026-12-27 (Circular 230 position checklist, 6.5 part 1):** positions, four policies, four authority records.
  Gate: 1,423 tests, bench 416/416 (90 source-proven, 326 hand-worked), 166 rules, 774 authorities, 462 snapshots.
- **2026-12-27 (`irontax knowledge mine`, 11.4):** recurring research questions proposed as draft-rule skeletons.
  Gate: 1,412 tests, bench 416/416 (90 source-proven, 326 hand-worked), 166 rules, 770 authorities, 458 snapshots.
- **2026-12-27 (`irontax research`, 10.6):** passage search over the stored sources; optional synthesis with every quote verified.
  Gate: 1,408 tests, bench 416/416 (90 source-proven, 326 hand-worked), 166 rules, 770 authorities, 458 snapshots.
- **2026-12-27 (`irontax newlaw`, 11.7):** bulletin highlights and title 26 public laws mapped to rules and TODO items.
  Gate: 1,402 tests, bench 416/416 (90 source-proven, 326 hand-worked), 166 rules, 770 authorities, 458 snapshots.
- **2026-12-27 (watch report and weekly CI run, 11.8):** `irontax watch --report`, `.github/workflows/watch.yml`.
  Gate: 1,395 tests, bench 416/416 (90 source-proven, 326 hand-worked), 166 rules, 770 authorities, 458 snapshots.
- **2026-12-27 (`irontax watch`, 11.6):** source re-fetch with impact, draft-to-final and next-year probes.
  Gate: 1,393 tests, bench 416/416 (90 source-proven, 326 hand-worked), 166 rules, 770 authorities, 458 snapshots.
- **2026-12-27 (Schedule C line 21, section 247, 13.17 part 7):** fed.corp.special_deductions 1.4.0; guard
  fed.corp.guard.other_dividends removed.
  Gate: 1,386 tests, bench 416/416 (90 source-proven, 326 hand-worked), 166 rules, 770 authorities, 458 snapshots.
- **2026-12-27 (Schedule C line 3 stock by stock, 13.17 part 6):** irontax.debt_financed; source usc-26-245-2023.
  Gate: 1,382 tests, bench 415/415 (90 source-proven, 325 hand-worked), 167 rules, 770 authorities, 458 snapshots.
- **2026-12-27 (charitable limit after the NOL deduction, 13.17 part 5):** fed.corp.income and
  fed.corp.taxable_income; worked case.
  Gate: 1,377 tests, bench 414/414 (90 source-proven, 324 hand-worked), 167 rules, 769 authorities, 457 snapshots.
- **2026-12-27 (Schedule C line 3, debt-financed stock, 13.17 part 4):** source usc-26-246a-2023; fed.corp.dividends 1.3.0.
  Gate: 1,375 tests, bench 413/413 (90 source-proven, 323 hand-worked), 167 rules, 769 authorities, 457 snapshots.
- **2026-12-27 (Schedule C lines 13, 16a, 17 and 22 with the full worksheet, 13.17 part 3):** sources
  usc-26-245a-2023 and usc-26-964-2023; fed.corp.dividends 1.2.0, fed.corp.special_deductions 1.2.0.
  Gate: 1,370 tests, bench 413/413 (90 source-proven, 323 hand-worked), 167 rules, 768 authorities, 456 snapshots.
- **2026-12-27 (Form 1120 Schedule C lines 4-8, 10, 12, 14, 16b, 16c, 18 and 19, 13.17 part 2):** fed.corp.dividends
  1.1.0, fed.corp.special_deductions 1.1.0; worked case.
  Gate: 1,366 tests, bench 412/412 (90 source-proven, 322 hand-worked), 167 rules, 766 authorities, 454 snapshots.
- **2026-12-27 (preferred stock first on Form 5452, 13.17 part 1):** form5452.allocate classes; source-proven case.
  Gate: 1,358 tests, bench 411/411 (90 source-proven, 321 hand-worked), 167 rules, 766 authorities, 454 snapshots.
- **2026-12-27 (Form 6198 Part III, 13.16 part 20):** schedule_k1.part_iii; tests.
  Gate: 1,356 tests, bench 410/410 (89 source-proven, 321 hand-worked), 167 rules, 766 authorities, 454 snapshots.
- **2026-12-27 (Form 6198 for S corporation shareholders, 13.16 part 19):** schedule_k1s.form_6198; tests.
  Gate: 1,352 tests, bench 410/410 (89 source-proven, 321 hand-worked), 167 rules, 766 authorities, 454 snapshots.
- **2026-12-27 (Form 6198 for rentals held directly, 13.16 part 18):** rentals._at_risk; tests and a worked case.
  Gate: 1,350 tests, bench 410/410 (89 source-proven, 321 hand-worked), 167 rules, 766 authorities, 454 snapshots.
- **2026-12-27 (Employee property casualty gains, 13.15 part 21; 13.15 closed):** casualty.py; leftovers to 13.30.
  Gate: 1,342 tests, bench 409/409 (89 source-proven, 320 hand-worked), 167 rules, 766 authorities, 454 snapshots.
- **2026-12-27 (Section 1250(d)(4) limit, 13.15 part 20):** form4797.section_1250_d4; source usc-26-1250-2023;
  tests and a worked case.
  Gate: 1,342 tests, bench 409/409 (89 source-proven, 320 hand-worked), 167 rules, 766 authorities, 454 snapshots.
- **2026-12-27 (Replacement property from a related person, 13.15 part 19):** form4797.related_person_bars;
  tests and a worked case.
  Gate: 1,336 tests, bench 408/408 (89 source-proven, 319 hand-worked), 167 rules, 765 authorities, 453 snapshots.
- **2026-12-27 (Form 2290 line 5 credits, 13.26 part 8; 13.26 closed):** fed.hvut.credit; tests and a worked case.
  13.26 is ticked; what it still leaves stated or refuses moves to 13.29.
  Gate: 1,330 tests, bench 407/407 (89 source-proven, 318 hand-worked), 167 rules, 764 authorities, 453 snapshots.
- **2026-12-27 (Form 720 fuel lines, 13.26 part 7):** fed.excise.form_720 1.6.0; tests and one source-proven
  case (the instructions' LNG example, $1,421.06).
  Gate: 1,328 tests, bench 406/406 (89 source-proven, 317 hand-worked), 166 rules, 764 authorities, 453 snapshots.
- **2026-12-27 (Form 720 coal, tires, vaccines and other per-unit taxes, 13.26 part 6):** fed.excise.form_720
  1.5.0; tests and one source-proven case (the instructions' MMR dose, $2.25).
  Gate: 1,327 tests, bench 405/405 (88 source-proven, 317 hand-worked), 166 rules, 764 authorities, 453 snapshots.
- **2026-12-27 (Form 6627 ozone-depleting chemicals, 13.26 part 5):** fed.excise.odc, odc_product,
  odc_floor_stock and odc_floor_stocks; tests and a worked case.
  Gate: 1,322 tests, bench 404/404 (87 source-proven, 317 hand-worked), 166 rules, 764 authorities, 453 snapshots.
- **2026-12-27 (Form 6627 petroleum and chemicals, 13.26 part 4):** fed.excise.form_6627_petroleum,
  fed.excise.chemical and irontax.form6627; Form 6627 and instruction snapshots for 2024-2025 and 2026; tests and a
  worked case.
  Gate: 1,306 tests, bench 403/403 (87 source-proven, 316 hand-worked), 162 rules, 764 authorities, 453 snapshots.
- **2026-12-27 (Form 6197 gas guzzler tax, 13.26 part 3):** fed.excise.gas_guzzler and irontax.form6197; Form
  6197 (Rev. October 2023) snapshot; tests and one source-proven case (the form's two-model example, $23,800).
  Gate: 1,295 tests, bench 402/402 (87 source-proven, 315 hand-worked), 160 rules, 758 authorities, 449 snapshots.
- **2026-12-27 (Form 720 air transportation and fishing rods, 13.26 part 2):** fed.excise.form_720 1.1.0; four
  tests and one source-proven case (the instructions' $240 fare with two segments).
  Gate: 1,277 tests, bench 401/401 (86 source-proven, 315 hand-worked), 159 rules, 755 authorities, 448 snapshots.
- **2026-12-27 (Form 2290 Table II, used vehicles and line 3, 13.26 part 1):** fed.hvut.vehicle 1.1.0 and
  fed.hvut.weight_increase; three tests and one source-proven case.
  Gate: 1,273 tests, bench 400/400 (85 source-proven, 315 hand-worked), 159 rules, 755 authorities, 448 snapshots.
- **2026-12-27 (Form 8839 with more than three children, 13.27 part 6):** fed.ind.form_8839 1.2.0; one test.
  Gate: 1,270 tests, bench 399/399 (84 source-proven, 315 hand-worked), 158 rules, 755 authorities, 448 snapshots.
- **2026-12-27 (Multi-state wage splits, 13.22 part 15):** irontax payroll takes a quarter as its payments by
  state; two tests and one source-proven case (Schedule A Example 2).
  Gate: 1,269 tests, bench 399/399 (84 source-proven, 315 hand-worked), 158 rules, 755 authorities, 448 snapshots.
- **2026-12-27 (Successor employer wage base, 13.22 part 14):** Pub. 15 for 2024-2026 stored and quoted;
  one test and one source-proven case (Pub. 15 (2025): $174,100).
  Gate: 1,267 tests, bench 398/398 (83 source-proven, 315 hand-worked), 159 rules, 755 authorities, 448 snapshots.
- **2026-12-27 (Schedule B, Forms 945-A and 943-A, 13.22 part 13):** the five semiweekly guards are replaced by
  the record's total, checked against the return; Schedule B and Forms 945-A and 943-A stored and quoted.
  Gate: 1,267 tests, bench 397/397 (82 source-proven, 315 hand-worked), 159 rules, 752 authorities, 445 snapshots.
- **2026-12-27 (U.S. territory employers, 13.22 part 12):** the Forms 941 and 944 guards now cover only exempt
  wages; fed.f940.guard.territory; two tests.
  Gate: 1,267 tests, bench 397/397 (82 source-proven, 315 hand-worked), 164 rules, 743 authorities, 442 snapshots.
- **2026-12-27 (Form CT-1, 13.22 part 11):** fed.ct1.return with Form CT-1 for 2024-2025 and the 2026 draft stored
  and quoted; five tests and one hand-worked case.
  Gate: 1,265 tests, bench 397/397 (82 source-proven, 315 hand-worked), 163 rules, 743 authorities, 442 snapshots.
- **2026-12-27 (Form 944-X, 13.22 part 10):** fed.f944x.return with Form 944-X (Rev. April 2025) and its
  instructions (Rev. February 2026) stored and quoted for 2024-2026; two tests and one source-proven case.
  Gate: 1,260 tests, bench 396/396 (82 source-proven, 314 hand-worked), 161 rules, 737 authorities, 436 snapshots.
- **2026-12-27 (Form 941-X, 13.22 part 9):** fed.f941x.return with Form 941-X and its instructions (Rev. April
  2026) stored and quoted for 2024-2026; three tests and two source-proven cases from the instructions' examples.
  Gate: 1,260 tests, bench 396/396 (82 source-proven, 314 hand-worked), 161 rules, 737 authorities, 436 snapshots.
- **2026-12-27 (Form 943, 13.22 part 8):** fed.f943.return with the 2024-2026 Form 943 and instructions stored and
  quoted; three tests and one hand-worked case.
  Gate: 1,255 tests, bench 393/393 (79 source-proven, 314 hand-worked), 157 rules, 725 authorities, 432 snapshots.
- **2026-12-27 (Forms 941 and 944 Part 2, 13.22 part 7):** f941_part2 / f944_part2 with the monthly
  liability checked against line 12 or line 9; two guards for the semiweekly records; two tests and one hand-worked
  case.
  Gate: 1,252 tests, bench 392/392 (79 source-proven, 313 hand-worked), 154 rules, 719 authorities, 426 snapshots.
- **2026-12-27 (Form 945, 13.22 part 6):** fed.f945.return with the 2024-2026 Form 945 and instructions stored
  and quoted; four tests and one hand-worked case.
  Gate: 1,252 tests, bench 392/392 (79 source-proven, 313 hand-worked), 154 rules, 719 authorities, 426 snapshots.
- **2026-12-27 (successor employer, 13.22 part 5):** `irontax payroll` takes predecessor_wages; the Form 940
  instructions' records quote the successor rules and example for 2024-2026; one test and one source-proven case.
  Gate: 1,244 tests, bench 390/390 (79 source-proven, 311 hand-worked), 150 rules, 713 authorities, 420 snapshots.
- **2026-12-27 (Schedule H Worksheets 1 and 2, 13.22 part 4):** fed.ind.schedule_h figures line 23 from the
  worksheets with the 2024-2026 credit reduction rates quoted from the instructions; one test of four cases, one
  hand-worked case.
  Gate: 1,244 tests, bench 390/390 (79 source-proven, 311 hand-worked), 150 rules, 713 authorities, 420 snapshots.
- **2026-12-27 (Schedule H Section B, 13.22 part 3):** fed.ind.schedule_h figures lines 17-24; the Schedule H
  records quote Section B for 2024-2026; two tests and one hand-worked case.
  Gate: 1,242 tests, bench 388/388 (78 source-proven, 310 hand-worked), 150 rules, 713 authorities, 420 snapshots.
- **2026-12-27 (Form 940 line 10 worksheet, 13.22 part 2):** fed.f940.return figures line 10 from the worksheet
  inputs; the Form 940 and its instructions' records quote lines 10-12 and the worksheet for 2024-2026; one test and
  one source-proven case (the instructions' example).
  Gate: 1,242 tests, bench 388/388 (78 source-proven, 310 hand-worked), 150 rules, 713 authorities, 420 snapshots.
- **2026-12-27 (household family employees, 13.22 part 1):** `irontax payroll` takes "family" for a household
  employee instead of refusing it; the Schedule H authority records quote line A, line C and line 15 for 2024-2026;
  two tests.
  Gate: 1,242 tests, bench 388/388 (78 source-proven, 310 hand-worked), 150 rules, 713 authorities, 420 snapshots.
- **2026-12-27 (AMT foreign tax credit by election, 13.27 part 5):** fed.ind.form_6251 figures line 8 for the
  election to claim the foreign tax credit without Form 1116; three Instructions for Form 6251 records (2026 from the
  draft) and the Form 6251 line 8-11 text; two tests and one hand-worked case.
  Gate: 1,239 tests, bench 386/386 (77 source-proven, 309 hand-worked), 150 rules, 713 authorities, 420 snapshots.
- **2026-12-27 (minimum tax credit after Form 2555, 13.27 part 4):** fed.ind.form_8801_part1 figures the Foreign
  Earned Income Tax Worksheet for line 11; the Instructions for Form 8801 records quote it for 2024-2026; two tests
  and one hand-worked case.
  Gate: 1,239 tests, bench 386/386 (77 source-proven, 309 hand-worked), 150 rules, 713 authorities, 420 snapshots.
- **2026-12-27 (adoption credit, 13.27 part 3):** fed.ind.form_8839 takes the divided per-child limit on line 2
  instead of refusing it; the Instructions for Form 8839 records quote the line 2 text for 2024-2026; two tests and one
  hand-worked case.
  Gate: 1,236 tests, bench 384/384 (77 source-proven, 307 hand-worked), 150 rules, 710 authorities, 420 snapshots.
- **2026-12-27 (mortgage interest credit, 13.27 part 2):** fed.ind.form_8396_part1 figures line 3 for a shared
  $2,000 limit and a reissued certificate instead of refusing them; the Form 8396 authority records quote the
  Refinanced Mortgage and line 3 text for 2024-2026; four tests and one hand-worked case.
  Gate: 1,236 tests, bench 384/384 (77 source-proven, 307 hand-worked), 150 rules, 710 authorities, 420 snapshots.
- **2026-12-27 (fuel cell property, 13.27 part 1):** fed.ind.form_5695 figures lines 7a-11 instead of refusing
  them; four authority records from the stored 2024 and 2025 Form 5695 snapshots; four tests and one hand-worked case.
  Gate: 1,236 tests, bench 384/384 (77 source-proven, 307 hand-worked), 150 rules, 710 authorities, 420 snapshots.
- **2026-12-27 (short-term rental used as a home, 13.16 part 17):** rentals.py takes a type 3 unit used as a home
  through the used-as-home path (Worksheet 5-1 for a loss); trade_or_business true is still refused for it, as for
  types 1, 2 and 8. Two tests and one hand-worked case.
  Gate: 1,228 tests, bench 381/381 (77 source-proven, 304 hand-worked), 150 rules, 706 authorities, 420 snapshots.
- **2026-12-27 (general business credit, 13.21 part 6; 13.21 done):** six Form 3800 snapshots (2024-2026) and the
  U.S. Code sections 38 and 39 (2023 edition, flow text); eight authority records; rules fed.ind.form_3800_part1,
  fed.ind.form_3800 and fed.ind.form_3800_carryforward. Form 8801 line 22 now subtracts the general business credit,
  and the Form 6251 screen is skipped when Form 3800 is filed. Eight tests and two hand-worked cases; 13.27 lists what
  13.21 refuses.
  Gate: 1,226 tests, bench 380/380 (77 source-proven, 303 hand-worked), 150 rules, 706 authorities, 420 snapshots.
- **2026-12-27 (foreign tax carryover, 13.21 part 5):** four Schedule B (Form 1116) snapshots (the December 2022
  revision used for 2024-2025 and the December 2026 revision) and nine authority records, three of them quoting the
  Form 1116 line 10 instructions already on file; rule fed.ind.form_1116_schedule_b. Six tests and two hand-worked
  cases.
  Gate: 1,218 tests, bench 378/378 (77 source-proven, 301 hand-worked), 147 rules, 698 authorities, 412 snapshots.
- **2026-12-27 (prior year minimum tax credit, 13.21 part 4):** six Form 8801 snapshots (2024-2026) and six
  authority records; rules fed.ind.form_8801_part1 (lines 1-21 and Part III, last year's figures) and
  fed.ind.form_8801 (lines 22-26); Form 6251 exports line 9 and skips its upper-bound screen when the credit applies.
  Nine tests and two hand-worked cases.
  Gate: 1,212 tests, bench 376/376 (77 source-proven, 299 hand-worked), 146 rules, 689 authorities, 408 snapshots.
- **2026-12-27 (adoption credit, 13.21 part 3):** six Form 8839 snapshots (2024-2026, the final 2026 release)
  and six authority records; rules fed.ind.form_8839 (lines 2-16, read by Schedule 8812 for Worksheet B) and
  fed.ind.form_8839_limit. Nine tests and three hand-worked cases.
  Gate: 1,203 tests, bench 374/374 (77 source-proven, 297 hand-worked), 144 rules, 683 authorities, 402 snapshots.
- **2026-12-27 (mortgage interest credit, 13.21 part 2):** three Form 8396 snapshots and six authority records;
  rules fed.ind.form_8396_part1 (lines 1-7, read by Schedule A) and fed.ind.form_8396, and Form 5695 split into
  lines 6b-13 and fed.ind.form_5695_limit so Worksheet B can be decided in Schedule 8812. Seven tests and two
  hand-worked cases.
  Gate: 1,194 tests, bench 371/371 (77 source-proven, 294 hand-worked), 142 rules, 677 authorities, 396 snapshots.
- **2026-12-27 (residential clean energy credit, 13.21 part 1):** six new snapshots (Forms 5695 and their
  instructions, 2024-2026) and nine authority records; rule fed.ind.form_5695, and Schedule 8812 lines 13-17 and 27
  move to rule fed.ind.child_tax_credit_limit so the credit sits between them. `irontax rollforward` carries the
  credit forward. Five tests and two hand-worked cases.
  Gate: 1,187 tests, bench 369/369 (77 source-proven, 292 hand-worked), 139 rules, 671 authorities, 393 snapshots.
- **2026-12-27 (Form 172 Part II modified taxable income, 13.20 part 2):** rule fed.ind.nol_carryover 1.2.0
  adds nol_modified_taxable_income; the first pass keeps taxable income below zero. Two tests replace the refusal;
  one hand-worked case.
  Gate: 1,182 tests, bench 367/367 (77 source-proven, 290 hand-worked), 137 rules, 662 authorities, 387 snapshots.
- **2026-12-27 (pre-2018 individual NOLs, 13.20 part 1):** rules fed.ind.nol_deduction and fed.ind.nol_carryover
  1.1.0, authority irc-172-pre2018 and the Form 172 earliest-first quote; `irontax rollforward` carries the pre-2018
  NOL as its own total. Three tests and one hand-worked case.
  Gate: 1,181 tests, bench 366/366 (77 source-proven, 289 hand-worked), 137 rules, 662 authorities, 387 snapshots.
- **2026-12-27 (short-term rentals with significant services, 13.16 part 16):** irontax.rentals applies
  exception 1b; the existing i8582 short-term quotes cover it. One hand-worked case.
  Gate: 1,178 tests, bench 365/365 (77 source-proven, 288 hand-worked), 137 rules, 661 authorities, 387 snapshots.
- **2026-12-27 (CRD guard and the S corporation line 5c review, 13.16 parts 14-15):** a guard rule and a
  review escalation make two silent gaps visible; the Form 8582 instructions on CRDs quoted.
  Gate: 1,177 tests, bench 364/364 (77 source-proven, 287 hand-worked), 137 rules, 661 authorities, 387 snapshots.
- **2026-12-27 (former passive activities, 13.16 part 13):** irontax.rentals splits a professional's rental
  between Form 8582 and nonpassive; the Form 8582 instructions and Pub. 925 quoted. One hand-worked case.
  Gate: 1,175 tests, bench 364/364 (77 source-proven, 287 hand-worked), 136 rules, 658 authorities, 387 snapshots.
- **2026-12-27 (rentals rolled forward, 13.16 part 12):** irontax.carryforward keeps each Schedule E
  property and its carryovers; next year's amounts are listed for review.
  Gate: 1,173 tests, bench 363/363 (77 source-proven, 286 hand-worked), 136 rules, 653 authorities, 387 snapshots.
- **2026-12-27 (Pub. 527 Worksheet 5-1, 13.16 part 11):** irontax.rentals limits a home unit's rental
  expenses; Worksheet 5-1 and its instructions quoted (2024, 2025). One hand-worked case.
  Gate: 1,173 tests, bench 363/363 (77 source-proven, 286 hand-worked), 136 rules, 653 authorities, 387 snapshots.
- **2026-12-27 (more than one shareholder loan, 13.16 part 10):** Form 7203 Part II by column in
  irontax.schedule_k1s; 26 CFR 1.1367-2 stored and quoted. One hand-worked case.
  Gate: 1,161 tests, bench 362/362 (77 source-proven, 285 hand-worked), 136 rules, 651 authorities, 387 snapshots.
- **2026-12-27 (S corporation nondeductibles beyond basis, 13.16 part 9):** Form 7203 line 28 figured in
  irontax.schedule_k1s; Item E and line 28 of the Form 7203 instructions quoted. One hand-worked case.
  Gate: 1,157 tests, bench 361/361 (77 source-proven, 284 hand-worked), 136 rules, 647 authorities, 386 snapshots.
- **2026-12-27 (S corporation open-account repayment gains, 13.16 part 8):** irontax.schedule_k1s sends the
  line 34 gain to Form 4797 (f4797_ordinary); the existing Form 7203 line 34 quotes cover it. One hand-worked case.
  Gate: 1,155 tests, bench 360/360 (77 source-proven, 283 hand-worked), 136 rules, 644 authorities, 386 snapshots.
- **2026-12-27 (partnership distributions over basis, 13.16 part 7):** irontax.schedule_k1 sends line 11b to
  Form 8949; the Partner's Instructions (box 19 code A, line 11b) and Pub. 541 quoted. One hand-worked case.
  Gate: 1,155 tests, bench 359/359 (77 source-proven, 282 hand-worked), 136 rules, 644 authorities, 386 snapshots.
- **2026-12-27 (short-term rentals, 13.16 part 6):** the Form 8582 instructions' rental-activity exceptions
  quoted for 2024-2026. One hand-worked case.
  Gate: 1,144 tests, bench 358/358 (77 source-proven, 281 hand-worked), 136 rules, 639 authorities, 386 snapshots.
- **2026-12-27 (QBI rentals, 13.16 part 5):** the Form 8995 instructions re-stored in flow mode (the layout copies
  interleaved their columns; same original bytes, kept in sources/history) and quoted on rentals and suspended losses.
  One hand-worked case.
  Gate: 1,135 tests, bench 357/357 (77 source-proven, 280 hand-worked), 136 rules, 636 authorities, 386 snapshots.
- **2026-12-27 (real estate professionals, 13.16 part 4):** the Schedule E instructions, line 43 and Pub. 925
  quoted. One hand-worked case.
  Gate: 1,130 tests, bench 356/356 (77 source-proven, 279 hand-worked), 136 rules, 633 authorities, 386 snapshots.
- **2026-12-27 (vacation homes and personal-use days, 13.16 part 3):** Pub. 527 (2024, 2025) stored; the
  Schedule E line 2 instructions quoted for 2024-2026. Two hand-worked cases. Fixed: the NIIT issue now triggers
  on rental and royalty income (it listed only interest, dividends, K-1 and capital gain facts).
  Gate: 1,121 tests, bench 355/355 (77 source-proven, 278 hand-worked), 136 rules, 625 authorities, 386 snapshots.
- **2026-12-27 (land rentals and self-rentals, 13.16 part 2):** Pub. 925 and the Form 8582 instructions quoted
  for 2024-2026. Two hand-worked cases.
  Gate: 1,104 tests, bench 353/353 (77 source-proven, 276 hand-worked), 136 rules, 620 authorities, 384 snapshots.
- **2026-12-27 (Schedule E Part I rentals and royalties, 13.16 part 1):** new module irontax.rentals; one Form 8582
  for K-1s and rentals; the coverage map updated. Three hand-worked cases in a new benchmark file.
  Gate: 1,096 tests, bench 351/351 (77 source-proven, 274 hand-worked), 136 rules, 615 authorities, 384 snapshots.
- **2026-12-27 (postponed casualty gains, 13.15 part 18):** Pub. 547 (2024, 2025) stored. Two hand-worked cases.
  Gate: 1,075 tests, bench 348/348 (77 source-proven, 271 hand-worked), 136 rules, 609 authorities, 384 snapshots.
- **2026-12-27 (condemnations, 13.15 part 17):** 26 U.S.C. 1033 and 1245 stored from govinfo for the 2026
  citations (Pub. 544 for 2026 is not out). Two hand-worked cases.
  Gate: 1,064 tests, bench 346/346 (77 source-proven, 269 hand-worked), 136 rules, 604 authorities, 382 snapshots.
- **2026-12-27 (Ponzi-type scheme losses and collectibles, 13.15 parts 15-16):** new rule fed.ind.form_4684_c;
  Form 4684 Section C and the 28% worksheet line quoted for 2024-2026. One hand-worked case.
  Gate: 1,052 tests, bench 344/344 (77 source-proven, 267 hand-worked), 136 rules, 597 authorities, 380 snapshots.
- **2026-12-27 (employee property, 13.15 part 14):** the Section B caution quoted for 2024-2026. One hand-worked
  case.
  Gate: 1,043 tests, bench 343/343 (77 source-proven, 266 hand-worked), 135 rules, 588 authorities, 380 snapshots.
- **2026-12-27 (casualty gains on depreciated property, 13.15 part 13):** Form 4684 line 33 through a shared
  Form 4797 Part III split (`form4797.part3_split`, now also used for sales). One hand-worked case.
  Gate: 1,041 tests, bench 342/342 (77 source-proven, 265 hand-worked), 135 rules, 585 authorities, 380 snapshots.
- **2026-12-27 (qualified disaster losses, 13.15 part 12):** Form 4684 lines 11 and 15, the deduction rules and Form
  6251 line 2a, quoted from the 2024, 2025 and 2026-draft Instructions for Form 4684. One hand-worked case.
  Gate: 1,035 tests, bench 341/341 (77 source-proven, 264 hand-worked), 135 rules, 582 authorities, 380 snapshots.
- **2026-12-27 (multi-asset exchanges, 13.15 part 11):** Regulations section 1.1031(j)-1 stored (the first
  regulation in the corpus, type regulation_final). One hand-worked case.
  Gate: 1,028 tests (the full run of 1,023 and the 5 part 11 tests run on their own after the full run, a missed
  append), bench 340/340 (77 source-proven, 263 hand-worked), 135 rules, 579 authorities, 380 snapshots.
- **2026-12-27 (depreciated property in a later related-party year, 13.15 part 10):** recapture as if the exchange
  had been a sale, net of the exchange year's line 21 and unrecaptured section 1250 gain. One hand-worked case.
  Gate: 1,023 tests, bench 339/339 (77 source-proven, 262 hand-worked), 135 rules, 578 authorities, 379 snapshots.
- **2026-12-27 (car and ADS listed-property sales, 13.15 part 9):** Pub. 463 2024 and 2025 stored; a regression
  from part 6 (listed property on ADS sold) fixed with a test. One hand-worked case.
  Gate: 1,021 tests, bench 338/338 (77 source-proven, 261 hand-worked), 135 rules, 578 authorities, 379 snapshots.
- **2026-12-27 (straight-line comparison, 13.15 part 8):** Pub. 946 chapter 4 straight-line method quoted for
  2024 and 2025, with the placed-in-service quarter percentages as a parameter. One hand-worked case.
  Gate: 1,018 tests, bench 337/337 (77 source-proven, 260 hand-worked), 135 rules, 576 authorities, 377 snapshots.
- **2026-12-27 (section 197 sales and later related-party dispositions, 13.15 part 7):** IRC section 197 stored
  from govinfo; amortization recapture per the Form 4562 instructions; a Form 8824 follow-up year for the deferred
  gain. Two hand-worked cases.
  Gate: 1,015 tests, bench 336/336 (77 source-proven, 259 hand-worked), 135 rules, 574 authorities, 377 snapshots.
- **2026-12-27 (other property given up and partly personal sales, 13.15 parts 5-6):** Form 8824 lines 12-14
  and the Pub. 544 split of an asset used partly for personal purposes (listed property included, which also fixes
  listed property skipping its sale). Two hand-worked cases.
  Gate: 1,000 tests, bench 334/334 (77 source-proven, 257 hand-worked), 135 rules, 571 authorities, 376 snapshots.
- **2026-12-27 (pledge rule and section 453A interest, 13.15 part 4):** pledged installment obligations and the
  interest on deferred tax for obligations over $150,000 when this year's exceed $5 million, priced by rule
  fed.ind.section_453a_interest. Three hand-worked cases.
  Gate: 989 tests, bench 332/332 (77 source-proven, 255 hand-worked), 135 rules, 566 authorities, 376 snapshots.
- **2026-12-27 (related parties, 13.15 part 3):** Form 6252 Part III for related-party installment sales (the
  second disposition rule with its exceptions and next-year deemed payment), section 453(g) refused with the
  direction to report a sale, and Form 8824 Part II answers for related-party exchanges. Three hand-worked cases.
  Gate: 972 tests, bench 329/329 (77 source-proven, 252 hand-worked), 134 rules, 559 authorities, 376 snapshots.
- **2026-12-27 (business casualties, 13.15 part 2):** Form 4684 Section B from the same `casualties` list: Part I
  per business or income-producing property and Part II netting to Form 4797 lines 3 and 14 (2026: 15), Schedule A
  and Form 8960 line 5b; the business casualty guard now covers only what is left. Three hand-worked cases.
  Gate: 953 tests, bench 326/326 (77 source-proven, 249 hand-worked), 134 rules, 553 authorities, 376 snapshots.
- **2026-12-26 (casualties and thefts, 13.15 part 1):** Form 4684 Section A from a `casualties` list: line 4 gains,
  lines 5-9 losses, the $100 reduction, Worksheet 1-1, lines 16-18 to Schedule A and a net gain to Schedule D by
  holding period. Three hand-worked cases. Gate: 942 tests, bench 323/323 (77 source-proven, 246 hand-worked),
  132 rules, 550 authorities, 376 snapshots.
- **2026-12-26 (excise taxes, 13.14 done):** Form 2290 by vehicle (weight category, annual tax or Partial-Period
  Table I, logging in July, suspended vehicles) and Form 720's common abstracts (communications, ship passengers,
  retail trucks, diesel, gasoline, sport fishing, electric outboard motors, tackle boxes, indoor tanning and the PCOR
  fee) with Part III. Four hand-worked cases. Gate: 923 tests, bench 320/320 (77 source-proven, 243
  hand-worked), 129 rules, 544 authorities, 370 snapshots.
- **2026-12-26 (CFCs and foreign partnerships, 13.13 done):** Form 8992 from a case's `cfcs` list: net CFC tested
  income, the deemed tangible income return (10% of QBAI) less specified interest expense for 2024-2025, and the
  December 2026 revision's net CFC tested income with no DTIR, on Schedule 1 line 8o; Form 5471 Schedule I lines 1-4
  on line 8n; Schedule K-1 (Form 8865) through the K-1 engine. Four hand-worked cases. Gate: 901 tests, bench 316/316 (77 source-proven, 239
  hand-worked), 126 rules, 532 authorities, 358 snapshots.
- **2026-12-26 (PFICs, 13.13 part 2):** Form 8621 Parts III and IV for each fund in a case's `pfics` list: QEF
  ordinary earnings and net capital gain (less the section 951 or 1293(g) parts), mark-to-market gains and the losses
  allowed up to the unreversed inclusions, at year end or on disposition. Ordinary amounts go to Schedule 1 line 8z,
  QEF gains to Schedule D Part II (so the capital gain rates apply), and a PFIC routes the NIIT to its existing
  refusal. Three hand-worked cases. Gate: 880 tests, bench 312/312 (77 source-proven, 235
  hand-worked), 125 rules, 517 authorities, 345 snapshots.
- **2026-12-26 (foreign tax credit, FBAR and Form 8938, 13.13 part 1):** Form 1116 for passive and general
  category income (the apportioned deductions, the limitation from taxable income and regular tax, the unused taxes) and
  the election without the form, on Schedule 3 line 1; the AMT now abstains for a foreign tax credit only when it could
  change the AMT; the FBAR and Form 8938 requirements. Four hand-worked cases; refusals are TODO 13.25. Gate: 861 tests, bench 309/309 (77 source-proven, 232 hand-worked), 124 rules,
  511 authorities, 341 snapshots.
- **2026-12-26 (exempt organizations, 13.12 done):** Form 990-T from a list of unrelated trades (each trade's UBTI
  and NOL, contributions, the specific deduction, corporate and trust rates, payments, the filing requirement) and the
  Form 990 / 990-EZ / 990-N choice. Four hand-worked cases; the bench now compares true/false and text values
  exactly. Refusals are TODO 13.24. Gate: 849 tests, bench 305/305 (77 source-proven, 228 hand-worked), 121 rules,
  499 authorities, 330 snapshots.
- **2026-12-26 (gift and estate taxes, 13.11 done):** Form 709 from a list of gifts (annual exclusion by donee,
  gift splitting, spouses and charities, prior gifts and the applicable credit) and Form 706 (Recapitulation, Table A,
  the applicable credit with DSUE, the filing requirement and the DSUE amount portable to a surviving spouse). Four
  hand-worked cases; leftovers are TODO 13.23. Gate: 828 tests, bench 301/301 (77 source-proven, 224 hand-worked), 117 rules, 487
  authorities, 318 snapshots.
- **2026-12-26 (employment taxes, 13.10 done):** Forms 941, 944 and 940 (with Schedule A) as returns of their own,
  and `irontax payroll`, which takes each employee's pay by quarter and figures the four Forms 941 (or Form 944),
  Form 940 with the credit reduction and quarterly liability, every W-2 and the W-3, and reconciles the W-3 with the
  returns; household employers get Schedule H into their Form 1040. Five hand-worked cases; leftovers are TODO 13.22.
  297/297 benchmark cases; 811 tests pass.
- **2026-12-26 (multiyear, 3.7 done):** `irontax multiyear` runs consecutive years, carrying the carryovers, K-1 basis
  and suspended losses, depreciable assets and installment sales from each year into the next, refusing any silent
  replacement of carried state. One hand-worked two-year NOL case.
- **2026-12-26 (carryforwards, 13.8 done):** individual NOLs (Form 172 Part I, the 80% NOL deduction on Schedule 1
  line 8a with a first pass, the carryover under §172(b)(2), Form 6251 lines 2e-2f) and `irontax rollforward`, which
  carries every figured carryover and each K-1's basis and suspended losses into next year's case. Two hand-worked
  NOL cases; leftovers are TODO 13.20 and 13.21.
- **2026-12-26 (flow-through, 13.7 done):** `irontax simulate` runs a Form 1065 or Form 1120-S case with its owners:
  entity page 1 and Schedule K, each owner's K-1 (shares, guaranteed payments, box 14 code A, distributions), and each
  owner's Form 1040 through the existing K-1 paths, in one result. Two hand-worked cases check the entity lines, the
  K-1 boxes and each owner's total income; leftovers are TODO 13.19.
- **2026-12-26 (estates and trusts, 13.6 done):** a case with `"return": "1041"` runs the new `fed.fid.*` rules: Form 1041
  income and Schedule A, Schedule B (DNI, the tax-exempt interest adjustment, the distribution deduction), the
  exemption by entity, the Table 5 brackets with Schedule D Part V, the trust NIIT, payments and the balance. The
  2026 rate table and qualified disability trust exemption come from Rev. Proc. 2025-32, since the 2026 draft
  instructions still print 2025's figures. Four hand-worked cases; the rest is TODO 13.18.
- **2026-12-26 (C corporations, 13.5 done):** a case with `"return": "1120"` runs the new `fed.corp.*` rules, a
  corporation issue catalog and only its own guards. Form 1120 for 2024-2026 from the stored forms and instructions
  (2026 drafts): total income, the charitable limit with the 2026 1% floor, the dividends-received deduction with the
  section 246(b) worksheet, the NOL deduction with the 80% limit, Schedule J at 21%, and the amount owed or overpaid.
  Current E&P from the Form 5452 worksheet and a `distributions` list split by Pub. 542, with a Form 5452 table.
  The three Pub. 542 examples and the Form 5452 worksheet example are source-proven; the rest is TODO 13.17.
- **2026-12-26 (S corporation K-1s, 13.4 done):** `s_corporation_k1s` run through Form 7203: stock basis,
  distributions over basis to Form 8949, losses against debt basis, debt basis restoration and the gain on repaying
  a reduced-basis note, and Part III's pro rata allocation and carryforward. The boxes share the partnership path
  and Form 8582; an officer's distributions with less in wages are flagged for a reasonable compensation review.
  The K-1 guard now covers estates and trusts (TODO 13.6), citing the Schedule K-1 (Form 1041) instructions.
  276/276 benchmark cases; 694 tests pass.
- **2026-12-26 (at-risk and passive limits, 13.3 done):** Form 6198 holds a K-1's box 1 to the simplified amount
  at risk and carries the rest forward; passive K-1 activities go through Form 8582 (modified AGI, the $25,000
  special allowance and its phase-out, the MFS rules, the losses allowed), with the allowed and unallowed loss
  allocated by activity and a carryforward table in the report. The three Pub. 925 examples are source-proven
  cases; what 13.3 still refuses by name is TODO 13.16. 273/273 benchmark cases; 676 tests pass.
- **2026-12-26 (partnership K-1s, 13.3 part 1):** `partnership_k1s` computes the partner's basis worksheet and the
  section 704(d) limit (pro rata by class, suspended losses carried forward) and places every supported box on the
  return, with self-employment, QBI, NIIT and EIC follow-through and a Form 461 screen. The K-1 guard now covers
  S corporation, estate and trust K-1s (TODO 13.4). 270/270 benchmark cases (the Pub. 541 Juan and Teresa example
  is source-proven); 664 tests pass.
- **2026-12-26 (asset dispositions, 13.2 done):** a Form 4562 asset with a `disposed` entry gets the
  year-of-disposition depreciation from the stored Pub. 946 (half-year, the quarter's percentage, mid-month; the
  Pub. 946 rental example is a source-proven case) and its depreciation allowed or allowable to date, and its sale
  goes to Form 4797; 15-year section 1250 property recaptures its depreciation over straight line (line 26a-26b). A
  new guard reports business casualties (Form 4684), and what 13.2 still refuses by name is TODO 13.15. 267/267
  benchmark cases; 643 tests pass.
- **2026-12-26 (Form 8824, 13.2 part 3):** like-kind exchanges of real property for 2024-2026 from the stored Form
  8824 and its instructions: lines 15-25, section 1245 real property recapture, the 45- and 180-day limits, and line
  22 to Form 4797 or Schedule D, with the unrecaptured section 1250 gain from IRC section 1(h)(6). The instructions'
  Taylor and Finley example gives three source-proven cases. 264/264 benchmark cases; 630 tests pass.
- **2026-12-26 (Form 6252, 13.2 part 2):** installment sales for 2024-2026 from the stored Form 6252 with its
  instructions (re-fetched in flow mode), Pub. 537 and the Schedule D instructions: lines 5-26 per sale, the
  year-of-sale recapture, unrecaptured section 1250 gain reported first, and line 26 to Form 4797 or Schedule D. Three
  Pub. 537 examples are source-proven cases. 259/259 benchmark cases; 610 tests pass.
- **2026-12-26 (Form 4797, 13.2 part 1):** sales of business property for 2024-2026 from the stored Form 4797 and its
  instructions (2026 drafts, with the new line numbers), the Schedule D instructions' worksheet and Pub. 544: per-sale
  placement, section 1245 recapture, section 1231 netting with the 5-year lookback (the Pub. 544 example is a
  source-proven case), unrecaptured section 1250 gain, Schedule 1 line 4 (new in total income) and Form 8960 lines
  5a-5b. 254/254 benchmark cases; 588 tests pass.
- **2026-12-26 (coverage map, 13.9 done):** seven federal tax types mapped to computed rules, guards and out-of-scope
  items with their TODO numbers; validation fails on an unmapped rule. 568 tests pass.
- **2026-12-26 (Form 4562, 13.1 done):** depreciation and amortization for 2024-2025 from Pub. 946 and the Form 4562
  instructions (stored as 2024 and 2025 snapshots, raw and layout): a per-asset preparer (`assets` in a case), Part I as
  rule steps, Schedule C net profit from the profit before depreciation, five Pub. 946 worked examples as
  source-proven benchmark cases. 2026 is guarded (the IRS drafts posted as 2026 are 2025 text). 250/250 benchmark
  cases; 564 tests pass.
- **2026-12-26 (Trump accounts, 12.23 done):** Form 5329 Parts X and XI (2026 draft): 6% of the Trump account excess
  contributions not distributed (Schedule 2 line 18) and 100% of the distributed earnings (Schedule 2 line 5). Part XI
  was not flagged anywhere before. 242/242 benchmark cases; 550 tests pass.
- **2026-12-26 (Form 5329 Parts II-VIII, 12.22 done):** Parts II-VIII for 2024-2026 from the stored forms (2026
  draft). Form 2210 line 2 now counts Part II ("additional tax on distributions only"), and the 2026 Schedule 3-A
  line 4 counts Parts III-VIII (Schedule 2 line 18). The new 2026 Part X (Trump accounts) is guarded as 12.23.
  241/241 benchmark cases; 549 tests pass.
- **2026-12-26 (Form 8606, 12.22 part 2):** Form 8606 Parts I-III for 2024-2026 from the stored final forms and
  instructions (the 2026 instructions are a draft): line 4b comes from lines 15c, 18 and 25c, line 14 carries the
  basis forward. The retirement-basis guard is removed. 237/237 benchmark cases; 530 tests pass.
- **2026-12-26 (Simplified Method, 12.22 part 1):** the pension Simplified Method Worksheet for 2024-2026 from the stored
  Form 1040 instructions. Table placement was checked on the rendered 2026 page, because the extracted text lists the
  columns out of order. The pension half of the retirement-basis guard is removed; Form 8606 stays guarded.
  233/233 benchmark cases; 517 tests pass.
- **2026-12-26 (Form 1062, 12.20 done):** lines 1-15 from the final Form 1062 (Rev. December 2025) and its
  instructions. Line 9 refigures the Tax Table, Tax Computation Worksheet or Qualified Dividends and Capital Gain Tax
  Worksheet on line 8, with the stated capital part of the gain taken out of net capital gain. Line 14 goes on the
  2026 Schedule 3 line 13e (stored final) and line 15 on Form 1040 line 24b. Refund and amount owed use line 24c. The
  guard is removed. IronTax abstains on the other tax methods, line 2 additions, stated Schedule 3 credits, and the 2026
  Form 2210 line 3 adjustment (waiting for the 2026 Instructions for Form 2210). 229/229 benchmark cases; 498 tests pass.
- **2026-12-26 (Schedule 3-A, 12.18 done):** the federal public benefit from the stored 2026 draft schedule and the
  final 2026 Form 1040, Schedule 2 and Form 5329 draft routing. Payments, refund and amount owed moved to their own
  rule (fed.ind.payments) so line 32b can use total tax. The README's abstention list was out of date (Form 2555,
  Form 8615 and Pub. 596 Worksheet 1 are computed) and is corrected. 229/229 benchmark cases; 489 tests pass.
