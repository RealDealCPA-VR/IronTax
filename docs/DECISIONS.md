# Decisions

Dated entries for choices that are not obvious from the code.

## 2026-12-25 — Standard library only at runtime
Same rule as IronTools and IronXL. Everything the engine needs (Decimal, ast, json, sqlite3,
http.server, urllib) is in the standard library. Optional extras (`pypdf` for `[pdf]`, `anthropic`
for `[llm]`, `cryptography` for `[crypto]`, and `gunicorn` for `[server]`) are imported lazily and
never required by the deterministic calculation engine.

## 2026-12-25 — Rules are JSON with a Python-syntax expression subset, not a new DSL
A custom grammar would need its own parser, error messages and documentation. Python's `ast`
already parses the syntax; IronTax whitelists the node types and functions it allows and compiles
each expression once into a closure. Reviewers can read the expressions without learning anything.

## 2026-12-25 — Knowledge ships inside the package
`src/irontax/knowledge/` is package data, so an installed IronTax works without a checkout.
Benchmarks live outside the package (`benchmarks/`) to keep expected answers physically separate
from the engine that is being measured.

## 2026-12-25 — A figure enters the knowledge base only from a stored source snapshot
Tax figures recalled from memory are not acceptable. Each figure's authority record quotes the
source text, and `irontax authorities verify` checks that quote against the stored snapshot.
While verifying, Rev. Proc. 2023-34 §3.01 Tables 2–4 were found to print "the excess over
$191,150" where the bracket starts at $191,950; the published base amounts confirm $191,950.
The validator now cross-checks every bracket schedule against its published base amounts.

## 2026-12-25 — The Tax Table is computed, then proven against the published table
The 2024 Tax Table booklet does not state its method in its text. IronTax computes it from the
rate schedule at the midpoint of each row ($5/$10 rows below $25, $25 rows below $3,000, $50 rows
from $3,000 to $100,000), rounded half up to whole dollars. Benchmarks compare that against rows
read from the booklet, so the method is verified by evidence, not assumed.

## 2026-12-25 — Unimplemented provisions are guarded, not ignored
A Form 1040 result that silently omits the QBI deduction or EITC is wrong. `guard` rules fire
when such a provision may apply, and the conclusion becomes "uncertain" with the gap named.
A guard that cannot be decided — a fact it reads is missing, or a value it reads abstained — counts as
"cannot be ruled out": the affected conclusions are "uncertain" too, its missing facts are listed with
what they are needed for, and a preparer escalation names it. (Until TY2026 the pipeline read only the
guards that fired, so an undecidable guard was dropped silently.) A guard input may still have a default,
but only with a stated assumption, which caps the conclusion at "conditional".

## 2026-12-25 — A rule spans years; its authorities are filtered by year
Extending the TY2024 rules to 2025 keeps one rule per provision with `by_year` parameters, rather
than copying each rule per year. Each rule lists the authorities for every year it covers (the 2024
form and the 2025 form, Rev. Proc. 2023-34 and Rev. Proc. 2024-40). The engine cites only the
authorities effective for the tax year being computed (`Registry.for_year`), so a 2025 return never
cites a 2024 form, and the validator rejects a rule if any authority list in it (rule, parameter, step,
exception) has no authority effective for one of its years. The U.S. Code record for §24 quotes the
2023 edition ("$2,000"), so it now ends at 2024; Pub. L. 119-21 §70104 governs 2025.
A year-specific rule (Schedule 1-A, 2025 only) is reached through a year-keyed parameter
(`form_has_schedule_1a_line`; it was `form_has_line_13b` until the 2026 form moved Schedule 1-A to line 13a)
so that 2024 returns never consult it, and the issue catalog can limit an issue to the years its targets
are computed for (`years`). The 2026 line 12f charitable deduction uses the same pattern (`form_has_line_12f`).

## 2026-12-25 — An IRS early-release draft may be cited, typed as a draft
When TY2026 was added, Rev. Proc. 2025-32, the final 2026 forms and Pub. 596 (2026) were published, but the
2026 Form 1040 instructions (Tax Table, Tax Computation Worksheet, line 12f and Schedule 3-A instructions),
the Schedule 8812 instructions and Schedule 3-A existed only as IRS early-release drafts ("not for filing").
Every 2026 amount in a rule comes from a final document; the drafts are cited only for the Tax Table method,
the worksheet layouts and eligibility text, and they back the 2026 Tax Table benchmark. Such records get their
own authority type, `form_draft` (rank 25, below final forms and instructions), a note saying they are drafts,
and a TODO (12.19) to replace them with the final release, so a draft can never pass for a final document.
Schedule 3-A initially entered as a guard and was later implemented as a computed rule (`fed.ind.schedule_3a`,
TODO 12.18) citing the `form_draft` authority until the final IRS release replaces the draft (TODO 12.19).
