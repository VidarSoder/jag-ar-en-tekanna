// Numbers the way the builder has always made them (its first version was Python; the committed
// references were made by it and still match bit for bit): Python's round() (correctly rounded,
// ties to even), numpy's round (ties to even) and pairwise mean, Python's float modulo, math.radians
// (x * (pi / 180)), a correctly rounded distance (as math.dist), and sin/cos/tan as Apple's libm
// gives them where V8's differ (libm-values.js).

import { COS, SIN, TAN } from "./libm-values.js";

// round(x, digits) as Python does it: on the double's exact decimal value, a tie to the even digit.
export function pyRound(x, digits = 0) {
  if (!Number.isFinite(x)) return x;
  const exact = Math.abs(x).toFixed(100);
  const [whole, frac] = exact.split(".");
  let n = BigInt(whole + frac.slice(0, digits));
  const rest = frac.slice(digits);
  if (rest[0] > "5" || (rest[0] === "5" && (/[1-9]/.test(rest.slice(1)) || n % 2n === 1n))) n += 1n;
  let text = n.toString();
  if (digits > 0) {
    text = text.padStart(digits + 1, "0");
    text = `${text.slice(0, -digits)}.${text.slice(-digits)}`;
  }
  const value = Number(text);
  return x < 0 ? -value : value;
}

// numpy's round to a whole number (rint): ties to even.
export function roundHalfEven(v) {
  const r = Math.round(v);
  return r - v === 0.5 && r % 2 !== 0 ? r - 1 : r;
}

// a % b with the sign of b, as Python's float modulo.
export function pyMod(a, b) {
  const r = a % b;
  return r !== 0 && (r < 0) !== (b < 0) ? r + b : r;
}

const DEG = Math.PI / 180;
export const radians = (deg) => deg * DEG;

// cos, sin and tan as the Python builder got them (CPython on macOS): V8's own, except where its
// result differs by an ulp on an angle the builder makes (libm-values.js).
export const cos = (a) => COS.get(a) ?? Math.cos(a);
export const sin = (a) => SIN.get(a) ?? Math.sin(a);
export const tan = (a) => TAN.get(a) ?? Math.tan(a);

// numpy's float sum (np.add.reduce on a 1-D array): the first element, plus the rest summed
// pairwise (eight running sums in blocks of up to 128), so a mean comes out to the same last bit.
function pairwise(a, lo, n) {
  if (n < 8) {
    let s = 0;
    for (let i = lo; i < lo + n; i++) s += a[i];
    return s;
  }
  if (n <= 128) {
    const r = a.slice(lo, lo + 8);
    let i = 8;
    for (; i < n - (n % 8); i += 8) for (let j = 0; j < 8; j++) r[j] += a[lo + i + j];
    let s = ((r[0] + r[1]) + (r[2] + r[3])) + ((r[4] + r[5]) + (r[6] + r[7]));
    for (; i < n; i++) s += a[lo + i];
    return s;
  }
  let n2 = Math.trunc(n / 2);
  n2 -= n2 % 8;
  return pairwise(a, lo, n2) + pairwise(a, lo + n2, n - n2);
}
export const npMean = (a) => (a[0] + pairwise(a, 1, a.length - 1)) / a.length;

// math.dist of two points in the plane, correctly rounded as CPython's (Math.hypot is not always):
// the squares exactly (Dekker's product), their sum as a double-double, one corrected square root.
const SPLIT = 134217729;                                     // 2^27 + 1
function product(a, b) {
  const p = a * b;
  const ca = SPLIT * a, ah = ca - (ca - a), al = a - ah;
  const cb = SPLIT * b, bh = cb - (cb - b), bl = b - bh;
  return [p, ((ah * bh - p) + ah * bl + al * bh) + al * bl];
}
export function dist(p, q) {
  const dx = Math.abs(p[0] - q[0]), dy = Math.abs(p[1] - q[1]);
  const [x, xe] = product(dx, dx), [y, ye] = product(dy, dy);
  const s = x + y, se = (x - (s - (s - x))) + (y - (s - x)) + xe + ye;   // two-sum, plus the squares' tails
  const h = Math.sqrt(s + se);
  if (h === 0) return 0;
  const [hh, he] = product(h, h);
  return h + (((s - hh) - he) + se) / (2 * h);
}
