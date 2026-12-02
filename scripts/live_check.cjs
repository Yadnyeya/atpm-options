#!/usr/bin/env node
/*
 * Live check for the four options-lab pages (P11).
 *
 * Usage:
 *   [BASE_URL=http://localhost:5180] PW_EXE=<chromium> \
 *     node scripts/live_check.cjs <path-to-playwright-core> <out-dir> [ticker ...]
 *
 * Tickers default to USATECH (space or comma separated; every one is run). The Chromium
 * binary comes from the env var PW_EXE; BASE_URL defaults to http://localhost:5180.
 * Only playwright-core is required (loaded via the path arg). No other dependency.
 */
'use strict';

const fs = require('fs');

const { chromium } = require(process.argv[2]);

const OUT_DIR = process.argv[3] || 'live_check_out';
const TICKERS = process.argv.slice(4).flatMap((a) => a.split(',')).filter(Boolean);
if (TICKERS.length === 0) TICKERS.push('USATECH');
const BASE = process.env.BASE_URL || 'http://localhost:5180';
const HARD_MS = 8 * 60 * 1000; // 8 minutes hard budget for the whole run

const waitMs = (ms) => new Promise((r) => setTimeout(r, ms));

const state = { ok: 0, skip: 0, bad: 0, httpErrors: [], pageErrors: [], consoleErrors: [], currentStep: 'init', searchChecked: false };

// Tickers whose vol source is VXN (Nasdaq-100 implied vol); every other ticker uses realized vol.
const VXN_TICKERS = new Set(['USATECH', 'QQQ', 'I:NDX']);
const NOTE_SEL = '[data-testid="ticker-search-note"]';
// Quoted attribute value: symbols such as I:NDX are not valid in a CSS id.
const optSel = (sym) => `[data-testid="ticker-option-${sym}"]`;

function logOk(desc, seen) {
  state.ok += 1;
  console.log(`OK   ${desc}${seen !== undefined && seen !== null ? ` (seen: ${seen})` : ''}`);
}
function logSkip(desc, seen) {
  state.skip += 1;
  console.log(`SKIP ${desc}${seen !== undefined && seen !== null ? ` (seen: ${seen})` : ''}`);
}
function logBad(desc, seen) {
  state.bad += 1;
  console.log(`BAD  ${desc}${seen !== undefined && seen !== null ? ` (seen: ${seen})` : ''}`);
}
function check(cond, desc, seen) {
  if (cond) logOk(desc, seen);
  else logBad(desc, seen);
}

async function collectErrors(page) {
  page.on('response', (r) => {
    if (r.status() >= 400) state.httpErrors.push(`${r.status()} ${r.url()}`);
  });
  page.on('pageerror', (e) => state.pageErrors.push(String(e)));
  // A failed request already shows up under HTTP errors; keep the rest.
  page.on('console', (m) => {
    if (m.type() === 'error' && !m.text().startsWith('Failed to load resource')) state.consoleErrors.push(m.text().slice(0, 300));
  });
}

// Wait until no visible loading indicator remains (MUI LinearProgress -> role="progressbar").
async function waitIdle(page) {
  await page.locator('[role="progressbar"]').first().waitFor({ state: 'detached', timeout: 15000 }).catch(() => {});
}

async function rowsPresent(page) {
  await page.waitForFunction(
    () => document.querySelectorAll('[data-testid^="chain-row"]').length > 0,
    null,
    { timeout: 30000 }
  );
}

// Page is "done" when its main element is visible, nothing says Loading/Calculating, no
// progress bar is up and every market-bar readout is filled. Returns false on timeout.
async function settle(page, label, mainTestid) {
  try {
    await page.locator(`[data-testid="${mainTestid}"]`).first().waitFor({ state: 'visible', timeout: 60000 });
    if (mainTestid === 'chain-status') {
      await page.waitForFunction(() => document.querySelectorAll('[data-testid^="chain-row-"]').length >= 5, null, { timeout: 60000 });
    }
    await waitIdle(page);
    await page.waitForFunction(
      () => !/Loading market data|Calculating/.test(document.body.innerText),
      null,
      { timeout: 60000 }
    );
    await page.waitForFunction(
      () => {
        const r = [...document.querySelectorAll('[data-testid^="readout-"]')];
        return r.length > 0 && r.every((e) => !e.textContent.includes('\u2014'));
      },
      null,
      { timeout: 30000 }
    );
    return true;
  } catch (e) {
    logBad(`${label}: page finished loading`, String(e.message).split('\n')[0]);
    return false;
  }
}

async function waitLoad(page, ticker, spotBefore) {
  await page.waitForFunction(
    () => {
      const st = document.querySelector('[data-testid="market-bar"] [data-testid="polygon-status"]');
      return st && st.textContent.trim() === '';
    },
    null,
    { timeout: 90000 }
  );
  // Old rows stay up while the new chain loads: a real ticker is loaded once its status is live or end of day.
  await page
    .waitForFunction(
      () => /^(Delayed 15 min|End of day)/.test(document.querySelector('[data-testid="chain-status"]')?.textContent || ''),
      null,
      { timeout: 90000 }
    )
    .catch(() => {});
  // The bar keeps the old ticker's numbers until the new /greeks arrives.
  await page
    .waitForFunction(
      (before) => document.querySelector('[data-testid="readout-spot"]')?.textContent !== before,
      spotBefore,
      { timeout: 60000 }
    )
    .catch(() => {});
  await rowsPresent(page);
  await waitIdle(page);
  // The bar is stale (data-stale="true") from the start of a load until the new /greeks has arrived.
  state.currentStep = `${ticker}: wait for the bar to stop being stale`;
  await page.waitForFunction(
    () => document.querySelector('[data-testid="market-bar"]')?.getAttribute('data-stale') === 'false',
    null,
    { timeout: 60000 }
  );
}

const tickerInput = (page) => page.locator('[data-testid="market-bar"] [data-setting="market.ticker"] input').first();

// Click the search box and type; MUI debounces the request, so callers wait for the option, not a timer.
async function typeInBox(page, str) {
  const input = tickerInput(page);
  await input.click();
  await input.fill(str);
}

// Load a ticker the way a user does: type it, pick the option; Enter when it is not listed.
async function loadTicker(page, ticker) {
  state.currentStep = `${ticker}: load by search`;
  await typeInBox(page, ticker);
  const opt = page.locator(optSel(ticker)).first();
  try {
    await opt.waitFor({ state: 'visible', timeout: 6000 });
    await opt.click();
  } catch (e) {
    await page.keyboard.press('Enter');
    console.log(`NOTE ${ticker}: loaded by Enter (not in the list)`);
  }
}

// Type `query`; the first option must be `sym`. The old list stays up until the answer for the new
// text arrives, so poll (up to 6 s) until the first option is `sym` or the "list is building" note
// is on screen (SKIP). On timeout report BAD with the first three option ids seen.
async function searchFirstCheck(page, label, query, sym) {
  const desc = `${label}: typing "${query}" lists ${sym} first`;
  await typeInBox(page, query);
  const outcome = await page
    .waitForFunction(
      ([want, noteSel]) => {
        if (document.querySelector(noteSel)) return 'note';
        const first = document.querySelector('[data-testid^="ticker-option-"]');
        return first && first.getAttribute('data-testid') === want ? 'ok' : false;
      },
      [`ticker-option-${sym}`, NOTE_SEL],
      { timeout: 6000 }
    )
    .then((h) => h.jsonValue())
    .catch(() => null);
  if (outcome === 'note') {
    const note = page.locator(NOTE_SEL).first();
    logSkip(desc, `note: ${((await note.textContent().catch(() => '')) || '').trim()}`);
    return;
  }
  const ids = await page.locator('[data-testid^="ticker-option-"]').evaluateAll((els) => els.slice(0, 3).map((e) => e.getAttribute('data-testid')));
  check(outcome === 'ok', desc, ids.length ? ids.join(', ') : 'no option on screen');
}

// New search-box checks, run once on the first page, before the first ticker is loaded.
async function searchChecks(page) {
  const loaded = await tickerInput(page).inputValue();

  await searchFirstCheck(page, 'search by name', 'apple', 'AAPL');
  await searchFirstCheck(page, 'search by symbol', 'spy', 'SPY');

  await typeInBox(page, '');
  await page.locator(optSel('USATECH')).first().waitFor({ state: 'visible', timeout: 6000 }).catch(() => {});
  const listed = await page.locator(optSel('USATECH')).count();
  check(listed > 0, 'class data listed: empty box lists ticker-option-USATECH', `${listed} option(s)`);

  const spotBefore = await text(page, 'readout-spot');
  await typeInBox(page, 'zz');
  await page.keyboard.press('Escape');
  await tickerInput(page).blur();
  await page
    .waitForFunction(
      (v) => document.querySelector('[data-testid="market-bar"] [data-setting="market.ticker"] input')?.value === v,
      loaded,
      { timeout: 3000 }
    )
    .catch(() => {});
  await waitMs(1000); // a wrongly started load would show up as a changed spot
  const value = await tickerInput(page).inputValue();
  const spotAfter = await text(page, 'readout-spot');
  check(
    value === loaded && spotAfter === spotBefore,
    'typing does not reload: after "zz" + Escape + blur the box shows the loaded ticker and spot is unchanged',
    `box "${value}" (loaded "${loaded}"), spot "${spotBefore}" -> "${spotAfter}"`
  );
}

async function text(page, testid) {
  const el = page.locator(`[data-testid="${testid}"]`).first();
  await el.waitFor({ state: 'visible', timeout: 20000 });
  return (await el.textContent()).trim();
}

function legCount(str) {
  const m = /(\d+)\s*leg/.exec(str);
  return m ? Number(m[1]) : null;
}

async function waitForUrl(page, suffix) {
  await page.waitForFunction(
    (s) => location.pathname.endsWith(s) || location.href.endsWith(s),
    suffix,
    { timeout: 30000 }
  );
}

// Move between pages the way a user does: click the step link, no reload.
async function goStep(page, id) {
  await page.locator(`[data-testid="step-${id}"]`).click();
  await waitForUrl(page, `/${id}`);
}

async function shot(page, ticker, name) {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  await page.screenshot({ path: `${OUT_DIR}/${ticker}-${name}.png`, fullPage: true });
}

// Plotly trace names of the chart under a test id (react-plotly keeps them on the graph div's `data`).
async function traceNames(page, testid) {
  return page.evaluate((tid) => {
    const gd = document.querySelector(`[data-testid="${tid}"] .js-plotly-plot`);
    return gd && Array.isArray(gd.data) ? gd.data.map((t) => t.name) : null;
  }, testid);
}

async function waitForTrace(page, testid, name) {
  const start = Date.now();
  while (Date.now() - start < 30000) {
    const names = await traceNames(page, testid);
    if (names && names.includes(name)) return true;
    await waitMs(200);
  }
  return false;
}

// The chain panel's scroll container must not scroll sideways, and the put-side Model
// cell of the last row must be fully inside both the container and the viewport.
async function chainFitCheck(page, label) {
  const m = await page.evaluate(() => {
    const box = document.querySelector('[data-testid="chain-scroll"]');
    const rows = document.querySelectorAll('[data-testid^="chain-row"]');
    const cell = rows.length ? rows[rows.length - 1].querySelector('[data-testid^="chain-cell-P-"]') : null;
    if (!box || !cell) return null;
    const b = box.getBoundingClientRect();
    const c = cell.getBoundingClientRect();
    return {
      scrollWidth: box.scrollWidth,
      clientWidth: box.clientWidth,
      cellRight: Math.round(c.right),
      boxRight: Math.round(b.right),
      viewport: window.innerWidth,
    };
  });
  if (!m) {
    logBad(`${label}: chain panel and put Model cell of the last row exist`);
    return;
  }
  check(m.scrollWidth <= m.clientWidth, `${label}: chain panel has no horizontal overflow`, `scrollWidth ${m.scrollWidth} <= clientWidth ${m.clientWidth}`);
  check(m.cellRight <= m.viewport && m.cellRight <= m.boxRight, `${label}: put Model cell of the last row is inside the panel and viewport`, `right ${m.cellRight}, panel ${m.boxRight}, viewport ${m.viewport}`);
}

// Column headers carry data-col and no data-side; value cells carry both.
const headerCount = (page, col) => page.locator(`[data-col="${col}"]:not([data-side])`).count();

// Hover text of the first header of a column; it may sit on the header or on a child (MUI tooltip wrapper).
const headerTitle = (page, col) =>
  page.evaluate((c) => {
    const e = document.querySelector(`[data-col="${c}"]:not([data-side])`);
    return e ? e.getAttribute('title') || e.querySelector('[title]')?.getAttribute('title') || '' : null;
  }, col);

// Wait (5 s) until the number of headers of a column is zero (present=false) or above zero (present=true).
const waitHeader = (page, col, present) =>
  page
    .waitForFunction(
      ([c, want]) => {
        const n = document.querySelectorAll(`[data-col="${c}"]:not([data-side])`).length;
        return want ? n > 0 : n === 0;
      },
      [col, present],
      { timeout: 5000 }
    )
    .then(() => true)
    .catch(() => false);

// Text of the ATM row's value cell for one side and column, or null when the cell is missing.
async function atmSideText(page, side, col) {
  const cell = page.locator(`[data-testid^="chain-row-"][data-atm="true"] [data-side="${side}"][data-col="${col}"]`).first();
  if (!(await cell.count())) return null;
  return (await cell.textContent()).trim();
}
const isNumText = (t) => /^\$?\d[\d,]*(\.\d+)?$/.test(t);

// chain-header and chain-status. Returns true when the status is the live "Delayed 15 min" one.
async function headerStatusChecks(page, ticker) {
  state.currentStep = `${ticker}: header and status`;
  const status = await text(page, 'chain-status');
  const delayed = status.startsWith('Delayed 15 min');
  if (delayed) {
    logOk(`${ticker}: chain-status starts with "Delayed 15 min"`, status);
  } else if (status.startsWith('End of day')) {
    logSkip(`${ticker}: chain-status starts with "Delayed 15 min" (Yahoo fallback in use)`, status);
  } else {
    logBad(`${ticker}: chain-status starts with "Delayed 15 min"`, status);
  }

  const head = await text(page, 'chain-header');
  const up = head.toUpperCase();
  let hasTicker;
  let needle;
  if (ticker === 'USATECH') {
    hasTicker = up.includes('US TECH 100') && !up.includes('NASDAQ');
    check(!up.includes('NASDAQ'), `${ticker}: chain-header does not contain "NASDAQ"`, head.slice(0, 120));
    needle = 'US Tech 100';
  } else {
    const bare = ticker.replace(/^I:/, '').toUpperCase();
    hasTicker = up.includes(ticker.toUpperCase()) || up.includes(bare);
    needle = ticker.replace(/^I:/, '');
  }
  const hasNumber = /\d[\d,]*(\.\d+)?/.test(head.replace(new RegExp(needle, 'i'), ''));
  check(hasTicker && hasNumber, `${ticker}: chain-header shows the ticker and a number`, head.slice(0, 120));
  if (delayed) {
    const signed = /[+\-\u2212]\s?\d/.test(head);
    const phase = /Market closed|Market open|Pre-market|After hours/.exec(head);
    check(signed, `${ticker}: chain-header shows a signed change`, head.slice(0, 120));
    check(!!phase, `${ticker}: chain-header shows the market phase`, phase ? phase[0] : head.slice(0, 120));
    const note = await page.getByText('Options data delayed by 15 minutes.').count();
    check(note > 0, `${ticker}: page prints "Options data delayed by 15 minutes."`, `${note} found`);
  } else {
    logSkip(`${ticker}: chain-header shows a signed change and the market phase`, `chain-status: ${status}`);
  }
  return delayed;
}

// Table content: bid / ask, in-the-money tint, column hover text.
async function tableChecks(page, ticker, delayed) {
  state.currentStep = `${ticker}: table cells and header hover text`;
  if (delayed) {
    for (const [side, name] of [['C', 'call'], ['P', 'put']]) {
      for (const col of ['bid', 'ask']) {
        const t = await atmSideText(page, side, col);
        check(t !== null && isNumText(t), `${ticker}: ATM ${name} ${col} is a number`, t === null ? 'no ATM cell' : `"${t}"`);
      }
    }
  } else {
    logSkip(`${ticker}: ATM bid and ask are numbers`, 'End of day fallback has no bid or ask');
  }

  const itmTrue = await page.locator('[data-itm="true"]').count();
  const itmFalse = await page.locator('[data-itm="false"]').count();
  check(itmTrue > 0 && itmFalse > 0, `${ticker}: cells carry data-itm="true" and data-itm="false"`, `true ${itmTrue}, false ${itmFalse}`);

  const iv = await headerTitle(page, 'iv');
  if (iv === null && !delayed) logSkip(`${ticker}: IV header hover text starts with "Implied volatility"`, 'no IV header (fallback in use)');
  else check(iv !== null && iv.startsWith('Implied volatility'), `${ticker}: IV header hover text starts with "Implied volatility"`, iv === null ? 'no header' : iv.slice(0, 60));
  const model = await headerTitle(page, 'model');
  check(model !== null && /^The lab['\u2019]s own fair value/.test(model), `${ticker}: Model header hover text starts with "The lab's own fair value"`, model === null ? 'no header' : model.slice(0, 60));
}

// Untick Delta -> its headers go; tick it again -> they come back. The menu is closed with Escape each time.
async function columnsChecks(page, ticker) {
  state.currentStep = `${ticker}: columns menu`;
  const label = () => page.locator('.MuiPopover-root, [role="menu"]').getByText('Delta', { exact: true }).first();
  const toggleDelta = async () => {
    await page.locator('[data-testid="chain-columns"]').first().click();
    await label().waitFor({ state: 'visible', timeout: 5000 });
    await label().click();
    await page.keyboard.press('Escape');
    await label().waitFor({ state: 'hidden', timeout: 5000 }).catch(() => {});
  };
  const before = await headerCount(page, 'delta');
  if (before === 0) {
    logSkip(`${ticker}: columns menu: untick Delta`, 'no Delta header to start with');
    return;
  }
  await toggleDelta();
  check(await waitHeader(page, 'delta', false), `${ticker}: columns menu: unticking Delta removes the data-col="delta" headers`, `${await headerCount(page, 'delta')} left`);
  await toggleDelta();
  check(await waitHeader(page, 'delta', true), `${ticker}: columns menu: ticking Delta brings the headers back`, `${await headerCount(page, 'delta')} found`);
}

// Strike range (D86): the box is in dollars; typing a wider $ range keeps rows on screen.
async function strikeRangeChecks(page, ticker) {
  state.currentStep = `${ticker}: strike range`;
  const box = page.locator('[data-setting="chain.width"] input').first();
  const before = Number(await box.inputValue());
  check(Number.isFinite(before) && before > 0, `${ticker}: strike range: the box shows a $ width`, `"${before}"`);
  await box.fill(String(Math.max(1, Math.round(before * 2))));
  await box.press('Enter');
  await rowsPresent(page);
  await waitIdle(page);
  const rows = await page.locator('[data-testid^="chain-row"]').count();
  check(rows > 0, `${ticker}: strike range: rows still present after typing a $ width`, `${rows} rows, box "${await box.inputValue()}"`);
  check((await page.locator('[data-setting="chain.strike_unit"]').count()) === 0, `${ticker}: strike range: no % / $ unit toggle`);
}

// Expiry dropdown (replaces the tabs): open it, count the options, pick the second one, wait for rows again.
async function expiryChecks(page, ticker, delayed) {
  state.currentStep = `${ticker}: expiry dropdown`;
  const root = page.locator('[data-testid="chain-expiry"]').first();
  const combo = root.locator('[role="combobox"]');
  const shown = async () => ((await root.textContent()) || '').trim();
  const before = await shown();
  await ((await combo.count()) ? combo.first() : root).click();
  const opts = page.locator('[role="option"]');
  await opts.first().waitFor({ state: 'visible', timeout: 10000 });
  const n = await opts.count();
  if (!delayed) logSkip(`${ticker}: at least 5 expiries in chain-expiry`, `${n} listed; live quotes not in use`);
  else check(n >= 5, `${ticker}: at least 5 expiries in chain-expiry`, `${n} listed`);
  if (n < 2) {
    logBad('Market: chain-expiry lists a second option to pick', `${n} listed`);
    await page.keyboard.press('Escape');
    return;
  }
  // Picking the already-selected option changes nothing, so fall back to the first one in that case.
  let idx = 1;
  if ((await opts.nth(1).getAttribute('aria-selected')) === 'true') {
    idx = 0;
    console.log(`NOTE ${ticker}: the second expiry is already selected; picking the first instead`);
  }
  const picked = ((await opts.nth(idx).textContent()) || '').trim();
  await opts.nth(idx).click();
  const changed = await page
    .waitForFunction(
      ([sel, v]) => (document.querySelector(sel)?.textContent || '').trim() !== v,
      ['[data-testid="chain-expiry"]', before],
      { timeout: 10000 }
    )
    .then(() => true)
    .catch(() => false);
  await rowsPresent(page);
  await waitIdle(page);
  check(changed, 'Market: picked another expiry in chain-expiry and rows reappeared', `"${before}" -> "${await shown()}" (picked "${picked}")`);
  await chainFitCheck(page, `${ticker}: Market, other expiry`);
}

async function marketChecks(page, ticker) {
  const readouts = page.locator('[data-testid^="readout-"]');
  const n = await readouts.count();
  let badReadouts = 0;
  const seen = [];
  for (let i = 0; i < n; i++) {
    const t = (await readouts.nth(i).textContent()).trim();
    seen.push(t);
    if (t.includes('\u2014')) badReadouts += 1;
  }
  check(n > 0 && badReadouts === 0, 'Market: market-bar readouts are all populated', badReadouts ? `unfilled: ${badReadouts}/${n}; seen: ${seen.join(', ')}` : seen.join(', '));

  const loadButtons = await page.locator('[data-testid="market-bar"]').getByRole('button', { name: 'Load', exact: true }).count();
  check(loadButtons === 0, `${ticker}: no Load button in market-bar`, `${loadButtons} found`);

  const rowCount = await page.locator('[data-testid^="chain-row"]').count();
  check(rowCount >= 5, 'Market: at least 5 chain rows present', rowCount);

  // D83: Bid and Ask are always drawn (chainColumns); buying happens on /strategy, not here.
  const bidHeader = await page.locator('th[data-col="bid"]').count();
  const askHeader = await page.locator('th[data-col="ask"]').count();
  check(bidHeader === 2 && askHeader === 2, `${ticker}: Market: Bid and Ask headers present on both sides`, `bid ${bidHeader}, ask ${askHeader}`);
  const buyBtn = await page.locator('[data-testid="chain-scroll"] button[aria-label^="Buy "]').count();
  const sellBtn = await page.locator('[data-testid="chain-scroll"] button[aria-label^="Sell "]').count();
  check(buyBtn === 0 && sellBtn === 0, `${ticker}: Market: no Buy / Sell buttons in the chain`, `buy ${buyBtn}, sell ${sellBtn}`);

  // The range note's count and strikes match the chain rows on screen (strikes read from the row test ids).
  const range = await page.evaluate(() => {
    const ids = [...document.querySelectorAll('[data-testid^="chain-row-"]')].map((r) => r.getAttribute('data-testid').slice('chain-row-'.length));
    return {
      note: (document.querySelector('[data-testid="chain-range-note"]')?.textContent || '').trim(),
      count: ids.length,
      first: ids[0],
      last: ids[ids.length - 1],
    };
  });
  const m = range.note.match(/^Showing (\d+) strikes?: ([\d,.]+?)(?: to ([\d,.]+?))?\.$/);
  const noteFirst = m ? Number(m[2].replace(/,/g, '')) : NaN;
  const noteLast = m ? Number((m[3] || m[2]).replace(/,/g, '')) : NaN;
  check(
    !!m && Number(m[1]) === range.count && noteFirst === Number(range.first) && noteLast === Number(range.last),
    `${ticker}: chain-range-note counts the rows and names the first and last strike`,
    `note "${range.note}"; ${range.count} rows, ids ${range.first} to ${range.last}`
  );

  // After load the ATM row sits inside the visible part of the table's scroll box.
  const fit = await page.evaluate(() => {
    const box = document.querySelector('[data-testid="chain-scroll"]');
    const atm = document.querySelector('[data-atm="true"]');
    if (!box || !atm) return null;
    const b = box.getBoundingClientRect();
    const a = atm.getBoundingClientRect();
    return { box: [Math.round(b.top), Math.round(b.bottom)], atm: [Math.round(a.top), Math.round(a.bottom)], inside: a.top >= b.top && a.bottom <= b.bottom };
  });
  check(!!fit && fit.inside, `${ticker}: ATM row is inside the visible part of chain-scroll`, fit ? `box ${fit.box.join('-')}, ATM ${fit.atm.join('-')}` : 'no chain-scroll or ATM row');

  const barDates = await page.locator('[data-testid="market-bar"] input[type="date"]').count();
  check(barDates === 0, `${ticker}: no date input in market-bar`, `${barDates} found`);

  const atm = await page.locator('[data-atm="true"]').count();
  check(atm === 1, 'Market: exactly one ATM row', atm);

  const delayed = await headerStatusChecks(page, ticker);
  await tableChecks(page, ticker, delayed);

  // Vol source: live quotes -> "Implied" (the chain's own implied vol); VXN tickers -> "VXN";
  // every other ticker -> "Realized". Log which branch the check took.
  const vol = await text(page, 'readout-vol');
  let wantVol;
  if (delayed) wantVol = 'Implied';
  else if (VXN_TICKERS.has(ticker)) wantVol = 'VXN';
  else wantVol = 'Realized';
  check(vol.includes(wantVol), `${ticker}: vol source: readout-vol contains "${wantVol}"`, vol);

  // Chain fit on the default (panel gone, D83) page.
  await chainFitCheck(page, `${ticker}: Market, chain closed`);
  await scrollCheck(page).then((ok) => check(ok, `${ticker}: Market, chain closed: page has no sideways scroll`));

  await columnsChecks(page, ticker);
  await strikeRangeChecks(page, ticker);
  await expiryChecks(page, ticker, delayed);
}

// Adds one leg on /strategy: open the compact "Add from chain" chain, buy the ATM call.
// Returns the leg count the step bar shows afterwards.
async function addLeg(page) {
  await page.locator('[data-testid="add-from-chain"] summary').first().click();
  await page.locator('[data-testid="add-from-chain"] [data-testid="chain-scroll"]').first().waitFor({ state: 'visible', timeout: 30000 }).catch(() => {});
  const before = legCount(await text(page, 'step-strategy'));
  const atmRow = page.locator('[data-atm="true"]').first();
  const buyCall = atmRow.getByRole('button', { name: /^buy \S+ call$/i });
  await buyCall.click();
  await waitIdle(page);
  const after = legCount(await text(page, 'step-strategy'));
  const ok = before === null ? after !== null : after > before;
  check(ok, 'Add: buying the ATM call adds one leg', `legs ${before} -> ${after}`);
  return after;
}

// /pricing is no longer a route (D79): it falls to the catch-all on /market.
async function pricingGoneChecks(page, ticker) {
  await page.goto(`${BASE}/pricing`, { waitUntil: 'domcontentloaded' }).catch(() => {});
  await page.waitForURL('**/market', { timeout: 30000 }).catch(() => {});
  const url = new URL(page.url());
  check(url.pathname.endsWith('/market'), `${ticker}: /pricing lands on /market`, page.url());
}

// D88: after a ticker switch and an added leg, every option-leg strike is within 50% of the top-bar spot.
async function strikesNearSpotCheck(page) {
  const spot = Number(((await text(page, 'readout-spot')) || '').replace(/[^0-9.]/g, ''));
  const strikes = await page.locator('[data-testid="leg-row"]').evaluateAll((rows) =>
    rows.map((r) => [...r.querySelectorAll('input[type="number"]')]).filter((i) => i.length >= 3).map((i) => Number(i[1].value)));
  const far = strikes.filter((k) => !(spot > 0) || Math.abs(k - spot) > 0.5 * spot);
  check(spot > 0 && strikes.length > 0 && far.length === 0, 'Strategy: leg strikes are near spot', `spot ${spot}, strikes ${strikes.join(' ')}`);
}

// D89: apply a two-leg preset, pick a real contract into leg 1, and check the leg, its Price source tag,
// the preset name and the net premium. Returns the leg count it leaves on the page.
async function pickChecks(page, ticker) {
  const preset = page.locator('[data-testid="preset-select"]').first();
  await preset.locator('[role="combobox"]').click();
  // /greeks refetches after a 300 ms debounce with no loading indicator: wait for the matching POST, then read.
  const greeksAfter = (pred) => page.waitForResponse(
    (r) => r.url().includes('/options/greeks') && r.request().method() === 'POST' && pred(r.request().postDataJSON() || {}),
    { timeout: 30000 }).catch(() => null);
  const g1 = greeksAfter((b) => b.book?.legs?.length === 2 && b.book.legs.every((l) => l.entry_price == null));
  await page.getByRole('option', { name: 'bull call spread' }).click();
  await g1;
  await settle(page, `${ticker}: Strategy`, 'strategy-chart');
  const rows = page.locator('[data-testid="leg-row"]');
  check((await rows.count()) === 2, 'Pick: preset bull call spread gives two legs', `${await rows.count()}`);

  const summaryText = async () => ((await page.locator('[data-testid="strategy-summary"]').first().textContent()) || '');
  const netOf = async () => (await summaryText()).match(/Net (debit|credit) \$([\d,]+)/);
  const netBeforeText = await summaryText();
  const netBefore = netBeforeText.match(/Net (debit|credit) \$([\d,]+)/)?.[0] ?? null;

  const details = page.locator('[data-testid="add-from-chain"]').first();
  await page.locator('button[aria-label="Pick leg 1"]').click();
  check((await details.getAttribute('open')) !== null, 'Pick: pressing Pick opens "Add from chain"');
  const pickBtn = page.locator('[data-testid="add-from-chain"] [data-atm="true"] button[aria-label^="Pick "][aria-label$=" call"]').first();
  await pickBtn.waitFor({ state: 'visible', timeout: 30000 }).catch(() => {});
  const label = (await pickBtn.getAttribute('aria-label').catch(() => null)) || '';
  const strike = Number((/^Pick (\S+) call$/.exec(label) || [])[1]);
  const g2 = greeksAfter((b) => b.book?.legs?.[0]?.entry_price != null);
  await pickBtn.click();
  await g2;
  await page.waitForFunction((b) => document.querySelector('[data-testid="strategy-summary"]')?.textContent !== b, netBeforeText, { timeout: 10000 }).catch(() => {});
  await waitIdle(page);
  await settle(page, `${ticker}: Strategy`, 'strategy-chart');

  const leg = rows.nth(0);
  const legStrike = Number(await leg.locator('input[type="number"]').nth(1).inputValue());
  check(strike > 0 && legStrike === strike, 'Pick: leg 1 strike is the picked row strike', `row ${strike}, leg ${legStrike}`);
  const price = ((await leg.locator('[data-testid="leg-price"]').textContent()) || '').trim();
  check(/^[\d,]+\.\d\d(ask|bid|last|model)$/.test(price), 'Pick: leg 1 Price cell has a source tag', price);
  const shown = ((await preset.locator('[role="combobox"]').textContent()) || '').trim();
  check(shown === 'bull call spread', 'Pick: the preset select still shows the preset', shown);

  // Net premium: changed by the pick, or equal to the sum of the shown prices x qty x multiplier.
  const mult = Number(await page.locator('[data-setting="market.multiplier"] input').first().inputValue());
  let expected = 0;
  for (let i = 0; i < (await rows.count()); i++) {
    const side = ((await rows.nth(i).locator('[data-testid="side-select"] [role="combobox"]').textContent()) || '').trim();   // D102: the input holds the size, Side the sign
    const qty = (side === 'Sell' ? -1 : 1) * Number(await rows.nth(i).locator('input[type="number"]').nth(0).inputValue());
    const p = parseFloat(((await rows.nth(i).locator('[data-testid="leg-price"]').textContent()) || '').replace(/,/g, ''));
    expected += qty * p * mult;
  }
  const m = await netOf();
  const net = m ? (m[1] === 'debit' ? 1 : -1) * Number(m[2].replace(/,/g, '')) : NaN;
  const equals = Math.abs(net - expected) <= 0.01 * mult * 2 + 1;
  check(m !== null && (m[0] !== netBefore || equals), 'Pick: the strategy net premium changed or equals the picked prices x qty x multiplier',
    `${netBefore} -> ${m && m[0]}, expected ${expected.toFixed(2)}`);
  await shot(page, ticker, 'pick');
  return rows.count();
}

async function strategyChecks(page, legs) {
  const rows = await page.locator('[data-testid="leg-row"]').count();
  check(rows === legs, 'Strategy: the Strategy legs are still here', `leg rows ${rows}, expected ${legs}`);
  check((await page.locator('[data-testid="strategy-chart"]').count()) === 1, 'Strategy: strategy-chart present');
  const heads = await page.locator('table th').allTextContents();
  check(!heads.some((h) => h.trim() === 'Strike mode' || h.includes('% of spot')), 'Strategy: no strike mode column', heads.join(' | '));
  // D102: Side (Buy / Sell) is the first column, then Qty, then Kind; every leg shows one of the two.
  const sideHeads = (await page.locator('[data-testid="leg-row"]').first().locator('xpath=ancestor::table[1]//th').allTextContents()).map((h) => h.trim());
  const sides = await page.locator('[data-testid="leg-row"] [data-testid="side-select"] [role="combobox"]').allTextContents();
  check(sideHeads.slice(0, 3).join('|') === 'Side|Qty|Kind' && sides.length === legs && sides.every((s) => s.trim() === 'Buy' || s.trim() === 'Sell'),
    'Strategy: Book has a Side column showing Buy or Sell on every leg', `${sideHeads.slice(0, 3).join('|')}; ${sides.join(',')}`);
  const strikes = await page.locator('[data-testid="leg-row"]').evaluateAll((rows) => rows.map((r) => r.querySelectorAll('input[type="number"]')[1]).filter(Boolean).map((i) => i.value));
  check(strikes.length > 0 && strikes.every((v) => v && Number(v) > 0), 'Strategy: every leg has a $ strike', strikes.join(' '));

  // D93: leg 1's unit switch. % of spot shows the backend moneyness; back to $ restores the strike.
  const leg1 = page.locator('[data-testid="leg-row"]').filter({ has: page.locator('[data-testid="strike-mode"]') }).first();
  const strikeIn = leg1.locator('input[type="number"]').nth(1);
  const unitBox = leg1.locator('[data-testid="strike-mode"] [role="combobox"]');
  // The unit select stays disabled until /greeks answers for the new strike: wait for that POST before the next switch.
  const pickUnit = async (label) => {
    const greeks = label === '% of spot'
      ? page.waitForResponse(
        (r) => r.url().includes('/options/greeks') && r.request().method() === 'POST'
          && (r.request().postDataJSON()?.book?.legs || []).some((l) => l.strike_mode === 'pct'),
        { timeout: 30000 }).catch(() => null)
      : null;
    await unitBox.click();
    await page.getByRole('option', { name: label, exact: true }).click();
    await greeks;
    await waitMs(500);
    await waitIdle(page);
  };
  const dollar = Number(await strikeIn.inputValue());
  await pickUnit('% of spot');
  const pct = Number(await strikeIn.inputValue());
  const unitPct = ((await unitBox.textContent()) || '').trim();
  check(pct >= 50 && pct <= 150 && unitPct === '% of spot', 'Strategy: leg 1 in % of spot shows a number between 50 and 150', `${pct} ${unitPct}`);
  await pickUnit('$');
  const back = Number(await strikeIn.inputValue());
  const step = dollar < 1000 ? 1 : dollar < 10000 ? 5 : 25;
  check(Math.abs(back - dollar) <= step, 'Strategy: leg 1 back in $ shows the earlier strike', `${dollar} -> ${back}, step ${step}`);

  await page.locator('[data-testid="strategy-later-days"] input').first().fill('5');
  await waitMs(500);
  await waitIdle(page);
  const traced = await waitForTrace(page, 'strategy-chart', 'In 5 days');
  check(traced, 'Strategy: after setting Days forward to 5, the chart has a trace "In 5 days"');

  const summary = (await page.locator('[data-testid="strategy-summary"]').first().textContent()).trim();
  check(summary.includes('Model odds'), 'Strategy: strategy-summary reports model odds', summary.slice(0, 80));
}

// D87: /risk is one page, no tabs: the position strip, a "Delta hedge" section and a "VaR" section.
async function riskChecks(page, ticker, legs) {
  // D92: the strip shows the strategy: a title, one row per leg with expiry and price, and the summary line.
  const legRows = page.locator('[data-testid="risk-leg-row"]');
  await legRows.first().waitFor({ state: 'visible', timeout: 30000 }).catch(() => {});
  await page.locator('[data-testid="risk-summary"]').first().waitFor({ state: 'visible', timeout: 30000 }).catch(() => {});
  const legCount = await legRows.count();
  check(legCount === legs, 'Risk: the position strip shows one row per leg added on Market', `rows ${legCount}, expected ${legs}`);
  const stratTitle = ((await page.locator('[data-testid="risk-strategy-title"]').first().textContent().catch(() => '')) || '').trim();
  check(stratTitle.startsWith('Strategy:'), 'Risk: the strategy title starts with "Strategy:"', stratTitle);
  const legCells = await legRows.evaluateAll((rows) => rows.map((r) => {
    const c = Array.from(r.querySelectorAll('td')).map((td) => (td.textContent || '').trim());
    return { kind: c[2], expiry: c[4], price: c[6] };
  }));
  const bad = legCells.filter((c) => c.kind !== 'underlying' && (!c.expiry || c.expiry === '—' || !c.price || c.price === '—'));
  check(legCells.length > 0 && bad.length === 0, 'Risk: every option leg row shows an expiry and a price', JSON.stringify(bad.length ? bad : legCells));
  check(await page.locator('[data-testid="risk-summary"]').first().isVisible().catch(() => false), 'Risk: the strategy summary line is visible');
  // D93: the legs table shows the strike the backtest buys, and the note says which vol it used.
  const riskHeads = await page.locator('[data-testid="risk-legs"] th').allTextContents();
  const btIdx = riskHeads.findIndex((h) => h.trim() === 'Backtest strike');
  check(btIdx >= 0, 'Risk: the legs table has a "Backtest strike" column', riskHeads.join(' | '));
  const btCells = await legRows.evaluateAll((rows, i) => rows.map((r) => ({ kind: (r.querySelectorAll('td')[2]?.textContent || '').trim(), text: (r.querySelectorAll('td')[i]?.textContent || '').trim() })), btIdx);
  const btBad = btCells.filter((c) => c.kind !== 'underlying' && !c.text.endsWith('% of spot'));
  check(btIdx >= 0 && btCells.length > 0 && btBad.length === 0, 'Risk: every option leg shows its backtest strike as "% of spot"', JSON.stringify(btBad.length ? btBad : btCells));
  // D98: each option leg also shows its vol ratio, "1.18 × VXN" (the chain iv over the base vol, or 1.00 with no quote).
  const vrIdx = riskHeads.findIndex((h) => h.trim() === 'Backtest vol');
  const vrCells = await legRows.evaluateAll((rows, i) => rows.map((r) => {
    const td = r.querySelectorAll('td')[i];
    const inp = td && td.querySelector('input');   // D104: the ratio is the input's value (yours) or placeholder (automatic), then "× <base vol>"
    return { kind: (r.querySelectorAll('td')[2]?.textContent || '').trim(), text: `${inp ? (inp.value || inp.placeholder) + ' ' : ''}${((td && td.textContent) || '').replace(/\u200b/g, '').trim()}` };
  }), vrIdx);
  const vrBad = vrCells.filter((c) => c.kind !== 'underlying' && !/^\d\.\d\d × /.test(c.text));
  check(vrIdx >= 0 && vrCells.length > 0 && vrBad.length === 0, 'Risk: the legs table has "Backtest vol" and every option leg shows "x.xx × <base vol>"', JSON.stringify(vrBad.length ? vrBad : vrCells));
  const noteBox = page.locator('[data-testid="risk-backtest-note"]').first();
  await page.waitForFunction(() => (document.querySelector('[data-testid="risk-backtest-note"]')?.textContent || '').includes('Backtest vol:'), null, { timeout: 60000 }).catch(() => {});
  const noteText = ((await noteBox.textContent().catch(() => '')) || '').trim();
  check(await noteBox.isVisible().catch(() => false) && noteText.includes('Backtest vol:'), 'Risk: the backtest vol note is visible', noteText.slice(0, 100));

  // D104: the user sets a leg's ratio; the cell says "(yours)" with an Auto button, and Auto clears it.
  const ratioSel = 'input[aria-label^="backtest vol ratio leg"]';
  const ratioCell = legRows.filter({ has: page.locator(ratioSel) }).first();   // a `has` locator is relative to the row
  const ratioIn = ratioCell.locator(ratioSel);
  await ratioIn.fill('1.5').catch(() => {});
  const autoBtn = ratioCell.getByRole('button', { name: /^auto backtest vol/i });
  await autoBtn.waitFor({ state: 'visible', timeout: 10000 }).catch(() => {});
  const yoursText = ((await ratioCell.textContent().catch(() => '')) || '');
  const yoursOk = yoursText.includes('(yours)') && (await ratioIn.inputValue().catch(() => '')) === '1.5';
  await autoBtn.click().catch(() => {});
  await autoBtn.waitFor({ state: 'detached', timeout: 10000 }).catch(() => {});
  const clearedOk = !((await ratioCell.textContent().catch(() => '')) || '').includes('(yours)') && (await ratioIn.inputValue().catch(() => 'x')) === '';
  check(yoursOk && clearedOk, 'Risk: setting a backtest vol ratio shows "(yours)" and Auto clears it', `${yoursOk} ${clearedOk}`);

  const hedge = page.locator('section:has(> h2:text-is("Delta hedge"))');
  const varSec = page.locator('section:has(> h2:text-is("VaR"))');
  await hedge.first().waitFor({ state: 'visible', timeout: 30000 }).catch(() => {});
  await varSec.first().waitFor({ state: 'visible', timeout: 30000 }).catch(() => {});
  check((await hedge.count()) === 1, 'Risk: section "Delta hedge" is visible');
  check((await varSec.count()) === 1, 'Risk: section "VaR" is visible');

  // D100/D101: the pickers sit at the top of the section; Start defaults to 2 years before the latest data day, and clearing it shows the prompt.
  const pickMsg = hedge.locator('[data-testid="replay-pick-start"]');
  const startIn = hedge.locator('[data-testid="replay-start"]');
  const endIn = hedge.locator('[data-testid="replay-end"]');
  const rangeText = ((await hedge.locator('[data-testid="replay-data-range"]').textContent().catch(() => '')) || '').trim();
  const firstDay = (await startIn.getAttribute('min').catch(() => '')) || '';
  const lastDay = (await startIn.getAttribute('max').catch(() => '')) || '';
  const hedgeBox = await hedge.boundingBox();
  const startBox = await startIn.boundingBox();
  const endBox = await endIn.boundingBox();
  const topDy = startBox && hedgeBox ? startBox.y - hedgeBox.y : -1;
  check(!!startBox && !!endBox && topDy >= 0 && topDy < 120 && endBox.y - hedgeBox.y < 120 && rangeText === `Data: ${firstDay} to ${lastDay}` && !!firstDay && !!lastDay,
    'Risk: Start and End pickers are at the top of Delta hedge', `start dy ${Math.round(topDy)}, ${rangeText}`);
  const startNow = (await startIn.inputValue().catch(() => '')) || '';
  const lastD = new Date(`${lastDay}T00:00:00Z`);
  const target = new Date(Date.UTC(lastD.getUTCFullYear() - 2, lastD.getUTCMonth(), lastD.getUTCMonth() === 1 && lastD.getUTCDate() === 29 ? 28 : lastD.getUTCDate())).toISOString().slice(0, 10);
  const gapDays = (Date.parse(`${startNow}T00:00:00Z`) - Date.parse(`${target}T00:00:00Z`)) / 86400000;   // the first data day on/after the target is within a few days of it
  const startOk = startNow === firstDay ? firstDay >= target : (gapDays >= 0 && gapDays <= 7);
  check(startOk, 'Risk: Start defaults to 2 years before the latest data day', `start ${startNow}, latest ${lastDay}, first ${firstDay}, target ${target}`);
  await startIn.fill('').catch(() => {});
  await pickMsg.waitFor({ state: 'visible', timeout: 10000 }).catch(() => {});
  check(await pickMsg.isVisible().catch(() => false) && ((await pickMsg.textContent().catch(() => '')) || '').includes('Pick a start date to run the backtest.'),
    'Risk: clearing Start shows "Pick a start date"', ((await hedge.innerText().catch(() => '')) || '').slice(0, 80));
  await startIn.fill(startNow).catch(() => {});

  // Delta hedge (D94): Monthly P&L by year (Jan to Dec) with a year picker and a Hedged / Unhedged toggle, and exactly 5 stat rows.
  await hedge.locator('[data-testid="stats-grid"]').first().waitFor({ state: 'visible', timeout: 120000 }).catch(() => {});
  const statRows = await hedge.locator('[data-testid="stat-row"]').count();
  check(statRows === 5, 'Risk: Delta hedge shows exactly 5 stat rows', `${statRows}`);
  await hedge.locator('.js-plotly-plot').first().waitFor({ state: 'visible', timeout: 30000 }).catch(() => {});
  const hedgeText = await hedge.innerText();
  check(hedgeText.includes('Monthly P&L'), 'Risk: Delta hedge shows "Monthly P&L"');
  check(!hedgeText.includes('Cumulative P&L'), 'Risk: Delta hedge has no "Cumulative P&L" text');
  const toggle = hedge.locator('[data-testid="monthly-book"]');
  const toggleLabels = (await toggle.locator('button').allTextContents()).map((t) => t.trim());
  check(toggleLabels.includes('Hedged') && toggleLabels.includes('Unhedged'), 'Risk: monthly-book toggle has Hedged and Unhedged', toggleLabels.join(' | '));
  const plotInfo = () => hedge.locator('.js-plotly-plot').first().evaluate((gd) => {
    const t = Array.isArray(gd.data) && gd.data[0] ? gd.data[0] : {};
    return { name: String(t.name), x: Array.isArray(t.x) ? t.x.map(String) : [], y: Array.isArray(t.y) ? t.y.map((v) => (v === null ? null : Number(v))) : [] };
  }).catch(() => ({ name: '', x: [], y: [] }));
  const yearBox = hedge.locator('[data-testid="monthly-year"]');
  await yearBox.first().waitFor({ state: 'visible', timeout: 30000 }).catch(() => {});
  await yearBox.getByRole('combobox').click().catch(() => {});
  const yearOptions = (await page.getByRole('option').allTextContents().catch(() => [])).map((t) => t.trim());
  await page.keyboard.press('Escape').catch(() => {});
  const yearNow = ((await yearBox.getByRole('combobox').textContent().catch(() => '')) || '').trim();
  check(yearOptions.length >= 1 && yearNow === yearOptions[yearOptions.length - 1], 'Risk: monthly-year has options and defaults to the last', `${yearOptions.join(',')} -> ${yearNow}`);
  const MONTHS = 'Jan,Feb,Mar,Apr,May,Jun,Jul,Aug,Sep,Oct,Nov,Dec';
  const first = await plotInfo();
  check(first.x.join(',') === MONTHS, 'Risk: the monthly chart has 12 categories Jan to Dec', first.x.join(','));
  const unhedgedBtn = toggle.locator('button', { hasText: 'Unhedged' });
  await unhedgedBtn.click().catch(() => {});
  await page.waitForTimeout(500);
  const after = await plotInfo();
  const pressed = await unhedgedBtn.getAttribute('aria-pressed').catch(() => null);
  check(first.name === 'Hedged' && after.name === 'Unhedged' && pressed === 'true', 'Risk: switching monthly-book to Unhedged redraws the chart',
    `${first.name} -> ${after.name}, aria-pressed ${pressed}`);
  if (yearOptions.length > 1) {
    await yearBox.getByRole('combobox').click().catch(() => {});
    await page.getByRole('option', { name: yearOptions[0], exact: true }).click().catch(() => {});
    await page.waitForTimeout(500);
    const other = await plotInfo();
    check(JSON.stringify(other.y) !== JSON.stringify(after.y), 'Risk: switching monthly-year changes the chart data', `${yearOptions[yearOptions.length - 1]} -> ${yearOptions[0]}`);
  }

  // D113: the hedged profit chart after Monthly P&L, with its four lines.
  await waitForTrace(page, 'hedge-profile', 'Hedged today');
  const profileNames = (await traceNames(page, 'hedge-profile')) || [];
  check(
    profileNames.length === 4 && profileNames[0] === 'Option (unhedged)' && /^Hedge: -?[\d,.]+ units$/.test(profileNames[1]) && profileNames[2] === 'Hedged at expiry' && profileNames[3] === 'Hedged today' &&
      hedgeText.indexOf('Monthly P&L') < hedgeText.indexOf('Hedged profit'),
    'Risk: hedged profit chart shows its four lines',
    profileNames.join(' | ')
  );

  // Trade record (D96): between Delta hedge and VaR; the table lists an option buy (and a hedge trade when hedging is on); the check line ties out; Download CSV starts with the header.
  const tradeSec = page.locator('section:has(> h2:text-is("Trade record"))');
  await tradeSec.locator('[data-testid="trades-table"]').first().waitFor({ state: 'visible', timeout: 60000 }).catch(() => {});
  const h2s = (await page.locator('section > h2').allTextContents()).map((t) => t.trim());
  const iHedge = h2s.indexOf('Delta hedge'), iTrades = h2s.indexOf('Trade record'), iVar = h2s.indexOf('VaR');
  check(iHedge >= 0 && iTrades > iHedge && iVar > iTrades, 'Risk: "Trade record" sits between "Delta hedge" and "VaR"', h2s.join(' | '));
  const tradeRows = await tradeSec.locator('[data-testid="trade-row"]').evaluateAll((rows) => rows.map((r) => [...r.querySelectorAll('td')].map((c) => c.textContent.trim())));
  const hedgeTradeCount = Number(((await hedge.locator('[data-testid="stat-row"]:has-text("Hedge trades") td').nth(1).textContent().catch(() => '0')) || '0').replace(/[^\d]/g, ''));
  check(
    tradeRows.length >= 2 && tradeRows.some((r) => /^Buy (call|put)$/.test(r[1])) && (hedgeTradeCount === 0 || tradeRows.some((r) => r[2] === '—')),
    'Risk: the trade table has at least 2 rows with an option buy (and a hedge row, Contract "—", when hedging is on)',
    `${tradeRows.length} rows, hedge trades ${hedgeTradeCount}`
  );
  const tradeHeads = (await tradeSec.locator('[data-testid="trades-table"] th').allTextContents()).map((h) => h.trim());
  const cumCol = tradeHeads.indexOf('Cum. P&L');
  const settleRows = tradeRows.filter((r) => /^(Settle|Exercise) (call|put)$/.test(r[1]));
  check(
    cumCol >= 0 && settleRows.some((r) => /^-?\$[\d,]+(\.\d+)?$/.test(r[cumCol])) && tradeRows.filter((r) => !/^(Settle|Exercise) (call|put)$/.test(r[1])).every((r) => r[cumCol] === '—'),
    'Risk: the trade record has a "Cum. P&L" column: a $ value on settle rows, "—" on the others',
    `col ${cumCol}, ${settleRows.length} settle rows, first ${settleRows[0] ? settleRows[0][cumCol] : 'none'}`
  );
  // D108/D112: ten columns; clicking a row opens its detail line, a second click closes it.
  check(tradeHeads.join('|') === 'Date|Action|Contract|Qty|Spot|Price|Cash $|Shares held|Net Δ after|Cum. P&L', 'Risk: trade record shows the 10 columns', tradeHeads.join(' | '));
  const firstRow = tradeSec.locator('[data-testid="trade-row"]').nth(Math.max(0, tradeRows.findIndex((r) => /^Buy (call|put)$/.test(r[1]))));   // an option row: it has Leg, σ and Delta
  await firstRow.click().catch(() => {});
  const detailText = ((await tradeSec.locator('[data-testid="trade-detail"]').first().textContent({ timeout: 5000 }).catch(() => '')) || '').trim();
  await firstRow.click().catch(() => {});
  const closed = (await tradeSec.locator('[data-testid="trade-detail"]').count()) === 0;
  check(/^Leg \d+ · σ [\d.]+% · Delta -?[\d.]+ · Fee \$[\d,.]+$/.test(detailText) && closed, 'Risk: clicking a trade row shows σ, Delta, Fee', detailText.slice(0, 100));
  const netCol = tradeHeads.indexOf('Net Δ after');
  const hedgeRows = tradeRows.filter((r) => r[2] === '—');   // D114: the Action no longer says "underlying", so hedge rows are the ones with no contract
  check(netCol >= 0 && (hedgeTradeCount === 0 || hedgeRows.length > 0) && hedgeRows.every((r) => /^-?0\.00$/.test(r[netCol])),
    'Risk: net Δ is 0.00 on every hedge row', `${hedgeRows.length} hedge rows, net Δ ${hedgeRows.slice(0, 3).map((r) => r[netCol]).join('/')}`);
  const EIGHT = ['Sell short', 'Short more', 'Buy to cover', 'Buy', 'Buy more', 'Sell', 'Cover and go long', 'Sell and go short'];   // D114
  check((hedgeTradeCount === 0 || hedgeRows.length > 0) && hedgeRows.every((r) => EIGHT.includes(r[1]) && !/underlying/.test(r[1])),
    'Risk: hedge rows name the short or long', `${hedgeRows.length} hedge rows: ${[...new Set(hedgeRows.map((r) => r[1]))].join(', ')}`);
  const checkLine = ((await tradeSec.locator('[data-testid="trades-check"]').first().textContent().catch(() => '')) || '').trim();
  const diffM = checkLine.match(/\(difference (-?)\$([\d,]+(?:\.\d+)?)\)/);
  check(!!diffM && parseFloat(diffM[2].replace(/,/g, '')) < 1, 'Risk: the trade check line shows a difference under $1', checkLine.slice(-60));
  const csvDownload = page.waitForEvent('download', { timeout: 15000 }).catch(() => null);
  await tradeSec.locator('[data-testid="trades-csv"]').first().click().catch(() => {});
  const dl = await csvDownload;
  let csvHead = '';
  if (dl) {
    const stream = await dl.createReadStream().catch(() => null);
    if (stream) { let buf = ''; for await (const chunk of stream) buf += chunk; csvHead = buf.split('\n')[0]; }
  }
  check(!!dl && csvHead.startsWith('Date,Action,Leg,Kind,Strike,Expiry,Qty'), 'Risk: Download CSV downloads a file whose first line is the header', `${dl ? dl.suggestedFilename() : 'no download'}: ${csvHead.slice(0, 60)}`);

  // VaR: 4 rows (Historical and Delta-normal at 95 and 99), columns Unhedged and Hedged, each with VaR and ES as $ and % of capital (D109).
  await varSec.locator('[data-testid="var-table"]').first().waitFor({ state: 'visible', timeout: 60000 }).catch(() => {});
  const heads = (await varSec.locator('[data-testid="var-table"] th').allTextContents()).map((h) => h.trim()).filter(Boolean);
  check(heads.join('|') === 'Unhedged|Hedged|VaR|ES|VaR|ES', 'Risk: VaR columns are Unhedged and Hedged, each with VaR and ES', heads.join(' | '));
  const varRows = await varSec.locator('[data-testid="var-row"]').evaluateAll((rows) => rows.map((r) => [...r.querySelectorAll('td')].map((c) => c.textContent.trim())));
  check(
    varRows.map((r) => r[0]).join('|') === 'Historical 95%|Historical 99%|Delta-normal 95%|Delta-normal 99%',
    'Risk: VaR has 4 rows (Historical 95/99, Delta-normal 95/99)',
    varRows.map((r) => r[0]).join(' | ')
  );
  check(
    varRows.length === 4 && varRows.every((r) => r.length === 5 && r.slice(1).every((c) => /^-?\$[\d,]+(\.\d+)? \(-?[\d.]+%\)$/.test(c))),
    'Risk: every VaR value is a number',
    varRows.map((r) => r.slice(1).join('/')).join(' ')
  );
  // D109: the inputs line; D110: the "How it's calculated" cards with this run's numbers (clean signs, tail days, ES).
  const varInputs = ((await varSec.locator('[data-testid="var-inputs"]').textContent().catch(() => '')) || '').trim();
  check(
    /^As of .+ · spot [\d,.]+ · σ [\d.]+% · horizon \d+ days? · window \d+ days \(.+ → .+\) · net Δ -?[\d,.]+ units · vega -?\$[\d,]+\/vol pt · hedge -?[\d,.]+ units · capital \$[\d,]+$/.test(varInputs),
    'Risk: VaR shows the inputs line',
    varInputs.slice(0, 160)
  );
  const cardText = async (id) => ((await varSec.locator(`[data-testid="var-card-${id}"]`).textContent().catch(() => '')) || '').trim();
  const [histCard, dnCard, esCard] = [await cardText('historical'), await cardText('delta-normal'), await cardText('es')];
  const explainAll = ((await varSec.locator('[data-testid="var-explain"]').textContent().catch(() => '')) || '').trim();
  check(
    explainAll.includes("How it's calculated") && histCard.startsWith('Historical') && dnCard.startsWith('Delta-normal') && esCard.startsWith('Expected shortfall') &&
      /Unhedged VaR95 -?\$[\d,]+: only \d+ of \d+ days lost more\./.test(histCard) &&
      /Unhedged VaR95 = [\d.]+ × \$[\d,]+ [+−] \$[\d,]+ = -?\$[\d,]+/.test(dnCard) && !explainAll.includes('(-$') &&
      /average of the \d+ worst of \d+ days/.test(esCard) && /Unhedged delta-normal ES95 = \$[\d,]+ × [\d.]+ \/ 0\.05 [+−] \$[\d,]+ = -?\$[\d,]+/.test(esCard),
    'Risk: VaR formula cards show Historical, Delta-normal and ES',
    `${histCard.slice(-60)} | ${dnCard.slice(-60)} | ${esCard.slice(-90)}`
  );

  // D105: the "Stress test" section sits under VaR; one row per default scenario, each with unhedged and hedged P&L.
  const stressSec = page.locator('section:has(> h2:text-is("Stress test"))');
  await stressSec.locator('[data-testid="stress-table"]').first().waitFor({ state: 'visible', timeout: 60000 }).catch(() => {});
  const stressAfterVar = await page.evaluate(() => {
    const h = [...document.querySelectorAll('section > h2')];
    const v = h.find((e) => e.textContent.trim() === 'VaR'), s = h.find((e) => e.textContent.trim() === 'Stress test');
    return !!v && !!s && !!(v.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING);
  });
  check((await stressSec.count()) === 1 && stressAfterVar, 'Risk: section "Stress test" is under VaR');
  const stressRows = await stressSec.locator('[data-testid="stress-row"]').evaluateAll((rows) => rows.map((r) => [...r.querySelectorAll('td')].map((c) => (c.querySelector('input') ? c.querySelector('input').value : c.textContent.trim()))));
  const usd = /^-?\$[\d,]+(\.\d+)?$/;
  check(
    stressRows.length >= 1 && stressRows[stressRows.length - 1][0] === 'Custom' &&
      stressRows.every((r) => r.length === 7 && usd.test(r[5]) && usd.test(r[6]) && !Number.isNaN(Number(r[1])) && !Number.isNaN(Number(r[2])) && Number(r[3]) >= 0),
    'Risk: stress table has a row per default scenario with hedged and unhedged P&L',
    stressRows.map((r) => `${r[0]} ${r[1]}%/${r[2]}pt/${r[3]}d ${r[5]}/${r[6]}`).join(' | ')
  );

  // D106: the defaults are the crashes since 2000, measured from FRED for every ticker.
  const crashNames = stressRows.map((r) => r[0]);
  check(
    stressRows.length >= 10 && crashNames.includes('COVID crash') && crashNames.includes('Global financial crisis'),
    'Risk: stress table lists the crash scenarios since 2000',
    crashNames.join(' | ')
  );

  // D107: the stress table shocks the backtest's final position, so its line names the backtest's last day.
  const posText = ((await stressSec.locator('[data-testid="stress-position"]').textContent().catch(() => '')) || '').trim();
  const lastLabel = new Date(`${lastDay}T00:00:00`).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
  check(
    posText.startsWith(`Position on ${lastLabel}:`) && /hedge -?[\d,.]+ units; spot [\d,.]+; σ [\d.]+%$/.test(posText),
    "Risk: stress position line names the backtest's last day",
    posText.slice(0, 160)
  );

  // The removed sections stay gone.
  const body = (await page.locator('body').innerText()) || '';
  const found = ['Exposure', 'Scenarios', 'Tune hedge', 'Monte Carlo', 'Delta-gamma'].filter((w) => body.includes(w));
  check(found.length === 0, 'Risk: no Exposure, Scenarios, Tune hedge, Monte Carlo or Delta-gamma text', found.join(', '));

  await shot(page, ticker, 'risk');
  await clippingCheck(page, 'Risk');
}

async function scrollCheck(page) {
  const { scrollWidth, innerWidth } = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  return scrollWidth <= innerWidth;
}

// No scroll container on the page may hide content sideways (Plotly's own internals excluded).
async function clippingCheck(page, label) {
  const clipped = await page.evaluate(() =>
    [...document.querySelectorAll('main *')]
      .filter((e) => !e.closest('.js-plotly-plot') && ['auto', 'scroll'].includes(getComputedStyle(e).overflowX) && e.scrollWidth > e.clientWidth + 1)
      .map((e) => `${e.tagName.toLowerCase()}[${e.getAttribute('data-testid') || e.className.toString().split(' ')[0]}] ${e.scrollWidth}>${e.clientWidth}`)
  );
  check(clipped.length === 0, `${label}: nothing is clipped sideways inside a scroll container`, clipped.join('; '));
}

// Own browser context per ticker. When a step throws, press Escape and reload /market so a stuck
// dropdown or stale bar cannot leak into the next ticker, close the context, then rethrow.
async function runTicker(browser, ticker) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 });
  const page = await context.newPage();
  await collectErrors(page);
  try {
    await runTickerSteps(page, ticker);
  } catch (e) {
    await page.keyboard.press('Escape').catch(() => {});
    await page.goto(`${BASE}/market`, { waitUntil: 'domcontentloaded' }).catch(() => {});
    throw e;
  } finally {
    await context.close().catch(() => {});
  }
}

async function runTickerSteps(page, ticker) {

  // One full load of /market, then everything by clicking, like a user.
  state.currentStep = `${ticker}: open /market`;
  await page.goto(`${BASE}/market`, { waitUntil: 'domcontentloaded' });
  if (!state.searchChecked) {
    state.searchChecked = true;
    state.currentStep = `${ticker}: search box checks`;
    await settle(page, 'Search checks: initial page', 'chain-status');
    await searchChecks(page);
    state.currentStep = `${ticker}: open /market`;
  }
  const spotBefore = await text(page, 'readout-spot');
  await loadTicker(page, ticker);
  await waitLoad(page, ticker, spotBefore);
  await settle(page, `${ticker}: Market`, 'chain-status');
  await shot(page, ticker, 'market');
  await marketChecks(page, ticker);
  await scrollCheck(page).then((ok) => check(ok, `${ticker}: /market fits the viewport`));
  await clippingCheck(page, `${ticker}: /market`);

  state.currentStep = `${ticker}: strategy`;
  await goStep(page, 'strategy');
  await settle(page, `${ticker}: Strategy`, 'strategy-chart');
  await page.locator('[data-testid="strategy-chart"] svg').first().waitFor({ state: 'visible', timeout: 30000 }).catch(() => {});
  await shot(page, ticker, 'strategy');

  // Add one leg on /strategy (buying moved off /market by D83); before strategyChecks.
  state.currentStep = `${ticker}: add leg`;
  const legs = await addLeg(page);

  // The added leg triggers a /greeks recompute (T65): Strategy shows "Calculating…" until the
  // new answer arrives, hiding the chart. Re-settle on strategy-chart before the checks.
  await settle(page, `${ticker}: Strategy`, 'strategy-chart');
  await page.locator('[data-testid="strategy-chart"] svg').first().waitFor({ state: 'visible', timeout: 30000 }).catch(() => {});

  await strikesNearSpotCheck(page);
  await strategyChecks(page, legs);
  await scrollCheck(page).then((ok) => check(ok, `${ticker}: /strategy fits the viewport`));
  await clippingCheck(page, `${ticker}: /strategy`);

  state.currentStep = `${ticker}: pick contract`;
  const legsAfterPick = await pickChecks(page, ticker);

  state.currentStep = `${ticker}: risk`;
  await goStep(page, 'risk');
  await settle(page, `${ticker}: Risk`, 'stats-grid');
  await riskChecks(page, ticker, legsAfterPick);
  await scrollCheck(page).then((ok) => check(ok, `${ticker}: /risk fits the viewport`));
  // Old Risk step links land on /risk. page.goto reloads, so this runs after every Risk check.
  state.currentStep = `${ticker}: /risk/exposure lands on /risk`;
  await page.goto(`${BASE}/risk/exposure`, { waitUntil: 'domcontentloaded' }).catch(() => {});
  await page.waitForURL((u) => u.pathname === '/risk', { timeout: 30000 }).catch(() => {});
  check(new URL(page.url()).pathname === '/risk', `${ticker}: /risk/exposure lands on /risk`, page.url());
  // Pricing gone check last: page.goto reloads, but the leg is already consumed by Strategy and Risk.
  state.currentStep = `${ticker}: /pricing lands on /market`;
  await pricingGoneChecks(page, ticker);
}

async function closeBrowser(browser) {
  if (browser) await browser.close().catch(() => {});
}

async function main() {
  const executablePath = process.env.PW_EXE;
  if (!executablePath) {
    console.error('PW_EXE env var must point at the Chromium binary.');
    process.exit(2);
  }
  const browser = await chromium.launch({ executablePath });

  try {
    for (const ticker of TICKERS) {
      state.currentStep = `${ticker}: full run`;
      const timer = setTimeout(() => {
        console.error(`HARD TIMEOUT at step "${state.currentStep}" after 8 minutes.`);
        process.exit(2);
      }, HARD_MS);
      try {
        await runTicker(browser, ticker);
      } catch (e) {
        // One ticker failing must not stop the next one.
        logBad(`${ticker}: run aborted at "${state.currentStep}"`, String(e.message).split('\n')[0]);
      } finally {
        clearTimeout(timer);
      }
    }
  } finally {
    await closeBrowser(browser);
  }

  console.log('\n--- HTTP errors (status >= 400) ---');
  console.log(state.httpErrors.length ? state.httpErrors.join('\n') : '(none)');
  console.log('\n--- page errors ---');
  console.log(state.pageErrors.length ? state.pageErrors.join('\n') : '(none)');
  console.log('\n--- console errors ---');
  console.log(state.consoleErrors.length ? state.consoleErrors.join('\n') : '(none)');

  const total = state.bad + state.httpErrors.length + state.pageErrors.length + state.consoleErrors.length;
  if (total === 0) {
    console.log(`\nPASS (${state.ok} OK, ${state.skip} SKIP)`);
    process.exit(0);
  }
  console.log(`\nFAIL ${total}`);
  process.exit(1);
}

main().catch((e) => {
  console.error(e);
  process.exit(2);
});
