"""Compare a released three-zone GenX output against independent CSV accounting.

Pass the three_zones/results directory from patrickbryant/GenX-Experiments
at 45bb92a332f13bec1b619baf4883ae24e6b9e92a. Run from the repository root
with PYTHONPATH set to that root. Source data are read without modification.
"""
import csv
import json
import math
import shutil
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from GenX.tool_logic.diurnal_generation import diurnal_by_tech
from GenX.tool_logic.plot_capacity import aggregate_capacity_by_resource, load_capacity_csv


def close(a, b):
    assert math.isclose(a, b, abs_tol=1e-7, rel_tol=1e-11), (a, b)


def main(source):
    labels = {"solar_pv": ("solar", "Solar"), "onshore_wind": ("wind", "Wind"),
              "natural_gas_combined_cycle": ("natural_gas", "Natural Gas"), "battery": ("battery", "Battery")}
    with (source / "capacity.csv").open() as stream:
        cap = list(csv.DictReader(stream))
    with (source / "power.csv").open() as stream:
        names, zones, annual, *power = csv.reader(stream)
    with (source / "time_weights.csv").open() as stream:
        weights = [float(r["Weight"]) for r in csv.DictReader(stream)]
    assert names[-1] == "Total" and zones[0] == "Zone" and annual[0] == "AnnualSum"
    assert cap[-1]["Resource"] == "Total" and len(weights) == len(power)
    by_name = {r["Resource"]: labels[r["Resource"].split("_", 1)[1]] for r in cap[:-1]}
    result = {"timestep_count": len(power), "zones": {}, "end_capacity_mw": float(cap[-1]["EndCap"])}
    all_capacity = load_capacity_csv(source / "capacity.csv")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "results/results_p1"
        folder.mkdir(parents=True)
        for name in ("power.csv", "time_weights.csv"):
            shutil.copyfile(source / name, folder / name)
        for zone in ("1", "2", "3", "all"):
            expected_cap = defaultdict(float)
            for r in cap[:-1]:
                if zone == "all" or r["Zone"] == zone:
                    expected_cap[by_name[r["Resource"]][0]] += float(r["EndCap"])
            frame = all_capacity if zone == "all" else all_capacity[all_capacity.Zone == int(zone)]
            got = aggregate_capacity_by_resource(frame).set_index("resource_group").EndCap.to_dict()
            assert got.keys() == expected_cap.keys()
            for key, val in got.items():
                close(val, expected_cap[key])
            group_hour = defaultdict(lambda: [0.0] * 24)
            hourly_weights = [0.0] * 24
            for i, row in enumerate(power):
                h = i % 24
                hourly_weights[h] += weights[i]
                close(sum(map(float, row[1:-1])), float(row[-1]))
                for j in range(1, len(row)-1):
                    if zones[j] == zone or zone == "all":
                        group_hour[by_name[names[j]][1]][h] += float(row[j]) * weights[i]
            out = diurnal_by_tech(tmp, 1, zone)
            assert set(out.columns) == set(group_hour)
            for group in group_hour:
                for h in range(24):
                    close(out[group].iloc[h], group_hour[group][h] / hourly_weights[h])
            result["zones"][zone] = {"end_capacity_mw": sum(got.values()), "technologies": len(got),
                                     "verified_group_hour_values": 24 * len(group_hour)}
    close(sum(v["end_capacity_mw"] for k, v in result["zones"].items() if k != "all"), result["end_capacity_mw"])
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
