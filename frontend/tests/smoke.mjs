import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { basename, extname, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const directory = fileURLToPath(new URL('../dist/', import.meta.url));
const subpath = '/macro-terminal/';
const mime = {
  '.css': 'text/css',
  '.csv': 'text/csv',
  '.html': 'text/html',
  '.ics': 'text/calendar',
  '.js': 'application/javascript',
  '.json': 'application/json',
  '.md': 'text/markdown',
};

async function serve(request, response) {
  try {
    const url = new URL(request.url, 'http://localhost');
    if (url.pathname.endsWith('/favicon.ico')) return response.writeHead(204).end();
    if (!url.pathname.startsWith(subpath)) return response.writeHead(404).end();
    const path = decodeURIComponent(url.pathname.slice(subpath.length)) || 'index.html';
    const file = resolve(directory, path);
    const location = relative(directory, file);
    if (location === '..' || location.startsWith('..' + sep)) return response.writeHead(404).end();
    const contents = await readFile(file);
    response.setHeader('Content-Type', mime[extname(file)] ?? 'application/octet-stream');
    response.end(contents);
  } catch {
    response.writeHead(404).end();
  }
}

async function json(path) {
  return JSON.parse(await readFile(resolve(directory, path), 'utf8'));
}

async function download(page, name, filename) {
  const [file] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name, exact: true }).click(),
  ]);
  assert.equal(file.suggestedFilename(), filename);
  assert.equal(await file.failure(), null);
  return readFile(await file.path());
}

const [calendar, research, history, markets] = await Promise.all([
  json('calendar/events.json'),
  json('calendar/research/reports.json'),
  json('calendar/analytics/history.json'),
  json('calendar/markets.json'),
]);
const event = calendar.events.findLast(row => row.indicator === 'fomc' && row.status === 'published');
assert.ok(event?.release, 'The static calendar must contain a published Fed decision');
const report = research.reports.find(row => row.event_id === event.id);
assert.ok(report, 'The published Fed decision must link to a research brief');
const series = history.series.find(candidate =>
  candidate.indicator === 'fomc' && candidate.points.some(point => point.event_id === event.id));
assert.ok(series?.points.length > 1, 'The Fed series must include historical observations');

const server = createServer(serve);
await new Promise((ready, reject) => {
  server.once('error', reject);
  server.listen(0, '127.0.0.1', ready);
});
const homepage = `http://127.0.0.1:${server.address().port}${subpath}`;

let browser;
try {
  browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE });
  const page = await browser.newPage({
    acceptDownloads: true, locale: 'en-US', timezoneId: 'America/New_York',
    viewport: { width: 1280, height: 900 },
  });
  page.setDefaultTimeout(10_000);
  await page.clock.setFixedTime(new Date(calendar.generated_at));
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => {
    if (message.type() === 'error') errors.push(message.text());
  });

  await page.goto(homepage);
  await page.getByRole('heading', { name: 'U.S. macro overview' }).waitFor();
  const opener = page.getByRole('button', { name: /^View FOMC Decision figures/ });
  await opener.focus();
  await page.keyboard.press('Enter');
  const dialog = page.getByRole('dialog', { name: 'FOMC Decision' });
  await dialog.waitFor();
  assert.equal(await dialog.getByRole('link', { name: 'Research report' }).getAttribute('href'),
    `#research/${report.id}`);
  await page.keyboard.press('Escape');
  await dialog.waitFor({ state: 'hidden' });
  assert.ok(await opener.evaluate(element => document.activeElement === element));

  for (const indicator of ['ppi', 'jolts']) {
    const expanded = calendar.events.findLast(row => row.indicator === indicator && row.status === 'published');
    assert.ok(expanded?.release, `The static calendar must include verified ${indicator} data`);
    const opener = page.getByRole('button', { name: new RegExp(`^View ${expanded.name} figures`) });
    await opener.click();
    const figure = page.getByRole('dialog', { name: expanded.name });
    await figure.getByRole('row', { name: new RegExp(`^${RegExp.escape(expanded.release.metrics[0].label)}`) }).waitFor();
    assert.equal(await figure.getByRole('link', { name: 'Official bulletin' }).getAttribute('href'), expanded.release.url);
    assert.equal(await figure.getByRole('link', { name: 'Research report' }).getAttribute('href'), expanded.report_url);
    await page.keyboard.press('Escape');
    await figure.waitFor({ state: 'hidden' });
  }

  const nav = page.getByRole('navigation', { name: 'Main navigation' });
  const calendarLink = nav.getByRole('link', { name: 'Calendar', exact: true });
  await calendarLink.focus();
  await page.keyboard.press('Enter');
  await page.getByRole('heading', { name: 'Economic Calendar' }).waitFor();
  const ics = await download(page, 'Download ICS', 'macro-terminal.ics');
  assert.match(ics.toString(), /^BEGIN:VCALENDAR/);
  assert.ok(ics.includes(`UID:${event.id}@macro-terminal`));

  const reportUrl = new URL(`#research/${report.id}`, homepage).href;
  await page.goto(reportUrl);
  const reportHeading = page.getByRole('heading', { name: report.title, exact: true });
  await reportHeading.waitFor();
  await page.reload();
  await reportHeading.waitFor();
  assert.equal(page.url(), reportUrl);
  await page.getByRole('heading', { name: 'What this means', exact: true }).waitFor();
  const markdown = await download(page, 'Download Markdown', basename(report.markdown_path));
  assert.ok(markdown.toString().includes(report.title));
  assert.match(markdown.toString(), /## Executive summary/);
  assert.match(markdown.toString(), /## What this means/);

  await page.goto(new URL(`#history/${series.id}`, homepage).href);
  const seriesSelect = page.getByRole('combobox', { name: 'Indicator and measure' });
  await seriesSelect.waitFor();
  assert.equal(await seriesSelect.inputValue(), series.id);
  const slider = page.getByRole('slider', { name: 'Explore releases' });
  const initial = await slider.getAttribute('aria-valuetext');
  await slider.press('ArrowLeft');
  assert.notEqual(await slider.getAttribute('aria-valuetext'), initial);
  const csv = await download(page, 'Download CSV', 'history.csv');
  assert.match(csv.toString(), /^series_id,/);
  assert.ok(csv.includes(series.id));
  const parquet = await download(page, 'Download Parquet', 'history.parquet');
  assert.equal(parquet.subarray(0, 4).toString(), 'PAR1');
  assert.equal(parquet.subarray(-4).toString(), 'PAR1');

  const termsLink = nav.getByRole('link', { name: 'Terms', exact: true });
  await termsLink.click();
  await page.getByRole('heading', { name: 'Terms', exact: true }).waitFor();
  const termSearch = page.getByRole('searchbox', { name: 'Search terms' });
  await termSearch.fill('q/q');
  await page.getByText('Quarter over quarter (q/q)', { exact: true }).waitFor();
  assert.equal(await page.getByText('Consumer Price Index (CPI)', { exact: true }).count(), 0);
  await termSearch.fill('basis points');
  await page.getByText('Basis point (bp)', { exact: true }).waitFor();
  await termSearch.fill('zzzz');
  await page.getByRole('status').filter({ hasText: 'No matching terms' }).waitFor();
  await page.reload();
  await page.getByRole('heading', { name: 'Terms', exact: true }).waitFor();
  assert.equal(await termsLink.getAttribute('aria-current'), 'page');
  await page.setViewportSize({ width: 320, height: 720 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
    'Terms overflows at 320px');

  await page.setViewportSize({ width: 390, height: 844 });
  for (const [route, heading] of [
    ['overview', 'U.S. macro overview'],
    ['calendar', 'Economic Calendar'],
    [`research/${report.id}`, report.title],
    ['markets', 'Market Intelligence'],
    [`history/${series.id}`, 'Economic History'],
    ['central-banks', 'Central Banks'],
    ['methodology', 'Methodology'],
    ['terms', 'Terms'],
  ]) {
    await page.goto(new URL(`#${route}`, homepage).href);
    await page.getByRole('heading', { name: heading, exact: true }).waitFor();
    if (route === 'markets' && markets.observed_date) {
      await page.getByRole('table', { name: 'Treasury yield curve values' }).waitFor();
    }
    if (route === 'central-banks') {
      await page.getByRole('region', { name: 'Latest confirmed target range' })
        .getByRole('link', { name: 'Official statement' }).waitFor();
    }
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `${route} overflows the mobile viewport`);
  }
  assert.deepEqual(errors, []);
  console.log('Static Pages subpath, keyboard navigation, deep links, downloads, Terms search and mobile layout passed.');
} finally {
  await browser?.close();
  server.close();
}
