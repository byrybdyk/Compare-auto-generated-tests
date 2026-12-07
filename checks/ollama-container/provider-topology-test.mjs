import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';

function config(files, services) {
  const args = ['compose', ...files.flatMap(file => ['-f', file]),
    'config', '--format', 'json', ...services];
  return JSON.parse(execFileSync('docker', args, {
    encoding: 'utf8',
    env: {...process.env, BENCHMARK_CODEX_GATEWAY_CONFIG_JSON: '{}'},
  }));
}

for (const files of [['compose.yaml'], ['compose.yaml', 'compose.codex.yaml']]) {
  const {services} = config(files, ['web', 'runner']);
  assert.deepEqual(Object.keys(services).sort(), ['runner', 'web']);
  assert(!Object.hasOwn(services.web.depends_on, 'ollama'));
  assert.equal(Boolean(services.web.secrets?.length), files.length === 2);
}

const {services} = config(['compose.yaml'], ['web', 'runner', 'ollama']);
assert.deepEqual(Object.keys(services).sort(), ['ollama', 'runner', 'web']);
assert(!services.web.secrets?.length);
assert(!services.ollama.ports?.length);
console.log('Independent Compose service sets and Codex secret scope passed.');
