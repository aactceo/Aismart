// Regenerate: node distro/branding/render.js distro/branding  (needs Playwright + Noto Sans Arabic)
// Renders Nour boot artwork with Chromium (correct Arabic shaping). Output: distro/branding/*.png
const { chromium } = require('playwright');
const OUT = process.argv[2];
const sun = (size) => `
<svg width="${size}" height="${size}" viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg">
  <circle cx="32" cy="32" r="11" fill="#E0A43A"/>
  <g stroke="#E0A43A" stroke-width="3.2" stroke-linecap="round">
    <path d="M32 9v6M32 49v6M9 32h6M49 32h6M15.7 15.7l4.3 4.3M44 44l4.3 4.3M15.7 48.3L20 44M44 20l4.3-4.3"/>
  </g></svg>`;
const css = `
  *{margin:0;padding:0;box-sizing:border-box}
  body{font-family:"Noto Sans Arabic","Noto Sans",sans-serif;color:#F5EFE4}
  .bg{width:100vw;height:100vh;background:radial-gradient(ellipse at 50% 38%,#243246 0%,#17202B 55%,#0F151D 100%);
      display:flex;flex-direction:column;align-items:center;justify-content:center;gap:var(--gap)}
  .ar{font-size:var(--ar);font-weight:700;line-height:1}
  .en{font-size:var(--en);letter-spacing:.35em;color:#E0A43A;font-family:"Noto Sans",sans-serif;font-weight:600}
  .tag{font-size:var(--tag);color:#A9B4C2;font-family:"Noto Sans",sans-serif}`;
const page = (w, h, s) => `<html><head><style>${css}
  :root{--gap:${s.gap}px;--ar:${s.ar}px;--en:${s.en}px;--tag:${s.tag}px}</style></head><body>
  <div class="bg" style="${s.topPad ? `justify-content:flex-start;padding-top:${s.topPad}px` : ''}">
  ${sun(s.sun)}<div class="ar">نور</div><div class="en">NOUR OS</div>
  ${s.tagline ? `<div class="tag">${s.tagline}</div>` : ''}</div>
  <div style="position:fixed;bottom:${s.footPad}px;width:100%;text-align:center;font-size:${s.foot}px;color:#7F8A99;font-family:'Noto Sans',sans-serif">
  Developed by a.altarawneh</div></body></html>`;
(async () => {
  const b = await chromium.launch();
  const shot = async (name, w, h, html, transparent=false) => {
    const p = await b.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    await p.setContent(html); await p.evaluate(() => document.fonts.ready);
    await p.screenshot({ path: `${OUT}/${name}`, omitBackground: transparent }); await p.close();
  };
  // Live ISO boot menu background: menu entries are drawn by the bootloader in the lower part.
  await shot('boot-splash.png', 800, 600, page(800, 600, {sun: 96, ar: 64, en: 20, tag: 14, gap: 10, topPad: 70,
    tagline: 'نظام تشغيل ذكي · An intelligent operating system', foot: 13, footPad: 14}));
  // Installed system GRUB background.
  await shot('grub-background.png', 1920, 1080, page(1920, 1080, {sun: 150, ar: 110, en: 30, tag: 0, gap: 16, topPad: 200, foot: 22, footPad: 40}));
  // Plymouth (boot splash) logo on a transparent background.
  await shot('plymouth-logo.png', 360, 300, `<html><head><style>${css}
    body{background:transparent} .w{display:flex;flex-direction:column;align-items:center;gap:8px;padding-top:10px}
    :root{--ar:72px;--en:20px}</style></head><body><div class="w">${sun(110)}<div class="ar">نور</div><div class="en">NOUR OS</div></div></body></html>`, true);
  await b.close();
})();
