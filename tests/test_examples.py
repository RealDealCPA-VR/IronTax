"""Every example case the README points to resolves completely: nothing missing, refused or guarded (the work product
is releasable on its facts). trust-beneficiaries.json is for `irontax simulate` and asks for its Form 8960 lines (they
are stated, not figured); the payroll examples are for `irontax payroll`."""
import json
from pathlib import Path

import pytest

from irontax.pipeline import resolve

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
RESOLVE = sorted(p.name for p in EXAMPLES.glob("*.json")
                 if not p.name.startswith("payroll-") and p.name != "trust-beneficiaries.json")


def test_the_list_is_complete():
    assert len(RESOLVE) == 13


@pytest.mark.parametrize("name", RESOLVE)
def test_example_resolves_completely(kb, name):
    wp = resolve(json.loads((EXAMPLES / name).read_text(encoding="utf-8")), kb)
    assert not wp.calculation["abstained"], wp.calculation["abstained"]
    assert not wp.missing_facts and not wp.unsupported, (wp.missing_facts, wp.unsupported)
