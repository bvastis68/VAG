#!/usr/bin/env node
// Renders a VAG client one-pager PDF from a JSON spec.
// Usage: node build_one_pager.js <one-pager.json> <output.pdf> [--html out.html]

const fs = require('fs');
const path = require('path');

const SKILL_DIR = path.resolve(__dirname, '..');
const FONT_DIR = path.join(SKILL_DIR, 'assets', 'fonts');
const DISCLAIMER_PATH = path.join(SKILL_DIR, 'references', 'disclaimer.md');

const LIMITS = {
  title: 70,
  subtitle: 140,
  statValue: 20,
  statLabel: 80,
  situation: { min: 2, max: 3, chars: 160 },
  recommendations: { exact: 3, chars: 200 },
  allocation: { min: 2, max: 6 },
  taxImpact: { min: 2, max: 4, chars: 60 },
  nextSteps: { min: 2, max: 4, chars: 110 },
};

// ---------- validation ----------

function validate(spec) {
  const errors = [];
  const warnings = [];
  const need = (cond, msg) => { if (!cond) errors.push(msg); };
  const str = (v) => typeof v === 'string' && v.trim().length > 0;
  const capped = (v, n, field) => { if (str(v) && v.length > n) errors.push(`${field} is ${v.length} chars; limit ${n}`); };

  need(spec.client && str(spec.client.name), 'client.name is required');
  need(str(spec.date), 'date is required (e.g. "December 2026")');
  need(str(spec.title), 'title is required');
  capped(spec.title, LIMITS.title, 'title');
  capped(spec.subtitle, LIMITS.subtitle, 'subtitle');

  need(spec.stat && str(spec.stat.value) && str(spec.stat.label), 'stat.value and stat.label are required');
  if (spec.stat) {
    capped(spec.stat.value, LIMITS.statValue, 'stat.value');
    capped(spec.stat.label, LIMITS.statLabel, 'stat.label');
  }

  const list = (key, rule) => {
    const v = spec[key];
    if (!Array.isArray(v)) { errors.push(`${key} must be a list`); return []; }
    if (rule.exact !== undefined && v.length !== rule.exact) errors.push(`${key} needs exactly ${rule.exact} items; has ${v.length}`);
    if (rule.min !== undefined && v.length < rule.min) errors.push(`${key} needs at least ${rule.min} items; has ${v.length}`);
    if (rule.max !== undefined && v.length > rule.max) errors.push(`${key} allows at most ${rule.max} items; has ${v.length}`);
    return v;
  };

  list('situation', LIMITS.situation).forEach((s, i) => capped(s, LIMITS.situation.chars, `situation[${i}]`));

  list('recommendations', LIMITS.recommendations).forEach((r, i) => {
    need(r && str(r.headline), `recommendations[${i}].headline is required`);
    capped(r && r.detail, LIMITS.recommendations.chars, `recommendations[${i}].detail`);
  });

  if (spec.allocation) {
    if (!Array.isArray(spec.allocation.rows)) {
      errors.push('allocation.rows must be a list');
    } else {
      const r = spec.allocation.rows;
      if (r.length < LIMITS.allocation.min || r.length > LIMITS.allocation.max) {
        errors.push(`allocation.rows needs ${LIMITS.allocation.min}-${LIMITS.allocation.max} rows; has ${r.length}`);
      }
      for (const col of ['current', 'proposed']) {
        const sum = r.reduce((a, x) => a + Number(x[col] || 0), 0);
        if (Math.abs(sum - 100) > 0.5) errors.push(`allocation ${col} sums to ${sum}%; must be 100%`);
      }
      r.forEach((x, i) => need(str(x.label), `allocation.rows[${i}].label is required`));
    }
  }

  list('tax_impact', LIMITS.taxImpact).forEach((t, i) => {
    need(t && str(t.label) && str(t.value), `tax_impact[${i}] needs label and value`);
    capped(t && t.label, LIMITS.taxImpact.chars, `tax_impact[${i}].label`);
  });

  list('next_steps', LIMITS.nextSteps).forEach((n, i) => {
    need(n && str(n.action) && str(n.owner), `next_steps[${i}] needs action and owner`);
    capped(n && n.action, LIMITS.nextSteps.chars, `next_steps[${i}].action`);
  });

  // House writing rules: flag, do not block.
  const strings = [];
  (function walk(v) {
    if (typeof v === 'string') strings.push(v);
    else if (v && typeof v === 'object') Object.values(v).forEach(walk);
  })(spec);
  const text = strings.join('\n');
  if (/\u2014/.test(text)) warnings.push('Contains em dashes. House style: rewrite as two sentences or use a comma.');
  if (/;/.test(text)) warnings.push('Contains semicolons. House style: split the sentence.');
  if (/guarantee/i.test(text)) warnings.push('Uses "guarantee". Check the claim with compliance before sending.');

  return { errors, warnings };
}

// ---------- rendering ----------

const esc = (s) => String(s ?? '')
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function fontFace(family, file, weight) {
  const data = fs.readFileSync(path.join(FONT_DIR, file)).toString('base64');
  return `@font-face{font-family:'${family}';font-weight:${weight};font-style:normal;src:url(data:font/woff2;base64,${data}) format('woff2');}`;
}

function readDisclaimer() {
  const raw = fs.readFileSync(DISCLAIMER_PATH, 'utf8');
  const isDraft = /^STATUS:\s*DRAFT/m.test(raw);
  const body = raw
    .split('\n')
    .filter((l) => !/^STATUS:/.test(l) && !/^#/.test(l) && !/^<!--/.test(l))
    .join(' ')
    .replace(/\s+/g, ' ')
    .trim();
  return { body, isDraft };
}

function allocationRows(rows) {
  return rows.map((r) => {
    const cur = Number(r.current), pro = Number(r.proposed);
    const delta = pro - cur;
    const sign = delta > 0 ? '+' : '';
    const deltaCls = delta > 0 ? 'up' : delta < 0 ? 'down' : 'flat';
    return `
      <div class="arow">
        <div class="alabel">${esc(r.label)}</div>
        <div class="abars">
          <div class="bar cur" style="width:${cur}%"></div>
          <div class="bar pro" style="width:${pro}%"></div>
        </div>
        <div class="anums"><span>${cur}%</span><span class="arrow">&rarr;</span><span class="strong">${pro}%</span>
          <span class="delta ${deltaCls}">${delta === 0 ? '' : sign + delta + ' pts'}</span></div>
      </div>`;
  }).join('');
}

function render(spec) {
  const d = readDisclaimer();
  const adv = Object.assign({
    name: 'Billy Vastis',
    title: 'Senior Wealth Advisor & Portfolio Manager',
    firm: 'RBC Dominion Securities',
  }, spec.advisor || {});
  const contact = [adv.phone, adv.email].filter(Boolean).map(esc).join(' &nbsp;|&nbsp; ');

  const fonts = [
    fontFace('Playfair Display', 'playfair-display-latin-400-normal.woff2', 400),
    fontFace('Playfair Display', 'playfair-display-latin-700-normal.woff2', 700),
    fontFace('DM Sans', 'dm-sans-latin-400-normal.woff2', 400),
    fontFace('DM Sans', 'dm-sans-latin-500-normal.woff2', 500),
    fontFace('DM Sans', 'dm-sans-latin-700-normal.woff2', 700),
  ].join('\n');

  const alloc = spec.allocation && spec.allocation.rows ? `
      <section>
        <h2>${esc(spec.allocation.heading || 'Allocation shift')}</h2>
        <div class="legend"><span class="sw cur"></span>Current <span class="sw pro"></span>Proposed</div>
        ${allocationRows(spec.allocation.rows)}
        ${spec.allocation.note ? `<p class="note">${esc(spec.allocation.note)}</p>` : ''}
      </section>` : '';

  return `<!doctype html>
<html><head><meta charset="utf-8"><title>${esc(spec.client.name)} | ${esc(spec.title)}</title>
<style>
${fonts}
:root{--navy:#14233c;--navy2:#22385c;--gold:#b8924a;--gold2:#e7d7b5;--cream:#f8f4ec;--ink:#1d2433;--muted:#5d6676;--rule:#ddd3c0;--red:#9a3b2f;}
@page{size:Letter;margin:0}
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:8.5in;height:11in}
body{font-family:'DM Sans',sans-serif;color:var(--ink);background:var(--cream);font-size:9.6pt;line-height:1.38;display:flex;flex-direction:column}
.band{background:var(--navy);color:#fff;padding:.32in .55in .26in;display:flex;justify-content:space-between;align-items:flex-end;border-bottom:4px solid var(--gold)}
.brand{font-family:'Playfair Display',serif;font-weight:700;letter-spacing:.14em;font-size:11pt;color:var(--gold)}
.brand small{display:block;font-family:'DM Sans',sans-serif;font-weight:400;letter-spacing:.06em;font-size:7.6pt;color:#c9d0dc;margin-top:3px}
.meta{text-align:right;font-size:8pt;color:#c9d0dc;line-height:1.5}
.meta b{color:#fff;font-weight:500}
main{flex:1;padding:.3in .55in .1in;display:flex;flex-direction:column}
h1{font-family:'Playfair Display',serif;font-weight:700;font-size:21pt;line-height:1.15;color:var(--navy)}
.sub{color:var(--muted);font-size:10.2pt;margin-top:5px}
.hero{display:flex;gap:.28in;align-items:stretch;margin-top:.2in}
.hero .lead{flex:1}
.stat{width:2.45in;background:var(--navy);color:#fff;border-left:5px solid var(--gold);padding:.14in .18in;display:flex;flex-direction:column;justify-content:center}
.stat .v{font-family:'Playfair Display',serif;font-weight:700;font-size:18pt;white-space:nowrap;color:var(--gold);line-height:1.05}
.stat .l{font-size:8.2pt;color:#dfe4ec;margin-top:5px}
h2{font-family:'Playfair Display',serif;font-weight:700;font-size:11.5pt;color:var(--navy);padding-bottom:4px;border-bottom:1px solid var(--rule);margin-bottom:7px}
section{margin-top:.2in}
ul.sit{list-style:none}
ul.sit li{padding-left:12px;position:relative;margin-bottom:4px}
ul.sit li:before{content:'';position:absolute;left:0;top:.55em;width:5px;height:5px;background:var(--gold)}
.cols{display:flex;gap:.3in}
.cols>div{flex:1}
ol.rec{list-style:none;counter-reset:r}
ol.rec li{counter-increment:r;display:flex;gap:9px;margin-bottom:8px}
ol.rec li:before{content:counter(r);flex:0 0 20px;height:20px;border-radius:50%;background:var(--gold);color:#fff;font-weight:700;font-size:9pt;display:flex;align-items:center;justify-content:center;margin-top:1px}
ol.rec b{display:block;color:var(--navy);font-weight:700}
.legend{font-size:7.8pt;color:var(--muted);margin-bottom:5px;display:flex;align-items:center;gap:5px}
.sw{display:inline-block;width:10px;height:7px;margin-left:6px}
.sw:first-child{margin-left:0}
.sw.cur,.bar.cur{background:#b9c1cf}
.sw.pro,.bar.pro{background:var(--navy)}
.arow{display:grid;grid-template-columns:1.25in 1fr 1.25in;gap:8px;align-items:center;margin-bottom:5px}
.alabel{font-size:8.8pt}
.abars{display:flex;flex-direction:column;gap:2px}
.bar{height:6px;min-width:1px}
.anums{font-size:8.4pt;color:var(--muted);display:flex;gap:4px;align-items:baseline}
.anums .strong{color:var(--ink);font-weight:700}
.delta{font-size:7.6pt;margin-left:auto}
.delta.up{color:var(--navy);font-weight:700} .delta.down{color:var(--muted)}
.note{font-size:7.8pt;color:var(--muted);margin-top:4px}
table{width:100%;border-collapse:collapse}
.tax td{padding:5px 0;border-bottom:1px solid var(--rule)}
.tax td:last-child{text-align:right;font-weight:700;color:var(--navy)}
.steps th{font-size:7.6pt;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);text-align:left;font-weight:500;padding-bottom:4px;border-bottom:1px solid var(--rule)}
.steps td{padding:6px 0;border-bottom:1px solid var(--rule);vertical-align:top}
.steps td.o{width:.95in;font-weight:700;color:var(--navy)}
.steps td.w{width:1.05in;text-align:right;color:var(--muted)}
.spacer{flex:1}
footer{padding:.14in .55in .28in;border-top:1px solid var(--rule);font-size:6.5pt;line-height:1.35;color:var(--muted)}
footer .who{display:flex;justify-content:space-between;font-size:8pt;color:var(--ink);margin-bottom:6px}
footer .who b{font-weight:700;color:var(--navy)}
.draft{color:var(--red);font-weight:700;letter-spacing:.06em;text-transform:uppercase}
</style></head>
<body>
  <div class="band">
    <div class="brand">VASTIS ADVISORY GROUP<small>${esc(adv.firm)}</small></div>
    <div class="meta">Prepared for <b>${esc(spec.client.name)}</b><br>${esc(spec.date)}</div>
  </div>
  <main>
    <div class="hero">
      <div class="lead">
        <h1>${esc(spec.title)}</h1>
        ${spec.subtitle ? `<p class="sub">${esc(spec.subtitle)}</p>` : ''}
      </div>
      <div class="stat"><div class="v">${esc(spec.stat.value)}</div><div class="l">${esc(spec.stat.label)}</div></div>
    </div>

    <section>
      <h2>Where you are today</h2>
      <ul class="sit">${spec.situation.map((s) => `<li>${esc(s)}</li>`).join('')}</ul>
    </section>

    <div class="cols">
      <div>
        <section>
          <h2>What we recommend</h2>
          <ol class="rec">${spec.recommendations.map((r) => `<li><div><b>${esc(r.headline)}</b>${r.detail ? esc(r.detail) : ''}</div></li>`).join('')}</ol>
        </section>
      </div>
      <div>
        ${alloc}
        <section>
          <h2>${esc(spec.tax_heading || 'Tax impact (estimates)')}</h2>
          <table class="tax">${spec.tax_impact.map((t) => `<tr><td>${esc(t.label)}</td><td>${esc(t.value)}</td></tr>`).join('')}</table>
        </section>
      </div>
    </div>

    <section>
      <h2>Next steps</h2>
      <table class="steps">
        <tr><th>Action</th><th>Owner</th><th style="text-align:right">By</th></tr>
        ${spec.next_steps.map((n) => `<tr><td>${esc(n.action)}</td><td class="o">${esc(n.owner)}</td><td class="w">${esc(n.due || '')}</td></tr>`).join('')}
      </table>
    </section>
    <div class="spacer"></div>
  </main>
  <footer>
    <div class="who"><span><b>${esc(adv.name)}</b>, ${esc(adv.title)}</span><span>${contact}</span></div>
    ${d.isDraft ? '<span class="draft">Draft disclaimer, not for client distribution. </span>' : ''}${esc(d.body)}
  </footer>
</body></html>`;
}

// ---------- PDF ----------

function findChrome() {
  const candidates = [
    process.env.CHROME_PATH,
    '/opt/pw-browsers/chromium',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ].filter(Boolean);
  for (const c of candidates) {
    try { if (fs.statSync(c).isFile()) return c; } catch (_) { /* next */ }
  }
  return undefined; // fall back to puppeteer's bundled browser
}

async function toPdf(html, outPath) {
  const puppeteer = require('puppeteer');
  const browser = await puppeteer.launch({
    executablePath: findChrome(),
    args: ['--no-sandbox', '--disable-dev-shm-usage'],
  });
  try {
    const page = await browser.newPage();
    await page.setContent(html, { waitUntil: 'load' });
    await page.evaluateHandle('document.fonts.ready');
    // Overflow check: content must fit the 11in page.
    const overflow = await page.evaluate(() => document.body.scrollHeight - document.body.clientHeight);
    await page.pdf({ path: outPath, format: 'Letter', printBackground: true, preferCSSPageSize: true });
    return overflow;
  } finally {
    await browser.close();
  }
}

function countPages(pdfPath) {
  const buf = fs.readFileSync(pdfPath).toString('latin1');
  return (buf.match(/\/Type\s*\/Page(?!s)/g) || []).length;
}

async function main() {
  const args = process.argv.slice(2);
  const htmlIdx = args.indexOf('--html');
  const htmlOut = htmlIdx >= 0 ? args.splice(htmlIdx, 2)[1] : null;
  const [inPath, outPath] = args;
  if (!inPath || !outPath) {
    console.error('Usage: node build_one_pager.js <one-pager.json> <output.pdf> [--html out.html]');
    process.exit(2);
  }

  const spec = JSON.parse(fs.readFileSync(inPath, 'utf8'));
  const { errors, warnings } = validate(spec);
  warnings.forEach((w) => console.warn(`WARN  ${w}`));
  if (errors.length) {
    errors.forEach((e) => console.error(`ERROR ${e}`));
    process.exit(1);
  }

  const html = render(spec);
  if (htmlOut) fs.writeFileSync(htmlOut, html);
  const overflow = await toPdf(html, outPath);
  const pages = countPages(outPath);
  if (pages !== 1 || overflow > 0) {
    fs.unlinkSync(outPath); // never leave a multi-page PDF where it could be sent
    console.error(`ERROR Content runs past one page (${pages} pages, ${overflow}px overflow). Shorten text and rebuild.`);
    process.exit(1);
  }
  console.log(`OK    ${outPath} (1 page)`);
}

if (require.main === module) {
  main().catch((e) => { console.error(e); process.exit(1); });
}

module.exports = { validate, render };
