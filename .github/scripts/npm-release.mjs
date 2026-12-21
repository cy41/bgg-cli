// 发布前检查候选包，发布后用独立 HOME 从公共仓库安装。手动演练只读取已有 latest。
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {appendFileSync, mkdtempSync, readFileSync, readdirSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {setTimeout as sleep} from 'node:timers/promises';

const name = '@cy41/bgg-cli';
const registry = 'https://registry.npmjs.org/';
const {GITHUB_EVENT_NAME: event, VERSION: version, INTEGRITY: integrity} = process.env;

function verifyReadme(text) {
  assert.ok(text.startsWith('![BGG CLI'));
  assert.ok(text.includes('## Quick start') && text.includes('# 简体中文'));
  assert.ok(text.includes('npm install -g ' + name));
}

function check() {
  const dir = 'output/release';
  const version = JSON.parse(readFileSync('package.json')).version;
  const filename = 'cy41-bgg-cli-' + version + '.tgz';
  assert.deepEqual(readdirSync(dir).filter(f => f.endsWith('.tgz')), [filename]);
  const file = join(dir, filename);
  const extract = path => execFileSync('tar', ['-xOzf', file, 'package/' + path], {encoding: 'utf8'});
  const pkg = JSON.parse(extract('package.json'));
  assert.equal(pkg.name, name);
  assert.equal(pkg.version, version);
  assert.equal(pkg.license, 'MIT');
  assert.equal(pkg.bin.bgg, 'bgg');
  assert.equal(pkg.repository.url, 'git+https://github.com/cy41/bgg-cli.git');
  assert.equal(pkg.scripts, undefined);
  assert.deepEqual(pkg.publishConfig, {registry, access: 'public'});
  verifyReadme(extract('README.md'));
  const digest = 'sha512-' + createHash('sha512').update(readFileSync(file)).digest('base64');
  appendFileSync(process.env.GITHUB_OUTPUT, 'version=' + version + '\nintegrity=' + digest + '\n');
  console.log(name, version, digest);
}

async function verify() {
  const live = event === 'push';
  assert.ok(live || event === 'workflow_dispatch');
  for (let i = 0; i < 12; i++) {
    try {
      const response = await fetch(registry + '@cy41%2fbgg-cli', {signal: AbortSignal.timeout(12000)});
      assert.equal(response.status, 200);
      const data = await response.json();
      const latest = data['dist-tags'].latest;
      if (live) {
        assert.equal(latest, version);
        assert.equal(data.versions[latest].dist.integrity, integrity);
      }
      assert.equal(data.readmeFilename, 'README.md');
      verifyReadme(data.readme);
      install(latest);
      return;
    } catch (error) {
      if (i === 11) throw error;
      console.warn(error.message);
      await sleep(10000);
    }
  }
}

function install(latest) {
  const home = mkdtempSync(join(tmpdir(), 'bgg-install-'));
  try {
    const env = {
      HOME: home, PATH: process.env.PATH, BGG_HOME: join(home, 'library'),
      npm_config_registry: registry, npm_config_prefix: home,
      npm_config_cache: join(home, 'cache'), npm_config_fetch_retries: '1',
      npm_config_userconfig: join(home, 'empty-user'), npm_config_globalconfig: join(home, 'empty-global'),
    };
    const run = (cmd, ...args) => execFileSync(cmd, args, {cwd: home, env, encoding: 'utf8', timeout: 60000});
    run('npm', 'install', '-g', name, '--ignore-scripts', '--no-audit', '--no-fund');
    const cli = join(home, 'bin/bgg');
    assert.equal(run(cli, '--version').trim(), 'bgg ' + latest);
    assert.deepEqual(JSON.parse(run(cli, 'list', '182874', '--json')), {items: []});
    console.log('Anonymous install verified:', name, latest);
  } finally {
    rmSync(home, {recursive: true, force: true});
  }
}

if (process.argv[2] === 'check') check();
else if (process.argv[2] === 'verify') await verify();
else throw new Error('Use check or verify');
