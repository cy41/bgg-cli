// 发布前检查候选包，发布后用独立 HOME 从公共仓库安装。手动演练只读取已有 latest。
import assert from 'node:assert/strict';
import {releaseChannel} from './channel.mjs';
import {verifyReadme, verifyMetadata} from './readme.mjs';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {appendFileSync, mkdtempSync, readFileSync, readdirSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {setTimeout as sleep} from 'node:timers/promises';

const name = '@cy41/bgg-cli';
const registry = 'https://registry.npmjs.org/';
const {GITHUB_EVENT_NAME: event, VERIFY_RUN: recheck} = process.env;

function digest(file) {
  return 'sha512-' + createHash('sha512').update(readFileSync(file)).digest('base64');
}

async function packument() {
  const response = await fetch(registry + '@cy41%2fbgg-cli', {signal: AbortSignal.timeout(12000)});
  assert.equal(response.status, 200);
  return response.json();
}

async function check() {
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
  const checksum = digest(file);
  appendFileSync(process.env.GITHUB_OUTPUT, 'version=' + version + '\nintegrity=' + checksum + '\n');
  if (event === 'push') {
    const data = await packument();
    const latest = data['dist-tags'].latest;
    // npm 会异步处理上传，较新标签可能已发出但尚未出现在 registry。
    const tags = execFileSync('git', ['tag', '--merged', 'origin/main', '--list', 'v*'], {encoding: 'utf8'});
    const channel = releaseChannel(version, latest, tags.trim().split('\n'));
    appendFileSync(process.env.GITHUB_OUTPUT, 'channel=' + channel + '\n');
    console.log('Current latest:', latest, 'target tag:', channel);
  }
  console.log(name, version, checksum);
}

async function verify() {
  const live = event === 'push';
  assert.ok(live || event === 'workflow_dispatch');
  let {VERSION: version, INTEGRITY: integrity} = process.env;
  if (recheck) {
    assert.equal(event, 'workflow_dispatch');
    const files = readdirSync('output/original');
    assert.equal(files.length, 1);
    const match = /^cy41-bgg-cli-(\d+\.\d+\.\d+)\.tgz$/.exec(files[0]);
    assert.ok(match);
    version = match[1];
    integrity = digest(join('output/original', files[0]));
    console.log('Rechecking run', recheck, version, integrity);
  }
  const deadline = Date.now() + 8 * 60_000;
  for (;;) {
    try {
      const data = await packument();
      const latest = data['dist-tags'].latest;
      const target = live || recheck ? version : latest;
      if (live || recheck) {
        const channel = live ? process.env.CHANNEL : releaseChannel(version, latest);
        assert.equal(data['dist-tags'][channel], version);
        assert.equal(data.versions[version].dist.integrity, integrity);
        if (channel !== 'latest') assert.notEqual(latest, version);
        console.log('Registry integrity verified:', version, channel);
      }
      verifyMetadata(data, target);
      if (target !== latest) install(target, name + '@' + target);
      install(latest);
      return;
    } catch (error) {
      if (Date.now() >= deadline) throw error;
      console.warn(error.message);
      await sleep(10000);
    }
  }
}

function install(expected, spec = name) {
  const home = mkdtempSync(join(tmpdir(), 'bgg-install-'));
  try {
    const env = {
      HOME: home, PATH: process.env.PATH, BGG_HOME: join(home, 'library'),
      npm_config_registry: registry, npm_config_prefix: home,
      npm_config_cache: join(home, 'cache'), npm_config_fetch_retries: '1',
      npm_config_userconfig: join(home, 'empty-user'), npm_config_globalconfig: join(home, 'empty-global'),
    };
    const run = (cmd, ...args) => execFileSync(cmd, args, {cwd: home, env, encoding: 'utf8', timeout: 60000});
    run('npm', 'install', '-g', spec, '--ignore-scripts', '--no-audit', '--no-fund');
    const cli = join(home, 'bin/bgg');
    verifyReadme(readFileSync(join(home, 'lib/node_modules', name, 'README.md'), 'utf8'));
    assert.equal(run(cli, '--version').trim(), 'bgg ' + expected);
    assert.deepEqual(JSON.parse(run(cli, 'list', '182874', '--json')), {items: []});
    console.log('Anonymous install verified:', spec, expected);
  } finally {
    rmSync(home, {recursive: true, force: true});
  }
}

if (process.argv[2] === 'check') await check();
else if (process.argv[2] === 'verify') await verify();
else throw new Error('Use check or verify');
