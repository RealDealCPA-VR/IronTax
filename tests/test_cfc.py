"""CFCs and foreign partnerships (TODO 13.13 part 3): Form 8992 and Form 5471 Schedule I on Schedule 1 lines 8o
and 8n, and Schedule K-1 (Form 8865) through the K-1 engine."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()
ALPHA = {"name": "Alpha Ltd", "tested_income": 60000, "qbai": 200000, "tested_interest_expense": 5000, "subpart_f": 8000}
BETA = {"name": "Beta GmbH", "tested_loss": 10000}


def run(cfcs=None, year=2025, k1s=None, **facts):
    case = {"tax_year": year, "facts": {"filing_status": "single", "wages": 150000, **facts}}
    if cfcs is not None:
        case["cfcs"] = cfcs
    if k1s is not None:
        case["partnership_k1s"] = k1s
    return resolve(case, KB)


def agi(wp):
    return Decimal(str(wp.calculation["values"]["agi"]))


def test_gilti_2025_with_qbai_and_interest_expense():
    wp = run([ALPHA, BETA])
    f = wp.form_8992
    # net CFC tested income 60,000 - 10,000; DTIR 10% of 200,000; net DTIR 20,000 - 5,000; GILTI 50,000 - 15,000
    assert (f["f8992_line3"], f["f8992_dtir"], f["f8992_line3c"], f["f8992_line4"], f["f8992_inclusion"]) == \
        (50000, 20000, 5000, 15000, 35000)
    assert agi(wp) == 150000 + 8000 + 35000
    assert "fed.ind.cfc_inclusions" in [i["id"] for i in wp.issues]
    assert "## Forms 5471 and 8992" in wp.to_markdown()


def test_interest_income_offsets_interest_expense():
    wp = run([{**ALPHA, "tested_interest_income": 7000}])
    assert wp.form_8992["f8992_line3c"] == 0
    assert wp.form_8992["f8992_inclusion"] == 60000 - 20000


def test_dtir_can_wipe_out_gilti():
    wp = run([{"name": "Gamma", "tested_income": 15000, "qbai": 300000}])
    assert wp.form_8992["f8992_inclusion"] == 0
    assert agi(wp) == 150000


def test_net_tested_loss_means_no_inclusion():
    wp = run([{"name": "Gamma", "tested_income": 5000}, BETA])
    assert (wp.form_8992["f8992_line3"], wp.form_8992["f8992_inclusion"]) == (0, 0)


def test_2026_net_cfc_tested_income_has_no_dtir():
    wp = run([{"name": "Alpha Ltd", "tested_income": 60000, "subpart_f": 8000}, BETA], year=2026)
    assert wp.form_8992["f8992_inclusion"] == 50000
    assert agi(wp) == 150000 + 8000 + 50000


def test_2026_refuses_the_2022_form_columns():
    with pytest.raises(ValueError, match="December 2026"):
        run([ALPHA], year=2026)


def test_subpart_f_alone_goes_to_line_8n():
    wp = run([{"name": "Delta", "subpart_f": 12000}], wages=60000)
    assert agi(wp) == 72000


def test_niit_refuses_with_cfc_stock():
    wp = run([ALPHA], wages=300000)
    assert any("1.1411-10" in str(m) for m in wp.calculation["abstained"].values())


@pytest.mark.parametrize("bad, msg", [
    ({"name": "X", "tested_income": 1, "section_962": True}, "section 962"),
    ({"name": "X", "tested_income": 1, "consolidated_group": True}, "consolidated group"),
    ({"name": "X", "tested_income": 1, "tested_loss": 1}, "not both"),
    ({"name": "X", "tested_loss": 1, "qbai": 5}, "tested income CFC"),
    ({"name": "X", "tested_income": -5}, "not negative"),
    ({"name": "X", "dividends": 1}, "unknown keys"),
    ({"tested_income": 1}, "needs a name"),
])
def test_bad_cfcs_are_refused(bad, msg):
    with pytest.raises(ValueError, match=msg):
        run([bad])


def test_figured_inclusions_cannot_also_be_stated():
    with pytest.raises(ValueError, match="figured from the case's cfcs"):
        run([ALPHA], section_951a_inclusion=100)


def test_cfcs_only_on_an_individual_return():
    with pytest.raises(ValueError, match="individual return"):
        resolve({"tax_year": 2025, "return": "1120", "facts": {}, "cfcs": [ALPHA]}, KB)


def test_form_8865_k1_runs_through_the_k1_engine():
    k1 = {"partnership": "Euro LP", "form": "8865", "box1": 4000, "beginning_basis": 10000,
          "material_participation": True, "trading_business": False, "all_at_risk": True}
    wp = run(k1s=[k1], wages=50000)
    assert agi(wp) == 54000
    assert "i8865-2025" in [a["id"] for a in wp.authorities]
    assert wp.schedule_k1["partnerships"][0]["form"] == "8865"


def test_k1_form_must_be_1065_or_8865():
    with pytest.raises(ValueError, match="'1065'"):
        run(k1s=[{"partnership": "X", "form": "1120", "beginning_basis": 0}])


@pytest.mark.parametrize("year", [2024, 2025])
def test_gilti_years(year):
    assert run([ALPHA], year=year).form_8992["f8992_inclusion"] == 60000 - 15000
