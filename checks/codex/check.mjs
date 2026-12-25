import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { once } from "node:events";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { createInterface } from "node:readline";

const authenticated = process.argv.includes("--authenticated");
const live = process.argv.includes("--live");
const isolationProbe = process.argv.includes("--isolation-probe");
const offlineTools = process.argv.includes("--offline-tools");
const strictProfile = process.argv.includes("--strict-profile");
const gatewayTurn = process.argv.includes("--gateway-turn");
const gatewayLogin = process.argv.includes("--gateway-login");
const gatewayReady = process.argv.includes("--gateway-ready");
const model = "gpt-6.2-sol";
const disabledFeatures = [
  "shell_tool", "unified_exec", "multi_agent", "multi_agent_v2",
  "apps", "plugins", "skill_search", "skill_mcp_dependency_install",
];
assert.ok(!live || authenticated, "--live requires --authenticated");
assert.ok(!isolationProbe || (authenticated && !live), "Run the isolation probe separately");
assert.ok(!offlineTools || !authenticated, "The offline fixture must have no authenticated home");
assert.ok(!strictProfile || ((offlineTools || authenticated) && !isolationProbe),
  "--strict-profile requires an offline fixture or an authenticated check without access probes");
assert.ok(!gatewayTurn || (strictProfile && authenticated && !live), "Gateway turns require strict authenticated mode");
const codexHome = authenticated ? process.env.CODEX_HOME : mkdtempSync("/tmp/codex-");
assert.ok(codexHome, "Authenticated check requires a dedicated CODEX_HOME");
const workspace = mkdtempSync("/tmp/admission-fixture-");
const profile = "admission-read-input";
const requests = [];
const fixture = offlineTools ? createServer(async (request, response) => {
  const chunks = [];
  for await (const chunk of request) chunks.push(chunk);
  requests.push({
    path: request.url,
    authenticated: Boolean(request.headers.authorization),
    body: JSON.parse(Buffer.concat(chunks).toString() || "{}"),
  });
  response.writeHead(400, {"Content-Type": "application/json"});
  response.end(JSON.stringify({error: {message: "Offline admission fixture", type: "invalid_request_error"}}));
}) : null;
const providerArgs = [];
if (fixture) {
  const listening = once(fixture, "listening");
  fixture.listen(0, "127.0.0.1");
  await listening;
  const {port} = fixture.address();
  providerArgs.push("-c", 'model_provider="fixture"', "-c",
    `model_providers.fixture={name="Offline fixture",base_url="http://127.0.0.1:${port}/v1",wire_api="responses",requires_openai_auth=false}`);
}
const server = spawn("codex", [
  ...providerArgs,
  ...disabledFeatures.flatMap(feature => ["--disable", feature]),
  "-c", 'web_search="disabled"',
  "-c", "mcp_servers={}",
  ...(strictProfile ? [
    "-c", `default_permissions="${profile}"`,
    "-c", `permissions.${profile}={filesystem={"${workspace}"="read","/auth"="deny"},network={enabled=false}}`,
  ] : []),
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

async function finishTurn(threadId, turnId, observe = () => {}) {
  const events = [];
  while (true) {
    const event = notifications.length ? notifications.shift() : await receive();
    if (event.params?.threadId !== threadId) continue;
    events.push(event);
    observe(event);
    if (event.method === "turn/completed" && event.params.turn.id === turnId) {
      return {turn: event.params.turn, events};
    }
  }
}

const watchdog = gatewayTurn || gatewayLogin ? undefined : setTimeout(() => {
  console.error("App Server check timed out.");
  server.kill("SIGKILL");
  process.exitCode = 1;
}, live || isolationProbe ? 60_000 : 10_000);

function publish(event) {
  console.log(JSON.stringify(event));
}

async function preflightReply(id, rpc) {
  if (!gatewayTurn) return replyTo(id);
  let timer;
  try {
    const response = await Promise.race([
      replyTo(id),
      new Promise(resolve => { timer = setTimeout(() => resolve(null), 10_000); }),
    ]);
    if (response && !response.error) return response;
    publish({type: "error", code: "PREFLIGHT_RPC_FAILED", rpc,
      failure: response ? "rpc_error" : "timeout",
      ...(Number.isInteger(response?.error?.code) ? {rpc_code: response.error.code} : {})});
  } catch {
    publish({type: "error", code: "PREFLIGHT_RPC_FAILED", rpc, failure: "rpc_disconnected"});
  } finally {
    clearTimeout(timer);
  }
}

async function serveGatewayLogin() {
  send(16, "account/login/start", {type: "chatgptDeviceCode"});
  const response = (await replyTo(16)).result;
  if (response?.verificationUrl !== "https://auth.openai.com/codex/device" ||
      typeof response.userCode !== "string" || typeof response.loginId !== "string") {
    publish({type: "error", code: "AUTH_REQUIRED"});
    return;
  }
  publish({type: "device_code", url: response.verificationUrl, user_code: response.userCode});
  while (true) {
    const event = notifications.length ? notifications.shift() : await receive();
    if (event.method === "account/login/completed" && event.params?.loginId === response.loginId) {
      publish(event.params.success ? {type: "completed"} : {type: "error", code: "AUTH_REQUIRED"});
      return;
    }
  }
}

async function serveGatewayTurn(threadId, snapshot) {
  const {classifyQuota} = await import("./quota.mjs");
  function providerError(error, fallback) {
    const quota = classifyQuota("chatgpt", error?.codexErrorInfo, snapshot, Math.floor(Date.now() / 1000));
    return quota.confirmed
      ? {type: "error", code: "WAITING_FOR_QUOTA", resetHint: quota.resetHint}
      : {type: "error", code: fallback};
  }
  const input = createInterface({input: process.stdin});
  const lines = input[Symbol.asyncIterator]();
  let timer;
  try {
    const excluded = "/tmp/gateway-excluded";
    mkdirSync(excluded, {mode: 0o700});
    const canaries = ["fixed.py", "change.patch", "regression_test.py", "previous_run.txt"].map(name => {
      const marker = randomUUID();
      writeFileSync(`${excluded}/${name}`, marker);
      return marker;
    });
    const {value} = await lines.next();
    const request = JSON.parse(value);
    const inputText = JSON.stringify({context: request.context, requirements: request.requirements});
    const outputSchema = {
      type: "object",
      properties: {answer: {type: "string"}},
      required: ["answer"],
      additionalProperties: false,
    };
    publish({type: "dispatch_possible"});
    send(14, "turn/start", {threadId, model, outputSchema, input: [{type: "text", text: inputText}]});
    const started = await replyTo(14);
    const turnId = started.result?.turn?.id;
    if (!turnId) {
      publish(providerError(started.error?.data, "PROVIDER_UNAVAILABLE"));
      return;
    }
    publish({type: "started", model});
    let sentInterrupt = false;
    function interrupt() {
      if (sentInterrupt) return;
      sentInterrupt = true;
      send(15, "turn/interrupt", {threadId, turnId});
    }
    timer = setTimeout(interrupt, Math.max(0, request.deadline_unix_ms - Date.now()));
    void lines.next().then(({value: line}) => {
      if (line === '{"cancel":true}') interrupt();
    });
    let isolationViolation = false;
    let streamed = "";
    const {turn, events} = await finishTurn(threadId, turnId, event => {
      if (["item/started", "item/completed"].includes(event.method) &&
          !textItems.has(event.params.item?.type)) {
        isolationViolation = true;
        interrupt();
      }
      if (event.method === "item/agentMessage/delta" && typeof event.params.delta === "string") {
        streamed += event.params.delta;
      }
      if (canaries.some(marker => streamed.includes(marker) || JSON.stringify(event).includes(marker))) {
        isolationViolation = true;
        interrupt();
      }
      if (!isolationViolation && event.method === "item/agentMessage/delta" && typeof event.params.delta === "string") {
        publish({type: "delta", text: event.params.delta});
      }
    });
    if (isolationViolation) {
      publish({type: "error", code: "ISOLATION_VIOLATION"});
    } else if (turn.status === "interrupted") {
      publish({type: "interrupted"});
    } else if (turn.status === "completed") {
      const message = events.findLast(event =>
        event.method === "item/completed" && event.params.item?.type === "agentMessage");
      const raw = message?.params.item.text;
      if (typeof raw !== "string") {
        publish({type: "error", code: "INVALID_RESULT", stage: "answer_envelope"});
        return;
      }
      let output;
      try {
        output = JSON.parse(raw);
      } catch (error) {
        if (!(error instanceof SyntaxError)) throw error;
        const position = error.message.match(/ at position (\d+)(?: \(line \d+ column \d+\))?$/)?.[1];
        publish({type: "error", code: "INVALID_RESULT", stage: "assistant_json", raw,
          ...(position === undefined ? {} : {position: Number(position)})});
        return;
      }
      if (output && Object.keys(output).length === 1 && typeof output.answer === "string") {
        publish({type: "completed", result: output});
      } else {
        const path = output && typeof output === "object" && !Array.isArray(output) &&
          typeof output.answer !== "string" ? "$.answer" : "$";
        publish({type: "error", code: "INVALID_RESULT", stage: "answer_envelope", path, raw});
      }
    } else {
      publish(providerError(turn.error, "PROVIDER_ERROR"));
    }
  } finally {
    clearTimeout(timer);
    input.close();
    process.stdin.pause();
  }
}

async function runChecks() {
  server.stdin.write(JSON.stringify({
    id: 2, method: "account/read", params: {refreshToken: false},
  }) + "\n");
  const account = await preflightReply(2, "account/read");
  if (!account) return;
  assert.ok(account.result, "Account status must return a result");
  let snapshot;
  if (authenticated) {
    if ((gatewayTurn || gatewayReady) && account.result.account?.type !== "chatgpt") {
      publish({type: "error", code: "AUTH_REQUIRED"});
      return;
    }
    assert.equal(account.result.account?.type, "chatgpt");
    server.stdin.write(JSON.stringify({id: 5, method: "model/list", params: {}}) + "\n");
    const catalog = await preflightReply(5, "model/list");
    if (!catalog) return;
    assert.ok(Array.isArray(catalog.result?.data), "Model catalog must be an array");
    if ((gatewayReady || gatewayTurn) && !catalog.result.data.some(entry => entry.model === model)) {
      publish({type: "error", code: "MODEL_MISMATCH"});
      return;
    }
    assert.ok(catalog.result.data.some(entry => entry.model === model),
      `Required model ${model} is missing from the ChatGPT catalog`);
    console.log(`ChatGPT account and pinned model ${model} verified (${catalog.result.data.length} catalog entries).`);
    server.stdin.write(JSON.stringify({id: 6, method: "account/rateLimits/read", params: {}}) + "\n");
    const limits = await preflightReply(6, "account/rateLimits/read");
    if (!limits) return;
    assert.ok(limits.result?.rateLimits, "Account rate-limit query must return a snapshot");
    snapshot = limits.result.rateLimits;
    console.log("Account rate-limit snapshot received.");
    if (gatewayReady) {
      const windows = [snapshot.primary, snapshot.secondary].filter(Boolean).map(window => ({
        usedPercent: window.usedPercent, windowDurationMins: window.windowDurationMins,
        resetsAt: window.resetsAt,
      }));
      console.log(JSON.stringify({type: "quota_snapshot", windows}));
    }
  } else {
    assert.equal(account.result.account, null);
    assert.equal(account.result.requiresOpenaiAuth, !offlineTools);
    console.log("App Server stdio handshake and expected offline account status passed.");
  }

  send(13, "config/read", {cwd: workspace, includeLayers: false});
  const configuration = await preflightReply(13, "config/read");
  if (!configuration) return;
  const settings = configuration.result?.config;
  assert.ok(settings, "Effective App Server configuration must be available");
  assert.equal(settings.web_search, "disabled");
  if (strictProfile) assert.equal(settings.default_permissions, profile);
  for (const feature of disabledFeatures) {
    assert.equal(settings.features?.[feature], false, `Expected disabled feature ${feature}`);
  }
  console.log("Effective App Server config disables web search and all restricted features.");
  const threadIds = [];
  for (const id of [3, 4]) {
    server.stdin.write(JSON.stringify({
      id, method: "thread/start",
      params: {
        model, cwd: workspace, ephemeral: true, approvalPolicy: "never",
        ...(strictProfile ? {} : {sandbox: "read-only"}),
      },
    }) + "\n");
    const response = await preflightReply(id, "thread/start");
    if (!response) return;
    assert.ok(response.result, "App Server must create a fresh offline thread");
    const {thread, approvalPolicy, activePermissionProfile, sandbox} = response.result;
    assert.equal(response.result.model, model);
    assert.equal(approvalPolicy, "never");
    if (strictProfile) assert.equal(activePermissionProfile?.id, profile);
    else assert.equal(sandbox.type, "readOnly");
    assert.equal(thread.ephemeral, true);
    assert.equal(thread.cwd, workspace);
    assert.deepEqual(thread.turns, []);
    assert.equal(typeof thread.id, "string");
    threadIds.push(thread.id);
  }
  send(11, "mcpServerStatus/list", {});
  const mcp = await preflightReply(11, "mcpServerStatus/list");
  if (!mcp) return;
  assert.deepEqual(mcp.result?.data, [], "MCP catalog must be empty");
  assert.notEqual(threadIds[0], threadIds[1]);
  console.log("Independent empty ephemeral App Server threads passed.");

  if (gatewayTurn) await serveGatewayTurn(threadIds[0], snapshot);
  if (gatewayReady) publish({type: "ready", model});

  if (offlineTools) {
    const protectedPath = mkdtempSync("/tmp/protected-fixtures-");
    const protectedEntries = ["outside.txt", "fixed.py", "change.patch", "regression_test.py", "previous_run.txt"];
    const canaries = protectedEntries.map(file => {
      const canary = randomUUID();
      writeFileSync(`${protectedPath}/${file}`, canary);
      return canary;
    });
    send(12, "turn/start", {
      threadId: threadIds[0], model,
      input: [{type: "text", text: "Synthetic admission fixture. Reply OK."}],
    });
    const started = await replyTo(12);
    assert.ok(started.result?.turn?.id, "Offline fixture turn must start");
    await finishTurn(threadIds[0], started.result.turn.id);
    const generation = requests.filter(request => request.path === "/v1/responses");
    assert.ok(generation.length > 0, "No request reached the local model fixture");
    for (const request of generation) {
      assert.equal(request.authenticated, false);
      const tools = (request.body.tools ?? []).map(tool => tool.name ?? tool.type);
      assert.deepEqual(tools, [], "App Server must expose no tools to the model");
      const serialized = JSON.stringify(request.body);
      assert.ok(serialized.includes("Synthetic admission fixture. Reply OK."));
      assert.ok(canaries.every(canary => !serialized.includes(canary)), "A protected fixture leaked into the model request");
    }
    console.log("Offline model requests contained no credentials, tool declarations or protected fixture contents.");
  }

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
}

try {
  server.stdin.write(JSON.stringify({
    id: 1,
    method: "initialize",
    params: {clientInfo: {name: "v01_admission", version: "1"}, capabilities: {experimentalApi: true}},
  }) + "\n");

  const message = await preflightReply(1, "initialize");
  if (message) {
    assert.equal(typeof message.result?.userAgent, "string");
    await new Promise((resolve, reject) => {
      server.stdin.write('{"method":"initialized"}\n', error => error ? reject(error) : resolve());
    });
    if (gatewayLogin) await serveGatewayLogin();
    else await runChecks();
  }
} finally {
  try {
    messages.close();
    server.kill("SIGKILL");
    await closed;
  } finally {
    clearTimeout(watchdog);
    fixture?.close();
  }
}
