/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */

import { toast } from './dialog.js';
import { button, explain, fill, h } from './dom.js';
import { t } from './i18n.js';

const MOST = 3000; // More rows would make old phones slow. The search leads to everything else.

/**
 * A long list that gets longer while somebody reads it.
 * @template T
 * @param {{ signal: AbortSignal, load: (from: number) => Promise<{ items: T[], total: number }>, draw: (item: T, index: number, all: T[]) => HTMLElement, list: HTMLElement, empty: () => HTMLElement, drawn?: () => void }} options
 */
export function growingList({ signal, load, draw, list, empty, drawn }) {
  /** @type {T[]} */
  let items = [];
  let total = 0;
  let run = 0;
  let busy = false;
  const more = button({ label: t('Show more'), icon: 'chevron-down', onClick: () => { void next(true); } });
  const rest = h('div', { class: 'row grow-more', hidden: true }, more);
  const none = h('div');
  const watcher = new IntersectionObserver(seen => { if (seen.some(entry => entry.isIntersecting)) void next(false); }, { rootMargin: '600px' });
  watcher.observe(rest);
  signal.addEventListener('abort', () => watcher.disconnect());
  /** @param {{ items: T[], total: number }} found */
  const append = found => {
    total = found.total;
    const start = items.length;
    items.push(...found.items);
    list.append(...found.items.map((item, index) => draw(item, start + index, items)));
    rest.hidden = items.length >= Math.min(total, MOST) || !found.items.length;
    drawn?.();
  };
  /** @param {boolean} focus the button had the focus, and moves away */
  const next = async focus => {
    if (busy || rest.hidden) return;
    busy = true;
    const mine = run;
    const start = items.length;
    try { const found = await load(start); if (mine === run) { append(found); if (focus && rest.hidden) /** @type {HTMLElement | null} */ (list.children[start]?.querySelector('button') || list.children[start])?.focus(); } } catch (error) { if (mine === run) toast(explain(error), { problem: true }); } finally { if (mine === run) busy = false; }
  };
  return {
    element: h('div', { class: 'stack fill' }, list, none, rest),
    items: () => items, total: () => total,
    /** Begin again. */
    start: async () => {
      const mine = run += 1;
      busy = true;
      try {
        const found = await load(0);
        if (mine !== run) return;
        // As many as before, so that nothing jumps when a heart was given on another page.
        const wanted = Math.min(items.length, MOST);
        while (found.items.length < Math.min(wanted, found.total)) { const part = await load(found.items.length); if (mine !== run) return; if (!part.items.length) break; found.items.push(...part.items); }
        items = [];
        list.replaceChildren();
        append(found);
        list.hidden = !total;
        fill(none, total ? null : empty());
      } finally { if (mine === run) busy = false; }
    },
    clear: () => { run += 1; items = []; total = 0; list.replaceChildren(); fill(none); rest.hidden = true; busy = false; },
  };
}
