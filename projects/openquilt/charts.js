// Every chart on the board, as SVG text. Each takes the chart's data, the
// pixel size it has to fill and a mode:
//   tile   in the grid
//   mini   in the rail beside a hero
//   hero   the big chart of an opened tile
//   panel  the smaller charts under it
// Hero and panel charts carry axes, and data-tip rectangles for the readout.
const Charts = (() => {
  const n = v => Math.round(v * 10) / 10;
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const rect = (x, y, w, h, r, o = 1) =>
    `<rect x="${n(x)}" y="${n(y)}" width="${n(Math.max(w, 0))}" height="${n(Math.max(h, 0))}" rx="${n(Math.max(0, Math.min(r, w / 2, h / 2)))}" fill="#fff" opacity="${o}"/>`;
  const text = (x, y, s, anchor = "start", extra = "") =>
    `<text x="${n(x)}" y="${n(y)}" text-anchor="${anchor}" ${extra}>${esc(s)}</text>`;
  const rule = (x, w, y, o = .2) => `<line x1="${n(x)}" x2="${n(w)}" y1="${n(y)}" y2="${n(y)}" stroke="#fff" opacity="${o}"/>`;
  const dashed = (x, w, y) => `<line x1="${n(x)}" x2="${n(w)}" y1="${n(y)}" y2="${n(y)}" stroke="#fff" stroke-width="2" stroke-dasharray="2 7" stroke-linecap="round"/>`;
  const hit = (x, y, w, h, name, value) =>
    `<rect class="hit" x="${n(x)}" y="${n(y)}" width="${n(w)}" height="${n(h)}" data-tip="${esc(value)}" data-name="${esc(name || "")}"/>`;
  const rich = mode => mode === "hero" || mode === "panel";

  // A value in words. format: "hm" minutes as 7h 12m, "pace" seconds as 8:41.
  function say(v, d) {
    if (d.format === "hm") return `${Math.floor(v / 60)}h ${String(Math.round(v % 60)).padStart(2, "0")}m`;
    if (d.format === "pace") return `${Math.floor(v / 60)}:${String(Math.round(v % 60)).padStart(2, "0")}`;
    return v.toLocaleString("en-US", { maximumFractionDigits: 1 }) + (d.unit ? (d.unit === "%" ? "" : " ") + d.unit : "");
  }
  const clock = m => `${String(Math.floor(m / 60) % 24).padStart(2, "0")}:${String(Math.round(m) % 60).padStart(2, "0")}`;

  // Round numbers for an axis, about `want` of them inside lo..hi.
  function ticks(lo, hi, want, format) {
    const raw = (hi - lo) / want || 1, size = 10 ** Math.floor(Math.log10(raw));
    const steps = format === "hm" ? [60, 120, 180, 240] : [1, 2, 2.5, 5, 10].map(s => s * size);
    const step = steps.find(s => s >= raw) || steps[steps.length - 1], out = [];
    for (let t = Math.ceil(lo / step) * step; t <= hi + step / 1000; t += step) out.push(Math.round(t * 1000) / 1000);
    return out;
  }
  const tick = (t, format) => !t ? "0" : format === "hm" ? `${t / 60}h` : t >= 10000 ? `${t / 1000}k` : t.toLocaleString("en-US");
  const gutter = (list, format, hero) => Math.max(...list.map(t => tick(t, format).length), 1) * (hero ? 8 : 7) + 10;

  // Labels under a chart: [[index, "text"], ...] over `count` slots.
  // One that would touch its neighbor is left out, the last one always stays.
  const axis = (labels, count, x0, w, y, centered) => {
    let free = Infinity;
    return (labels || []).slice().reverse().map(([i, s]) => {
      const wide = String(s).length * 6.6, mid = x0 + (centered ? (i + .5) * (w - x0) / count : i * (w - x0) / Math.max(count - 1, 1));
      const x = Math.max(x0 + wide / 2 - (centered ? 8 : 0), Math.min(w - wide / 2, mid));
      if (x + wide / 2 > free) return "";
      free = x - wide / 2 - 3;
      return text(x, y, s, x < mid ? "end" : "middle").replace(/x="[^"]*"/, `x="${n(x < mid ? w : x)}"`);
    }).join("");
  };

  const arc = (cx, cy, r, width, from, to, o) => {
    const len = 2 * Math.PI * r;
    return `<circle cx="${n(cx)}" cy="${n(cy)}" r="${n(r)}" fill="none" stroke="#fff" stroke-opacity="${o}" stroke-width="${n(width)}" stroke-dasharray="${n((to - from) * len)} ${n(len)}" transform="rotate(${n(from * 360 - 90)} ${n(cx)} ${n(cy)})"/>`;
  };

  function bars(d, w, h, mode) {
    const hero = mode === "hero", full = rich(mode), v = d.values, foot = full && d.labels ? (hero ? 26 : 20) : 0;
    const printed = full && v.length <= 8 && !d.plain, head = printed ? (hero ? 24 : 18) : full ? 6 : 0;
    const top = Math.max(...v, d.target || 0) || 1, H = h - foot - head, y = x => head + H * (1 - x / top);
    const marks = full && !printed ? ticks(0, top, hero ? 4 : 2, d.format).filter(t => t > 0) : [];
    const x0 = marks.length ? gutter(marks, d.format, hero) : 0, slot = (w - x0) / v.length;
    const gap = Math.max(Math.min(slot * .26, hero ? 12 : 6), slot - 130);      // one lonely bar stays a bar
    let out = marks.map(t => rule(x0, w, y(t)) + text(0, y(t) + 4, tick(t, d.format))).join("");
    v.forEach((x, i) => {
      const bh = Math.max(H * x / top, full ? 3 : 2), bx = x0 + i * slot;
      out += rect(bx + gap / 2, head + H - bh, slot - gap, bh, hero ? 7 : full ? 4 : 3, .92);
      const inside = d.target && bh > 26;      // clear of the target line
      if (printed && x) out += text(bx + slot / 2, y(x) + (inside ? 18 : -6), say(x, { format: d.format }), "middle", `style="font-weight:600${inside ? ";fill:var(--c)" : ""}"`);
      if (full) out += hit(bx, 0, slot, head + H, (d.names || [])[i], say(x, d));
    });
    if (full && d.target) out += dashed(x0, w, y(d.target));
    return out + (foot ? axis(d.labels, v.length, x0, w, h - 3, true) : "");
  }

  function line(d, w, h, mode) {
    const hero = mode === "hero", full = rich(mode), foot = full && d.labels ? (hero ? 28 : 21) : 0, H = h - foot;
    const v = d.values.length > 1 ? d.values : [d.values[0], d.values[0]];      // one reading is a level line
    const edge = d.band && mode !== "mini" ? d.band : [];
    let lo = Math.min(...v, ...edge), hi = Math.max(...v, ...edge);
    const pad = (hi - lo || 1) * .14;
    lo -= edge.length ? pad * .3 : pad * (full ? .8 : 1.6);
    hi += pad;
    const marks = full ? edge.length ? edge : ticks(lo, hi, hero ? 4 : 2, d.format) : [], x0 = full ? gutter(marks, d.format, hero) : 0;
    const y = x => H - (x - lo) / (hi - lo) * H, x = i => x0 + i * (w - x0) / Math.max(v.length - 1, 1);
    const pts = v.map((p, i) => `${n(x(i))},${n(y(p))}`).join(" ");
    let out = marks.map(t => (edge.length ? "" : rule(x0, w, y(t))) + text(0, y(t) + 4, tick(t, d.format))).join("");
    if (edge.length) out += rect(x0, y(edge[1]), w - x0, y(edge[0]) - y(edge[1]), hero ? 10 : 5, .2);
    else if (mode !== "mini") out += `<polygon points="${n(x0)},${n(H)} ${pts} ${n(w)},${n(H)}" fill="#fff" opacity="${full ? .16 : .22}"/>`;
    out += `<polyline points="${pts}" fill="none" stroke="#fff" stroke-width="${hero ? 3.5 : mode === "tile" ? 3 : 2.2}" stroke-linejoin="round" stroke-linecap="round"/>`;
    if (mode !== "mini") out += `<circle cx="${n(x(v.length - 1))}" cy="${n(y(v[v.length - 1]))}" r="${hero ? 7 : full ? 4 : 5}" fill="#fff"/>`;
    if (full) {
      const slot = (w - x0) / Math.max(v.length - 1, 1);
      out += v.map((p, i) => hit(Math.max(x0, x(i) - slot / 2), 0, i && i < v.length - 1 ? slot : slot / 2, H, (d.names || [])[i], say(p, d))).join("");
    }
    return out + (foot ? axis(d.labels, v.length, x0, w, h - 3) : "");
  }

  // Bars that float between two clock times. Minutes count from d.base.
  function span(d, w, h) {
    const foot = 21, H = h - foot, all = d.pairs.flat(), lo = Math.min(...all) - 20, hi = Math.max(...all) + 20, x0 = 44;
    const slot = (w - x0) / d.pairs.length, y = m => (m - lo) / (hi - lo) * H;
    let out = "";
    for (let t = Math.ceil((lo + d.base) / 180) * 180 - d.base; t < hi; t += 180) out += rule(x0, w, y(t)) + text(0, y(t) + 4, clock(t + d.base));
    d.pairs.forEach(([a, b], i) => {
      out += rect(x0 + slot * i + slot * .22, y(a), slot * .56, y(b) - y(a), slot * .28, .92)
        + hit(x0 + slot * i, 0, slot, H, d.names[i], `${clock(a + d.base)} to ${clock(b + d.base)}`);
    });
    return out + axis(d.labels, d.pairs.length, x0, w, h - 3, true);
  }

  // Labelled progress bars: [[label, "shown", share of 1], ...]
  function rows(d, w, h) {
    const rh = h / d.rows.length, left = Math.max(...d.rows.map(r => r[0].length)) * 7 + 12, right = Math.max(...d.rows.map(r => r[1].length)) * 7.2 + 10;
    return d.rows.map(([label, shown, share], i) => {
      const cy = rh * (i + .5), full = w - left - right, bh = Math.min(rh * .5, 13);
      return text(0, cy + 4.5, label) + rect(left, cy - bh / 2, full, bh, bh / 2, .22)
        + (share > 0 ? rect(left, cy - bh / 2, Math.max(full * Math.min(share, 1), bh * .6), bh, bh / 2) : "") + text(w, cy + 4.5, shown, "end", 'style="font-weight:600"');
    }).join("");
  }

  function stages(d, w, h, mode) {
    const names = ["Awake", "REM", "Light", "Deep"], hero = mode === "hero", mini = mode === "mini";
    const left = mini ? 0 : hero ? 60 : 48, foot = hero ? 28 : 0, rh = (h - foot) / 4;
    const x = m => left + m / d.minutes * (w - left);
    let out = "";
    if (!mini) names.forEach((r, i) => { out += text(0, rh * i + rh / 2 + 5, r) + (hero && i ? rule(left, w, rh * i) : ""); });
    d.segments.forEach(([s, a, b]) => {
      const i = Math.max(names.indexOf(s), 0), inset = mini ? .8 : hero ? 6 : 2.5;
      out += rect(x(a) + .7, rh * i + inset, Math.max(x(b) - x(a) - 1.4, 2), rh - inset * 2, hero ? 8 : mini ? 2 : 4, [.65, .72, .85, 1][i]);
      if (hero) out += hit(x(a), 0, x(b) - x(a), h - foot, d.from == null ? s : `${s}, ${clock(d.from + a)} to ${clock(d.from + b)}`, `${b - a} min`);
    });
    const ends = [0, d.minutes], near = 58 * d.minutes / (w - left);
    if (foot) (d.labels || []).filter(([m]) => ends.includes(m) || m > near && m < d.minutes - near).forEach(([m, s]) => { out += text(x(m), h - 4, s, m < 20 ? "start" : m > d.minutes - 20 ? "end" : "middle"); });
    return out;
  }

  function zones(d, w, h, mode) {
    if (mode === "mini") return bars({ values: d.rows.map(r => r[1]) }, w, h, mode);
    const rh = h / d.rows.length, top = Math.max(...d.rows.map(r => r[1])) || 1, bh = Math.min(rh * .56, 14);
    return d.rows.map(([label, min], i) => {
      const cy = rh * (i + .5), full = w - 114;
      return text(0, cy + 5, label) + rect(60, cy - bh / 2, full, bh, bh / 2, .22)
        + (min ? rect(60, cy - bh / 2, Math.max(full * min / top, bh * .6), bh, bh / 2) : "") + text(w, cy + 5, `${min} min`, "end");
    }).join("");
  }

  function steps(d, w, h, mode) {
    if (mode !== "tile" || d.share == null) return bars({ ...d, plain: true }, w, h, mode);
    const r = Math.min(h / 2 - 9, w * .2), cx = r + 10, cy = h / 2, bx = cx + r + 28;
    return arc(cx, cy, r, 14, 0, 1, .26)
      + arc(cx, cy, r, 14, 0, Math.min(d.share, 1), 1).replace("<circle", '<circle stroke-linecap="round"')
      + text(cx, cy + 8, `${Math.round(d.share * 100)}%`, "middle", 'style="font-size:23px;font-weight:700"')
      + `<g transform="translate(${n(bx)} 0)">${bars(d, w - bx, h, mode)}</g>`;
  }

  function macros(d, w, h, mode) {
    if (mode === "mini") return bars({ values: d.parts.map(p => p[2]) }, w, h, mode);
    const hero = mode === "hero", size = Math.min(h, w * (hero ? .3 : .42)), th = size * .2;
    const r = size / 2 - th / 2, cx = size / 2 + 4, cy = h / 2, total = d.parts.reduce((s, p) => s + p[2], 0) || 1, op = [1, .66, .34];
    let at = 0, out = d.parts.some(p => p[2]) ? "" : arc(cx, cy, r, th, 0, 1, .26);
    d.parts.forEach((p, i) => { if (!p[2]) return; const f = p[2] / total; out += arc(cx, cy, r, th, at + .003, at + f - .003, op[i]); at += f; });
    const lx = size + 26, lh = hero ? 44 : Math.min(27, h / 3), ly = cy - lh;
    d.parts.forEach((p, i) => {
      const y = ly + i * lh;
      out += rect(lx, y - 6.5, 13, 13, 4, op[i]) + text(lx + 22, y + 5, `${p[0]} ${p[1]} g`) + (hero ? text(lx + 22, y + 21, `${Math.round(100 * p[2] / total)}% of kcal`, "start", 'opacity=".85" style="font-size:13px"') : "");
    });
    if (hero && d.days && w > 520) {
      const x = lx + 150;
      out += `<g transform="translate(${n(x)} 0)">${bars({ values: d.days.map(q => q[1]), labels: d.days.map((q, i) => [i, q[0]]), names: d.days.map(q => q[0]), unit: "kcal", target: d.target }, w - x, h, "hero")}</g>`;
    }
    return out;
  }

  function range(d, w, h, mode) {
    const full = rich(mode), hero = mode === "hero", foot = full ? (hero ? 28 : 20) : 0, head = full ? (hero ? 20 : 16) : 0, low = full ? (hero ? 22 : 17) : 0, H = h - foot - head - low;
    const all = d.pairs.flat(), pad = full ? 0 : 4, lo = Math.min(...all) - pad, hi = Math.max(...all) + pad, slot = w / d.pairs.length;
    const bw = Math.min(slot * .42, hero ? 26 : 16), y = v => head + (hi - v) / (hi - lo) * H;
    return d.pairs.map(([s, dia], i) => {
      const cx = slot * (i + .5);
      return rect(cx - bw / 2, y(s), bw, y(dia) - y(s), bw / 2, .96)
        + (full ? text(cx, y(s) - 6, s, "middle") + text(cx, y(dia) + (hero ? 19 : 14), dia, "middle") + hit(slot * i, 0, slot, h - foot, (d.names || [])[i], `${s}/${dia} mmHg`) : "");
    }).join("") + (full ? axis(d.labels, d.pairs.length, 0, w, h - 2, true) : "");
  }

  function route(d, w, h, mode) {
    const hero = mode === "hero", splits = d.splits || [];
    if (!d.points) return bars({ values: splits.map(s => s[2]), labels: splits.map((s, i) => [i, s[0]]), format: "pace" }, w, h, mode);
    const listed = hero && splits.length && w > 440, box = listed ? w * .62 : w, m = hero ? 16 : mode === "mini" ? 3 : 10;
    const xs = d.points.map(p => p[0]), ys = d.points.map(p => p[1]);
    const x0 = Math.min(...xs), y0 = Math.min(...ys), dx = Math.max(...xs) - x0 || 1, dy = Math.max(...ys) - y0 || 1;
    const k = Math.min((box - m * 2) / dx, (h - m * 2) / dy), ox = (box - dx * k) / 2, oy = (h - dy * k) / 2;
    const pt = p => `${n(ox + (p[0] - x0) * k)},${n(oy + (p[1] - y0) * k)}`;
    const path = d.points.map(pt).join(" "), sw = hero ? 5 : mode === "mini" ? 2 : 3.5, [sx, sy] = pt(d.points[0]).split(",");
    let out = (mode === "mini" ? "" : `<polyline points="${path}" fill="none" stroke="#fff" opacity=".3" stroke-width="${sw * 3.2}" stroke-linejoin="round" stroke-linecap="round"/>`)
      + `<polyline points="${path}" fill="none" stroke="#fff" stroke-width="${sw}" stroke-linejoin="round" stroke-linecap="round"/>`
      + `<circle cx="${sx}" cy="${sy}" r="${sw * 2}" fill="#fff"/>`;
    if (listed) {
      const lx = w * .68, rh = Math.min(h / splits.length, 56), slow = Math.max(...splits.map(s => s[2])), fast = Math.min(...splits.map(s => s[2])), y1 = (h - rh * splits.length) / 2;
      splits.forEach(([label, pace, sec], i) => {
        const y = y1 + rh * i + rh / 2, full = w - lx, share = 1 - .45 * (sec - fast) / (slow - fast || 1);
        if (rh > 34) out += text(lx, y - 5, label) + text(w, y - 5, pace, "end", 'style="font-weight:700"') + rect(lx, y + 3, full, 10, 5, .22) + rect(lx, y + 3, full * share, 10, 5);
        else out += text(lx, y + 5, label) + text(w, y + 5, pace, "end", 'style="font-weight:700"');
      });
    }
    return out;
  }

  // Which plates go on each side to make this weight.
  function plates(weight, unit) {
    const kg = unit === "kg", set = kg ? [25, 20, 15, 10, 5, 2.5, 1.25] : [45, 35, 25, 10, 5, 2.5], out = [];
    let side = (weight - (kg ? 20 : 45)) / 2;
    for (const p of set) while (side >= p - .01 && out.length < 8) { out.push([p, p / set[0]]); side -= p; }
    return out;
  }

  function barbell(d, w, h, mode) {
    if (mode === "mini") return bars({ values: d.history.map(x => x[1]) }, w, h, mode);
    const hero = mode === "hero", cy = h / 2, tall = h * (hero ? .86 : .74), pw = hero ? 34 : 15, gap = hero ? 6 : 4;
    let out = rect(0, cy - (hero ? 7 : 4), w, hero ? 14 : 8, 7, .5), reach = w * .36;
    plates(d.weight, d.unit).forEach(([p, size]) => {
      const ph = tall * (.4 + .6 * size);
      [w / 2 - reach, w / 2 + reach - pw].forEach(x => {
        out += rect(x, cy - ph / 2, pw, ph, hero ? 8 : 4);
        if (hero) out += `<text x="${n(x + pw / 2)}" y="${n(cy + 5)}" text-anchor="middle" style="fill:var(--c);font-weight:700">${p}</text>`;
      });
      reach -= pw + gap;
    });
    [w / 2 - reach, w / 2 + reach - pw * .55].forEach(x => { out += rect(x, cy - tall * .15, pw * .55, tall * .3, 3, .8); });
    if (hero) out += text(w / 2, cy - 22, `${d.unit === "kg" ? 20 : 45} ${d.unit} bar`, "middle");
    return out;
  }

  function breath(d, w, h, mode) {
    if (mode === "mini") return bars({ values: d.days.map(x => x[1]) }, w, h, mode);
    const hero = mode === "hero", r = Math.min(h / 2, w * (hero ? .2 : .215)), cx = r, cy = h / 2;
    let out = [[1, .18], [.75, .28], [.5, .5], [.23, 1]].map(([f, o]) => `<circle cx="${n(cx)}" cy="${n(cy)}" r="${n(r * f)}" fill="#fff" opacity="${o}"/>`).join("");
    const lx = r * 2 + (hero ? 50 : 20);
    if (hero) return out + `<g transform="translate(${n(lx)} 0)">${bars({ values: d.days.map(x => x[1]), labels: d.days.map((x, i) => [i, x[0]]), unit: "min" }, w - lx, h, "hero")}</g>`;
    const slot = (w - lx) / d.days.length, q = Math.min(slot * .38, 7.5);
    d.days.forEach(([label, min], i) => {
      const x = lx + slot * (i + .5);
      out += `<circle cx="${n(x)}" cy="${n(cy - 9)}" r="${n(q)}" fill="${min ? "#fff" : "none"}" stroke="#fff" stroke-width="1.5"/>` + text(x, cy + 18, label, "middle");
    });
    return out;
  }

  const kinds = { bars, line, span, rows, stages, zones, steps, macros, range, route, barbell, breath };
  return { draw: (d, w, h, mode) => `<svg viewBox="0 0 ${n(w)} ${n(h)}" aria-hidden="true">${(kinds[d.type] || bars)(d, w, h, mode)}</svg>`, esc };
})();
