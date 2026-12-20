// Shepherd sidebar script (coverage): the sums behind the floor plan's Coverage colour mode.
// Pure functions with no page access, so tests/test_coverage.py can run them in node.
"use strict";
  // One signal reading as 0..1 so radios compare: 1/3 is where "weak" ends and 2/3 where "strong" starts,
  // the same limits the Signal mode colours by. cut = [strong, fair, weak] in dBm for Wi-Fi, Z-Wave and
  // Bluetooth; without it the value is a Zigbee link quality (weak under 50, strong from 100).
  const coverageNorm = (v, cut) => {
    if (typeof v !== "number" || !Number.isFinite(v)) return null;
    const span = (lo, hi, base) => base + (Math.min(Math.max((v - lo) / (hi - lo), 0), 1)) / 3;
    if (!cut) return v < 50 ? span(0, 50, 0) : v < 100 ? span(50, 100, 1 / 3) : span(100, 255, 2 / 3);
    return v < cut[2] ? span(cut[2] - 20, cut[2], 0) : v < cut[1] ? span(cut[2], cut[1], 1 / 3) : span(cut[1], cut[0], 2 / 3);
  };
  // The estimate between the placed devices: each cell is the inverse-distance weighted average of the
  // points within reach, or null when none is (a far corner stays blank rather than guessed).
  // points = [{x, y, value}] with x and y as fractions of the image (0..1); radius is a fraction of the
  // grid's long side. Returns rows of cols values, or null with fewer than `least` usable points.
  const coverageGrid = (points, cols, rows, radius, least = 3) => {
    const pts = (points || []).filter((p) => p && [p.x, p.y, p.value].every((n) => typeof n === "number" && Number.isFinite(n)));
    if (pts.length < least || !(cols >= 1) || !(rows >= 1) || !(radius > 0)) return null;
    const reach = (radius * Math.max(cols, rows)) ** 2, grid = [];
    for (let r = 0; r < rows; r++) {
      const line = [];
      for (let c = 0; c < cols; c++) {
        let sum = 0, weight = 0;
        for (const p of pts) {
          const d2 = (p.x * cols - c - 0.5) ** 2 + (p.y * rows - r - 0.5) ** 2;
          if (d2 > reach) continue;
          // The 0.25 keeps the cell a device sits in from dividing by zero and taking its value alone.
          const w = 1 / (d2 + 0.25);
          sum += w * p.value; weight += w;
        }
        line.push(weight ? sum / weight : null);
      }
      grid.push(line);
    }
    return grid;
  };
  // An inverse-distance average never goes past its inputs, so the best and worst areas are around
  // the devices with the highest and lowest value. Returns those two points, or null.
  const coverageEnds = (points) => {
    const pts = (points || []).filter((p) => p && typeof p.value === "number" && Number.isFinite(p.value));
    if (!pts.length) return null;
    return { strong: pts.reduce((a, b) => (b.value > a.value ? b : a)), weak: pts.reduce((a, b) => (b.value < a.value ? b : a)) };
  };
  // Grid size for an image: `long` cells on its longer side, the other side in proportion.
  const coverageCells = (width, height, long = 48) => {
    if (!(width > 0) || !(height > 0)) return [long, long];
    return width >= height ? [long, Math.max(1, Math.round((long * height) / width))] : [Math.max(1, Math.round((long * width) / height)), long];
  };
  // 0..1 on a red / amber / green ramp: red up to the middle of "weak", green from the middle of "strong".
  // Each colour is [r, g, b]; returns [r, g, b].
  const coverageColour = (v, red, amber, green) => {
    const k = Math.min(Math.max((v - 1 / 6) / (2 / 3), 0), 1), [a, b, f] = k < 0.5 ? [red, amber, k * 2] : [amber, green, k * 2 - 1];
    return a.map((n, i) => Math.round(n + (b[i] - n) * f));
  };
  if (typeof module === "object" && module.exports) module.exports = { coverageNorm, coverageGrid, coverageEnds, coverageCells, coverageColour };
