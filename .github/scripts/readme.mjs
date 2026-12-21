import assert from 'node:assert/strict';

export function verifyReadme(text) {
  assert.ok(text.startsWith('![BGG CLI'));
  assert.ok(text.includes('## Quick start') && text.includes('# 简体中文'));
  assert.ok(text.includes('npm install -g @cy41/bgg-cli'));
}

// 维护版可能只有版本级的 readmeFilename。安装后另行强制校验真实 README.md 正文。
export function verifyMetadata(data, version) {
  const entry = data.versions[version];
  assert.ok(entry, 'Version missing in registry');
  for (const row of [entry, data]) {
    if (row.readmeFilename) assert.equal(row.readmeFilename, 'README.md');
    if (row.readme) verifyReadme(row.readme);
  }
  if (!data.readme) console.warn('Registry README empty. Checking the installed README.md.');
}
