// 只读取当前页面的可见数据。下载链接只保留附件编号。
(target, action) => {
  const site = 'https://boardgamegeek.com'
  const filesPath = /^\/files\/thing\/([1-9]\d{0,9})\/?$/
  const detailPath = /^\/filepage\/([1-9]\d{0,9})(?:\/[A-Za-z0-9_%-]+)?\/?$/
  const gamePath = /^\/boardgame(?:expansion)?\/[1-9]\d{0,9}(?:\/[A-Za-z0-9_%-]+)?$/
  let requested
  try { requested = new URL(target) } catch { return null }
  if (requested.origin !== site || requested.username || requested.password || location.origin !== site) return null

  const visible = element => !!(element?.getClientRects().length && getComputedStyle(element).visibility === 'visible')
  const all = (selector, root = document) => Array.from(root.querySelectorAll(selector)).filter(visible)
  const one = (selector, root) => all(selector, root)[0]
  const clean = value => (value || '').trim().replace(/\s+/g, ' ')
  const text = element => clean(element?.innerText)
  const local = anchor => anchor?.origin === site && !anchor.username && !anchor.password
  const rows = []
  const add = (role, label, path = '', extra = {}) => rows.push({role, text:label, path, ...extra})
  const link = (label, path, extra) => add('Link', label, path, extra)
  const plain = label => add('StaticText', label)
  const result = {
    page: location.pathname,
    state: all('a[href]').some(a => local(a) && /^\/geekmail\/?$/.test(a.pathname)) ? 'signed_in' : 'guest',
    rows,
  }

  if (action === 'files') {
    const id = filesPath.exec(requested.pathname)?.[1]
    const page = requested.searchParams.get('page') || '1'
    const current = new URL(location.href)
    if (!id || filesPath.exec(current.pathname)?.[1] !== id ||
        !/^[1-9]\d{0,8}$/.test(page) || (current.searchParams.get('page') || '1') !== page) return null

    const markers = all('.pagination-nav__form').map(x => text(x).match(/Results\s*[-–]\s*Page\s+(\d+)/i)?.[1])
    if (markers.some(n => n !== page) || (page !== '1' && !markers.length)) return null
    const seen = new Set()
    for (const card of all('.filepage-section')) {
      const title = all('h2 a[href]', card).find(a => local(a) && detailPath.test(a.pathname) && text(a))
      if (!title) continue
      const number = detailPath.exec(title.pathname)[1]
      if (seen.has(number)) continue
      const date = text(one('.filepage-postdate', card))
      if (!date) return null
      seen.add(number)
      link(text(title), title.pathname.replace(/\/$/, ''))
      plain('·')
      plain(text(one('.filepage-language', card)))
      plain('·')
      plain(date)
    }
    if (!seen.size) {
      const main = one('.global-body-content-primary')
      const empty = main?.innerText.split('\n').some(line => /^No (?:files|results)(?: found| available)?\.?$/i.test(clean(line)))
      if (!empty) return null
    }
    const next = all('.pagination-nav a[href]').find(a => local(a) &&
      filesPath.exec(a.pathname)?.[1] === id && a.getAttribute('aria-label') === 'Next' &&
      a.getAttribute('aria-disabled') !== 'true' && new URL(a.href).searchParams.get('page') === String(Number(page) + 1))
    if (next) link('Next', next.pathname + '?page=' + (Number(page) + 1))
    return result
  }

  if (action !== 'file' && action !== 'get') return null
  const id = detailPath.exec(requested.pathname)?.[1]
  if (!id || detailPath.exec(location.pathname)?.[1] !== id) return null
  const crumb = one('nav[aria-label="Breadcrumbs"]')
  const scope = one('.global-body-content-primary')
  if (!scope || !crumb) return null
  const links = all('a[href]', crumb).filter(local)
  const files = links.find(a => text(a) === 'Files' && a.pathname.endsWith('/files'))
  const game = files && links.find(a => a.pathname === files.pathname.slice(0, -6) && gamePath.test(a.pathname) && text(a))
  const title = text(one('h1.caption-title', scope))
  if (!game || !title) return null
  link(text(game), game.pathname)
  link('Files', files.pathname)
  add('Heading', title)

  const language = all('p, div, span, dt, dd', scope).map(e =>
    e.innerText.trim().match(/^Language\s*:\s*([^\n]+)$/i)?.[1]
  ).find(value => value)
  if (language) {
    plain('Language:')
    plain(clean(language))
  }

  let versions = 0
  for (const card of all('.timeline-item', scope)) {
    const file = one('gg-file', card)
    if (!file) continue
    const heading = one('h2.timeline-title', file)
    const date = text(one('time', card))
    const title = text(heading)
    if (!title || !date) return null
    const badges = all('span', heading).map(text)
    const format = badges.reverse().find(x => /^[A-Z0-9]{2,6}$/.test(x) && title.endsWith(x))
    const stem = format ? title.slice(0, -format.length).trim() : title
    const name = format && !stem.toLowerCase().endsWith('.' + format.toLowerCase())
      ? stem + '.' + format.toLowerCase() : stem
    const details = file.innerText.split('\n').map(clean).find(line => /\bDownloads?\b/i.test(line) && line !== title) || ''
    const attachment = all('a[href]', heading).filter(local).map(a =>
      /^\/file\/download_redirect\/([1-9]\d{0,14})(?:[^\d]|$)/.exec(a.pathname)?.[1]
    ).find(value => value)
    if (!stem || (!attachment && !details)) return null
    versions++
    plain(date)
    add('Heading', name)
    if (attachment) {
      result.state = 'signed_in'
      link(name, 'attachment', {fileID:attachment})
    }
    plain(details)
  }
  return versions ? result : null
}
