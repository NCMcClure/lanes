// Shared drawing vocabulary for the Lanes README figures. Every frame is a pure function of t.
const THEMES = {
  light: { page: "#f5f5f3", panel: "#ffffff", sunk: "#ebebe8", deeper: "#dededa", ink: "#171716", ink2: "#5c5c58",
    ink3: "#8e8e89", line: "#1c1c1b", line2: "#b4b4ae", rule: "#dcdcd7", accent: "#ff5a1f", accentInk: "#c2410c",
    accentSoft: "#ffe9df", onAccent: "#171716", poster: "#2a2a28" },
  dark: { page: "#0e0e0f", panel: "#1e1e20", sunk: "#161617", deeper: "#111112", ink: "#f1f1ee", ink2: "#a3a39d",
    ink3: "#74746f", line: "#e9e9e5", line2: "#47474a", rule: "#262628", accent: "#ff6b2c", accentInk: "#ff8a57",
    accentSoft: "#3a1c10", onAccent: "#171716", poster: "#3a3a3c" },
};
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, p) => a + (b - a) * p;
const easeOut = (p) => 1 - Math.pow(1 - clamp(p), 3);
const ease = (p) => { p = clamp(p); return p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2; };
// progress of t through [a, a+d]
const span = (t, a, d) => clamp((t - a) / d);
const mix = (c1, c2, p) => {
  const h = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
  const a = h(c1), b = h(c2);
  return "#" + a.map((v, i) => Math.round(lerp(v, b[i], clamp(p))).toString(16).padStart(2, "0")).join("");
};
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
function text(x, y, s, { size = 24, weight = 600, fill, anchor = "start", font = "sans", op = 1, halo, ls = 0 } = {}) {
  const fam = font === "mono" ? "DM Mono" : "Manrope";
  const h = halo ? `stroke="${halo}" stroke-width="8" stroke-linejoin="round" paint-order="stroke"` : "";
  return `<text x="${x}" y="${y}" font-family="${fam}" font-size="${size}" font-weight="${weight}" fill="${fill}" text-anchor="${anchor}" opacity="${op}" letter-spacing="${ls}" ${h}>${esc(s)}</text>`;
}
function rect(x, y, w, h, { fill = "none", stroke = "none", sw = 1.5, r = 10, op = 1, dash } = {}) {
  return `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" opacity="${op}" ${dash ? `stroke-dasharray="${dash}"` : ""}/>`;
}
function line(x1, y1, x2, y2, { stroke, sw = 1.5, dash, op = 1 } = {}) {
  return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${stroke}" stroke-width="${sw}" opacity="${op}" stroke-linecap="round" ${dash ? `stroke-dasharray="${dash}"` : ""}/>`;
}
function path(d, { stroke = "none", fill = "none", sw = 1.5, dash, op = 1 } = {}) {
  return `<path d="${d}" stroke="${stroke}" fill="${fill}" stroke-width="${sw}" opacity="${op}" stroke-linecap="round" stroke-linejoin="round" ${dash ? `stroke-dasharray="${dash}"` : ""}/>`;
}
function arrowHead(x, y, dir, size, fill) {
  // dir: angle in radians the arrow points to
  const a = dir, s = size;
  const p = [[x, y], [x - s * Math.cos(a - 0.45), y - s * Math.sin(a - 0.45)], [x - s * Math.cos(a + 0.45), y - s * Math.sin(a + 0.45)]];
  return `<path d="M${p.map((q) => q.join(",")).join("L")}Z" fill="${fill}"/>`;
}
function setup(W, H, draw) {
  const theme = new URLSearchParams(location.search).get("theme") || "light";
  window.renderAt = (t, th) => {
    const T = THEMES[th || theme];
    document.body.style.background = T.page;
    document.body.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">${rect(0, 0, W, H, { fill: T.page, r: 0 })}${draw(t, T)}</svg>`;
    return true;
  };
  window.renderAt(+(new URLSearchParams(location.search).get("t") || 0));
}
