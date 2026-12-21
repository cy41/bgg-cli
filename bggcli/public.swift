// 只在内存中呈现 BGG 的公开页面。没有 NSWindow、登录资料或前台交互。
import AppKit
import WebKit

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
guard app.activationPolicy() == .prohibited else { exit(1) }
let config = WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
let page = WKWebView(frame: NSRect(x: 0, y: 0, width: 1440, height: 1200), configuration: config)

func valid(_ url: URL) -> Bool {
  url.scheme == "https" && url.host == "boardgamegeek.com" && url.port == nil
    && url.user == nil && url.password == nil
    && (url.path == "/geeksearch.php"
      || url.path.range(
        of:
          #"^/(image|boardgame(?:expansion)?|files/thing|filepage)/[0-9]+(?:/[A-Za-z0-9_%-]+)?(?:/images)?/?$"#,
        options: .regularExpression) != nil)
}

// 拒绝顶层页面跳出 BGG，以及外部应用协议和新窗口。
final class Navigation: NSObject, WKNavigationDelegate {
  func webView(
    _ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
    decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
  ) {
    guard let frame = action.targetFrame, let url = action.request.url else {
      decisionHandler(.cancel)
      return
    }
    if frame.isMainFrame {
      decisionHandler(valid(url) ? .allow : .cancel)
    } else {
      decisionHandler(["https", "about", "data", "blob"].contains(url.scheme ?? "") ? .allow : .cancel)
    }
  }
}
let navigation = Navigation()
page.navigationDelegate = navigation

let extract = #"""
  (target) => {
    const dest = new URL(target)
    const id = dest.pathname.split('/')[2]
    const here = location.pathname.split('/')
    if (location.origin !== dest.origin || here[2] !== id) return null
    const body = document.body?.innerText || ''
    const links = Array.from(document.links).filter(a => a.offsetHeight && a.offsetWidth)
    const local = links.filter(a => a.origin === dest.origin)
    const rows = []
    const row = (role, text, path='') => rows.push({role, text: String(text || '').trim().slice(0,800), path})
    const link = (label,path) => row('Link',label,path)
    const result = {page:location.pathname,rows}
    if (dest.pathname.startsWith('/image/')) {
      if (here[1] !== 'image') return null
      const crumb = local.find(a=>a.innerText.trim()==='Images' && a.pathname.endsWith('/images'))
      const line = body.split('\n').find(s=>s.includes('ID: '+id) && s.includes(' of '))
      if (!crumb || !line || !new RegExp('ID: '+id+'\\b').test(line)) return null
      const game = crumb.pathname.slice(0,-7)
      const parent = local.find(a=>a.pathname===game)
      if (!parent) return null
      link(parent.innerText,game)
      link('Images',crumb.pathname)
      const photo = Array.from(document.images).find(x=>x.src.includes('/pic'+id+'.') && x.alt)
      row('Image',photo?.alt)
      const rights = line.match(/·\s*([^·]+?)\s*·\s*ID:/)?.[1]
      row('StaticText',rights,'rights')
      row('StaticText','ID: '+id)
      const author = local.find(a=>a.innerText.trim().startsWith('@') && /^\/(user|profile)\//.test(a.pathname))
      if (author) link(author.innerText,'author')
      for (const a of local) {
        const label=a.getAttribute('aria-label') || a.querySelector('img')?.alt
        if (label==='Next Image' || label==='Previous Image') link(label,a.pathname)
        if (a.pathname.startsWith('/tag/') || a.pathname.startsWith('/geeksearch.php') && a.innerText.trim().length < 40 && a.closest('[class*=tag]')) link(a.innerText,'tag')
      }
      const original = links.find(a=>a.hostname==='cf.geekdo-images.com' && /^original\s*\(/i.test(a.innerText.trim()) && a.pathname.includes('/pic'+id+'.'))
      if (!original) {
        const menu=Array.from(document.querySelectorAll('button')).find(b=>b.offsetWidth && b.offsetHeight && [b.title,b.getAttribute('aria-label'),b.innerText.trim()].includes('Downloads'))
        if (menu && menu.dataset.bggCli!==id) {
          menu.dataset.bggCli=id
          menu.click()
        }
        return null
      }
      if (!document.body.dataset.bggKey || document.body.dataset.bggKey!==id) {
        document.body.dataset.bggKey=id
        document.body.dataset.bggSeen=String(Date.now())
      }
      if ((!author || !rights) && Date.now()-Number(document.body.dataset.bggSeen)<650) return null
      link(original.innerText,'original')
      result.original=original.href
      return result
    }
    const path=location.pathname.replace(/\/images\/?$/, '')
    const owner=local.find(a=>a.pathname===path && a.innerText.trim())
    if (!owner || !here[1].startsWith('boardgame')) return null
    const photos=local.filter(a=>/^\/image\/[0-9]+(\/|$)/.test(a.pathname))
    if (dest.pathname.endsWith('/images')) {
      if (location.pathname!==dest.pathname || (new URL(location.href).searchParams.get("pageid") || "1") !== (dest.searchParams.get("pageid") || "1")) return null
      const count=body.match(/Showing\s*([\d,]+)\s*[-‐–]\s*([\d,]+)\s*of\s*([\d,]+)/)
      if (!count) return null
      const first = Number(count[1].replace(/,/g,""))
      if (first!==36*(Number(dest.searchParams.get("pageid")||1)-1)+1) return null
      row('Heading','Images')
      for(const text of ['Showing',count[1], '‐',count[2],'of',count[3]]) row('StaticText',text)
      for (const a of photos) {
        const title=a.innerText.trim()
        if (title && a.closest('h1,h2,h3,h4,h5,h6')) link(title,a.pathname)
      }
      if (rows.length===7) {
        for (const a of photos) {
          const img=a.querySelector('img')
          if (img && !a.pathname.endsWith('/'+here[3]) && !img.alt) continue
          if (img && !a.closest('header') && !a.querySelector('[class*=cover]')) link(img.alt,a.pathname)
        }
      }
    } else {
      if (location.pathname.endsWith('/images')) return null
      row('Heading',owner.innerText)
      link(owner.innerText,path)
      for(const a of document.links) {
        if(a.origin===dest.origin && /^\/image\/[0-9]+(\/|$)/.test(a.pathname))
          link(a.querySelector('img')?.alt||a.innerText||a.title,a.pathname)
      }
      if(rows.length===2) return null
      if (!document.body.dataset.bggStart) document.body.dataset.bggStart=String(Date.now())
      if (Date.now()-Number(document.body.dataset.bggStart)<2500) return null
    }
    return result
  }
  """#

func respond(_ object: Any) {
  guard var data = try? JSONSerialization.data(withJSONObject: object) else { exit(1) }
  data.append(10)
  FileHandle.standardOutput.write(data)
  DispatchQueue.main.async { readTarget() }
}

struct Job: Decodable {
  var url: URL
  var action: String
}

func parser(_ action: String) -> String? {
  let module: String
  switch action {
  case "images", "picture", "gallery": return extract
  case "components", "game", "search": module = "catalog.js"
  case "files", "file": module = "files.js"
  default: return nil
  }
  guard let path = CommandLine.arguments.dropFirst().first else { return nil }
  return try? String(
    contentsOf: URL(fileURLWithPath: path).appendingPathComponent(module), encoding: .utf8)
}

func collect(_ job: Job, _ script: String, _ start: Date) {
  let url = job.url
  if Date().timeIntervalSince(start) > 32 {
    respond(["error": "网页未能提供可核验的公开内容，已停止。"])
    return
  }
  page.callAsyncJavaScript(
    "return (" + script + ")(target,action)",
    arguments: ["target": url.absoluteString, "action": job.action],
    in: nil, in: .defaultClient
  ) { result in
    if case .success(let value) = result, let data = value as? [String: Any] {
      respond(data)
    } else {
      DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) { collect(job, script, start) }
    }
  }
}

func readTarget() {
  guard let line = readLine(), let job = try? JSONDecoder().decode(Job.self, from: Data(line.utf8)),
    valid(job.url), let script = parser(job.action)
  else { exit(0) }
  let url = job.url
  let start = Date()
  func watch() {
    DispatchQueue.main.asyncAfter(deadline: .now() + 0.55) { collect(job, script, start) }
  }
  if url.path.hasPrefix("/image/"), let current = page.url, valid(current),
    current.path.hasPrefix("/image/")
  {
    // 沿页面提供的相邻图片入口浏览，不调用站点内部接口。
    page.callAsyncJavaScript(
      """
      const a=Array.from(document.links).find(a=>a.href===target && a.offsetWidth && a.offsetHeight && !a.target)
      if (!a) return false
      a.click()
      return true
      """, arguments: ["target": url.absoluteString], in: nil, in: .defaultClient
    ) { result in
      if case .success(let clicked) = result, clicked as? Bool == true {
        watch()
        return
      }
      page.load(URLRequest(url: url))
      watch()
    }
  } else {
    page.load(URLRequest(url: url))
    watch()
  }
}
DispatchQueue.main.async { readTarget() }
app.run()
