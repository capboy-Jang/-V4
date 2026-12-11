import math
import os
import sqlite3
from pathlib import Path


def distance(lat, lon, other_lat, other_lon):
    first, second = math.radians(lat), math.radians(other_lat)
    a = math.sin((second - first) / 2) ** 2 + (
        math.cos(first) * math.cos(second) * math.sin(math.radians(other_lon - lon) / 2) ** 2
    )
    return 6_371_000 * 2 * math.asin(min(1, math.sqrt(a)))


def nearby(lat, lon):
    path = Path(os.environ.get("PINE_HISTORY_DB", ".runtime/history.sqlite3")).resolve()
    if not path.is_file():
        return "unavailable", None, []
    latitude_span = 0.019
    longitude_span = min(180, latitude_span / max(0.00001, math.cos(math.radians(lat) + math.radians(latitude_span))))
    with sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True) as connection:
        period = connection.execute("SELECT MIN(survey), MAX(survey) FROM history").fetchone()
        candidates = connection.execute(
            "SELECT lat, lon, survey, treatment FROM history WHERE lat BETWEEN ? AND ? "
            "AND (lon BETWEEN ? AND ? OR lon + 360 BETWEEN ? AND ? OR lon - 360 BETWEEN ? AND ?)",
            (lat - latitude_span, lat + latitude_span, *([lon - longitude_span, lon + longitude_span] * 3)),
        )
        rows = []
        for y, x, survey, treatment in candidates:
            meters = distance(lat, lon, y, x)
            if meters <= 2000 or math.isclose(meters, 2000, rel_tol=0, abs_tol=1e-8):
                rows.append(dict(lat=y, lon=x, survey=survey, treatment=treatment, meters=meters))
    return "ok", period, sorted(rows, key=lambda row: row["meters"])
