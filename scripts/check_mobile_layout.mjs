/**
 * check_mobile_layout.mjs — Headless Chromium mobile layout check at 390px viewport.
 *
 * Serves ./dist locally on an ephemeral port, opens every route at 390x844,
 * exercises interactive standings tabs on Home, and FAILS if:
 *   - Any visible <table> is wider than its parent container (horizontal scroll/cutoff)
 *   - The document itself overflows horizontally beyond 390px
 *   - Any console/page runtime error occurs while rendering a route
 */

import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DIST_DIR = path.resolve(__dirname, '..', 'dist');
const VIEWPORT = { width: 390, height: 844 };

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
};

function startStaticServer() {
  return new Promise((resolve, reject) => {
    if (!fs.existsSync(DIST_DIR)) {
      reject(new Error(`dist/ not found at ${DIST_DIR}. Run "npm run build" first.`));
      return;
    }
    const server = http.createServer((req, res) => {
      const urlPath = (req.url || '/').split('?')[0];
      const safeRel = path.normalize(urlPath === '/' ? 'index.html' : urlPath.replace(/^\/+/, ''));
      const fullPath = path.join(DIST_DIR, safeRel);
      if (!fullPath.startsWith(DIST_DIR) || !fs.existsSync(fullPath) || fs.statSync(fullPath).isDirectory()) {
        res.writeHead(404);
        res.end('Not found');
        return;
      }
      const ext = path.extname(fullPath).toLowerCase();
      res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
      fs.createReadStream(fullPath).pipe(res);
    });
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      resolve({ server, baseUrl: `http://127.0.0.1:${addr.port}` });
    });
    server.on('error', reject);
  });
}

async function auditTablesOnPage(page, routeLabel) {
  return page.evaluate((label) => {
    const failures = [];
    const docOverflow = document.documentElement.scrollWidth - window.innerWidth;
    if (docOverflow > 1) {
      failures.push(
        `${label}: page horizontal overflow (scrollWidth=${document.documentElement.scrollWidth}px > viewport=${window.innerWidth}px)`
      );
    }

    const tables = Array.from(document.querySelectorAll('table'));
    let visibleCount = 0;
    tables.forEach((tbl, idx) => {
      const style = window.getComputedStyle(tbl);
      if (style.display === 'none' || style.visibility === 'hidden') return;
      const rect = tbl.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) return;

      // Skip tables inside a [hidden] ancestor
      if (tbl.closest('[hidden]')) return;

      visibleCount += 1;
      const container = tbl.closest('.table-wrap') || tbl.parentElement;
      const containerW = container ? container.clientWidth : window.innerWidth;
      const tableW = Math.ceil(tbl.scrollWidth);
      if (tableW > containerW + 1) {
        const headers = Array.from(tbl.querySelectorAll('thead th'))
          .filter((th) => window.getComputedStyle(th).display !== 'none')
          .map((th) => th.textContent.trim())
          .join(' | ');
        failures.push(
          `${label} table #${idx + 1} [${headers}]: table=${tableW}px > container=${containerW}px (overflow +${tableW - containerW}px)`
        );
      }
    });
    return { visibleCount, failures };
  }, routeLabel);
}

async function run() {
  const { server, baseUrl } = await startStaticServer();
  const browser = await chromium.launch({ headless: true });
  const failures = [];
  let totalTablesChecked = 0;

  try {
    const context = await browser.newContext({ viewport: VIEWPORT });
    const page = await context.newPage();

    const pageErrors = [];
    page.on('pageerror', (err) => pageErrors.push(err.message));

    const routes = [
      { hash: '#/', label: 'Home (#/)' },
      { hash: '#/matches', label: 'Matches (#/matches)' },
      { hash: '#/squad', label: 'Squad (#/squad)' },
      { hash: '#/moves', label: 'Moves (#/moves)' },
      { hash: '#/about', label: 'About (#/about)' },
    ];

    for (const r of routes) {
      await page.goto(`${baseUrl}/${r.hash}`, { waitUntil: 'networkidle' });
      await page.waitForFunction(() => !document.querySelector('.loading-state'), { timeout: 10000 });
      await page.waitForTimeout(150);

      const res = await auditTablesOnPage(page, r.label);
      totalTablesChecked += res.visibleCount;
      failures.push(...res.failures);
      console.log(`[check_mobile_layout] ${r.label}: ${res.visibleCount} visible tables checked (${res.failures.length} issues)`);

      // On Home, also switch through Champions League & Domestic Cups tabs so their tables are audited too
      if (r.hash === '#/') {
        for (const tab of ['cl', 'cups']) {
          const btn = page.locator(`[data-standings-tab="${tab}"]`);
          if (await btn.count()) {
            await btn.click();
            await page.waitForTimeout(100);
            const tabRes = await auditTablesOnPage(page, `${r.label} [tab=${tab}]`);
            totalTablesChecked += tabRes.visibleCount;
            failures.push(...tabRes.failures);
            console.log(
              `[check_mobile_layout] ${r.label} [tab=${tab}]: ${tabRes.visibleCount} visible tables checked (${tabRes.failures.length} issues)`
            );
          }
        }
      }
    }

    if (pageErrors.length) {
      for (const e of pageErrors) failures.push(`Runtime pageerror: ${e}`);
    }
  } finally {
    await browser.close();
    server.close();
  }

  if (failures.length) {
    console.error('\n[check_mobile_layout] FAILED:');
    for (const f of failures) console.error(`  - ${f}`);
    process.exit(1);
  }

  console.log(`\n[check_mobile_layout] OK — all ${totalTablesChecked} visible tables fit within 390px containers!`);
}

run().catch((err) => {
  console.error('[check_mobile_layout] ERROR:', err);
  process.exit(1);
});
