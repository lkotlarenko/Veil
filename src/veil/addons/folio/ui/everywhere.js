/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One search on all sites at once. Each site appears as soon as it has answered.

import { many, t } from '../../kit/i18n.js';
import { LEVELS, languageName, signOf } from './extensions.js';
import { workRow } from './parts.js';

const KEY = 'veil-folio-everywhere';

/** @typedef {{ id: string, name: string, works: import('./parts.js').Work[], more: boolean, problem: string }} Answer */

/** The field with which a search begins. @param {import('./parts.js').Host} host */
export function searchForm(host) {
  const { h, button } = host;
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Search all sites'), 'aria-label': t('Search all sites'), autocomplete: 'off', enterKeyHint: 'search', maxLength: 300, data: { search: '' } });
  const element = h('form', { class: 'row fo-find', on: { submit: (/** @type {SubmitEvent} */ event) => {
    event.preventDefault();
    const words = field.value.trim();
    if (words) host.go(`everywhere/${encodeURIComponent(words)}`); else field.focus();
  } } }, host.searchBox(field, 'grow'), button({ label: t('Search'), type: 'submit' }));
  return { element, field };
}

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createEverywhere(host) {
  const { h, fill, icon, button } = host;
  /** Without a level, Veil asks the mildest sites that somebody has. */
  const choice = { language: '', level: '' };
  // Up to Veil 2.9.0, ‘level’ was kept there without anybody having chosen it.
  try { const saved = JSON.parse(host.memory.getItem(KEY) || '{}'); choice.language = String(saved.language || ''); if (LEVELS.some(([key]) => key === saved.sites)) choice.level = saved.sites; } catch { /* Then the usual choice stays. */ }
  /** @type {import('./extensions.js').Extension[]} */
  let sites = [];
  let shown = '';
  let words = '';
  let run = 0;
  /** @type {import('../../../web/static/kit/events.js').Job | null} */
  let job = null;
  let unfollow = () => {};

  const { element: form, field } = searchForm(host);
  form.addEventListener('submit', () => { if (field.value.trim() === words) void search(); }); // The same words again.
  const status = h('p', { class: 'grow', role: 'status' });
  const bar = h('progress', { class: 'progress', max: 1, value: 0, 'aria-label': t('Sites that have answered') });
  const stop = button({ label: t('Stop'), icon: 'x', onClick: () => { if (job) void host.stopJob(job); } });
  const working = h('div', { class: 'stack stack-tight fill' }, h('div', { class: 'row row-apart' }, status, stop), bar);
  const found = h('div', { class: 'stack fill' });
  const quiet = h('div', { class: 'stack fill' });

  const again = () => {
    try { host.memory.setItem(KEY, JSON.stringify({ language: choice.language, sites: choice.level })); } catch { /* A private window may refuse. */ }
    void search();
  };
  const language = button({ label: t('All languages'), icon: 'funnel', onClick: async () => {
    const codes = [...new Set(sites.flatMap(site => site.languages))].map(code => ({ value: code, label: languageName(code) })).sort((a, b) => a.label.localeCompare(b.label));
    const chosen = await host.choose(t('Language'), [{ value: '', label: t('All languages'), icon: 'globe' }, ...codes]);
    if (chosen === undefined || chosen === choice.language) return;
    choice.language = chosen;
    drawLanguage();
    again();
  } });
  const drawLanguage = () => fill(language, icon('funnel'), choice.language ? languageName(choice.language) : t('All languages'));
  const level = h('div', { class: 'fill' });
  let drawn = '-';
  const drawLevel = (/** @type {string} */ value) => {
    if (value === drawn) return; // Otherwise a button that somebody has just pressed would lose the focus.
    drawn = value;
    fill(level, host.choiceField({ label: t('Sites to ask'), options: LEVELS, value, onChange: next => { drawn = choice.level = next; again(); } }));
  };
  const element = h('div', { class: 'stack fill' }, h('h1', { tabIndex: -1 }, t('Search all sites')), h('div', { class: 'fo-tools' }, form, language), level, working, found, quiet);
  working.hidden = true;

  /** @type {Answer[]} */
  let answers = [];
  /** @param {Answer} answer */
  const section = answer => {
    const site = sites.find(one => one.id === answer.id);
    return h('section', { class: 'stack stack-tight fill', 'aria-label': answer.name }, h('div', { class: 'row row-apart' }, h('h2', { class: 'row any-name' }, site && signOf(host, site), answer.name),
      button({ label: t('Show all'), icon: 'chevron-right', kind: 'quiet', about: answer.name, onClick: () => host.go(`site/${encodeURIComponent(answer.id)}/find/${encodeURIComponent(words)}/`) })), workRow(host, answer.works));
  };
  /** Sites without a result stay in one calm list below the others. */
  const drawQuiet = () => {
    const none = answers.filter(answer => !answer.problem && !answer.works.length);
    const failed = answers.filter(answer => answer.problem);
    const open = !!quiet.querySelector('details[open]');
    fill(quiet, none.length > 0 && h('p', { class: 'soft small any-name' }, t`Nothing found on: ${none.map(answer => answer.name).join(', ')}`),
      failed.length > 0 && h('details', { open }, h('summary', {}, many(failed.length, '{n} site did not answer', '{n} sites did not respond')), h('ul', { class: 'list' }, failed.map(answer => h('li', {}, h('span', { class: 'fo-text grow' }, h('strong', { class: 'any-name' }, answer.name), h('span', { class: 'soft small' }, answer.problem)))))));
  };

  const search = async () => {
    const mine = run += 1;
    unfollow();
    const before = job;
    job = null;
    if (before && ['queued', 'running'].includes(before.state)) void host.stopJob(before);
    answers = [];
    fill(found);
    fill(quiet);
    working.hidden = false;
    stop.hidden = false;
    bar.hidden = false;
    bar.value = 0;
    if (choice.level) drawLevel(choice.level);
    fill(status, t('The sites are asked …'));
    try {
      if (!sites.length) sites = (await host.api('extensions')).items;
      const started = await host.api('everywhere', { words, language: choice.language, ...(choice.level ? { level: Number(choice.level) } : {}) });
      if (mine !== run) { void host.stopJob(started.job); return; }
      job = started.job;
      if (!choice.level) drawLevel(String(started.level));
      const more = started.stricter ? ` ${many(started.stricter, '{n} site with content for adults was not asked.', '{n} sites with content for adults were not asked.')}` : '';
      const note = more + (started.left_out ? ` ${many(started.left_out, '{n} site was left out. Choose a language to ask fewer.', '{n} sites were left out. Choose a language to ask fewer.')}` : '');
      let loading = Promise.resolve();
      const load = async () => {
        const { items } = await host.api(`everywhere/${started.job.id}?from=${answers.length}`);
        if (mine !== run) return;
        answers.push(...items);
        found.append(...items.filter((/** @type {Answer} */ item) => item.works.length).map(section));
        if (items.length) drawQuiet();
      };
      const finish = (/** @type {string} */ state, /** @type {string} */ error) => {
        if (mine !== run) return;
        const works = answers.reduce((sum, answer) => sum + answer.works.length, 0);
        const good = answers.filter(answer => answer.works.length).length;
        const text = works ? t`${many(works, '{n} work', '{n} works')} on ${many(good, '{n} site', '{n} sites')}.` : t('Nothing was found. Try fewer words, or other sites.');
        fill(status, state === 'cancelled' ? t`Stopped. ${works ? text : ''}` : state === 'succeeded' ? text + note : error || t('Something went wrong. Please try again.'));
        const focused = document.activeElement === stop;
        stop.hidden = bar.hidden = true;
        if (focused) (/** @type {HTMLElement | null} */ (found.querySelector('button')) || field).focus();
      };
      unfollow = host.watchJob(started.job, now => {
        if (mine !== run) return;
        job = now;
        const over = !['queued', 'running'].includes(now.state);
        if (now.total) bar.value = now.done / now.total;
        if (!over) fill(status, now.patient ? t('This waits until the computer has time.') : t`${now.done} of ${many(now.total, '{n} site', '{n} sites')} answered.`);
        // One after another, so that no answer is drawn twice.
        loading = loading.then(async () => { if (now.done > answers.length || over) await load(); if (over) finish(now.state, now.error); }).catch(error => { if (mine === run) fill(status, host.explain(error)); });
        if (over) unfollow();
      });
    } catch (error) {
      if (mine !== run) return;
      stop.hidden = bar.hidden = true;
      fill(status, host.explain(error));
      if (/** @type {{ code?: string }} */ (error).code === 'none_fits') fill(found, h('div', {}, button({ label: t('Ask all my sites'), icon: 'globe', kind: 'primary', onClick: () => { choice.language = ''; choice.level = '2'; drawLanguage(); again(); } })));
    }
  };

  drawLanguage();
  drawLevel(choice.level);
  return { element, show: async (_number, path) => {
    if (path === shown) return; // Somebody comes back from a work.
    shown = path;
    try { words = decodeURIComponent(path.split('/')[0]).trim(); } catch { words = ''; }
    field.value = words;
    sites = [];
    if (words) await search(); else field.focus();
  } };
}
