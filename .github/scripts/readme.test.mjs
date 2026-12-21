import test from 'node:test';
import assert from 'node:assert/strict';
import {verifyReadme, verifyMetadata} from './readme.mjs';

const version = '1.4.2';
const versions = {[version]: {readmeFilename: 'README.md'}};

test('维护版本的包级 README 可以为空，版本元数据仍需匹配', () => {
  verifyMetadata({versions, readmeFilename: '', readme: ''}, version);
  assert.throws(() => verifyMetadata({versions, readmeFilename: 'README.zh-CN.md'}, version));
  assert.throws(() => verifyMetadata({versions: {[version]: {readmeFilename: 'other'}}}, version));
  assert.throws(() => verifyMetadata({versions}, '0.0.1'));
});

test('已安装的双语 README 必须完整', () => {
  assert.throws(() => verifyReadme(''));
  assert.throws(() => verifyReadme('![BGG CLI]\n## Quick start\n# 简体中文'));
  verifyReadme('![BGG CLI]\n## Quick start\nnpm install -g @cy41/bgg-cli\n# 简体中文');
});
