/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Where files go: any folder in the ones that the Gallery shows.

import { t } from '../../kit/i18n.js';
import { createTree } from './tree.js';

/**
 * Choose any of the own folders, or make a new one in it. Everything can be used with a gamepad.
 * @param {import('./parts.js').Host} host @param {import('./parts.js').Library} library @param {number[]} here the way to the folder that is open
 */
export function placeFields(host, library, here) {
  const { h } = host;
  const free = library.folders.filter(folder => folder.change);
  const usual = free.find(folder => folder.main)?.place;
  const roots = free.map(({ name, place }) => ({ id: place, name, inside: true }));
  let chosen = roots.some(root => root.id === here[0]) ? here : usual !== undefined ? [usual] : roots.slice(0, 1).map(root => root.id);
  const target = h('strong', { class: 'any-name' }, roots.find(root => root.id === chosen[0])?.name || '');
  const tree = createTree(host, { label: t('Folder'), roots, open: folder => {
    chosen = [folder.id];
    target.textContent = folder.name;
    tree.mark(folder.id);
  } });
  tree.element.classList.add('gallery-tree-boxed');
  /** Folders deep inside are easier to find by their name. */
  const found = h('div', { class: 'gallery-tree gallery-tree-boxed', hidden: true });
  const look = host.searchField({ label: t('Search folders'), search: () => { void host.attempt(async () => {
    const text = look.input.value.trim();
    const { folders } = text ? await host.api(`folders/find?${new URLSearchParams({ text })}`) : { folders: [] };
    if (text !== look.input.value.trim()) return;
    tree.element.hidden = !!text;
    found.hidden = !text;
    host.fill(found, folders.map((/** @type {{ id: number, name: string, around: string }} */ folder) => h('button', { type: 'button', class: 'folder', 'aria-pressed': folder.id === chosen.at(-1), on: { click: (/** @type {Event} */ event) => {
      chosen = [folder.id];
      target.textContent = folder.name;
      for (const other of found.children) other.setAttribute('aria-pressed', String(other === event.currentTarget));
    } } }, host.icon('folder'), h('span', { class: 'stack stack-none' }, h('span', { class: 'any-name' }, folder.name), folder.around && h('span', { class: 'soft small any-name' }, folder.around)))),
    !folders.length && h('p', { class: 'soft', role: 'status' }, t('No matches.')));
  }); }, down: () => { /** @type {HTMLElement | null} */ (found.querySelector('button'))?.focus(); } });
  const inside = host.textField({ label: t('New folder inside'), help: t('Leave this empty to use the chosen folder itself.'), maxLength: 80, autocapitalize: 'sentences' });
  void tree.reload().then(async () => { target.textContent = await tree.choose(chosen) || target.textContent; });
  return {
    element: h('div', { class: 'stack fill' }, look.element, tree.element, found, h('p', { role: 'status' }, t('Chosen folder:'), ' ', target), inside.element),
    read: () => ({ place: chosen.at(-1), inside: inside.input.value }),
  };
}
