"""Synthetic unit-test inputs only. All values in observation fields are placeholders."""

import csv
import io
import unittest

if __package__:
    from .verify_csv import verify
    from .wave_check import Sheet
else:
    from verify_csv import verify
    from wave_check import Sheet

HEADER = (
    "sheet_mm,a,b,c,d,target_mm,branch,P_deg,Q_deg,azimuth_deg,elevation_deg,"
    "distance_mm,projected_mm,open_mm,longest_mm,intervals,end_contact,measured_mm,residual_mm"
)
TRIALS = [
    "150,0.5,0.75,0.5,0,54,A,112.0227724431,90,0,-10,54,49.8015000758,49.8015000758,49.8015000758,1,separate,,",
    "150,0.5,0.75,0.5,0,54,B,176.901871973,90,0,-10,54,21.6546310837,0,0,0,separate,8.5,8.5",
]


def stream(rows):
    return io.StringIO("\r\n".join([HEADER, *rows]) + "\r\n")


def changed(line, **fields):
    row = dict(zip(HEADER.split(","), line.split(",")))
    row.update(fields)
    return ",".join(map(str, row.values()))


def grid_rows():
    s = Sheet()
    p, q = s.solve(.36, upper=90)
    for az in range(-180, 180, 5):
        for el in range(-90, 91, 5):
            for branch, lower in (("A", p), ("B", q)):
                m = s.measure(lower, 90, az, el)
                yield ",".join(map(str, [
                    150, .5, .75, .5, 0, 54, branch, lower, 90, az, el, 150*m.distance,
                    150*m.projected_span, 150*m.open_span, 150*m.longest_span,
                    len(m.intervals), "separate", "", "",
                ]))


class VerifyCSV(unittest.TestCase):
    def test_trials(self):
        self.assertEqual(verify(stream(TRIALS)), 2)
        zero = changed(TRIALS[0], measured_mm=0, residual_mm=-49.8015000758)
        flat = "100,.5,.75,.5,0,100,A,0,0,180,-90,100,100,0,0,0,coplanar,,"
        self.assertEqual(verify(stream([flat, zero, zero, flat])), 4)
        with self.assertRaisesRegex(ValueError, "branch"):
            verify(stream([changed(flat, branch="B")]))

    def test_fields(self):
        for key, value in [
            ("sheet_mm", 0), ("a", .8), ("b", 1), ("c", -1), ("d", 1),
            ("target_mm", 0), ("branch", "B"), ("P_deg", 176.901871973),
            ("Q_deg", 91), ("azimuth_deg", 181), ("elevation_deg", -91),
            ("distance_mm", 53.99999), ("projected_mm", 49.80151), ("open_mm", 49.80151),
            ("longest_mm", 49.80151), ("intervals", 2), ("end_contact", "unknown"),
            ("measured_mm", 0), ("residual_mm", 0), ("P_deg", "inf"), ("sheet_mm", "NaN"),
        ]:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "line 2"):
                verify(stream([changed(TRIALS[0], **{key: value})]))

    def test_observations(self):
        for obs, residual in [(0, ""), ("", 0), (-1, -1), (8.5, -8.5), (1, "nan"), ("inf", 1)]:
            with self.subTest(obs=obs, residual=residual), self.assertRaises(ValueError):
                verify(stream([changed(TRIALS[1], measured_mm=obs, residual_mm=residual)]))

    def test_format(self):
        for text in ["", HEADER, HEADER+",extra\n", HEADER+"\n1,2\n", HEADER+'\n"unclosed']:
            with self.assertRaises((ValueError, csv.Error)):
                verify(io.StringIO(text))

    def test_complete_grid(self):
        rows = list(grid_rows())
        self.assertEqual(verify(stream(rows[::-1]), grid=True), 5328)
        with self.assertRaisesRegex(ValueError, "missing 2664"):
            verify(stream(rows[::2]), grid=True)
        with self.assertRaisesRegex(ValueError, "missing 1 "):
            verify(stream(rows[:-1]), grid=True)

    def test_invalid_grid(self):
        a, b = TRIALS
        for bad, reason in [
            (a, "duplicate"),
            (b, "blank"),
            (changed(a, Q_deg=75), "changed"),
            (changed(a, sheet_mm=151), "changed"),
            (changed(a, azimuth_deg=180), "grid"),
            (changed(a, elevation_deg=-8), "grid"),
            (changed(a, P_deg=112.022772443), "P_deg changed"),
        ]:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                verify(stream([a, bad]), grid=True)


if __name__ == "__main__":
    unittest.main()
