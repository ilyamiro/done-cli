"""OKOK .xls weight & body-composition history importer."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .db import get_db


def _safe_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(str(val).strip().replace(",", "."))
    except ValueError:
        return None


def import_okok_xls(xls_path: str | Path) -> dict[str, Any]:
    """Import weight and body composition history from an OKOK BIFF8 .xls export.

    OKOK exports store only `MM-DD` and `HH:MM` in reverse chronological order,
    with the overall date range `YYYY-MM-DD ~ YYYY-MM-DD(...)` in row 2.
    Years are reconstructed by walking backwards from the end year and decrementing
    whenever MM-DD increases compared to the previous (newer) row.
    """
    try:
        import xlrd  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "xlrd is required to import .xls files. Install python3Packages.xlrd or run via Nix."
        ) from exc

    path = Path(xls_path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    wb = xlrd.open_workbook(str(path))
    sh = wb.sheet_by_index(0)
    if sh.nrows < 5:
        return {"imported": 0, "skipped": 0, "total_rows": 0, "file": str(path)}

    # Extract date range from row 2 (e.g. '2024-10-12 ~ 2026-12-06(787Day)')
    range_cell = str(sh.cell_value(2, 0))
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})\s*~\s*(\d{4})-(\d{2})-(\d{2})", range_cell)
    if m:
        end_year = int(m.group(4))
    else:
        from datetime import date
        end_year = date.today().year

    headers = [str(sh.cell_value(3, c)).strip() for c in range(sh.ncols)]
    col_idx = {h: i for i, h in enumerate(headers)}

    def get_col(row_vals: list[Any], name: str) -> Any:
        idx = col_idx.get(name)
        if idx is None or idx >= len(row_vals):
            return ""
        return row_vals[idx]

    conn = get_db()
    existing_ts = {
        r["timestamp"]
        for r in conn.execute(
            "SELECT timestamp FROM metrics WHERE name = 'weight' AND source = 'okok'"
        ).fetchall()
    }

    current_year = end_year
    prev_md: tuple[int, int] | None = None
    imported = 0
    skipped = 0
    parsed_dates: list[str] = []

    for r_idx in range(4, sh.nrows):
        row_vals = sh.row_values(r_idx)
        date_raw = str(get_col(row_vals, "Date")).strip()
        time_raw = str(get_col(row_vals, "Time")).strip()
        weight = _safe_float(get_col(row_vals, "Weight(Kg)"))
        if not date_raw or weight is None:
            continue

        # Parse MM-DD or YYYY-MM-DD
        if re.match(r"^\d{4}-\d{2}-\d{2}$", date_raw):
            iso_date = date_raw
        else:
            dm = re.match(r"^(\d{1,2})-(\d{1,2})$", date_raw)
            if not dm:
                continue
            month, day = int(dm.group(1)), int(dm.group(2))
            if prev_md is not None and (month, day) > prev_md:
                current_year -= 1
            prev_md = (month, day)
            iso_date = f"{current_year:04d}-{month:02d}-{day:02d}"

        tm = re.match(r"^(\d{1,2}):(\d{2})", time_raw)
        iso_time = f"{int(tm.group(1)):02d}:{int(tm.group(2)):02d}:00" if tm else "00:00:00"
        timestamp = f"{iso_date} {iso_time}"
        parsed_dates.append(iso_date)

        if timestamp in existing_ts:
            skipped += 1
            continue

        extra: dict[str, Any] = {}
        field_map = {
            "bmi": "BMI",
            "body_fat_pct": "Body Fat Percentage",
            "body_fat_kg": "Body fat weight(Kg)",
            "muscle_pct": "Muscle(%)",
            "muscle_kg": "Muscle weight",
            "water_pct": "Water(%)",
            "metabolism": "Metabolism",
            "bone_mass_kg": "Bone Mass(Kg)",
            "skeletal_muscle_pct": "Skeletal muscle mass percentage",
            "body_age": "Body age",
            "lean_mass_kg": "Weight Without Fat(Kg)",
            "target_weight": "Target Weight",
        }
        for key, col_name in field_map.items():
            v = _safe_float(get_col(row_vals, col_name))
            if v is not None and v != 0.0:
                extra[key] = round(v, 2)

        conn.execute(
            """
            INSERT INTO metrics (name, value, unit, timestamp, note, source, extra_json)
            VALUES ('weight', ?, 'kg', ?, 'OKOK scale import', 'okok', ?)
            """,
            (round(weight, 2), timestamp, json.dumps(extra)),
        )
        existing_ts.add(timestamp)
        imported += 1

    conn.commit()
    conn.close()

    return {
        "imported": imported,
        "skipped": skipped,
        "total_rows": imported + skipped,
        "date_min": min(parsed_dates) if parsed_dates else None,
        "date_max": max(parsed_dates) if parsed_dates else None,
        "file": str(path),
    }
