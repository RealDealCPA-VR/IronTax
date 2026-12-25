# Decisions

Dated entries for choices that are not obvious from the code.

## 2026-12-25 — Standard library only at runtime
Same rule as IronTools and IronXL. Everything the engine needs (Decimal, ast, json, sqlite3,
http.server, urllib) is in the standard library. Optional extras (`pypdf`) are imported lazily.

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
