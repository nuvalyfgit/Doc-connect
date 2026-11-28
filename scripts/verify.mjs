#!/usr/bin/env node
/**
 * Every check CI runs, from the repo root, in CI's order.
 *
 *   npm run verify
 *
 * Why a script rather than one long npm chain: this reports which step failed and keeps
 * going through the independent ones, so a single run tells you everything that is
 * wrong instead of only the first thing. `npm run check` chains them and stops early,
 * which is what you want while fixing one problem.
 *
 * Everything runs inside the containers, so nothing but Docker is needed on the host.
 */

import { spawnSync } from "node:child_process";

const STEPS = [
  // Fast, and catch the mistakes that are easiest to make.
  { name: "seeder not in a start command", cmd: "python scripts/check_no_seeder_in_startup.py" },
  { name: "doc links resolve", cmd: "python scripts/check_doc_links.py" },
  { name: "compose: dev", cmd: "docker compose config -q" },

  { name: "backend lint (ruff)", cmd: "docker compose exec -T backend python -m ruff check ." },
  { name: "backend format (ruff)", cmd: "docker compose exec -T backend python -m ruff format --check ." },
  { name: "backend types (mypy)", cmd: "docker compose exec -T backend python -m mypy app" },
  { name: "migrations match models", cmd: "docker compose exec -T backend python -m alembic check" },

  { name: "frontend lint (eslint)", cmd: "docker compose exec -T frontend npm run lint" },
  { name: "frontend types (tsc)", cmd: "docker compose exec -T frontend npx tsc --noEmit" },
  { name: "frontend tests (vitest)", cmd: "docker compose exec -T frontend npx vitest run" },

  // Slowest last, so quick failures surface first.
  { name: "backend tests (pytest)", cmd: "docker compose --profile test run --rm test" },
];

const results = [];
let failed = 0;

for (const step of STEPS) {
  process.stdout.write(`▸ ${step.name} ... `);
  const started = Date.now();
  // stdio ignored: a passing step's output is noise, and a failing one is re-run below.
  const run = spawnSync(step.cmd, { shell: true, stdio: "ignore" });
  const seconds = ((Date.now() - started) / 1000).toFixed(1);

  if (run.status === 0) {
    console.log(`ok (${seconds}s)`);
    results.push({ ...step, ok: true });
  } else {
    console.log(`FAILED (${seconds}s)`);
    results.push({ ...step, ok: false });
    failed += 1;
  }
}

console.log("\n" + "─".repeat(60));
if (!failed) {
  console.log(`All ${STEPS.length} checks passed.`);
  process.exit(0);
}

console.log(`${failed} of ${STEPS.length} checks failed:\n`);
for (const step of results.filter((r) => !r.ok)) {
  console.log(`  ✗ ${step.name}`);
  console.log(`      ${step.cmd}`);
}
console.log("\nRe-run one of the commands above to see its output.");
console.log("If several failed at once, check the stack is up: npm run ps");
process.exit(1);
