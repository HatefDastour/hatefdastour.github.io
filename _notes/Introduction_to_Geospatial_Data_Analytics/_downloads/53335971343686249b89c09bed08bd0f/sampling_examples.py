"""Rebuild Chapter 7's July extracts. Run from chapter_07 with EE_PROJECT set."""
from pathlib import Path

import ee
import numpy as np
import pandas as pd

from aq_utils import (
    NO2_BAND, SITES, daily_windows, ensure_nonempty, initialize,
    load_merra, load_no2, point_table, reconstruct_pm25, to_frame,
)

DATA = Path(__file__).resolve().parents[1] / "data"


def no2_days():
    start, end = "2024-07-01", "2024-08-01"
    region = ee.Geometry.MultiPoint(list(SITES.values()))
    source = ensure_nonempty(load_no2(start, end, region))
    scale = ee.Image(source.first()).projection().nominalScale()

    def sample(windows):
        return to_frame(point_table(source, NO2_BAND, windows, SITES, scale))

    frame = sample(daily_windows(start, end))
    direct = sample([("July", start, end)]).set_index("site")
    for name, rows in frame.groupby("site"):
        present = rows.loc[rows.n_valid > 0]
        assert len(rows) == rows.start.nunique() == 31
        assert rows.value.notna().equals(rows.n_valid.gt(0))
        assert present.n_valid.sum() == direct.loc[name, "n_valid"]
        pooled = np.average(present.value, weights=present.n_valid)
        np.testing.assert_allclose(pooled, direct.loc[name, "value"], rtol=1e-6, atol=1e-12)
        print(name, "direct July mean in µmol/m²:", direct.loc[name, "value"] * 1e6)
    frame["longitude"] = frame.site.map(lambda name: SITES[name][0])
    frame["latitude"] = frame.site.map(lambda name: SITES[name][1])
    return frame.rename(columns={"value": "mol_m2"}).sort_values(["start", "site"])


def pm_days():
    days = pd.date_range("2020-07-01", "2020-08-01", freq="D")
    local = days.tz_localize("America/Chicago").tz_convert("UTC")
    source = ensure_nonempty(load_merra("2020-07-01", local[-1].isoformat()))
    pm = source.map(reconstruct_pm25)
    scale = ee.Image(source.first()).select("DUSMASS25").projection().nominalScale()
    parts = []
    for zone, dates in [("UTC", days.tz_localize("UTC")), ("America/Chicago", local)]:
        windows = [(date.date().isoformat(), a.isoformat(), b.isoformat())
                   for date, a, b in zip(days, dates[:-1], dates[1:])]
        rows = to_frame(point_table(pm, "PM25", windows, {"Columbia": SITES["Columbia"]}, scale))
        rows["day_zone"] = zone
        assert len(rows) == rows.period.nunique() == 31
        parts.append(rows)
    return pd.concat(parts, ignore_index=True).rename(columns={"value": "ug_m3"})


if __name__ == "__main__":
    initialize()
    no2_days().to_csv(DATA / "missouri_no2_july2024.csv", index=False)
    pm_days().to_csv(DATA / "columbia_pm25_day_windows.csv", index=False)
