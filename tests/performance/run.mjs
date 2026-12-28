/**
 * Runs the JMeter plan and prints a summary. See README.md.
 *   node tests/performance/run.mjs smoke|steps|soak|sarima [options]
 */
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { accountPassword, createAccounts } from './accounts.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const JMETER_VERSION = '5.6.3';
const LOCAL_HOSTS = ['localhost', '127.0.0.1'];

// Limits for the p95 response time of a single request
const LIMIT_MS = 1000;
const SLOW_LIMIT_MS = 3000;
const SLOW_REQUESTS = /predict|composition|value-history|indicators|POST transaction/;
const MAX_ERROR_PCT = 1;
// The next step is skipped once the server is clearly past its limit
const STOP_ERROR_PCT = 5;
const STOP_P95_MS = 10_000;

const PROFILES = {
  smoke: { users: '3', duration: 30 },
  steps: { users: '10,25,50,100,200', duration: 60 },
  soak: { users: '25', duration: 1800 },
  sarima: { users: '4', duration: 60 },
};

const { values: opts, positionals } = parseArgs({
  allowPositionals: true,
  options: {
    url: { type: 'string', default: 'http://localhost:8088' },
    users: { type: 'string' }, // e.g. "10,25,50"
    duration: { type: 'string' }, // seconds measured per step, after the ramp-up
    ramp: { type: 'string', default: '15' },
    setup: { type: 'boolean', default: false }, // create missing accounts through the API
    accounts: { type: 'string', default: '200' }, // as given to seed_load_test --users
    password: { type: 'string' },
    'allow-remote': { type: 'boolean', default: false },
  },
});

const profileName = positionals[0];
const profile = PROFILES[profileName];
if (!profile) fail(`Choose a profile: ${Object.keys(PROFILES).join(', ')}`);

const target = new URL(opts.url);
if (!LOCAL_HOSTS.includes(target.hostname) && !opts['allow-remote']) {
  fail(`${target.hostname} is not local. A load test can take the site down; add --allow-remote if you mean it.`);
}
const steps = (opts.users ?? profile.users).split(',').map(Number);
const duration = Number(opts.duration ?? profile.duration);
const ramp = Number(opts.ramp);
if (![...steps, duration, ramp].every((n) => Number.isInteger(n) && n > 0)) {
  fail('--users, --duration and --ramp must be positive whole numbers');
}

function fail(message) {
  console.error(message);
  process.exit(1);
}

/** JMETER_HOME if set, otherwise a copy downloaded once into .jmeter/. */
async function findJmeter() {
  let home = process.env.JMETER_HOME;
  if (!home) {
    const cache = join(HERE, '.jmeter');
    home = join(cache, `apache-jmeter-${JMETER_VERSION}`);
    if (!existsSync(home)) {
      const file = `apache-jmeter-${JMETER_VERSION}.tgz`;
      const url = `https://archive.apache.org/dist/jmeter/binaries/${file}`;
      console.log(`Downloading ${url}`);
      const [archive, checksum] = await Promise.all(
        [url, `${url}.sha512`].map(async (address) => {
          const response = await fetch(address);
          if (!response.ok) fail(`${address}: HTTP ${response.status}`);
          return Buffer.from(await response.arrayBuffer());
        })
      );
      const expected = checksum.toString().trim().split(/\s+/)[0];
      if (createHash('sha512').update(archive).digest('hex') !== expected) {
        fail('The JMeter download does not match its checksum');
      }
      mkdirSync(cache, { recursive: true });
      writeFileSync(join(cache, file), archive);
      // Relative path: GNU tar reads "C:" as a remote host
      const tar = spawnSync('tar', ['-xzf', file], { cwd: cache, stdio: 'inherit' });
      rmSync(join(cache, file));
      if (tar.status !== 0) {
        rmSync(home, { recursive: true, force: true });
        fail('Could not unpack JMeter');
      }
    }
  }
  return join(home, 'bin', 'ApacheJMeter.jar');
}

function threads(users) {
  if (profileName === 'sarima') return { guests: 0, members: 0, writers: 0, sarima: users };
  const members = Math.max(1, Math.round(users * 0.35));
  const writers = Math.max(1, Math.round(users * 0.05));
  return { guests: Math.max(1, users - members - writers), members, writers, sarima: 0 };
}

const accountsNeeded = (users) => threads(users).members + threads(users).writers;

function runStep(jar, users, dir) {
  const properties = {
    protocol: target.protocol.replace(':', ''),
    host: target.hostname,
    port: target.port || (target.protocol === 'https:' ? 443 : 80),
    accounts,
    password,
    rampUp: ramp,
    duration: ramp + duration,
    ...threads(users),
  };
  mkdirSync(dir, { recursive: true });
  const result = spawnSync(
    'java',
    [
      '-Xmx1g', '-jar', jar, '-n',
      '-t', join(HERE, 'captrivio.jmx'),
      '-l', join(dir, 'samples.csv'),
      '-j', join(dir, 'jmeter.log'),
      '-e', '-o', join(dir, 'report'),
      ...Object.entries(properties).map(([key, value]) => `-J${key}=${value}`),
      '-Jjmeter.save.saveservice.output_format=csv',
    ],
    { cwd: HERE, stdio: ['ignore', 'ignore', 'inherit'] }
  );
  if (result.error) fail(`Could not start Java: ${result.error.message}`);
  if (result.status !== 0) fail(`JMeter failed, see ${join(dir, 'jmeter.log')}`);
  return summarize(readSamples(join(dir, 'samples.csv')));
}

/** Minimal CSV parser: JMeter quotes fields that contain commas or line breaks. */
function readSamples(file) {
  const rows = [[]];
  for (const [, quoted, plain, end] of readFileSync(file, 'utf8').matchAll(
    /(?:"((?:[^"]|"")*)"|([^,\r\n]*))(,|\r?\n|$)/g
  )) {
    rows.at(-1).push(quoted?.replaceAll('""', '"') ?? plain);
    if (end !== ',') rows.push([]);
  }
  const [header, ...data] = rows.filter((row) => row.length > 1);
  const column = Object.fromEntries(header.map((name, index) => [name, index]));
  return data.map((row) => ({
    start: Number(row[column.timeStamp]),
    elapsed: Number(row[column.elapsed]),
    label: row[column.label],
    code: row[column.responseCode],
    ok: row[column.success] === 'true',
  }));
}

const percentile = (sorted, p) => sorted[Math.max(0, Math.ceil((p / 100) * sorted.length) - 1)];

function stats(label, samples, seconds) {
  const times = samples.map((s) => s.elapsed).sort((a, b) => a - b);
  return {
    label,
    count: samples.length,
    rps: samples.length / seconds,
    errorPct: (100 * samples.filter((s) => !s.ok).length) / samples.length,
    p50: percentile(times, 50),
    p95: percentile(times, 95),
    p99: percentile(times, 99),
  };
}

/** Statistics without the ramp-up. "Page: ..." rows are whole pages, the rest single requests. */
function summarize(samples) {
  const from = samples.reduce((min, s) => Math.min(min, s.start), Infinity) + ramp * 1000;
  const measured = samples.filter((s) => s.start >= from);
  if (!measured.length) fail('No samples after the ramp-up; use a longer --duration');
  const requests = measured.filter((s) => !s.label.startsWith('Page: '));
  const byLabel = new Map();
  for (const sample of measured) {
    if (!byLabel.has(sample.label)) byLabel.set(sample.label, []);
    byLabel.get(sample.label).push(sample);
  }
  const errors = {};
  for (const { ok, label, code } of requests) {
    if (!ok) errors[`${label}: ${code}`] = (errors[`${label}: ${code}`] ?? 0) + 1;
  }
  const rows = [...byLabel].map(([label, group]) => stats(label, group, duration));
  const total = stats('All requests', requests, duration);
  const slow = rows.filter(
    ({ label, p95 }) =>
      !label.startsWith('Page: ') && p95 > (SLOW_REQUESTS.test(label) ? SLOW_LIMIT_MS : LIMIT_MS)
  );
  return { rows, total, errors, slow, passed: !slow.length && total.errorPct <= MAX_ERROR_PCT };
}

function table(rows, firstColumn) {
  return [
    `| ${firstColumn} | Requests | Req/s | Errors | p50 | p95 | p99 |`,
    '|---|--:|--:|--:|--:|--:|--:|',
    ...rows.map(
      (r) =>
        `| ${r.label} | ${r.count} | ${r.rps.toFixed(1)} | ${r.errorPct.toFixed(1)}% | ${r.p50} ms | ${r.p95} ms | ${r.p99} ms |`
    ),
  ].join('\n');
}

const needed = Math.max(...steps.map(accountsNeeded));
const isLocal = LOCAL_HOSTS.includes(target.hostname);
// Remote accounts get a random password, kept in the git-ignored results folder
const passwordFile = join(HERE, 'results', `accounts-${target.hostname}.json`);
const accounts = opts.setup ? needed : Number(opts.accounts);
if (needed > accounts) fail(`These steps need ${needed} accounts, but --accounts is ${accounts}`);
if (needed && !isLocal && !opts.password && !opts.setup && !existsSync(passwordFile)) {
  fail('Pass --password of the loadtest_* accounts, or --setup to create them');
}
const password = opts.password ?? (isLocal ? 'LoadTest123!' : accountPassword(passwordFile));

if (opts.setup && needed) {
  console.log(`Preparing ${needed} accounts on ${target.origin}`);
  try {
    console.log(`Created ${await createAccounts(target.origin, needed, password)}, the rest existed.`);
  } catch (error) {
    fail(error.message);
  }
}

const jar = await findJmeter();
const started = new Date();
const outDir = join(HERE, 'results', `${started.toISOString().slice(0, 19).replaceAll(':', '-')}-${profileName}`);
const totals = [];
let details = '';

for (const users of steps) {
  console.log(`\n${users} users for ${ramp} + ${duration} s against ${target.origin}`);
  const { rows, total, errors, slow, passed } = runStep(jar, users, join(outDir, `${users}-users`));
  totals.push({ ...total, label: `${users} ${passed ? '✅' : '❌'}` });

  const notes = [
    ...slow.map((r) => `- over the p95 limit: ${r.label} (${r.p95} ms)`),
    ...Object.entries(errors).map(([error, count]) => `- ${count}× ${error}`),
  ].join('\n');
  const text = `${table([...rows.sort((a, b) => a.label.localeCompare(b.label)), total], 'Name')}\n${notes && `\n${notes}\n`}`;
  console.log(text);
  details += `\n## ${users} users\n\n${text}`;

  if (total.errorPct > STOP_ERROR_PCT || total.p95 > STOP_P95_MS) {
    console.log('The server is past its limit, skipping larger steps.');
    break;
  }
}

const summary = `# ${profileName}: ${target.origin}, ${started.toISOString()}\n\n${table(totals, 'Users')}\n${details}`;
writeFileSync(join(outDir, 'summary.md'), summary);
console.log(`\n${table(totals, 'Users')}\n\nSaved to ${outDir} (summary.md, and report/index.html per step)`);
