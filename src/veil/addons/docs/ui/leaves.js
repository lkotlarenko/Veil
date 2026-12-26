/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All pages of a PDF: their order, turning them, leaving some out and bringing in others.

import { many, t } from '../../kit/i18n.js';

/** @typedef {{ s: string, at: number, turn: number, items: import('./geometry.js').Item[], size?: import('./geometry.js').Point }} Leaf */

/**
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ pages: () => Leaf[], picture: (page: Leaf, size: 'small' | 'large') => string, change: (pages: Leaf[]) => void, open: (at: number) => void, add: (at: number) => void, empty: (at: number) => void }} options
 */
export function createLeaves(host, { pages, picture, change, open, add, empty }) {
  const { h, fill, button } = host;
  /** @type {Set<Leaf>} */
  let chosen = new Set();
  let shown = -1;
  const grid = host.createGrid({
    label: t('Pages'), ratio: 1.35, prompts: 'docs-pages',
    tile: index => {
      const page = pages()[index];
      return { name: t`Page ${index + 1}`, thumb: picture(page, 'small') || undefined, kind: 'book', selected: chosen.has(page), note: String(index + 1), turn: page.turn, ...(page.items.length && { mark: `+${page.items.length}`, markLabel: many(page.items.length, '{n} thing added', '{n} things added') }) };
    },
    open: index => { const page = pages()[index]; if (!chosen.delete(page)) chosen.add(page); update(); },
    extra: index => open(index),
    moved: (from, to) => { const next = [...pages()]; next.splice(to, 0, ...next.splice(from, 1)); change(next); },
  });
  grid.element.classList.add('docs-pages');
  host.showPrompts(grid.element, [[['south'], t('Select')], [['west'], t('Edit this page')], [['east'], t('Back')]]);

  /** @param {(page: Leaf) => Leaf} run */
  const each = run => { const next = pages().map(page => { if (!chosen.has(page)) return page; const made = run(page); chosen.delete(page); chosen.add(made); return made; }); change(next); };
  /** Move all selected pages one place. @param {1 | -1} step */
  const move = step => {
    const next = [...pages()];
    const places = next.map((_, at) => at).filter(at => chosen.has(next[at]));
    for (const at of step > 0 ? places.reverse() : places) if (next[at + step] && !chosen.has(next[at + step])) [next[at], next[at + step]] = [next[at + step], next[at]];
    change(next);
  };
  /** New pages go behind the last selected one. */
  const behind = () => { const at = pages().findLastIndex(page => chosen.has(page)); return at < 0 ? pages().length : at + 1; };
  const all = button({ label: t('Select all'), onClick: () => { chosen = chosen.size < pages().length ? new Set(pages()) : new Set(); update(); } });
  const only = [
    button({ label: t('Edit this page'), icon: 'pencil', onClick: () => open(pages().findIndex(page => chosen.has(page))) }),
    button({ label: t('Turn left'), icon: 'rotate-ccw', iconOnly: true, onClick: () => each(page => ({ ...page, turn: (page.turn + 270) % 360 })) }), button({ label: t('Turn right'), icon: 'rotate-cw', iconOnly: true, onClick: () => each(page => ({ ...page, turn: (page.turn + 90) % 360 })) }),
    button({ label: t('Move forward'), icon: 'arrow-left', iconOnly: true, onClick: () => move(-1) }), button({ label: t('Move back'), icon: 'arrow-right', iconOnly: true, onClick: () => move(1) }),
    button({ label: t('Copy'), icon: 'copy', iconOnly: true, onClick: () => change(pages().flatMap(page => (chosen.has(page) ? [page, { ...page }] : [page]))) }),
    button({ label: t('Delete'), icon: 'trash', onClick: () => {
      const next = pages().filter(page => !chosen.has(page));
      if (!next.length) { host.toast(t('A PDF needs at least one page.')); return; }
      chosen = new Set();
      change(next);
      host.focusElement(all);
    } })];
  const status = h('p', { class: 'soft small', role: 'status' });
  const update = () => {
    const list = pages();
    chosen = new Set(list.filter(page => chosen.has(page)));
    if (list.length !== shown) { grid.setCount(list.length, true, true); shown = list.length; } else grid.refreshAll();
    all.textContent = chosen.size === list.length ? t('Select none') : t('Select all');
    only.forEach(item => { item.disabled = !chosen.size; });
    fill(status, `${many(list.length, '{n} page', '{n} pages')}${chosen.size ? t`, ${chosen.size} selected` : t('. Select some to move, turn or delete them.')}`);
  };
  return {
    element: h('section', { class: 'card stack fill' }, status, h('div', { class: 'docs-tools wrap', role: 'group', 'aria-label': t('Pages') }, all, only, button({ label: t('Empty page'), icon: 'file-plus', onClick: () => empty(behind()) }), button({ label: t('Add a PDF'), icon: 'plus', onClick: () => add(behind()) })), grid.element),
    update,
    reset: () => { chosen = new Set(); shown = -1; },
  };
}
