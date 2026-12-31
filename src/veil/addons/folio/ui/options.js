/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The settings of an extension. The extension says which ones there are, and each change counts at once.

import { t } from '../../kit/i18n.js';
import { languageName } from './extensions.js';
import { pickField, severalField } from './filters.js';
import { openSession } from './session.js';

/**
 * @typedef {import('./parts.js').Host} Host
 * @typedef {{ type: string, key: string, title: string, requires: string, requires_not: string } & Record<string, any>} Option
 */

/** The most steps for which a slider is handy. */
const STEPS = 200;

/** Ask for a name and a password, or only for something secret. @param {Host} host @param {{ title: string, confirm: string, user?: string }} options @param {(user: string, password: string) => Promise<unknown>} save */
async function askSecret(host, { title, confirm, user }, save) {
  const { h, fill, button, textField } = host;
  let done = false;
  const name = user ? textField({ label: user, first: true, maxLength: 200 }) : null;
  const password = textField({ label: user ? t('Password') : title, type: 'password', first: !user, maxLength: 500, help: t('Veil keeps it encrypted on this computer.') });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const go = button({ label: confirm, type: 'submit', kind: 'primary' });
  const dialog = host.openDialog({ title, content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
    event.preventDefault();
    go.disabled = true;
    fill(problem);
    try { await save(name?.input.value || '', password.input.value); done = true; dialog.close(); } catch (error) { fill(problem, host.explain(error)); } finally { go.disabled = false; }
  } } }, name?.element, password.element, problem, h('div', { class: 'dialog-actions' }, go))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return done;
}

/** @param {Host} host @param {{ id: string, name: string }} site @returns {Promise<boolean>} whether something changed */
export async function openOptions(host, site) {
  const { h, fill, icon, button } = host;
  let changed = false;
  /** @type {Option[]} */
  let items = [];
  /** What somebody took over from their browser. @type {import('./session.js').Session} */
  let session = { agent: '', set: false, entered: false, hosts: [], url: '', window: '' };
  const body = h('div', { class: 'stack fill' });

  let run = 0;
  const load = async () => {
    const mine = run += 1;
    const now = await host.api(`options?${new URLSearchParams({ id: site.id })}`);
    if (mine === run) { ({ items, session } = now); draw(); }
  };
  /** @param {string} key @param {unknown} value */
  const change = (key, value) => host.attempt(async () => { await host.api('option', { id: site.id, key, value }); changed = true; await load(); });

  /** A setting that is changed in a dialog of its own. @param {Option} item @param {string} value @param {() => Promise<unknown>} edit */
  const line = (item, value, edit) => h('button', { type: 'button', class: 'fo-open', on: { click: () => { void edit(); } } }, h('span', { class: 'fo-text grow' }, h('span', {}, item.title), h('span', { class: 'soft small cut' }, value)), icon('pencil'));

  /** @param {Option} item @returns {import('../../../web/static/kit/dom.js').Child} */
  const field = item => {
    const { type, key, title, value } = item;
    /** @returns {{ id: string, name: string }[]} */
    const options = () => (item.language ? item.options.map((/** @type {{ id: string }} */ { id }) => ({ id, name: languageName(id) })) : item.options);
    if (type === 'group') return h('section', { class: 'stack fill' }, title && h('h3', {}, title), item.items.map(part), item.footer && h('p', { class: 'soft small' }, item.footer));
    if (type === 'page') return h('details', { class: 'fo-more', open: opened.has(title), on: { toggle: (/** @type {Event} */ event) => { if (/** @type {HTMLDetailsElement} */ (event.target).open) opened.add(title); else opened.delete(title); } } }, h('summary', { data: { key: `page-${title}` } }, title || t('More')), h('div', { class: 'stack fill' }, item.items.map(part), item.footer && h('p', { class: 'soft small' }, item.footer)));
    if (type === 'link') return h('div', {}, h('a', { class: 'button', href: item.url, target: '_blank', rel: 'noopener noreferrer' }, icon('external-link'), title || t('Web page')));
    if (type === 'switch') return host.switchField({ label: title, help: item.about, checked: value === true, onChange: on => { void change(key, on); } }).element;
    if (type === 'select') return pickField(host, { label: title, options: options().map(({ id, name }) => [id, name]), value: value ?? '', onChange: next => change(key, next) });
    if (type === 'segment') return pickField(host, { label: title, options: options().map(({ name }, at) => [String(at), name]), value: String(value ?? 0), onChange: next => change(key, Number(next)) });
    if (type === 'multi-select') return severalField(host, { label: title, options: options(), excludes: false, included: value || [], excluded: [], onChange: next => change(key, next) });
    if (type === 'stepper') {
      let wait = 0;
      const { min, max, step } = item;
      if ((max - min) / step <= STEPS) return host.sliderField({ label: title, min, max, step, value: value ?? min, usual: item.default ?? min, changed: next => { clearTimeout(wait); wait = window.setTimeout(() => { void change(key, next); }, 400); } }).element;
      return line(item, String(value ?? min), () => host.askText({ title, label: t`From ${min} to ${max}`, value: String(value ?? min), confirm: t('Save') }, async text => { await host.api('option', { id: site.id, key, value: Number(text.replace(',', '.')) }); changed = true; await load(); }));
    }
    if (type === 'text' && item.secret) return line(item, item.set ? t('Saved') : t('Not set'), async () => { if (await askSecret(host, { title, confirm: t('Save') }, (_user, text) => host.api('option', { id: site.id, key, value: text }))) { changed = true; await load(); } });
    if (type === 'text') return line(item, value || item.placeholder || t('Not set'), () => host.askText({ title, label: title, value: value || '', confirm: t('Save') }, async text => { await host.api('option', { id: site.id, key, value: text }); changed = true; await load(); }));
    if (type === 'editable-list') return line(item, value?.length ? value.join(', ') : t('Nothing yet'), () => host.askText({ title, label: t('One per line'), value: (value || []).join('\n'), multiline: true, confirm: t('Save'), maxLength: 20000 }, async text => { await host.api('option', { id: site.id, key, value: text.split('\n').map(part => part.trim()).filter(Boolean) }); changed = true; await load(); }));
    if (type === 'button') return h('div', {}, button({ label: title || t('Run'), onClick: () => { void host.attempt(async () => { await host.api('option', { id: site.id, key }); changed = true; host.toast(t('Done.')); await load(); }); } }));
    if (type === 'login') {
      if (item.method !== 'basic') return h('p', { class: 'soft' }, t`${title || t('Login')}: this site only allows a login on its own web page. Extensions in Veil cannot use that.`);
      return h('div', { class: 'row row-apart' }, h('span', { class: 'fo-text' }, h('span', {}, title || t('Login')), h('span', { class: 'soft small' }, value ? t('Logged in') : t('Not logged in'))), value
        ? button({ label: t('Log out'), icon: 'log-out', onClick: () => { void host.attempt(async () => { await host.api('login', { id: site.id, key, out: true }); changed = true; await load(); }); } })
        : button({ label: t('Log in'), icon: 'key-round', onClick: async () => { if (await askSecret(host, { title: t`Log in to ${site.name}`, confirm: t('Log in'), user: item.email ? t('E-mail address') : t('Your name there') }, (user, password) => host.api('login', { id: site.id, key, user, password }))) { changed = true; await load(); } } }));
    }
    return null;
  };
  /** Which pages of settings are open. @type {Set<string>} */
  const opened = new Set();
  /** The values of all settings, because some are only there with others. @param {Option[]} list @returns {[string, unknown][]} */
  const values = list => list.flatMap(item => (item.items ? values(item.items) : [/** @type {[string, unknown]} */ ([item.key, item.value])]));
  /** @type {Map<string, unknown>} */
  let now = new Map();
  /** @param {Option} item */
  const part = item => {
    if ((item.requires && !now.get(item.requires)) || (item.requires_not && now.get(item.requires_not))) return null;
    const made = field(item);
    if (made instanceof HTMLElement && item.key) made.dataset.option = item.key;
    return made;
  };
  const draw = () => {
    const active = document.activeElement instanceof HTMLElement && body.contains(document.activeElement) ? document.activeElement : null;
    const owner = /** @type {HTMLElement | null} */ (active?.closest('[data-option]'));
    const name = owner?.dataset.option;
    const at = owner && active ? [...owner.querySelectorAll('button, input')].indexOf(active) : -1;
    now = new Map(values(items));
    fill(body, items.map(part), session.hosts.length > 0 && line(/** @type {Option} */ (/** @type {unknown} */ ({ title: t('Browser check and cookies') })), session.entered ? t('Your cookies are saved') : t('Not set'), async () => { if (await openSession(host, site)) { changed = true; await load(); } }));
    if (!name) return;
    const again = /** @type {HTMLElement | null} */ (body.querySelector(`[data-option="${CSS.escape(name)}"]`));
    const controls = again ? [...again.querySelectorAll('button, input')] : [];
    /** @type {HTMLElement | undefined} */ (at < 0 ? again || undefined : controls[Math.min(at, controls.length - 1)])?.focus({ preventScroll: true });
  };
  if (!await host.attempt(load)) return false;
  const dialog = host.openDialog({ title: t`Settings of ${site.name}`, content: [body] });
  dialog.body.classList.add('fill');
  /** @type {HTMLElement | null} */ (body.querySelector('button, input, a'))?.focus();
  await dialog.closed;
  return changed;
}
