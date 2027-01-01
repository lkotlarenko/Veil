/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Signing in to a site: in a window that opens on the computer of Veil, or with the cookies of any other browser.

import { LOCALE, t } from '../../kit/i18n.js';

/**
 * @typedef {{ url: string } | { id: number }} Where The address of the site, or a download from it
 * @typedef {{ sites: { site: string, since: number }[], window: string }} Known ``window`` is the browser that can open here
 */

const ENDED = ['succeeded', 'failed', 'cancelled'];

/** @param {import('../../../web/static/shell/host.js').Host} host */
export function createSites(host) {
  const { h, fill, button, icon, textField, choiceField, attempt, toast, explain } = host;

  /** @returns {Promise<Known | undefined>} */
  const load = async () => { try { return await host.api('sites'); } catch (error) { toast(explain(error), { problem: true }); return undefined; } };

  /** Let the person sign in. @param {Where} where @param {string} name @returns {Promise<boolean>} whether Fetch has a login now */
  async function signIn(where, name) {
    const known = await load();
    if (!known) return false;
    return known.window ? inWindow(where, name, known.window) : byHand(where, name);
  }

  /** @param {Where} where @param {string} name @param {string} browser @returns {Promise<boolean>} */
  async function inWindow(where, name, browser) {
    /** @type {import('../../../web/static/kit/events.js').Job} */
    let job;
    try { ({ job } = await host.api('sites/window', where)); } catch (error) { toast(explain(error), { problem: true }); return false; }
    let signed = false, over = false, other = false;
    const body = h('div', { class: 'stack fill', role: 'status' },
      h('p', {}, t`A window of ${browser} opens on this computer. Sign in to the site there as usual.`),
      h('p', { class: 'soft' }, t('Then come back and choose “I am signed in”, or close the window. Veil never sees your password. It keeps the login encrypted, and only this site gets it.')));
    const done = button({ label: t('I am signed in'), icon: 'check', kind: 'primary', first: true, onClick: async () => { done.disabled = true; await attempt(() => host.api('sites/done', { job: job.id })); } });
    const cancel = button({ label: t('Cancel'), onClick: () => dialog.close() });
    const actions = h('div', { class: 'dialog-actions' }, cancel, done);
    const dialog = host.openDialog({ title: t`Sign in to ${name}`, content: [body, actions] });
    const stop = host.watchJob(job, now => {
      if (over || !ENDED.includes(now.state)) return;
      over = true;
      signed = now.result?.signed === true;
      if (signed) { toast(t`Fetch now uses your login for ${now.result.site}.`); dialog.close(); return; }
      fill(body, h('p', {}, now.state === 'failed' && now.error || t('The site did not set a login. Nothing was changed.')));
      const hand = button({ label: t('Enter cookies by hand'), onClick: () => { other = true; dialog.close(); } });
      fill(cancel, t('Close'));
      done.replaceWith(hand);
      host.focusElement(cancel);
    });
    await dialog.closed;
    stop();
    if (!over) void attempt(() => host.stopJob(job));
    return other ? byHand(where, name) : signed;
  }

  /** @param {Where} where @param {string} name @returns {Promise<boolean>} */
  async function byHand(where, name) {
    let signed = false, mine = true;
    const cookies = textField({ label: t('Cookies'), type: 'password', maxLength: 12_000, first: true, help: t('The whole line that begins with “Cookie:”.') });
    const agent = textField({ label: t('User agent of that browser'), maxLength: 500, help: t('Type “my user agent” into a search engine in that browser to see it.') });
    agent.element.hidden = true;
    const browser = choiceField({ label: t('Where are you signed in?'), value: 'here', options: [['here', t('In this browser')], ['other', t('In another browser')]], onChange: value => { mine = value === 'here'; agent.element.hidden = mine; } });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const go = button({ label: t('Save'), type: 'submit', kind: 'primary' });
    const form = h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
      event.preventDefault();
      go.disabled = true;
      fill(problem);
      try { await host.api('sites/cookies', { ...where, cookies: cookies.input.value, agent: mine ? navigator.userAgent : agent.input.value }); signed = true; dialog.close(); } catch (error) { fill(problem, explain(error)); } finally { go.disabled = false; }
    } } },
    h('p', { class: 'soft' }, t('The easiest way is a window on the computer where Veil runs: open Veil there and sign in from Fetch. Without it, you can copy the login of another browser.')),
    h('ol', { class: 'fetch-steps' },
      h('li', {}, t('Sign in to the site in a browser on a computer.')),
      h('li', {}, t('Press F12 there, choose “Network”, and load the page again.')),
      h('li', {}, t('Choose the first line, find “Cookie” under “Request headers”, and copy it to here.'))),
    cookies.element, browser, agent.element, h('p', { class: 'soft small' }, t('Cookies are like a password. Veil keeps them encrypted, never shows them again, and only this site gets them.')), problem,
    h('div', { class: 'dialog-actions' }, button({ label: t('Cancel'), onClick: () => dialog.close() }), go));
    const dialog = host.openDialog({ title: t`Sign in to ${name}`, content: [form] });
    await dialog.closed;
    if (signed) toast(t`Fetch now uses your login for ${name}.`);
    return signed;
  }

  /** The sites that Fetch is signed in to. */
  async function open() {
    const known = await load();
    if (!known) return;
    const list = h('ul', { class: 'list' });
    const none = h('p', { class: 'soft' }, t('Fetch is not signed in anywhere.'));
    const address = textField({ label: t('Address of the site'), inputMode: 'url', maxLength: 4000, first: true, placeholder: 'https://', autocapitalize: 'none' });
    /** @param {Known} now */
    const draw = now => {
      none.hidden = now.sites.length > 0;
      fill(list, now.sites.map(({ site, since }) => h('li', {}, icon('key-round'), h('span', { class: 'grow stack stack-none' }, h('span', { class: 'any-name' }, site), h('span', { class: 'soft small' }, t`Since ${new Date(since * 1000).toLocaleDateString(LOCALE)}`)),
        button({ label: t('Sign out'), about: site, icon: 'log-out', onClick: async () => {
          if (!await attempt(async () => { await host.api('sites/forget', { site }); return true; })) return;
          const next = await load();
          if (next) draw(next);
          host.focusElement(/** @type {HTMLElement} */ (list.querySelector('button') || address.input));
        } }))));
    };
    draw(known);
    let where = '';
    const form = h('form', { class: 'stack fill', on: { submit: (/** @type {SubmitEvent} */ event) => { event.preventDefault(); where = address.input.value.trim(); if (where) dialog.close(); } } },
      address.element, h('div', { class: 'dialog-actions' }, button({ label: t('Close'), onClick: () => dialog.close() }), button({ label: t('Sign in to site'), icon: 'key-round', kind: 'primary', type: 'submit' })));
    const dialog = host.openDialog({ title: t('Sites with a login'), content: [h('p', { class: 'soft' }, t('Some sites only give out files to people who are signed in. Sign in here once, and Fetch loads everything from there with your login.')), list, none, form] });
    await dialog.closed;
    if (where) await signIn({ url: where }, where.replace(/^https?:\/\//i, '').replace(/^www\./i, '').split('/')[0]);
  }

  /** The folders that were chosen for the files of a site. */
  async function openPlaces() {
    const list = h('ul', { class: 'list' });
    const none = h('p', { class: 'soft' }, t('Fetch remembers no folder yet. When you choose one for a batch, it is suggested again for the same site.'));
    const forget = async (/** @type {string} */ site) => { if (await attempt(() => host.api('places/forget', { site }))) await draw(); };
    const all = button({ label: t('Forget all'), icon: 'trash', kind: 'danger', onClick: () => { void forget(''); } });
    const close = button({ label: t('Close'), first: true, onClick: () => dialog.close() });
    const draw = async () => {
      /** @type {{ sites: { site: string, kind: string, name: string }[] }} */
      const known = await host.api('places');
      none.hidden = known.sites.length > 0;
      all.hidden = known.sites.length < 2;
      fill(list, known.sites.map(({ site, kind, name }) => h('li', {}, icon(kind === 'folder' ? 'folder' : 'inbox'), h('span', { class: 'grow stack stack-none' }, h('span', { class: 'any-name' }, site), h('span', { class: 'soft small any-name' }, name || t('In Fetch'))),
        button({ label: t('Forget'), about: site, icon: 'x', onClick: () => { void forget(site); } }))));
      if (!dialog.body.contains(document.activeElement)) host.focusElement(close);
    };
    const dialog = host.openDialog({ title: t('Remembered folders'), content: [h('p', { class: 'soft' }, t('Files of these sites go to the folder that you chose the last time. You can choose another one for each batch.')), list, none, h('div', { class: 'dialog-actions' }, all, close)] });
    dialog.body.classList.add('fill');
    await attempt(draw);
    await dialog.closed;
  }

  return { signIn, open, openPlaces };
}
