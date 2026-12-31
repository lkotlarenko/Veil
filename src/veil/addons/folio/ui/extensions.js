/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Extensions for sites: where they come from, installing, updating and removing them.

import { LOCALE, many, t } from '../../kit/i18n.js';

/**
 * @typedef {import('./parts.js').Host} Host
 * @typedef {{ id: string, name: string, version: number, languages: string[], rating: number, repository: string, pictured: boolean, search?: boolean }} Extension
 * @typedef {Extension & { state: 'new' | 'update' | 'here', problem: string, other_names: string[] }} Offer
 * @typedef {{ allowed: boolean, ready: boolean, items: Extension[], repositories: { id: string, name: string, url: string }[] }} Overview
 */

/** A repository can have thousands of extensions. So many are drawn at once. */
const PART = 60;
const KEY = 'veil-folio-extensions';
const RATINGS = ['', t('Some of it is for adults'), t('For adults')];
/** @type {[string, string][]} */
export const LEVELS = [['0', t('All ages')], ['1', t('Some for adults')], ['2', t('Everything')]];

/** What a language is called. @param {string} code */
export function languageName(code) {
  if (['multi', 'all', 'mul'].includes(code.toLowerCase())) return t('Many languages');
  try { return new Intl.DisplayNames(LOCALE, { type: 'language' }).of(code.replace('_', '-')) || code; } catch { return code; }
}
/** @param {string[]} codes */
export const languageNames = codes => (codes.length > 4 ? many(codes.length, '{n} language', '{n} languages') : codes.map(languageName).join(', '));

/** The small picture of an extension. @param {Host} host @param {Extension} extension */
export function signOf({ h, icon, url }, { id, repository, pictured }) {
  const picture = pictured && h('img', { src: url('icon', { id, repository }), alt: '', loading: 'lazy', on: { error: () => { if (picture) picture.remove(); } } });
  return h('span', { class: 'fo-sign' }, icon('puzzle'), picture);
}

/** Explain extensions and let somebody turn them on. @param {Host} host */
export async function allowExtensions(host) {
  const agreed = await host.ask({
    title: t('Allow extensions?'), confirm: t('Allow'),
    text: t('Extensions are small programs by other people. Veil runs them locked in: they cannot see your files, your network or other extensions. They can still show you anything from the sites they are made for. Only add repositories you trust.'),
  });
  return agreed && host.attempt(() => host.saveSettings({ extensions: true }));
}

/** @param {Host} host @param {Extension} extension */
export async function removeExtension(host, { id, name }) {
  const sure = await host.ask({ title: t`Remove “${name}”?`, text: t('Its settings and its login are deleted. Your library and your downloads stay. What is not downloaded cannot be read until you add it again.'), confirm: t('Remove') });
  return sure && host.attempt(() => host.api('uninstall', { id }));
}

/** @param {Host} host @returns {import('./parts.js').View} */
export function createExtensions(host) {
  const { h, fill, icon, button } = host;
  /** @type {Overview | null} */
  let state = null;
  /** @type {Offer[]} */
  let offers = [];
  /** @type {{ name: string, error: string }[]} */
  let problems = [];
  let shown = PART;
  let run = 0;
  /** What is being installed now. @type {Set<string>} */
  const busy = new Set();
  const choice = { words: '', language: '', level: '0' };
  try { const saved = JSON.parse(host.memory.getItem(KEY) || '{}'); choice.language = String(saved.language || ''); if (LEVELS.some(([key]) => key === saved.level)) choice.level = saved.level; } catch { /* Then the usual choice stays. */ }
  const remember = () => { try { host.memory.setItem(KEY, JSON.stringify({ language: choice.language, level: choice.level })); } catch { /* A private window may refuse. */ } };

  const status = h('p', { class: 'soft small', role: 'status' });
  const top = h('div', { class: 'stack fill' });
  const list = h('div', { class: 'stack fill' });
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Find an extension'), 'aria-label': t('Find an extension'), autocomplete: 'off', enterKeyHint: 'search', data: { search: '' }, on: { input: () => { choice.words = field.value.trim().toLowerCase(); shown = PART; drawOffers(); } } });
  const languageButton = button({ label: t('All languages'), icon: 'funnel', onClick: async () => {
    const codes = [...new Set(offers.flatMap(offer => offer.languages))].map(code => ({ code, name: languageName(code) })).sort((a, b) => a.name.localeCompare(b.name));
    const chosen = await host.choose(t('Language'), [{ value: '', label: t('All languages'), icon: 'globe' }, ...codes.map(({ code, name }) => ({ value: code, label: name, note: many(offers.filter(offer => offer.languages.includes(code)).length, '{n} extension', '{n} extensions') }))], choice.language);
    if (chosen === undefined) return;
    choice.language = chosen;
    shown = PART;
    remember();
    drawOffers();
    languageButton.focus();
  } });
  const level = host.choiceField({ label: t('Show extensions'), options: LEVELS, value: choice.level, onChange: value => { choice.level = value; shown = PART; remember(); drawOffers(); } });
  const tools = h('div', { class: 'stack fill', hidden: true }, h('div', { class: 'fo-tools' }, h('div', { class: 'search' }, icon('search'), field), languageButton), level);
  const element = h('div', { class: 'stack fill' }, h('h1', { tabIndex: -1 }, t('Extensions')), h('p', { class: 'soft' }, t('An extension teaches Folio to read from one site. Extensions for the apps Aidoku and Rakuyomi work. Veil has none of its own and recommends none.')), top, status, tools, list);

  const addRepository = async () => {
    /** @type {{ name: string, text: string }[]} */
    let problems = [];
    const added = await host.askText({ title: t('Add a repository'), label: t('Address'), multiline: true, help: t('The people who make extensions publish this address. Lists for Aidoku and for Rakuyomi both work. You can paste several addresses at once, one in each line, or the settings of Rakuyomi.'), confirm: t('Add'), maxLength: 20_000 }, async url => { ({ problems } = await host.api('repository', { url })); });
    if (!added) return;
    await load(false, true);
    if (problems.length) {
      const dialog = host.openDialog({ title: t('Not every repository could be added'), content: [h('ul', { class: 'list' }, problems.map(({ name, text }) => h('li', {}, h('span', { class: 'fo-text grow' }, h('strong', { class: 'any-name' }, name), h('span', { class: 'soft small' }, text)))))] });
      await dialog.closed;
    }
  };
  /** @param {{ id: string, name: string }} repository */
  const removeRepository = async ({ id, name }) => {
    if (await host.ask({ title: t`Remove “${name}”?`, text: t('Extensions that you installed from it stay, but get no more updates.'), confirm: t('Remove') }) && await host.attempt(() => host.api('repository-remove', { id }))) await load();
  };

  /** @param {Record<string, unknown>} wanted @param {string[]} ids */
  const install = (wanted, ids) => host.attempt(async () => {
    const { job } = await host.api('install', wanted);
    ids.forEach(id => busy.add(id));
    fill(status, t('Installing…'));
    drawOffers();
    const stop = host.watchJob(job, now => {
      if (now.state === 'running' && now.current) fill(status, t`Installing ${now.current}…`);
      if (!['succeeded', 'failed', 'cancelled', 'interrupted'].includes(now.state)) return;
      stop();
      ids.forEach(id => busy.delete(id));
      fill(status);
      const result = /** @type {{ names: string[], failures: { name: string, error: string }[] }} */ (/** @type {unknown} */ (now.result));
      if (now.state === 'failed') host.toast(now.error || t('The extension could not be installed.'), { problem: true });
      else if (now.state === 'succeeded') host.toast(result.failures.length ? `${result.failures[0].name}: ${result.failures[0].error}` : t`${result.names.length === 1 ? result.names[0] : many(result.names.length, '{n} extension', '{n} extensions')} is ready to use.`, { problem: result.failures.length > 0 });
      void load();
    });
  });
  const addFile = async () => {
    const go = button({ label: t('Install'), icon: 'plus', kind: 'primary', disabled: true, onClick: () => { const files = chosen.files(); dialog.close(); void install({ files: files.map(file => file.ref) }, []); } });
    const chosen = host.fileField({ kinds: ['extension'], changed: files => { go.disabled = !files.length; } });
    const dialog = host.openDialog({ title: t('Install from a file'), content: [h('p', { class: 'soft' }, t('Choose a file that ends with .aix. It gets no updates until its repository is added too.')), chosen.element, h('div', { class: 'dialog-actions' }, go)] });
    dialog.body.classList.add('fill');
    void chosen.load();
    await dialog.closed;
  };

  /** @param {Offer} offer */
  const row = offer => {
    const { id, name, version, languages, rating, problem, repository, state: now } = offer;
    const working = busy.has(id);
    const label = now === 'new' ? t('Install') : now === 'update' ? t('Update') : t('Remove');
    const act = button({ label: `${label} ${name}`, icon: working ? 'loader-circle' : now === 'new' ? 'download' : now === 'update' ? 'refresh-cw' : 'trash', kind: now === 'here' ? 'quiet' : '', disabled: working || (!!problem && now !== 'here'), onClick: () => {
      if (now === 'here') void removeExtension(host, offer).then(done => { if (done) void load(); }); else void install({ offers: [{ repository, id }] }, [id]);
    } });
    act.setAttribute('aria-label', `${label} ${name}`);
    act.dataset.key = id;
    fill(act, icon(working ? 'loader-circle' : now === 'new' ? 'download' : now === 'update' ? 'refresh-cw' : 'trash', working ? 'spinner' : ''), label);
    return h('li', { class: 'fo-chapter fo-offer' }, signOf(host, offer), h('span', { class: 'fo-text grow' }, h('strong', { class: 'any-name' }, name),
      h('span', { class: `small ${problem ? 'problem' : 'soft'}` }, problem || [languageNames(languages), t`Version ${version}`, RATINGS[rating], now === 'here' && t('Installed')].filter(Boolean).join(' · '))), act);
  };
  const drawOffers = () => {
    const active = document.activeElement instanceof HTMLElement && list.contains(document.activeElement) ? document.activeElement.dataset.key : '';
    const fitting = offers.filter(offer => offer.state !== 'new' || (offer.rating <= Number(choice.level) && (!choice.language || offer.languages.includes(choice.language))))
      .filter(({ name, id, other_names: others }) => [name, id, ...others].some(text => text.toLowerCase().includes(choice.words)));
    const updates = fitting.filter(offer => offer.state === 'update');
    const rest = fitting.filter(offer => offer.state !== 'update');
    fill(languageButton, icon('funnel'), choice.language ? languageName(choice.language) : t('All languages'));
    const waiting = updates.filter(offer => !offer.problem && !busy.has(offer.id));
    fill(list,
      updates.length > 0 && [h('div', { class: 'row row-apart' }, h('h2', {}, t('Updates')), waiting.length > 1 && button({ label: t('Update all'), icon: 'refresh-cw', onClick: () => { void install({ offers: waiting.map(({ id, repository }) => ({ id, repository })) }, waiting.map(({ id }) => id)); } })), h('ul', { class: 'fo-chapters' }, updates.map(row))],
      offers.length > 0 && h('h2', {}, t('All extensions')), offers.length > 0 && h('p', { class: 'soft small', role: 'status' }, rest.length ? many(rest.length, '{n} extension', '{n} extensions') : t('Nothing matches. Try another word, language or group.')),
      h('ul', { class: 'fo-chapters' }, rest.slice(0, shown).map(row)),
      rest.length > shown && h('div', {}, button({ label: t('Show more'), icon: 'chevron-down', onClick: () => {
        const from = shown;
        shown += PART;
        drawOffers();
        /** @type {HTMLElement | null} */ (list.querySelector(`[data-key="${CSS.escape(rest[from].id)}"]`))?.focus();
      } })));
    if (active) /** @type {HTMLElement | null} */ (list.querySelector(`[data-key="${CSS.escape(active)}"]:not(:disabled)`))?.focus({ preventScroll: true });
  };

  const drawTop = async () => {
    if (!state) return;
    const { allowed, ready, repositories } = state;
    if (!allowed) {
      fill(top, host.emptyState({ icon: 'puzzle', title: t('Extensions are off'), text: t('Turn them on to read from sites. You can turn them off again in the settings of Folio.'), action: { label: t('Allow extensions'), icon: 'check', run: () => { void allowExtensions(host).then(() => load()); } } }));
      return;
    }
    const setup = ready ? null : await host.setupCard(t('Extensions run in Deno, a free program that keeps them locked in.'), () => { void load(); });
    fill(top, setup,
      h('div', { class: 'row row-apart' }, h('h2', {}, t('Repositories')), h('div', { class: 'row' }, button({ label: t('Add a repository'), icon: 'plus', first: ready, onClick: () => { void addRepository(); } }), ready && button({ label: t('From a file'), icon: 'folder-open', onClick: () => { void addFile(); } }))),
      repositories.length ? h('ul', { class: 'list' }, repositories.map(repository => h('li', {}, icon('library'), h('span', { class: 'fo-text grow' }, h('strong', { class: 'any-name' }, repository.name), h('span', { class: 'soft small cut' }, repository.url)),
        button({ label: t`Remove ${repository.name}`, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { void removeRepository(repository); } })))) : h('p', { class: 'soft' }, t('Add the address of a repository to see its extensions here.')),
      repositories.length > 0 && h('div', {}, button({ label: t('Check for updates'), icon: 'refresh-cw', kind: 'quiet', onClick: () => { void load(true); } })),
      problems.map(({ name, error }) => h('p', { class: 'problem' }, `${name}: ${error}`)));
  };
  /** @param {boolean} [fresh] whether to ask the repositories again @param {boolean} [added] */
  const load = async (fresh = false, added = false) => {
    const mine = run += 1;
    const now = await host.api('extensions');
    if (mine !== run) return;
    state = now;
    if (now.allowed && now.repositories.length) {
      if (!offers.length || fresh || added) fill(status, t('Asking the repositories…'));
      try {
        const found = await host.api(fresh ? 'offers?fresh=1' : 'offers');
        if (mine !== run) return;
        ({ items: offers, problems } = found);
        if (fresh && !problems.length) host.toast(offers.some(offer => offer.state === 'update') ? t('There are updates.') : t('Everything is up to date.'));
      } catch (error) { problems = [{ name: t('Repositories'), error: host.explain(error) }]; }
      if (!busy.size) fill(status);
    } else {
      problems = [];
      // Extensions from files are here too.
      offers = now.allowed ? now.items.map((/** @type {Extension} */ item) => ({ ...item, state: 'here', problem: '', other_names: [] })) : [];
    }
    tools.hidden = !offers.length || !now.repositories.length;
    const lost = element.contains(document.activeElement) || document.activeElement === document.body;
    await drawTop();
    drawOffers();
    if (lost && (document.activeElement === document.body || !document.activeElement)) /** @type {HTMLElement | null} */ (element.querySelector('[data-first]') || element.querySelector('button'))?.focus({ preventScroll: true });
  };
  return { element, show: () => load(), changed: () => { load().catch(() => {}); } };
}
