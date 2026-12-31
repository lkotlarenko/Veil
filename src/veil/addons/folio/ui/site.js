/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One site, seen through its extension: its start page, its lists and its search.

import { t } from '../../kit/i18n.js';
import { chooseFilters } from './filters.js';
import { openOptions } from './options.js';
import { openSession, passCheck } from './session.js';
import { workRow } from './parts.js';
import { createResults } from './results.js';

/**
 * @typedef {{ id: string, name: string, url: string, home: boolean, search: boolean, settings: boolean, hides_filters: boolean, listings: { id: string, name: string }[], filters: import('./filters.js').Filter[] }} Site
 * @typedef {{ title: string, listing?: string, url?: string, filters?: import('./filters.js').Chosen[] }} Link
 * @typedef {{ title: string, text: string, works: import('./parts.js').Work[], links: Link[], listing: string, numbered: boolean }} Section
 */

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createSite(host) {
  const { h, fill, icon, button } = host;
  /** @type {Site | null} */
  let site = null;
  /** What is shown, as in the address: ``id``, ``id/list/name`` or ``id/find/words/filters``. */
  let shown = '';
  let run = 0;
  let page = 1;
  /** @type {import('./filters.js').Chosen[]} */
  let filters = [];
  /** @type {Record<string, unknown>} */
  let wanted = {};

  const results = createResults(host, t('Works'), async () => {
    const found = await host.api('browse', { ...wanted, page: page + 1 });
    page += 1;
    results.show(found.works, true, found.more);
  });
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Search on this site'), 'aria-label': t('Search on this site'), autocomplete: 'off', enterKeyHint: 'search', data: { search: '' } });
  /** @param {import('./filters.js').Chosen[]} chosen */
  const find = chosen => { if (site) go(`find/${encodeURIComponent(field.value.trim())}/${chosen.length ? encodeURIComponent(JSON.stringify(chosen)) : ''}`); };
  /** @param {string} rest */
  const go = rest => { if (site) host.go(`site/${encodeURIComponent(site.id)}${rest ? `/${rest}` : ''}`); };
  const filterButton = button({ label: t('Filters'), icon: 'funnel', onClick: async () => {
    if (!site) return;
    const chosen = await chooseFilters(host, site.filters, filters);
    if (chosen) find(chosen);
  } });
  const finder = h('form', { class: 'row fo-find', on: { submit: (/** @type {SubmitEvent} */ event) => { event.preventDefault(); find(filters); } } }, h('div', { class: 'search grow' }, icon('search'), field), button({ label: t('Search'), type: 'submit' }));
  const title = h('h1', { tabIndex: -1 });
  const web = h('a', { class: 'button quiet', target: '_blank', rel: 'noopener noreferrer' }, icon('external-link'), t('Web page'));
  /** @param {typeof openOptions} open */
  const change = async open => {
    const id = decodeURIComponent(shown.split('/')[0]);
    if (!id || !await open(host, site || { id, name: t('this site') })) return;
    const path = shown;
    shown = '';
    site = null; // Another language can mean other lists and filters.
    await view.show(0, path);
    settings.focus();
  };
  const settings = button({ label: t('Settings of this site'), icon: 'settings', iconOnly: true, kind: 'quiet', onClick: () => { void change(openOptions); } });
  const tabs = h('div', { class: 'choice', role: 'group', 'aria-label': t('Lists of this site') });
  const message = h('div');
  const sections = h('div', { class: 'stack fill' });
  const element = h('div', { class: 'stack fill' }, h('div', { class: 'row row-apart' }, title, h('div', { class: 'row' }, web, settings)), finder, h('div', { class: 'row' }, tabs, filterButton), message, sections, results.element);

  /** @param {Section} section */
  const drawSection = section => h('section', { class: 'stack stack-tight fill', 'aria-label': section.title || t('Works') },
    (section.title || section.listing) && h('div', { class: 'row row-apart' }, h('h2', {}, section.title), section.listing && button({ label: t('Show all'), icon: 'chevron-right', kind: 'quiet', onClick: () => go(`list/${encodeURIComponent(section.listing)}`) })),
    section.text && h('p', { class: 'soft small' }, section.text),
    section.works.length > 0 && workRow(host, section.works, section.numbered),
    section.links.length > 0 && h('div', { class: 'chips' }, section.links.map(link => (link.url ? h('a', { class: 'chip', href: link.url, target: '_blank', rel: 'noopener noreferrer' }, link.title, icon('external-link'))
      : h('button', { type: 'button', class: 'chip', on: { click: () => { if (link.listing) go(`list/${encodeURIComponent(link.listing)}`); else { field.value = ''; find(link.filters || []); } } } }, link.title)))));

  /** @param {string} chosen the list, or nothing for the start page @param {boolean} searching */
  const drawHead = (chosen, searching) => {
    if (!site) return;
    title.textContent = site.name;
    web.href = site.url;
    web.hidden = !site.url;
    settings.hidden = false;
    finder.hidden = !site.search;
    filterButton.hidden = !site.search || !site.filters.length;
    fill(filterButton, icon('funnel'), filters.length ? t`Filters (${filters.length})` : t('Filters'));
    /** @type {[string, string][]} */
    const all = [...(site.home ? [/** @type {[string, string]} */ (['', t('Start')])] : site.search ? [/** @type {[string, string]} */ (['', t('All')])] : []), ...site.listings.map(({ id, name }) => /** @type {[string, string]} */ ([`list/${encodeURIComponent(id)}`, name || id]))];
    tabs.hidden = all.length < 2;
    fill(tabs, all.map(([path, name]) => h('button', { type: 'button', 'aria-current': !searching && path === chosen ? 'page' : null, on: { click: () => go(path) } }, name)));
  };

  /** @type {import('./parts.js').View} */
  const view = {
    element,
    show: async (_number, path) => {
      if (path === shown && site) return;
      const mine = run += 1;
      const [name, kind = '', first = '', second = ''] = path.split('/');
      const id = decodeURIComponent(name);
      if (site?.id !== id) { site = null; title.textContent = ''; tabs.hidden = filterButton.hidden = finder.hidden = web.hidden = settings.hidden = true; }
      shown = path;
      filters = [];
      if (second) try { const read = JSON.parse(decodeURIComponent(second)); if (Array.isArray(read)) filters = read; } catch { /* Somebody changed the address. */ }
      fill(sections);
      results.show([], false, false);
      host.showLoading(message);
      try {
        const about = site || await host.api(`site?${new URLSearchParams({ id })}`);
        if (mine !== run) return;
        site = /** @type {Site} */ (about);
        const list = kind === 'list' ? decodeURIComponent(first) : !kind && !site.home && !site.search ? site.listings[0]?.id || '' : '';
        field.value = kind === 'find' ? decodeURIComponent(first) : '';
        drawHead(list ? `list/${encodeURIComponent(list)}` : '', kind === 'find');
        if (!kind && site.home) {
          /** @type {Section[]} */
          const found = (await host.api(`home?${new URLSearchParams({ id })}`)).sections;
          if (mine !== run) return;
          fill(sections, found.map(drawSection));
          fill(message, !found.length && h('p', { class: 'soft' }, t('The start page of this site is empty now.')));
        } else {
          wanted = { id, ...(list ? { listing: list } : { words: field.value, filters }) };
          page = 1;
          const found = await host.api('browse', wanted);
          if (mine !== run) return;
          results.show(found.works, false, found.more);
          fill(message, !found.works.length && h('p', { class: 'soft' }, kind === 'find' ? t('Nothing was found. Try another word or fewer filters.') : t('There is nothing here.')));
        }
      } catch (error) {
        if (mine !== run) return;
        const again = { label: t('Try again'), icon: 'refresh-cw', run: () => { shown = ''; void view.show(0, path); } };
        const check = /** @type {{ code?: string }} */ (error).code === 'browser_check';
        fill(message, check ? host.emptyState({ icon: 'shield-check', title: t('This site checks your browser'), text: host.explain(error), action: { label: t('Pass the check'), icon: 'shield-check', run: () => { void change(passCheck); } } })
          : host.emptyState({ icon: 'triangle-exclamation-point', title: t('This did not work'), text: host.explain(error), action: again }),
        check && h('div', { class: 'fo-session' }, button({ label: again.label, icon: again.icon, kind: 'quiet', onClick: again.run }), button({ label: t('Enter cookies by hand'), icon: 'key-round', kind: 'quiet', onClick: () => { void change(openSession); } })));
      }
      if (document.activeElement === document.body || !document.activeElement?.isConnected) { if (results.count()) results.focus(); else (/** @type {HTMLElement | null} */ (message.querySelector('button') || sections.querySelector('button')) || title).focus(); }
    },
  };
  return view;
}
