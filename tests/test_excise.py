"""Excise taxes (TODO 13.14): Form 2290 by vehicle and Form 720's common abstracts."""
import re
from decimal import Decimal
from pathlib import Path

import pytest

from irontax.expr import ExprError
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

ROOT = Path(__file__).resolve().parents[1]
KB = load_knowledge()


def hvut(vehicles, year=2025, **facts):
    return resolve({"tax_year": year, "return": "2290", "facts": facts, "vehicles": vehicles}, KB)


def excise(year=2026, **facts):
    return resolve({"tax_year": year, "return": "720", "facts": facts}, KB)


def value(wp, name):
    return Decimal(str(wp.calculation["values"][name]))


def taxes(wp):
    return {r["vin"]: (r["category"], r["tax"]) for r in wp.form_2290}


def test_annual_tax_by_weight_category():
    wp = hvut([{"vin": "A", "weight": 55000}, {"vin": "B", "weight": 55001}, {"vin": "U", "weight": 75000},
               {"vin": "V", "weight": 80000}])
    assert taxes(wp) == {"A": ("A", 100), "B": ("B", 122), "U": ("U", 540), "V": ("V", 550)}
    assert value(wp, "hvut_line6") == 100 + 122 + 540 + 550


def test_partial_period_table_i_and_logging_in_july():
    wp = hvut([{"vin": "I", "weight": 62500, "first_used": "October"}, {"vin": "J", "weight": 55000, "first_used": "June"},
               {"vin": "L", "weight": 70000, "logging": True}])
    assert taxes(wp) == {"I": ("I", Decimal("207.00")), "J": ("A", Decimal("8.33")), "L": ("P", Decimal("322.50"))}


def test_suspended_vehicle_pays_nothing():
    wp = hvut([{"vin": "S", "weight": 66000, "suspended": True, "expected_miles": 4000},
               {"vin": "G", "weight": 66000, "suspended": True, "agricultural": True, "expected_miles": 7000}])
    assert value(wp, "hvut_line4") == 0


def test_lines_3_and_5():
    wp = hvut([{"vin": "V", "weight": 80000}], hvut_line3=44, hvut_line5=600)
    assert (value(wp, "hvut_line4"), value(wp, "hvut_line6")) == (594, 0)


@pytest.mark.parametrize("bad, msg", [
    ({"vin": "X", "weight": 80000, "private_used": True}, "month after the sale"),
    ({"vin": "X", "weight": 66000, "suspended": True, "expected_miles": 6000}, "mileage use limit"),
    ({"vin": "X", "weight": 66000, "suspended": True}, "expected_miles"),
    ({"vin": "X", "weight": 50000}, "under 55,000"),
    ({"vin": "X"}, "taxable gross weight"),
    ({"weight": 60000}, "vin"),
    ({"vin": "X", "weight": 60000, "first_used": "Smarch"}, "expected one of"),
    ({"vin": "X", "weight": 60000, "owner": "me"}, "unknown keys"),
])
def test_bad_vehicles_are_refused(bad, msg):
    with pytest.raises((ValueError, ExprError), match=msg):
        hvut([bad])


def test_vehicles_only_on_form_2290():
    with pytest.raises(ValueError, match="2290"):
        resolve({"tax_year": 2025, "facts": {}, "vehicles": [{"vin": "V", "weight": 80000}]}, KB)


@pytest.mark.parametrize("year", ["2024", "2025", "2026"])
def test_table_i_is_the_annual_tax_prorated_by_month(year):
    """A cross-check, not the computation: each Table I amount is the annual tax x months left / 12, to the cent."""
    import json
    rules = json.loads((ROOT / "src/irontax/knowledge/rules/federal/excise/form_2290.json").read_text(encoding="utf-8"))
    params = next(r for r in rules if r["id"] == "fed.hvut.vehicle")["params"]
    annual, table = params["annual_tax"]["by_year"][year], params["partial_period_tax"]["by_year"][year]
    assert len(table) == 22
    for cat, months in table.items():
        for k, tax in enumerate(months.values()):
            expected = (Decimal(str(annual[cat]["regular"])) * (11 - k) / 12).quantize(Decimal("0.01"))
            assert Decimal(str(tax)) == expected, (cat, k)


def test_form_720_common_abstracts_and_part_iii():
    wp = excise(ex_gasoline_gallons=100000, ex_diesel_gallons=50000, ex_retail_truck_sales=150000, ex_ship_passengers=400,
                ex_indoor_tanning_paid=12000, ex_pcori_lives_earlier=100, ex_pcori_lives_later=250, ex_deposits=40000)
    assert value(wp, "ex_line1") == 18400 + 12200 + 18000 + 1200
    assert value(wp, "ex_line2") == 1200 + 347 + 960
    assert (value(wp, "ex_line3"), value(wp, "ex_line10"), value(wp, "ex_line11a")) == (52307, 12307, 0)


def test_form_720_overpayment_and_other_abstracts():
    wp = excise(year=2024, ex_communications_paid=10000, ex_sport_fishing_sales=5000, ex_electric_outboard_sales=2000,
                ex_tackle_box_sales=1000, ex_other_part1=75, ex_other_part2=25, ex_claims=100, ex_deposits=1000,
                ex_prior_overpayment=200)
    assert value(wp, "ex_line3") == 300 + 75 + 500 + 60 + 30 + 25
    assert value(wp, "ex_line11a") == 100 + 1000 + 200 - 990


@pytest.mark.parametrize("year, earlier, later", [(2024, "3.00", "3.22"), (2025, "3.22", "3.47"), (2026, "3.47", "3.84")])
def test_pcor_fee_rates_by_year(year, earlier, later):
    wp = excise(year=year, ex_pcori_lives_earlier=1, ex_pcori_lives_later=1)
    assert value(wp, "ex_line2") == Decimal(earlier) + Decimal(later)


def test_examples_resolve():
    import json
    for name in ("excise-2290.json", "excise-720.json"):
        wp = resolve(json.loads((ROOT / "examples" / name).read_text()), KB)
        assert not wp.calculation["abstained"] and not wp.missing_facts


def test_logging_vehicle_partial_period_table_ii():
    # Table II, September row, category P: $268.74 (not 10/12 of the $322.50 annual tax).
    wp = hvut([{"vin": "L", "weight": 70000, "logging": True, "first_used": "September"},
               {"vin": "M", "weight": 55000, "logging": True, "first_used": "June"}])
    assert taxes(wp) == {"L": ("P", Decimal("268.74")), "M": ("A", Decimal("6.24"))}


def test_used_vehicle_bought_from_a_private_seller():
    # Instructions, Used vehicles example: bought September 9, 2025; 9/12 of $550 = $412.50 from October.
    wp = hvut([{"vin": "J", "weight": 80000, "private_used": True, "first_used": "October"}])
    assert taxes(wp) == {"J": ("V", Decimal("412.50"))}


def test_line_3_weight_increase():
    # Line 3 worksheet: 60,000 lb (F) to 70,000 lb (P) in November: Table I P 286.67 - F 140.00 = 146.67.
    wp = resolve({"tax_year": 2025, "return": "2290", "weight_increases": [
        {"vin": "W", "month": "November", "from_weight": 60000, "to_weight": 70000}]}, KB)
    assert (value(wp, "hvut_line4"), value(wp, "hvut_line6")) == (Decimal("146.67"), Decimal("146.67"))
    with pytest.raises(ValueError, match="heavier"):
        resolve({"tax_year": 2025, "return": "2290", "weight_increases": [
            {"vin": "W", "month": "November", "from_weight": 70000, "to_weight": 60000}]}, KB)


@pytest.mark.parametrize("year, tax", [(2024, "28.00"), (2025, "28.40"), (2026, "28.60")])
def test_air_transportation_of_persons(year, tax):
    # Instructions for Form 720, Percentage tax example: $240 fare, two domestic segments.
    wp = excise(year=year, ex_air_persons_paid=240, ex_air_domestic_segments=2)
    assert value(wp, "ex_line1") == Decimal(tax)


def test_air_property_international_and_fishing_rods():
    wp = excise(year=2025, ex_air_property_paid=1000, ex_air_international=10, ex_air_alaska_hawaii=4,
                ex_fishing_rod_sales=800, ex_fishing_rod_capped=3)
    assert value(wp, "ex_line1") == Decimal("62.50") + Decimal("229.00") + Decimal("45.60")
    assert value(wp, "ex_line2") == 80 + 30


def test_other_part_i_and_ii_abstracts():
    wp = excise(year=2025, ex_obligations_amount=100000, ex_foreign_casualty_premiums=1000, ex_foreign_life_premiums=2000,
                ex_foreign_reinsurance_premiums=3000, ex_coal_underground_tons=100, ex_coal_underground_sales=1000,
                ex_coal_surface_tons=200, ex_coal_surface_sales=500, ex_tire_108_pounds=1500, ex_tire_109_pounds=1000,
                ex_tire_113_pounds=0, ex_vaccine_doses=10)
    # 1,000 + (40 + 20 + 30) + (110 + 44 + 110 + 22) + (14.18 + 4.73) + 7.50
    assert value(wp, "ex_line1") == Decimal("1000") + 90 + 286 + Decimal("18.91") + Decimal("7.50")
    wp = excise(year=2026, ex_bow_sales=1000, ex_arrow_shafts=100, ex_inland_gallons=1000, ex_inland_lust_gallons=1000,
                ex_remittance_transfers=5000)
    assert value(wp, "ex_line2") == 110 + 65 + 290 + 1
    assert value(wp, "ex_line1") == 50


@pytest.mark.parametrize("year, tax", [(2024, "62.00"), (2025, "63.00"), (2026, "65.00")])
def test_arrow_shaft_rate_by_year(year, tax):
    assert value(excise(year=year, ex_arrow_shafts=100), "ex_line2") == Decimal(tax)


def test_remittance_transfers_before_2026_and_odd_tire_pounds_are_refused():
    assert "ex_line1" not in excise(year=2025, ex_remittance_transfers=100).calculation["values"]
    assert "ex_line1" not in excise(year=2025, ex_tire_108_pounds=1505).calculation["values"]


def test_fuel_lines_printed_with_a_rate():
    wp = excise(year=2026, ex_fuel_35=1000, ex_fuel_69=1000, ex_fuel_77=1000, ex_fuel_111=1000, ex_fuel_105=1000,
                ex_fuel_13=100, ex_fuel_14=100, ex_fuel_112=100, ex_fuel_120=100, ex_fuel_124=100, ex_fuel_104=100)
    assert value(wp, "ex_line1") == Decimal("244") + 219 + 44 + 1 + 1 + Decimal("14.10") + Decimal("19.40") + Decimal("18.30") \
        + Decimal("18.30") + Decimal("24.30") + Decimal("19.80")


def test_line_5_credits():
    # Sold in October after first use in July: 4 months of use, Table I column (4) for category V is $183.33.
    wp = resolve({"tax_year": 2025, "return": "2290", "vehicles": [{"vin": "N", "weight": 80000}, {"vin": "O", "weight": 80000}], "credits": [
        {"vin": "S", "reason": "sold", "tax_paid": 550, "weight": 80000, "month": "October"},
        {"vin": "L", "reason": "low_mileage", "tax_paid": 100, "weight": 55000, "miles": 4000},
        {"vin": "G", "reason": "stolen", "tax_paid": 322.5, "weight": 70000, "logging": True, "first_used": "August", "month": "August"}]}, KB)
    # 366.67 + 100 + (322.50 - Table II (1) for P, $26.87)
    assert value(wp, "hvut_line6") == 1100 - Decimal("366.67") - 100 - (Decimal("322.50") - Decimal("26.87"))


def test_line_5_over_line_4_and_bad_credits():
    wp = resolve({"tax_year": 2025, "return": "2290", "credits": [
        {"vin": "L", "reason": "low_mileage", "tax_paid": 550, "weight": 80000, "miles": 7000, "agricultural": True}]}, KB)
    assert (value(wp, "hvut_line6"), value(wp, "hvut_line5_excess")) == (0, 550)
    for bad, msg in (({"vin": "X", "reason": "sold", "tax_paid": 550, "weight": 80000, "month": "June"}, "before June 1"),
                     ({"vin": "X", "reason": "sold", "tax_paid": 550, "weight": 80000, "first_used": "May", "month": "April"}, "comes before"),
                     ({"vin": "X", "reason": "lost", "tax_paid": 1, "weight": 60000}, "reason is"),
                     ({"vin": "X", "reason": "low_mileage", "tax_paid": 550, "weight": 80000, "miles": 6000}, "mileage use limit")):
        with pytest.raises(ValueError, match=msg):
            resolve({"tax_year": 2025, "return": "2290", "credits": [bad]}, KB)


def test_form_7208_stock_repurchase_excise_is_irs_no_150():
    # Form 7208: line 3 12,000,000 - 5e 1,000,000 - 8 500,000 - 9d 2,500,000 = line 10 8,000,000; x 1% = 80,000.
    wp = excise(year=2025, sr_line3=12000000, sr_line5e=1000000, sr_line8=500000, sr_line9d=2500000)
    assert value(wp, "sr_line10") == 8000000 and value(wp, "sr_line11") == 80000
    assert value(wp, "ex_tax_150") == 80000 and value(wp, "ex_line2") == 80000


@pytest.mark.parametrize("line3, tax", [(1000000, 0), (1000001, Decimal("10000.01"))])
def test_form_7208_no_tax_at_or_under_1_million(line3, tax):
    assert value(excise(year=2024, sr_line3=line3), "sr_line11") == tax


def test_form_7208_line_10_is_not_below_zero():
    assert value(excise(sr_line3=2000000, sr_line9d=3000000), "sr_line10") == 0


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_form_7208_applicable_specified_affiliate_threshold_is_aggregated(year):
    # Line 3 800,000 alone is under $1 million, but with the other applicable specified affiliates' 400,000 the
    # aggregate is 1,200,000: line 10 = 800,000 - 9d 100,000 = 700,000; x 1% = 7,000.
    facts = dict(sr_line3=800000, sr_line9d=100000, sr_specified_affiliate=True, sr_foreign_stock=True)
    assert value(excise(year=year, **facts, sr_other_affiliates_line3=400000), "sr_line11") == 7000
    assert value(excise(year=year, **facts, sr_other_affiliates_line3=200000), "sr_line11") == 0   # 1,000,000


def test_form_7208_expatriated_entity():
    wp = excise(sr_line3=3000000, sr_line9d=500000, sr_expatriated_entity=True, sr_foreign_stock=True)
    assert value(wp, "sr_line11") == 25000


@pytest.mark.parametrize("facts, words", [
    (dict(sr_specified_affiliate=True, sr_expatriated_entity=True), "not both"),
    (dict(sr_foreign_stock=True), "say whether the filer"),
    (dict(sr_other_affiliates_line3=5), "count only for an applicable specified affiliate"),
    (dict(sr_expatriated_entity=True, sr_line9b_9c=10), "lines 9b and 9c"),
])
def test_form_7208_special_rules_refusals(facts, words):
    wp = excise(sr_line3=5000000, **facts)
    assert words in str(wp.calculation["abstained"].get("sr_line10"))


def test_form_720_other_fuels_and_credit_recaptures():
    # IRS No. 79: 10,000 x $.114 + 2,000 x $.0925 + 5,000 x $.244 = 1,140 + 185 + 1,220 = 2,545.
    # IRS No. 51: 1,000 x $1.01 = 1,010. IRS No. 117: 3,000 x $1.00 + 500 x $.10 = 3,050.
    wp = excise(year=2025, ex_fuel79_ethanol_gas=10000, ex_fuel79_methanol_gas=2000, ex_fuel79_b100=5000,
                ex_biofuel_recapture_gallons=1000, ex_biodiesel_recapture_gallons=3000, ex_agri_small_producer_gallons=500)
    assert (value(wp, "ex_tax_79"), value(wp, "ex_tax_51"), value(wp, "ex_tax_117")) == (2545, 1010, 3050)
    assert (value(wp, "ex_line1"), value(wp, "ex_line2")) == (2545, 4060)


@pytest.mark.parametrize("fuel, rate", [("ethanol_coal", "0.184"), ("methanol_coal", "0.184"), ("biomass_gas", "0.184"),
                                        ("other", "0.184")])
def test_form_720_no_79_rates(fuel, rate):
    assert value(excise(year=2024, **{f"ex_fuel79_{fuel}": 1000}), "ex_tax_79") == Decimal(rate) * 1000


def test_form_720_no_117_for_2026_is_refused():
    wp = excise(year=2026, ex_biodiesel_recapture_gallons=100)
    assert "TODO 13.29" in str(wp.calculation["abstained"].get("ex_tax_117"))
    assert value(excise(year=2026, ex_biofuel_recapture_gallons=100), "ex_tax_51") == 101


@pytest.mark.parametrize("band, price, tax", [("first_90", 350, 650), ("days_91_180", 250, 750), ("days_181_270", 150, 850),
                                              ("later", 50, 950)])
def test_form_720_designated_drug_tax_is_the_applicable_share_of_tax_plus_price(band, price, tax):
    # IRC 5000D(a): tax / (tax + price) = 65%, 75%, 85% or 95%; each case's tax plus price is 1,000.
    assert value(excise(year=2025, **{f"ex_drug_price_{band}": price}), "ex_tax_142") == tax


def test_form_720_designated_drug_tax_rounds_to_cents():
    # 100 x 0.65 / 0.35 = 185.714... -> 185.71
    wp = excise(year=2026, ex_drug_price_first_90=100)
    assert value(wp, "ex_tax_142") == Decimal("185.71") and value(wp, "ex_line2") == Decimal("185.71")


# TODO 13.29: Form 720 Schedule C claims (Part III line 4) from fuel_claims, at the rates printed on the form.
def claims(fuel_claims, year=2025, **facts):
    return resolve({"tax_year": year, "return": "720", "facts": {"ex_gasoline_gallons": 100000, **facts},
                    "fuel_claims": fuel_claims}, KB)


def test_schedule_c_claims_at_the_printed_rates():
    # 3a: 4,000 gallons x $.243 = 972; 3c (buses): 1,000 x $.17 = 170; 5a: 500 x $.200 = 100; 14a stated 120.
    # Lines 1-6: 1,242 (at least 750). Part I: 100,000 gallons of gasoline x $.184 = 18,400.
    wp = claims([{"line": "3a", "gallons": 4000, "type_of_use": 2}, {"line": "3c", "gallons": 1000},
                 {"line": "5a", "gallons": 500}, {"line": "14a", "amount": 120, "description": "section 6416(b)(2)"}])
    assert [r["amount"] for r in wp.form_720_claims] == [972, 170, 100, 120]
    assert value(wp, "ex_line10") == 18400 - 1362
    assert "Form 720 Schedule C" in wp.to_markdown()


def test_schedule_c_line_6_type_of_use_5_follows_the_instructions_example():
    # Instructions for Form 720, line 6: 10,000 gallons of LPG / 1.353 = 7,391 GGE x $.109 = $805.62.
    wp = claims([{"line": "6a", "gallons": 7391, "type_of_use": 5}])
    assert wp.form_720_claims[0]["amount"] == Decimal("805.62")
    other = claims([{"line": "6a", "gallons": 7391, "type_of_use": 2}])
    assert other.form_720_claims[0]["amount"] == round(Decimal("7391") * Decimal("0.183"), 2)


def test_schedule_c_ultimate_vendor_minimums():
    # 7a: 700 x $.243 = 170.10, with 8b 450 x $.243 = 109.35: 279.45, over the $200 for lines 7-9 and the $100 for 8-9.
    wp = claims([{"line": "7a", "gallons": 700}, {"line": "8b", "gallons": 450}])
    assert value(wp, "ex_line10") == Decimal("18400") - Decimal("279.45")


@pytest.mark.parametrize("fuel_claims, facts, message", [
    ([{"line": "3a", "gallons": 1000, "type_of_use": 2}], {}, "less than the \\$750"),
    ([{"line": "7a", "gallons": 700}], {}, "less than the \\$200"),
    ([{"line": "8a", "gallons": 300}], {}, "less than the \\$100"),
    ([{"line": "3a", "gallons": 5000, "type_of_use": 5}], {}, "type_of_use"),
    ([{"line": "3c", "gallons": 5000, "type_of_use": 5}], {}, "names its use"),
    ([{"line": "2a", "gallons": 5000}], {}, "give the amount"),
    ([{"line": "3a", "amount": 900, "type_of_use": 2}], {}, "give gallons"),
    ([{"line": "12a", "amount": 900}], {}, "reserved after 2024"),
    ([{"line": "3e", "gallons": 4000}, {"line": "3e", "gallons": 1}], {}, "once"),
    ([{"line": "3e", "gallons": 4000}], {"ex_claims": 5}, "leave it out"),
])
def test_schedule_c_refusals(fuel_claims, facts, message):
    with pytest.raises(ValueError, match=message):
        claims(fuel_claims, **facts)


def test_claims_need_a_liability():
    wp = resolve({"tax_year": 2025, "return": "720", "fuel_claims": [{"line": "3e", "gallons": 4000}]}, KB)
    assert "ex_line9" in wp.calculation["abstained"] or "ex_line10" in wp.calculation["abstained"]


def test_form_720_schedule_a_totals_each_method():
    # Schedule A: regular method boxes A 1,000 + B 2,000 + F 500 = line 1(b) 3,500; alternative method boxes
    # M 300 + N 200 = line 2(b) 500 (air transportation, IRS No. 26, is an alternative method tax).
    wp = excise(year=2025, ex_diesel_gallons=10000, ex_air_persons_paid=10000,
                sa_box_a=1000, sa_box_b=2000, sa_box_f=500, sa_box_m=300, sa_box_n=200)
    assert (value(wp, "sa_line1b"), value(wp, "sa_line2b")) == (3500, 500)


def test_form_720_schedule_a_alternative_method_needs_those_taxes():
    wp = excise(year=2025, ex_diesel_gallons=10000, sa_box_m=300)
    assert "IRS Nos. 22, 26, 28 and 27" in str(wp.calculation["abstained"].get("sa_line2b"))


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_form_720_schedule_t_gallons(year):
    wp = excise(year=year, ex_diesel_gallons=10000, ex_gasoline_gallons=5000, st_diesel_received=4000,
                st_diesel_delivered=1500, st_gasoline_received=5000)
    assert value(wp, "st_gallons") == 10500


@pytest.mark.parametrize("facts, fuel", [
    (dict(ex_diesel_gallons=1000, st_diesel_received=1001), "diesel fuel"),
    (dict(ex_fuel_35=100, ex_fuel_69=100, st_kerosene_received=201), "kerosene"),
    (dict(ex_gasoline_gallons=10, st_gasoline_received=11), "gasoline gallons"),
    (dict(ex_fuel_14=0, st_avgas_received=1), "aviation gasoline"),
])
def test_form_720_schedule_t_gallons_received_must_be_on_form_720(facts, fuel):
    wp = excise(year=2025, **facts)
    assert fuel in str(wp.calculation["abstained"].get("st_gallons"))
