// Numbers as the Python builder makes them, so the JavaScript twin writes the same values:
// Python's round() (correctly rounded, ties to even), numpy's round to a whole number (ties to
// even), Python's float modulo (the sign of the divisor) and math.radians (x * (pi / 180)).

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

// cos and sin as the reference GLBs got them (CPython on macOS, Apple's libm). Of the builder's
// own outline angles (rounded corners, domes) V8 differs from it by one ulp on these four, and
// neither is always correctly rounded; one ulp is enough to weld an ink outline's corner to the
// next 0.01 mm grid point. Any other angle is V8's own.
const LIBM_COS = new Map([[2.0943951023931953, -0.49999999999999983]]);
const LIBM_SIN = new Map([[3.5342917352885173, -0.38268343236508967], [3.665191429188092, -0.4999999999999998],
  [4.1887902047863905, -0.8660254037844384]]);
export const cos = (a) => LIBM_COS.get(a) ?? Math.cos(a);
export const sin = (a) => LIBM_SIN.get(a) ?? Math.sin(a);
