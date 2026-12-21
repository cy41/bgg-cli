import assert from 'node:assert/strict';
import {test} from 'node:test';
import {releaseChannel} from './channel.mjs';

test('旧分支的修订版保留最新版', () => {
  assert.equal(releaseChannel('1.4.2', '1.5.0'), 'maintenance-1-4');
  assert.equal(releaseChannel('1.4.2', '1.4.10'), 'maintenance-1-4');
  assert.equal(releaseChannel('1.9.2', '2.0.0'), 'maintenance-1-9');
});

test('新版本按数字排序，发布为 latest', () => {
  assert.equal(releaseChannel('1.4.10', '1.4.9'), 'latest');
  assert.equal(releaseChannel('1.10.0', '1.9.0'), 'latest');
});

test('无法确认当前稳定版本时停止发布', () => {
  for (const invalid of [undefined, 'unknown', '2.0.0-rc.1', '1.4']) {
    assert.throws(() => releaseChannel('1.4.2', invalid));
  }
});

test('较新标签在 registry 同步前也能保护 latest', () => {
  assert.equal(releaseChannel('1.4.2', '1.4.1', ['v1.5.0', 'v1.4.2']), 'maintenance-1-4');
  assert.equal(releaseChannel('1.5.1', '1.5.0', ['v1.5.1', 'v2.0.0-beta', 'v1.4.2']), 'latest');
});
