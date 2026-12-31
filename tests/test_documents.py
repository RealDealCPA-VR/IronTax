"""Facts from fillable IRS forms (TODO 7.6). Each test fills the blank form the IRS publishes (tests/fixtures/irs-forms,
see its README) with pypdf, as a payroll system or payer would, and reads it back: the amounts are the ones filled in,
so nothing here depends on IronTax's tax figures."""
import io
from decimal import Decimal

import pytest

pypdf = pytest.importorskip("pypdf")

from irontax import documents  # noqa: E402
from irontax.knowledge import load_knowledge  # noqa: E402
from irontax.pipeline import resolve  # noqa: E402

FORMS = "tests/fixtures/irs-forms/"


def fill(tmp_path, form, values, copy="CopyB", part="Top", name=None):
    """Fill the fields of one copy whose caption starts with a key of ``values``."""
    reader = pypdf.PdfReader(FORMS + form)
    caps = documents.captions(reader)
    writer = pypdf.PdfWriter(clone_from=reader)
    done = set()
    for page in writer.pages:
        vals = {}
        for annot in page.get("/Annots") or []:
            o, names = annot.get_object(), []
            x = o
            while x is not None:
                if x.get("/T") is not None:
                    names.append(str(x["/T"]))
                x = x.get("/Parent").get_object() if x.get("/Parent") is not None else None
            full = ".".join(reversed(names))
            if f"{copy}[0]" not in full or (part and f"{copy}_{part}" not in full):
                continue
            short = full.rsplit(".", 1)[-1].split("[")[0]
            for key, value in values.items():
                if caps.get(short, "").startswith(key):
                    vals[full.rsplit(".", 1)[-1]] = value
                    done.add(key)
        if vals:
            writer.update_page_form_field_values(page, vals, auto_regenerate=False)
    assert done == set(values), set(values) - done
    out = tmp_path / (name or form)
    buf = io.BytesIO()
    writer.write(buf)
    out.write_bytes(buf.getvalue())
    return out


def test_w2_boxes_become_facts(tmp_path):
    w2 = fill(tmp_path, "fw2.pdf", {"1.": "52,000.00", "2.": "4,100.00", "3.": "55,000.00", "4.": "3,410.00",
                                    "5.": "55,000.00", "6.": "797.50", "12a. Amount": "3,000.00", "12b. Amount": "800",
                                    "13. Retirement plan": "/1", "12a. Code": "D", "12b. Code": "T"})
    r = documents.read_fields(w2)
    assert r["form"] == "W-2" and r["boxes"]["1"] == Decimal("52000.00")
    out = documents.facts_from([{"path": w2}])
    f = {k: v.value for k, v in out["facts"].items()}
    assert f == {"wages": Decimal("52000.00"), "federal_withholding": Decimal("4100.00"),
                 "ss_wages": Decimal("55000.00"), "ss_tax_withheld": Decimal("3410.00"),
                 "medicare_wages": Decimal("55000.00"), "medicare_tax_withheld": Decimal("797.50"),
                 "adoption_employer_benefits": Decimal("800"), "ira_covered_you": True}
    assert out["facts"]["wages"].source == "document" and "W-2 box 1, fw2.pdf" in out["facts"]["wages"].ref
    # Box 12 code D (elective deferrals) is not a fact IronTax takes: listed, not dropped.
    assert [(n["box"], n["amount"]) for n in out["not_placed"]] == [("12 code D", "3000.00")]


def test_two_documents_add_up_and_a_spouse_keeps_their_own(tmp_path):
    a = fill(tmp_path, "fw2.pdf", {"1.": "40000", "2.": "3000", "3.": "40000"}, name="a.pdf")
    b = fill(tmp_path, "fw2.pdf", {"1.": "25000", "2.": "1500", "3.": "25000"}, name="b.pdf")
    i = fill(tmp_path, "f1099int.pdf", {"1. Interest income": "1,234.56", "3.": "100", "8.": "50",
                                        "4.": "10"}, part=None)
    out = documents.facts_from([{"path": a}, {"path": b, "owner": "spouse"}, {"path": i}])
    f = {k: v.value for k, v in out["facts"].items()}
    assert f["wages"] == 65000 and f["federal_withholding"] == 4510
    assert (f["ss_wages"], f["spouse_ss_wages"]) == (40000, 25000)
    assert (f["taxable_interest"], f["tax_exempt_interest"]) == (Decimal("1334.56"), 50)
    assert out["facts"]["wages"].ref == "W-2 box 1, a.pdf; W-2 box 1, b.pdf"


def test_1099_div_and_r(tmp_path):
    d = fill(tmp_path, "f1099div.pdf", {"1a.": "900", "1b.": "600", "2a.": "250", "5.": "40", "12.": "75",
                                        "7.": "12"}, part=None)
    r = fill(tmp_path, "f1099r.pdf", {"1.": "10000", "2a.": "10000", "4.": "1000"}, part=None)
    out = documents.facts_from([{"path": d}, {"path": r, "ira": True}])
    f = {k: v.value for k, v in out["facts"].items()}
    assert (f["ordinary_dividends"], f["qualified_dividends"], f["capital_gain_distributions"]) == (900, 600, 250)
    assert (f["qualified_reit_ptp_income"], f["tax_exempt_interest"], f["ira_distributions"]) == (40, 75, 10000)
    assert f["federal_withholding"] == 1000
    left = {(n["form"], n["box"]) for n in out["not_placed"]}
    assert left == {("1099-DIV", "7"), ("1099-R", "2a")}      # foreign tax paid; the taxable amount needs rollovers
    with pytest.raises(documents.DocumentError, match="from an IRA"):
        documents.facts_from([{"path": r}])


def test_refusals(tmp_path):
    with pytest.raises(documents.DocumentError, match="no amounts filled in"):
        documents.read_fields(FORMS + "fw2.pdf")
    top = fill(tmp_path, "fw2.pdf", {"1.": "100"}, name="top.pdf")
    both = fill(tmp_path, "fw2.pdf", {"1.": "200"}, part="Bottom", name="both.pdf")
    assert documents.read_fields(both)["boxes"]["1"] == 200
    two = pypdf.PdfWriter(clone_from=pypdf.PdfReader(str(top)))
    for page in two.pages:   # a second W-2 on the same sheet with a different amount
        two.update_page_form_field_values(page, {"f2_54[0]": "999"}, auto_regenerate=False)
    path = tmp_path / "two.pdf"
    two.write(str(path))
    with pytest.raises(documents.DocumentError, match="different amounts"):
        documents.read_fields(path)
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    with pytest.raises(documents.DocumentError, match="not a readable PDF"):
        documents.read_fields(bad)
    with pytest.raises(documents.DocumentError, match="only PDFs"):
        documents.document_text(tmp_path / "w2.png")


def test_document_facts_resolve(tmp_path):
    # The facts go into a case as they are: wages 52,000 and 4,100 withheld (single, 2025).
    w2 = fill(tmp_path, "fw2.pdf", {"1.": "52000", "2.": "4100"})
    facts = {k: v.to_dict() for k, v in documents.facts_from([{"path": w2}])["facts"].items()}
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", **facts}}, load_knowledge())
    used = wp.calculation["facts_used"]
    assert used["wages"]["value"] == 52000 and used["wages"]["source"] == "document"
    # Taxable income 52,000 - 15,750 = 36,250; 2025 Tax Table 36,250-36,300 (at 36,275: 1,192.50 + 12% x 24,350 =
    # 4,114.50): 4,115.
    assert wp.calculation["values"]["total_tax"] == 4115


def test_cli_extract_into_a_case(tmp_path, capsys):
    from irontax.cli import main
    w2 = fill(tmp_path, "fw2.pdf", {"1.": "52000", "2.": "4100", "12a. Code": "D", "12a. Amount": "3000"})
    r = fill(tmp_path, "f1099r.pdf", {"1.": "10000", "4.": "1000"}, part=None)
    case = tmp_path / "case.json"
    case.write_text('{"tax_year": 2025, "facts": {"filing_status": "single"}}', encoding="utf-8")
    assert main(["extract", str(w2), "--ira", str(r), "--case", str(case)]) == 0
    out = capsys.readouterr().out
    assert "wages: 52000  (W-2 box 1, fw2.pdf)" in out and "ira_distributions: 10000" in out
    assert "not placed: W-2 box 12 code D 3000" in out
    import json
    facts = json.loads(case.read_text(encoding="utf-8"))["facts"]
    assert facts["federal_withholding"] == {"value": 5100, "source": "document",
                                            "ref": "W-2 box 2, fw2.pdf; 1099-R box 4, f1099r.pdf"}
    # Again: the case states them now, so the documents would replace them.
    assert main(["extract", str(w2), "--case", str(case)]) == 2


def test_a_pdf_without_fields_is_read_by_a_model_only_with_its_quote(tmp_path, monkeypatch):
    from irontax.llm import Assistant

    class Model:
        name, remote = "scripted", False

        def complete_json(self, system, prompt, schema):
            return {"facts": [{"name": "wages", "value": "61,250.00", "quote": "Wages, tips, other comp. 61,250.00"},
                              {"name": "federal_withholding", "value": "9999", "quote": "Federal tax 9,999"}]}

    text = "Form W-2 2025\n1 Wages, tips, other comp. 61,250.00\n2 Federal income tax withheld 5,600.00\n"
    monkeypatch.setattr(documents, "document_text", lambda path: text)
    found = documents.facts_by_model(tmp_path / "scan.pdf", Assistant(Model(), home=tmp_path), load_knowledge())
    assert found["wages"].value == Decimal("61250.00") and found["wages"].source == "assumption"
    assert "confirm" in found["wages"].ref
    assert "federal_withholding" not in found      # its quote is not in the document's text


def test_mcp_extract(tmp_path):
    from irontax.mcp_server import call_tool, handle
    w2 = fill(tmp_path, "fw2.pdf", {"1.": "52000", "2.": "4100"})
    out = call_tool("irontax_extract", {"documents": [{"path": str(w2)}]})
    assert out["facts"]["wages"] == {"value": Decimal("52000"), "source": "document", "ref": "W-2 box 1, fw2.pdf"}
    names = [t["name"] for t in handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]]
    assert "irontax_extract" in names


def test_rest_extract_over_http(tmp_path):
    import base64
    import json
    import threading
    import urllib.request
    from irontax import rest
    w2 = fill(tmp_path, "fw2.pdf", {"1.": "52000", "2.": "4100", "13. Retirement plan": "/1"})
    srv = rest.make_server("127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        body = json.dumps({"documents": [{"name": "Acme W-2.pdf", "owner": "spouse",
                                          "data": base64.b64encode(w2.read_bytes()).decode()}]}).encode()
        assert len(body) > rest.MAX_BODY        # larger than the JSON routes take
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/extract", data=body,
                                     headers={"Content-Type": "application/json"})
        out = json.load(urllib.request.urlopen(req, timeout=120))
    finally:
        srv.shutdown()
        srv.server_close()
    assert out["facts"]["wages"] == {"value": 52000, "source": "document", "ref": "W-2 box 1, Acme W-2.pdf"}
    assert out["facts"]["ira_covered_spouse"]["value"] is True
    assert out["documents"][0]["path"] == "Acme W-2.pdf"      # no server path comes back


def test_1098_1099g_and_1099nec(tmp_path):
    m = fill(tmp_path, "f1098.pdf", {"1.": "8,400.00", "6.": "1,200.00", "5.": "600", "2.": "300,000"}, part=None)
    g = fill(tmp_path, "f1099g.pdf", {"1.": "5,000", "2.": "350", "4.": "500"}, part=None)
    n = fill(tmp_path, "f1099nec.pdf", {"1a.": "12,000", "4.": "240"}, part=None)
    out = documents.facts_from([{"path": m}, {"path": g}, {"path": n}])
    f = {k: v.value for k, v in out["facts"].items()}
    assert f == {"mortgage_interest_form_1098": Decimal("9600.00"), "other_income": 5000, "federal_withholding": 740}
    assert out["facts"]["mortgage_interest_form_1098"].ref == "1098 box 1, f1098.pdf; 1098 box 6, f1098.pdf"
    left = {(x["form"], x["box"]): x["why"] for x in out["not_placed"]}
    assert set(left) == {("1098", "2"), ("1098", "5"), ("1099-G", "2"), ("1099-NEC", "1a")}
    assert "from 2026 only" in left[("1098", "5")] and "Schedule C" in left[("1099-NEC", "1a")]


def test_1099b_sale_becomes_a_form_8949_transaction(tmp_path):
    b = fill(tmp_path, "f1099b.pdf", {"1a.": "100 sh. XYZ Co.", "1b.": "03/15/2024", "1c.": "06/20/2025",
                                      "1d.": "10,000.00", "1e.": "6,000.00", "2.": "/2", "4.": "150",
                                      "12.": "/1"}, part=None)
    w = fill(tmp_path, "f1099b.pdf", {"1a.": "50 sh. ABC", "1b.": "01/10/2025", "1c.": "02/03/2025",
                                      "1d.": "3,000", "1e.": "4,000", "1g.": "500", "2.": "/1"},
             part=None, name="wash.pdf")
    out = documents.facts_from([{"path": b}, {"path": w}])
    assert out["facts"]["federal_withholding"].value == 150 and out["not_placed"] == []
    first, wash = out["transactions"]
    assert first == {"description": "100 sh. XYZ Co.", "date_acquired": "2024-03-15", "date_sold": "2025-06-20",
                     "proceeds": 10000, "cost": 6000, "reported_on": "1099-B", "basis_reported": True,
                     "source": "1099-B boxes 1a-1g, f1099b.pdf", "term": "long"}
    assert wash["adjustment"] == 500 and wash["code"] == "W" and wash["basis_reported"] is False
    # Hand-worked: Form 8949 box D, 10,000 - 6,000 = 4,000 long-term; box B, 3,000 - 4,000 + 500 = -500 short-term.
    from irontax.form8949 import prepare
    p = prepare(out["transactions"], 2025)
    assert {r["box"]: r["gain_or_loss"] for r in p["rows"]} == {"D": 4000, "B": -500}


def test_1099b_sales_not_placed_say_why(tmp_path):
    cases = {"ordinary.pdf": ({"2.": "/3"}, "Ordinary"), "md.pdf": ({"1f.": "40"}, "market discount"),
             "nobasis.pdf": ({"1e.": None}, "no cost or other basis"), "qof.pdf": ({"3.": "/2"}, "8997")}
    base = {"1a.": "10 sh. Q", "1b.": "01/02/2024", "1c.": "05/06/2025", "1d.": "900", "1e.": "800"}
    for name, (extra, why) in cases.items():
        vals = {k: v for k, v in {**base, **extra}.items() if v is not None}
        out = documents.facts_from([{"path": fill(tmp_path, "f1099b.pdf", vals, part=None, name=name)}])
        assert out["transactions"] == [] and why in out["not_placed"][-1]["why"], name
    f = fill(tmp_path, "f1099b.pdf", {"11.": "1,250"}, part=None, name="futures.pdf")
    out = documents.facts_from([{"path": f}])
    assert out["transactions"] == [] and "Form 6781" in out["not_placed"][0]["why"]


def test_w2g_1099misc_and_1098e(tmp_path):
    w = fill(tmp_path, "fw2g.pdf", {"1.": "3,500.00", "4.": "840.00", "7.": "100"}, part=None)
    m = fill(tmp_path, "f1099msc.pdf", {"1.": "12,000", "3.": "600", "4.": "150"}, part=None)
    e = fill(tmp_path, "f1098e.pdf", {"1.": "1,800.00"}, part=None)
    out = documents.facts_from([{"path": w}, {"path": m}, {"path": e}])
    f = {k: v.value for k, v in out["facts"].items()}
    assert f == {"gambling_winnings": Decimal("3500.00"), "federal_withholding": Decimal("990.00")}
    assert out["facts"]["federal_withholding"].ref == "W-2G box 4, fw2g.pdf; 1099-MISC box 4, f1099msc.pdf"
    left = {(x["form"], x["box"]): x["why"] for x in out["not_placed"]}
    assert set(left) == {("W-2G", "7"), ("1099-MISC", "1"), ("1099-MISC", "3"), ("1098-E", "1")}
    assert "student_loan_interest_deduction" in left[("1098-E", "1")] and "Schedule E" in left[("1099-MISC", "1")]
