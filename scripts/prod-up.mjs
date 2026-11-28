#!/usr/bin/env node
/**
 * Run the production (Dokploy) stack locally.
 *
 *   npm run prod:up
 *
 * A script rather than an npm one-liner for two reasons. It has to create a Docker
 * network that may already exist, and the shell syntax for ignoring that failure
 * differs between cmd.exe (`2>nul`) and sh (`2>/dev/null`) — npm scripts run under
 * cmd.exe on Windows and sh elsewhere, so no one-liner is correct on both. And a
 * missing variable deserves a better message than a raw Compose interpolation error.
 */

import { spawnSync } from "node:child_process";

const COMPOSE = ["-f", "docker-compose.dokploy.yml", "-p", "prodcheck"];

// Dokploy creates this network itself; locally we create it once. Already existing is fine.
const net = spawnSync("docker", ["network", "create", "dokploy-network"], { stdio: "ignore" });
console.log(
  net.status === 0
    ? "Created the dokploy-network."
    : "dokploy-network already exists — carrying on.",
);

// Checked before anything is built, so a missing value fails in seconds not minutes.
const config = spawnSync("docker", ["compose", ...COMPOSE, "config", "-q"], {
  encoding: "utf8",
});

if (config.status !== 0) {
  const message = (config.stderr || "").trim();
  console.error(`\nCannot start the production stack:\n\n  ${message}\n`);

  if (/required variable/i.test(message)) {
    console.error(
      [
        "The production stack has no defaults for the values only you know. That is",
        "deliberate: a deploy must not be able to run with a public signing key.",
        "",
        "  cp .env.example .env",
        "",
        "...then fill in PUBLIC_URL and the three secrets. Walkthrough:",
        "docs/deploy/dokploy.md, 'Step 1 — filling in .env'.",
        "",
        "Development needs none of this: npm run dev works with no .env at all.",
      ].join("\n"),
    );
  }
  process.exit(1);
}

const up = spawnSync("docker", ["compose", ...COMPOSE, "up", "-d", "--build"], {
  stdio: "inherit",
});
if (up.status !== 0) process.exit(up.status ?? 1);

console.log(
  [
    "",
    "Nothing is published to the host, exactly as in production. Reach it from",
    "inside the network:",
    "",
    "  docker run --rm --network dokploy-network curlimages/curl -s \\",
    "    -H 'Host: your-domain.com' http://prodcheck-frontend-1:3000/api/ready",
    "",
    "Tear down with:  npm run prod:down",
    "",
  ].join("\n"),
);
