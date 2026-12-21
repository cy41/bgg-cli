// 只读临时文件页的主文档。每次调用独立取样，不保留链接或页面引用。
(() => {
  const origin = "https://boardgamegeek.com";
  const page = /^\/filepage\/([1-9]\d{0,9})(?:\/[A-Za-z0-9_%-]+)?\/?$/.exec(location.pathname);
  if (window !== window.top || location.origin !== origin || !page) return {error:"MISMATCH"};
  if (!document.hidden || document.hasFocus()) return {error:"TAB_TAKEN"};
  if (/^Just a moment(?:\.|…|$)/i.test(document.title) ||
      document.querySelector("#challenge-form, #challenge-running")) return {error:"LINK_VERIFY"};

  const visible = el => {
    if (el.closest("[hidden], [aria-hidden=true]") || !el.getClientRects().length) return false;
    for (let node = el; node; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (style.display === "none" || ["hidden", "collapse"].includes(style.visibility) ||
          style.opacity === "0") return false;
    }
    return true;
  };
  const all = (parent, selector) => Array.from(parent.querySelectorAll(selector)).filter(visible);
  const text = el => el.innerText.replace(/\s+/g, " ").trim();
  const url = a => {
    try {
      const u = new URL(a.getAttribute("href"), origin);
      if (u.origin === origin && !u.username && !u.password) return u;
    } catch {}
    return null;
  };
  const main = document.querySelector(".global-body-content-primary");
  if (!main) return null;
  const limit = /(?:reached|exceeded|hit) (?:[^.]{0,64})?download (?:limit|quota)|download (?:limit|quota) (?:reached|exceeded)/i;
  if (all(main, 'gg-file, [role="alert"], .alert').some(el => limit.test(text(el))))
    return {error:"DOWNLOAD_LIMIT"};
  const titles = all(main, ".timeline-item gg-file h2.timeline-title");
  if (!titles.length) return null;
  const crumb = all(document, 'nav[aria-label="Breadcrumbs"] a[href]').find(a =>
    text(a) === "Files" &&
    /^\/boardgame(?:expansion)?\/[1-9]\d{0,9}(?:\/[^/]+)?\/files\/?$/.test(url(a)?.pathname));
  if (!crumb) return null;
  const versions = titles.map(h => {
    const links = all(h, "a[href]").map(url).filter(u =>
      u && !u.hash && u.href.length <= 4096 &&
      /^\/file\/download_redirect\/[1-9]\d{0,14}(?:[a-zA-Z._-][a-zA-Z0-9._-]*|\/[^?#]*)?$/.test(u.pathname));
    if (links.length !== 1) return null;
    const name = text(h);
    const format = all(h, "span").map(text).reverse().find(s => /^[A-Z0-9]{2,6}$/.test(s) && name.endsWith(s));
    const stem = format ? name.slice(0, -format.length).trim() : name;
    if (!stem || /^\.+$/.test(stem)) return null;
    const filename = format && !stem.toLowerCase().endsWith("." + format.toLowerCase())
      ? stem + "." + format.toLowerCase() : stem;
    return {filename, link:links[0].href};
  });
  if (!versions.some(Boolean) && all(document, "header a, nav a, header button, nav button")
      .some(a => /^(sign in|log in)$/i.test(text(a)))) return {error:"SIGN_IN"};
  return {file_id:Number(page[1]), game:Number(url(crumb).pathname.split("/")[2]), versions};
})()
