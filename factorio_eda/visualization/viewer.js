"use strict";
const $ = (id) => document.getElementById(id);
const scenes = JSON.parse($("scenes").textContent);
const esc = (x) =>
  String(x).replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const title = (s) =>
  String(s)
    .replaceAll(/[-_]/g, " ")
    .replace(/^./, (c) => c.toUpperCase());
const value = (s) => {
  const [a, b = 1] = String(s).split("/");
  return Number(a) / Number(b);
};
const fmt = (s) => value(s).toLocaleString("en-US", { maximumFractionDigits: 3 });
const colors = new Map(
  Object.entries({
    "iron-ore": "#8aabcc",
    "iron-plate": "#bcdaed",
    "copper-ore": "#dc835f",
    "copper-plate": "#f0ab74",
    "copper-cable": "#f6d269",
    "iron-gear-wheel": "#bcdaed",
    "automation-science-pack": "#f38186",
    "electronic-circuit": "#62dfb5",
    coal: "#a699ce",
    stone: "#dbcaae",
  }),
);
function color(s) {
  if (!s) return "#91adbd";
  if (colors.has(s)) return colors.get(s);
  for (const [grade, tint] of [
    ["uncommon", "#7bda84"],
    ["rare", "#73afff"],
    ["epic", "#cc91ff"],
    ["legendary", "#ffbd5f"],
  ]) {
    if (s.startsWith(grade + " ")) return tint;
  }
  let h = 0;
  for (const c of s) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return ["#b4a1fb", "#e095ad", "#9ddd90", "#ffb990", "#65cadf", "#bba7d7"][h % 6];
}
const graded = (m) => (m.quality && m.quality !== "normal" ? m.quality + " " + m.name : m.name);
const swatch = (name) => '<i class="swatch" style="--c:' + color(name) + '"></i>';
const indexed = (rows) => new Map(rows.map((row) => [row.id, row]));
const canvas = $("map");
let scene, mode, tab, focus, filter, edges, groups, nodes, materialNames, flowSize;
let seam = 0;
let phase = null;
let scale = 1,
  base = 1,
  ox = 0,
  oy = 0,
  drag = null,
  picks = [],
  frame = 0;
const layers = { Instances: false, Grid: true, Groups: true, Links: true, Power: true, Labels: true };
const boxCenter = (b) => [b.x + b.width / 2, b.y + b.height / 2];
const center = (id) => boxCenter(nodes.get(id).box);
const keyOf = (obj) => (obj.kind === "target" ? "target" : mode === "flow" ? "operation" : "entity");
const selected = (kind, id) => focus?.kind === kind && focus.id === id;
const visibleLinks = () => edges.filter((e) => !filter || graded(e.material) === filter);
const connected = (e, members) => members.has(e.source) || members.has(e.destination);
function activeMembers() {
  if (!focus) return null;
  if (focus.kind === "group") return new Set(groups.get(focus.id).members);
  if (focus.kind === "patch")
    return new Set(scene.entities.filter((e) => e.patch === focus.id).map((e) => e.id));
  if (focus.kind === "edge") return new Set();
  return new Set([focus.id]);
}
function selectDesign(index) {
  const previous = focus;
  const sameFrame =
    scene &&
    scene.problem.width === scenes[index].problem.width &&
    scene.problem.height === scenes[index].problem.height &&
    scene.problem.surface === scenes[index].problem.surface;
  const camera = { scale, ox, oy, mode };
  scene = scenes[index];
  phase = null;
  seam = Math.floor((scene.structure?.track?.periods ?? 0) / 2);
  focus = null;
  filter = null;
  groups = indexed(scene.groups);
  $("state").textContent =
    scene.summary.stage === "routing"
      ? "Routed"
      : scene.summary.stage === "layout"
        ? "Unrouted"
        : "Unplaced";
  $("state").className = scene.summary.stage === "routing" ? "good" : "";
  $("surface").textContent =
    title(scene.problem.surface) + " / " + title(scene.summary.profile) + " " + scene.summary.version;
  $("dims").textContent = scene.problem.width + " × " + scene.problem.height + " tiles";
  $("export").disabled = !scene.blueprint;
  $("flow").disabled = !scene.flow;
  setMode(!scene.entities.length && scene.flow ? "flow" : "layout");
  if (sameFrame && mode === "layout" && camera.mode === "layout") {
    ({ scale, ox, oy } = camera);
    if (previous?.kind === "group" && groups.has(previous.id)) focus = previous;
    if (["entity", "target"].includes(previous?.kind) && nodes.has(previous.id)) focus = previous;
    panel("inspect");
    draw();
  }
}
function setMode(next) {
  mode = next;
  focus = null;
  filter = null;
  for (const k of ["layout", "flow"]) $(k).setAttribute("aria-pressed", mode === k);
  nodes = new Map();
  if (mode === "layout") {
    for (const row of scene.entities) nodes.set(row.id, row);
    for (const t of [...scene.problem.targets, ...scene.problem.supplies])
      nodes.set(t.id, {
        ...t,
        kind: "target",
        supply: scene.problem.supplies.includes(t),
        material: graded(t),
        box: { x: t.tile[0], y: t.tile[1], width: 1, height: 1 },
      });
    edges = scene.entities.length ? scene.transfers : [];
  } else {
    const cols = [];
    const byMachine = layers.Instances && !!scene.instances;
    for (const row of byMachine ? scene.instances : scene.flow.nodes)
      (cols[row.column] ??= []).push(row);
    const rows = Math.max(...cols.map((c) => c.length));
    flowSize = [cols.length * 216 - 56, rows * 108 + 20];
    cols.forEach((c, i) =>
      c.forEach((n, j) =>
        nodes.set(n.id, {
          ...n,
          box: { x: i * 216, y: (rows / c.length) * (j + 0.5) * 108 - 24, width: 160, height: 68 },
        }),
      ),
    );
    edges = byMachine ? scene.transfers : scene.flow.links;
  }
  materialNames = [...new Set(edges.map((e) => graded(e.material)))];
  $("layers").replaceChildren();
  for (const k of mode === "flow"
    ? ["Instances", "Links"]
    : ["Grid", "Groups", "Links", "Power", "Labels"]) {
    if (
      (k === "Instances" && !scene.instances) ||
      (k === "Power" && !scene.wires.length) ||
      (k === "Groups" && !scene.groups.length) ||
      (k === "Links" && !edges.length)
    )
      continue;
    let label = document.createElement("label"),
      input = document.createElement("input");
    input.type = "checkbox";
    input.id = "layer-" + k;
    input.checked = layers[k];
    input.onchange = () => {
      layers[k] = input.checked;
      if (k === "Instances") setMode("flow");
      else draw();
    };
    label.append(
      input,
      k === "Links" ? (mode === "flow" ? "Links" : scene.paths.length ? "Routes" : "Nets") : k,
    );
    $("layers").append(label);
  }
  legend();
  panel("inspect");
  fit();
}
function legend() {
  $("legend").replaceChildren();
  if (!materialNames.length) {
    $("legend").textContent = "Map constraints · No placed connections";
    return;
  }
  for (const name of [null, ...materialNames]) {
    const button = document.createElement("button");
    button.innerHTML = name ? swatch(name) + esc(title(name)) : "All materials";
    button.setAttribute("aria-pressed", name === filter);
    button.onclick = () => {
      filter = filter === name ? null : name;
      focus = null;
      legend();
      panel("inspect");
      draw();
    };
    $("legend").append(button);
  }
}
function size() {
  return mode === "flow" ? flowSize : [scene.problem.width, scene.problem.height];
}
function fit() {
  const [w, h] = size(),
    width = canvas.clientWidth,
    height = canvas.clientHeight;
  const margin = Math.min(scene.structure ? 60 : 48, width * 0.065, height * 0.12);
  const side = mode === "layout" && scene.structure && width >= 670 ? 112 : margin;
  base = scale = Math.max(0.001, Math.min((width - 2 * side) / w, (height - 2 * margin) / h));
  ox = (width - w * scale) / 2;
  oy = (height - h * scale) / 2;
  draw();
}
function zoom(factor, x = canvas.clientWidth / 2, y = canvas.clientHeight / 2) {
  const next = Math.max(base * 0.3, Math.min(base * 24, scale * factor));
  ox = x - ((x - ox) * next) / scale;
  oy = y - ((y - oy) * next) / scale;
  scale = next;
  draw();
}
function pick(kind, id, tip) {
  picks.push({ kind, id, tip });
  return ' data-pick="' + (picks.length - 1) + '" ';
}
function choose(kind, id) {
  focus = selected(kind, id) ? null : { kind, id };
  if (focus?.kind === "edge") {
    layers.Links = true;
    $("layer-Links").checked = true;
  }
  if (focus?.kind === "edge" && filter && graded(edges.find((e) => e.id === id).material) !== filter) {
    filter = null;
    legend();
  }
  panel("inspect");
  draw();
}
function aim(b) {
  const [x, y] = boxCenter(b);
  scale = Math.min(base * 12, canvas.clientWidth / (b.width + 8), canvas.clientHeight / (b.height + 8));
  ox = canvas.clientWidth / 2 - x * scale;
  oy = canvas.clientHeight / 2 - y * scale;
  draw();
}
function text(x, y, s, c = "#afbfce", px = 11, anchor = "middle") {
  return `<text transform="translate(${x} ${y}) scale(${1 / scale})" fill="${c}" font-size="${px}" text-anchor="${anchor}" dominant-baseline="middle" stroke="#0c1218" stroke-width="3" paint-order="stroke">${esc(s)}</text>`;
}
function rect(b, attrs = "") {
  return (
    '<rect x="' +
    b.x +
    '" y="' +
    b.y +
    '" width="' +
    b.width +
    '" height="' +
    b.height +
    '" ' +
    attrs +
    "/>"
  );
}
function baseMap() {
  const [w, h] = size();
  let s =
    '<defs><pattern id="small" width="1" height="1" patternUnits="userSpaceOnUse"><path d="M0 1V0H1" stroke="#2b3946" stroke-width=".72" fill="none"/></pattern>' +
    '<pattern id="large" width="8" height="8" patternUnits="userSpaceOnUse"><path d="M0 8V0H8" stroke="#3e5060" stroke-width=".95" fill="none"/><path d="M0 .32V0H.32" stroke="#647c8e" fill="none"/></pattern>' +
    '<pattern id="keepout" width=".9" height=".9" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path d="M0 0V.9" stroke="#9c5956" stroke-width="2"/></pattern></defs>';
  const box = { x: 0, y: 0, width: w, height: h };
  s += rect(box, 'fill="#111a22" stroke="#3c4f5c"');
  if (layers.Grid) {
    if (scale > 5) s += rect(box, 'fill="url(#small)"');
    s += rect(box, 'fill="url(#large)"');
    const step = Math.max(8, 8 * Math.ceil(55 / (8 * scale)));
    for (let x = 0; x <= w; x += step) s += text(x, -13 / scale, x, "#72889a", 10);
    for (let y = 0; y <= h; y += step) s += text(-10 / scale, y, y, "#72889a", 10, "end");
  }
  for (const b of scene.problem.blocked)
    s += rect(b, 'fill="#3b272c" stroke="#995e5a"') + rect(b, 'fill="url(#keepout)"');
  for (const p of scene.problem.patches) {
    const b = p.area,
      c = color(p.resource);
    s +=
      "<g " +
      pick("patch", p.id, title(p.resource) + "\nSupply limit  " + fmt(p.max_per_minute) + "/min") +
      ">" +
      rect(
        b,
        'fill="' +
          c +
          '" fill-opacity=".13" stroke="' +
          c +
          '" stroke-opacity=".6" stroke-dasharray="4 3" class="shell"',
      );
    // Irregular, deterministic grains remain legible under the machine footprints.
    let dots = "",
      seed = 29;
    const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    for (let j = 0; j < Math.min(2200, b.width * b.height * 2); j++) {
      const x = b.x + 0.18 + rand() * (b.width - 0.36),
        y = b.y + 0.18 + rand() * (b.height - 0.36),
        r = 0.055 + rand() * 0.15;
      dots +=
        "M" +
        x.toFixed(2) +
        " " +
        (y - r).toFixed(2) +
        "l" +
        r +
        " " +
        r +
        " -" +
        r +
        " " +
        r +
        " -" +
        r +
        " -" +
        r +
        "Z";
    }
    s += '<path fill="' + c + '" opacity=".34" d="' + dots + '"/></g>';
    if (layers.Labels) s += text(b.x, b.y - 9 / scale, title(p.resource), c, 11, "start");
  }
  if (layers.Groups)
    for (const g of scene.groups) {
      const b = g.box,
        pad = 0.65,
        sel = selected("group", g.id),
        c = sel ? "#87f6d4" : "#8296ab";
      s +=
        "<g " +
        pick("group", g.id, title(g.id) + " · " + g.members.length + " entities") +
        ">" +
        rect(
          { x: b.x - pad, y: b.y - pad, width: b.width + 2 * pad, height: b.height + 2 * pad },
          'fill="none" stroke="' +
            c +
            '" class="shell" stroke-opacity="' +
            (sel ? 1 : 0.58) +
            '" stroke-dasharray="5 4" stroke-width="' +
            (sel ? 2 : 1) +
            '" pointer-events="stroke"',
        ) +
        "</g>";
      if (layers.Labels && g.parent && b.width * scale >= g.id.length * 7 + 8)
        s += text(b.x + b.width / 2, b.y + b.height + pad + 11 / scale, title(g.id), c, 11);
    }
  return s;
}

// Original schematic glyphs in a local 24-unit coordinate system.
const glyphs = {
  "mining-drill": '<path d="M4 6h16M7 6v4l10 2v3L7 13v3l5 4 5-3M12 3v3"/>',
  furnace: '<path d="M4 19V8l3-4h10l3 4v11zM4 9h16M8 15h8m-8 3h8"/>',
  "assembling-machine":
    '<circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/><path d="M12 3v3m0 12v3M3 12h3m12 0h3M5 5l3 3m8 8 3 3M5 19l3-3m8-8 3-3"/>',
  "long-handed-inserter": '<path d="M12 2v19M7 16l5 6 5-6M6 3h12M6 7h12"/>',
  inserter: '<path d="M12 4v14M7 14l5 6 5-6M6 5h12"/>',
  "transport-belt": '<path d="m5 13 7-7 7 7M5 20l7-7 7 7"/>',
  splitter: '<path d="M8 21V11L4 7V3m-3 3 3-3 3 3M16 21V11l4-4V3m-3 3 3-3 3 3M8 12h8"/>',
  "underground-belt": '<path d="M4 19V5h16v14M7 14l5-5 5 5m-5-5v11"/>',
  "electric-pole": '<path d="M14 2 5 14h6l-1 8 9-12h-6Z"/>',
  pipe: '<path d="M9 3v18m6-18v18M5 6h14M5 18h14"/>',
  circuit: '<path d="M6 6h12v12H6zM3 9h3m-3 6h3M18 9h3m-3 6h3M9 3v3m6-3v3M9 18v3m6-3v3M10 10h4v4h-4z"/>',
  cable:
    '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><path d="M12 8h8l1-3M4 17l-2 3"/>',
  other: '<path d="M4 4h16v16H4zM8 8h8v8H8z"/>',
};
function symbol(kind, material, x, y, width, turns = 0) {
  const glyph =
    material === "electronic-circuit" ? "circuit" : material === "copper-cable" ? "cable" : kind;
  return (
    '<g transform="translate(' +
    x +
    " " +
    y +
    ") rotate(" +
    turns * 90 +
    ") scale(" +
    width / 24 +
    ') translate(-12 -12)" fill="none" stroke="currentColor" stroke-width="' +
    Math.min(2, Math.max(0.85, (width * scale) / 15)) +
    '" stroke-linejoin="round" stroke-linecap="round">' +
    (glyphs[glyph] || glyphs.other) +
    "</g>"
  );
}
// Pack the labels on each horizontal boundary in screen coordinates. A narrow
// array can have adjacent inputs and outputs whose full labels are wider than the cell.
function portLabel(item) {
  const name = title(graded({ name: item.material || item.name, quality: item.quality }));
  return name + " · " + fmt(item.per_minute) + "/min" + (item.lane ? " · " + title(item.lane) : "");
}
function portLabels() {
  const positions = new Map();
  for (const side of [0, 2]) {
    const items = scene.structure.ports
      .filter((p) => (p.direction + (p.side === "in" ? 2 : 0)) % 4 === side)
      .sort((a, b) => a.tile[0] - b.tile[0])
      .map((p) => ({
        id: p.id,
        x: ox + (p.tile[0] + 0.5) * scale,
        name: portLabel(p),
      }));
    const total = items.reduce((sum, p) => sum + p.name.length * 7 + 15, 0);
    let next = 10;
    for (const p of items) {
      if (total > canvas.clientWidth - 20) p.name = title(p.id);
      p.half = p.name.length * 3.5 + 7;
      p.x = Math.max(p.x, next + p.half);
      next = p.x + p.half;
    }
    next = canvas.clientWidth - 10;
    for (const p of items.reverse()) {
      p.x = Math.min(p.x, next - p.half);
      next = p.x - p.half;
      positions.set(p.id, { x: (p.x - ox) / scale, name: p.name });
    }
  }
  return positions;
}
function equipment(e, faded, labels) {
  const b = e.box,
    [x, y] = boxCenter(b),
    w = Math.min(b.width, b.height),
    chosen = selected(keyOf(e), e.id);
  const c =
    e.kind === "electric-pole"
      ? "#f6da78"
      : color(e.carrying && layers.Links ? graded(e.carrying) : e.material);
  let g =
    '<g style="color:' +
    c +
    '" ' +
    pick(
      keyOf(e),
      e.id,
      title(e.id) +
        "\n" +
        (e.kind === "target"
          ? title(graded(e)) + " · " + fmt(e.per_minute) + "/min"
          : title(e.prototype)),
    ) +
    ' class="' +
    (faded ? "muted" : "") +
    '">';
  if (e.kind === "target") {
    const r = 8 / scale;
    const entry = scene.structure?.ports.find((p) => p.id === e.id);
    if (entry) {
      const axis = (entry.direction + 1) % 2;
      const dir = (e.supply ? -1 : 1) * ([1, 2].includes(entry.direction) ? 1 : -1);
      const offset = entry.lane
        ? (entry.lane === "left" ? -1 : 1) *
          ([0, 1].includes(entry.direction) ? 1 : -1) *
          Math.max(0.2, 9 / scale)
        : 0;
      const px = axis === 0 ? (dir < 0 ? 0 : scene.problem.width) : x + offset;
      const py = axis === 1 ? (dir < 0 ? 0 : scene.problem.height) : y + offset;
      const ax = px + (axis === 0 ? (dir * 14) / scale : 0),
        ay = py + (axis === 1 ? (dir * 14) / scale : 0);
      g +=
        '<path stroke="' +
        c +
        '" stroke-width="1.4" stroke-dasharray="3 2" fill="none" d="M' +
        x +
        " " +
        y +
        " L" +
        ax +
        " " +
        ay +
        '"/>';
      g +=
        '<circle class="shell" cx="' +
        ax +
        '" cy="' +
        ay +
        '" r="' +
        5 / scale +
        '" fill="' +
        c +
        '" stroke="#13212c"/>';
      if (layers.Labels) {
        const label = portLabel(e);
        const small = canvas.clientWidth < 670;
        const name =
          small ||
          (axis === 0 && (canvas.clientWidth - scene.problem.width * scale) / 2 < label.length * 7 + 26)
            ? title(e.id)
            : label;
        if (axis === 1) {
          const placed = labels.get(e.id);
          const ly = ay + (dir * 23) / scale;
          if (Math.abs(placed.x - ax) * scale > 6)
            g += `<path d="M${ax} ${ay} L${placed.x} ${ly - (dir * 8) / scale}" stroke="${c}" opacity=".6"/>`;
          g += text(placed.x, ly, placed.name, c, 11);
        } else if (!small) {
          g += text(ax + (dir * 10) / scale, ay, name, c, 11, dir < 0 ? "end" : "start");
        }
      }
      return g + "</g>";
    }
    g +=
      '<path class="shell" fill="#0e2e29" stroke="' +
      c +
      '" stroke-width="2" d="M' +
      x +
      " " +
      (y - r) +
      "l" +
      r +
      " " +
      r +
      " -" +
      r +
      " " +
      r +
      " -" +
      r +
      " -" +
      r +
      'Z"/>';
    if (layers.Labels) {
      const label = title(e.id) + " · " + fmt(e.per_minute) + "/min";
      const left = (scene.problem.width - x) * scale < label.length * 7 + 15;
      g += text(
        x + (left ? -1.5 : 1.5) * r,
        y + (left ? (y > 1 ? -1 : 1) * (0.5 + 13 / scale) : 0),
        label,
        c,
        11,
        left ? "end" : "start",
      );
    }
  } else {
    const inset = Math.min(0.09, w * 0.05);
    const shape = {
      x: b.x + inset,
      y: b.y + inset,
      width: b.width - inset * 2,
      height: b.height - inset * 2,
    };
    g += rect(
      shape,
      'rx="' +
        w * 0.1 +
        '" fill="#111b23" stroke="' +
        (chosen ? "#fff" : c) +
        '" stroke-width="' +
        (chosen ? 2.5 : 1.15) +
        '" class="shell"',
    );
    g += rect(shape, 'rx="' + w * 0.1 + '" fill="' + c + '" fill-opacity=".17"');
    const caption = layers.Labels && e.operation && w * scale > 75;
    g += symbol(
      e.prototype === "long-handed-inserter" ? e.prototype : e.kind,
      e.material,
      x,
      y - (caption ? 6 / scale : 0),
      (e.kind === "splitter" ? Math.min(b.width, b.height) : w) * (caption ? 0.68 : 0.85),
      e.turns,
    );
    if (layers.Links && e.lanes && Object.keys(e.lanes).length === 2) {
      g += `<g transform="translate(${x} ${y}) rotate(${e.turns * 90})">`;
      for (const [side, mat] of Object.entries(e.lanes)) {
        g += `<rect x="${side === "left" ? -0.405 : 0.315}" y="-.375" width=".09" height=".75" rx=".025" fill="${color(graded(mat))}"/>`;
      }
      g += "</g>";
    }
    if (caption) {
      const length = Math.floor((w * scale - 10) / 6.3);
      const label = e.id.length > length ? e.id.slice(0, length - 2) + "…" + e.id.slice(-1) : e.id;
      g += text(x, b.y + b.height - 12 / scale, label, c, 10);
    }
    if (e.filters)
      g += '<circle fill="' + c + '" cx="' + (x + 0.3) + '" cy="' + (y - 0.3) + '" r=".08"/>';

    if (e.kind === "mining-drill") {
      g +=
        '<path fill="' +
        c +
        '" transform="translate(' +
        x +
        " " +
        y +
        ") rotate(" +
        90 * e.turns +
        ')" d="M-.35 -1.4h.7L0 -1.85Z"/>';
    }
  }
  return g + "</g>";
}
function flowNode(n, faded) {
  const b = n.box,
    c = color(graded({ name: n.material, quality: n.quality })),
    name = title(
      graded({
        name: n.kind === "target" ? n.material : n.label,
        quality: n.kind === "machine" ? "normal" : n.quality,
      }),
    );
  const detail =
    n.kind === "target"
      ? (n.supply ? "Supply · " : "Output · ") + n.id.slice(0, 11)
      : n.kind === "machine"
        ? title(n.prototype).slice(0, 20)
        : n.kind === "pool"
          ? "Material pool"
          : n.members.length
            ? n.members.length + (n.members.length === 1 ? " machine" : " machines")
            : "Operation";
  const rate = n.rate ? fmt(n.rate) + (n.kind === "target" ? "/min" : " cycles/min") : "";
  return (
    "<g " +
    pick(keyOf(n), n.id, name + "\n" + detail + "  " + rate) +
    ' class="' +
    (faded ? "muted" : "") +
    '" transform="translate(' +
    b.x +
    " " +
    b.y +
    ')">' +
    '<rect class="shell" width="160" height="68" fill="#1b2630" rx="6" stroke="' +
    (selected(keyOf(n), n.id) ? "white" : c) +
    '" stroke-width="1.6"/>' +
    '<rect x="10" y="12" width="7" height="7" fill="' +
    c +
    '" rx="1"/>' +
    '<text x="24" y="20" font-size="' +
    (name.length > 17 ? 9.5 : 12) +
    '" fill="' +
    c +
    '">' +
    esc(name.length > 22 ? name.slice(0, 21) + "…" : name) +
    "</text>" +
    '<text x="10" y="39" font-size="12" fill="#a1b4c0">' +
    esc(detail) +
    "</text>" +
    '<text x="10" y="56" font-size="13" fill="#f3f5f6">' +
    esc(rate) +
    "</text></g>"
  );
}
function link(e, route, faded) {
  let [x, y] = center(e.source),
    [u, v] = center(e.destination);
  if (mode === "flow") {
    x += 80;
    u -= 80;
  }
  const c = color(graded(e.material)),
    chosen = selected("edge", e.id);
  let d = "M" + x + " " + y,
    arrow = "";
  if (mode === "flow" && e.source === e.destination) {
    const top = y - 49;
    d += "h12V" + top + "H" + (u - 12) + "V" + v + "H" + u;
    arrow =
      '<path d="M4 -4 -2 0 4 4" transform="translate(' +
      (x + u) / 2 +
      " " +
      top +
      ") scale(" +
      1 / scale +
      ')" stroke="' +
      c +
      '" stroke-width="1.5" fill="none"/>';
  } else if (route) {
    for (const id of route.via) d += " L" + center(id).join(" ");
    d += " L" + u + " " + v;
  } else if (mode === "flow" && nodes.get(e.destination).column - nodes.get(e.source).column !== 1) {
    // Long connections bypass intermediate columns. A feedback edge uses the same
    // outside track to return to the left side of its strongly connected component.
    const track = (y + v) / 2 < flowSize[1] / 2 ? 4 : flowSize[1] - 4;
    d += " H" + (x + 16) + " V" + track + " H" + (u - 16) + " V" + v + " H" + u;
    const dir = u > x ? 1 : -1;
    arrow =
      '<path d="M-4 -4 2 0 -4 4" transform="translate(' +
      (x + u) / 2 +
      " " +
      track +
      ") scale(" +
      dir / scale +
      " " +
      1 / scale +
      ')" stroke="' +
      c +
      '" stroke-width="2" fill="none"/>';
  } else {
    const sign = mode === "flow" ? 1 : Math.sign(u - x) || 1,
      bend =
        mode === "flow" ? Math.max(28, Math.abs(u - x) * 0.42) : Math.min(12, Math.abs(u - x) * 0.38);
    const a = x + sign * bend,
      b = u - sign * bend;
    d += " C" + a + " " + y + " " + b + " " + v + " " + u + " " + v;
    const ang = (Math.atan2(v - y, u - x - sign * bend) * 180) / Math.PI;
    if (Math.hypot(x - u, y - v) * scale > (mode === "flow" ? 14 : 55))
      arrow =
        '<path d="M-3 -3 2 0 -3 3" transform="translate(' +
        (x + u) / 2 +
        " " +
        (y + v) / 2 +
        ") rotate(" +
        ang +
        ") scale(" +
        1 / scale +
        ')" stroke="' +
        c +
        '" stroke-width="1.5" fill="none"/>';
  }
  const rate = route?.per_minute || e.per_minute;
  const isTunnel = route?.via.some((id) => nodes.get(id).underground === "input");
  const width = chosen ? 3.5 : route ? 3 : Math.min(2.5, 0.95 + Math.sqrt(value(rate)) * 0.115);
  return (
    "<g " +
    pick(
      "edge",
      e.id,
      title(graded(e.material)) + " · " + fmt(rate) + "/min\n" + e.source + " → " + e.destination,
    ) +
    ' opacity="' +
    (faded ? 0.09 : chosen ? 1 : 0.84) +
    '">' +
    '<path class="hit" d="' +
    d +
    '" fill="none"/><path class="link" d="' +
    d +
    '" ' +
    (isTunnel ? 'stroke-dasharray="5 3"' : "") +
    ' fill="none" stroke="' +
    c +
    '" stroke-width="' +
    width +
    '" stroke-linejoin="round" stroke-opacity="' +
    (chosen || route ? 1 : 0.8) +
    '"/>' +
    arrow +
    "</g>"
  );
}
function draw() {
  picks = [];
  $("tooltip").hidden = true;
  $("zoom").textContent = Math.round((scale / base) * 100) + "%";
  const members = activeMembers(),
    related = new Set(members || []),
    visible = visibleLinks();
  const highlighted = new Set();
  for (const e of visible) {
    if (!members || connected(e, members) || selected("edge", e.id)) {
      highlighted.add(e.id);
      related.add(e.source);
      related.add(e.destination);
    }
  }
  const routes = mode === "layout" ? scene.paths : [];
  if (routes.length && members)
    for (const route of routes) {
      if (route.via.some((id) => members.has(id))) {
        highlighted.add(route.transfer);
        const e = visible.find((e) => e.id === route.transfer);
        if (e) {
          related.add(e.source);
          related.add(e.destination);
        }
      }
    }
  let s = '<g transform="translate(' + ox + " " + oy + ") scale(" + scale + ')">';
  if (mode === "layout") {
    s += baseMap();
    if (layers.Power)
      for (const wire of scene.wires) {
        s +=
          '<path stroke="#e8c275" stroke-width="1.6" fill="none" d="M' +
          center(wire.a).join(" ") +
          " L" +
          center(wire.b).join(" ") +
          '"/>';
      }
  }
  const drawn = [];
  if (routes.length) {
    const byID = indexed(visible);
    for (const route of routes) {
      const e = byID.get(route.transfer);
      if (!e) continue;
      if (highlighted.has(e.id)) for (const id of route.via) related.add(id);
      drawn.push([e, route]);
    }
  } else for (const e of visible) drawn.push([e, null]);
  if (layers.Links)
    for (const [e, r] of drawn.sort(
      (a, b) => Number(highlighted.has(a[0].id)) - Number(highlighted.has(b[0].id)),
    )) {
      s += link(e, r, !highlighted.has(e.id));
    }
  const labels = scene.structure && layers.Labels && mode === "layout" ? portLabels() : null;
  for (const n of nodes.values()) {
    const faded = (focus || filter) && !related.has(n.id) && n.material !== filter;
    s += mode === "flow" ? flowNode(n, faded) : equipment(n, faded, labels);
  }
  const track = scene.structure?.track;
  if (mode === "layout" && phase !== null && scene.structure?.periodic && !focus && tab === "inspect") {
    const sites = periodicSites(scene.structure);
    const tint = phaseColors[phase];
    for (const [i, site] of sites.entries()) {
      if (site !== phase) continue;
      const b = scene.groups[i].box;
      s += rect(b, 'fill="'+tint+'" fill-opacity=".1" stroke="'+tint+'" stroke-width="2.2" pointer-events="none"');
    }
  }
  if (mode === "layout" && track && layers.Groups && !focus && tab === "inspect") {
    const height = scene.problem.height;
    for (let j = 0; j <= track.periods; j++) {
      const x = j * track.period, active = j === seam;
      const col = active ? "#74e0bf" : "#a0afbd";
      const extent = 10 / scale;
      s += '<path pointer-events="none" d="M' + x + ' ' + -extent + 'V' + (height + extent) +
        '" stroke="' + col + '" stroke-width="' + (active ? 2.5 : 1) +
        '" stroke-opacity="' + (active ? 1 : 0.6) +
        '" stroke-dasharray="' + (active ? "none" : "3 4") + '"/>';
      if (layers.Labels && (active || track.period * scale > 32))
        s += text(x, height + 21 / scale, j, col, 11);
    }
  }
  canvas.innerHTML = s + "</g>";
}
function block(heading, content) {
  return '<div class="block">' + (heading ? "<h3>" + esc(heading) + "</h3>" : "") + content + "</div>";
}
function pair(k, v) {
  return '<div class="pair"><span>' + esc(k) + "</span><b>" + esc(v) + "</b></div>";
}
let actions = [];
function button(content, fn, cls = "row", extra = "") {
  const id = actions.push(fn) - 1;
  return (
    '<button type="button" class="' +
    cls +
    '" data-action="' +
    id +
    '" ' +
    extra +
    ">" +
    content +
    "</button>"
  );
}
$("panel").onclick = (ev) => {
  const b = ev.target.closest("[data-action]");
  if (b) actions[Number(b.dataset.action)]();
};
function row(name, metric, cb, icon = "", sub = "") {
  return button(
    icon +
      '<span class="name">' +
      esc(name) +
      (sub ? "<small>" + esc(sub) + "</small>" : "") +
      '</span><span class="value">' +
      esc(metric) +
      '</span><span class="arrow">›</span>',
    cb,
  );
}
function linkRow(e) {
  return row(
    title(graded(e.material)),
    fmt(e.per_minute) + "/min",
    () => choose("edge", e.id),
    swatch(graded(e.material)),
    e.source + " → " + e.destination,
  );
}
function nameRow(n) {
  return row(
    n.id,
    n.kind === "target" ? fmt(n.per_minute || n.rate) + "/min" : "",
    () => choose(keyOf(n), n.id),
    swatch(n.material),
    title(n.prototype || n.label || n.name),
  );
}
function groupRow(g) {
  return row(
    title(g.id),
    String(g.members.length),
    () => choose("group", g.id),
    '<span class="icon">⊞</span>',
  );
}
function measurements() {
  const v = scene.verification;
  if (!v) return "";
  let body = pair("Entities built", String(v.built));
  if (v.mode === "throughput") {
    for (const t of v.targets) body += pair(t.id + " · measured", fmt(t.measured_per_minute) + "/min");
    for (const t of v.targets) body += pair(t.id + " · window counts", t.counts.join(" / "));
    for (const p of v.supplies)
      body += pair(title(p.id.split("@")[0]) + " · drawn", fmt(p.measured_per_minute) + "/min");
    body +=
      '<p class="subtitle">' +
      v.windows +
      " × " +
      fmt(v.window_ticks / 60) +
      " s after " +
      fmt(v.warmup_ticks / 60) +
      " s warmup</p>";
  } else body += '<p class="subtitle">Placement checked. Throughput untested.</p>';
  return block(
    "Factorio " + v.engine,
    '<strong class="' +
      (v.passed ? "good" : "bad") +
      '">' +
      (v.passed
        ? v.mode === "throughput"
          ? "Throughput passed"
          : "Placement passed"
        : "Throughput failed") +
      "</strong>" +
      body,
  );
}
function seamLoads(track) {
  let content = "";
  for (const rail of track.rails) {
    for (const [side, data] of Object.entries(rail.lanes)) {
      const item = graded({name: data.material, quality: data.quality});
      const rate = value(data.seams_per_minute[seam]);
      const percent = rate / value(track.lane_capacity_per_minute) * 100;
      content += pair("Y " + rail.y + " · " + title(side) + " · " + title(item), fmt(rate) + "/min");
      content += '<div class="seam-meter"><div style="width:' + percent +
        '%;background:' + color(item) + '"></div></div>';
    }
  }
  return content;
}
function trackPanel(track) {
  return block("Production track",
    pair("Repeat", track.period + " × " + track.height + " · " + track.tiles_per_period + " tiles") +
    pair("Parallel tracks", track.parallel) +
    pair("Rows per track", track.banks) +
    pair("Repeats per track", track.periods) +
    (track.empty_slots ? pair("Unused unit slots", track.empty_slots) : "") +
    pair("Belt limit", track.full_period_capacity_bound + " full repeats") +
    pair("Capacity per lane", fmt(track.lane_capacity_per_minute) + "/min") +
    '<label class="seam-label" for="seam">Planned flow at seam <output id="seam-number">' +
    seam + '</output></label><input type="range" id="seam" min="0" max="' +
    track.periods + '" step="1" value="' + seam + '"><div id="seam-loads">' + seamLoads(track) + '</div>');
}
$("panel").addEventListener("input", (event) => {
  if (event.target.id !== "seam") return;
  seam = event.target.valueAsNumber;
  $("seam-number").textContent = seam;
  $("seam-loads").innerHTML = seamLoads(scene.structure.track);
  draw();
});
const phaseColors = ["#74e0bf", "#ffbc70", "#ac9bff", "#70caff"];
function periodicSites(cell) {
  const p = cell.periodic;
  const across = cell.mirror_x ? 2 : 1;
  const down = cell.mirror_y || p.stagger ? 2 : 1;
  return p.row_lengths.flatMap((n, row) =>
    Array.from({length: n}, (_, col) => (row % down) * across + (col % across)));
}
function periodicPanel(cell) {
  const p = cell.periodic, sites = periodicSites(cell);
  const actions = p.basis.map((_, i) => {
    const count = sites.filter(site => site === i).length;
    if (!count) return "";
    const label = String.fromCharCode(65 + i);
    return button('<i class="swatch" style="--c:' + phaseColors[i] + '"></i>' + label + " × " + count, () => {
      phase = phase === i ? null : i;
      for (const b of document.querySelectorAll(".phase-choice"))
        b.setAttribute("aria-pressed", Number(b.dataset.site) === phase);
      draw();
    }, "phase-choice", 'data-site="'+i+'" aria-pressed="'+(phase === i)+'" aria-label="Highlight site '+label+'"');
  });
  const rows = p.row_lengths;
  const lengths = rows.length <= 5 ? rows.join(" + ") : Math.max(...rows) + " max · " + rows.length + " rows";
  const changes = [...new Set(p.reach_changes.map(c => title(c.material) + " " + c.from + " → " + c.to))];
  return block("Periodic layout",
    pair("Units by row", lengths) +
    pair("Translation period", p.vectors[0][0] + " × " + p.vectors[1][1] + " tiles") +
    (p.stagger ? pair("Odd row offset", p.stagger + " tile") : "") +
    pair("Belt terminals", cell.terminal_tiles) +
    (changes.length ? '<p class="phase-changes">Inserter reach on reflection<br>' + changes.map(esc).join(" · ") + "</p>" : "") +
    '<div class="phase-choices" role="group" aria-label="Highlight repeated sites">' + actions.join("") + '</div>');
}
function composedPanel(cell) {
  const b = cell.block;
  let html = measurements();
  const groupNames = new Map(scene.entities.filter(n => n.operation).map(n => [n.id, n.operation]));
  const children = b.children.map((child,i) => {
    const ops = [...new Set(child.machines.map(mid => groupNames.get(mid)))].map(title).join(" + ");
    return row(ops, child.machines.length + " machines", () => choose("group", scene.groups[i].id),
      '<span class="icon">⊞</span>',child.cell);
  });
  html += block("Cover " + b.cover + " · " + b.children.length + " cells",
    mode === "layout" ? children.join("") :
    Object.entries(cell.unit_counts).map(([k,v]) => pair(title(k),v)).join(""));
  html += block("Internal connections", b.joins.map(j => {
    const item = graded({name:j.material,quality:j.quality});
    const method = j.method === "direct" ? "Direct insertion" : "Shared belt";
    if (mode !== "layout") return pair(title(item), fmt(j.per_minute) + "/min");
    return row(title(item), fmt(j.per_minute) + "/min", () => {
      filter = filter === item ? null : item;
      legend();
      draw();
    }, swatch(item), method + " · " + j.transfers.length + " transfers");
  }).join(""));
  html += block("Block footprint",
    pair("Bounds", cell.width + " × " + cell.height + " · " + cell.area + " tiles") +
    pair("Belt terminals", cell.terminal_tiles) + pair("Belt tiles", cell.belts) +
    pair("Direct inserters", cell.direct_inserters) + pair("Long inserters",cell.long_inserters) +
    pair("Underground pairs",cell.underground_pairs) + pair("Power poles",cell.poles));
  return html;
}
function floorplanPanel(f) {
  const stats = pair("Surface belts", f.belts) + pair("Underground pairs", f.tunnels) +
    pair("Splitters", f.splitters) + pair("Power poles", f.poles) +
    pair("Initial routed cost", f.greedy_cost == null ? "No route" : fmt(f.greedy_cost)) +
    pair("Selected cost", fmt(f.cost));
  const roots = scene.groups.filter(g => g.parent == null);
  const rows = f.placements.map((m, i) => {
    const g = roots[i], name = m.name.startsWith("mine-") ? title(m.name.split("@")[0]) : title(m.name);
    return row(name, m.machines + " machines", () => choose("group", g.id),
      '<span class="icon">⊞</span>', "("+m.x+", "+m.y+") · " + m.turns * 90 + "°");
  });
  return measurements() + block("Placed factory", stats) +
    (mode === "layout" ? block("Production groups", rows.join("")) : "");
}
function overview() {
  const s = scene.summary,
    stats = [
      [Object.values(s.machines || {}).reduce((a, b) => a + b, 0), "Machines"],
      [s.transfers || 0, "Transfers"],
      [s.occupied_tiles || 0, "Tiles used"],
    ];
  const top =
    "<h2>" +
    esc(title(scene.name)) +
    '</h2><div class="subtitle">' +
    esc(title(s.stage)) +
    " checkpoint · Seed " +
    s.seed +
    "</div>" +
    '<div class="stats">' +
    stats.map(([v, l]) => "<div><b>" + v + "</b><span>" + l + "</span></div>").join("") +
    "</div>";
  let body = block("", top);
  if (scene.floorplan) {
    body += floorplanPanel(scene.floorplan);
  } else if (scene.structure?.block) {
    body += composedPanel(scene.structure);
  } else if (scene.structure) {
    const cell = scene.structure;
    if (cell.track && mode === "layout") body += trackPanel(cell.track);
    if (cell.periodic && mode === "layout") body += periodicPanel(cell);
    const orientation = [cell.mirror_x ? "X" : "", cell.mirror_y ? "Y" : ""].filter(Boolean).join(" + ");
    body += block(
      "Production cell",
      Object.entries(cell.unit_counts)
        .map(([k, v]) => pair(title(k), v + " per unit"))
        .join("") +
        pair(
          "Array",
          cell.columns + " × " + cell.rows + (orientation ? " · Mirror " + orientation : ""),
        ) +
        pair("Mean machine load", fmt(100 * value(cell.mean_utilization)) + "%") +
        pair("Direct insertion", fmt(cell.internal_per_minute) + "/min") +
        pair("Direct inserters", cell.direct_inserters) +
        (cell.contested_inputs ? pair("Shared inputs across outputs", cell.contested_inputs) : "") +
        pair(
          "Footprint",
          scene.problem.width +
            " × " +
            scene.problem.height +
            " · " +
            scene.problem.width * scene.problem.height +
            " tiles",
        ) +
        (cell.long_inserters ? pair("Long-handed inserters", cell.long_inserters) : "") +
        (cell.shared_pickups ? pair("Shared pickups", cell.shared_pickups) : "") +
        (cell.terminal_tiles && !cell.periodic ? pair("Belt terminals", cell.terminal_tiles) : "") +
        (cell.underground_pairs ? pair("Underground pairs", cell.underground_pairs) : "") +
        (cell.shared_belts ? pair("Mixed belts", cell.shared_belts) : "") +
        pair("Belt tiles", cell.belts) +
        pair("Power poles", cell.poles),
    );
    body += measurements();
  }
  const targets = scene.problem.targets.map((t) => {
    const obj = nodes.get(t.id);
    return row(
      title(graded(t)),
      fmt(t.per_minute) + "/min",
      () => choose("target", obj.id),
      swatch(graded(t)),
      (scene.structure?.ports.find(p => p.id === t.id)?.outside?.join(", ") || t.id) + " · (" + t.tile.join(", ") + ")",
    );
  });
  body += block("Output targets", targets.join(""));
  if (s.quality_rolls)
    body += block(
      "Quality",
      "<p>Expected rates across random quality rolls. Individual batches will vary.</p>" +
        pair("Highest tier", title(scene.problem.quality_cap || "All unlocked")),
    );
  if (scene.problem.supplies.length)
    body += block(
      "External supplies",
      scene.problem.supplies
        .map((t) =>
          row(
            title(graded(t)),
            fmt(s.imports_per_minute ? (s.imports_per_minute[t.id] ?? 0) : t.per_minute) + "/min",
            () => choose("target", t.id),
            swatch(graded(t)),
            t.id + " · limit " + fmt(t.per_minute) + "/min",
          ),
        )
        .join(""),
    );
  if (s.quality_modules && Object.keys(s.quality_modules).length)
    body += block(
      "Modules",
      Object.entries(s.quality_modules)
        .map(([k, v]) => pair(title(k), v))
        .join(""),
    );
  if (s.machine_qualities && Object.keys(s.machine_qualities).some((x) => x !== "normal"))
    body += block(
      "Machine quality",
      Object.entries(s.machine_qualities)
        .map(([k, v]) => pair(title(k), v))
        .join(""),
    );
  if (filter) {
    const matching = visibleLinks();
    body += block(
      title(filter),
      pair("Matching transfers", matching.length) + matching.map(linkRow).join(""),
    );
  }
  if (!scene.structure && !scene.floorplan) body += measurements();
  if (s.machines)
    body += block(
      "Machine inventory",
      Object.entries(s.machines)
        .map(([name, count]) => pair(title(name), count))
        .join(""),
    );
  if (mode === "layout" && scene.groups.length)
    body += block("Groups", scene.groups.map(groupRow).join(""));
  if (mode === "flow")
    body += block(
      layers.Instances && scene.instances ? "Instances" : "Operations",
      Array.from(nodes.values())
        .filter((n) => n.members || n.kind === "machine")
        .map(nameRow)
        .join(""),
    );
  if (mode === "layout" && scene.problem.patches.length)
    body += block(
      "Supply limits",
      scene.problem.patches
        .map((p) =>
          row(
            title(p.resource),
            fmt(p.max_per_minute) + "/min",
            () => choose("patch", p.id),
            swatch(p.resource),
          ),
        )
        .join(""),
    );
  return body;
}
function details() {
  let heading,
    content = "",
    more = "",
    box = null;
  if (focus.kind === "edge") {
    const e = edges.find((e) => e.id === focus.id);
    heading = title(graded(e.material));
    content =
      pair("Transfer", e.id) +
      pair("Required", fmt(e.per_minute) + "/min") +
      pair("Exact rate", e.per_minute) +
      pair("Quality", e.material.quality);
    more =
      block("Source", nameRow(nodes.get(e.source))) +
      block("Destination", nameRow(nodes.get(e.destination)));
    if (mode === "layout") {
      const routes = scene.paths.filter((r) => r.transfer === e.id);
      if (!routes.length)
        content += '<div class="notice">Logical connection · No physical route assigned.</div>';
      for (const r of routes)
        more += block(
          "Path · " + fmt(r.per_minute) + "/min",
          r.via.length ? r.via.map((id) => nameRow(nodes.get(id))).join("") : "Direct delivery",
        );
    }
  } else if (focus.kind === "patch") {
    const p = scene.problem.patches.find((p) => p.id === focus.id);
    box = p.area;
    heading = title(p.resource);
    content =
      pair("Supply limit", fmt(p.max_per_minute) + "/min") +
      pair("Area", box.width + " × " + box.height);
  } else {
    const isGroup = focus.kind === "group",
      n = isGroup ? groups.get(focus.id) : nodes.get(focus.id);
    heading = title(n.id);
    box = n.box;
    if (isGroup) {
      content =
        pair("Group members", n.members.length) +
        pair("Bounds", box.width + " × " + box.height + " tiles");
      more = block("Members", n.members.map((id) => nameRow(nodes.get(id))).join(""));
    } else if (n.kind === "target") {
      content =
        pair(n.supply ? "Supply" : "Target", title(n.name || n.material)) +
        pair("Quality", title(n.quality)) +
        pair(
          n.supply ? (n.per_minute ? "Limit" : "Draw") : "Required",
          fmt(n.per_minute || n.rate) + "/min",
        );
    } else if (mode === "flow") {
      content = pair(n.kind === "machine" ? "Machine" : "Operation", title(n.prototype || n.label));
      if (n.rate) content += pair("Cycles per minute", fmt(n.rate));
      if (n.members?.length) {
        content += pair("Machines", n.members.length);
        if (scene.entities.length)
          more += block(
            "Mapped machines",
            n.members
              .map((id) =>
                row(
                  id,
                  "Locate",
                  () => {
                    setMode("layout");
                    choose("entity", id);
                    aim(nodes.get(id).box);
                  },
                  swatch(n.material),
                ),
              )
              .join(""),
          );
      }
    } else {
      content =
        pair("Entity", title(n.prototype)) +
        pair("Center", boxCenter(box).join(", ")) +
        pair("Orientation", ["North", "East", "South", "West"][n.turns]);
      if (n.label) content += pair("Process", title(n.label)) + pair("Cycles per minute", fmt(n.rate));
      if (n.parent) content += groupRow(groups.get(n.parent));
      if (n.filters) content += n.filters.map((f) => pair("Exact filter", title(graded(f)))).join("");
      if (n.underground) content += pair("Endpoint", title(n.underground));
      for (const [side, mat] of Object.entries(n.lanes || {}))
        content += pair(title(side) + " lane", title(graded(mat)));
      const channels = (scene.channels || []).filter((ch) => ch.entity === n.id);
      if (channels.length)
        content += channels
          .map((ch) =>
            pair(
              title(ch.kind) + " · load",
              fmt(scene.summary.channel_loads_per_minute[ch.id] || 0) +
                " / " +
                fmt(ch.capacity_per_minute),
            ),
          )
          .join("");
      const paths = scene.paths.filter((p) => p.via.includes(n.id));
      if (paths.length)
        more = block(
          "Carried transfers",
          paths.map((p) => linkRow(edges.find((e) => e.id === p.transfer))).join(""),
        );
    }
    if (n.kind !== "target" && n.quality)
      content += pair(n.kind === "pool" ? "Quality" : "Recipe grade", title(n.quality));
    if (n.machineQuality) content += pair("Equipment", title(n.machineQuality));
    if (n.modules)
      content += pair(
        "Modules per machine",
        n.modules.count + " × " + title(n.modules.quality) + " " + title(n.modules.name),
      );
    if (value(n.productivity) > 0)
      content += pair("Productivity", fmt(value(n.productivity) * 100) + "%");
    const port = scene.structure?.ports.find((p) => p.id === n.id);
    if (port) {
      if (port.lane) content += pair("Belt lane", title(port.lane));
      content += pair("Port direction", ["North", "East", "South", "West"][port.direction]);
      if (port.lane_loads) {
        for (const [lane, load] of Object.entries(port.lane_loads))
          content += pair(title(lane) + " lane", fmt(load) + " / " + fmt(port.lane_capacity) + " per min");
        content += pair("Access tile", "(" + port.approach.join(", ") + ")");
      }
      more += block(
        "Parent transfers",
        port.bindings.map((b) => pair(b.machine, b.original.join(", "))).join(""),
      );
    }
    const ids = activeMembers();
    for (const [side, prop, other] of [
      ["Inputs", "destination", "source"],
      ["Outputs", "source", "destination"],
    ]) {
      const transfers = edges.filter((e) => ids.has(e[prop]) && (!isGroup || !ids.has(e[other])));
      if (!transfers.length) continue;
      const totals = new Map();
      for (const e of transfers)
        totals.set(graded(e.material), (totals.get(graded(e.material)) || 0) + value(e.per_minute));
      const summary = [...totals].map(([k, v]) => pair(title(k), fmt(v) + "/min")).join("");
      more =
        block(side, summary + '<div style="height:7px"></div>' + transfers.map(linkRow).join("")) + more;
    }
  }
  return (
    block(
      "",
      button("‹ Overview", clearSelection, "back") +
        '<div class="pair"><h2>' +
        esc(heading) +
        "</h2>" +
        (box ? button("Zoom", () => aim(box), "small-btn") : "") +
        "</div>" +
        content,
    ) + more
  );
}
function listContent(search) {
  const q = search.toLowerCase();
  const match = (...words) => words.join(" ").toLowerCase().includes(q);
  let body = "";
  if (tab === "nets") {
    const links = visibleLinks().filter((e) => match(e.id, graded(e.material), e.source, e.destination));
    body = "<h3>" + links.length + " transfers</h3>" + links.map(linkRow).join("");
  } else if (mode === "flow") {
    body = [...nodes.values()]
      .filter((n) => match(n.id, n.label, n.material))
      .map(nameRow)
      .join("");
  } else {
    const children = new Map();
    for (const obj of [...scene.groups, ...scene.entities]) {
      if (!children.has(obj.parent)) children.set(obj.parent, []);
      children.get(obj.parent).push(obj);
    }
    function tree(parent) {
      let items = "";
      for (const obj of children.get(parent) || []) {
        const group = groups.has(obj.id);
        const nested = group ? tree(obj.id) : "";
        if (nested || match(obj.id, obj.prototype, obj.material, obj.label)) {
          items += group ? groupRow(obj) : nameRow(obj);
          if (nested)
            items += '<div style="padding-left:13px;border-left:1px solid #34414d">' + nested + "</div>";
        }
      }
      return items;
    }
    body =
      tree(null) +
      [...nodes.values()]
        .filter((n) => n.kind === "target" && match(n.id, n.material))
        .map(nameRow)
        .join("");
  }
  return body || "<p>No matching objects.</p>";
}
function panel(which) {
  tab = which;
  actions = [];
  for (const id of ["inspect", "hierarchy", "nets"]) $(id).setAttribute("aria-pressed", id === tab);
  const panel = $("panel");
  panel.scrollTop = 0;
  if (tab === "inspect") {
    panel.innerHTML = focus ? details() : overview();
    return;
  }
  panel.innerHTML =
    '<div class="search"><input type="search" placeholder="Search ' +
    (tab === "nets" ? "transfers" : "objects") +
    '" aria-label="Search"></div><div id="list"></div>';
  const input = panel.querySelector("input");
  input.oninput = () => {
    actions = [];
    $("list").innerHTML = listContent(input.value);
  };
  input.oninput();
}
function clearSelection() {
  focus = null;
  panel("inspect");
  draw();
}
function hit(e) {
  return picks[e.target.closest("[data-pick]")?.dataset.pick];
}
canvas.onpointerdown = (e) => {
  if (e.button !== 0) return;
  drag = { id: e.pointerId, x: e.clientX, y: e.clientY, ox, oy, pick: hit(e), moved: false };
  canvas.setPointerCapture(e.pointerId);
};
canvas.onpointermove = (e) => {
  const box = canvas.getBoundingClientRect(),
    x = e.clientX - box.left,
    y = e.clientY - box.top;
  const px = Math.floor((x - ox) / scale),
    py = Math.floor((y - oy) / scale);
  $("coords").textContent =
    mode === "layout" && px >= 0 && py >= 0 && px < size()[0] && py < size()[1]
      ? "X " + px + "   Y " + py
      : "";
  if (drag) {
    const dx = e.clientX - drag.x,
      dy = e.clientY - drag.y;
    if (Math.hypot(dx, dy) > 3) drag.moved = true;
    if (drag.moved) {
      ox = drag.ox + dx;
      oy = drag.oy + dy;
      canvas.classList.add("dragging");
      schedule();
    }
    return;
  }
  const item = hit(e),
    tt = $("tooltip");
  tt.hidden = !item;
  if (item) {
    tt.textContent = item.tip;
    tt.style.left = Math.max(3, Math.min(x + 13, box.width - tt.offsetWidth - 4)) + "px";
    tt.style.top = Math.max(3, Math.min(y + 17, box.height - tt.offsetHeight - 4)) + "px";
  }
};
canvas.onpointerleave = () => {
  $("tooltip").hidden = true;
  $("coords").textContent = "";
};
canvas.onpointercancel = () => {
  drag = null;
  canvas.classList.remove("dragging");
};
canvas.onpointerup = (e) => {
  if (!drag || drag.id !== e.pointerId) return;
  const d = drag;
  canvas.onpointercancel();
  if (!d.moved) d.pick ? choose(d.pick.kind, d.pick.id) : clearSelection();
};
function schedule() {
  if (!frame)
    frame = requestAnimationFrame(() => {
      frame = 0;
      draw();
    });
}
canvas.addEventListener(
  "wheel",
  (e) => {
    e.preventDefault();
    if (e.deltaMode === 0 && !e.ctrlKey && !e.metaKey && /Mac/i.test(navigator.platform)) {
      ox -= e.deltaX;
      oy -= e.deltaY;
      schedule();
      return;
    }
    const b = canvas.getBoundingClientRect();
    zoom(Math.exp(-Math.sign(e.deltaY) * 0.16), e.clientX - b.left, e.clientY - b.top);
  },
  { passive: false },
);
$("minus").onclick = () => zoom(0.8);
$("plus").onclick = () => zoom(1.25);
$("fit").onclick = fit;
for (const id of ["flow", "layout"]) $(id).onclick = () => setMode(id);
for (const id of ["inspect", "hierarchy", "nets"]) $(id).onclick = () => panel(id);
window.addEventListener("keydown", (e) => {
  if ($("download").open || ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;
  if (e.key === "Escape") {
    filter = null;
    legend();
    clearSelection();
  }
  if (e.key.toLowerCase() === "f" && !e.ctrlKey && !e.metaKey) fit();
});
$("export").onclick = () => {
  $("exportTitle").textContent = scene.paths.length ? "Export blueprint" : "Export placement only";
  $("notice").textContent = scene.structure
    ? "This production cell needs external power and the input belts listed in the inspector. Keep its output belts clear."
    : scene.paths.length
      ? "Import this string in Factorio. Align the drills with the ore patches and connect external power."
      : "This layout has no transport routes. The blueprint places the equipment for inspection only.";
  $("code").value = scene.blueprint;
  $("copy").textContent = "Copy string";
  $("download").showModal();
};
$("save").onclick = () => {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([scene.blueprint], { type: "text/plain" }));
  link.download = scene.name + ".txt";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 500);
};
$("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(scene.blueprint);
    $("copy").textContent = "Copied";
  } catch {
    $("code").select();
    $("copy").textContent = document.execCommand("copy") ? "Copied" : "Press Ctrl+C";
  }
};
scenes.forEach((s, i) => $("design").add(new Option(title(s.name), i)));
$("design").onchange = () => selectDesign(Number($("design").value));
selectDesign(0);
new ResizeObserver(fit).observe(canvas);
