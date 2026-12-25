/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Meds. Its parts are only made when somebody opens them.

import { t } from '../../kit/i18n.js';
import { createEdit } from './edit.js';
import { createHistory, createSummary } from './history.js';
import { createMedicine, createMedicines } from './medicines.js';
import { createToday } from './today.js';

/** @type {[string, string][]} */
const TABS = [['today', t('Today')], ['medicines', t('Medicines')], ['history', t('History')]];
/** The pages behind a tab, with their title and the tab to go back to. @type {Record<string, [string, string]>} */
const INNER = { medicine: [t('Medicine'), 'medicines'], edit: [t('Medicine'), 'medicines'], summary: [t('Summary'), 'history'] };

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button } = host;
  /** @type {Map<string, import('./parts.js').View>} */
  const views = new Map();
  let current = '';
  let path = '';
  /** Where somebody was before the present page. */
  let from = '';
  const leave = () => host.go(from || INNER[current]?.[1] || 'today');

  /** A photo from another addon that belongs to the medicine that is being added. */
  let photo = '';
  /** @param {number} id */
  const usePhoto = async id => {
    if (!photo) return;
    const file = photo;
    photo = '';
    await host.attempt(() => host.api('photo', { id, file })); // The medicine is saved in any case.
  };

  /** @param {string} name */
  const view = name => {
    const known = views.get(name);
    if (known) return known;
    const made = name === 'medicines' ? createMedicines(host) : name === 'medicine' ? createMedicine(host) : name === 'edit' ? createEdit(host, leave, usePhoto) : name === 'history' ? createHistory(host) : name === 'summary' ? createSummary(host) : createToday(host);
    views.set(name, made);
    return made;
  };
  const title = h('h1', { tabIndex: -1 }, host.addon.name);
  const back = button({ label: t('Back'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: leave });
  const tabs = h('div', { class: 'choice no-print', role: 'group', 'aria-label': t('Parts of Meds') }, TABS.map(([name, label]) => h('button', { type: 'button', on: { click: () => host.go(name) } }, label)));
  const place = h('div');
  fill(host.root, h('div', { class: 'tool md-page' }, h('div', { class: 'row no-print' }, back, title), tabs, place, h('p', { class: 'soft small no-print' }, t('Meds repeats what you wrote down. It does not know your medicines and gives no advice.'))));
  host.onAction(host.root, ({ action }) => {
    if (action !== 'back' || !INNER[current]) return false;
    leave();
    return true;
  });
  host.onChange(() => { if (host.root.isConnected) views.get(current)?.changed?.(); });

  return { canClose: () => current !== 'edit', show: async next => {
    const [first = '', ...rest] = next.split('/');
    const name = first === 'day' ? 'today' : INNER[first] || TABS.some(([key]) => key === first) ? first : 'today';
    if (INNER[name] && !INNER[current]) from = path || 'today';
    else if (name === 'edit' && current === 'medicine') from = path;
    else if (name === 'medicine' && current === 'edit') from = 'medicines';
    if (name !== 'edit') photo = '';
    current = name;
    path = next;
    const now = view(name);
    fill(title, INNER[name] ? rest[0] === 'new' ? t('New medicine') : INNER[name][0] : host.addon.name);
    back.hidden = !INNER[name];
    tabs.hidden = !!INNER[name];
    [...tabs.children].forEach((tab, index) => { if (TABS[index][0] === name) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current'); });
    if (now.element.parentElement !== place) fill(place, now.element);
    await now.show(rest.join('/'));
  }, receive: async files => {
    if (current === 'edit' && !await host.ask({ title: t('Use this photo?'), text: t('What you wrote about the medicine and did not save is lost.'), confirm: t('Go on') })) return;
    if (files.length > 1) host.toast(t('A medicine has one photo. This is the first one.'));
    await host.attempt(async () => {
      /** @type {import('./parts.js').Medicine[]} */
      const medicines = (await host.api('medicines')).medicines;
      const id = await host.choose(t('Whose photo is this?'), [{ value: 0, label: t('A new medicine'), icon: 'plus' }, ...medicines.filter(item => !item.archived).map(item => ({ value: item.id, label: `${item.name} ${item.dose}`.trim(), note: item.photo ? t('Its photo is replaced') : undefined }))]);
      if (id === undefined) return;
      if (id) { await host.api('photo', { id, file: files[0].ref }); host.go(`medicine/${id}`); return; }
      host.go('edit/new');
      photo = files[0].ref;
      host.toast(t('Fill in the medicine. The photo is added when you save it.'));
    });
  } };
}
