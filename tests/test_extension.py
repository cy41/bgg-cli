"""模拟 Chrome 临时标签的生命周期、页面核对与下载。不会连接真实浏览器。"""

import json
import shutil
import subprocess
from pathlib import Path
from unittest import TestCase, skipUnless

_ROOT = Path(__file__).resolve().parents[1]
_EXTENSION = _ROOT / "chrome"
_WORKER = r"""
const fs = require("node:fs"),vm = require("node:vm"),assert = require("node:assert/strict");
const manifest = JSON.parse(fs.readFileSync("manifest.json","utf8"));
const plain = value => JSON.parse(JSON.stringify(value));
const ignored={addListener(){}}, replies=[], calls=[], chunks=[];
const input={addListener(fn){this.fire=fn}};
const chrome={runtime:{getManifest:()=>manifest,onInstalled:ignored,onStartup:ignored,
  connectNative(name){assert.equal(name,"com.bggcli.bridge");
    return {onMessage:input, onDisconnect:ignored, postMessage:x=>replies.push(plain(x))}}}};
const site="https://boardgamegeek.com", account="/api/accounts/current", info="/api/filepage/155409";
const page={type:"filepage",id:"155409",filepageid:155409,source:{type:"thing",id:"182874"}};
const item={type:"file",id:"200467",filepageid:155409,filestate:"approved",size:530000,filename:"rules.pdf"};
const file={action:"get",file_id:155409,game:182874,index:1,filename:"rules.pdf"};

const link="/file/download_redirect/200467/rules.pdf?ticket=R%2B4&v=1";
const rendered={game:182874,file_id:155409,versions:[{filename:"rules.pdf",link:site+link}]};
let result=rendered, broken, simulate="", created=0, closed=0, current, loadAttempts=0, windowQueries=0;
const listeners=()=>{const all=new Set();return {
  addListener:f=>all.add(f),removeListener:f=>all.delete(f),fire:v=>all.forEach(f=>f(v)),size:()=>all.size
}};
const win={id:77,type:"normal",incognito:false};
chrome.windows={getLastFocused:async options=>{
  windowQueries++;
  assert.deepEqual(plain(options),{windowTypes:["normal"]});
  if(simulate==="noWindow")throw Error();
  return simulate==="private"?{...win,incognito:true}:win;
}};
chrome.tabs={
  onActivated:listeners(),onRemoved:listeners(),onDetached:listeners(),onUpdated:listeners(),
  create:async options=>{
    assert.deepEqual(plain(options),{url:site+"/filepage/155409",windowId:77,active:false});
    current={id:++created,windowId:77,active:false,incognito:false,status:"complete",url:options.url};
    return {...current};
  },
  get:async id=>{assert.equal(id,current.id);return {...current}},
  remove:async id=>{
    assert.equal(id,current.id);assert.equal(current.active,false);
    if(simulate==="cannotClose")throw Error();
    closed++;chrome.tabs.onRemoved.fire(id);
  }
};
chrome.scripting={executeScript:async options=>{
  loadAttempts++;
  assert.deepEqual(plain(options.target),{tabId:current.id});
  assert.equal(options.world,"ISOLATED");
  assert.deepEqual(plain(options.files),["filepage.js"]);
  if(simulate==="taken")chrome.tabs.onActivated.fire({tabId:current.id});
  if(simulate==="moved")chrome.tabs.onDetached.fire(current.id);
  if(simulate==="closed")chrome.tabs.onRemoved.fire(current.id);
  if(simulate==="elsewhere")current.url="https://example.invalid/";
  if(simulate==="select")current.active=true;
  if(simulate==="unrelated")chrome.tabs.onActivated.fire({tabId:9999});
  if(simulate==="wait" || (simulate==="dynamic" && loadAttempts===1))return [{frameId:0,result:null}];
  return [{frameId:0,result:plain(result)}];
}};
const s3="https://s3.amazonaws.com/geekdo-files.com/bgg200467";
const status={action:"status"};
let auth={}, details=page, list={files:[item]}, download={}, control={}, cancelled=0;
let homepage={}, afterHome, advance=0;
function make(url,body,options={}) {
  const headers=new Headers({"Content-Type":options.type||"application/json; charset=utf-8",...options.headers});
  const response=new Response(body,{status:options.status||200,headers});
  return Object.defineProperty(response,"url",{value:options.url||url});
}
async function fetch(url,options){
  const path=new URL(url).pathname+new URL(url).search;
  calls.push(path);
  if(path===broken)throw Error("synthetic-network-failure");
  assert.equal(url,site+path);
  assert.equal(options.credentials,"include");
  assert.equal(options.cache,"no-store");
  assert.ok(options.signal instanceof AbortSignal);
  if(path===link) {
    const data=Buffer.alloc(download.length??530000,97);
    return make(s3+"?signature=secret",data,{type:"application/pdf",...download});
  }
  assert.equal(options.redirect,"error");
  if(path===account||path==="/"){
    // 账户和首页都只允许检查响应头，不得读取网页或个人资料。
    if(path==="/"){
      assert.equal(options.method??"GET","GET");
      assert.equal(options.body,undefined);
      if(afterHome)auth=afterHome;
    }
    const response=make(url,null,path===account?auth:{type:"text/html",...homepage});
    Object.defineProperty(response,"body",{value:{cancel:async()=>{cancelled++}}});
    response.json=()=>assert.fail("不读取账户或首页正文");
    response.text=response.json;
    return response;
  }
  assert.ok(path===info||path===info+"/file");
  return make(url,JSON.stringify(path===info?details:list),control);
}
const worker=vm.createContext({URL,chrome,AbortSignal,AbortController,btoa,TextDecoder,fetch,
  Date:{now:()=>Date.now()+advance},setTimeout:(f,t)=>setTimeout(f,t>10000?t:0),clearTimeout});
vm.runInContext(fs.readFileSync("worker.js","utf8"),worker);
const go=async obj=>plain(await worker.handle(obj,x=>chunks.push(plain(x))));
const state=session=>({session,mode:"background",extension_version:manifest.version});
async function run(){
  switch(process.argv[1]){
  case "login":
    for(const [opts,result] of [[{},"signed_in"],[{status:404},"guest"],[{status:401},"guest"],
        [{headers:{"CF-Mitigated":"challenge"}},"verification_required"]]){
      auth=opts;
      advance+=301000;
      calls.length=cancelled=0;
      assert.deepEqual(await go(status),state(result));
      assert.deepEqual(calls,result==="guest"?[account,"/",account]:[account]);
      assert.equal(calls.length,cancelled);
      if(result!=="signed_in"){
        calls.length=cancelled=0;
        advance+=301000;
        assert.deepEqual(await go(file),{error:result==="guest"?"SIGN_IN":"VERIFY"});
        assert.deepEqual(calls,[account]);
        assert.equal(cancelled,1);
      }
    }
    calls.length=0;
    auth={status:429};
    assert.deepEqual(await go(status),{error:"DOWNLOAD_LIMIT"});
    auth={status:403};
    assert.deepEqual(await go(status),{error:"NO_ACCESS"});
    for(const opts of [{status:500},{type:"text/html"},{headers:{"Content-Length":"0"}}]){
      auth=opts;
      assert.deepEqual(await go(status),{error:"ACCOUNT_NETWORK"});
    }
    auth={url:site+"/wrong"};
    assert.deepEqual(await go(status),{error:"MISMATCH"});
    auth={};
    input.fire(status);
    await new Promise(resolve=>setImmediate(resolve));
    assert.deepEqual(replies,[state("signed_in")]);
    assert.ok(calls.every(x=>x===account));
    break;
  case "recover":
    auth={status:401};
    afterHome={};
    assert.deepEqual(await go(status),state("signed_in"));
    assert.deepEqual(calls,[account,"/",account]);
    // 首页成功不代表会话恢复，仍由后续账户检查决定。
    auth={status:404};
    afterHome=undefined;
    calls.length=0;
    assert.deepEqual(await go(status),state("guest"));
    for(let poll=0;poll<36;poll++){
      advance+=5000;
      assert.deepEqual(await go(status),state("guest"));
    }
    assert.deepEqual(calls,[account,"/",account,...Array(36).fill(account)]);
    advance+=121000;
    calls.length=0;
    assert.deepEqual(await go(status),state("guest"));
    assert.deepEqual(calls,[account,"/",account]);
    // 用户完成登录后，无需等到下次允许访问首页。
    auth={};
    calls.length=0;
    assert.deepEqual(await go(status),state("signed_in"));
    assert.deepEqual(calls,[account]);
    break;
  case "recoverErrors":
    for(const [opts,expected] of [
        [{status:403,headers:{"CF-Mitigated":"challenge"}},state("verification_required")],
        [{status:401},{error:"NO_ACCESS"}],[{status:403},{error:"NO_ACCESS"}],
        [{status:429},{error:"DOWNLOAD_LIMIT"}],
        [{status:404},{error:"ACCOUNT_NETWORK"}],[{status:503},{error:"ACCOUNT_NETWORK"}],
        [{url:site+"/other"},{error:"MISMATCH"}]]){
      advance+=301000;
      calls.length=cancelled=0;
      auth={status:401};
      homepage=opts;
      assert.deepEqual(await go(status),expected);
      assert.deepEqual(calls,[account,"/"]);
      assert.equal(cancelled,2);
    }
    advance+=301000;
    calls.length=0;
    broken="/";
    assert.deepEqual(await go(status),{error:"ACCOUNT_NETWORK"});
    assert.deepEqual(calls,[account,"/"]);
    broken=undefined;
    homepage={};
    for(const [opts,expected] of [
        [{status:403,headers:{"CF-Mitigated":"challenge"}},state("verification_required")],
        [{status:403},{error:"NO_ACCESS"}],[{status:429},{error:"DOWNLOAD_LIMIT"}],
        [{status:503},{error:"ACCOUNT_NETWORK"}]]){
      advance+=301000;
      calls.length=cancelled=0;
      auth={status:401};
      afterHome=opts;
      assert.deepEqual(await go(status),expected);
      assert.deepEqual(calls,[account,"/",account]);
      assert.equal(cancelled,3);
    }
    break;
  case "recoverChallenge":
    auth={status:401};
    homepage={status:403,headers:{"CF-Mitigated":"challenge"}};
    assert.deepEqual(await go(status),state("verification_required"));
    assert.deepEqual(await go(status),state("verification_required"));
    assert.deepEqual(calls,[account,"/",account]);
    // 验证结束后仍未登录，下一次轮询应给出正确步骤。
    advance+=15000;
    homepage={};
    calls.length=0;
    assert.deepEqual(await go(status),state("guest"));
    assert.deepEqual(calls,[account,"/",account]);
    break;
  case "badRequest":
    for(const request of [null,{}, {action:"open"}, {...status,link:site},{...file,index:0},
        {...file,game:-1},{...file,file_id:"12/34"},{...file,file_id:1e10},{...file,filename:1},
        {...file,url:site},{...file,link:"https://outside.invalid/"},{...file,filename:"z".repeat(256)}])
      assert.deepEqual(await go(request),{error:"ERROR"});
    assert.equal(calls.length,0);
    break;
  case "metadata":
    for(const change of [{type:"image"},{id:"5"},{filepageid:5},{source:{type:"thing",id:"5"}},
        {source:{type:"user",id:"182874"}}]){
      details={...page,...change};
      assert.deepEqual(await go(file),{error:"MISMATCH"});
    }
    details=page;
    for(const [opts,err] of [[{url:site+"/api/filepage/99"},"MISMATCH"],[{status:404},"NO_FILE"],
        [{status:429},"DOWNLOAD_LIMIT"],[{status:403},"CATALOG_DENIED"],[{type:"text/html"},"UNSUPPORTED"],[{headers:{"Content-Length":"99999999"}},"UNSUPPORTED"]]){
      control=opts;
      assert.deepEqual(await go(file),{error:err});
    }
    assert.ok(!calls.includes(link));
    break;
  case "invalidFiles":
    for(const change of [{type:"image"},{filepageid:5},{filename:"r.ules.pdf"},{id:"0"},
        {id:"1/2"},{id:"200467?a"},{id:[200467]},{id:"1234567890123456"}]){
      list={files:[{...item,...change}]};
      assert.deepEqual(await go(file),{error:"MISMATCH"});
    }
    for(const size of [null,0,"530000",1.2,-1,134217729]){
      list={files:[{...item,size}]};
      assert.deepEqual(await go(file),{error:"UNSUPPORTED"});
    }
    list={files:[{...item,filestate:"pending"}]};
    assert.deepEqual(await go(file),{error:"NO_FILE"});
    simulate="dynamic";result={...rendered,versions:[null,...rendered.versions]};
    assert.deepEqual(await go({...file,index:2}),{error:"NO_FILE"});
    assert.ok(!calls.includes(link));
    break;
  case "authorization":
    for (const err of ["LINK_VERIFY","SIGN_IN","DOWNLOAD_LIMIT"]) {
      result={error:err};
      assert.deepEqual(await go(file),{error:err});
    }
    for (const invalid of [{game:1},{file_id:1},{versions:[{filename:"old.pdf",link:site+link}]}]){
      result={...rendered,...invalid};
      assert.deepEqual(await go(file),{error:"MISMATCH"});
    }
    for (const url of ["https://outside.invalid"+link,site+link+"#other",site+"/geekmail",
        "https://user@boardgamegeek.com"+link,site+link.replace("200467","2004671"),
        site+link.replace("200467","22"),"//elsewhere.invalid/a"]){
      result={...rendered,versions:[{filename:"rules.pdf",link:url}]};
      assert.deepEqual(await go(file),{error:"MISMATCH"});
    }
    assert.equal(chunks.length,0);
    assert.ok(!calls.includes(link));
    assert.equal(created,closed);
    break;
  case "ownership":
    for (const reason of ["noWindow","private"]){
      simulate=reason;
      assert.deepEqual(await go(file),{error:"NO_WINDOW"});
    }
    assert.equal(created,0);
    for (const reason of ["taken","moved","elsewhere","select","closed"]){
      simulate=reason;
      assert.deepEqual(await go(file),{error:reason==="closed"?"TAB_CLOSED":"TAB_TAKEN"});
    }
    assert.equal(closed,0);
    assert.ok(!calls.includes(link));
    simulate="wait";
    assert.deepEqual(await go(file),{error:"TAB_TIMEOUT"});
    assert.equal(closed,1);
    simulate="cannotClose";
    assert.deepEqual(await go(file),{error:"TAB_CLEANUP"});
    simulate="unrelated";
    assert.deepEqual(await go(file),{done:true,bytes:530000});
    assert.equal(closed,2);
    break;
  case "phases":
    for (const [path,error] of [[account,"ACCOUNT_NETWORK"],[info,"CATALOG_NETWORK"],
        [info+"/file","CATALOG_NETWORK"],[link,"TRANSFER_NETWORK"]]){
      broken=path;
      assert.deepEqual(await go(file),{error});
    }
    assert.equal(chunks.length,0);
    break;
  case "transfer":
    list={files:[{...item,id:"887",filename:"different.pdf"},{...item,link:"https://outside.invalid/"}]};
    simulate="dynamic";result={...rendered,versions:[null,...rendered.versions]};
    assert.deepEqual(await go({...file,index:2,filename:"RULES.pdf"}),{done:true,bytes:530000});
    assert.deepEqual(calls,[account,info,info+"/file",link]);
    assert.equal(created,1);assert.equal(closed,1);assert.ok(loadAttempts>1);
    assert.deepEqual(chunks.map(x=>x.offset),[0,196608,393216]);
    assert.ok(Buffer.concat(chunks.map(c=>Buffer.from(c.chunk,"base64"))).equals(Buffer.alloc(530000,97)));
    assert.ok(!JSON.stringify(chunks).includes("secret"));
    break;
  case "destination":
    for(const [opts,err] of [[{url:site+"/login"},"SIGN_IN"],[{url:s3+"8"},"MISMATCH"],
        [{url:"https://outside.invalid/geekdo-files.com/bgg200467"},"MISMATCH"],
        [{url:s3.replace("https://","https://name@")},"MISMATCH"],[{type:"text/html"},"MISMATCH"],
        [{headers:{"Content-Length":"134217729"}},"UNSUPPORTED"],
        [{headers:{"Content-Length":"123"}},"MISMATCH"],[{length:530001},"MISMATCH"],
        [{status:401},"STORAGE_DENIED"],[{status:403},"STORAGE_DENIED"],[{status:404},"NO_FILE"],
        [{url:site+link,status:401},"SIGN_IN"],
        [{url:site+link,status:403},"TRANSFER_DENIED"],
        [{url:site+link,status:403,headers:{"cf-mitigated":"challenge"}},"TRANSFER_VERIFY"],
        [{status:429},"DOWNLOAD_LIMIT"],[{status:502},"TRANSFER_NETWORK"]]){
      download=opts;
      assert.deepEqual(await go(file),{error:err});
    }
    assert.equal(chunks.length,0);
    download={length:529999};
    assert.deepEqual(await go(file),{error:"MISMATCH"});
    break;
  default:assert.fail();
  }
  if(["badRequest","login","recover","recoverErrors","recoverChallenge","invalidFiles","metadata"].includes(process.argv[1])){
    assert.equal(created,0);
    assert.equal(windowQueries,0);
  }
  if(process.argv[1]!=="ownership")assert.equal(created,closed);
  for(const event of Object.values(chrome.tabs)) if(event.size)assert.equal(event.size(),0);
}
run().catch(e=>{console.error(e);process.exitCode=1});
"""


class ExtensionTests(TestCase):
    def test_no_foreground_or_session_export(self):
        manifest = json.loads((_EXTENSION / "manifest.json").read_text())
        self.assertEqual(manifest["permissions"], ["nativeMessaging", "scripting"])
        self.assertNotIn("content_scripts", manifest)
        self.assertNotIn("externally_connectable", manifest)
        self.assertNotIn("action", manifest)
        self.assertEqual(
            set(manifest["host_permissions"]),
            {
                "https://boardgamegeek.com/*",
                "https://s3.amazonaws.com/geekdo-files.com/*",
            },
        )
        self.assertNotIn(
            "api.geekdo.com",
            manifest["content_security_policy"]["extension_pages"],
        )
        self.assertEqual(manifest["background"], {"service_worker": "worker.js"})
        source = (_EXTENSION / "worker.js").read_text()
        self.assertNotRegex(
            source,
            r"\bchrome\.(tabs\.(query|update|highlight|move)|windows\.(create|update)|cookies|debugger|downloads|offscreen)\b",
        )
        self.assertNotRegex(
            source, r"(document\.|window\.|\.focus\(|\.click\(|console\.|importScripts\()"
        )
        self.assertFalse((_ROOT / "bggcli/chrome.swift").exists())

    @skipUnless(shutil.which("node"), "需要 Node.js 才能模拟 Chrome")
    def test_worker_uses_only_its_background_tab(self):
        for case in (
            "login",
            "recover",
            "recoverErrors",
            "recoverChallenge",
            "badRequest",
            "metadata",
            "invalidFiles",
            "authorization",
            "ownership",
            "phases",
            "transfer",
            "destination",
        ):
            with self.subTest(case=case):
                result = subprocess.run(
                    ["node", "-e", _WORKER, case],
                    cwd=_EXTENSION,
                    timeout=10,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
