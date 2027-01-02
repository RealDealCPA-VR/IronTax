# IronTax architecture

IronTax turns tax authority into executable, traceable rules and runs them over a taxpayer's
facts. It is not a chatbot: an LLM is optional and is never the thing that certifies a result.

```
 sources/      verbatim snapshots of official documents (+ SHA-256 of the original bytes)
    │
 authorities/  citation records: type, jurisdiction, effective dates, excerpt (must match a snapshot)
    │
 rules/        rule IR (JSON): inputs, parameters by tax year, steps, exceptions, outputs
    │            └─ compiled once by expr.py into closures that record a trace
    ▼
 engine.py     lazy dataflow: a name is a fact, a rule output, or a declared default
    │            missing facts → reported, never guessed; years without parameters → abstain
    ▼
 pipeline.py   ten stages → WorkProduct (issues, authorities, calculations + trace,
    │            alternatives, challenges, validation, classified conclusions, escalations)
    ▼
 interfaces    SDK (irontax/__init__) · CLI · MCP (stdio + Streamable HTTP /mcp) · REST (WSGI/Gunicorn) + local GUI
```

## Core ideas

1. **One data path for every fact.** A fact has a value and provenance (`document`,
   `client_statement`, `assumption`, `computed`). A rule default is an assumption, so
   using one makes the conclusion "conditional", not "established".
2. **Rules are data, compiled once.** The IR is JSON so it can be diffed and reviewed. Expressions
   use a small Python-syntax subset parsed with `ast` (no `eval`). Arithmetic is `Decimal`.
3. **Laziness gives honest missing-fact reports.** Ternaries and `and`/`or` short-circuit,
   so the engine demands only the facts a taxpayer's situation actually needs.
4. **Every number is traceable.** Each step records its expression, the values it used, its result,
   and the authorities behind it.
5. **Coverage guards instead of silent gaps.** A `guard` rule fires when a provision IronTax does not
   implement may apply. The result is then "uncertain" and the gap is named.
6. **Separation of generation and certification.** Benchmark expected values come from outside
   the engine (IRS tables, worked examples) and name their source. Knowledge assets are marked
   verified only by a named human.

## Modules

| Module | Responsibility |
|---|---|
| `money.py` | Decimal parsing, rounding helpers |
| `expr.py` | Safe expression compiler with tracing |
| `authority.py` | Sources, authority records, hierarchy, conflict resolution, citation verification |
| `courts.py` | Circuits from 28 U.S.C. 41 (read from its authority record); where a Tax Court decision is appealable |
| `rules.py` | Rule IR model, loader, validator |
| `engine.py` | Fact model and lazy evaluation over the rule registry |
| `knowledge.py` | Load the packaged knowledge base; knowledge assets and regression |
| `issues.py` | Issue catalog and deterministic issue spotting |
| `compliance.py`, `positions.py` | Conclusion classification, firm policies, client decision log, Circular 230 §10.34 / §6694 position review |
| `pipeline.py` | The ten-stage case resolution pipeline and the work product |
| `planner.py` | Transaction graph, planning actions, bounded search and ranking |
| `carryforward.py`, `multiyear.py` | Year-to-year carryforward extraction and consecutive multi-year return simulation |
| `flowthrough.py`, `fiduciary_k1.py` | Entity-to-owner simulation for Forms 1065, 1120-S, and 1041 Schedules K-1 |
| `payroll.py`, `rentals.py` | Full-year payroll orchestration (Forms 941/944/940/W-2/W-3/Schedule H) and Schedule E Part I rentals |
| `documents.py` | Fillable IRS PDF form extraction (W-2, 1098, 1099-*, 1099-B) with provenance |
| `sources.py`, `watch.py`, `newlaw.py` | Source snapshot ingestion/impact, IRS/state source watchdog, IRB & Title 26 new-law monitor |
| `research.py`, `mining.py` | BM25 passage retrieval over stored snapshots, quote-verified synthesis, draft-rule pattern mining |
| `capabilities.py`, `explain.py` | Generated capability/coverage matrix, fact schema filtering, rule decision trees and constraints |
| `workspace.py`, `review.py` | Encrypted per-client workspaces (MultiFernet + per-tenant HKDF), reviewer sign-off, printable HTML memos |
| `llm.py` | Optional model providers (Anthropic, vLLM, Ollama, OpenAI-compatible), PII redaction, cache, zero-retention enforcement |
| `bench.py` | Benchmark runner and metrics (cases + full IRS/CA published tables) |
| `integrations.py` | IronTrace and IronXL exports |
| `cli.py`, `mcp_server.py`, `rest.py`, `ui/` | CLI (`irontax`), stdio & Streamable HTTP MCP (`/mcp`), WSGI/Gunicorn REST API, and local web GUI |
