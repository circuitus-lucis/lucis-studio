#!/usr/bin/env node
/**
 * Lucis Studio Remotion DOM Layout QA runner.
 * Bundles once, renders selected frames with `{ qa: true }`, intercepts `QA_FRAME`
 * browser console payloads, and exits non-zero if any OUT / CLIP / SPILL / OVERLAP
 * violation is detected.
 *
 * Usage:
 *   node qa.mjs --comp StatBurst3D --props props.json --frames 15,45 [--out-dir /tmp/qa]
 */
import { bundle } from "@remotion/bundler";
import { renderStill, selectComposition } from "@remotion/renderer";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

function parseArgs(argv) {
  const res = { comp: "StatBurst3D", props: null, frames: "15", outDir: null };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--comp" && argv[i + 1]) res.comp = argv[++i];
    else if (a === "--props" && argv[i + 1]) res.props = argv[++i];
    else if (a === "--frames" && argv[i + 1]) res.frames = argv[++i];
    else if (a === "--out-dir" && argv[i + 1]) res.outDir = argv[++i];
  }
  return res;
}

const args = parseArgs(process.argv.slice(2));
const rawProps = args.props ? JSON.parse(fs.readFileSync(args.props, "utf8")) : {};
const inputProps = { ...rawProps, qa: true };
const frames = args.frames
  .split(",")
  .map((s) => Number.parseInt(s.trim(), 10))
  .filter((n) => Number.isFinite(n) && n >= 0);

if (frames.length === 0) {
  console.error("No valid frames specified via --frames");
  process.exit(2);
}

const outDir = args.outDir
  ? path.resolve(args.outDir)
  : fs.mkdtempSync(path.join(os.tmpdir(), "lucis-layout-qa-"));
fs.mkdirSync(outDir, { recursive: true });

const serveUrl = await bundle({
  entryPoint: path.resolve(__dirname, "src/index.ts"),
  onProgress: () => {},
});

const composition = await selectComposition({
  serveUrl,
  id: args.comp,
  inputProps,
});

const maxFrame = Math.max(0, composition.durationInFrames - 1);
let fails = 0;
const report = [];

for (const rawF of frames) {
  const frame = Math.min(rawF, maxFrame);
  let qaPayload = null;
  const outImg = path.join(outDir, `${args.comp}_f${String(frame).padStart(4, "0")}.png`);
  await renderStill({
    composition,
    serveUrl,
    inputProps,
    frame,
    output: outImg,
    imageFormat: "png",
    onBrowserLog: (log) => {
      if (log.text && log.text.includes("QA_FRAME ")) {
        const idx = log.text.indexOf("QA_FRAME ") + "QA_FRAME ".length;
        try {
          qaPayload = JSON.parse(log.text.slice(idx));
        } catch {
          qaPayload = { frame, checked: 0, status: "QA_FAIL", issues: [{ code: "PARSE", target: "probe", detail: log.text }] };
        }
      }
    },
  });

  if (!qaPayload) {
    fails++;
    console.log(`[FAIL] ${args.comp} f=${frame} NO_QA_LOG (${outImg})`);
    report.push({ frame, status: "NO_LOG", issues: [], image: outImg });
    continue;
  }

  const bad = qaPayload.status !== "QA_OK";
  if (bad) fails++;
  const summary = bad
    ? qaPayload.issues.map((i) => `${i.code}(${i.target}: ${i.detail})`).join("; ")
    : `checked=${qaPayload.checked}`;
  console.log(`[${bad ? "FAIL" : "PASS"}] ${args.comp} f=${frame} ${summary} (${outImg})`);
  report.push({ ...qaPayload, image: outImg });
}

console.log(`SUMMARY: FAILS ${fails} / ${frames.length} | stills=${outDir}`);
process.exit(fails > 0 ? 1 : 0);
