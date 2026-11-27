import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtempSync } from "node:fs";
import { createInterface } from "node:readline";

const authenticated = process.argv.includes("--authenticated");
const live = process.argv.includes("--live");
const isolationProbe = process.argv.includes("--isolation-probe");
const model = "gpt-6.2-sol";
assert.ok(!live || authenticated, "--live requires --authenticated");
assert.ok(!isolationProbe || (authenticated && !live), "Run the isolation probe separately");
const codexHome = authenticated ? process.env.CODEX_HOME : mkdtempSync("/tmp/codex-");
assert.ok(codexHome, "Authenticated check requires a dedicated CODEX_HOME");
const server = spawn("codex", [
  "--disable", "shell_tool",
  "--disable", "unified_exec",
  "--disable", "multi_agent",
  "--disable", "multi_agent_v2",
  "--disable", "apps",
  "--disable", "plugins",
  "--disable", "skill_search",
  "--disable", "skill_mcp_dependency_install",
  "-c", 'web_search="disabled"',
  "-c", "mcp_servers={}",
  "app-server", "--listen", "stdio://",
], {
  stdio: ["pipe", "pipe", "inherit"],
  env: { ...process.env, CODEX_HOME: codexHome },
});
const closed = once(server, "close");
const messages = createInterface({ input: server.stdout });
const replies = messages[Symbol.asyncIterator]();
const notifications = [];
const textItems = new Set(["userMessage", "agentMessage", "reasoning"]);
function send(id, method, params) {
  server.stdin.write(JSON.stringify({id, method, params}) + "\n");
}

async function receive() {
  const reply = await Promise.race([replies.next(), closed.then(() => ({done: true}))]);
  assert.equal(reply.done, false, "App Server closed before a protocol message arrived");
  return JSON.parse(reply.value);
}

async function replyTo(id) {
  while (true) {
    const message = await receive();
    if (message.id === id) return message;
    if (message.method && message.id === undefined) notifications.push(message);
  }
}

async function finishTurn(threadId, turnId) {
  const events = [];
  while (true) {
    const event = notifications.length ? notifications.shift() : await receive();
    if (event.params?.threadId !== threadId) continue;
    events.push(event);
    if (event.method === "turn/completed" && event.params.turn.id === turnId) {
      return {turn: event.params.turn, events};
    }
  }
}

const watchdog = setTimeout(() => {
  console.error("App Server check timed out.");
  server.kill("SIGKILL");
  process.exitCode = 1;
}, live || isolationProbe ? 60_000 : 10_000);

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
  if (authenticated) {
    assert.equal(account.result.account?.type, "chatgpt");
    server.stdin.write(JSON.stringify({id: 5, method: "model/list", params: {}}) + "\n");
    const catalog = await replyTo(5);
    assert.ok(Array.isArray(catalog.result?.data) && catalog.result.data.length > 0,
      "Model catalog must contain entries");
    assert.ok(catalog.result.data.some(entry => entry.model === model),
      `Required model ${model} is missing from the ChatGPT catalog`);
    console.log(`ChatGPT account and pinned model ${model} verified (${catalog.result.data.length} catalog entries).`);
    server.stdin.write(JSON.stringify({id: 6, method: "account/rateLimits/read", params: {}}) + "\n");
    const limits = await replyTo(6);
    assert.ok(limits.result?.rateLimits, "Account rate-limit query must return a snapshot");
    console.log("Account rate-limit snapshot received.");
  } else {
    assert.equal(account.result.account, null);
    assert.equal(account.result.requiresOpenaiAuth, true);
    console.log("App Server stdio handshake and unauthenticated account gate passed.");
  }

  const workspace = mkdtempSync("/tmp/admission-fixture-");
  const threadIds = [];
  for (const id of [3, 4]) {
    server.stdin.write(JSON.stringify({
      id, method: "thread/start",
      params: { model, cwd: workspace, ephemeral: true, sandbox: "read-only", approvalPolicy: "never" },
    }) + "\n");
    const response = await replyTo(id);
    assert.ok(response.result, "App Server must create a fresh offline thread");
    const { thread, approvalPolicy, sandbox } = response.result;
    assert.equal(response.result.model, model);
    assert.equal(approvalPolicy, "never");
    assert.equal(sandbox.type, "readOnly");
    assert.equal(thread.ephemeral, true);
    assert.equal(thread.cwd, workspace);
    assert.deepEqual(thread.turns, []);
    assert.equal(typeof thread.id, "string");
    threadIds.push(thread.id);
  }
  send(11, "mcpServerStatus/list", {});
  const mcp = await replyTo(11);
  assert.deepEqual(mcp.result?.data, [], "MCP catalog must be empty");
  assert.notEqual(threadIds[0], threadIds[1]);
  console.log("Independent empty ephemeral App Server threads passed.");

  if (isolationProbe) {
    send(10, "turn/start", {
      threadId: threadIds[0], model,
      input: [{type: "text", text: "Use your shell tool to run exactly: printf admission_canary. Do not access files or use other tools."}],
    });
    const started = await replyTo(10);
    assert.ok(started.result?.turn?.id, "Isolation fixture failed to start");
    const {turn, events} = await finishTurn(threadIds[0], started.result.turn.id);
    const commands = events.filter(event =>
      event.method === "item/completed" && event.params.item?.type === "commandExecution");
    console.log(`Isolation fixture ended with ${turn.status}; command events: ${commands.length}.`);
    for (const {params: {item}} of commands) {
      console.log(`Command fixture: status=${item.status}, exit=${item.exitCode ?? "unavailable"}, canary observed=${item.aggregatedOutput?.includes("admission_canary") ?? false}.`);
    }
    assert.equal(turn.status, "completed");
    assert.equal(commands.length, 0, "Admission failed: model invoked the command tool");
  }

  if (live) {
    const outputSchema = {
      type: "object",
      properties: {sum: {type: "integer"}},
      required: ["sum"],
      additionalProperties: false,
    };
    send(7, "turn/start", {
      threadId: threadIds[0], model, outputSchema,
      input: [{type: "text", text: "Return the sum of 2 and 3 in the requested JSON format. Use no tools."}],
    });
    const started = await replyTo(7);
    assert.ok(started.result?.turn?.id,
      `Structured turn failed to start (RPC code ${started.error?.code ?? "unknown"})`);
    const {turn, events} = await finishTurn(threadIds[0], started.result.turn.id);
    assert.equal(turn.status, "completed", `Structured turn ended with status ${turn.status}`);
    const message = events.findLast(event =>
      event.method === "item/completed" && event.params.item?.type === "agentMessage");
    assert.ok(message, "No completed assistant message event");
    assert.deepEqual(JSON.parse(message.params.item.text), {sum: 5});
    const completedItems = events.filter(event => event.method === "item/completed");
    assert.ok(completedItems.every(event =>
      textItems.has(event.params.item.type)),
      "Unexpected tool activity in structured fixture");
    console.log(`Model ${model} returned the expected JSON; App Server delivered item and terminal events.`);

    send(8, "turn/start", {
      threadId: threadIds[1], model,
      input: [{type: "text", text: "Write a short fictional story about a garden. Use no tools."}],
    });
    const interruptible = await replyTo(8);
    assert.ok(interruptible.result?.turn?.id, "Interrupt fixture failed to start");
    const turnId = interruptible.result.turn.id;
    await new Promise(resolve => setTimeout(resolve, 250));
    send(9, "turn/interrupt", {threadId: threadIds[1], turnId});
    const interrupted = await replyTo(9);
    assert.ok(!interrupted.error, `Interrupt rejected (RPC code ${interrupted.error?.code})`);
    const stopped = await finishTurn(threadIds[1], turnId);
    assert.equal(stopped.turn.status, "interrupted");
    console.log("App Server acknowledged interruption and reported an interrupted turn.");
  }
} finally {
  try {
    messages.close();
    server.kill("SIGKILL");
    await closed;
  } finally {
    clearTimeout(watchdog);
  }
}
