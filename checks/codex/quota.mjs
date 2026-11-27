export function classifyQuota(accountType, codexErrorInfo, snapshot, now) {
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
