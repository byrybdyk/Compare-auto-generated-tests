import assert from "node:assert/strict";
import {execFile} from "node:child_process";
import {mkdtemp, rm, writeFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import {delimiter, join} from "node:path";
import {fileURLToPath} from "node:url";
import {test} from "node:test";
import {promisify} from "node:util";

test("model catalog timeout is reported before turn/start", {skip: process.platform === "win32"}, async () => {
  const root = await mkdtemp(join(tmpdir(), "gateway-preflight-"));
  const run = promisify(execFile);
  try {
    await writeFile(join(root, "codex"), `#!/usr/bin/env node
const lines = require("node:readline").createInterface({input: process.stdin});
lines.on("line", line => {
  const {id, method} = JSON.parse(line);
  if (method === "initialize") console.log(JSON.stringify({id, result: {userAgent: "stub"}}));
  else if (method === "account/read") console.log(JSON.stringify({id, result: {account: {type: "chatgpt"}}}));
  else if (method !== "initialized" && method !== "model/list") console.error("Unexpected RPC", method);
});
`, {mode: 0o700});
    const timer = join(root, "timer.mjs");
    await writeFile(timer, `const original = globalThis.setTimeout;
globalThis.setTimeout = (fn, delay, ...args) => original(fn, delay === 10000 ? 200 : delay, ...args);
`);
    const {stdout, stderr} = await run(process.execPath, ["--import", timer,
      fileURLToPath(new URL("./check.mjs", import.meta.url)), "--authenticated", "--strict-profile", "--gateway-turn"], {
      env: {...process.env, PATH: root + delimiter + process.env.PATH, CODEX_HOME: root},
      timeout: 5000,
    });
    assert.deepEqual(stdout.trim().split("\n").map(line => JSON.parse(line)), [
      {type: "error", code: "PREFLIGHT_RPC_FAILED", rpc: "model/list", failure: "timeout"},
    ]);
    assert.equal(stderr, "");
  } finally {
    await rm(root, {recursive: true, force: true});
  }
});
