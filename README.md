# IronTax

A local-first tax reasoning engine. It calculates with a full trace, cites only authority it can
quote from a stored source, classifies every conclusion, and says plainly what it cannot do.

* **Forward (compliance):** facts → issues → governing rules → traced calculation → authority →
  independent challenge → validation → classified conclusions and escalations (a *work product*).
* **Backward (planning):** an objective → permitted elections and actions, each simulated by the
  engine, ranked, and always reported as **proposed**, never as completed. Steps are ordered by
  prerequisites and deadlines. Filing due dates come from the case's `calendar`, never guessed,
  and a step whose deadline has passed (`as_of`) is rejected.

IronTax runs fully offline on the Python standard library. A language model is optional and can
only propose facts (with quotes checked against the text), point at catalog issues and raise
reviewer questions. It never computes tax and never certifies a result.

## What it covers today

**Federal individual income tax, tax years 2024 and 2025**, as a first vertical slice: Form 1040 income and
AGI (including line 7 / 7a capital gain or loss within the §1211(b) limit), Schedule SE, standard or itemized
deduction (amount supplied), Tax Table, Tax Computation Worksheet and the Qualified Dividends and Capital
Gain Tax Worksheet, child tax credit and ACTC (Schedule 8812 Parts I and II-A), earned income credit
(eligibility steps, Worksheets A and B, the EIC Table method), total tax, refund or balance due.

For 2025 the amounts come from Rev. Proc. 2024-40 and the 2025 forms and instructions, with the
Pub. L. 119-21 (July 4, 2025) changes: the higher standard deduction ($15,750 / $31,500 / $23,625), the
$2,200 child tax credit with its new filer SSN requirement, and Schedule 1-A (qualified tips, qualified
overtime, car loan interest and the enhanced deduction for seniors). The qualifying amounts on Schedule 1-A
are entered by the preparer; IronTax computes the limits, the MAGI phaseouts and the senior deduction.

Provisions it does not implement yet are *guards*: when one may apply (NIIT, Additional Medicare Tax,
AMT, K-1s, Social Security benefits, retirement distributions, PTC), the affected conclusions are marked
**uncertain** and a preparer escalation is raised. Where a different method is required (Schedule D Tax
Worksheet, Form 2555, Form 8615, Pub. 596 Worksheet 1, Schedule 8812 Part II-B, and a 2025 child tax
credit claimed by a filer without a valid SSN) the engine abstains. Other years (2023 and earlier, 2026
and later) abstain.

The authoritative list is generated from the rule registry, never written by hand:
[docs/CAPABILITIES.md](docs/CAPABILITIES.md). The work queue is [TODO.md](TODO.md).

Every figure in the knowledge base comes from an official document stored under
`src/irontax/knowledge/sources/` with the SHA-256 of the original file. Verified excerpts are checked
against those snapshots on every run (`irontax authorities verify`). Statute records not yet
snapshotted are marked *unverified*, and conclusions that rest on them are at most *conditional*.

## Install

```
pip install -e .            # runtime: standard library only
pip install -e ".[dev]"     # + pytest
pip install -e ".[llm]"     # + the official anthropic SDK, only for the optional Claude provider
pip install -e ".[crypto]"  # + cryptography, only to encrypt client workspaces at rest (IRONTAX_KEY)
```

Python 3.11 or later. The tests also run without installing: `python -m pytest -q`.

## Use

```
irontax resolve examples/single-w2.json           # ten-stage work product (Markdown; --json for JSON)
irontax calc --year 2024 --facts '{"filing_status":"single","wages":50000}' --target total_tax --trace
irontax plan examples/mfj-two-children.json       # ranked, proposed alternatives
irontax rules list | show <id> | validate
irontax rules tree <id>                           # the rule as if/then/else branches, for a human reviewer
irontax rules constraints [<id>]                  # every predicate, and when a rule abstains
irontax sources list | check | impact <id>        # snapshots; what a changed source affects
irontax sources add <file|url> --id <id> --title "<title>" --url <official url> [--replace] [--mode layout|flow|raw]
irontax authorities list | show <id> | verify | conflict <id> <id> --year 2024
irontax bench                                     # benchmark metrics (full IRS Tax Table included)
irontax capabilities --write                      # regenerate docs/CAPABILITIES.md
irontax export examples/single-w2.json --format irontrace|workpaper|html
irontax knowledge save <case> --issue <id> --verified-by "<name>" | list | regress
irontax client init <id> | list | show <id> | keygen  # per-client folders under clients/ (git-ignored)
irontax resolve case.json --client <id>           # also store the case and work product there
irontax signoff <name> --client <id> --reviewer "<name>" --decision approved|changes_requested|rejected
irontax signoff <name> --client <id> --status     # sign-offs go stale if the work product changes
irontax memo <name> --client <id> --out memo.html # printable memo with its sign-offs
irontax serve                                     # REST API + local GUI on http://127.0.0.1:8765
irontax mcp                                       # MCP server over stdio
```

Exit codes: `0` ok · `1` error · `2` validation problem or failed benchmark · `3` work product not releasable.

Facts can be plain values or `{"value": ..., "source": "document|client_statement|assumption|computed|user", "ref": "..."}`.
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

```json
{ "mcpServers": { "irontax": { "command": "irontax", "args": ["mcp"] } } }
```

Tools: `irontax_fact_schema`, `irontax_calculate`, `irontax_resolve`, `irontax_plan`, `irontax_rules`,
`irontax_authority`, `irontax_capabilities`. None of them writes files or reaches the network.

### REST and GUI

`irontax serve` binds to 127.0.0.1, refuses non-local `Host` headers (DNS rebinding), and serves a
single-page GUI at `/`. Endpoints: `GET /api/health | capabilities | facts | rules | rules/<id> | authorities/<id>`,
`POST /api/calculate | resolve | plan`.

## Conclusions are classified

| Class | Meaning |
|---|---|
| established | Supported by verified authority and stated facts, nothing open |
| conditional | Holds if stated assumptions, elections or unverified authority hold |
| uncertain | A provision IronTax does not implement may change it, facts conflict, or a check failed |
| unsupported | Cannot be reached: missing facts, an unsupported year, or an abstention |

Firm policies (`knowledge/policies/`) decide what blocks release and what needs review. A client's
acknowledgment is recorded but never changes a classification.

## Optional language model

```
irontax ask "I'm single and earned $62,500 in wages" --model ollama:llama3.1     # model on this machine
IRONTAX_ALLOW_REMOTE=1 irontax resolve case.json --model anthropic               # Claude (claude-opus-5-6)
```

* **Local first.** `ollama:<model>` and `local:<model>` (`IRONTAX_LOCAL_URL`) talk to a server on this
  machine. A remote provider must be enabled explicitly with `IRONTAX_ALLOW_REMOTE=1`.
* **Redaction.** SSNs/ITINs, EINs, emails, phone and account numbers are replaced before any call.
  Every remote call is appended, as sent, to `.irontax/audit.jsonl`.
* **No repeat inference.** Answers are cached by a hash of the request in `.irontax/cache/`.
* **Validated output.** Model-proposed facts must name a known input, quote the case text and pass
  type checks; they enter the case as assumptions, and the default policy sends the work product to review.
* **Claude credentials:** `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`.
  The default model, `claude-opus-5-6`, requires 30-day data retention. Under zero data retention,
  use `--model anthropic:claude-opus-5-5`. Requests opt in to Anthropic's server-side refusal fallback.

## Benchmarks

`benchmarks/cases/` holds cases whose expected values come from outside the engine: quoted from a
stored IRS source (checked against the snapshot) or hand-worked with the derivation written down.
`irontax bench` reports calculation accuracy, appropriate abstention, false certification, issue
coverage, citation validity, tax-year applicability and inference calls, and re-checks every row of
the 2024 and 2025 IRS Tax Tables and every cell of the 2024 and 2025 EIC Tables through the full engine.

## Layout

```
src/irontax/
  expr.py engine.py rules.py      safe expression language, lazy traced evaluator, rule IR
  authority.py knowledge.py       authority store (hierarchy, conflicts, verification), loader
  issues.py compliance.py         issue spotting, conflicts, classification, firm policies
  pipeline.py planner.py          ten-stage resolution; backward planning over a transaction graph
  bench.py capabilities.py        benchmarks and the generated capability matrix
  llm.py assets.py integrations.py optional model; verified knowledge assets; IronTrace/IronXL export
  explain.py sources.py           rule decision trees and constraints; source ingestion and impact
  workspace.py review.py          client workspaces (optional encryption); sign-off and HTML memo
  cli.py mcp_server.py rest.py ui/ interfaces
  knowledge/                      sources, authorities, rules, issues, policies, planning, assets
benchmarks/  docs/  examples/  tests/
```

Contributors and agents: read [CLAUDE.md](CLAUDE.md) before adding anything to `knowledge/`.

IronTax supports professional judgment and does not replace it. Nothing it produces is tax advice
until a qualified preparer has reviewed it.
