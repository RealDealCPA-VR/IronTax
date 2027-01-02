"""Facts from tax documents: Forms W-2, W-2G, 1099-INT, 1099-DIV, 1099-R, 1099-G, 1099-NEC, 1099-MISC, 1098 and
1098-E (TODO 7.6), and
the sale on a Form 1099-B as a Form 8949 transaction.

A fillable IRS PDF (the form the IRS publishes, filled in by a payroll system, a payer or by hand) is read without any
guessing: each field's box comes from the form's own caption (the ``<speak>`` text of its XFA template, such as "1.
Wages, tips, other compensation."), and its amount from the field's value. Every fact names its document and box
(source "document"). Boxes with an amount that IronTax does not place are listed, never dropped. The PDF reading needs
the optional ``pypdf`` package; the rest of IronTax does not.

A document without fillable fields (a scan, a printed or flattened PDF) has no captions to read. With a model
(``model=``) its text is given to ``Assistant.extract_facts``, which keeps a value only when its quote is in the text;
those facts are proposals (source "assumption") to confirm against the document. Images are not read (there is no OCR here).
"""
from __future__ import annotations

import html
import re
import shutil
import subprocess
import zlib
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from .engine import Fact
from .money import D

TODO = "TODO 7.6"
MAX_XFA_BYTES = 20 * 1024 * 1024  # 20 MB cap on decompressed XFA template data

# Each form: a caption that identifies it, and box -> fact. A box placed in a fact is added across documents.
FORMS = {
    "W-2": {"marker": "Wages, tips, other compensation", "boxes": {
        "1": "wages", "2": "federal_withholding", "3": "ss_wages", "4": "ss_tax_withheld", "5": "medicare_wages",
        "6": "medicare_tax_withheld", "7": "ss_wages", "10": "dependent_care_benefits"}},
    "1099-INT": {"marker": "Interest income", "boxes": {
        "1": "taxable_interest", "3": "taxable_interest", "4": "federal_withholding", "8": "tax_exempt_interest"}},
    "1099-DIV": {"marker": "Total ordinary dividends", "boxes": {
        "1a": "ordinary_dividends", "1b": "qualified_dividends", "2a": "capital_gain_distributions",
        "2b": "unrecaptured_1250_reported", "2d": "collectibles_gain_reported", "4": "federal_withholding",
        "5": "qualified_reit_ptp_income", "12": "tax_exempt_interest"}},
    "1099-R": {"marker": "Gross distribution", "boxes": {"4": "federal_withholding"}},
    # Unemployment compensation is Schedule 1 additional income, which other_income holds.
    "1099-G": {"marker": "Unemployment compensation", "boxes": {"1": "other_income", "4": "federal_withholding"}},
    "1099-NEC": {"marker": "Nonemployee compensation", "boxes": {"4": "federal_withholding"}},
    # Schedule A line 8a: "home mortgage interest and points reported on Form 1098" (boxes 1 and 6).
    # One sale per form: boxes 1a-1g and 2, 3, 5 and 12 become a transaction for Form 8949 (see _sale).
    "1099-B": {"marker": "Cost or other basis", "boxes": {"4": "federal_withholding"}},
    "1098": {"marker": "Mortgage interest received from payer", "boxes": {
        "1": "mortgage_interest_form_1098", "6": "mortgage_interest_form_1098"}},
    # Form W-2G: box 1 reportable winnings (Schedule 1 line 8b), box 4 federal income tax withheld.
    "W-2G": {"marker": "Reportable winnings", "boxes": {"1": "gambling_winnings", "4": "federal_withholding"}},
    "1099-MISC": {"marker": "Fishing boat proceeds", "boxes": {"4": "federal_withholding"}},
    "1098-E": {"marker": "Student loan interest received by lender", "boxes": {}},
}
# A spouse's own amounts go to the spouse's fact where the engine keeps one.
SPOUSE = {"ss_wages": "spouse_ss_wages"}
# W-2 box 12 codes placed (Instructions for Forms W-2 and W-3, box 12 codes): Q nontaxable combat pay, T adoption
# benefits. Others are listed as not placed.
BOX12 = {"Q": "nontaxable_combat_pay", "T": "adoption_employer_benefits"}
# Why a box with an amount is left for the preparer.
WHY = {("1099-R", "2a"): "the taxable amount (Form 1040 line 4b or 5b) is box 2a less rollovers and qualified "
                         "charitable distributions: state ira_taxable_amount or pensions_taxable_amount",
       ("W-2", "12"): "box 12 codes other than Q and T are not placed",
       ("1099-G", "2"): "a state or local refund is income only as far as the tax deducted earlier gave a benefit: "
                        "state the Schedule 1 line 1 amount",
       ("1099-NEC", "1"): "nonemployee compensation is Schedule C income (with its expenses and self-employment tax) "
                          "or other income: state schedule_c_net_profit or other_income",
       ("1099-NEC", "1a"): "nonemployee compensation is Schedule C income (with its expenses and self-employment tax) "
                           "or other income: state schedule_c_net_profit or other_income",
       ("1098", "4"): "a refund of mortgage interest deducted in an earlier year is income for that part: state it",
       ("1098", "5"): "mortgage insurance premiums are deductible from 2026 only: state mortgage_insurance_premiums "
                      "for a 2026 return",
       ("1098", "2"): "the outstanding principal is for the Pub. 936 limits, which IronTax flags",
       ("W-2G", "7"): "winnings from identical wagers: add any that box 1 does not include to gambling_winnings",
       ("1099-MISC", "1"): "rents go on Schedule E (or Schedule C) with their expenses: state the net amount",
       ("1099-MISC", "2"): "royalties go on Schedule E (or Schedule C) with their expenses: state the net amount",
       ("1099-MISC", "3"): "other income is Schedule 1 other income or, from a trade or business, Schedule C income: "
                           "state other_income or schedule_c_net_profit",
       ("1098-E", "1"): "interest the lender received; only interest you paid on a qualified student loan counts "
                        "(the Schedule 1 line 21 instructions): state student_loan_interest_paid",
       ("1099-B", "13"): "bartering income is Schedule C or other income: state it",
       ("1099-B", "1256"): "regulated futures, foreign currency contracts and section 1256 options (boxes 8-11) go "
                           "on Form 6781, which this reading does not prepare: state them",
       ("1099-B", "1f"): "accrued market discount is interest income and a code D adjustment: state the sale "
                         "and the interest",
       ("1099-B", "ordinary"): "box 2 'Ordinary': the gain or loss is ordinary, not a Form 8949 sale: state it",
       ("1099-B", "QOF"): "box 3 'QOF': a qualified opportunity fund investment also needs Form 8997: state the sale",
       ("1099-B", "7"): "box 7: the loss is not allowed on the amount in box 1d: state the sale as allowed",
       ("1099-B", "1e"): "no cost or other basis in box 1e: state the sale with its basis",
       ("1099-B", "dates"): "box 1b or 1c is not a date (MM/DD/YYYY) and box 2 does not say the term: state the sale"}
SALE_BOXES = {"1d", "1e", "1f", "1g", "8", "9", "10", "11"}


class DocumentError(ValueError):
    pass


def _pypdf():
    try:
        import pypdf  # optional dependency
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise DocumentError("reading a PDF needs the optional pypdf package: pip install pypdf") from e
    return pypdf


def _amount(raw: str, where: str) -> Decimal:
    text = raw.replace("$", "").replace(",", "").strip()
    negative = text.startswith("(") and text.endswith(")")
    try:
        value = D(text.strip("()"))
    except ValueError as e:
        raise DocumentError(f"{where}: {raw!r} is not an amount") from e
    return -value if negative else value


def _read_xfa_stream(obj, budget: list[int]) -> str:
    try:
        raw = obj.get_data()
    except (MemoryError, OverflowError, zlib.error, ValueError, TypeError) as e:
        raise DocumentError(f"cannot read XFA stream ({e})") from e
    if len(raw) > budget[0]:
        raise DocumentError(f"PDF XFA template exceeds {MAX_XFA_BYTES} byte safety limit")
    budget[0] -= len(raw)
    return raw.decode("utf-8", "replace")


def captions(reader) -> dict[str, str]:
    """Field name -> caption, from the XFA template the IRS form carries."""
    root = reader.trailer.get("/Root")
    form = root.get("/AcroForm") if root is not None else None
    xfa = form.get_object().get("/XFA") if form is not None else None
    if xfa is None:
        return {}
    xfa = xfa.get_object()
    budget = [MAX_XFA_BYTES]
    if hasattr(xfa, "get_data"):
        template = _read_xfa_stream(xfa, budget)
    elif isinstance(xfa, list):
        parts: dict[str, str] = {}
        for i in range(0, len(xfa) - 1, 2):
            key = str(xfa[i])
            if key == "template":
                parts[key] = _read_xfa_stream(xfa[i + 1].get_object(), budget)
        template = parts.get("template", "")
    else:
        return {}
    out = {}
    for m in re.finditer(r'<field\b[^>]*\bname="([^"]+)"', template):
        end = template.find("</field>", m.end())
        speak = re.search(r"<speak[^>]*>([^<]*)<", template[m.end(): end if end > 0 else m.end() + 2000])
        if speak and m.group(1) not in out:
            out[m.group(1)] = " ".join(html.unescape(speak.group(1)).split())
    return out


def _box(caption: str) -> tuple[str, str] | None:
    """'12a. Amount.' -> ('12a', 'Amount.'); '15. 1. State.' -> ('15', '1. State.'). None for a caption with no box."""
    m = re.match(r"(\d{1,2}[a-g]?)\.\s*(.*)$", caption)
    return (m.group(1), m.group(2)) if m else None


def read_fields(path: str | Path) -> dict[str, Any]:
    """The boxes of one fillable IRS form: {"form", "boxes": {box: value}, "box12": [(code, amount)], "checks": [...]}.
    Copies filled with different amounts are refused; one filled copy (or several that agree) is the document."""
    pypdf = _pypdf()
    try:
        reader = pypdf.PdfReader(str(path))
        caps = captions(reader)
        fields = reader.get_fields() or {}
    except DocumentError:
        raise
    except (pypdf.errors.PyPdfError, KeyError, TypeError, ValueError, OSError) as e:
        raise DocumentError(f"{Path(path).name}: not a readable PDF ({e})") from e
    if not caps or not fields:
        raise DocumentError(f"{path}: not a fillable IRS form (no form fields or captions); give a model to read its "
                            "text, or state the amounts")
    form = next((f for f, spec in FORMS.items() if any(spec["marker"] in c for c in caps.values())), None)
    if form is None:
        raise DocumentError(f"{path}: not a Form W-2, W-2G, 1098, 1098-E, 1099-B, 1099-DIV, 1099-G, 1099-INT, "
                            f"1099-MISC, 1099-NEC or 1099-R ({TODO})")
    copies: dict[str, dict] = {}
    for full, field in fields.items():
        short = full.rsplit(".", 1)[-1].split("[")[0]
        caption = caps.get(short)
        value = field.get("/V")
        if caption is None or value in (None, "", "/Off"):
            continue
        copy = _copy_key(full)
        copies.setdefault(copy, {})[short] = (caption, str(value))
    filled = {k: v for k, v in copies.items() if any(_box(c) for c, _ in v.values())}
    if not filled:
        raise DocumentError(f"{path}: the {form} has no amounts filled in")
    results = [_copy(form, v, f"{path}") for v in filled.values()]
    first = results[0]
    for other in results[1:]:
        if other != first:
            raise DocumentError(f"{path}: the copies of the {form} (or two forms on one sheet) show different "
                                "amounts; give one form per document")
    return {"form": form, **first}


def _copy_key(full: str) -> str:
    """The copy a field belongs to: "CopyB", or "CopyB_Top" / "CopyB_Bottom" where a sheet holds two forms (W-2)."""
    segs = full.split(".")
    i = next((n for n, x in enumerate(segs) if x.startswith("Copy")), len(segs) - 1)
    if i + 1 < len(segs) - 1 and re.match(r"Copy\w*_(Top|Bottom)\[", segs[i + 1]):
        i += 1
    return ".".join(segs[:i + 1])


def _copy(form: str, fields: dict, where: str) -> dict:
    boxes: dict[str, Decimal] = {}
    box12: dict[str, list] = {}
    checks: list[str] = []
    malformed: list[tuple[str, str]] = []
    text: dict[str, str] = {}      # Form 1099-B: boxes 1a-1c
    states: dict[str, str] = {}    # Form 1099-B: which choice of a checkbox group (box 2: /1 short, /2 long, /3 ordinary)
    for short, (caption, value) in sorted(fields.items()):
        parsed = _box(caption)
        if parsed is None:
            continue
        box, rest = parsed
        if value.startswith("/"):   # a checkbox: on
            checks.append(f"{box}. {rest}".strip())
            if form == "1099-B":
                states[box] = value
            continue
        if form == "1099-B" and box in ("1a", "1b", "1c"):
            text[box] = value.strip()
            continue
        if form == "W-2" and box.startswith("12"):
            slot = box12.setdefault(box, [None, None])
            if rest.endswith("Code.") or "Code." in rest:
                slot[0] = value.strip().upper()
            else:
                try:
                    slot[1] = _amount(value, f"{where} box {box}")
                except DocumentError:
                    malformed.append((box, value))
            continue
        if not re.search(r"\$\.?$|Amount|wages|withheld|compensation|benefits|tips|plans|income|interest|"
                         r"dividends|distribution|gain|penalty|expenses|paid|premium|discount|Allocated",
                         rest, re.I):
            continue   # names, numbers, codes and states are not amounts
        key = box if not re.match(r"\d\.", rest) else f"{box}.{rest.split('.', 1)[0]}"   # 16. 1. -> 16.1
        try:
            boxes[key] = boxes.get(key, Decimal(0)) + _amount(value, f"{where} box {box}")
        except DocumentError:
            malformed.append((key, value))
    out = {"boxes": boxes,
           "box12": sorted(((c, a) for c, a in box12.values() if c or a),
                           key=lambda x: (x[0] or "", "" if x[1] is None else str(x[1]))),
           "checks": sorted(checks),
           "malformed": malformed}
    return {**out, "text": text, "states": states} if form == "1099-B" else out


def _iso(raw: str) -> str | None:
    """MM/DD/YYYY (as payers print it) or YYYY-MM-DD -> YYYY-MM-DD; VARIOUS and INHERITED as they are."""
    raw = raw.strip().upper()
    if raw in ("VARIOUS", "INHERITED"):
        return raw
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", raw)
    if m:
        raw = f"{m[3]}-{int(m[1]):02d}-{int(m[2]):02d}"
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        return None


def _sale(r: dict, name: str) -> tuple[dict | None, list[dict]]:
    """The sale on one Form 1099-B as a Form 8949 transaction (form8949.py), or why it is not placed."""
    b, text, st = r["boxes"], r["text"], r["states"]
    left = [{"document": name, "form": "1099-B", "box": box, "amount": str(b[box]), "why": WHY[("1099-B", "1256")]}
            for box in ("8", "9", "10", "11") if b.get(box)]
    term = {"/1": "short", "/2": "long"}.get(st.get("2", ""))
    why = (WHY[("1099-B", "ordinary")] if st.get("2") == "/3" else
           WHY[("1099-B", "QOF")] if st.get("3") == "/2" else
           WHY[("1099-B", "7")] if "7" in st else
           WHY[("1099-B", "1f")] if b.get("1f") else None)
    if why is None and ("1d" in b or "1c" in text):
        if "1e" not in b:
            why = WHY[("1099-B", "1e")]
        else:
            sold, acquired = _iso(text.get("1c", "")), _iso(text.get("1b", "")) if text.get("1b") else None
            if acquired is None and term:
                acquired = "VARIOUS"
            if sold is None or sold in ("VARIOUS", "INHERITED") or acquired is None or "1d" not in b:
                why = WHY[("1099-B", "dates")]
    if why:
        return None, left + [{"document": name, "form": "1099-B", "box": "1a-1g", "amount": str(b.get("1d", "")),
                              "why": why}]
    if "1d" not in b:
        return None, left
    sale = {"description": text.get("1a") or f"sale reported on {name}", "date_acquired": acquired,
            "date_sold": sold, "proceeds": b["1d"], "cost": b["1e"], "reported_on": "1099-B",
            "basis_reported": "12" in st, "source": f"1099-B boxes 1a-1g, {name}"}
    if b.get("1g"):
        sale.update(adjustment=b["1g"], code="W")
    if term:
        sale["term"] = term
    if st.get("3") == "/1":
        sale["collectible"] = True
    return sale, left


def facts_from(documents: list[dict]) -> dict[str, Any]:
    """[{"path", "owner": "taxpayer"|"spouse", "ira": bool (1099-R only)}] -> {"facts": {name: Fact}, "documents",
    "not_placed"}. Amounts for the same fact are added; the ref lists each document and box."""
    totals: dict[str, Decimal] = {}
    refs: dict[str, list[str]] = {}
    flags: dict[str, bool] = {}
    read, not_placed, sales = [], [], []

    def put(fact: str, amount: Decimal, ref: str):
        totals[fact] = totals.get(fact, Decimal(0)) + amount
        refs.setdefault(fact, []).append(ref)

    for doc in documents:
        path, owner = str(doc["path"]), doc.get("owner", "taxpayer")
        if owner not in ("taxpayer", "spouse"):
            raise DocumentError(f"{path}: owner is 'taxpayer' or 'spouse'")
        r = read_fields(path)
        form, name = r["form"], Path(path).name
        read.append({"path": path, "form": form, "owner": owner, "boxes": {k: str(v) for k, v in r["boxes"].items()},
                     "box12": [[c, str(a)] for c, a in r["box12"]], "checks": r["checks"]})
        mapping = dict(FORMS[form]["boxes"])
        if form == "1099-B":
            sale, left = _sale(r, name)
            not_placed += left
            if sale:
                sales.append(sale)
        if form == "1099-R":
            if "ira" not in doc:
                raise DocumentError(f"{path}: say whether the Form 1099-R is from an IRA (box 7 'IRA/SEP/SIMPLE' "
                                    "checked): ira true or false")
            mapping["1"] = "ira_distributions" if doc["ira"] else "pensions_annuities"
        for box, amount in r["boxes"].items():
            fact = mapping.get(box)
            if form == "1099-B" and box in SALE_BOXES:
                continue
            if fact is None:
                if amount:
                    not_placed.append({"document": name, "form": form, "box": box, "amount": str(amount),
                                       "why": WHY.get((form, box), "not a fact IronTax takes from this form")})
                continue
            fact = SPOUSE.get(fact, fact) if owner == "spouse" else fact
            put(fact, amount, f"{form} box {box}, {name}")
        for code, amount in r["box12"]:
            fact = BOX12.get(code or "")
            if fact is None or amount is None:
                not_placed.append({"document": name, "form": form, "box": f"12 code {code}",
                                   "amount": str(amount), "why": WHY[("W-2", "12")]})
                continue
            put(fact, amount, f"W-2 box 12 code {code}, {name}")
        for box, raw_val in r.get("malformed", []):
            not_placed.append({"document": name, "form": form, "box": box, "amount": str(raw_val),
                               "why": f"malformed amount {raw_val!r} could not be parsed; verify against the document "
                                      "and state manually"})
        if form == "W-2" and any(c.startswith("13. Retirement plan") for c in r["checks"]):
            flags["ira_covered_spouse" if owner == "spouse" else "ira_covered_you"] = True
            refs.setdefault("ira_covered_spouse" if owner == "spouse" else "ira_covered_you", []).append(
                f"W-2 box 13 'Retirement plan', {name}")
    facts = {k: Fact(v, "document", "; ".join(refs[k])) for k, v in totals.items()}
    facts.update({k: Fact(v, "document", "; ".join(refs[k])) for k, v in flags.items()})
    return {"facts": facts, "documents": read, "not_placed": not_placed, "transactions": sales}


def document_text(path: str | Path) -> str:
    """The text layer of a PDF (pdftotext if installed, else pypdf). Images have none: refused."""
    path = Path(path)
    if path.suffix.lower() != ".pdf":
        raise DocumentError(f"{path}: only PDFs are read (an image needs OCR, which IronTax does not do)")
    if shutil.which("pdftotext"):
        try:
            out = subprocess.run(["pdftotext", "-layout", "--", str(path), "-"], capture_output=True, timeout=120)
        except subprocess.TimeoutExpired as e:
            raise DocumentError(f"{path.name}: timed out extracting PDF text") from e
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.decode("utf-8", "replace")
    pypdf = _pypdf()
    try:
        reader = pypdf.PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except (pypdf.errors.PyPdfError, OSError) as e:
        raise DocumentError(f"{path.name}: not a readable PDF ({e})") from e


def facts_by_model(path: str | Path, assistant, kb) -> dict[str, Fact]:
    """A document without fields: its text read by the model, each value kept only with its quote in the text."""
    text = document_text(path)
    if not text.strip():
        raise DocumentError(f"{path}: the PDF has no text layer (a scan); IronTax does not do OCR")
    wanted = {f for spec in FORMS.values() for f in spec["boxes"].values()} | set(BOX12.values()) | {
        "ira_distributions", "pensions_annuities", "spouse_ss_wages"}
    inputs = {n: spec for n, spec in kb.registry.inputs.items() if n in wanted}
    found = assistant.extract_facts(text, inputs)
    # As for a case's text: a model's reading is a proposal to confirm, not the document itself.
    return {k: Fact(v, "assumption", f"proposed by a language model from {Path(path).name}; confirm against it")
            for k, v in found.items()}
