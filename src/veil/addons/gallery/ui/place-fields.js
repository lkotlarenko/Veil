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
  const roots = library.folders.filter(folder => folder.change).map(({ name, place }) => ({ id: place, name, inside: true }));
  let chosen = roots.some(root => root.id === here[0]) ? here : roots.slice(0, 1).map(root => root.id);
  const target = h('strong', { class: 'any-name' }, roots.find(root => root.id === chosen[0])?.name || '');
  const tree = createTree(host, { label: t('Folder'), roots, open: folder => {
    chosen = [folder.id];
    target.textContent = folder.name;
    tree.mark(folder.id);
  } });
  tree.element.classList.add('gallery-tree-boxed');
  const inside = host.textField({ label: t('New folder inside'), help: t('Leave this empty to use the chosen folder itself.'), maxLength: 80, autocapitalize: 'sentences' });
  void tree.reload().then(async () => { target.textContent = await tree.choose(chosen) || target.textContent; });
  return {
    element: h('div', { class: 'stack fill' }, tree.element, h('p', { role: 'status' }, t('Chosen folder:'), ' ', target), inside.element),
    read: () => ({ place: chosen.at(-1), inside: inside.input.value }),
  };
}
