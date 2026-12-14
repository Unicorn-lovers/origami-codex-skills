#!/usr/bin/env python3
"""Retrospective time split on published paperboard means. See references/touch-lab.md."""

import argparse
import json
import math
from statistics import fmean

DOI = "10.1299/jamdsm.2019jamdsm0004"
EARLY_S = (0.2, 0.5, 1.0)
LATER_S = (2.0, 5.0, 10.0)

# Nagasawa, Kaneko & Adachi (2019), Fig. 12(a), p. 7. Distances down from
# the PDF page top in points. Each marker represents a mean of five specimens.
# Key = seconds held at 90 degrees. Values = early and later marker centres.
MARKERS_PT = {
    0: ((399.604, 407.270, 413.696), (417.729, 426.172, 428.797)),
    20: ((357.893, 365.979, 371.733), (380.680, 388.619, 394.059)),
}


def read_bend(y_pt):
    """Map the plot frame to degrees of bend, measured from flat."""
    top, bottom = 340.293, 451.817
    if not top <= y_pt <= bottom:
        raise ValueError("marker outside the plotted range")
    return round(30 + (62 - 30) * (bottom - y_pt) / (bottom - top), 1)


def forecast(early_deg):
    """Fit Eq. (3)'s functional form using only the first three selected times."""
    if len(early_deg) != len(EARLY_S) or not all(0 <= v <= 180 for v in early_deg):
        raise ValueError("expected three bend angles from 0 to 180 degrees")
    x = [math.log(t) for t in EARLY_S]
    x_avg, y_avg = fmean(x), fmean(early_deg)
    slope = sum((u - x_avg) * (v - y_avg) for u, v in zip(x, early_deg)) / sum(
        (u - x_avg) ** 2 for u in x
    )
    return [y_avg + slope * (math.log(t) - x_avg) for t in LATER_S]


def evaluate(hold_s, early_pt, later_pt):
    early = [read_bend(y) for y in early_pt]
    predicted = forecast(early)
    if len(later_pt) != len(LATER_S):
        raise ValueError("incomplete evaluation series")
    later = [read_bend(y) for y in later_pt]
    return {
        "hold_s": hold_s,
        "early_digitized_deg": early,
        "later_digitized_deg": later,
        "predicted_deg": [round(v, 3) for v in predicted],
        "log_mae_deg": round(fmean(abs(p - y) for p, y in zip(predicted, later)), 3),
        "constant_1s_mae_deg": round(fmean(abs(early[-1] - y) for y in later), 3),
    }


def benchmark():
    return {
        "basis": "published_figure_digitized_means",
        "local_paper_trial": "not_run",
        "source": f"https://doi.org/{DOI}",
        "figure": "12(a)",
        "scope": "筋押しした白板紙 0.3 mm、各条件5片の平均。同じ系列の後半を使った事後検算。",
        "angle": "平らな状態を0°とする曲げ角。開くと値は減る。",
        "release_origin": "戻し中に荷重計の反力がゼロになった時点",
        "fit_release_s": EARLY_S,
        "test_release_s": LATER_S,
        "series": [evaluate(hold, *markers) for hold, markers in MARKERS_PT.items()],
    }


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(benchmark(), indent=2, ensure_ascii=False, allow_nan=False))
