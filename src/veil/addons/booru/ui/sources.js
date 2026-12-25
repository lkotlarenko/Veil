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

  const add = () => {
    const field = host.textField({ label: t('Addresses'), multiline: true, first: true, placeholder: 'https://', help: t('One address in each line, up to 32.') });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const results = h('ul', { class: 'list', 'aria-live': 'polite' });
    const submit = button({ label: t('Add'), type: 'submit', kind: 'primary' });
    let stop = () => {};
    const dialog = host.openDialog({ title: t('Add sources'), content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {Event} */ event) => {
      event.preventDefault();
      submit.disabled = true;
      fill(problem);
      try {
        const { job } = await host.api('sources/add', { urls: field.input.value });
        stop();
        stop = host.watchJob(job, job => {
          fill(results, (job.result?.results || []).map((/** @type {any} */ item) => h('li', {},
            host.icon(item.status === 'valid' ? 'check' : item.status === 'failed' ? 'triangle-exclamation-point' : 'loader-circle', ['valid', 'failed'].includes(item.status) ? '' : 'spinner'),
            h('div', { class: 'grow' }, h('p', { class: 'cut' }, item.url), h('p', { class: 'soft small' }, item.message)))));
          if (['queued', 'running'].includes(job.state)) return;
          stop();
          submit.disabled = false;
          if (job.error) fill(problem, job.error);
          if (job.result?.added) {
            void changed();
            if (job.result.added === job.result.results.length) { dialog.close(); toast(job.result.added === 1 ? t`${job.result.results[0].alias} was added.` : t`${job.result.added} sources were added.`); }
          }
        });
      } catch (error) { fill(problem, explain(error)); submit.disabled = false; }
    } } }, field.element, problem, results, h('div', { class: 'dialog-actions' }, submit))] });
    void dialog.closed.then(() => stop());
  };

  /** @param {Source} source */
  const setKey = source => {
    const user = host.textField({ label: t('User ID'), inputMode: 'numeric', first: true });
    const key = host.textField({ label: t('API key'), type: 'password', help: t('You find both in your account on the site. Veil stores them encrypted.') });
    const problem = h('p', { class: 'problem', role: 'alert' });
    /** @param {string} id @param {string} value */
    const save = async (id, value) => {
      try {
        await host.api('sources/key', { id: source.id, user_id: id, api_key: value });
        await changed();
        dialog.close();
        toast(value ? t('The key is saved.') : t('The key is removed.'));
      } catch (error) { fill(problem, explain(error)); }
    };
    const dialog = host.openDialog({ title: t`API key for ${source.alias}`, content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void save(user.input.value, key.input.value); } } },
      user.element, key.element, problem, h('div', { class: 'dialog-actions' }, source.has_key && button({ label: t('Remove key'), kind: 'danger', onClick: () => { void save('', ''); } }), button({ label: t('Save'), type: 'submit', kind: 'primary' })))] });
    return dialog.closed;
  };

  const manage = () => {
    const list = h('ul', { class: 'list' });
    const draw = () => fill(list, sources().map(source => h('li', {},
      h('div', { class: 'grow' }, h('p', { class: 'cut' }, source.alias), h('p', { class: 'soft small cut' }, source.needs_key ? (source.has_key ? t('API key saved') : t('Needs an API key')) : new URL(source.source_url).host)),
      source.needs_key && button({ label: t('API key'), icon: 'key-round', onClick: () => { void setKey(source).then(draw); } }),
      button({ label: t`Remove ${source.alias}`, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: async () => {
        if (!await host.ask({ title: t`Remove ${source.alias}?`, text: t('Its saved posts, pinned searches and API key are removed too. This cannot be undone.'), confirm: t('Remove') })) return;
        try { await host.api('sources/remove', { id: source.id }); await changed(); draw(); } catch (error) { toast(explain(error), { problem: true }); }
      } }))));
    draw();
    const dialog = host.openDialog({ title: t('Sources'), content: [list, button({ label: t('Add a source'), icon: 'plus', kind: 'primary', onClick: () => { dialog.close(); add(); } })] });
  };
  return { add, manage };
}
