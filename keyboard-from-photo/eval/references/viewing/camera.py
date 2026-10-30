"""The camera a reference keyboard is seen through, fitted to its photo.

A pinhole camera with one radial lens term (k1; a phone shooting close up bends straight edges),
its optical axis through the photo's centre, square pixels. World in mm: x right, y toward the
back, z up. Camera: x right, y down, z forward. Fitted by least squares to points whose place on
the keyboard is known (each key's top centre) and in the photo (from the key fit), plus the
case's corners. Starts from straight above.
"""

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

TOP_DOWN = np.array([[1, 0, 0], [0, -1, 0], [0, 0, -1]], float)    # world -> camera, looking straight down


class Camera:
    def __init__(self, f, rotvec, t, k1, size):
        self.f, self.rotvec, self.t, self.k1 = float(f), np.asarray(rotvec, float), np.asarray(t, float), float(k1)
        self.W, self.H = size
        self.R = Rotation.from_rotvec(self.rotvec).as_matrix() @ TOP_DOWN

    def to_camera(self, X):
        return X @ self.R.T + self.t

    def project(self, X):
        """World points (n, 3) -> pixels (n, 2) and depth (n,)."""
        c = self.to_camera(np.asarray(X, float))
        z = c[:, 2]
        x, y = c[:, 0] / z, c[:, 1] / z
        d = 1 + self.k1 * (x * x + y * y)
        return np.c_[self.W / 2 + self.f * x * d, self.H / 2 + self.f * y * d], z

    def position(self):
        return -self.R.T @ self.t

    def as_json(self):
        return {"focalPx": round(self.f, 2), "rotvec": [round(float(v), 6) for v in self.rotvec],
                "translationMm": [round(float(v), 3) for v in self.t], "k1": round(self.k1, 5),
                "imagePx": [self.W, self.H], "positionMm": [round(float(v), 1) for v in self.position()]}

    @classmethod
    def from_json(cls, j):
        return cls(j["focalPx"], j["rotvec"], j["translationMm"], j["k1"], j["imagePx"])


def fit_camera(world, pixels, size, extent_mm):
    """world (n, 3) mm, pixels (n, 2) -> Camera, rms residual in pixels."""
    W, H = size
    centre = world.mean(0)
    f0 = 1.2 * max(W, H)
    span_px = np.ptp(pixels[:, 0])
    dist = f0 * extent_mm / max(span_px, 1)
    t0 = -(TOP_DOWN @ centre) + [0, 0, dist]
    # start where the centre lands where the points' centre is
    c_px = pixels.mean(0)
    t0[0] += (c_px[0] - W / 2) * dist / f0
    t0[1] += (c_px[1] - H / 2) * dist / f0

    def residual(p):
        cam = Camera(p[0], p[1:4], p[4:7], p[7], size)
        uv, _ = cam.project(world)
        return (uv - pixels).ravel()

    p0 = np.r_[f0, 0, 0, 0, t0, 0.0]
    lo = np.r_[0.3 * f0, -1.2, -1.2, -np.pi, -np.inf, -np.inf, 1.0, -0.6]
    hi = np.r_[6.0 * f0, 1.2, 1.2, np.pi, np.inf, np.inf, np.inf, 0.6]
    r = least_squares(residual, p0, bounds=(lo, hi), loss="soft_l1", f_scale=3.0, max_nfev=4000)
    cam = Camera(r.x[0], r.x[1:4], r.x[4:7], r.x[7], size)
    res = r.fun.reshape(-1, 2)
    return cam, float(np.sqrt((res ** 2).sum(1).mean()))


def place_on_case(bbox_px, camera, plane):
    """A box in the photo (x0, y0, x1, y1 px), read by eye round something printed on the case,
    as a decal's place on the case top (keyboard/1 case.decals: its middle and size in mm, x from the
    case's left, y from its front). plane(y): the case top's height at y. Each corner's ray, the lens
    term undone, meets the case top."""
    def on_plane(u, v):
        x, y = (u - camera.W / 2) / camera.f, (v - camera.H / 2) / camera.f
        for _ in range(5):                                   # invert x * (1 + k1 r^2) by iteration
            d = 1 + camera.k1 * (x * x + y * y)
            x, y = (u - camera.W / 2) / camera.f / d, (v - camera.H / 2) / camera.f / d
        o, direction = camera.position(), camera.R.T @ np.array([x, y, 1.0])
        z0, k = plane(0.0), plane(1.0) - plane(0.0)
        t = (z0 + k * o[1] - o[2]) / (direction[2] - k * direction[1])
        p = o + t * direction
        return p[0], p[1]

    x0, y0, x1, y1 = bbox_px
    pts = [on_plane(u, v) for u, v in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {"atMm": [round((min(xs) + max(xs)) / 2, 2), round((min(ys) + max(ys)) / 2, 2)],
            "sizeMm": [round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2)]}
