/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A row of small previews: the chosen pictures, or what each preset makes of one.
// They are drawn one after another, and only those that can be seen.

/**
 * @typedef {import('./edits.js').Recipe} Recipe
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ key: string, name: string }} Item
 */

const EDGE = 240;
const PAUSE = 500;

/**
 * @param {Host} host
 * @param {{ label: string, className: string, path?: string, ask: (key: string) => { file: string, recipe: Recipe, format: string, first?: number } | null, choose: (key: string) => void }} options
 */
export function createRow(host, { label, className, path = 'preview', ask, choose }) {
  const { h, icon } = host;
  const element = h('div', { class: className, role: 'group', 'aria-label': label });
  /** @type {Map<string, { button: HTMLButtonElement, name: string, canvas: HTMLCanvasElement, note: HTMLElement, drawn: string }>} */
  const items = new Map();
  /** @type {Set<string>} */
  const visible = new Set();
  let timer = 0;
  let run = 0;

  const watcher = new IntersectionObserver(entries => {
    for (const { target, isIntersecting } of entries) {
      const key = /** @type {HTMLElement} */ (target).dataset.key || '';
      if (isIntersecting) visible.add(key); else visible.delete(key);
    }
    later();
  });

  const draw = async () => {
    run += 1;
    const mine = run;
    for (const key of [...visible]) {
      const item = items.get(key);
      const wanted = ask(key);
      if (!item || !wanted) continue;
      const data = { ...wanted, recipe: { ...wanted.recipe, size: [0, 0] }, edge: EDGE };
      const question = JSON.stringify(data);
      if (question === item.drawn) continue;
      item.drawn = question;
      try {
        const bitmap = await host.picture(path, data);
        item.canvas.width = bitmap.width;
        item.canvas.height = bitmap.height;
        item.canvas.getContext('2d')?.drawImage(bitmap, 0, 0);
        item.canvas.hidden = false;
        bitmap.close();
      } catch { item.canvas.hidden = true; } // The large preview explains what is wrong.
      if (mine !== run || !element.isConnected) return;
    }
  };
  /** Draw again what has changed, as soon as nothing changes any more. */
  const later = () => { clearTimeout(timer); timer = window.setTimeout(() => { void draw(); }, PAUSE); };

  return {
    element, later,
    /** @param {Item[]} next */
    set: next => {
      watcher.disconnect();
      items.clear();
      visible.clear();
      for (const { key, name } of next) {
        const canvas = h('canvas', { class: 'private', hidden: true, width: 1, height: 1 });
        const note = h('span', { class: 'ed-own', hidden: true }, icon('pencil'));
        const button = h('button', { type: 'button', class: 'ed-item', 'aria-label': name, title: name, data: { key }, on: { click: () => choose(key) } },
          h('span', { class: 'ed-thumb' }, icon('image'), canvas, note), h('span', { class: 'cut small' }, name));
        items.set(key, { button, name, canvas, note, drawn: '' });
        watcher.observe(button);
      }
      host.fill(element, [...items.values()].map(item => item.button));
    },
    /** Show which one is chosen, and which ones are special. @param {(key: string) => boolean} chosen @param {(key: string) => boolean} [special] @param {string} [meaning] */
    mark: (chosen, special = () => false, meaning = '') => {
      for (const [key, { button, name, note }] of items) {
        button.setAttribute('aria-pressed', String(chosen(key)));
        note.hidden = !special(key);
        button.setAttribute('aria-label', special(key) ? `${name}, ${meaning}` : name);
      }
    },
    /** Scroll the row only, never the page. @param {string} key @param {boolean} [focus] */
    reveal: (key, focus = false) => {
      const button = items.get(key)?.button;
      if (!button) return;
      if (focus) button.focus({ preventScroll: true });
      element.scrollTo({ left: button.offsetLeft - (element.clientWidth - button.offsetWidth) / 2 });
    },
  };
}
