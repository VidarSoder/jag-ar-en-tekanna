// Nelder-Mead: minimise f over a few parameters without gradients (silhouette overlap is
// a step function of the parameters, so gradients are no use).

export function nelderMead(f, x0, steps, { iterations = 200, tolerance = 1e-6 } = {}) {
  const n = x0.length;
  let simplex = [x0.slice(), ...x0.map((_, i) => { const x = x0.slice(); x[i] += steps[i]; return x; })];
  let values = simplex.map(f);
  for (let it = 0; it < iterations; it++) {
    const order = values.map((v, i) => i).sort((a, b) => values[a] - values[b]);
    simplex = order.map((i) => simplex[i]); values = order.map((i) => values[i]);
    if (Math.abs(values[n] - values[0]) < tolerance) break;
    const centroid = Array.from({ length: n }, (_, k) => simplex.slice(0, n).reduce((s, x) => s + x[k], 0) / n);
    const along = (t) => centroid.map((c, k) => c + t * (simplex[n][k] - c));
    const xr = along(-1), fr = f(xr);
    if (fr < values[0]) {
      const xe = along(-2), fe = f(xe);
      [simplex[n], values[n]] = fe < fr ? [xe, fe] : [xr, fr];
    } else if (fr < values[n - 1]) {
      [simplex[n], values[n]] = [xr, fr];
    } else {
      const xc = fr < values[n] ? along(-0.5) : along(0.5), fc = f(xc);
      if (fc < Math.min(fr, values[n])) [simplex[n], values[n]] = [xc, fc];
      else {
        for (let i = 1; i <= n; i++) { simplex[i] = simplex[i].map((v, k) => simplex[0][k] + 0.5 * (v - simplex[0][k])); values[i] = f(simplex[i]); }
      }
    }
  }
  const best = values.indexOf(Math.min(...values));
  return { x: simplex[best], value: values[best] };
}
