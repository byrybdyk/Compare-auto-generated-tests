import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtempSync } from "node:fs";
import { createInterface } from "node:readline";

const server = spawn("codex", ["app-server", "--listen", "stdio://"], {
  stdio: ["pipe", "pipe", "inherit"],
  env: { ...process.env, CODEX_HOME: mkdtempSync("/tmp/codex-") },
});
const closed = once(server, "close");
const messages = createInterface({ input: server.stdout });
const replies = messages[Symbol.asyncIterator]();
async function replyTo(id) {
  while (true) {
    const reply = await Promise.race([replies.next(), closed.then(() => ({done: true}))]);
    assert.equal(reply.done, false, `App Server closed before reply ${id}`);
    const message = JSON.parse(reply.value);
    if (message.id === id) return message;
  }
}

const watchdog = setTimeout(() => {
  console.error("App Server handshake timed out.");
  server.kill("SIGKILL");
  process.exitCode = 1;
}, 10_000);

try {
  server.stdin.write(JSON.stringify({
    id: 1,
    method: "initialize",
    params: { clientInfo: { name: "v01_admission", version: "1" } },
  }) + "\n");

  const message = await replyTo(1);
  assert.equal(typeof message.result?.userAgent, "string");
  await new Promise((resolve, reject) => {
    server.stdin.write('{"method":"initialized"}\n', error => error ? reject(error) : resolve());
  });
  server.stdin.write(JSON.stringify({
    id: 2, method: "account/read", params: {refreshToken: false},
  }) + "\n");
  const account = await replyTo(2);
  assert.ok(account.result, "Account status must return a result");
  assert.equal(account.result.account, null);
  assert.equal(account.result.requiresOpenaiAuth, true);
  console.log("App Server stdio handshake and unauthenticated account gate passed.");

  const workspace = mkdtempSync("/tmp/admission-fixture-");
  const threadIds = [];
  for (const id of [3, 4]) {
    server.stdin.write(JSON.stringify({
      id, method: "thread/start",
      params: { cwd: workspace, ephemeral: true, sandbox: "read-only", approvalPolicy: "never" },
    }) + "\n");
    const response = await replyTo(id);
    assert.ok(response.result, "App Server must create a fresh offline thread");
    const { thread, approvalPolicy, sandbox } = response.result;
    assert.equal(approvalPolicy, "never");
    assert.equal(sandbox.type, "readOnly");
    assert.equal(thread.ephemeral, true);
    assert.equal(thread.cwd, workspace);
    assert.deepEqual(thread.turns, []);
    assert.equal(typeof thread.id, "string");
    threadIds.push(thread.id);
  }
  assert.notEqual(threadIds[0], threadIds[1]);
  console.log("Independent empty ephemeral App Server threads passed.");
} finally {
  try {
    messages.close();
    server.kill("SIGKILL");
    await closed;
  } finally {
    clearTimeout(watchdog);
  }
}
