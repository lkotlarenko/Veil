/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Where new things to read come from: the catalogs and the extensions that somebody added.

import { t } from '../../kit/i18n.js';
import { allowExtensions, languageNames, removeExtension, signOf } from './extensions.js';
import { searchForm } from './everywhere.js';
import { openOptions } from './options.js';

/** @typedef {{ id: string, name: string, host: string, user: string, url: string }} Feed */

/** Add a catalog, or change one. @param {import('./parts.js').Host} host @param {Feed} [feed] @returns {Promise<string>} its id, or nothing */
async function editFeed(host, feed) {
  const { h, fill, button, textField } = host;
  let saved = '';
  const address = textField({ label: t('Address'), help: t('Look for “OPDS” in the help or the settings of the site. The address begins with https://'), value: feed?.url, first: !feed, inputMode: 'url', required: true, readOnly: !!feed });
  const name = textField({ label: t('Name'), help: feed ? '' : t('Leave this empty to use the name of the catalog.'), value: feed?.name, first: !!feed, maxLength: 100, autocapitalize: 'sentences' });
  const user = textField({ label: t('Your name there'), value: feed?.user, maxLength: 200 });
  const password = textField({ label: t('Password'), help: feed?.user ? t('Leave this empty to keep the one you saved.') : t('Veil keeps it encrypted and only sends it to this site.'), type: 'password', maxLength: 500 });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const go = button({ label: feed ? t('Save') : t('Add'), type: 'submit', kind: 'primary' });
  const dialog = host.openDialog({ title: feed ? t('Change this catalog') : t('Add a catalog'), content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
    event.preventDefault();
    go.disabled = true;
    fill(problem);
    try {
      saved = (await host.api('feed', { url: address.input.value, name: name.input.value, user: user.input.value, ...(password.input.value || !feed ? { password: password.input.value } : {}) })).id;
      dialog.close();
    } catch (error) { fill(problem, host.explain(error)); } finally { go.disabled = false; }
  } } }, address.element, name.element, h('details', { open: !!feed?.user }, h('summary', {}, t('The catalog asks for a name and password')), h('div', { class: 'stack fill fo-login' }, user.element, password.element)),
  problem, h('div', { class: 'dialog-actions' }, go))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return saved;
}

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createDiscover(host) {
  const { h, fill, icon, button } = host;
  const list = h('div', { class: 'stack fill' });
  const sites = h('div', { class: 'stack fill' });
  const finder = searchForm(host);
  finder.field.dataset.key = 'find';
  const element = h('div', { class: 'stack fill' }, list, sites);

  const add = async () => { const id = await editFeed(host); if (id) host.go(`feed/${id}`); };
  /** @param {Feed} feed */
  const menu = async feed => {
    const chosen = await host.choose(feed.name, [{ value: 'open', label: t('Open'), icon: 'compass' }, { value: 'edit', label: t('Change'), icon: 'pencil' }, { value: 'remove', label: t('Remove'), icon: 'trash', danger: true }]);
    if (chosen === 'open') { host.go(`feed/${feed.id}`); return; }
    if (chosen === 'edit') await editFeed(host, feed);
    else if (chosen === 'remove' && await host.ask({ title: t`Remove “${feed.name}”?`, text: t('What you added to your library stays there, and so do your downloads. Chapters that are not downloaded can no longer be read.'), confirm: t('Remove') })) await host.attempt(() => host.api('feed-remove', { id: feed.id }));
    if (chosen) await load();
  };
  /** @param {import('./extensions.js').Extension} extension */
  const siteMenu = async extension => {
    const chosen = await host.choose(extension.name, [{ value: 'open', label: t('Open'), icon: 'compass' }, { value: 'settings', label: t('Settings'), icon: 'settings' }, { value: 'remove', label: t('Remove'), icon: 'trash', danger: true }]);
    if (chosen === 'open') host.go(`site/${encodeURIComponent(extension.id)}`);
    else if (chosen === 'settings') await openOptions(host, extension);
    else if (chosen === 'remove' && await removeExtension(host, extension)) await load();
  };
  /** @param {import('./extensions.js').Overview} overview */
  const drawSites = ({ allowed, items }) => {
    const manage = button({ label: items.length ? t('Extensions') : t('Add extensions'), icon: 'puzzle', onClick: () => host.go('extensions') });
    manage.dataset.key = 'extensions';
    const allow = button({ label: t('Allow extensions'), icon: 'puzzle', onClick: async () => { if (await allowExtensions(host)) host.go('extensions'); } });
    allow.dataset.key = 'extensions';
    fill(sites, h('div', { class: 'row row-apart' }, h('h2', {}, t('Sites')), allowed ? manage : allow),
      (!allowed || !items.length) && h('p', { class: 'soft' }, t('Extensions teach Folio to read from other sites. They are made by other people, and Veil comes without any.')),
      allowed && items.filter(item => item.search).length > 1 && finder.element,
      allowed && h('ul', { class: 'fo-chapters' }, items.map(extension => h('li', { class: 'fo-chapter' },
        h('button', { type: 'button', class: 'fo-open', data: { key: `site-${extension.id}` }, on: { click: () => host.go(`site/${encodeURIComponent(extension.id)}`) } }, signOf(host, extension), h('span', { class: 'fo-text' }, h('strong', { class: 'any-name' }, extension.name), h('span', { class: 'soft small cut' }, languageNames(extension.languages)))),
        button({ label: t`More for ${extension.name}`, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void siteMenu(extension); } })))));
  };
  let run = 0;
  const load = async () => {
    const mine = run += 1;
    /** @type {[{ items: Feed[] }, import('./extensions.js').Overview]} */
    const [{ items: feeds }, overview] = await Promise.all([host.api('feeds'), host.api('extensions')]);
    if (mine !== run) return;
    const active = document.activeElement;
    const key = active === document.body ? 'first' : active instanceof HTMLElement && element.contains(active) ? active.dataset.key || 'first' : '';
    if (!feeds.length && overview.items.length) {
      const adding = button({ label: t('Add a catalog'), icon: 'plus', onClick: () => { void add(); } });
      adding.dataset.key = 'add';
      fill(list, h('div', { class: 'row row-apart' }, h('h2', {}, t('Catalogs')), adding), h('p', { class: 'soft' }, t('Many libraries, publishers and servers for books offer a catalog (OPDS). Add its address to look around, read and download.')));
    } else if (!feeds.length) {
      fill(list, host.emptyState({ icon: 'compass', title: t('Read from the internet'), text: t('Many libraries, publishers and servers for books offer a catalog (OPDS). Add its address to look around, read and download. Folio comes without any catalog.'), action: { label: t('Add a catalog'), icon: 'plus', run: () => { void add(); } } }));
    } else {
      fill(list, h('div', { class: 'row row-apart' }, h('h2', {}, t('Catalogs')), button({ label: t('Add a catalog'), icon: 'plus', onClick: () => { void add(); } })),
        h('ul', { class: 'fo-chapters' }, feeds.map((feed, index) => h('li', { class: 'fo-chapter' },
          h('button', { type: 'button', class: 'fo-open', data: { key: feed.id, ...(index ? {} : { first: '' }) }, on: { click: () => host.go(`feed/${feed.id}`) } }, icon('rss'), h('span', { class: 'fo-text' }, h('strong', { class: 'any-name' }, feed.name), h('span', { class: 'soft small cut' }, feed.host))),
          button({ label: t`More for ${feed.name}`, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void menu(feed); } })))));
    }
    drawSites(overview);
    if (key) /** @type {HTMLElement | null} */ (element.querySelector(`[data-key="${CSS.escape(key)}"]`) || element.querySelector('[data-first], .fo-open'))?.focus({ preventScroll: true });
  };
  return { element, show: load, changed: () => { load().catch(() => {}); } };
}
