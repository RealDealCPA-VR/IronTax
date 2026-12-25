# IronTax — session operating guide

Read `TODO.md` first: it is the ordered work queue and the record of what is done.

## Rules for every session

1. **Never put a tax figure, citation or quote into `src/irontax/knowledge/` from memory.**
   Fetch the official document, store its text in `knowledge/sources/` (with the SHA-256 of the
   original bytes), quote it in an authority record, and run `python -m irontax authorities verify`.
2. **No mocks, no silent gaps.** If a provision is not implemented, add or keep a `guard` rule so the
   engine reports it, and leave its TODO box unchecked.
3. **Generation ≠ certification.** Benchmark expected values come from outside the engine and name
   their source. Do not derive an expected value by running IronTax.
4. **Keep it simple.** Standard library only at runtime. Prefer a small function over a framework.
5. **Tick a TODO box only when** the code exists, `python -m pytest -q` passes, and the acceptance
   criterion holds. Update `docs/CAPABILITIES.md` with `python -m irontax capabilities --write`.

## Commands

```
python -m pytest -q                       # tests (no install needed)
python -m irontax rules validate          # validate the rule registry
python -m irontax authorities verify      # verify every excerpt against its source snapshot
python -m irontax bench                   # benchmark metrics
python -m irontax resolve examples/<case>.json
```
