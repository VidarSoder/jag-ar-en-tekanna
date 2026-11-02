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


def plane_starts(world, pixels, size):
    """Starting cameras for points on about one plane (every key's top centre is; the case's corners
    lie a little below it): the best plane's homography to the photo, decomposed for a range of focal
    lengths (Zhang). For a steep or turned photo, which a start from straight above cannot reach.
    Yields (f, rotvec, t)."""
    W, H = size
    X = world - world.mean(0)
    _, sv, vt = np.linalg.svd(X)
    if sv[2] > 0.1 * sv[0]:                                  # far from one plane
        return
    e1, e2, n = vt[0], vt[1], vt[2]
    o = world.mean(0)
    q = np.c_[X @ e1, X @ e2]
    A = []
    for (x, y), (u, v) in zip(q, pixels):
        A += [[x, y, 1, 0, 0, 0, -u * x, -u * y, -u], [0, 0, 0, x, y, 1, -v * x, -v * y, -v]]
    Hp = np.linalg.svd(np.array(A, float))[2][-1].reshape(3, 3)
    for f in max(W, H) * np.array([0.6, 0.8, 1.0, 1.2, 1.5, 2.0, 2.6, 3.4]):
        K = np.array([[f, 0, W / 2], [0, f, H / 2], [0, 0, 1.0]])
        M = np.linalg.inv(K) @ Hp
        lam = 1 / np.linalg.norm(M[:, 0])
        for sign in (1, -1):
            r1, r2, tt = sign * lam * M[:, 0], sign * lam * M[:, 1], sign * lam * M[:, 2]
            if tt[2] <= 0:                                   # the plane in front of the camera
                continue
            Rp = np.c_[r1, r2, np.cross(r1, r2)]
            u_, _, v_ = np.linalg.svd(Rp)
            Rp = u_ @ v_                                     # the nearest rotation
            Rw = Rp @ np.array([e1, e2, np.cross(e1, e2)])   # world -> camera
            if np.linalg.det(Rw) < 0:
                continue
            t = tt - Rw @ o
            yield f, Rotation.from_matrix(Rw @ TOP_DOWN).as_rotvec(), t


def fit_camera(world, pixels, size, extent_mm, focal=None):
    """world (n, 3) mm, pixels (n, 2) -> Camera, rms residual in pixels. From straight above and,
    when the points lie on a plane, from that plane's homography too; the best fit wins. focal (px):
    then held (hold_focal)."""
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

    lo = np.r_[0.3 * f0, -1.2, -1.2, -np.pi, -np.inf, -np.inf, 1.0, -0.6]
    hi = np.r_[6.0 * f0, 1.2, 1.2, np.pi, np.inf, np.inf, np.inf, 0.6]
    best = least_squares(residual, np.r_[f0, 0, 0, 0, t0, 0.0], bounds=(lo, hi), loss="soft_l1", f_scale=3.0, max_nfev=4000)
    if np.sqrt((best.fun.reshape(-1, 2) ** 2).sum(1).mean()) > 2.0:
        wide_lo, wide_hi = lo.copy(), hi.copy()
        wide_lo[1:3], wide_hi[1:3] = -np.pi, np.pi
        for f, rv, t in plane_starts(world, pixels, size):
            p0 = np.clip(np.r_[f, rv, t, 0.0], wide_lo + 1e-9, wide_hi - 1e-9)
            r = least_squares(residual, p0, bounds=(wide_lo, wide_hi), loss="soft_l1", f_scale=3.0, max_nfev=4000)
            if r.cost < best.cost:
                best = r
    cam = Camera(best.x[0], best.x[1:4], best.x[4:7], best.x[7], size)
    res = best.fun.reshape(-1, 2)
    if focal:
        return hold_focal(cam, world, pixels, size, focal)
    return cam, float(np.sqrt((res ** 2).sum(1).mean()))


def hold_focal(cam, world, pixels, size, focal):
    """The camera refitted with its focal held (px): points on one plane seen from straight above
    cannot part focal from distance, so the free fit may end on a bound. Starts from the free fit,
    moved along its axis so the points keep their size in the photo."""
    zc = cam.to_camera(world)[:, 2].mean()
    t0 = cam.t.copy()
    t0[2] += zc * (focal / cam.f - 1)

    def residual(p):
        return (Camera(focal, p[0:3], p[3:6], p[6], size).project(world)[0] - pixels).ravel()

    r = least_squares(residual, np.r_[cam.rotvec, t0, cam.k1], loss="soft_l1", f_scale=3.0, max_nfev=4000)
    res = r.fun.reshape(-1, 2)
    return Camera(focal, r.x[0:3], r.x[3:6], r.x[6], size), float(np.sqrt((res ** 2).sum(1).mean()))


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


def ray_to_plane(camera, u, v, plane):
    """The point (x, y mm) where the ray through pixel (u, v) meets the plane z = plane(y) (a plane
    rising along y, as the case top): the lens term undone, then the ray met. For points read by
    eye on the case top (a split board's outline corners)."""
    x, y = (u - camera.W / 2) / camera.f, (v - camera.H / 2) / camera.f
    for _ in range(5):                                       # invert x * (1 + k1 r^2) by iteration
        d = 1 + camera.k1 * (x * x + y * y)
        x, y = (u - camera.W / 2) / camera.f / d, (v - camera.H / 2) / camera.f / d
    o, direction = camera.position(), camera.R.T @ np.array([x, y, 1.0])
    z0, k = plane(0.0), plane(1.0) - plane(0.0)
    t = (z0 + k * o[1] - o[2]) / (direction[2] - k * direction[1])
    p = o + t * direction
    return float(p[0]), float(p[1])
