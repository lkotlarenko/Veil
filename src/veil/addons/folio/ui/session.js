/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Some sites check a browser before they answer. The person passes the check: in a window that Veil opens on its own
// computer, or in any other browser whose cookies are entered here. Veil never passes such a check itself.

import { t } from '../../kit/i18n.js';

/**
 * @typedef {import('./parts.js').Host} Host
 * @typedef {{ agent: string, set: boolean, entered: boolean, hosts: string[], url: string, window: string }} Session ``window`` is the browser that can open here
 */

/** @param {Host} host @param {{ id: string }} site @returns {Promise<Session | null>} */
async function load(host, site) {
  try { return (await host.api(`options?${new URLSearchParams({ id: site.id, only: 'session' })}`)).session; } catch (error) { host.toast(host.explain(error), { problem: true }); return null; }
}

/** The shortest way to pass a check on this device. @param {Host} host @param {{ id: string, name: string }} site @returns {Promise<boolean>} */
export async function passCheck(host, site) {
  const session = await load(host, site);
  return !!session && (session.window ? openWindow(host, site, session.window) : byHand(host, site, session));
}

/** @param {Host} host @param {{ id: string, name: string }} site @returns {Promise<boolean>} whether something changed */
export async function openSession(host, site) {
  const session = await load(host, site);
  return !!session && byHand(host, site, session);
}

/** Wait for the person in the window. @param {Host} host @param {{ id: string, name: string }} site @param {string} browser @returns {Promise<boolean>} whether the check was passed */
async function openWindow(host, site, browser) {
  const { h, fill, button } = host;
  /** @type {import('../../kit/events.js').Job} */
  let job;
  try { ({ job } = await host.api('window', { id: site.id })); } catch (error) { host.toast(host.explain(error), { problem: true }); return false; }
  let passed = false, over = false, other = false;
  const body = h('div', { class: 'stack fill', role: 'status' }, h('p', {}, t`A window of ${browser} opens on this computer. If the site asks for something there, such as a tick, do it.`), h('p', { class: 'soft' }, t('Veil notices when the check is passed, and closes the window. The window starts empty and leaves nothing behind.')));
  const waiting = h('div');
  host.showLoading(waiting);
  body.append(waiting);
  const cancel = button({ label: t('Cancel'), onClick: () => dialog.close() });
  const dialog = host.openDialog({ title: t`Browser check of ${site.name}`, content: [body, h('div', { class: 'dialog-actions' }, cancel)] });
  const stop = host.watchJob(job, now => {
    if (over || !['succeeded', 'failed', 'cancelled'].includes(now.state)) return;
    over = true;
    passed = now.result?.passed === true;
    if (passed) { host.toast(t('The check is passed.')); dialog.close(); return; }
    fill(body, h('p', {}, now.state === 'failed' && now.error || t('The window was closed before the check was passed. Nothing was changed.')));
    body.after(h('div', { class: 'row' }, button({ label: t('Enter cookies by hand'), kind: 'quiet', onClick: () => { other = true; dialog.close(); } })));
    fill(cancel, t('Close'));
  });
  await dialog.closed;
  stop();
  if (!over) void host.attempt(() => host.stopJob(job));
  return other ? openSession(host, site) : passed;
}

/** @param {Host} host @param {{ id: string, name: string }} site @param {Session} session @returns {Promise<boolean>} */
async function byHand(host, site, session) {
  const { h, fill, icon, button, textField, choiceField } = host;
  const here = navigator.userAgent;
  let changed = false, inWindow = false;
  let mine = !session.agent || session.agent === here;
  const cookies = textField({ label: t('Cookies'), type: 'password', maxLength: 12_000, help: session.entered ? t('Cookies are saved. Leave this empty to keep them.') : t('The value of cf_clearance, or the whole line that begins with “Cookie”.') });
  const agent = textField({ label: t('User agent of that browser'), value: mine ? '' : session.agent, maxLength: 500, help: t('Type “my user agent” into a search engine in that browser to see it.') });
  agent.element.hidden = mine;
  const browser = choiceField({ label: t('Where did you pass the check?'), value: mine ? 'here' : 'other', options: [['here', t('In this browser')], ['other', t('In another browser')]], onChange: value => { mine = value === 'here'; agent.element.hidden = mine; } });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const go = button({ label: t('Save'), type: 'submit', kind: 'primary' });
  /** @param {Record<string, unknown>} data */
  const send = async data => {
    go.disabled = true;
    fill(problem);
    try { await host.api('session', { id: site.id, ...data }); changed = true; dialog.close(); } catch (error) { fill(problem, host.explain(error)); } finally { go.disabled = false; }
  };
  const form = h('form', { class: 'stack fill', on: { submit: (/** @type {SubmitEvent} */ event) => { event.preventDefault(); const text = cookies.input.value.trim(); void send({ agent: mine ? here : agent.input.value.trim(), ...(text ? { cookies: text } : {}) }); } } },
    h('ol', { class: 'fo-steps' },
      h('li', {}, t('Open the site and pass its check. Use a device in the same network as Veil.')),
      h('li', {}, t('On a computer, press F12 there, and look for the cookie “cf_clearance” under “Application” or “Storage”.')),
      h('li', {}, t('Copy its value to here.'))),
    session.url && h('div', {}, h('a', { class: 'button', href: session.url, target: '_blank', rel: 'noopener noreferrer', data: session.window ? {} : { first: '' } }, icon('external-link'), t('Open site to verify'))),
    session.hosts.length ? [cookies.element, browser, agent.element, h('p', { class: 'soft small' }, t`Cookies are like a login. Veil keeps them encrypted, never shows them again, and sends them only to ${session.hosts.join(', ')}. Some sites do not accept them from another program, or only for a short time.`)]
      : h('p', { class: 'soft' }, t('This extension does not say which site it belongs to, so Veil cannot send cookies.')),
    problem, h('div', { class: 'row' }, session.hosts.length > 0 && go));
  const dialog = host.openDialog({ title: t`Browser check of ${site.name}`, content: [
    session.window && h('div', { class: 'stack stack-tight fill' }, h('p', {}, t`Pass the check in a window of ${session.window}. Veil then takes over what it needs automatically.`),
      h('div', {}, button({ label: t('Open in verification window'), icon: 'shield-check', kind: 'primary', first: true, onClick: () => { inWindow = true; dialog.close(); } }))),
    session.window ? h('details', {}, h('summary', {}, t('Enter cookies by hand')), form) : form,
    session.set && h('div', { class: 'stack stack-tight fill' }, h('div', {}, button({ label: t('Clear source cookies'), icon: 'trash', onClick: () => { void send({ clear: true }); } })), h('p', { class: 'soft small' }, t('Veil forgets every cookie of this site. If you were logged in there, you have to log in again.')))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return inWindow ? openWindow(host, site, session.window) : changed;
}
