"""Federal judicial circuits: which court of appeals a Tax Court decision goes to.

IRC 7482(b)(1) sends an appeal to the circuit of the petitioner's legal residence (an individual) or principal
place of business (a corporation or partnership); 28 U.S.C. 41 lists the states and territories of each circuit.
The table is read from the verified excerpts of the 28 U.S.C. 41 authority record, so it is never typed in by hand.
"""
from __future__ import annotations

import re

from .errors import AuthorityError

TABLE_AUTHORITY = "usc-28-41"
ORDINALS = {"District of Columbia": "DC", "First": "1", "Second": "2", "Third": "3", "Fourth": "4", "Fifth": "5",
            "Sixth": "6", "Seventh": "7", "Eighth": "8", "Ninth": "9", "Tenth": "10", "Eleventh": "11",
            "Federal": "Federal"}
_ROW = re.compile(r"^(" + "|".join(ORDINALS) + r") (.+)\.$")
# USPS codes (not tax law): a convenience for naming a state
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
          "GU": "Guam"}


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
                table[place.lower()] = ORDINALS[m.group(1)]
    return table


def circuit_for(place: str, store) -> str:
    """The circuit of a state, the District of Columbia or a territory (name or USPS code)."""
    key = POSTAL.get(place.strip().upper(), place.strip())
    try:
        return circuit_table(store)[key.lower()]
    except KeyError:
        raise AuthorityError(f"no circuit for {place!r}: name a state, the District of Columbia or a territory "
                             f"listed in 28 U.S.C. 41") from None
