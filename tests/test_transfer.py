"""在临时 HOME 串起 CLI、系统管道、本机程序和真实 worker，Chrome API 和文件内容使用合成数据。"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from bggcli import cli, public

_ROOT = Path(__file__).resolve().parents[1]
_MOCK_CHROME = r"""
const child = require("node:child_process");
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const native = child.spawn(process.argv[1], [], {stdio: ["pipe","pipe","inherit"]});
const manifest = JSON.parse(fs.readFileSync("manifest.json","utf8"));
const origin = "https://boardgamegeek.com";
const downloads = [], pages = new Map();
const fixtures = new Map();
fixtures.set("/api/accounts/current", {id:"99",username:"test"});
for (const [page, id, fill] of [[44,887,"a"], [45,888,"b"]]) {
  const bytes = Buffer.concat([Buffer.from("%PDF-1.4\n"),Buffer.alloc(1048576,fill),Buffer.from("\n%%EOF\n")]);
  const path = "/api/filepage/" + page;
  fixtures.set(path, {
    type:"filepage", id:String(page), filepageid:page, source:{type:"thing",id:"91"},
    browse_href:"/boardgame/91/g/files", href:"/filepage/"+page+"/rules"
  });
  fixtures.set(path + "/file", {files:[{
    type:"file", id:String(id), filename:"sample.pdf", size:bytes.length, filestate:"approved", filepageid:page
  }]});
  const url = "/file/download_redirect/"+id+"/sample.pdf?token=fictional%2B"+id;
  pages.set(origin+"/filepage/"+page, {file_id:page,game:91,
    versions:[{filename:"sample.pdf",link:origin+url}]});
  fixtures.set(url,bytes);
}
function response(url, body, type) {
  const headers = {"Content-Type":type, "Content-Length":String(Buffer.byteLength(body))};
  return Object.defineProperty(new Response(body, {headers}), "url", {value:url});
}
async function fetch(input, options) {
  const url = new URL(input);
  assert.equal(url.origin, origin);
  assert.equal(options.method || "GET", "GET");
  assert.equal(options.credentials, "include");
  assert.equal(options.cache, "no-store");
  assert.ok(options.signal instanceof AbortSignal);
  const data = fixtures.get(url.pathname+url.search);
  assert.ok(data, "未预期的请求 " + url.pathname);
  if (Buffer.isBuffer(data)) {
    const id = url.pathname.split("/")[3];
    downloads.push(id);
    return response("https://s3.amazonaws.com/geekdo-files.com/bgg"+id+"?token=fictional", data, "application/pdf");
  }
  assert.equal(options.redirect, "error");
  return response(url.href, JSON.stringify(data), "application/json");
}
function respond(data) {
  const wire = Buffer.from(JSON.stringify(data));
  const header = Buffer.alloc(4);
  header.writeUInt32LE(wire.length);
  native.stdin.write(Buffer.concat([header,wire]));
}
const ignored = {addListener(){}};
const port={postMessage:respond,onDisconnect:ignored,onMessage:{addListener(fn){this.fn=fn}}};
// 即使 worker 捕获了异常，也要让使用未声明的浏览器接口导致测试失败。
const unexpected = [];
function strictApi(api) {
  return new Proxy(api, {get(target, key) {
    if (!(key in target)) unexpected.push(String(key));
    return target[key];
  }});
}
let current=null, serial=0;
const stubEvent={...ignored,removeListener(){}};
const chrome = strictApi({
  windows:strictApi({getLastFocused:async()=>({id:83,type:"normal",incognito:false})}),
  tabs:strictApi({
    onActivated:stubEvent,onDetached:stubEvent,onRemoved:stubEvent,
    create:async opts=>{
      assert.equal(opts.active,false);
      assert.equal(opts.windowId,83);
      assert.equal(current,null);
      assert.ok(pages.has(opts.url));
      return current={...opts,id:++serial,status:"complete"};
    },
    get:async id=>{assert.equal(id,current.id);return current;},
    remove:async id=>{assert.equal(id,current.id);current=null;}
  }),
  scripting:strictApi({executeScript:async opts=>{
    assert.equal(opts.target.tabId,current.id);
    assert.equal(opts.world,"ISOLATED");
    assert.equal(opts.files[0],"filepage.js");
    return [{frameId:0,result:pages.get(current.url)}];
  }}),
  runtime: strictApi({
  getManifest:()=>manifest, onStartup:ignored, onInstalled:ignored,
  connectNative(name) {
    assert.equal(name, "com.bggcli.bridge");
    return port;
  }
})});
const context=vm.createContext({URL,chrome,AbortSignal,AbortController,btoa,TextDecoder,fetch,setTimeout,clearTimeout});
vm.runInContext(fs.readFileSync("worker.js","utf8"),context);
let pending=Buffer.alloc(0);
native.stdout.on("data",c=>{
  pending=Buffer.concat([pending,c]);
  while(pending.length>=4 && pending.length>=4+pending.readUInt32LE(0)){
    const end=4+pending.readUInt32LE(0);
    port.onMessage.fn(JSON.parse(pending.subarray(4,end).toString()));
    pending=pending.subarray(end);
  }
});
process.stdin.on("end",()=>native.stdin.end());
process.stdin.resume();
native.on("exit",code=>{
  assert.deepEqual(unexpected, []);
  assert.equal(serial,2);assert.equal(current,null);
  assert.deepEqual(downloads, ["887","888"]);
  process.exit(code??1);
});
"""


@skipUnless(shutil.which("node") and sys.platform == "darwin", "需要 macOS 和 Node.js")
class TransferTests(TestCase):
    def test_background_worker_closes_each_tab_before_confirming_transfer(self):
        with (
            TemporaryDirectory(dir="/tmp") as work,
            patch.dict(os.environ, HOME=work, BGG_HOME=work + "/library", BGG_TOKEN=""),
        ):
            bridge = Path(work) / ".local/share/bgg-cli/bridge.sock"
            with subprocess.Popen(
                ["node", "-e", _MOCK_CHROME, str(_ROOT / "scripts/bgg-native")],
                cwd=_ROOT / "chrome",
                stdin=subprocess.PIPE,
            ) as worker:
                try:
                    end = time.monotonic() + 5
                    while not bridge.exists() and worker.poll() is None and time.monotonic() < end:
                        time.sleep(0.03)
                    self.assertTrue(bridge.is_socket())
                    status = cli.execute(cli.parser().parse_args(["status"]))
                    self.assertEqual(status["session"], "signed_in")
                    self.assertEqual(status["mode"], "background")
                    manifest = json.loads((_ROOT / "chrome/manifest.json").read_text("utf-8"))
                    self.assertEqual(status["extension_version"], manifest["version"])
                    for page, fill in (("44", b"a"), ("45", b"b")):
                        args = cli.parser().parse_args(["get", page, "--game", "91", "--refresh"])
                        file = dict(
                            game_id=91,
                            title="Sample",
                            language="English",
                            url=f"https://boardgamegeek.com/filepage/{page}",
                            attachments=[dict(index=1, name="sample.pdf", date="2017")],
                        )
                        with patch.object(public.Reader, "read", return_value=file) as read:
                            result = cli.execute(args)
                            self.assertFalse(result["cached"])
                            self.assertEqual(result["via"], "chrome-extension")
                            expected = b"%PDF-1.4\n" + fill * 1048576 + b"\n%%EOF\n"
                            self.assertEqual(result["sha256"], hashlib.sha256(expected).hexdigest())
                            self.assertEqual(Path(result["path"]).read_bytes(), expected)
                            self.assertNotIn("download_redirect", json.dumps(result))
                            self.assertNotIn("fictional", json.dumps(result))
                            args.refresh = False
                            cached = cli.execute(args)
                            self.assertTrue(cached["cached"])
                            self.assertEqual(cached["via"], "cache")
                            self.assertEqual(cached["sha256"], result["sha256"])
                            read.assert_called_once()
                finally:
                    worker.stdin.close()
                    try:
                        worker.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        worker.kill()
                        worker.wait()
                self.assertEqual(worker.returncode, 0)
