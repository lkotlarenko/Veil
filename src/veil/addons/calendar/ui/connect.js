/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Connecting a calendar that is somewhere else.

import { t } from '../../kit/i18n.js';

/** @type {[number, string][]} */
const EVERY = [[0, t('Only manually')], [15, t('Every 15 minutes')], [60, t('Every hour')], [360, t('Every 6 hours')], [1440, t('Once a day')]];
/** @param {number} minutes */
export const describeEvery = minutes => EVERY.find(([value]) => value === minutes)?.[1] || EVERY[0][1];

/** @type {[string, string][]} */
const ADDRESSES = [
  ['Nextcloud', t('The address with which you open it in the browser')], [t('Apple iCloud'), t('caldav.icloud.com, with an app-specific password')], ['Fastmail', t('caldav.fastmail.com, with an app password')],
  [t('Synology, Radicale, Baikal and others'), t('The CalDAV address that their settings show')],
];

/** @param {import('./parts.js').Host} host */
export function forms(host) {
  const { h, fill, button } = host;
  return {
    /** @param {number} current */
    askEvery: current => host.choose(t('When to update'), EVERY.map(([value, label]) => ({ value, label, note: value ? '' : t('Veil then does nothing in the background') })), current),
    /** @param {(password: string) => Promise<unknown>} save */
    askPassword: async save => {
      const field = host.textField({ label: t('Password'), type: 'password', first: true, maxLength: 1000, autocomplete: 'off' });
      const problem = h('p', { class: 'problem', role: 'alert' });
      const dialog = host.openDialog({ title: t('New password'), content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
        event.preventDefault();
        try { await save(field.input.value); dialog.close(); } catch (error) { fill(problem, host.explain(error)); }
      } } }, field.element, problem, h('div', { class: 'dialog-actions' }, button({ label: t('Save'), type: 'submit', kind: 'primary' })))] });
      dialog.body.classList.add('fill');
      await dialog.closed;
    },
  };
}

/** @param {import('./parts.js').Host} host @param {() => void} leave */
export function createConnect(host, leave) {
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill' });
  let stop = () => {};

  /** Where the secret address is. The names are those that the settings of Google show in the language of the reader. */
  const guide = () => h('div', { class: 'stack fill' }, h('ol', { class: 'ca-steps' },
    h('li', {}, t('On a computer, open the settings of Google Calendar in the browser.')),
    h('li', {}, t('On the left, under “Settings for my calendars”, choose your calendar.')),
    h('li', {}, t('Go down to “Integrate calendar”, and copy the “Secret address in iCal format”.')),
    h('li', {}, t('Paste it below.'))),
  h('div', { class: 'row' }, h('a', { class: 'button', href: 'https://calendar.google.com/calendar/r/settings', target: '_blank', rel: 'noopener noreferrer', data: { first: '' } }, host.icon('external-link'), t('Open the settings of Google Calendar'))),
  h('details', {}, h('summary', {}, t('Good to know')), h('ul', { class: 'ca-steps' },
    h('li', {}, t('It can take Google some hours to put a new event into this address. Veil cannot make that faster.')),
    h('li', {}, t('If the address is missing, your school or company switched it off. Then export the calendar as a file there, and add the file under Calendars.')),
    h('li', {}, t('To bring events from Veil to Google, export a calendar here, and import the file in the settings of Google Calendar.')),
    h('li', {}, t('If somebody else got the address, choose “Reset” beside it in Google. The old one then stops working.')))));

  /** @param {'dav' | 'ics' | 'google'} way */
  const draw = way => {
    const kind = way === 'dav' ? 'dav' : 'ics';
    const account = kind === 'dav', google = way === 'google';
    let every = google ? 60 : 0;
    const url = host.textField({ label: google ? t('Secret address in iCal format') : t('Address'), first: !google, placeholder: google ? 'https://calendar.google.com/calendar/ical/…/basic.ics' : '', maxLength: 2000, inputMode: 'url', help: account ? '' : google ? t('Anyone who knows it can read the calendar, so Veil keeps it encrypted like a password and never shows it again.') : t('It often begins with webcal:// or ends with .ics. Anyone who knows it can read the calendar, so Veil keeps it like a password.') });
    const user = host.textField({ label: t('Name of your account'), maxLength: 200, help: t('Often your e-mail address.') });
    const password = host.textField({ label: t('Password'), type: 'password', maxLength: 1000, help: t('Many services want a password that is only for this. You can make one in the security settings of your account.') });
    const name = host.textField({ label: t('What you call it'), maxLength: 100, autocapitalize: 'sentences', help: t('You can leave this empty.') });
    const home = host.switchField({ label: t('It is in my home network'), help: t('Veil then may talk to this one device at home. Its connection has to be encrypted (https).'), checked: false });
    const note = h('p', { class: 'soft small' });
    const chosen = h('span', {}, describeEvery(every));
    const pick = h('button', { type: 'button', class: 'button when-field', 'aria-label': t('When to update'), on: { click: async () => {
      const next = await forms(host).askEvery(every);
      if (next !== undefined) { every = next; fill(chosen, describeEvery(every)); }
    } } }, host.icon('clock'), chosen);
    const problem = h('p', { class: 'problem', role: 'alert' });
    const status = h('p', { class: 'soft', role: 'status' });
    const save = button({ label: t('Connect'), type: 'submit', kind: 'primary' });
    fill(note, account ? t('Veil reads all calendars of the account, and sends what you change here.') : google ? t('Veil shows your Google Calendar and keeps it up to date. It only reads, and never changes anything there. You need no password for this.') : t('Veil only reads this calendar. It never changes anything there.'));
    fill(element, h('form', { class: 'card stack fill', noValidate: true, on: { submit: async (/** @type {SubmitEvent} */ event) => {
      event.preventDefault();
      fill(problem);
      save.disabled = true;
      fill(status, t('Connecting…'));
      const failed = (/** @type {string} */ text) => { fill(problem, text); fill(status); save.disabled = false; };
      try {
        const { job } = await host.api('connect', { kind, url: url.input.value, name: name.input.value, home: home.input.checked, every, ...(account ? { user: user.input.value, password: password.input.value } : {}) });
        stop();
        stop = host.watchJob(job, now => {
          if (now.state === 'succeeded') { stop(); host.toast(t('Connected.')); leave(); } else if (now.state === 'failed' || now.state === 'cancelled') { stop(); failed(now.error || t('Stopped.')); }
        });
      } catch (error) { failed(host.explain(error)); }
    } } }, h('h2', {}, account ? t('An account with calendars') : google ? t('Google Calendar') : t('The address of a calendar')), note, google && guide(), url.element,
    account && h('details', {}, h('summary', {}, t('Which address do I need?')), h('dl', { class: 'ca-help' }, ADDRESSES.flatMap(([service, text]) => [h('dt', {}, service), h('dd', { class: 'soft' }, text)]))),
    account && user.element, account && password.element, name.element, h('div', { class: 'field' }, h('span', { class: 'label' }, t('When to update')), pick), !google && home.element, problem, status,
    h('div', { class: 'row' }, save, button({ label: t('Cancel'), onClick: leave }))));
  };
  return { element, show: (/** @type {string} */ rest) => { draw(rest === 'ics' || rest === 'google' ? rest : 'dav'); }, hide: () => { stop(); fill(element); } }; // A password does not stay in a page that nobody sees.
}
