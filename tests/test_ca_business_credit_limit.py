"""California's $5,000,000 business credit limitation (TODO 14.4), Schedule P (540) and (540NR) Part III, 2024-2026:
"The total of all business credits including the carryover of any credit for the taxable year may not reduce the
'net tax' by more than $5,000,000", the credits outside the limitation "applied after any business credits", and the
disallowed business credits carried over (or, by the FTB 3870 election, refunded later: refused by name).

Hand-worked (2025 Form 540 booklet): married filing jointly, wages 100,000,000, standard deduction 11,412: line 19
99,988,588; Schedule Y: 144,439.65 + 12.3% x (99,988,588 - 1,485,906) = 12,260,269.54 (line 31 = line 35, the
exemption credits phased out). Schedule P: AMTI 100,000,000, exemption phased out, TMT 7% = 7,000,000; excess tax
5,260,269.54."""
from decimal import Decimal

from test_ca_540 import _run

RICH = {"wages": 100000000}


def test_business_credits_over_five_million_are_disallowed_and_reported():
    # 8,000,000 of credits on lines 43-45, 7,000,000 of them business credits: 2,000,000 disallowed, 6,000,000 left.
    # Over the 5,260,269.54 excess tax, so Section A is asked; with none, line 47 = min(6,000,000, line 35).
    wp, v, ab = _run(2025, **RICH, ca_nonrefundable_credits=8000000, ca_business_credits=7000000,
                     ca_ftb_3870_election=False, ca_credits_section_a=0)
    assert (v["ca_line35"], v["ca_p_line24"]) == (Decimal("12260269.54"), 7000000)
    assert v["ca_business_credit_disallowed"] == 2000000
    assert (v["ca_line47"], v["ca_line48"]) == (6000000, Decimal("6260269.54"))
    # Business credits within the limit: nothing disallowed, all 8,000,000 used; the election is not asked.
    wp, v, ab = _run(2025, **RICH, ca_nonrefundable_credits=8000000, ca_business_credits=5000000, ca_credits_section_a=0)
    assert (v["ca_business_credit_disallowed"], v["ca_line47"]) == (0, 8000000)
    assert "ca_ftb_3870_election" not in wp.calculation["missing_facts"]


def test_the_split_is_asked_only_over_the_limit():
    wp, v, _ = _run(2025, **RICH, ca_nonrefundable_credits=8000000, ca_credits_section_a=0)
    assert "ca_business_credits" in wp.calculation["missing_facts"]
    wp, v, _ = _run(2025, **RICH, ca_nonrefundable_credits=5000000, ca_credits_section_a=0)
    assert "ca_business_credits" not in wp.calculation["missing_facts"] and v["ca_line47"] == 5000000


def test_refusals_by_name():
    _, _, ab = _run(2025, **RICH, ca_nonrefundable_credits=8000000, ca_business_credits=7000000, ca_ftb_3870_election=True,
                    ca_credits_section_a=0)
    assert "FTB 3870" in ab["ca_line47"]
    _, _, ab = _run(2025, **RICH, ca_nonrefundable_credits=8000000, ca_business_credits=9000000)
    assert "can not be more" in ab["ca_line47"]
    _, _, ab = _run(2025, **RICH, ca_nonrefundable_credits=8000000, ca_business_credits=7000000,
                    ca_ftb_3870_election=False, ca_credits_section_a=1000)
    assert "which credits are disallowed" in ab["ca_line47"]


def test_form_540nr_applies_the_same_limit():
    # A nonresident all year with California AGI equal to federal: line 62 takes the credits after the limitation.
    facts = {"filing_status": "single", "ca_resident": False, "ca_part_year_or_nonresident": True, "ca_nr_ca_agi": 100000000, "wages": 100000000,
             "ca_nr_special_credits": 8000000, "ca_business_credits": 7000000, "ca_ftb_3870_election": False,
             "ca_credits_section_a": 0}
    wp, v, ab = _run(2025, **facts)
    assert v["ca_nr_business_credit_disallowed"] == 2000000, (wp.calculation["missing_facts"], ab)
    assert "ca_nr_line62" in v and "ca_nr_line62" not in ab
