/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Dialogs to add and manage sources.

import { t } from '../../kit/i18n.js';

/**
 * @typedef {import('./index.js').Source} Source
 * @param {import('./index.js').Host} host
 * @param {{ sources: () => Source[], changed: () => Promise<void> }} page
 */
export function sourceDialogs(host, { sources, changed }) {
  const { h, button, fill, explain, toast } = host;

  /** The fields for an account on the site. A saved key never comes back to the page. @param {{ user_id: string, has_key: boolean }} [saved] */
  const accessFields = saved => {
    const user = host.textField({ label: t('User ID or login name'), value: saved?.user_id || '', autocomplete: 'off', first: !!saved });
    const key = host.textField({ label: t('API key or token'), type: 'password', autocomplete: 'off', placeholder: saved?.has_key ? t('Key saved (leave blank to keep)') : '', help: t('You find both in your account on the site. Veil stores the key encrypted and never shows it again.') });
    return { elements: [user.element, key.element], value: () => ({ user_id: user.input.value.trim(), api_key: key.input.value.trim() }) };
  };

  const add = () => {
    const field = host.textField({ label: t('Addresses'), multiline: true, first: true, placeholder: 'https://', help: t('One address in each line, up to 32.') });
    const access = accessFields();
    const problem = h('p', { class: 'problem', role: 'alert' });
    const results = h('ul', { class: 'list', 'aria-live': 'polite' });
    const more = h('details', { class: 'fill' }, h('summary', {}, t('This site requires a key')), h('div', { class: 'stack fill' }, access.elements));
    const submit = button({ label: t('Add'), type: 'submit', kind: 'primary' });
    let stop = () => {};
    const dialog = host.openDialog({ title: t('Add sources'), content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {Event} */ event) => {
      event.preventDefault();
      submit.disabled = true;
      fill(problem);
      try {
        const { job } = await host.api('sources/add', { urls: field.input.value, ...access.value() });
        stop();
        stop = host.watchJob(job, job => {
          fill(results, (job.result?.results || []).map((/** @type {any} */ item) => h('li', {},
            host.icon(item.status === 'valid' ? 'check' : item.status === 'failed' ? 'triangle-exclamation-point' : 'loader-circle', ['valid', 'failed'].includes(item.status) ? '' : 'spinner'),
            h('div', { class: 'grow' }, h('p', { class: 'cut' }, item.url), h('p', { class: 'soft small' }, item.message)))));
          if (['queued', 'running'].includes(job.state)) return;
          stop();
          submit.disabled = false;
          if (job.error) fill(problem, job.error);
          if (job.result?.results?.some((/** @type {any} */ item) => item.needs_key)) more.open = true;
          if (job.result?.added) {
            void changed();
            if (job.result.added === job.result.results.length) { if (access.value().api_key) { more.open = false; toast(job.result.results[0].message); } else toast(job.result.added === 1 ? t`${job.result.results[0].alias} was added.` : t`${job.result.added} sources were added.`); dialog.close(); }
          }
        });
      } catch (error) { fill(problem, explain(error)); submit.disabled = false; }
    } } }, field.element, more, problem, results, h('div', { class: 'dialog-actions' }, submit))] });
    void dialog.closed.then(() => stop());
  };

  /** @param {Source} source */
  const edit = async source => {
    /** @type {{ user_id: string, has_key: boolean }} */
    let saved;
    try { saved = await host.api(`sources/access?id=${encodeURIComponent(source.id)}`); } catch (error) { toast(explain(error), { problem: true }); return; }
    const access = accessFields(saved);
    const name = host.textField({ label: t('Name'), value: source.alias, autocomplete: 'off' });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const state = h('p', { class: 'soft small', role: 'status' });
    const submit = button({ label: t('Save'), type: 'submit', kind: 'primary' });
    let stop = () => {};
    const done = async (/** @type {string} */ text) => { await changed(); dialog.close(); toast(text); };
    /** @param {Record<string, unknown>} values @param {string} text */
    const save = async (values, text) => {
      fill(problem);
      submit.disabled = true;
      const failed = (/** @type {string} */ why) => { fill(problem, why); fill(state); submit.disabled = false; };
      try {
        const { job } = await host.api('sources/key', { id: source.id, ...values });
        if (!job) { await done(text); return; }
        fill(state, t('Veil asks the site whether it accepts this key …'));
        stop();
        stop = host.watchJob(job, news => {
          if (['queued', 'running'].includes(news.state)) return;
          stop();
          if (news.state === 'succeeded') void done(text); else failed(news.error || t('Something went wrong. Please try again.'));
        });
      } catch (error) { failed(explain(error)); }
    };
    /** A new name and a new key are saved on their own, so one never waits for the other. */
    const saveAll = async () => {
      const wanted = access.value();
      const named = name.input.value.trim() !== source.alias;
      if (named) {
        fill(problem);
        try { await host.api('sources/rename', { id: source.id, name: name.input.value }); } catch (error) { fill(problem, explain(error)); return; }
      }
      if (wanted.api_key || wanted.user_id !== saved.user_id) await save(wanted, t('The key is saved.'));
      else await done(named ? t('The name is saved.') : t('Nothing was changed.'));
    };
    const test = button({ label: t('Test source'), icon: 'activity', onClick: async () => {
      fill(problem);
      fill(state, t('Veil asks the site …'));
      test.disabled = true;
      const end = () => { stop(); test.disabled = false; };
      try {
        const { job } = await host.api('sources/test', { id: source.id });
        stop();
        stop = host.watchJob(job, news => {
          if (['queued', 'running'].includes(news.state)) { if (news.current) fill(state, news.current); return; }
          end();
          if (news.state === 'succeeded') fill(state, news.result.message); else { fill(state); fill(problem, news.error || t('Something went wrong. Please try again.')); }
        });
      } catch (error) { end(); fill(state); fill(problem, explain(error)); }
    } });
    const dialog = host.openDialog({ title: t`Edit ${source.alias}`, content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void saveAll(); } } },
      h('p', { class: 'soft small any-name' }, source.source_url), name.element, access.elements, state, problem, h('div', { class: 'dialog-actions' }, test, saved.has_key && button({ label: t('Clear the key'), kind: 'danger', onClick: () => { void save({ clear: true }, t('The key is removed.')); } }), submit))] });
    await dialog.closed;
    stop();
  };

  const manage = () => {
    const list = h('ul', { class: 'list' });
    const draw = () => fill(list, sources().map(source => h('li', {},
      h('div', { class: 'grow' }, h('p', { class: 'cut' }, source.alias), h('p', { class: 'soft small cut' }, source.has_key ? `${new URL(source.source_url).host} · ${t('API key saved')}` : source.needs_key ? t('Needs an API key') : new URL(source.source_url).host)),
      button({ label: t('Edit'), icon: source.needs_key && !source.has_key ? 'key-round' : 'pencil', about: source.alias, onClick: () => { void edit(source).then(draw); } }),
      button({ label: t`Remove ${source.alias}`, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: async () => {
        if (!await host.ask({ title: t`Remove ${source.alias}?`, text: t('Its saved posts, pinned searches and API key are removed too. This cannot be undone.'), confirm: t('Remove') })) return;
        try { await host.api('sources/remove', { id: source.id }); await changed(); draw(); } catch (error) { toast(explain(error), { problem: true }); }
      } }))));
    draw();
    const dialog = host.openDialog({ title: t('Sources'), content: [list, button({ label: t('Add a source'), icon: 'plus', kind: 'primary', onClick: () => { dialog.close(); add(); } })] });
  };
  return { add, manage };
}
