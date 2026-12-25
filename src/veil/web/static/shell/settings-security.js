/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Who may use Veil: devices, the network, the password and certificates.

import { api } from '../kit/api.js';
import { ask, openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { onNews } from '../kit/events.js';
import { textField } from '../kit/form.js';
import { LOCALE, t } from '../kit/i18n.js';
import { deviceName, networkSwitch, openCertificateGuide, openConnect } from './connect.js';
import { attempt, section } from './settings-parts.js';

/** @param {boolean} owner */
function devices(owner) {
  const top = h('div', { class: 'stack fill' });
  const list = h('ul', { class: 'list' });
  const loadSessions = async () => {
    const { sessions } = await api('/api/sessions');
    fill(list, sessions.map((/** @type {any} */ session) => h('li', {},
      icon(/iPhone|iPad|Android/.test(session.device) ? 'smartphone' : 'monitor'),
      h('div', { class: 'grow' }, h('p', {}, `${deviceName(session.device)}${session.current ? ` (${t('this device')})` : ''}`),
        h('p', { class: 'soft small' }, t`Since ${new Date(session.started_at * 1000).toLocaleString(LOCALE)} · ${session.address}`)),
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

function openPasswordDialog() {
  const current = textField({ label: t('Current password'), type: 'password', autocomplete: 'current-password', first: true });
  const next = textField({ label: t('New password'), type: 'password', autocomplete: 'new-password', help: t('At least 8 characters.') });
  const repeat = textField({ label: t('Repeat the new password'), type: 'password', autocomplete: 'new-password' });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const dialog = openDialog({ title: t('Change password'), content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {Event} */ event) => {
    event.preventDefault();
    try {
      if (next.input.value !== repeat.input.value) throw new Error(t('The two new passwords are different.'));
      await api('/api/password', { current: current.input.value, password: next.input.value });
      location.reload(); // The page needs the new session.
    } catch (error) { fill(problem, explain(error)); }
  } } }, current.element, next.element, repeat.element, h('p', { class: 'soft small' }, t('All other devices are logged out.')), problem,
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
    button({ label: t('Log out'), icon: 'log-out', onClick: () => { void attempt(async () => { await api('/api/logout', {}); location.reload(); }); } }))));
  return { element, stop: device.stop, open: (/** @type {string} */ place) => { if (place === 'connect') device.connect(); } };
}
