/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Seek: one field, what was found, what was kept, and who is asked.

import { t } from '../../kit/i18n.js';
import { createEngines } from './engines.js';
import { createKept } from './kept.js';
import { askedOf, KINDS, pathOf, TIMES } from './parts.js';
import { createReader } from './reader.js';
import { askedEngines, createResults, instantCard } from './results.js';

/** @typedef {import('./parts.js').State} State @typedef {import('./parts.js').Asked} Asked */

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button, icon } = host;
  /** @type {State | null} */
  let state = null;
  /** @type {Asked} */
  let asked = { words: '', kind: 'web', since: '', lens: 0 };
  let secret = false; // A private search is not in the address, the history or the statistics.
  let shown = ''; // The search that is on the page, as a path.
  let page = 1;
  let turn = 0;

  const title = h('h1', { tabIndex: -1 }, host.addon.name);
  const field = h('input', { class: 'input', type: 'search', maxLength: 400, placeholder: t('Search the web'), 'aria-label': t('Search the web'), autocomplete: 'off', autocapitalize: 'off', enterkeyhint: 'search', data: { search: '' } });
  const form = h('form', { class: 'seek-form', role: 'search', on: { submit: (/** @type {SubmitEvent} */ event) => { event.preventDefault(); find(field.value); } } }, host.searchBox(field, 'grow'), button({ label: t('Search'), icon: 'search', iconOnly: true, type: 'submit', kind: 'primary' }));
  const kinds = h('nav', { class: 'choice seek-kinds', 'aria-label': t('What to look for') }, KINDS.map(([id, name, sign]) => h('button', { type: 'button', data: { kind: id }, on: { click: () => change({ kind: id }) } }, icon(sign), name)));
  const time = button({ label: TIMES[0][1], icon: 'clock', onClick: () => { void chooseTime(); } });
  const lensButton = button({ label: t('Search lens'), icon: 'aperture', onClick: () => { void chooseLens(); } });
  const secretButton = button({ label: t('Private'), icon: 'eye-off', pressed: false, onClick: () => { secret = !secret; secretButton.setAttribute('aria-pressed', String(secret)); host.toast(secret ? t('Nothing of this search is remembered now.') : t('Searches are normal again.')); if (shown) again(); } });
  const save = button({ label: t('Save this search'), icon: 'bookmark-plus', onClick: () => { void saveSearch(); } });
  const tools = h('div', { class: 'row seek-tools' }, time, lensButton, secretButton, save);
  const top = h('nav', { class: 'row', 'aria-label': t('More of Seek') }, h('a', { class: 'button quiet', href: `#/${host.addon.id}/kept` }, icon('bookmark'), t('Kept')), h('a', { class: 'button quiet', href: `#/${host.addon.id}/engines` }, icon('sliders-horizontal'), t('Search engines')));
  const status = h('p', { class: 'soft small', role: 'status' });
  const facts = h('div', { class: 'stack fill' });
  const message = h('div');
  const welcome = h('div', { class: 'stack fill' });

  const reload = () => live.reload();
  const reader = createReader(host, { keepers: () => state?.keepers || [], collections: () => state?.collections || [], onlyHere: site => find(`site:${site} ${asked.words.replace(/\bsite:\S+\s*/g, '')}`), changed: () => { void reload(); } });
  const results = createResults(host, { reader, rule: (site, rule) => { void setRule(site, rule); }, more: () => { void look(page + 1); } });
  const kept = createKept(host, { state: () => state, changed: () => { void reload(); } });
  const engines = createEngines(host, { state: () => state, changed: reload });
  const search = h('div', { class: 'stack fill' }, h('div', { class: 'stack fill seek-ask' }, form, kinds, tools), status, facts, message, results.element, welcome);
  const back = h('a', { class: 'button quiet', href: `#/${host.addon.id}` }, icon('arrow-left'), t('Back to the search'));
  const other = h('div', { class: 'stack fill', hidden: true });
  fill(host.root, h('div', { class: 'seek stack fill' }, h('div', { class: 'row row-apart' }, title, top), search, other));

  const drawWelcome = () => {
    if (!state || shown) { fill(welcome); return; }
    if (!state.ready) {
      fill(welcome, host.emptyState({ icon: 'compass', title: t('Whom should Veil ask?'), text: t('Seek asks the search engines that you choose, and nobody else. They see Veil, and not who you are or what device you have. It brings no engine of its own.'), action: { label: t('Add a search engine'), icon: 'plus', run: () => { void engines.add(); } }, ...(host.isOwner ? { also: { label: t('Connect a search service'), icon: 'cloud', run: () => { location.hash = '#/settings/services'; } } } : {}) }));
      return;
    }
    fill(welcome,
      state.saved.length > 0 && h('section', { class: 'stack fill' }, h('h2', {}, t('Saved searches')), h('div', { class: 'chips' }, state.saved.slice(0, 20).map(one => h('a', { class: 'pill', href: `#/${host.addon.id}/${pathOf(one)}` }, icon('bookmark'), h('span', { class: 'any-name' }, one.name))))),
      state.history.length > 0 && h('section', { class: 'stack fill' }, h('h2', {}, t('What you searched for')), h('div', { class: 'chips' }, state.history.slice(0, 8).map(one => h('a', { class: 'pill', href: `#/${host.addon.id}/${pathOf({ words: one.words, kind: one.kind, since: '', lens: 0 })}` }, icon('history'), h('span', { class: 'any-name' }, one.words))))));
  };
  const live = host.live(() => host.api('state'), (/** @type {State} */ next) => { state = next; drawTools(); drawWelcome(); kept.draw(); engines.draw(); });

  const drawTools = () => {
    for (const tab of /** @type {NodeListOf<HTMLElement>} */ (kinds.querySelectorAll('button'))) {
      if (tab.dataset.kind === asked.kind) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current');
      tab.hidden = !!state?.ready && !state.engines.some(one => one.on && one.kinds.includes(String(tab.dataset.kind))) && tab.dataset.kind !== asked.kind;
    }
    const lens = state?.lenses.find(one => one.id === asked.lens);
    label(time, TIMES.find(one => one[0] === asked.since)?.[1] || TIMES[0][1]);
    label(lensButton, lens?.name || t('Search lens'));
    lensButton.hidden = !state?.lenses.length;
    time.classList.toggle('on', !!asked.since);
    save.hidden = !asked.words || secret;
    kinds.hidden = tools.hidden = !!state && !state.ready;
  };
  /** @param {HTMLElement} element @param {string} text */
  const label = (element, text) => { const words = element.querySelector('span') || element.lastChild; if (words) words.textContent = text; };

  /** @param {string} words */
  const find = words => {
    const clean = words.trim();
    if (!clean) { field.focus(); return; }
    const own = /^!([a-z]+)$/i.exec(clean);
    const tool = own && host.tools().groups.flatMap(group => group.tools).find(one => one.open && one.id === own[1].toLowerCase());
    if (tool) { location.hash = `#/${tool.id}`; return; }
    asked = { ...asked, words: clean };
    again();
  };
  const change = (/** @type {Partial<Asked>} */ part) => { asked = { ...asked, ...part, words: field.value.trim() || asked.words }; drawTools(); if (asked.words) again(); else field.focus(); };
  const again = () => {
    const path = secret ? 'private' : pathOf(asked);
    if (location.hash === `#/${host.addon.id}/${path}`) void look(1); else host.go(path);
  };
  const chooseTime = async () => { const chosen = await host.choose(t('How old the results may be'), TIMES.map(([value, name]) => ({ value, label: name })), asked.since); if (chosen !== undefined) change({ since: chosen }); };
  const chooseLens = async () => { const chosen = await host.choose(t('Search lens'), [{ value: 0, label: t('None') }, ...(state?.lenses || []).map(one => ({ value: one.id, label: one.name }))], asked.lens); if (chosen !== undefined) change({ lens: chosen }); };
  const saveSearch = () => host.askText({ title: t('Save this search'), label: t('Name'), value: asked.words.slice(0, 60), confirm: t('Save'), maxLength: 60 }, async name => { await host.api('saved/add', { ...asked, name }); host.toast(t('The search is saved.')); await reload(); });
  /** @param {string} site @param {string} rule */
  const setRule = (site, rule) => host.attempt(async () => {
    await host.api('rule', { site, rule });
    if (rule === 'hide') {
      results.hide(site);
      host.toast(t`Veil never shows ${site} again.`, { action: { label: t('Undo'), run: () => { void setRule(site, 'none').then(() => look(1)); } } });
    } else { results.mark(site, rule); host.toast(rule === 'raise' ? t`${site} comes first from now on.` : t`There is no rule for ${site} any more.`); }
  });

  /** @param {number} number the page of results */
  const look = async number => {
    const mine = turn += 1;
    page = number;
    shown = secret ? 'private' : pathOf(asked);
    field.value = asked.words;
    drawTools();
    fill(welcome);
    if (number === 1) { results.clear(); fill(facts); host.showLoading(message); } else results.busy(true);
    fill(status, t('Searching …'));
    try {
      const reply = await host.api('search', { ...asked, page: number, private: secret });
      if (mine !== turn) return;
      fill(message);
      fill(status);
      if (reply.open) {
        fill(message, host.emptyState({ icon: 'external-link', title: reply.name, text: t('This shortcut opens another website.') }), h('div', { class: 'row' }, reader.outside(reply.open)));
        window.open(reply.open, '_blank', 'noopener,noreferrer');
        return;
      }
      const found = reply.results.map((/** @type {any} */ one) => ({ ...one, ref: `${reply.id}.${one.at}` }));
      if (asked.kind !== reply.kind) { asked = { ...asked, kind: reply.kind }; drawTools(); }
      const fresh = results.add(found, reply.kind, reply.more, number === 1);
      if (number === 1) {
        fill(facts, reply.instant && instantCard(host, reply.instant), reply.engines.length > 0 && askedEngines(host, reply.engines, reply.seconds, found.length, reply.kind));
        if (!found.length && !reply.instant) fill(message, host.emptyState({ icon: 'search', title: t('Nothing was found'), text: t('Try other or fewer words, or another search engine.') }));
        else if (document.activeElement === document.body) results.focus();
      } else if (!fresh) host.toast(t('There are no more results.'));
    } catch (error) {
      if (mine !== turn) return;
      fill(status);
      if (number > 1) host.toast(host.explain(error), { problem: true });
      else fill(message, host.emptyState({ icon: 'triangle-exclamation-point', title: t('This did not work'), text: host.explain(error), action: /** @type {any} */ (error).code === 'no_engine' ? { label: t('Search engines'), icon: 'sliders-horizontal', run: () => host.go('engines') } : { label: t('Try again'), icon: 'refresh-cw', run: () => { void look(1); } } }));
    } finally { if (mine === turn) results.busy(false); }
  };

  host.onKey({ '/': () => { field.focus(); field.select(); } });

  /** @param {string} path */
  const show = async path => {
    const place = /^(kept|engines)(?:\/(.+))?$/s.exec(path);
    search.hidden = !!place;
    other.hidden = !place;
    if (place) {
      fill(other, h('div', { class: 'row' }, back), place[1] === 'kept' ? kept.element : engines.element);
      await live.reload();
      if (place[1] === 'kept') await kept.open(decodeURIComponent(place[2] || ''));
      return;
    }
    const saved = /^saved\/(\d{1,9})$/.exec(path);
    if (saved) {
      await live.reload();
      const one = state?.saved.find(({ id }) => id === Number(saved[1]));
      if (one) { host.go(pathOf(one)); return; }
    }
    const wanted = askedOf(path);
    if (path === 'private' && asked.words) { if (shown !== 'private' || page) await Promise.all([look(1), live.reload()]); return; }
    if (wanted) {
      asked = wanted;
      const same = shown === pathOf(wanted) && results.all().length > 0;
      await Promise.all([same ? null : look(1), live.reload()]);
      return;
    }
    turn += 1;
    shown = '';
    asked = { ...asked, words: '' };
    field.value = '';
    results.clear();
    fill(facts); fill(message); fill(status);
    await live.reload();
    if (matchMedia('(hover: hover)').matches && state?.ready) field.focus();
  };
  return { show, settingsChanged: () => { if (shown) void look(1); } };
}
