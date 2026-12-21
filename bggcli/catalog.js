(target, action) => {
  let destination;
  try {
    destination = new URL(target);
  } catch {
    return null;
  }
  if (destination.origin !== 'https://boardgamegeek.com' || location.origin !== destination.origin) return null;

  const rows = [];
  const row = (role, text, path = '') => rows.push({ role, text: text.slice(0, 800), path });
  const result = () => ({ page: location.pathname, rows, state: 'public' });
  const clean = value => value.replace(/\s+/g, ' ').trim();
  const text = node => clean(node?.innerText || '');
  const find = (scope, selector) => [...scope.querySelectorAll(selector)].filter(node => {
    if (!node.getClientRects().length) return false;
    const style = getComputedStyle(node);
    return style.visibility !== 'hidden' && style.visibility !== 'collapse' && style.opacity !== '0';
  });
  const path = link => link.origin === location.origin ? link.pathname.replace(/\/$/, '') : '';
  const gamePath = /^\/boardgame(?:expansion)?\/(\d+)(?:\/[^/]+)?$/;
  const yearAfter = (container, title) => {
    const value = text(container);
    if (!value.startsWith(title)) return '';
    return value.slice(title.length).match(/^\s*(\(-?\d{1,4}\))/)?.[1] || '';
  };

  if (action === 'search') {
    const current = new URL(location.href);
    if (destination.pathname !== '/geeksearch.php' || current.pathname !== destination.pathname ||
        !destination.searchParams.get('q') ||
        ['action', 'objecttype', 'q'].some(key => current.searchParams.get(key) !== destination.searchParams.get(key))) {
      return null;
    }
    const table = find(document, 'table').find(node =>
      node.id === 'collectionitems' || find(node, 'th, td').some(cell => text(cell) === 'Thumbnail image')
    );
    if (!table) {
      const empty = find(document, 'main, #maincontent, #mainbody, [role=main]').some(node =>
        /^no (?:board games|games|results|matches)(?: (?:were )?found)?[.!]?$/im.test(node.innerText)
      );
      return empty ? result() : null;
    }
    // pages.search 用这个表头标记区分结果表和网站推荐链接。
    row('Heading', 'Thumbnail image');
    for (const entry of find(table, 'tr')) {
      const titleCell = entry.querySelector('.collection_objectname') || entry;
      const title = find(titleCell, 'a[href]').find(node => gamePath.test(path(node)) && text(node));
      if (!title) continue;
      const label = text(title);
      const year = yearAfter(title.parentElement, label) || yearAfter(titleCell, label);
      row('Link', label, path(title));
      if (year) row('StaticText', year);
    }
    if (rows.length > 1) return result();
    return /\bno (?:board games|games|results|matches)(?: (?:were )?found)?\b/i.test(text(table)) ? result() : null;
  }

  if (action !== 'game' && action !== 'components') return null;
  const requested = destination.pathname.replace(/\/$/, '').match(gamePath);
  const current = location.pathname.replace(/\/$/, '').match(gamePath);
  if (!requested || requested[1] !== current?.[1]) return null;
  const titles = find(document, '.game-header-title-info h1, h1');
  let heading;
  let title;
  for (const candidate of titles) {
    title = find(candidate, 'a[href]').find(node => path(node).match(gamePath)?.[1] === current[1] && text(node));
    if (title) {
      heading = candidate;
      break;
    }
  }
  if (!title) return null;
  const label = text(title);
  const year = yearAfter(heading, label);
  row('Heading', year ? label + ' ' + year : label);
  row('Link', label, path(title));

  if (action === 'components') {
    const wiki = find(document, 'wiki-module .wiki_angular, .wiki_angular')[0];
    if (!wiki || !text(wiki)) {
      const module = find(document, 'wiki-module')[0];
      if (module && /\b(?:no wiki|add (?:a |the )?wiki|not yet (?:created|written))\b/i.test(text(module))) {
        return result();
      }
      return null;
    }
    const headings = new Set(find(wiki, 'h1, h2, h3, h4, h5, h6').map(text));
    const section = /^(?:detailed )?(?:components|game materials|contents|what.s in the box)\s*:?$/i;
    for (const line of wiki.innerText.split('\n').map(clean)) {
      if (line) row(headings.has(line) || section.test(line) ? 'Heading' : 'StaticText', line);
    }
    return result();
  }

  const stats = find(document, '.game-header-body .gameplay-item, .gameplay-item');
  const features = find(document, 'overview-module .feature, .game-header-body .credits, .game-header .credits');
  if (!stats.length || !features.length) return null;
  for (const [label, unit, pattern] of [
    ['Number of Players', 'Players', /\b(\d+(?:\s*[-–—−]\s*\d+)?(?:\+)?)\s*players?\b/i],
    ['Play Time', 'Min', /\b(\d+(?:\s*[-–—−]\s*\d+)?(?:\+)?)\s*min(?:utes?)?\b/i],
  ]) {
    const stat = stats.find(node => find(node, 'h2, h3, h4').some(node => text(node) === label));
    const value = text(stat).match(pattern)?.[1];
    if (!value) continue;
    row('Heading', label);
    row('StaticText', value.replace(/\s+/g, ''));
    row('StaticText', unit);
  }
  const featurePath = /^\/boardgame(?:mechanic|category|designer|publisher)\/\d+(?:\/[^/]+)?$/;
  for (const section of features) {
    for (const link of find(section, 'a[href]')) {
      const label = text(link);
      if (label && featurePath.test(path(link))) row('Link', label, path(link));
    }
  }
  return result();
}
