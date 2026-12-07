// Shared by rings.html and unrolled.html: the six charts, their colors, and the small pieces both pages draw.
//
// Every scale stops at a top value (hi). A value past it is drawn white and glowing (OVER), so a run,
// a race or a concert stands out instead of hiding in the top color or squashing the rest of the scale.
// Days with no data at all get a gray hatch, so a broken watch does not look like a quiet week.
const TAU = Math.PI * 2, BG = "#0b0e16", NAVY = [14, 18, 44], OVER = [255, 255, 255];

function scale(stops) {
  return v => {
    if (v <= stops[0][0]) return stops[0][1];
    for (let i = 1; i < stops.length; i++) {
      if (v <= stops[i][0]) {
        const [a, ca] = stops[i - 1], [b, cb] = stops[i], t = (v - a) / (b - a);
        return ca.map((x, k) => Math.round(x + (cb[k] - x) * t));
      }
    }
    return stops[stops.length - 1][1];
  };
}
const rgb = c => `rgb(${c[0]},${c[1]},${c[2]})`;

// One entry per chart: a title, where its data comes from ("grid" = [day][hour] values, "arcs" = one arc
// per night), the color stops, the legend ends, and the label for values past the top ("over", if any).
const CHARTS = [
  { title: "Heart rate", kind: "grid", ring: "heart", lo: 45, hi: 120, ends: ["45", "120 bpm"], over: "over 120",
    color: scale([[45, NAVY], [54, [34, 30, 98]], [64, [82, 62, 200]], [76, [150, 86, 225]], [90, [225, 88, 160]],
                  [104, [255, 100, 110]], [120, [250, 160, 50]]]) },
  { title: "Sleep", kind: "arcs", lo: 4, hi: 10, ends: ["4 h", "10 h asleep"],
    color: scale([[4, [255, 93, 115]], [5.5, [200, 90, 190]], [7, [124, 92, 255]], [8.5, [59, 130, 246]], [10, [34, 195, 181]]]) },
  { title: "Steps", kind: "grid", ring: "steps", lo: 0, hi: 3000, ends: ["0", "3,000 steps an hour"], over: "over 3,000",
    color: scale([[0, NAVY], [150, [24, 60, 110]], [600, [34, 195, 181]], [1500, [150, 200, 90]], [3000, [245, 165, 36]]]) },
  { title: "Calories burned", kind: "grid", ring: "energy", lo: 0, hi: 300, ends: ["0", "300 kcal an hour"], over: "over 300",
    color: scale([[0, NAVY], [15, [40, 28, 80]], [60, [160, 50, 120]], [140, [255, 93, 115]], [300, [255, 160, 60]]]) },
  { title: "Sound", kind: "grid", ring: "sound", lo: 45, hi: 90, ends: ["45", "90 dB"], over: "over 90",
    color: scale([[45, NAVY], [52, [20, 50, 90]], [60, [30, 120, 160]], [70, [34, 195, 181]], [90, [200, 230, 120]]]) },
  { title: "Daylight", kind: "grid", ring: "daylight", lo: 0, hi: 60, ends: ["0", "60 min in daylight"],
    color: scale([[0, NAVY], [8, [60, 40, 90]], [25, [220, 110, 70]], [45, [255, 190, 60]], [60, [255, 235, 150]]]) },
];

const hourName = h => h === 0 ? "midnight" : h === 12 ? "noon" : (h % 12) + (h < 12 ? " am" : " pm");

// null = no data, past the top = OVER, otherwise the scale color
function cellColor(c, v) { return v == null ? null : c.over && v > c.hi ? OVER : c.color(v); }

// A ring's [day][hour] grid over the whole span. rings.py starts each grid at its first day with data.
function gridOf(name) {
  const r = DATA.rings[name];
  if (!r) return null;
  const pad = Array.from({ length: r.from }, () => Array(24).fill(null));
  return pad.concat(r.grid).slice(0, DATA.days);
}

// Runs of days with no data at all: [[firstDay, lastDay], ...]
function gaps(grid) {
  const out = []; let s = -1;
  grid.forEach((row, d) => {
    const none = row.every(v => v == null);
    if (none && s < 0) s = d;
    if (!none && s >= 0) { out.push([s, d - 1]); s = -1; }
  });
  if (s >= 0) out.push([s, grid.length - 1]);
  return out;
}

// The days to hatch for one ring. A day counts as "no data" only when the ring is empty and the watch
// recorded no heart rate either. Daylight, for one, has no samples on a day spent inside, and that is
// zero minutes, not missing data.
function noData(c, grid) {
  const own = gaps(grid), heart = c.ring === "heart" ? null : gridOf("heart");
  if (!heart) return own;
  const off = new Set(gaps(heart).flatMap(([a, b]) => Array.from({ length: b - a + 1 }, (_, i) => a + i)));
  const out = [];
  for (const [a, b] of own) {
    let s = -1;
    for (let d = a; d <= b + 1; d++) {
      const both = d <= b && off.has(d);
      if (both && s < 0) s = d;
      if (!both && s >= 0) { out.push([s, d - 1]); s = -1; }
    }
  }
  return out;
}

// Sleep has no data on the days the watch had none (heart rate), or, without heart rate,
// on runs of 3 or more nights in a row with nothing recorded.
function sleepGaps() {
  const heart = gridOf("heart");
  if (heart) return gaps(heart);
  const had = new Set(DATA.nights.map(n => n.d)), out = [];
  let s = -1;
  for (let d = 0; d <= DATA.days; d++) {
    const none = d < DATA.days && !had.has(d);
    if (none && s < 0) s = d;
    if (!none && s >= 0) { if (d - s >= 3) out.push([s, d - 1]); s = -1; }
  }
  return out;
}

function hatch(ctx) {
  const p = document.createElement("canvas"); p.width = p.height = 10;
  const g = p.getContext("2d");
  g.fillStyle = "#1a1f2e"; g.fillRect(0, 0, 10, 10);
  g.strokeStyle = "#4a5068"; g.lineWidth = 2;
  g.beginPath(); g.moveTo(-2, 12); g.lineTo(12, -2); g.moveTo(-2, 2); g.lineTo(2, -2); g.moveTo(8, 12); g.lineTo(12, 8); g.stroke();
  return ctx.createPattern(p, "repeat");
}

// The white dot used in the legends
function glowDot(ctx, x, y, r) {
  ctx.save(); ctx.shadowColor = "rgba(255,255,255,0.85)"; ctx.shadowBlur = 12;
  ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(x, y, r, 0, TAU); ctx.fill(); ctx.restore();
}

// A color bar with its two ends, and the white dot for "over" when the chart has one.
// align "center" centers it on x, "right" ends it at x.
function legend(ctx, c, x, y, align = "center") {
  ctx.font = "500 20px Inter"; ctx.textBaseline = "middle";
  const bw = 260, bh = 13, gap = 14;
  const lw = ctx.measureText(c.ends[0]).width, rw = ctx.measureText(c.ends[1]).width;
  const ow = c.over ? 30 + 15 + 10 + ctx.measureText(c.over).width : 0;
  const total = lw + gap + bw + gap + rw + ow;
  let x0 = align === "center" ? x - total / 2 : x - total;
  ctx.fillStyle = "rgba(238,240,246,0.72)"; ctx.textAlign = "left";
  ctx.fillText(c.ends[0], x0, y); x0 += lw + gap;
  const g = ctx.createLinearGradient(x0, 0, x0 + bw, 0);
  for (let i = 0; i <= 20; i++) g.addColorStop(i / 20, rgb(c.color(c.lo + (c.hi - c.lo) * i / 20)));
  ctx.fillStyle = g; ctx.beginPath(); ctx.roundRect(x0, y - bh / 2, bw, bh, bh / 2); ctx.fill();
  x0 += bw + gap;
  ctx.fillStyle = "rgba(238,240,246,0.72)"; ctx.fillText(c.ends[1], x0, y); x0 += rw;
  if (c.over) {
    glowDot(ctx, x0 + 30 + 7.5, y, 7.5);
    ctx.fillStyle = "rgba(238,240,246,0.72)"; ctx.fillText(c.over, x0 + 30 + 15 + 10, y);
  }
}

// The key at the bottom: what white and the hatch mean. DATA.note, if set, explains the gap.
function footer(ctx, x, y) {
  const a = "past the top of the scale", b = "no data" + (DATA.note ? ", " + DATA.note : "");
  ctx.font = "500 22px Inter"; ctx.textBaseline = "middle"; ctx.textAlign = "left";
  const aw = ctx.measureText(a).width, bw = ctx.measureText(b).width;
  const total = 15 + 12 + aw + 44 + 34 + 12 + bw;
  let x0 = x - total / 2;
  glowDot(ctx, x0 + 7.5, y, 7.5); x0 += 15 + 12;
  ctx.fillStyle = "rgba(238,240,246,0.72)"; ctx.fillText(a, x0, y); x0 += aw + 44;
  ctx.fillStyle = hatch(ctx); ctx.fillRect(x0, y - 7.5, 34, 15); x0 += 34 + 12;
  ctx.fillStyle = "rgba(238,240,246,0.72)"; ctx.fillText(b, x0, y);
}

function saveButton(name) {
  const button = document.getElementById("save");
  if (!button) return;  // a page without the button, e.g. a screenshot
  button.onclick = () => {
    const a = document.createElement("a");
    a.download = name;
    a.href = document.getElementById("poster").toDataURL("image/png");
    a.click();
  };
}
