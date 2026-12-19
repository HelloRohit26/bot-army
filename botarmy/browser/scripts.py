"""JavaScript that runs inside the page: snapshot for the brain, element info for test
generation, accessibility audit and performance metrics."""

# Numbers every visible interactive element (data-botarmy-id) and returns page text.
SNAPSHOT_JS = r"""
() => {
  document.querySelectorAll('[data-botarmy-id]').forEach(e => e.removeAttribute('data-botarmy-id'));
  const sel = 'a[href], button, input, select, textarea, summary, [role=button], [role=link], [role=tab], [role=menuitem], [role=checkbox], [contenteditable=true], [onclick]';
  const out = [];
  let i = 0;
  const name = (el) => {
    let label = '';
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) label = l.innerText; }
    if (!label && el.closest('label')) label = el.closest('label').innerText;
    return (el.getAttribute('aria-label') || label || el.innerText || el.value || el.getAttribute('placeholder') ||
            el.getAttribute('title') || el.getAttribute('alt') || el.getAttribute('name') || '').trim().replace(/\s+/g, ' ').slice(0, 80);
  };
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    const st = window.getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || st.visibility === 'hidden' || st.display === 'none' || el.type === 'hidden') continue;
    i += 1;
    el.setAttribute('data-botarmy-id', String(i));
    const tag = el.tagName.toLowerCase();
    const item = {id: i, tag, type: (el.getAttribute('type') || '').toLowerCase(), label: name(el),
                  href: el.getAttribute('href') || '', disabled: !!el.disabled,
                  offscreen: r.bottom < 0 || r.top > window.innerHeight};
    if (tag === 'select') item.options = Array.from(el.options).slice(0, 12).map(o => o.text.trim());
    if (tag === 'input' || tag === 'textarea') {
      if (['checkbox', 'radio'].includes(item.type)) item.state = el.checked ? 'checked' : 'unchecked';
      else item.state = el.value ? 'filled' : 'empty';
    }
    out.push(item);
    if (i >= 200) break;
  }
  const doc = document.documentElement;
  const maxScroll = Math.max(1, doc.scrollHeight - window.innerHeight);
  const scrollPct = Math.round(100 * Math.min(1, window.scrollY / maxScroll));
  const text = (document.body ? document.body.innerText : '').replace(/\n{3,}/g, '\n\n').slice(0, 7000);
  return {elements: out, text, scrollPct, scrollable: doc.scrollHeight > window.innerHeight + 5};
}
"""

# Stable-selector hints for one element (used to generate Playwright tests).
ELEMENT_INFO_JS = r"""
(el) => {
  const tag = el.tagName.toLowerCase();
  let role = el.getAttribute('role') || '';
  if (!role && tag === 'a' && el.hasAttribute('href')) role = 'link';
  if (!role && (tag === 'button' || (tag === 'input' && ['submit', 'button', 'reset'].includes(el.type)))) role = 'button';
  let label = '';
  if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) label = l.innerText.trim(); }
  return {tag, role, id: el.id || '', name: el.getAttribute('name') || '', testid: el.getAttribute('data-testid') || '',
          text: (el.innerText || el.value || '').trim().replace(/\s+/g, ' ').slice(0, 60),
          aria: el.getAttribute('aria-label') || '', placeholder: el.getAttribute('placeholder') || '', label};
}
"""

# Collects Core Web Vitals as the page loads (installed with add_init_script).
VITALS_INIT_JS = r"""
(() => {
  window.__botarmy = { lcp: null, cls: 0 };
  try {
    new PerformanceObserver(l => { for (const e of l.getEntries()) window.__botarmy.lcp = e.startTime; })
      .observe({type: 'largest-contentful-paint', buffered: true});
    new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__botarmy.cls += e.value; })
      .observe({type: 'layout-shift', buffered: true});
  } catch (e) {}
})();
"""

PERF_JS = r"""
() => {
  const nav = performance.getEntriesByType('navigation')[0];
  const res = performance.getEntriesByType('resource');
  const transfer = res.reduce((s, r) => s + (r.transferSize || 0), nav ? (nav.transferSize || 0) : 0);
  const v = window.__botarmy || {};
  return {
    ttfb_ms: nav ? Math.round(nav.responseStart) : null,
    dom_content_loaded_ms: nav ? Math.round(nav.domContentLoadedEventEnd) : null,
    load_ms: nav && nav.loadEventEnd ? Math.round(nav.loadEventEnd) : null,
    lcp_ms: v.lcp != null ? Math.round(v.lcp) : null,
    cls: Math.round((v.cls || 0) * 1000) / 1000,
    transfer_kb: Math.round(transfer / 1024),
    resources: res.length,
    dom_nodes: document.getElementsByTagName('*').length,
    overflow_x: document.documentElement.scrollWidth > document.documentElement.clientWidth + 2,
    viewport_meta: !!document.querySelector('meta[name=viewport]'),
  };
}
"""

# Lightweight accessibility audit (WCAG-inspired). Returns [{rule, severity, count, examples}].
A11Y_JS = r"""
(isMobile) => {
  const findings = {};
  const add = (rule, severity, help, example) => {
    if (!findings[rule]) findings[rule] = {rule, severity, help, count: 0, examples: []};
    findings[rule].count += 1;
    if (findings[rule].examples.length < 3 && example) findings[rule].examples.push(String(example).slice(0, 120));
  };
  const visible = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const accName = (el) => {
    let n = el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.getAttribute('title') || '';
    if (!n && el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) n = l.innerText; }
    if (!n && el.closest('label')) n = el.closest('label').innerText;
    if (!n) n = el.innerText || el.value || el.getAttribute('alt') || '';
    return n.trim();
  };
  if (!document.documentElement.getAttribute('lang')) add('html-lang', 'medium', 'Page has no lang attribute', '<html>');
  if (!document.title.trim()) add('document-title', 'medium', 'Page has no title', '');
  document.querySelectorAll('img').forEach(img => { if (visible(img) && !img.hasAttribute('alt')) add('image-alt', 'high', 'Image without alt text', img.src); });
  document.querySelectorAll('input, select, textarea').forEach(el => {
    if (['hidden', 'submit', 'button', 'reset'].includes(el.type) || !visible(el)) return;
    let labelled = el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.closest('label') ||
                   (el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`));
    if (!labelled) add('form-label', 'high', 'Form field without a label (placeholder is not a label)', el.outerHTML);
  });
  document.querySelectorAll('button, a[href], [role=button]').forEach(el => {
    if (!visible(el)) return;
    const n = accName(el);
    if (!n || /^[^\wऀ-ॿ]{1,2}$/.test(n)) add('control-name', 'high', 'Button or link without an accessible name (icon only?)', el.outerHTML);
    if (isMobile) { const r = el.getBoundingClientRect(); if (r.width < 24 || r.height < 24) add('tap-target', 'medium', 'Tap target smaller than 24x24 px', el.outerHTML); }
  });
  const ids = {};
  document.querySelectorAll('[id]').forEach(el => { ids[el.id] = (ids[el.id] || 0) + 1; });
  Object.entries(ids).forEach(([id, c]) => { if (c > 1) add('duplicate-id', 'low', 'Duplicate id attribute', '#' + id); });
  let last = 0;
  document.querySelectorAll('h1, h2, h3, h4, h5, h6').forEach(h => { const lvl = +h.tagName[1]; if (last && lvl > last + 1) add('heading-order', 'low', 'Heading level skipped', h.outerHTML); last = lvl; });
  const parse = (c) => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(',').map(x => parseFloat(x)); return {r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1}; };
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
  const bgOf = (el) => { while (el) { const c = parse(getComputedStyle(el).backgroundColor); if (c && c.a > 0.5) return c; el = el.parentElement; } return {r: 255, g: 255, b: 255, a: 1}; };
  let checked = 0;
  for (const el of document.querySelectorAll('p, span, a, button, label, li, td, th, h1, h2, h3, h4, h5, h6, small, div')) {
    if (checked > 400) break;
    const direct = Array.from(el.childNodes).some(n => n.nodeType === 3 && n.textContent.trim().length > 1);
    if (!direct || !visible(el)) continue;
    checked += 1;
    const s = getComputedStyle(el); const fg = parse(s.color); if (!fg) continue;
    const l1 = lum(fg), l2 = lum(bgOf(el)); const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    const size = parseFloat(s.fontSize); const large = size >= 24 || (size >= 18.66 && parseInt(s.fontWeight) >= 700);
    if (ratio < (large ? 3 : 4.5)) add('color-contrast', 'medium', 'Text contrast below WCAG AA', `${ratio.toFixed(2)}:1 "${el.innerText.trim().slice(0, 50)}"`);
  }
  const layoutWidth = document.documentElement.clientWidth;  // not innerWidth: mobile browsers zoom out to fit wide pages
  if (document.documentElement.scrollWidth > layoutWidth + 2) add('horizontal-overflow', isMobile ? 'high' : 'medium', 'Page is wider than the screen (horizontal scrolling)', `${document.documentElement.scrollWidth}px content in ${layoutWidth}px screen`);
  if (isMobile && !document.querySelector('meta[name=viewport]')) add('viewport-meta', 'high', 'No mobile viewport meta tag', '');
  return Object.values(findings);
}
"""
