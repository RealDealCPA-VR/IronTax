import json
import urllib.error

from irontax import newlaw
from irontax.cli import main

INDEX = """<a href="https://www.irs.gov/irb/2026-52_irb">Internal Revenue Bulletin: 2026-52</a>
<a href="https://www.irs.gov/irb/2026-52_irb">Internal Revenue Bulletin: 2026-52</a>
<a href="https://www.irs.gov/irb/2026-51_irb">Internal Revenue Bulletin: 2026-51</a>
<a href="https://www.irs.gov/irb/2026-50_irb">Internal Revenue Bulletin: 2026-50</a>"""

BULLETIN = """<h1>Internal Revenue Bulletin: 2026-52</h1><h2>HIGHLIGHTS OF THIS ISSUE</h2>
<p>These synopses are intended only as aids to the reader in identifying the subject matter covered.</p>
<h3>INCOME TAX</h3><p><a>Rev. Proc. 2026-40</a>, page 1300.</p><p>This revenue procedure provides the amount of the
section 179 deduction limit and the section 168(k) phase-down for property placed in service in 2027.</p>
<h3>EXEMPT ORGANIZATIONS</h3><p>Notice 2026-90, page 1310.</p><p>This notice explains how an organization reports
unrelated business taxable income on Form 990-T.</p>
<h2>The IRS Mission</h2><p>Provide America&#8217;s taxpayers top-quality service.</p>"""

TABLE = """<pre>
26    179                           119-21   70306(a)                 <a href="/statviewer.html">100</a>
26    179          nt               119-21   70306(c)                 <a href="/statviewer.html">101</a>
26    7508A                         119-29   2                        <a href="/statviewer.html">273-275</a>
42    1395                          119-29   3                        <a href="/statviewer.html">276</a>
26    45X                           273-275  1                        <a href="/statviewer.html">9</a>
</pre>"""


def _fake(pages):
    def fetch(url):
        if url not in pages:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        return pages[url]
    return fetch


PAGES = {newlaw.IRB_INDEX: INDEX.encode(), "https://www.irs.gov/irb/2026-52_irb": BULLETIN.encode("cp1252"),
         "https://www.irs.gov/irb/2026-51_irb": b"<p>no highlights</p>",
         newlaw.CLASSIFICATION.format(congress=119, session="1st"): TABLE.encode()}


def test_congress_and_session():
    assert newlaw.congress_session(2025) == (119, "1st") and newlaw.congress_session(2026) == (119, "2nd")


def test_bulletin_highlights_are_split_into_items():
    items = newlaw.highlights(BULLETIN)
    assert [i["id"] for i in items] == ["Rev. Proc. 2026-40", "Notice 2026-90"]
    assert items[0]["sections"] == ["168", "179"] and items[1]["forms"] == ["Form 990-T"]
    assert items[0]["synopsis"].endswith("placed in service in 2027.")        # the next heading is not kept


def test_the_latest_bulletins_newest_first():
    b = newlaw.bulletins(_fake(PAGES), count=2)
    assert [x["bulletin"] for x in b] == ["2026-52", "2026-51"] and b[1]["items"] == []


def test_public_laws_classified_to_title_26():
    laws = newlaw.public_laws(_fake(PAGES), 2025)
    assert [(x["id"], x["sections"], x["notes"]) for x in laws] == [
        ("Pub. L. 119-21", ["179"], ["179"]), ("Pub. L. 119-29", ["7508A"], [])]
    assert laws[0]["url"] == "https://www.govinfo.gov/app/details/PLAW-119publ21"


def test_items_are_mapped_to_rules_and_todo_items(kb):
    todo = "- [ ] 13.99 Something about section 179 limits\n  and more\n- [x] 13.98 section 179 done\n- [ ] 13.97 Form 990-T x"
    rep = newlaw.scan(kb, _fake(PAGES), todo, count=1, year=2025)
    by = {e["id"]: e for e in rep["entries"]}
    assert set(by) == {"Rev. Proc. 2026-40", "Notice 2026-90", "Pub. L. 119-21", "Pub. L. 119-29"} and not rep["errors"]
    assert "fed.ind.form_4562" in by["Rev. Proc. 2026-40"]["rules"] and by["Rev. Proc. 2026-40"]["todo"] == ["13.99"]
    assert "fed.eo.form_990t" in by["Notice 2026-90"]["rules"] and by["Notice 2026-90"]["todo"] == ["13.97"]
    assert all(e["review"] == "open" for e in rep["entries"])


def test_an_unreachable_listing_is_reported_not_raised(kb):
    rep = newlaw.scan(kb, _fake({}), "", count=1, year=2025)
    assert rep["entries"] == [] and len(rep["errors"]) == 2


def test_cli(kb, monkeypatch, tmp_path, capsys):
    from irontax import watch
    monkeypatch.setattr(watch, "fetch_url", _fake(PAGES))
    assert main(["newlaw", "--bulletins", "1", "--year", "2025", "--report", str(tmp_path)]) == 2
    out = capsys.readouterr()
    assert "Rev. Proc. 2026-40 (2026-52)" in out.out and "Pub. L. 119-21" in out.out
    (j,) = tmp_path.glob("new-law-*.json")
    assert len(json.loads(j.read_text(encoding="utf-8"))["entries"]) == 4
    assert "## Rev. Proc. 2026-40" in next(tmp_path.glob("new-law-*.md")).read_text(encoding="utf-8")
