/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Connecting a calendar that is somewhere else.

/** @type {[number, string][]} */
const EVERY = [[0, 'Only when I ask for it'], [15, 'Every 15 minutes'], [60, 'Every hour'], [360, 'Every 6 hours'], [1440, 'Once a day']];
/** @param {number} minutes */
export const describeEvery = minutes => EVERY.find(([value]) => value === minutes)?.[1] || EVERY[0][1];

/** @type {[string, string][]} */
const ADDRESSES = [
  ['Nextcloud', 'The address with which you open it in the browser'], ['Apple iCloud', 'caldav.icloud.com, with an app-specific password'], ['Fastmail', 'caldav.fastmail.com, with an app password'],
  ['Synology, Radicale, Baikal and others', 'The CalDAV address that their settings show'],
];

/** @param {import('./parts.js').Host} host */
export function forms(host) {
  const { h, fill, button } = host;
  return {
    /** @param {number} current */
    askEvery: current => host.choose('When to update', EVERY.map(([value, label]) => ({ value, label, note: value ? '' : 'Veil then does nothing in the background' })), current),
    /** @param {(password: string) => Promise<unknown>} save */
    askPassword: async save => {
      const field = host.textField({ label: 'Password', type: 'password', first: true, maxLength: 1000, autocomplete: 'off' });
      const problem = h('p', { class: 'problem', role: 'alert' });
      const dialog = host.openDialog({ title: 'New password', content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
        event.preventDefault();
        try { await save(field.input.value); dialog.close(); } catch (error) { fill(problem, host.explain(error)); }
      } } }, field.element, problem, h('div', { class: 'dialog-actions' }, button({ label: 'Save', type: 'submit', kind: 'primary' })))] });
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

  /** @param {'dav' | 'ics'} kind */
  const draw = kind => {
    const account = kind === 'dav';
    let every = 0;
    const url = host.textField({ label: 'Address', first: true, maxLength: 2000, inputMode: 'url', help: account ? '' : 'It often begins with webcal:// or ends with .ics. Whoever knows it can read the calendar, so Veil keeps it like a password.' });
    const user = host.textField({ label: 'Name of your account', maxLength: 200, help: 'Often your e-mail address.' });
    const password = host.textField({ label: 'Password', type: 'password', maxLength: 1000, help: 'Many services want a password that is only for this. You can make one in the security settings of your account.' });
    const name = host.textField({ label: 'What you call it', maxLength: 100, autocapitalize: 'sentences', help: 'You can leave this empty.' });
    const home = host.switchField({ label: 'It is in my home network', help: 'Veil then may talk to this one device at home. Its connection has to be encrypted (https).', checked: false });
    const note = h('p', { class: 'soft small' });
    const chosen = h('span', {}, describeEvery(every));
    const pick = h('button', { type: 'button', class: 'button when-field', 'aria-label': 'When to update', on: { click: async () => {
      const next = await forms(host).askEvery(every);
      if (next !== undefined) { every = next; fill(chosen, describeEvery(every)); }
    } } }, host.icon('clock'), chosen);
    const problem = h('p', { class: 'problem', role: 'alert' });
    const status = h('p', { class: 'soft', role: 'status' });
    const save = button({ label: 'Connect', type: 'submit', kind: 'primary' });
    fill(note, account ? 'Veil reads all calendars of the account, and sends what you change here.' : 'Veil only reads this calendar. It never changes anything there.');
    fill(element, h('form', { class: 'card stack fill', noValidate: true, on: { submit: async (/** @type {SubmitEvent} */ event) => {
      event.preventDefault();
      fill(problem);
      save.disabled = true;
      fill(status, 'Connecting…');
      const failed = (/** @type {string} */ text) => { fill(problem, text); fill(status); save.disabled = false; };
      try {
        const { job } = await host.api('connect', { kind, url: url.input.value, name: name.input.value, home: home.input.checked, every, ...(account ? { user: user.input.value, password: password.input.value } : {}) });
        stop();
        stop = host.watchJob(job, now => {
          if (now.state === 'succeeded') { stop(); host.toast('Connected.'); leave(); } else if (now.state === 'failed' || now.state === 'cancelled') { stop(); failed(now.error || 'This was stopped.'); }
        });
      } catch (error) { failed(host.explain(error)); }
    } } }, h('h2', {}, account ? 'An account with calendars' : 'The address of a calendar'), note, url.element,
    account && h('details', {}, h('summary', {}, 'Which address do I need?'), h('dl', { class: 'ca-help' }, ADDRESSES.flatMap(([service, text]) => [h('dt', {}, service), h('dd', { class: 'soft' }, text)]))),
    account && user.element, account && password.element, name.element, h('div', { class: 'field' }, h('span', { class: 'label' }, 'When to update'), pick), home.element, problem, status,
    h('div', { class: 'row' }, save, button({ label: 'Cancel', onClick: leave }))));
  };
  return { element, show: (/** @type {string} */ rest) => { draw(rest === 'ics' ? 'ics' : 'dav'); }, hide: () => { stop(); fill(element); } }; // A password does not stay in a page that nobody sees.
}
