/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Who may use Veil: devices, the network, the password and certificates.

import { api } from '../kit/api.js';
import { ask, openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { onNews } from '../kit/events.js';
import { textField } from '../kit/form.js';
import { LOCALE, many, t } from '../kit/i18n.js';
import { deviceName, networkSwitch, openCertificateGuide, openConnect } from './connect.js';
import { newPassword } from './new-password.js';
import { attempt, section } from './settings-parts.js';

/** @param {string} address */
const placeName = address => (['127.0.0.1', '::1'].includes(address) ? t('this computer') : address);

/** @param {boolean} owner */
function devices(owner) {
  const top = h('div', { class: 'stack fill' });
  const list = h('ul', { class: 'list' });
  const loadSessions = async () => {
    const { sessions } = await api('/api/sessions');
    fill(list, sessions.map((/** @type {any} */ session) => h('li', {},
      icon(/iPhone|iPad|Android/.test(session.device) ? 'smartphone' : 'monitor'),
      h('div', { class: 'grow' }, h('p', {}, `${deviceName(session.device)}${session.current ? ` (${t('this device')})` : ''}`),
        h('p', { class: 'soft small' }, t`Since ${new Date(session.started_at * 1000).toLocaleString(LOCALE, { dateStyle: 'medium', timeStyle: 'short' })} · ${placeName(session.address)}`)),
      button({ label: t`Log out ${deviceName(session.device)}`, icon: 'log-out', iconOnly: true, kind: 'quiet', onClick: () => { void attempt(async () => {
        await api('/api/sessions/end', { id: session.id });
        if (session.current) location.reload(); else await loadSessions();
      }); } }))));
  };
  /** @param {import('./connect.js').Network} network */
  const showNetwork = network => fill(top, owner && networkSwitch(network, showNetwork),
    !owner && !network.enabled && h('p', { class: 'soft' }, t('Veil can only be used at the computer where it runs. The owner can allow other devices.')),
    network.enabled && network.address && h('p', { class: 'soft' }, t('Address on your Wi-Fi:'), ' ', h('strong', {}, network.address)));
  void attempt(async () => { showNetwork(await api('/api/network')); await loadSessions(); });
  const element = section(t('Devices'), 'smartphone', top,
    h('div', { class: 'row' }, button({ label: t('Connect a phone'), icon: 'smartphone', kind: 'primary', onClick: () => { void openConnect(showNetwork); } }),
      button({ label: t('Remove the browser warning'), icon: 'shield-check', onClick: () => { void openCertificateGuide(); } })),
    h('h3', {}, t('Logged in now')), list,
    h('div', {}, button({ label: t('Log out all devices'), kind: 'danger', onClick: () => { void attempt(async () => {
      if (await ask({ title: t('Log out all devices?'), text: t('Every device, also this one, has to log in again.'), confirm: t('Log out all') })) { await api('/api/logout-all', {}); location.reload(); }
    }); } })));
  return { element, connect: () => { void openConnect(showNetwork); }, stop: onNews('paired', () => { void attempt(loadSessions); }) };
}

/** @type {Record<string, [string, string]>} */
const HAPPENED = {
  login: ['log-in', t('Logged in with the password')], code: ['smartphone', t('Connected with a code')], setup: ['sparkles', t('Set up Veil')],
  password: ['key-round', t('Changed the password')], reset: ['key-round', t('Chose a new password at the computer')], joined: ['users', t('Joined with an invitation')],
  logout_all: ['log-out', t('Logged out all devices')], wrong_password: ['shield-exclamation-point', t('Wrong password')], wrong_code: ['shield-exclamation-point', t('Wrong code')],
};
const SHOWN_AT_FIRST = 5;

/** Security activity: who got in, and who did not. */
function activity() {
  const list = h('ul', { class: 'list' });
  const note = h('p', { class: 'soft' });
  const more = button({ label: t('Show all'), kind: 'quiet', onClick: () => { all = true; draw(); } });
  const clear = button({ label: t('Clear this list'), kind: 'quiet', onClick: () => { void attempt(async () => {
    if (await ask({ title: t('Clear this list?'), text: t('Nobody is logged out. Only what happened until now is forgotten.'), confirm: t('Clear') })) { await api('/api/activity/forget', {}); await load(); }
  }); } });
  let all = false;
  /** @type {{ what: string, address: string, device: string, last: number, times: number, failed: boolean, profile?: string }[]} */
  let items = [];
  const draw = () => {
    more.hidden = all || items.length <= SHOWN_AT_FIRST;
    clear.hidden = !items.length;
    const failed = items.filter(item => item.failed).reduce((sum, item) => sum + item.times, 0);
    fill(note, failed ? many(failed, '{n} wrong attempt in the last 90 days. After a few of them, whoever tries has to wait longer and longer.', '{n} wrong attempts in the last 90 days. After a few of them, whoever tries has to wait longer and longer.') : t('Nobody typed a wrong password in the last 90 days.'));
    fill(list, items.slice(0, all ? items.length : SHOWN_AT_FIRST).map(({ what, address, device, last, times, failed: wrong, profile }) => h('li', { class: wrong ? 'warned' : '' }, icon(HAPPENED[what][0]),
      h('div', { class: 'grow' }, h('p', {}, HAPPENED[what][1], times > 1 && ` · ${many(times, '{n} time', '{n} times')}`, profile && ` · ${profile}`),
        h('p', { class: 'soft small' }, [new Date(last * 1000).toLocaleString(LOCALE, { dateStyle: 'medium', timeStyle: 'short' }), deviceName(device), placeName(address)].join(' · '))))));
  };
  const load = async () => {
    const { items: own, others } = await api('/api/activity');
    items = [...own, ...others].sort((a, b) => b.last - a.last);
    draw();
  };
  void attempt(load);
  return section(t('Security activity'), 'shield-check', note, list, h('div', { class: 'row' }, more, clear));
}

function openPasswordDialog() {
  const current = textField({ label: t('Current password'), type: 'password', autocomplete: 'current-password', first: true });
  const next = newPassword({ label: t('New password'), repeat: t('Repeat the new password') });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const dialog = openDialog({ title: t('Change password'), content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {Event} */ event) => {
    event.preventDefault();
    try {
      await api('/api/password', { password: next.read(), current: current.input.value });
      location.reload(); // The page needs the new session.
    } catch (error) { fill(problem, explain(error)); }
  } } }, current.element, next.elements, h('p', { class: 'soft small' }, t('All other devices are logged out.')), problem,
  h('div', { class: 'dialog-actions' }, button({ label: t('Change password'), type: 'submit', kind: 'primary' })))] });
  return dialog;
}

function openOwnCertificate() {
  const certificate = textField({ label: t('Certificate'), multiline: true, placeholder: '-----BEGIN CERTIFICATE-----', first: true });
  const key = textField({ label: t('Private key'), multiline: true, help: t('It is stored encrypted on the computer where Veil runs.') });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const names = h('p', { class: 'soft' });
  const remove = button({ label: t('Remove it'), kind: 'danger', onClick: () => { void send('/api/certificate/own/remove', {}); } });
  /** @param {string} path @param {Record<string, unknown>} [data] */
  const send = async (path, data) => {
    fill(problem);
    try {
      const { own_names: own } = await api(path, data);
      remove.hidden = !own.length;
      fill(names, own.length ? t`In use for: ${own.join(', ')}` : t('Veil uses its own certificate now, which is right for almost everybody. This is for people who have a domain.'));
      if (data) toast(t('Saved.'));
    } catch (error) { fill(problem, explain(error)); }
  };
  remove.hidden = true;
  openDialog({ title: t('Own certificate'), content: [names, h('form', { class: 'stack fill', noValidate: true, on: { submit: (/** @type {Event} */ event) => {
    event.preventDefault();
    void send('/api/certificate/own', { certificate: certificate.input.value, key: key.input.value });
  } } }, certificate.element, key.element, problem, h('div', { class: 'dialog-actions' }, remove, button({ label: t('Use it'), type: 'submit', kind: 'primary' })))] });
  void send('/api/certificate/status');
}

/** @param {import('./settings-addons.js').AddonList} list */
export function securityPart({ person: { owner } }) {
  const device = devices(owner);
  const element = h('div', { class: 'settings-part' }, device.element, section(t('Password and certificate'), 'key-round', h('div', { class: 'row' },
    button({ label: t('Change password'), onClick: () => { openPasswordDialog(); } }),
    owner && button({ label: t('Own certificate'), kind: 'quiet', onClick: openOwnCertificate }),
    button({ label: t('Log out'), icon: 'log-out', onClick: () => { void attempt(async () => { await api('/api/logout', {}); location.reload(); }); } }))), activity());
  return { element, stop: device.stop, open: (/** @type {string} */ place) => { if (place === 'connect') device.connect(); } };
}
