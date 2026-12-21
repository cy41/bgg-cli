// 仅处理本机 bgg 发来的状态和附件请求。请求地址全部在扩展内生成。
const SITE = "https://boardgamegeek.com";
const MAX = 128 * 1024 * 1024;
const HOST = "com.bggcli.bridge";
let active;

function validRequest(value) {
  const number = n => Number.isSafeInteger(n) && n > 0 && n < 1e10;
  if (value?.action === "status") return Object.keys(value).length === 1;
  return value?.action === "get" && Object.keys(value).length === 5 &&
    number(value.file_id) && number(value.index) && number(value.game) &&
    typeof value.filename === "string" && value.filename.length > 0 && value.filename.length <= 255;
}

// 只在站点明确发出验证挑战时提示验证。普通拒绝访问、限流和存储服务错误单独处理。
function failure(response, stage) {
  if (response.headers.get("CF-Mitigated") === "challenge") {
    if (stage === "TRANSFER") return stage + "_VERIFY";
    return "VERIFY";
  }
  if (response.status === 429) return "DOWNLOAD_LIMIT";
  if (response.status === 401) return "SIGN_IN";
  if (response.status === 403) {
    if (stage === "ACCOUNT") return "NO_ACCESS";
    return stage + "_DENIED";
  }
  if (response.status === 404) return "NO_FILE";
  return response.status === 200 ? null : "NETWORK";
}

async function readBGG(path) {
  const account = path === "/api/accounts/current";
  const url = SITE + path;
  const response = await fetch(url, {
    credentials: "include", cache: "no-store", redirect: "error",
    headers: {Accept: "application/json"}, signal: AbortSignal.timeout(10000)
  });
  if (response.url !== url) return {error:"MISMATCH"};
  const json = /^application\/json(?:;|$)/i.test(response.headers.get("Content-Type") || "");
  const stage = account ? "ACCOUNT" : "CATALOG";
  const error = failure(response, stage);
  if (account) {
    // 登录检查只看站点的状态码和类型，不读取、存储或转发账号资料。
    await response.body?.cancel();
    if (error === "SIGN_IN" || (error === "NO_FILE" && json)) return {session:"guest"};
    if (error === "VERIFY") return {session:"verification_required"};
    if (error) return {error};
    if (!json || response.headers.get("Content-Length") === "0" || !response.body)
      return {error:"ACCOUNT_NETWORK"};
    return {session:"signed_in"};
  }
  if (error) return {error};
  if (!json) return {error:"UNSUPPORTED"};
  const cap = 4 * 1024 * 1024;
  if (Number(response.headers.get("Content-Length")) > cap) return {error:"UNSUPPORTED"};
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let total = 0, text = "";
  try {
    while (true) {
      const {value, done} = await reader.read();
      if (done) break;
      total += value.length;
      if (total > cap) return {error:"UNSUPPORTED"};
      text += decoder.decode(value, {stream:true});
    }
    return {data:JSON.parse(text + decoder.decode())};
  } finally {
    await reader.cancel().catch(() => {});
  }
}

const clean = s => s.normalize("NFC").trim().replace(/\s+/g, " ").toLowerCase();

function sameId(value, id) {
  return value === id || value === String(id);
}

async function attachment({file_id, game, filename, index}) {
  const path = "/api/filepage/" + file_id;
  const page = await readBGG(path);
  if (page.error) return page;
  const info = page.data;
  if (info?.type !== "filepage" || !sameId(info.id,file_id) || !sameId(info.filepageid,file_id) ||
      info.source?.type !== "thing" || !sameId(info.source.id,game)) return {error:"MISMATCH"};
  const list = await readBGG(path + "/file");
  if (list.error) return list;
  const files = list.data?.files;
  if (!Array.isArray(files)) return {error:"UNSUPPORTED"};
  const item = files[index - 1];
  if (!item) return {error:"NO_FILE"};
  if (item.type !== "file" || !sameId(item.filepageid,file_id) ||
      !["number","string"].includes(typeof item.id) || !/^[1-9]\d{0,14}$/.test(String(item.id)) ||
      typeof item.filename !== "string" || clean(item.filename) !== clean(filename)) return {error:"MISMATCH"};
  if (item.filestate !== "approved") return {error:"NO_FILE"};
  if (!Number.isSafeInteger(item.size) || item.size <= 0 || item.size > MAX) return {error:"UNSUPPORTED"};
  return {id:String(item.id), size:item.size};
}

// 页面与公开清单双重核对。临时地址只在扩展内存中用于本次传输。
function pageLink(page, message, id) {
  if (!page) return null;
  if (page.error) {
    const known = ["LINK_VERIFY", "SIGN_IN", "DOWNLOAD_LIMIT", "TAB_TAKEN", "MISMATCH"];
    return {error:known.includes(page.error) ? page.error : "MISMATCH"};
  }
  if (page.file_id !== message.file_id || page.game !== message.game ||
      !Array.isArray(page.versions)) return {error:"MISMATCH"};
  const entry = page.versions[message.index - 1];
  if (!entry) return null;
  if (typeof entry.filename !== "string" || clean(entry.filename) !== clean(message.filename) ||
      typeof entry.link !== "string" || entry.link.length > 4096) return {error:"MISMATCH"};
  let url;
  try { url = new URL(entry.link); } catch { return {error:"MISMATCH"}; }
  const match = url.pathname.match(/^\/file\/download_redirect\/([1-9]\d{0,14})(?:[a-zA-Z._-][a-zA-Z0-9._-]*|\/[^?#]*)?$/);
  if (url.origin !== SITE || url.username || url.password || url.hash || match?.[1] !== id)
    return {error:"MISMATCH"};
  return {href:url.href};
}

// 只追踪 create 返回的 ID。用户切入后，即使又切走，也绝不再关闭这页。
function watchTab(tabId, windowId, fileId) {
  let stopped = null;
  const stop = error => { stopped ??= error; };
  const activated = info => { if (info.tabId === tabId) stop("TAB_TAKEN"); };
  const detached = id => { if (id === tabId) stop("TAB_TAKEN"); };
  const removed = id => { if (id === tabId) stop("TAB_CLOSED"); };
  const events = [
    [chrome.tabs.onActivated, activated],
    [chrome.tabs.onDetached, detached],
    [chrome.tabs.onRemoved, removed]
  ];
  for (const [event, listener] of events) event.addListener(listener);
  function inspect(tab) {
    if (tab.id !== tabId || tab.windowId !== windowId || tab.incognito || tab.active ||
        tab.pinned || tab.highlighted) return "TAB_TAKEN";
    const address = tab.pendingUrl || tab.url;
    if (!address || address === "about:blank") return tab.status === "loading" ? "WAIT" : "TAB_TAKEN";
    let url;
    try { url = new URL(address); } catch { return "TAB_TAKEN"; }
    if (url.origin !== SITE || url.username || url.password) return "TAB_TAKEN";
    if (/^\/login(?:\/|$)/.test(url.pathname)) return "SIGN_IN";
    const page = url.pathname.match(/^\/filepage\/([1-9]\d{0,9})(?:\/[A-Za-z0-9_%-]+)?\/?$/);
    if (Number(page?.[1]) !== fileId) return "TAB_TAKEN";
    return tab.pendingUrl ? "WAIT" : "READY";
  }
  async function state() {
    if (stopped) return stopped;
    let tab;
    try { tab = await chrome.tabs.get(tabId); } catch { return "TAB_CLOSED"; }
    const result = inspect(tab);
    if (result === "TAB_TAKEN") stop(result);
    return stopped || result;
  }
  async function close() {
    try {
      const current = await state();
      if (stopped || current === "TAB_CLOSED") return stopped || current;
      // 没有窗口操作，也不查询或恢复用户之前选中的标签。
      await chrome.tabs.remove(tabId);
      return null;
    } catch {
      return "TAB_CLEANUP";
    } finally {
      for (const [event, listener] of events) event.removeListener(listener);
    }
  }
  return {state, close, stop};
}

async function waitForLink(tabId, owner, message, id, signal) {
  // 页面在标题之后才渲染链接。由后台进程计时，避免依赖非活动页面的计时器。
  const end = Date.now() + 32000;
  let previous = null;
  for (let i = 0; i < 64 && Date.now() < end; i++) {
    if (signal?.aborted) return {error:"NETWORK"};
    const state = await owner.state();
    if (state !== "WAIT" && state !== "READY") return {error:state};
    if (state === "READY") {
      let frame, timer;
      try {
        // 即使渲染进程挂起也能到达清理逻辑，不在同一页堆积脚本。
        const frames = await Promise.race([
          chrome.scripting.executeScript({
            target:{tabId}, files:["filepage.js"], world:"ISOLATED", injectImmediately:true
          }),
          new Promise(resolve => { timer = setTimeout(() => resolve(null), end - Date.now()); })
        ]);
        if (!frames) return {error:"TAB_TIMEOUT"};
        [frame] = frames;
      } catch {
        // 主文档加载、站内跳转或用户关页时脚本可能暂时无法运行。
      } finally {
        clearTimeout(timer);
      }
      const result = pageLink(frame?.frameId === 0 ? frame.result : null, message, id);
      if (result?.error === "TAB_TAKEN") {
        owner.stop("TAB_TAKEN");
        return result;
      }
      if (result && previous && result.href === previous.href && result.error === previous.error) {
        const latest = await owner.state();
        if (latest === "READY") return result;
        if (latest !== "WAIT") return {error:latest};
      }
      previous = result;
    }
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  return {error:"TAB_TIMEOUT"};
}

async function download(message, item, post, signal) {
  let tab, win;
  try {
    win = await chrome.windows.getLastFocused({windowTypes:["normal"]});
    if (win?.type !== "normal" || win.incognito || !Number.isInteger(win.id) || win.id < 0)
      return {error:"NO_WINDOW"};
    if (signal?.aborted) return {error:"NETWORK"};
    tab = await chrome.tabs.create({
      windowId:win.id, active:false, url:SITE + "/filepage/" + message.file_id
    });
  } catch {
    return {error:"NO_WINDOW"};
  }
  if (!Number.isInteger(tab?.id) || tab.id < 0) return {error:"NO_WINDOW"};
  const owner = watchTab(tab.id, win.id, message.file_id);
  if (tab.active || tab.incognito || tab.windowId !== win.id) owner.stop("TAB_TAKEN");
  let result, cleanup;
  try {
    const link = await phase("LINK_NETWORK", () => waitForLink(tab.id, owner, message, item.id, signal));
    if (link.error) result = link;
    else if (signal?.aborted) result = {error:"NETWORK"};
    else result = await phase("TRANSFER_NETWORK", () => transfer(item, link.href, post, signal));
  } finally {
    cleanup = await owner.close();
  }
  // 只有 Chrome 确认关闭后才能向本机报告完成。
  return cleanup ? {error:cleanup} : result;
}

// 仅向本机返回错误发生的环节，异常正文可能包含临时下载链接。
async function phase(code, operation) {
  try {
    const result = await operation();
    return result.error === "NETWORK" ? {error:code} : result;
  } catch {
    return {error:code};
  }
}

function base64(bytes) {
  let text = "";
  for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return btoa(text);
}

async function transfer({id, size}, href, post, signal) {
  const timeout = AbortSignal.timeout(42000);
  const response = await fetch(href, {
    credentials: "include", cache: "no-store",
    signal:signal ? AbortSignal.any([signal, timeout]) : timeout
  });
  const final = new URL(response.url);
  if (final.origin === SITE && /^\/login(?:\/|$)/.test(final.pathname)) return {error:"SIGN_IN"};
  const error = failure(response, final.origin === SITE ? "TRANSFER" : "STORAGE");
  if (error) return {error};
  if (final.origin !== "https://s3.amazonaws.com" || final.pathname !== "/geekdo-files.com/bgg" + id ||
      final.username || final.password || /html/i.test(response.headers.get("Content-Type") || ""))
    return {error:"MISMATCH"};
  const expected = Number(response.headers.get("Content-Length"));
  if (expected > MAX) return {error:"UNSUPPORTED"};
  if (expected && !response.headers.get("Content-Encoding") && expected !== size) return {error:"MISMATCH"};
  if (!response.body) return {error:"NETWORK"};
  let offset = 0;
  const reader = response.body.getReader();
  try {
    while (true) {
      const {value, done} = await reader.read();
      if (done) break;
      if (offset + value.length > size) return {error:"MISMATCH"};
      for (let i = 0; i < value.length; i += 192 * 1024) {
        const part = value.subarray(i, i + 192 * 1024);
        post({chunk:base64(part), offset});
        offset += part.length;
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
  return offset === size ? {done:true, bytes:offset} : {error:"MISMATCH"};
}

async function handle(message, post, signal) {
  if (!validRequest(message)) return {error:"ERROR"};
  const account = await phase("ACCOUNT_NETWORK", () => readBGG("/api/accounts/current"));
  if (account.error) return account;
  if (message.action === "status") return {
    session:account.session, mode:"background", extension_version:chrome.runtime.getManifest().version
  };
  if (account.session !== "signed_in") return {error:account.session === "guest" ? "SIGN_IN" : "VERIFY"};
  const item = await phase("CATALOG_NETWORK", () => attachment(message));
  if (item.error) return item;
  return download(message, item, post, signal);
}

function connect() {
  if (active) return;
  const port = chrome.runtime.connectNative(HOST);
  active = port;
  const lifetime = new AbortController();
  port.onDisconnect.addListener(() => {
    void chrome.runtime.lastError;
    lifetime.abort();
    if (active === port) active = null;
    setTimeout(connect, 5000);
  });
  port.onMessage.addListener(message => {
    const post = data => { if (active === port) port.postMessage(data); };
    handle(message,post,lifetime.signal).then(post, () => post({error:"NETWORK"}));
  });
}
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
connect();
