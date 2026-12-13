// SPDX-License-Identifier: MIT
// Copyright (c) 2026 syntaxbube
import { escapeHtml } from './http-utils.mjs';

// Shared look of the gateway's own pages (/umbrel and /umbrel/connect). Pages are rendered on
// the server and use no script, so their CSP allows inline styles only.
const STYLE = `
:root{--bg:#000;--surface:#0a0a0a;--field:#0f0f0f;--hover:#161616;--ring:rgb(255 255 255/.14);--ring-strong:rgb(255 255 255/.28);--t1:#f5f5f5;--t2:#a3a3a3;--t3:#737373;
--accent:oklch(.571 .21 264);--accent-hover:oklch(.62 .2 264);--ok:oklch(.72 .16 150);--warn:oklch(.76 .15 75);--err:oklch(.7 .17 25);
--sans:-apple-system,BlinkMacSystemFont,"Inter Variable",Inter,"Segoe UI",Roboto,"Helvetica Neue",Arial,system-ui,sans-serif;--mono:ui-monospace,"SF Mono",SFMono-Regular,Menlo,Consolas,monospace;--ease:cubic-bezier(.2,0,0,1)}
*{box-sizing:border-box;margin:0;min-width:0}
html,body{background:var(--bg);color:var(--t1);font-family:var(--sans);-webkit-font-smoothing:antialiased}
body{min-height:100svh;display:grid;grid-template-rows:auto 1fr auto;position:relative;isolation:isolate}
body::before{content:"";position:absolute;inset:0;z-index:-1;pointer-events:none;background-image:linear-gradient(90deg,rgb(255 255 255/.025) 1px,transparent 1px),linear-gradient(rgb(255 255 255/.025) 1px,transparent 1px);background-size:48px 48px;-webkit-mask-image:radial-gradient(80% 60% at 50% 35%,#000 40%,transparent 100%);mask-image:radial-gradient(80% 60% at 50% 35%,#000 40%,transparent 100%)}
a{color:inherit;text-decoration:none}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.top,.foot{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px 16px;padding:20px 52px;font-size:13px;letter-spacing:-.01em;color:var(--t2)}
.top{min-height:60px}
.brand{display:flex;gap:5px;align-items:baseline;font-size:16px;letter-spacing:-.02em}
.brand b{color:var(--t1);font-weight:800}
.brand span{color:var(--t2);font-weight:500}
.pill{display:flex;gap:8px;align-items:center;font-size:13px;color:var(--t2);white-space:nowrap}
.dot{flex:none;width:7px;height:7px;border-radius:4px;background:var(--t3)}
.dot.ok{background:var(--ok);box-shadow:0 0 0 3px color-mix(in oklch,var(--ok) 20%,transparent)}
.dot.warn{background:var(--warn);box-shadow:0 0 0 3px color-mix(in oklch,var(--warn) 20%,transparent)}
.dot.err{background:var(--err)}
main{display:grid;place-items:center;padding:40px 20px 56px}
.col{width:100%;max-width:400px;display:flex;flex-direction:column;gap:24px}
.col.wide{max-width:520px}
.col>div:first-child{text-align:center;margin-bottom:8px}
h1{font-size:44px;font-weight:600;letter-spacing:-.03em;line-height:1.05;margin-bottom:14px;text-wrap:balance}
.sub{font-size:16px;color:var(--t2);line-height:1.55;letter-spacing:-.005em;text-wrap:pretty}
.sub code,.mono{font-family:var(--mono);font-size:.9em}
.field{display:flex;align-items:center;height:52px;border-radius:12px;background:var(--field);box-shadow:0 0 0 1px var(--ring);padding:5px 5px 5px 16px;gap:8px;transition:box-shadow .15s var(--ease)}
.field:focus-within{box-shadow:0 0 0 1px var(--ring-strong),0 0 0 4px rgb(255 255 255/.04)}
.field.invalid{box-shadow:0 0 0 1px var(--err)}
.field input{flex:1;height:100%;border:0;background:none;color:var(--t1);font-family:var(--mono);font-size:16px;outline:none}
.field input::placeholder{color:var(--t3)}
.btn{height:42px;padding:0 18px;border:0;border-radius:10px;background:var(--accent);color:#fff;font:inherit;font-size:15px;font-weight:600;display:inline-flex;gap:8px;align-items:center;justify-content:center;white-space:nowrap;cursor:pointer;transition:background-color .15s var(--ease),transform .1s var(--ease)}
.btn:hover{background:var(--accent-hover)}
.btn:active{transform:scale(.98)}
.btn:disabled{background:#1c1c1c;color:var(--t3);cursor:not-allowed;transform:none}
.btn.block{width:100%;height:50px;padding:14px 22px}
.btn.quiet{background:var(--surface);box-shadow:0 0 0 1px var(--ring);color:var(--t1);font-weight:500}
.btn.quiet:hover{background:var(--hover);box-shadow:0 0 0 1px var(--ring-strong)}
.btn.danger{background:oklch(.55 .19 25)}
.btn.danger:hover{background:oklch(.6 .19 25)}
kbd{font-family:var(--mono);font-size:11px;padding:1px 5px;border-radius:4px;background:rgb(255 255 255/.16)}
.alert{margin-top:10px;font-size:13px;line-height:1.45;color:var(--err)}
.note{font-size:13px;line-height:1.5;color:var(--t2)}
.note a,.text-link{text-decoration:underline;text-decoration-color:rgb(163 163 163/.4);text-underline-offset:3px}
.stack{display:flex;flex-direction:column;gap:8px}
.progress{height:6px;border-radius:3px;background:#1a1a1a;overflow:hidden}
.progress span{display:block;height:100%;background:var(--accent)}
.card{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:16px 18px;border-radius:12px;background:var(--surface);box-shadow:0 0 0 1px var(--ring);transition:background-color .15s var(--ease),box-shadow .15s var(--ease)}
a.card:hover{background:var(--hover);box-shadow:0 0 0 1px var(--ring-strong)}
.card b{display:block;font-size:15px;font-weight:600;letter-spacing:-.01em}
.card small{display:flex;gap:7px;align-items:center;font-size:13px;color:var(--t2);margin-top:4px;line-height:1.4}
.rows{border-radius:12px;background:var(--surface);box-shadow:0 0 0 1px var(--ring);font-size:13px}
.row{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:12px 18px}
.row+.row{border-top:1px solid rgb(255 255 255/.07)}
.row>span:first-child{flex:none;color:var(--t2)}
.row>span:last-child{display:flex;justify-content:flex-end;gap:7px;align-items:center;text-align:right;overflow-wrap:anywhere}
.actions{display:flex;flex-wrap:wrap;gap:8px}
.actions form{display:contents}
details summary{cursor:pointer;font-size:13px;color:var(--t2);transition:color .15s var(--ease)}
details summary:hover{color:var(--t1)}
details[open] summary{margin-bottom:12px}
pre{padding:14px 16px;border-radius:12px;background:var(--surface);box-shadow:0 0 0 1px var(--ring);font-family:var(--mono);font-size:12px;line-height:1.55;color:var(--t2);white-space:pre-wrap;overflow-wrap:anywhere}
.code{font-family:var(--mono);font-size:30px;font-weight:500;letter-spacing:.14em;text-align:center;padding:18px;border-radius:12px;background:var(--surface);box-shadow:0 0 0 1px var(--ring-strong);user-select:all;overflow-wrap:anywhere}
ol.steps{list-style:none;padding:0;display:flex;flex-direction:column;gap:16px}
ol.steps li{display:grid;grid-template-columns:26px 1fr;gap:12px;font-size:15px;line-height:1.5;letter-spacing:-.005em}
ol.steps li>span:first-child{width:26px;height:26px;border-radius:13px;box-shadow:0 0 0 1px var(--ring-strong);display:grid;place-items:center;font-size:12px;font-weight:600;color:var(--t2)}
ol.steps li.done>span:first-child{background:var(--ok);box-shadow:none;color:#000}
ol.steps li.todo{color:var(--t2)}
ol.steps li>div{display:flex;flex-direction:column;gap:12px}
.confirm{border-radius:12px;background:color-mix(in oklch,var(--err) 7%,var(--surface));box-shadow:0 0 0 1px color-mix(in oklch,var(--err) 55%,transparent);padding:18px;display:flex;flex-direction:column;gap:12px;font-size:15px;line-height:1.5}
.text-button{color:var(--t2);transition:color .15s var(--ease)}
.text-button:hover{color:var(--t1)}
@media (max-width:600px){
  .top,.foot{padding:16px 20px}
  main{place-items:start center;padding:40px 20px 32px}
  h1{font-size:34px}
}
@media (hover:none){kbd{display:none}}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
`;

export const PAGE_CSP = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'";

export function renderPage({ title, heading, pill, refresh, body, footer = '' }) {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
${refresh ? `<meta http-equiv="refresh" content="${Number(refresh)}">\n` : ''}<title>${escapeHtml(title)}</title>
<!-- Unslop methodology: Damir Sokolovsky (@heydamir), CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/); adapted for this page. -->
<style>${STYLE}</style>
</head>
<body>
<header class="top">
  <a class="brand" href="/umbrel"><b>T3</b><span>${escapeHtml(heading.replace(/^T3 /, ''))}</span></a>
  ${pill ? `<span class="pill" role="status"><span class="dot ${pill.tone}" aria-hidden="true"></span>${escapeHtml(pill.label)}</span>` : ''}
</header>
<main>
${body}
</main>
<footer class="foot">${footer}</footer>
</body>
</html>`;
}

export function formatMegabytes(bytes) {
  return `${Math.round(bytes / 1e6)} MB`;
}
