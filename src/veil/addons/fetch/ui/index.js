/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Fetch: the strip with everything together, the filters, and below them the list or the link collector.

import { number, t } from '../../kit/i18n.js';
import { createAdding } from './adding.js';
import { createCollector } from './collector.js';
import { say } from './parts.js';
import { belongs, createQueue } from './queue.js';
import { createSites } from './sites.js';
import { createStrip } from './strip.js';

/** @typedef {import('./parts.js').State} State @typedef {import('./queue.js').Filter | 'links'} Tab */

/** @type {[Tab, string, string][]} */
const TABS = [['all', t('All'), 'list-checks'], ['loading', t('Downloading'), 'download'], ['waiting', t('Queued and paused'), 'clock'], ['done', t('Completed'), 'circle-check'], ['failed', t('Failed'), 'triangle-exclamation-point'], ['links', t('Link collector'), 'layers']];

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, button, icon, fill } = host;
  /** @type {State | null} */
  let state = null;

  /** @param {Tab} next */
  const show = next => {
    for (const [key, { element }] of tabs) { element.setAttribute('aria-pressed', String(key === next)); element.classList.toggle('chosen', key === next); }
    queue.element.hidden = next === 'links';
    collector.element.hidden = next !== 'links';
    if (next !== 'links') queue.show(next);
    tabs.get(next)?.element.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  };
  const adding = createAdding(host, () => { show('links'); void live.reload(); });
  const change = (/** @type {string} */ path, /** @type {Record<string, unknown>} */ data) => host.attempt(async () => { await host.api(path, data); await live.reload(); });
  const add = () => { void adding.open(); };
  const sites = createSites(host);
  const settings = async () => {
    const next = await host.choose(t('Settings of Fetch'), [{ value: 'settings', label: t('Downloads and folders'), icon: 'settings', note: t('Connections, speed and how many files at once.') },
      { value: 'places', label: t('Remembered folders'), icon: 'folder', note: t('The folder that belongs to each site.') }, { value: 'sites', label: t('Sites with a login'), icon: 'key-round', note: t('Where Fetch is signed in.') }]);
    if (next === 'settings') await host.openSettings(); else if (next === 'places') await sites.openPlaces(); else if (next === 'sites') await sites.open();
  };
  const strip = createStrip(host, change);
  const reload = () => live.reload();
  const queue = createQueue(host, { add, reload });
  const collector = createCollector(host, { add, reload, started: () => { show('all'); host.focusElement(/** @type {HTMLElement} */ (tabs.get('all')?.element)); } });
  /** @type {Map<Tab, { element: HTMLElement, count: HTMLElement }>} */
  const tabs = new Map(TABS.map(([key, name, sign]) => {
    const count = h('span', { class: 'fetch-count' });
    return [key, { element: h('button', { type: 'button', class: 'chip', 'aria-pressed': 'false', data: { tab: key }, on: { click: () => show(key) } }, icon(sign), h('span', {}, name), ' ', count), count }];
  }));
  const rail = h('div', { class: 'fetch-rail', role: 'group', 'aria-label': t('What is shown') }, [...tabs.values()].map(({ element }) => element));

  /** @param {State} next */
  const draw = next => {
    const first = !state;
    state = next;
    const all = next.packages.flatMap(group => group.items);
    for (const [key, { count, element }] of tabs) {
      const found = key === 'links' ? next.batches.reduce((sum, batch) => sum + batch.links.length, 0) : all.filter(item => belongs(key, item, next.now)).length;
      say(count, number(found));
      element.classList.toggle('waits', key === 'links' && found > 0);
      element.classList.toggle('wrong', key === 'failed' && found > 0);
    }
    strip.element.hidden = !all.length;
    strip.draw(next);
    queue.draw(next);
    collector.draw(next.batches);
    if (first && next.batches.length && !all.length) show('links');
  };
  /** The list only comes with an answer if it changed. @returns {Promise<State>} */
  const load = async () => {
    const next = await host.api(`state${state ? `?version=${state.version}` : ''}`);
    return { ...next, packages: next.packages || state?.packages || [], batches: next.batches || state?.batches || [] };
  };
  const live = host.live(load, draw);

  fill(host.root, h('div', { class: 'tool fetch' },
    h('div', { class: 'row fetch-head' }, h('div', { class: 'grow roomy stack stack-none' }, h('h1', { tabIndex: -1 }, host.addon.name), h('p', { class: 'soft' }, host.addon.description)),
      h('div', { class: 'row fetch-begin' }, button({ label: t('Add links'), icon: 'plus', kind: 'primary', first: true, onClick: add }),
      button({ label: t('Settings of Fetch'), icon: 'settings', iconOnly: true, kind: 'quiet', onClick: () => { void settings(); } }))),
    strip.element, h('div', { class: 'fetch-desk' }, rail, h('div', { class: 'fetch-main' }, queue.element, collector.element))));
  show('all');
  return {
    show: () => live.reload(),
    receiveLink: url => { void adding.look(url); },
    receive: files => { void adding.receive(files[0].ref); },
    settingsChanged: () => { void live.reload(); },
  };
}
