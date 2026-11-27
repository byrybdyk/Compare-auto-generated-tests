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

  const reply = await Promise.race([
    replies.next(),
    closed.then(() => ({ done: true })),
  ]);
  assert.equal(reply.done, false, "App Server must reply to initialize");
  const message = JSON.parse(reply.value);
  assert.equal(message.id, 1);
  assert.equal(typeof message.result?.userAgent, "string");
  await new Promise((resolve, reject) => {
    server.stdin.write('{"method":"initialized"}\n', error => error ? reject(error) : resolve());
  });
  console.log("App Server stdio handshake passed.");
} finally {
  try {
    messages.close();
    server.kill("SIGKILL");
    await closed;
  } finally {
    clearTimeout(watchdog);
  }
}
