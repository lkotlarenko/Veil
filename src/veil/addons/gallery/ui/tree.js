/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The folders as a tree. Every level is only loaded when somebody opens it.

import { LOCALE, t } from '../../kit/i18n.js';
import { TOP, filesText } from './parts.js';

/** @typedef {import('./parts.js').Folder} Folder */
/** @typedef {{ folder: Folder, around: number, level: number, open: boolean, inside: number[], total: number }} Node ``inside`` are the folders that are loaded, ``total`` is how many there are. */

const PAGE = 200;
/** Deeper folders are not moved in any further, so that their names keep some room. */
const DEEPEST = 8;
/** As many open folders are loaded again after a change. Others close. */
const MAX_OPEN = 30;

/**
 * @param {import('./parts.js').Host} host
 * @param {{ label: string, roots: Folder[], links?: boolean, open: (folder: Folder) => void }} options
 *   ``roots`` can be shown before anything is loaded. With ``links``, things from the web are there as well.
 */
export function createTree(host, { label, roots, links = false, open }) {
  const { h, icon, fill } = host;
  const element = h('div', { class: 'gallery-tree', role: 'tree', 'aria-label': label });
  /** @type {Map<number, Node>} */
  let nodes = new Map();
  let current = 0;
  /** The row that Tab leads to: the number of a folder, or "more" and the folder with more of them. */
  let active = '';

  /** @param {Map<number, Node>} into @param {number} around @param {Folder[]} folders @param {number} total */
  const keep = (into, around, folders, total) => {
    const parent = into.get(around);
    if (!parent) return;
    for (const folder of folders) {
      const known = into.get(folder.id);
      if (known) known.folder = folder;
      else into.set(folder.id, { folder, around, level: parent.level + 1, open: false, inside: [], total: 0 });
    }
    parent.inside = [...new Set([...parent.inside, ...folders.map(folder => folder.id)])];
    parent.total = total;
  };
  /** Load the next folders of one. @param {number} place @param {number} [limit] @param {Map<number, Node>} [into] @returns {Promise<boolean>} whether there were some */
  const load = async (place, limit = PAGE, into = nodes) => {
    const node = into.get(place);
    if (!node) return false;
    const before = node.inside.length;
    const { count, folders } = await host.api(`folders?${new URLSearchParams({ place: String(place), from: String(node.inside.length), limit: String(limit) })}`);
    const shown = folders.filter((/** @type {Folder} */ folder) => links || folder.id > TOP);
    keep(into, place, shown, count - (folders.length - shown.length));
    return node.inside.length > before;
  };

  /** Everything that is visible, from top to bottom. @returns {{ key: string, node: Node, more: boolean }[]} */
  const rows = () => {
    /** @type {{ key: string, node: Node, more: boolean }[]} */
    const found = [];
    const walk = (/** @type {number} */ place) => {
      const node = nodes.get(place);
      if (!node) return;
      if (place !== TOP) found.push({ key: String(place), node, more: false });
      if (place !== TOP && !node.open) return;
      node.inside.forEach(walk);
      if (node.inside.length < node.total) found.push({ key: `more ${place}`, node, more: true });
    };
    walk(TOP);
    return found;
  };

  const draw = () => {
    const focused = element.contains(document.activeElement);
    const visible = rows();
    if (!visible.some(row => row.key === active)) active = visible.some(row => row.key === String(current)) ? String(current) : visible[0]?.key || '';
    fill(element, visible.map(({ key, node, more }) => {
      const { folder } = node;
      const level = node.level + (more ? 1 : 0);
      const around = nodes.get(node.around);
      const row = h('div', {
        class: 'gallery-tree-row', role: 'treeitem', tabIndex: key === active ? 0 : -1, 'aria-level': level, data: { key },
        'aria-selected': more ? null : folder.id === current, 'aria-expanded': !more && folder.inside ? node.open : null,
        'aria-setsize': more ? null : around?.total, 'aria-posinset': more || !around ? null : around.inside.indexOf(folder.id) + 1,
        'aria-label': more ? folder.name ? t`Show more folders in ${folder.name}` : t('Show more folders') : `${folder.name}${folder.count === undefined ? '' : `, ${filesText(folder.count)}`}`,
        on: {
          focus: () => setActive(key),
          click: (/** @type {Event} */ event) => { setActive(key); void press(node, more, event.target instanceof Element && !!event.target.closest('.gallery-tree-turn')); },
        },
      }, h('span', { class: 'gallery-tree-turn' }, !more && folder.inside && icon('chevron-right')),
      icon(more ? 'ellipsis' : folder.id < TOP ? 'globe' : node.open ? 'folder-open' : 'folder'), h('span', { class: 'grow cut' }, more ? t('Show more') : folder.name),
      !more && folder.count !== undefined && h('span', { class: 'soft small' }, folder.count.toLocaleString(LOCALE)));
      row.style.setProperty('--level', String(Math.min(level, DEEPEST) - 1));
      return row;
    }));
    if (focused) focus();
  };
  const rowOf = (/** @type {string} */ key) => /** @type {HTMLElement[]} */ ([...element.children]).find(row => row.dataset.key === key);
  /** @param {string} key */
  const setActive = key => {
    const old = rowOf(active);
    if (old) old.tabIndex = -1;
    active = key;
    const row = rowOf(key);
    if (row) row.tabIndex = 0;
  };
  const focus = () => { const row = rowOf(active); if (row) host.focusElement(row); };

  /** @param {Node} node @param {boolean} next */
  const turn = async (node, next) => {
    if (!next) { node.open = false; draw(); return; }
    if (!node.inside.length && !await host.attempt(() => load(node.folder.id))) return;
    node.open = true;
    draw();
  };
  /** @param {Node} node @param {boolean} more @param {boolean} turned */
  const press = async (node, more, turned) => {
    if (more) {
      const before = node.inside.length;
      if (!await host.attempt(() => load(node.folder.id))) return;
      active = String(node.inside[before] ?? active);
      draw();
    } else if (turned && node.folder.inside) await turn(node, !node.open);
    else open(node.folder);
  };

  /** @param {string} action @returns {boolean} */
  const move = action => {
    const visible = rows();
    const at = visible.findIndex(row => row.key === active);
    if (at < 0) return false;
    const { node, more } = visible[at];
    let next = -1;
    if (action === 'up') next = at - 1;
    else if (action === 'down') next = at + 1;
    else if (action === 'first') next = 0;
    else if (action === 'last') next = visible.length - 1;
    else if (action === 'right' && !more && node.folder.inside) { if (!node.open) { void turn(node, true); return true; } next = at + 1; }
    else if (action === 'left' && !more && node.open) { void turn(node, false); return true; }
    else if (action === 'left') next = visible.findIndex(row => row.key === String(more ? node.folder.id : node.around));
    if (!visible[next]) return false;
    setActive(visible[next].key);
    focus();
    return true;
  };
  host.onAction(element, ({ action }) => move(action));
  element.addEventListener('keydown', event => {
    if (event.key === 'Home' || event.key === 'End') { event.preventDefault(); move(event.key === 'Home' ? 'first' : 'last'); }
    else if ((event.key === 'Enter' || event.key === ' ') && event.target instanceof HTMLElement) { event.preventDefault(); event.target.click(); }
  });

  /** @returns {Map<number, Node>} */
  const empty = () => new Map([[TOP, { folder: { id: TOP, name: '', inside: true }, around: TOP, level: 0, open: true, inside: [], total: 0 }]]);
  nodes = empty();
  keep(nodes, TOP, roots, roots.length);
  draw();

  return {
    element, focus,
    /** Mark a folder that is visible. @param {number} place */
    mark: place => { current = place; draw(); },
    /** Mark a folder and open the ones around it. @param {number[]} trail from the outside to the inside @returns {Promise<string>} its name */
    choose: async trail => {
      current = trail.at(-1) || 0;
      active = '';
      try {
        for (const [index, place] of trail.entries()) {
          const around = index ? trail[index - 1] : TOP;
          const node = nodes.get(around);
          // It may be far down in a long list.
          while (node && place !== TOP && !nodes.has(place) && (!node.inside.length || node.inside.length < node.total)) if (!await load(around)) break;
          if (index && node) node.open = true;
        }
        // A single folder at the top would say nothing while it is closed.
        const only = nodes.get(TOP)?.total === 1 && nodes.get(trail.length === 1 ? current : 0);
        if (only && only.folder.inside && (only.inside.length || await load(current))) only.open = true;
      } catch { /* The tree shows what it knows. */ }
      draw();
      if (!element.contains(document.activeElement)) { const row = rowOf(String(current)); if (row) element.scrollTop = Math.max(0, row.offsetTop - element.clientHeight / 2); }
      return nodes.get(current)?.folder.name || '';
    },
    /** Load everything that is visible again. */
    reload: async () => {
      const before = [...nodes.values()].filter(node => node.open && node.folder.id !== TOP).slice(0, MAX_OPEN).map(node => ({ place: node.folder.id, size: node.inside.length }));
      const next = empty();
      try {
        await load(TOP, PAGE, next);
        for (const { place, size } of before) {
          const node = next.get(place);
          if (!node?.folder.inside) continue;
          await load(place, Math.max(1, Math.min(size, PAGE)), next);
          node.open = true;
        }
      } catch { return; } // What is there can still be used.
      nodes = next;
      draw();
    },
  };
}
/** @typedef {ReturnType<typeof createTree>} Tree */
