// Capture frames of a clock-driven figure page with headless Chrome over its debugging protocol.
// usage: node capture.mjs <page.html> <outdir> <theme> <width> <height> <scale> <t1,t2,...|fps:N:totalMs>
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync, mkdtempSync } from "node:fs";
import { resolve, join } from "node:path";
import { tmpdir } from "node:os";

const [page, outdir, theme, W, H, S, times] = process.argv.slice(2);
const width = +W, height = +H, scale = +S;
mkdirSync(outdir, { recursive: true });
let ts;
if (times.startsWith("fps:")) {
  const [, fps, total] = times.split(":");
  const n = Math.round((+total / 1000) * +fps);
  ts = Array.from({ length: n }, (_, i) => (i * 1000) / +fps);
} else ts = times.split(",").map(Number);

const port = 9300 + Math.floor(Math.random() * 500);
const prof = mkdtempSync(join(process.env.TMPDIR || tmpdir(), "chr-"));
const chrome = spawn("google-chrome", [
  "--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`,
  "--no-first-run", "--hide-scrollbars", "--force-color-profile=srgb", "--allow-file-access-from-files",
  "about:blank",
], { stdio: "ignore" });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let targets;
for (let i = 0; i < 50; i++) {
  try { targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); if (targets.length) break; } catch {}
  await sleep(200);
}
const tgt = targets.find((t) => t.type === "page");
const ws = new WebSocket(tgt.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener("open", r));
let id = 0; const pend = new Map();
ws.addEventListener("message", (e) => { const m = JSON.parse(e.data); if (m.id && pend.has(m.id)) { pend.get(m.id)(m); pend.delete(m.id); } });
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });

await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: scale, mobile: false });
await send("Page.navigate", { url: "file://" + resolve(page) + "?theme=" + theme });
await sleep(1200);
await send("Runtime.evaluate", { expression: "document.fonts.ready.then(()=>1)", awaitPromise: true });
for (let i = 0; i < ts.length; i++) {
  const r = await send("Runtime.evaluate", { expression: `window.renderAt(${ts[i]}, ${JSON.stringify(theme)})`, returnByValue: true });
  if (r.result?.exceptionDetails) { console.error(JSON.stringify(r.result.exceptionDetails)); process.exit(1); }
  const shot = await send("Page.captureScreenshot", { format: "png", clip: { x: 0, y: 0, width, height, scale: 1 } });
  writeFileSync(join(outdir, `f${String(i).padStart(4, "0")}.png`), Buffer.from(shot.result.data, "base64"));
}
ws.close(); chrome.kill();
console.log(`captured ${ts.length} frames to ${outdir}`);
