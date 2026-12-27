from irontax.engine import Evaluation, Fact
from irontax.planner import plan

IRA = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "ira_covered_you": False,
                                   "ira_age_50_you": False},
       "calendar": {"return_due_date": "2026-04-15", "return_due_date_with_extension": "2026-10-15"}}
SEP = {"tax_year": 2025, "facts": {"filing_status": "single", "schedule_c_net_profit": 100000},
       "calendar": IRA["calendar"]}


def _row(res, action):
    return next(c for c in res.ranked if [a["id"] for a in c["actions"]] == [action])


def _value(kb, year, facts, name):
    return Evaluation(kb.registry, year, {k: Fact.of(v) for k, v in facts.items()}).run([name], guards=False).values[name]


def test_traditional_ira_contribution_is_proposed(kb):
    res = plan(IRA, kb, max_actions=1)
    row = _row(res, "contribute-traditional-ira")
    (act,) = row["actions"]
    room = min(_value(kb, 2025, IRA["facts"], "ira_line7a"), _value(kb, 2025, IRA["facts"], "ira_line10"))
    assert act["sets"] == {"ira_contributions_you": room} and room > 0
    assert row["change"] < 0 and act["due"] == "2026-04-15" and act["authority"] == ["irc-219-f-3"]
    assert res.ranked[0] is row                     # the only action that lowers the tax here


def test_ira_coverage_is_asked_for_not_assumed(kb):
    facts = {k: v for k, v in IRA["facts"].items() if k != "ira_covered_you"}
    res = plan({**IRA, "facts": facts}, kb, max_actions=1)
    reasons = {tuple(r["actions"]): r["reason"] for r in res.rejected}
    assert "ira_covered_you" in reasons[("contribute-traditional-ira",)]
    assert not [c for c in res.ranked if c["actions"]]


def test_a_contribution_already_at_the_limit_is_not_proposed(kb):
    room = min(_value(kb, 2025, IRA["facts"], "ira_line7a"), _value(kb, 2025, IRA["facts"], "ira_line10"))
    res = plan({**IRA, "facts": {**IRA["facts"], "ira_contributions_you": room}}, kb, max_actions=1)
    assert not [c for c in res.ranked if c["actions"]]
    assert not [r for r in res.rejected if r["actions"] == ["contribute-traditional-ira"]]


def test_sep_contribution_is_the_worksheet_maximum(kb):
    res = plan(SEP, kb, max_actions=1)
    row = _row(res, "contribute-sep-ira")
    (act,) = row["actions"]
    step21 = _value(kb, 2025, {**SEP["facts"], "se_plan_type": "sep", "se_plan_rate": 0.25,
                               "se_plan_employer_contributions": 0}, "sep_step21")
    assert act["sets"] == {"se_plan_type": "sep", "se_plan_rate": 0.25, "se_plan_employer_contributions": step21}
    assert step21 > 0 and row["change"] < 0 and act["due"] == "2026-10-15"


def test_a_passed_deadline_rejects_the_action(kb):
    res = plan({**IRA, "as_of": "2026-05-01"}, kb, max_actions=1)
    reasons = {tuple(r["actions"]): r["reason"] for r in res.rejected}
    assert "deadline passed: due 2026-04-15" in reasons[("contribute-traditional-ira",)]
