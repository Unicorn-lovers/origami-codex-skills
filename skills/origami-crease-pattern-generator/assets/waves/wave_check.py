"""Two rigid triangular corners on a unit square. Angles in degrees, lengths in sheet sides."""

from dataclasses import asdict, dataclass
from math import acos, atan2, cos, degrees, dist, hypot, isfinite, pi, radians, sin, ulp

# Match discovery_window's edge-on face and coincident projected tip cutoffs.
MIN_AREA = 1e-10
MIN_LINE = 1e-8
EPS = 2e-14


@dataclass(frozen=True)
class Measurement:
    distance: float
    projected_span: float
    open_span: float
    longest_span: float
    intervals: tuple  # Open parts as parameter ranges along lower -> upper.


def _cross(p, q, r):
    return (q[0]-p[0])*(r[1]-p[1]) - (q[1]-p[1])*(r[0]-p[0])


def _clip(p, q, face):
    """Intersect p + t(q-p), 0 <= t <= 1, with a closed convex polygon."""
    area2 = sum(_cross(face[0], a, b) for a, b in zip(face, face[1:]))
    if abs(area2) <= 2*MIN_AREA:
        return None
    orientation = 1 if area2 > 0 else -1
    left, right = 0., 1.
    for a, b in zip(face, face[1:] + face[:1]):
        f, g = orientation*_cross(a, b, p), orientation*_cross(a, b, q)
        tolerance = EPS*dist(a, b)
        if abs(f) <= tolerance:
            f = 0.
        if abs(g) <= tolerance:
            g = 0.
        if f < 0 and g < 0:
            return None
        if f < 0:
            left = max(left, f/(f-g))
        if g < 0:
            right = min(right, f/(f-g))
    if left > right + EPS:
        return None
    return left, max(left, right)


def exposed(p, q, faces):
    """Complement of merged projected cover. Isolated interior touches split a run."""
    if dist(p, q) < MIN_LINE:
        return ()
    clips = (_clip(p, q, face) for face in faces)
    start, gaps = 0., []
    for lo, hi in sorted(c for c in clips if c is not None):
        if lo > start + EPS:
            gaps.append((start, lo))
        start = max(start, hi)
    if start < 1-EPS:
        gaps.append((start, 1.))
    return tuple(gaps)


@dataclass(frozen=True)
class _Corner:
    y: int
    width: float
    height: float

    def orbit(self):
        # Hinge foot, unit outward in-plane vector, and radius of the tip orbit.
        h = hypot(self.width, self.height)
        r = self.width * self.height / h
        u, v = self.height/h, (2*self.y-1)*self.width/h
        return (1-r*u, self.y-r*v), (u, v), r

    def tip(self, angle):
        if not 0 <= angle <= 180:
            raise ValueError("fold angle must be in [0, 180]")
        (x, y), (u, v), r = self.orbit()
        c = r*cos(radians(angle))
        z = 0. if angle in (0, 180) else -r*sin(radians(angle))
        return x+c*u, y+c*v, z

    def solve(self, target, fixed):
        (x, y), (u, v), r = self.orbit()
        dx, dy, z = x-fixed[0], y-fixed[1], fixed[2]
        # Distance squared = k + a cos(theta) + b sin(theta).
        k = dx*dx + dy*dy + z*z + r*r
        a, b = 2*r*(dx*u + dy*v), 2*r*z
        amp = hypot(a, b)
        if target > 3:  # Both tips are within one side of their right edge hinges.
            return ()
        delta = target*target-k
        tol = 16*ulp(max(k, target*target, amp))
        if amp <= tol:
            return None if abs(delta) <= tol else ()
        if abs(delta) > amp + tol:
            return ()
        if abs(delta+amp) <= tol:
            offset = pi
        elif abs(delta-amp) <= tol:
            offset = 0.
        else:
            offset = acos(delta/amp)
        phase = atan2(b, a)
        roots = []
        for sign in (-1, 1):
            angle = degrees(phase+sign*offset) % 360
            if abs(angle-360) < 1e-10 or angle < 1e-10:
                angle = 0.
            if abs(angle-180) < 1e-10:
                angle = 180.
            if angle <= 180 and all(abs(angle-t) > 1e-10 for t in roots):
                roots.append(angle)
        return tuple(sorted(roots))


@dataclass(frozen=True)
class Sheet:
    """Hinges (d,0)-(1,a) and (1,b)-(c,1), tips (1,0) and (1,1), folding toward -z."""

    a: float = .5
    b: float = .75
    c: float = .5
    d: float = 0.

    def __post_init__(self):
        if not (0 < self.a < self.b < 1 and 0 <= self.c < 1 and 0 <= self.d < 1):
            raise ValueError("require 0 < a < b < 1, 0 <= c,d < 1")

    def corners(self):
        return _Corner(0, 1-self.d, self.a), _Corner(1, 1-self.c, 1-self.b)

    def solve(self, distance, *, lower=None, upper=None):
        """Fix one angle. Return sorted roots of the other, () if none, None if all."""
        if not isfinite(distance) or distance < 0:
            raise ValueError("distance must be finite and nonnegative")
        if (lower is None) == (upper is None):
            raise ValueError("fix exactly one angle")
        low, high = self.corners()
        if lower is not None:
            return high.solve(distance, low.tip(lower))
        return low.solve(distance, high.tip(upper))

    def pose(self, lower, upper):
        low, high = self.corners()
        l = ((self.d, 0., 0.), low.tip(lower), (1., self.a, 0.))
        h = ((1., self.b, 0.), high.tip(upper), (self.c, 1., 0.))
        base = [l[0], l[2], h[0], h[2]]
        if self.c:
            base.append((0., 1., 0.))
        if self.d:
            base.append((0., 0., 0.))
        return l, h, tuple(base)

    def measure(self, lower, upper, azimuth=0., elevation=-10.):
        """Orthographic uncovered segment lengths. No depth ordering or collision test."""
        if not isfinite(azimuth) or not isfinite(elevation):
            raise ValueError("view angles must be finite")
        a, e = radians(azimuth), radians(elevation)
        ca, sa, ce, se = cos(a), sin(a), cos(e), sin(e)

        def project(x, y, z):
            return sa*x-ca*y, se*(ca*x+sa*y)-ce*z

        pose = self.pose(lower, upper)
        faces = [tuple(project(*p) for p in face) for face in pose]
        p, q = faces[0][1], faces[1][1]
        intervals = exposed(p, q, faces)
        length = dist(p, q)
        spans = [(hi-lo)*length for lo, hi in intervals]
        return Measurement(dist(pose[0][1], pose[1][1]), length, sum(spans, 0.),
                           max(spans, default=0.), intervals)


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sheet", type=float, nargs=4, default=(.5,.75,.5,0.),
                        metavar=("A", "B", "C", "D"), help=Sheet.__doc__)
    parser.add_argument("--view", type=float, nargs=2, metavar=("AZ", "EL"), default=(0.,-10.))
    parser.add_argument("--lower", type=float)
    parser.add_argument("--upper", type=float)
    parser.add_argument("--distance", type=float)
    args = parser.parse_args()
    try:
        sheet = Sheet(*args.sheet)
        if args.distance is None:
            if args.lower is None or args.upper is None:
                parser.error("specify both angles or one angle and --distance")
            poses = [(args.lower, args.upper)]
        else:
            roots = sheet.solve(args.distance, lower=args.lower, upper=args.upper)
            if roots is None:
                print(json.dumps({"all_angles": [0,180]}))
                raise SystemExit
            poses = [(t, args.upper) if args.lower is None else (args.lower, t) for t in roots]
        print(json.dumps([dict(lower=l, upper=h, **asdict(sheet.measure(l,h,*args.view)))
                          for l,h in poses], indent=2))
    except ValueError as error:
        parser.error(str(error))
