"""City -> state -> region, for the location filters (region, then state, then city).

States come from QC_City_State_Master.csv, or from the State column of the client's one sales
file (pipeline/client_format.py). Eleven cities have no state in that file;
their states are filled in below from standard Indian geography.
Regions are the four sales zones Nikhil asked for: North, South, East and West.
"""
import json
from pathlib import Path

import pandas as pd

CITY_STATE_MASTER = "QC_City_State_Master.csv"

# Cities with a blank state in the master file.
STATE_FIXES = {
    "Anakapalli": "andhra_pradesh",
    "Annamayya": "andhra_pradesh",
    "Fazilka": "punjab",
    "Mahabubnagar": "telangana",
    "Sahibzada Ajit Singh Nagar": "punjab",   # Mohali
    "Sri Muktsar Sahib": "punjab",
    "Srinagar": "jammu_and_kashmir",
    "Surguja": "chhattisgarh",
    "Tarn Taran": "punjab",
    "Udham Singh Nagar": "uttarakhand",
}

REGION_OF_STATE = {
    # North
    "chandigarh": "North", "delhi": "North", "haryana": "North", "himachal_pradesh": "North",
    "jammu_and_kashmir": "North", "punjab": "North", "rajasthan": "North",
    "uttar_pradesh": "North", "uttarakhand": "North",
    # South
    "andhra_pradesh": "South", "karnataka": "South", "kerala": "South", "puducherry": "South",
    "tamil_nadu": "South", "telangana": "South",
    # East
    "assam": "East", "bihar": "East", "jharkhand": "East", "meghalaya": "East",
    "odisha": "East", "sikkim": "East", "west_bengal": "East",
    # West (Madhya Pradesh and Chhattisgarh are placed in West)
    "chhattisgarh": "West", "dadra_and_nagar_haveli_and_daman_and_diu": "West", "goa": "West",
    "gujarat": "West", "madhya_pradesh": "West", "maharashtra": "West",
}
REGIONS = ["North", "South", "East", "West"]
OTHER = "Other"


def state_name(code):
    """andhra_pradesh -> Andhra Pradesh, jammu_and_kashmir -> Jammu and Kashmir."""
    if not isinstance(code, str) or not code.strip():
        return OTHER
    words = code.strip().split("_")
    return " ".join(w if w == "and" else w.capitalize() for w in words)


def read_city_states(data_dir):
    """City and State columns: the city list in data_dir, with the cities of the client's one sales
    file (if data_dir holds it) added on top. With neither, FileNotFoundError."""
    from pipeline import client_format as cf
    path = Path(data_dir) / CITY_STATE_MASTER
    master = pd.read_csv(path, dtype=str, keep_default_na=False) if path.exists() else None
    base = cf.base_file(data_dir)
    if base is not None:
        master = cf.merge_cities(master, cf.city_states(cf.read(base, usecols=cf.CITY_COLUMNS)))
    if master is None:
        raise FileNotFoundError(f"No city and state list in {data_dir}")
    return master


def load_geo(data_dir):
    """One row per city: city, state, region."""
    master = read_city_states(data_dir)
    master["City"] = master["City"].str.strip()
    codes = master["State"].where(master["State"].notna() & (master["State"].str.strip() != ""),
                                  master["City"].map(STATE_FIXES))
    geo = pd.DataFrame({
        "city": master["City"],
        "state": [state_name(c) for c in codes],
        "region": [REGION_OF_STATE.get(c, OTHER) if isinstance(c, str) else OTHER for c in codes],
    })
    return geo.drop_duplicates("city").reset_index(drop=True)


def write_geo_json(geo, cities, path):
    """Lookup for the page: only the cities that appear in the page files."""
    rows = geo[geo["city"].isin(set(cities))]
    missing = sorted(set(cities) - set(rows["city"]))
    lookup = {r.city: [r.state, r.region] for r in rows.itertuples()}
    for city in missing:
        lookup[city] = [OTHER, OTHER]
    regions = [r for r in REGIONS + [OTHER] if r in {v[1] for v in lookup.values()}]
    data = {
        "regions": regions,
        "states": sorted({v[0] for v in lookup.values()}),
        "cities": lookup,
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    from pipeline.summaries import write_atomic
    write_atomic(path, json.dumps(data, separators=(",", ":")))
    return path
