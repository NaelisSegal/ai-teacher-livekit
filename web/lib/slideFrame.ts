// A designed slide, as it is sent to its frame (`classroom/DesignedSlide.tsx`).
//
// The file in the lesson folder has only <style> and what is on the slide. It is put in
// a page here, with the one script that is allowed to run in it. That script is told a
// step, and marks the page with it. How each step looks, and how it moves from one to
// another, is all CSS, so a step looks the same however it was reached.
//
//   <html data-step="3" class="from-1 from-2 from-3">
//   data-from="2"     on anything: it appears at step 2
//   data-until="3"    and is gone after step 3
//   data-part="name"  a part the lecturer can mark, point at, and write beside
//
// The script also tells the page around it where each part is, as fractions of the
// slide, whenever that may have changed: after a step, once things have stopped moving.
// Those boxes are all it ever sends. And it is told which parts are dimmed.
//
// `lessons/README.md` says how to write one.

import { createHash } from 'node:crypto';

export const MOST_STEPS = 40; // the lecturer has the same limit (script/deck.py)

const SCRIPT = `(function () {
  var root = document.documentElement, turn = 0;
  function put(n) {
    root.setAttribute('data-step', n);
    for (var i = 1; i <= ${MOST_STEPS}; i++) root.classList.toggle('from-' + i, i <= n);
    document.querySelectorAll('[data-from],[data-until]').forEach(function (el) {
      var from = Number(el.getAttribute('data-from') || 1);
      var until = Number(el.getAttribute('data-until') || ${MOST_STEPS});
      el.classList.toggle('not-now', n < from || n > until);
    });
  }
  function later(mine, then) {
    requestAnimationFrame(function () {
      requestAnimationFrame(function () { if (mine === turn) then(); });
    });
  }
  function jump(n, then) {
    var mine = ++turn;
    root.classList.add('jump');
    put(n);
    void root.offsetWidth;
    later(mine, function () {
      root.classList.remove('jump');
      void root.offsetWidth;
      // Their usual length is back, so CSS animations would play again: go to the end.
      document.getAnimations().forEach(function (a) {
        try { a.finish(); } catch (e) { /* one that never ends has no end to go to */ }
      });
      if (then) then();
      settle();
    });
  }
  function go(n) { turn++; root.classList.remove('jump'); put(n); settle(); }
  var told = '', soon = 0;
  function partBoxes() {
    var out = Object.create(null), w = innerWidth || 1, h = innerHeight || 1;
    document.querySelectorAll('[data-part]').forEach(function (el) {
      var name = el.getAttribute('data-part');
      if (!/^[A-Za-z][\\w-]*$/.test(name) || name === 'slide' || name === 'board' || out[name]) return;
      if (el.closest('.not-now')) return;
      if (el.checkVisibility && !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return;
      // Only what can be seen of it: a group's hidden pieces do not count.
      var r = { left: Infinity, top: Infinity, right: -Infinity, bottom: -Infinity };
      var pieces = [el].concat(Array.prototype.slice.call(el.querySelectorAll('*')));
      pieces.forEach(function (p) {
        // A piece is an element with nothing inside it, or with words of its own.
        var words = Array.prototype.some.call(p.childNodes, function (c) {
          return c.nodeType === 3 && c.textContent.trim();
        });
        if (p.children.length && !words) return;
        if (p.checkVisibility && !p.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return;
        var b = p.getBoundingClientRect();
        // Something squashed to nothing is not seen (a line has no area, and is).
        if ((b.width <= 0 || b.height <= 0) && (p.tagName !== 'line' || b.width + b.height <= 0)) return;
        // A horizontal or vertical SVG line still occupies a visible stroke.
        var padX = b.width ? 0 : 1, padY = b.height ? 0 : 1;
        r.left = Math.min(r.left, b.left - padX); r.top = Math.min(r.top, b.top - padY);
        r.right = Math.max(r.right, b.right + padX); r.bottom = Math.max(r.bottom, b.bottom + padY);
      });
      r.left = Math.max(0, r.left); r.top = Math.max(0, r.top);
      r.right = Math.min(w, r.right); r.bottom = Math.min(h, r.bottom);
      if (!(r.right > r.left) || !(r.bottom > r.top)) return;
      r.width = r.right - r.left; r.height = r.bottom - r.top;
      out[name] = [r.left / w, r.top / h, r.width / w, r.height / h].map(function (v) {
        return Math.round(v * 1000) / 1000;
      });
    });
    return out;
  }
  // The teacher's local rendering uses the same visible bounds as the classroom.
  window.slidePartBoxes = partBoxes;
  function parts() {
    var out = partBoxes();
    var text = JSON.stringify(out);
    if (text !== told) { told = text; parent.postMessage({ parts: out }, '*'); }
  }
  function settle() { clearTimeout(soon); soon = setTimeout(parts, 150); }
  addEventListener('transitionend', settle);
  addEventListener('animationend', settle);
  addEventListener('resize', settle);
  function dim(names) {
    document.querySelectorAll('[data-part]').forEach(function (el) {
      el.classList.toggle('dimmed', names.indexOf(el.getAttribute('data-part')) >= 0);
    });
  }
  function whole(n) { return Number.isInteger(n) && n >= 1 && n <= ${MOST_STEPS}; }
  addEventListener('message', function (e) {
    if (e.source !== parent || !e.data) return;
    if (Array.isArray(e.data.dim)) { dim(e.data.dim.map(String)); return; }
    if (!whole(e.data.step)) return;
    var n = e.data.step;
    if (e.data.replay && n > 1) jump(n - 1, function () { go(n); });
    else if (e.data.jump) jump(n);
    else go(n);
  });
  addEventListener('DOMContentLoaded', function () {
    var n = Number(location.hash.slice(1));
    jump(whole(n) ? n : 1);
  });
})();`;

// In a layer, so that whatever the slide's own styles say wins, except for what is
// marked !important.
const STYLE = `@font-face {
  font-family: Inter; font-style: normal; font-weight: 100 900; font-display: block;
  src: url("/slide-fonts/inter-latin.woff2") format("woff2");
  unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC,
    U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215,
    U+FEFF, U+FFFD;
}
@font-face {
  font-family: Inter; font-style: normal; font-weight: 100 900; font-display: block;
  src: url("/slide-fonts/inter-latin-ext.woff2") format("woff2");
  unicode-range: U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF,
    U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C0, U+2113,
    U+2C60-2C7F, U+A720-A7FF;
}
@layer base {
  *, *::before, *::after { box-sizing: border-box; }
  html, body { margin: 0; width: 100%; height: 100%; overflow: hidden; }
  body { font-family: Inter, system-ui, sans-serif; background: #fff; color: #17191e; }
  [data-from], [data-until] { transition: opacity 0.4s, visibility 0.4s; }
}
.not-now { opacity: 0 !important; visibility: hidden !important; }
.dimmed { opacity: 0.3 !important; transition: opacity 0.4s; }
.jump *, .jump *::before, .jump *::after {
  transition: none !important; animation-duration: 1ms !important;
  animation-delay: 0s !important;
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    transition: none !important; animation-duration: 1ms !important;
    animation-delay: 0s !important; animation-iteration-count: 1 !important;
  }
}`;

const HASH = createHash('sha256').update(SCRIPT).digest('base64');

/** `origin` is this site's own address, for the pictures a slide uses. */
export function slidePage(html: string, origin: string): Response {
  const page =
    `<!doctype html><html lang="en" class="jump" data-step="1"><head><meta charset="utf-8">` +
    `<style>${STYLE}</style><script>${SCRIPT}</script></head><body>${html}</body></html>`;
  const policy = [
    "default-src 'none'",
    `script-src 'sha256-${HASH}'`,
    "style-src 'unsafe-inline'",
    `img-src data: ${origin}/lesson-files/`,
    // The house font (`app/slide-fonts/`), fonts in the lessons folders, and any a
    // slide carries in itself.
    `font-src data: ${origin}/slide-fonts/ ${origin}/lesson-files/`,
    "base-uri 'none'",
    "form-action 'none'",
    "frame-ancestors 'self'",
    // Also when it is opened on its own, not in a frame.
    'sandbox allow-scripts',
  ];
  return new Response(page, {
    headers: {
      'Content-Type': 'text/html; charset=utf-8',
      'Content-Security-Policy': policy.join('; '),
      'X-Content-Type-Options': 'nosniff',
      'Referrer-Policy': 'no-referrer',
      'Cache-Control': 'no-cache',
    },
  });
}
