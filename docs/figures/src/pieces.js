// Figure 2: how the pieces fit, and who holds what. Every frame is a function of t (ms).
const W = 720, H = 780;
const BEATS = [
  { id: "plugin", ms: 3200, cap: "Lanes lives in Claude Duet as instructions. It runs nothing and stores nothing of yours." },
  { id: "apps", ms: 3400, cap: "Most lanes ask your mail, calendar, tasks and notes through the connections Claude already has." },
  { id: "hub", ms: 3400, cap: "Lists, feeds and places live on a Lanes hub that you, or someone you trust, runs." },
  { id: "share", ms: 3800, cap: "The Lanes app sends the hub only what you chose to share. It only calls out; nothing reaches in." },
  { id: "rest", ms: 2400, cap: "Your data stays in your apps, on a hub you trust, or on your own computer." },
];
let acc = 0; for (const b of BEATS) { b.at = acc; acc += b.ms; }
const LOOP = acc;
const B = Object.fromEntries(BEATS.map((b) => [b.id, b]));
function wrap(s, n) { const out = []; let cur = ""; for (const w of s.split(" ")) { if ((cur + " " + w).trim().length > n) { out.push(cur.trim()); cur = w; } else cur += " " + w; } if (cur.trim()) out.push(cur.trim()); return out; }

function draw(t0, T) {
  const t = ((t0 % LOOP) + LOOP) % LOOP;
  const P = (id) => (t - B[id].at) / B[id].ms;
  const restP = P("rest");
  const reset = restP > 0.72 ? easeOut((restP - 0.72) / 0.28) : 0;
  const here = (id) => (t >= B[id].at ? easeOut(P(id) / 0.18) : 0) * (1 - reset); // arrives and stays
  const focus = (id) => { const p = P(id); return p >= 0 && p < 1 ? easeOut(p / 0.12) * (1 - easeOut((p - 0.9) / 0.1)) : 0; };
  let s = "";
  const groundLabel = (x, y, label, tag, op) => text(x, y, label, { size: 17, font: "mono", weight: 500, fill: T.ink2, anchor: "end", ls: 1.2, op }) + (tag ? text(x, y + 24, tag, { size: 17, weight: 600, fill: T.ink3, anchor: "end", op }) : "");

  // ---- row 1: Claude, and your apps
  s += rect(20, 20, 330, 196, { fill: T.sunk, r: 16 });
  s += groundLabel(332, 48, "IN CLAUDE", "", 1);
  const fD = focus("plugin");
  s += rect(40, 70, 290, 126, { fill: T.panel, stroke: mix(T.line, T.accent, fD), sw: 1.5 + fD, r: 14 });
  s += text(185, 120, "Claude Duet", { size: 28, weight: 800, fill: T.ink, anchor: "middle" });
  s += text(185, 152, "+ the Lanes plugin:", { size: 19, weight: 600, fill: T.ink2, anchor: "middle" });
  s += text(185, 178, "only instructions", { size: 19, weight: 600, fill: T.ink2, anchor: "middle" });

  const hA = here("apps"), fA = focus("apps");
  if (hA > 0) {
    s += `<g opacity="${hA}">`;
    s += rect(400, 20, 300, 196, { fill: T.sunk, r: 16 });
    s += groundLabel(682, 48, "YOUR APPS", "where they already are", 1);
    ["Mail", "Calendar", "Tasks", "Notes"].forEach((a, i) => {
      const x = 420 + (i % 2) * 136, y = 100 + Math.floor(i / 2) * 58;
      s += rect(x, y, 124, 46, { fill: mix(T.panel, T.accentSoft, fA), stroke: T.line2, sw: 1.5, r: 10 });
      s += text(x + 62, y + 30, a, { size: 19, weight: 700, fill: T.ink, anchor: "middle" });
    });
    // two-way link
    s += line(332, 133, 398, 133, { stroke: T.line });
    s += arrowHead(400, 133, 0, 11, T.line) + arrowHead(330, 133, Math.PI, 11, T.line);
    s += `</g>`;
    const p = P("apps");
    if (p > 0.15 && p < 0.9) { // ask out, answer back
      const q = (p - 0.15) / 0.75, x = q < 0.5 ? lerp(336, 396, ease(q * 2)) : lerp(396, 336, ease((q - 0.5) * 2));
      s += `<circle cx="${x}" cy="133" r="7" fill="${T.accent}"/>`;
    }
  }

  // ---- row 2: the hub
  const hH = here("hub"), fH = focus("hub");
  if (hH > 0) {
    s += `<g opacity="${hH}">`;
    s += rect(20, 256, 680, 166, { fill: T.sunk, stroke: T.line2, sw: 1.5, r: 16, dash: "7 7" });
    s += groundLabel(682, 284, "A HUB SOMEONE RUNS", "optional", 1);
    s += rect(40, 300, 290, 100, { fill: T.panel, stroke: mix(T.line, T.accent, fH), sw: 1.5 + fH, r: 14 });
    s += text(185, 344, "Lanes hub", { size: 26, weight: 800, fill: T.ink, anchor: "middle" });
    s += text(185, 374, "a small server", { size: 19, weight: 600, fill: T.ink2, anchor: "middle" });
    s += text(360, 350, "Keeps your lists and feeds,", { size: 19, weight: 600, fill: T.ink2 });
    s += text(360, 378, "and what you chose to share", { size: 19, weight: 600, fill: T.ink2 });
    s += line(150, 198, 150, 298, { stroke: T.line });
    s += arrowHead(150, 300, Math.PI / 2, 11, T.line) + arrowHead(150, 196, -Math.PI / 2, 11, T.line);
    s += `</g>`;
    const p = P("hub");
    if (p > 0.15 && p < 0.9) {
      const q = (p - 0.15) / 0.75, y = q < 0.5 ? lerp(202, 294, ease(q * 2)) : lerp(294, 202, ease((q - 0.5) * 2));
      s += `<circle cx="150" cy="${y}" r="7" fill="${T.accent}"/>`;
    }
  }

  // ---- row 3: your computer
  const hC = here("share"), fC = focus("share");
  if (hC > 0) {
    s += `<g opacity="${hC}">`;
    s += rect(20, 462, 680, 196, { fill: T.sunk, stroke: T.line2, sw: 1.5, r: 16, dash: "7 7" });
    s += groundLabel(682, 490, "YOUR COMPUTER", "optional", 1);
    s += rect(40, 520, 290, 112, { fill: T.panel, stroke: mix(T.line, T.accent, fC), sw: 1.5 + fC, r: 14 });
    s += text(185, 566, "Lanes app", { size: 26, weight: 800, fill: T.ink, anchor: "middle" });
    s += text(185, 596, "you pick what it shares", { size: 19, weight: 600, fill: T.ink2, anchor: "middle" });
    s += rect(420, 532, 260, 42, { fill: T.panel, stroke: T.line2, r: 10 });
    s += text(440, 560, "Notes folder", { size: 19, weight: 700, fill: T.ink });
    s += rect(420, 584, 260, 42, { fill: T.panel, stroke: T.line2, r: 10 });
    s += text(440, 612, "Browser history", { size: 19, weight: 700, fill: T.ink });
    s += line(418, 578, 334, 578, { stroke: T.line });
    s += arrowHead(332, 578, Math.PI, 11, T.line);
    // one way: up to the hub only
    s += line(220, 518, 220, 404, { stroke: T.line, sw: 2 });
    s += arrowHead(220, 402, -Math.PI / 2, 12, T.line);
    s += text(232, 450, "only calls out", { size: 18, weight: 700, fill: T.ink, halo: T.sunk });
    s += `</g>`;
    const p = P("share");
    if (p > 0.18 && p < 0.92) {
      const q = (p - 0.18) / 0.74;
      if (q < 0.4) s += `<circle cx="${lerp(414, 338, ease(q / 0.4))}" cy="578" r="7" fill="${T.accent}"/>`;
      else s += `<circle cx="220" cy="${lerp(512, 410, ease((q - 0.4) / 0.6))}" r="7" fill="${T.accent}"/>`;
    }
  }

  // ---- caption
  const beat = BEATS.slice().reverse().find((b) => t >= b.at);
  const bp = (t - beat.at) / beat.ms;
  const capOp = Math.min(easeOut(bp / 0.08), beat.id === "rest" ? 1 : 1 - easeOut((bp - 0.94) / 0.06));
  wrap(beat.cap, 54).forEach((ln, k) => { s += text(W / 2, 706 + k * 32, ln, { size: 22, weight: beat.id === "rest" ? 700 : 600, fill: T.ink, anchor: "middle", op: capOp }); });
  return s;
}
setup(W, H, draw);
