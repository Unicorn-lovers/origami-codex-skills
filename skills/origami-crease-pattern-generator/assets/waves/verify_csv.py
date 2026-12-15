"""Recalculate a browser measurements.csv or views.csv using the unit-square model."""

import argparse
import csv
import math
from pathlib import Path

if __package__:
    from .wave_check import Sheet
else:
    from wave_check import Sheet


COLUMNS = (
    "sheet_mm,a,b,c,d,target_mm,branch,P_deg,Q_deg,azimuth_deg,elevation_deg,"
    "distance_mm,projected_mm,open_mm,longest_mm,intervals,end_contact,measured_mm,residual_mm"
).split(",")
CONTACT = {"separate", "intersect", "touch", "coplanar"}
AZIMUTHS = range(-180, 180, 5)
ELEVATIONS = range(-90, 91, 5)


def _number(row, key):
    value = row[key]
    try:
        x = float(value)
    except ValueError:
        x = math.nan
    if not math.isfinite(x) or "_" in value:
        raise ValueError(f"{key} must be a finite number, got {value!r}")
    return x


def _check(row, name, expected):
    x = _number(row, name)
    # Room for old ten-decimal exports and roundoff from the two projection methods.
    if (name != "residual_mm" and x < 0) or not math.isclose(
            x, expected, abs_tol=1e-8, rel_tol=1e-12):
        raise ValueError(f"{name} is {x}, expected {expected}")


def _measure(row, sheet, size, roots, upper, target, grid):
    branch = row["branch"]
    if branch not in roots:
        raise ValueError(f"branch must be one of {list(roots)}, got {branch!r}")
    _check(row, "P_deg", roots[branch])
    p = _number(row, "P_deg")
    az, el = _number(row, "azimuth_deg"), _number(row, "elevation_deg")
    if not (-180 <= az <= 180 and -90 <= el <= 90):
        raise ValueError("view outside azimuth/elevation limits")
    if grid and (az not in AZIMUTHS or el not in ELEVATIONS):
        raise ValueError(f"view {(az, el)} is outside the 5-degree grid")

    result = sheet.measure(p, upper, az, el)
    _check(row, "distance_mm", target)
    _check(row, "distance_mm", size*result.distance)
    _check(row, "projected_mm", size*result.projected_span)
    _check(row, "open_mm", size*result.open_span)
    _check(row, "longest_mm", size*result.longest_span)
    if row["intervals"] != str(len(result.intervals)):
        raise ValueError(f"intervals must be {len(result.intervals)}")
    if row["end_contact"] not in CONTACT:
        raise ValueError(f"unknown end_contact {row['end_contact']!r}")

    measured = row["measured_mm"] != ""
    if measured != (row["residual_mm"] != ""):
        raise ValueError("measured_mm and residual_mm must both be filled or both blank")
    if measured:
        if grid:
            raise ValueError("grid rows require blank measured_mm and residual_mm")
        obs = _number(row, "measured_mm")
        if obs < 0:
            raise ValueError("measured_mm must be nonnegative")
        _check(row, "residual_mm", obs-size*result.open_span)
    return (branch, az, el), p


def verify(stream, *, grid=False):
    """Validate all records. Trials may repeat or mix conditions. Return row count."""
    reader = csv.reader(stream, strict=True)
    if next(reader, None) != COLUMNS:
        raise ValueError("expected browser CSV header: " + ",".join(COLUMNS))
    count = 0
    inputs = None
    seen, angles = set(), {}
    for fields in reader:
        try:
            if len(fields) != len(COLUMNS):
                raise ValueError(f"expected {len(COLUMNS)} fields, got {len(fields)}")
            row = dict(zip(COLUMNS, fields))
            params = tuple(_number(row, k) for k in (*COLUMNS[:6], "Q_deg"))
            if params != inputs:
                if grid and inputs is not None:
                    raise ValueError("sheet, hinges, target or Q_deg changed within grid")
                inputs = params
                size, a, b, c, d, target, upper = inputs
                if size <= 0:
                    raise ValueError("sheet_mm must be positive")
                sheet = Sheet(a, b, c, d)
                sol = sheet.solve(target/size, upper=upper)
                if not sol:
                    raise ValueError("input has no isolated solution for P_deg")
                roots = dict(zip(("A", "B"), sol))

            key, p = _measure(row, sheet, size, roots, upper, target, grid)
            if grid:
                branch = key[0]
                if angles.setdefault(branch, p) != p:
                    raise ValueError(f"P_deg changed for branch {branch}")
                if key in seen:
                    raise ValueError(f"duplicate grid row {key}")
                seen.add(key)
            count += 1
        except ValueError as exc:
            raise ValueError(f"line {reader.line_num}: {exc}") from exc

    if count == 0:
        raise ValueError("empty data")
    if grid:
        required = {(b, az, el) for b in roots for az in AZIMUTHS for el in ELEVATIONS}
        missing = required - seen
        if missing:
            raise ValueError(f"missing {len(missing)} grid rows, first {min(missing)}")
    return count


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, epilog="Only the end_contact label is checked. "
        "Triangle contact is not recomputed. Measurements themselves are not verified.")
    parser.add_argument("file", type=Path, help="measurements.csv or, with --grid, views.csv")
    parser.add_argument("--grid", action="store_true",
                        help="require all 72 x 37 views exactly once per solution for one input")
    args = parser.parse_args()
    try:
        with args.file.open(encoding="utf-8-sig", newline="") as stream:
            count = verify(stream, grid=args.grid)
    except (ValueError, OSError, csv.Error) as exc:
        parser.exit(1, f"{args.file}: {exc}\n")
    print(f"OK: {count} {'grid' if args.grid else 'trial'} rows")


if __name__ == "__main__":
    main()
