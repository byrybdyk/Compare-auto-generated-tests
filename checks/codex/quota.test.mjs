import assert from "node:assert/strict";
import test from "node:test";

function classifyQuota(accountType, codexErrorInfo, snapshot, now) {
  if (accountType !== "chatgpt" || codexErrorInfo !== "usageLimitExceeded") {
    return {confirmed: false};
  }
  const exhausted = [snapshot?.primary, snapshot?.secondary]
    .filter(window => window?.usedPercent >= 100);
  const resets = exhausted.map(window => window.resetsAt);
  const resetHint = resets.length && resets.every(reset => Number.isSafeInteger(reset) && reset > now)
    ? Math.max(...resets) : null;
  return {confirmed: true, resetHint};
}

test("ChatGPT usage quota is distinct from transport throttling and spend limits", () => {
  const snapshot = {primary: {usedPercent: 100, resetsAt: 200}};
  assert.deepEqual(classifyQuota("chatgpt", "usageLimitExceeded", snapshot, 100),
    {confirmed: true, resetHint: 200});
  for (const error of ["rateLimitExceeded", "serverOverloaded", "apiKeySpendLimitExceeded",
    {httpConnectionFailed: {httpStatusCode: 429}}, null]) {
    assert.deepEqual(classifyQuota("chatgpt", error, snapshot, 100), {confirmed: false});
  }
  assert.deepEqual(classifyQuota("apiKey", "usageLimitExceeded", snapshot, 100), {confirmed: false});
});

test("missing or stale reset information leaves recovery time unknown", () => {
  for (const snapshot of [null, {primary: {usedPercent: 100, resetsAt: 90}},
    {primary: {usedPercent: 100, resetsAt: 200}, secondary: {usedPercent: 100}}]) {
    assert.deepEqual(classifyQuota("chatgpt", "usageLimitExceeded", snapshot, 100),
      {confirmed: true, resetHint: null});
  }
  assert.deepEqual(classifyQuota("chatgpt", "usageLimitExceeded", {
    primary: {usedPercent: 100, resetsAt: 200}, secondary: {usedPercent: 100, resetsAt: 300},
  }, 100), {confirmed: true, resetHint: 300});
});
