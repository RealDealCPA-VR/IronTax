"""Federal judicial circuits: which court of appeals a Tax Court decision goes to.

IRC 7482(b)(1) sends an appeal to the circuit of the petitioner's legal residence (an individual) or principal
place of business (a corporation or partnership); 28 U.S.C. 41 lists the states and territories of each circuit.
The table is read from the verified excerpts of the 28 U.S.C. 41 authority record, so it is never typed in by hand.

Two statutory territory refinements are applied on top of 28 U.S.C. 41:
* The obsolete Canal Zone ("District of the Canal Zone", abolished in 1979/1982) is dropped.
* The Northern Mariana Islands (MP / CNMI) is placed in the Ninth Circuit (48 U.S.C. 1824).
* American Samoa (AS) has no federal judicial circuit under 28 U.S.C. 41; under the default venue clause of
  IRC 7482(b)(1), Tax Court appeals lie to the U.S. Court of Appeals for the District of Columbia ("DC").
"""
from __future__ import annotations

import re

from .errors import AuthorityError

TABLE_AUTHORITY = "usc-28-41"
ORDINALS = {"District of Columbia": "DC", "First": "1", "Second": "2", "Third": "3", "Fourth": "4", "Fifth": "5",
            "Sixth": "6", "Seventh": "7", "Eighth": "8", "Ninth": "9", "Tenth": "10", "Eleventh": "11",
            "Federal": "Federal"}
_ROW = re.compile(r"^(" + "|".join(ORDINALS) + r") (.+)\.$")
# Places listed in historical 28 U.S.C. 41 text that no longer exist as federal judicial districts.
OBSOLETE_PLACES = frozenset({"district of the canal zone"})
# Territories outside the 28 U.S.C. 41 table text:
# - Northern Mariana Islands: Ninth Circuit (48 U.S.C. 1824)
# - American Samoa: no geographic circuit in 28 U.S.C. 41; default Tax Court venue is D.C. Circuit (IRC 7482(b)(1))
EXTRA_TERRITORY_CIRCUITS: dict[str, str] = {
    "northern mariana islands": "9",
    "commonwealth of the northern mariana islands": "9",
}
DEFAULT_VENUE_TERRITORIES: dict[str, str] = {
    "american samoa": "DC",
}
# USPS / standard abbreviations (not tax law): a convenience for naming a state or territory
POSTAL = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
          "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
          "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
          "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
          "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
          "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
          "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
          "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
          "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
          "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming", "PR": "Puerto Rico", "VI": "Virgin Islands",
          "GU": "Guam", "MP": "Northern Mariana Islands", "CNMI": "Northern Mariana Islands",
          "AS": "American Samoa"}


def circuit_name(circuit: str | None) -> str:
    if circuit == "DC":
        return "D.C. Circuit"
    if circuit == "Federal":
        return "Federal Circuit"
    names = {v: k for k, v in ORDINALS.items()}
    return f"{names.get(circuit, circuit)} Circuit"


def circuit_table(store) -> dict[str, str]:
    """Place (lower case) -> circuit, from the rows of 28 U.S.C. 41 quoted in its authority record."""
    table: dict[str, str] = {}
    for ex in store.get(TABLE_AUTHORITY).excerpts:
        m = _ROW.match(ex.strip())
        if m and m.group(1) != "Federal":
            for place in m.group(2).split(", "):
                low = place.lower()
                if low not in OBSOLETE_PLACES:
                    table[low] = ORDINALS[m.group(1)]
    table.update(EXTRA_TERRITORY_CIRCUITS)
    return table


def circuit_for(place: str, store) -> str:
    """The circuit of a state, the District of Columbia or a territory (name or USPS code)."""
    key = POSTAL.get(place.strip().upper(), place.strip()).lower()
    table = circuit_table(store)
    if key in table:
        return table[key]
    if key in DEFAULT_VENUE_TERRITORIES:
        return DEFAULT_VENUE_TERRITORIES[key]
    raise AuthorityError(f"no circuit for {place!r}: name a state, the District of Columbia or a territory "
                         f"listed in 28 U.S.C. 41")
