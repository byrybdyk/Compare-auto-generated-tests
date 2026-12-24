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

test("gateway retains the assistant text and locates JSON and envelope failures", {skip: process.platform === "win32"}, async () => {
  const root = await mkdtemp(join(tmpdir(), "gateway-answer-"));
  const run = promisify(execFile);
  try {
    await writeFile(join(root, "codex"), `#!/usr/bin/env node
const assert = require("node:assert/strict");
const lines = require("node:readline").createInterface({input: process.stdin});
const model = "gpt-6.2-sol";
const send = message => console.log(JSON.stringify(message));
lines.on("line", line => {
  const {id, method, params} = JSON.parse(line);
  const replies = {
    initialize: {userAgent: "stub"},
    "account/read": {account: {type: "chatgpt"}},
    "model/list": {data: [{model}]},
    "account/rateLimits/read": {rateLimits: {}},
    "config/read": {config: {web_search: "disabled", default_permissions: "admission-read-input",
      features: Object.fromEntries(process.argv.flatMap((arg, index) =>
        arg === "--disable" ? [[process.argv[index + 1], false]] : []))}},
    "thread/start": {model, approvalPolicy: "never", activePermissionProfile: {id: "admission-read-input"},
      thread: {id: String(id), ephemeral: true, cwd: params?.cwd, turns: []}},
    "mcpServerStatus/list": {data: []},
    "turn/start": {turn: {id: "turn"}},
  };
  if (method === "initialized") return;
  assert.ok(replies[method], method);
  send({id, result: replies[method]});
  if (method === "turn/start") {
    assert.deepEqual(params.outputSchema, {type: "object", properties: {answer: {type: "string"}},
      required: ["answer"], additionalProperties: false});
    const threadId = params.threadId;
    send({method: "item/completed", params: {threadId,
      item: {type: "agentMessage", text: process.env.MOCK_ASSISTANT_TEXT}}});
    send({method: "turn/completed", params: {threadId, turn: {id: "turn", status: "completed"}}});
  }
});
`, {mode: 0o700});
    const canaryPaths = join(root, "canary-paths.mjs");
    await writeFile(canaryPaths, `import fs from "node:fs";
import {syncBuiltinESMExports} from "node:module";
const excluded = "/tmp/gateway-excluded";
for (const name of ["mkdirSync", "writeFileSync"]) {
  const original = fs[name];
  fs[name] = (path, ...args) => original(
    typeof path === "string" && path.startsWith(excluded)
      ? process.env.CODEX_HOME + "/canaries-" + process.pid + path.slice(excluded.length)
      : path, ...args);
}
syncBuiltinESMExports();
`);
    for (const [raw, terminal] of [
      ['{"answer": "text" "extra": 1}', {type: "error", code: "INVALID_RESULT",
        stage: "assistant_json", position: 18}],
      ['{"answer":{"checks":[],"source":""}}', {type: "error", code: "INVALID_RESULT",
        stage: "answer_envelope", path: "$.answer"}],
    ]) {
      const request = run(process.execPath, ["--import", canaryPaths,
        fileURLToPath(new URL("./check.mjs", import.meta.url)), "--authenticated", "--strict-profile", "--gateway-turn",
      ], {env: {...process.env, PATH: root + delimiter + process.env.PATH, CODEX_HOME: root,
        MOCK_ASSISTANT_TEXT: raw}, timeout: 5000});
      request.child.stdin.end(JSON.stringify({context: "fixture", requirements: "synthetic",
        deadline_unix_ms: Date.now() + 5000}) + "\n");
      const {stdout, stderr} = await request;
      assert.deepEqual(JSON.parse(stdout.trim().split("\n").at(-1)), {...terminal, raw});
      assert.equal(stderr, "");
    }
  } finally {
    await rm(root, {recursive: true, force: true});
  }
});
