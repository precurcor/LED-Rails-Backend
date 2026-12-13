"""Independent inventory and station identity check against the original DTP ZIP."""

import csv, hashlib, io, sys, json, re, zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from network import Network


def verify(src):
    stations = Network().st

    def norm(x):
        return re.sub(
            "[^a-z]", "", x.lower().replace("railway station", "").replace(" station", "")
        )

    parents = {}
    official = {}
    names = {}
    with zipfile.ZipFile(src) as z:
        for m in [1, 2]:
            child = z.read(f"{m}/google_transit.zip")
            with zipfile.ZipFile(io.BytesIO(child)) as inner:
                raw = inner.read("stops.txt")
                names[str(m)] = hashlib.sha256(raw).hexdigest()
                for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
                    parent = row["parent_station"]
                    if row["location_type"] == "1":
                        parents[row["stop_id"]] = row["stop_name"]
                    number = row.get("platform_code", "").strip()
                    if re.fullmatch(r"\d+[a-zA-Z]?", number):
                        official[parent, row["stop_id"]] = number
    represented = {}
    for k, s in stations.items():
        if k in ("CARLSRUHE", "SGS", "RCE") and s["parent"] not in parents:
            continue
        actual = parents[s["parent"]]
        expected = {"JLI": "Jolimont-MCG", "SAB": "St Albans (St Albans)"}.get(k, s["name"])
        if norm(actual) not in {norm(expected), norm(s["name"])}:
            raise ValueError((k, s["name"], actual))
        for sid, p in s["stopCodes"].items():
            if p:
                represented[s["parent"], sid] = p
    if represented != official:
        raise ValueError(
            "Platform mismatch: " + str(set(official.items()) ^ set(represented.items()))
        )
    with src.open("rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    result = dict(
        dataset="DTP Victoria GTFS Schedule",
        source="https://opendata.transport.vic.gov.au/dataset/gtfs-schedule",
        sha256=sha,
        stops_sha256=names,
        matching_parents=sum(s["parent"] in parents for s in stations.values()),
        published_numbers=len(represented),
        stations_with_numbers=len({i for i, j in official}),
        exceptions=[k for k, s in stations.items() if s["parent"] not in parents],
    )
    print(json.dumps(result, indent=2))
    (root / "data/source-audit.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
