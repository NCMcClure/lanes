// Figure 1: one front door, quiet lanes behind it. Every frame is a function of t (ms).
const W = 720, H = 700;
const BEATS = [
  { id: "dentist", ms: 3000, cap: "You drop a reminder in Everything. It becomes a task, and one line tells you where it went." },
  { id: "link", ms: 2700, cap: "A link is saved to your notes, under its subject." },
  { id: "milk", ms: 2700, cap: "Oat milk goes on the shopping list." },
  { id: "receipt", ms: 2700, cap: "A photo of a receipt is filed for Money. Nothing asks you where it should go." },
  { id: "pick", ms: 3400, cap: "Later, the Media lane speaks up with one film pick, in a message of its own." },
  { id: "react", ms: 3600, cap: "A thumbs-up is the whole answer: the film is requested." },
  { id: "rest", ms: 2000, cap: "One place to drop things, quiet lanes behind it, and reactions instead of typing." },
];
let acc = 0; for (const b of BEATS) { b.at = acc; acc += b.ms; }
const LOOP = acc;
const B = Object.fromEntries(BEATS.map((b) => [b.id, b]));
const LANES = ["Daily", "Library", "Home", "Money", "Media"];
const LW = 124, LG = 12, LX0 = (W - (5 * LW + 4 * LG)) / 2, LY = 166, LH = 400;
const laneX = (i) => LX0 + i * (LW + LG);
const DROPS = [
  { beat: "dentist", lane: 0, msg: "remind me to call the dentist", icon: null, card: ["Call the", "dentist"], receipt: "Added “Call dentist” to Tasks, due Tue" },
  { beat: "link", lane: 1, msg: "example.com/how-heat-pumps-work", icon: "link", card: ["Heat", "pumps"], receipt: "Saved to Notes, Home › Heating" },
  { beat: "milk", lane: 2, msg: "we’re out of oat milk", icon: null, card: ["Oat milk"], receipt: "Added oat milk to the shopping list" },
  { beat: "receipt", lane: 3, msg: "receipt.jpg", icon: "image", card: ["Receipt", "$23.40"], receipt: "Saved the receipt for Money" },
];
function wrap(s, n) { const out = []; let cur = ""; for (const w of s.split(" ")) { if ((cur + " " + w).trim().length > n) { out.push(cur.trim()); cur = w; } else cur += " " + w; } if (cur.trim()) out.push(cur.trim()); return out; }

function draw(t0, T) {
  const t = ((t0 % LOOP) + LOOP) % LOOP;
  const local = (id) => (t - B[id].at) / B[id].ms; // progress through a beat (may be <0 or >1)
  const restP = local("rest");
  const reset = restP > 0.7 ? easeOut((restP - 0.7) / 0.3) : 0; // the loop clears back to its start
  let s = "";

  // which drop is current in the front door
  let cur = null;
  for (const d of DROPS) { const p = local(d.beat); if (p >= 0 && p < 1) cur = { d, p }; }

  // --- the front door
  const doorFocus = cur ? 1 : 0;
  s += rect(LX0, 20, W - 2 * LX0, 118, { fill: T.panel, stroke: doorFocus ? T.line : T.line2, sw: 1.5, r: 14 });
  s += text(LX0 + 20, 50, "EVERYTHING", { size: 17, font: "mono", weight: 500, fill: T.ink2, ls: 1.5 });
  s += text(W - LX0 - 20, 50, "the one place you drop things", { size: 17, weight: 500, fill: T.ink3, anchor: "end" });
  if (cur) {
    const { d, p } = cur;
    const inP = easeOut((p - 0.045) / 0.1);
    const outP = 1 - easeOut((p - 0.9) / 0.1);
    const op = Math.min(inP, outP);
    if (p < 0.12) s += text(LX0 + 20, 100, "Drop anything here", { size: 23, weight: 500, fill: T.ink3, op: 1 - easeOut(p / 0.04) });
    let x = LX0 + 20;
    if (d.icon) { s += `<g opacity="${op}">${icon(d.icon, x, 66, 24, T.ink)}</g>`; x += 34; }
    s += text(x, 88, d.msg, { size: 23, weight: 600, fill: T.ink, op });
    const rP = easeOut((p - 0.42) / 0.12);
    const rop = Math.min(rP, outP);
    s += `<g opacity="${rop}">${icon("check", LX0 + 20, 101, 20, T.ink, 2.4)}</g>`;
    s += text(LX0 + 48, 119, d.receipt, { size: 20, weight: 600, fill: T.ink2, op: rop });
  } else {
    s += text(LX0 + 20, 100, "Drop anything here", { size: 23, weight: 500, fill: T.ink3 });
  }

  // --- the lanes
  const pickP = local("pick"), reactP = local("react");
  LANES.forEach((name, i) => {
    const x = laneX(i);
    let target = 0;
    if (cur && cur.d.lane === i) target = easeOut((cur.p - 0.15) / 0.15) * (1 - easeOut((cur.p - 0.85) / 0.15));
    if (i === 4 && pickP >= 0 && reactP < 1) target = easeOut(pickP / 0.15) * (reactP > 0.85 ? 1 - easeOut((reactP - 0.85) / 0.15) : 1);
    s += rect(x, LY, LW, LH, { fill: mix(T.sunk, T.accentSoft, target), stroke: T.line2, sw: 1.5, r: 12 });
    s += text(x + LW / 2, LY + 38, name, { size: 22, weight: 700, fill: T.ink, anchor: "middle" });
  });

  // --- cards dropped into lanes
  for (const d of DROPS) {
    const p = local(d.beat);
    if (p < 0.15) continue;
    const x = laneX(d.lane) + 10, w = LW - 20, h = d.card.length > 1 ? 78 : 56;
    const yEnd = LY + LH - h - 12, yStart = 60;
    const m = easeOut((p - 0.15) / 0.3);
    const y = lerp(yStart, yEnd, m);
    const moving = p < 1 && m < 1;
    const settled = p >= 0.45;
    const accentOn = p < 1 ? 1 - easeOut((p - 0.45) / 0.15) : 0;
    const op = 1 - reset;
    if (op <= 0) continue;
    s += `<g opacity="${op}">`;
    s += rect(x, y, w, h, { fill: T.panel, stroke: mix(T.line2, T.accent, accentOn), sw: 1.5 + accentOn, r: 10 });
    d.card.forEach((ln, k) => { s += text(x + w / 2, y + (d.card.length > 1 ? 32 + k * 26 : 36), ln, { size: 18, weight: 600, fill: T.ink, anchor: "middle" }); });
    s += `</g>`;
    void moving; void settled;
  }

  // --- the Media lane speaks up
  if (pickP >= 0 && reset < 1) {
    const x = laneX(4) + 10, w = LW - 20;
    const appear = easeOut(pickP / 0.3);
    const y = lerp(LY + 120, LY + 58, appear);
    const op = appear * (1 - reset);
    const reacted = reactP >= 0 ? easeOut((reactP - 0.12) / 0.15) : 0;
    const done = reactP >= 0 ? easeOut((reactP - 0.42) / 0.15) : 0;
    const accent = reactP < 0 ? 1 : 1 - easeOut((reactP - 0.85) / 0.15);
    s += `<g opacity="${op}">`;
    s += rect(x, y, w, 300, { fill: T.panel, stroke: mix(T.line2, T.accent, accent), sw: 1.5 + accent, r: 10 });
    s += text(x + w / 2, y + 30, "Film pick", { size: 17, weight: 700, fill: T.ink2, anchor: "middle" });
    s += rect(x + 12, y + 42, w - 24, 122, { fill: T.poster, r: 6 });
    s += text(x + w / 2, y + 108, "poster", { size: 15, font: "mono", fill: "#9a9a95", anchor: "middle" });
    s += text(x + w / 2, y + 192, "Tonight?", { size: 19, weight: 700, fill: T.ink, anchor: "middle" });
    // the reaction
    const px = x + w / 2 - 34, py = y + 210;
    s += rect(px, py, 68, 36, { fill: mix(T.panel, T.accent, reacted), stroke: mix(T.line2, T.accent, reacted), r: 18 });
    s += icon("thumb", px + 10, py + 6, 24, reacted > 0.5 ? T.onAccent : T.ink2);
    s += text(px + 46, py + 25, reacted > 0.5 ? "1" : "", { size: 18, weight: 700, fill: T.onAccent });
    s += text(x + w / 2, y + 278, "Requested", { size: 17, weight: 700, fill: T.ink, anchor: "middle", op: done });
    s += `</g>`;
  }

  // --- caption
  const beat = BEATS.slice().reverse().find((b) => t >= b.at);
  const bp = (t - beat.at) / beat.ms;
  const capOp = Math.min(easeOut(bp / 0.08), beat.id === "rest" ? 1 : 1 - easeOut((bp - 0.94) / 0.06));
  const lines = wrap(beat.cap, 54);
  lines.forEach((ln, k) => { s += text(W / 2, 612 + k * 32, ln, { size: 22, weight: beat.id === "rest" ? 700 : 600, fill: T.ink, anchor: "middle", op: capOp }); });
  return s;
}
window.LOOP = LOOP; window.BEATS = BEATS;
setup(W, H, draw);
