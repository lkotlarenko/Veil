/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The settings page. Settings of addons come from the addons themselves.

import { programsSection } from '../components/programs.js';
import { api } from '../kit/api.js';
import { ask, openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { choiceField, settingsForm, switchField, textField } from '../kit/form.js';
import { prefs, setPrefs } from '../kit/prefs.js';
import { deviceName, networkSwitch, openCertificateGuide, openConnect } from './connect.js';
import { onNews } from '../kit/events.js';
import { openUninstall, updatesSection } from './upkeep.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */

/**
 * @param {string} title
 * @param {string} name of the icon
 * @param {...(import('../kit/dom.js').Child | import('../kit/dom.js').Child[])} content
 */
function section(title, name, ...content) {
  return h('section', { class: 'card' }, h('h2', { class: 'row' }, icon(name), title), ...content);
}

/** Run something and show what went wrong. @param {() => Promise<unknown>} action */
async function attempt(action) {
  try { await action(); } catch (error) { toast(explain(error), { problem: true }); }
}

function appearance() {
  const range = h('input', { type: 'range', class: 'range', min: 8, max: 60, step: 4, value: prefs.blurLevel, on: { input: () => setPrefs({ blurLevel: Number(range.value) }) } });
  return section('Appearance', 'palette',
    choiceField({ label: 'Colours', options: [['system', 'Like this device'], ['light', 'Light'], ['dark', 'Dark']], value: prefs.theme, onChange: theme => setPrefs({ theme }) }),
    switchField({ label: 'Blur pictures and videos', help: 'Useful when somebody is looking over your shoulder.', checked: prefs.blur, onChange: blur => setPrefs({ blur }) }).element,
    h('label', { class: 'field' }, h('span', { class: 'label' }, 'Strength of the blur'), range),
    h('p', { class: 'soft small' }, 'These choices apply only to this device.'));
}

function controls() {
  const keys = [['Arrow keys', 'Move'], ['Enter', 'Open or press'], ['Escape', 'Back'], ['/', 'Search'], ['[ and ]', 'Previous or next page'], ['+ and −', 'Scroll or zoom'],
    ['S, I, B, F, M', 'In the viewer: save, details, blur, full screen, sound'], ['Space', 'In the viewer: play or pause']];
  return section('Controls', 'gamepad-2',
    choiceField({ label: 'On-screen keyboard', options: [['auto', 'With a gamepad'], ['always', 'Always'], ['never', 'Never']], value: prefs.keyboard, onChange: keyboard => setPrefs({ keyboard }) }),
    h('p', { class: 'soft' }, 'Connect a gamepad and press any button. The bottom of the page then shows what each button does.'),
    h('details', {}, h('summary', {}, 'Keyboard shortcuts'), h('ul', { class: 'list' }, keys.map(([key, text]) => h('li', {}, h('strong', { class: 'grow' }, key), h('span', { class: 'grow' }, text))))));
}

/** @param {AddonInfo} addon @param {(addon: AddonInfo) => void} changed */
function addonSection(addon, changed) {
  return section(addon.name, addon.icon, settingsForm({ settings: addon.settings, values: addon.values, save: async values => {
    addon.values = (await api('/api/settings', { addon: addon.id, values })).values;
    changed(addon);
    toast('Saved.');
  } }));
}

function devices() {
  const top = h('div', { class: 'stack fill' });
  const list = h('ul', { class: 'list' });
  const loadSessions = async () => {
    const { sessions } = await api('/api/sessions');
    fill(list, sessions.map((/** @type {any} */ session) => h('li', {},
      icon(/iPhone|iPad|Android/.test(session.device) ? 'smartphone' : 'monitor'),
      h('div', { class: 'grow' }, h('p', {}, `${deviceName(session.device)}${session.current ? ' (this device)' : ''}`),
        h('p', { class: 'soft small' }, `Since ${new Date(session.started_at * 1000).toLocaleString()} · ${session.address}`)),
      button({ label: `Log out ${deviceName(session.device)}`, icon: 'log-out', iconOnly: true, kind: 'quiet', onClick: () => { void attempt(async () => {
        await api('/api/sessions/end', { id: session.id });
        if (session.current) location.reload(); else await loadSessions();
      }); } }))));
  };
  /** @param {import('./connect.js').Network} network */
  const showNetwork = network => fill(top, networkSwitch(network, showNetwork),
    network.enabled && network.address && h('p', { class: 'soft' }, 'Address on your Wi-Fi: ', h('strong', {}, network.address)));
  void attempt(async () => { showNetwork(await api('/api/network')); await loadSessions(); });
  const element = section('Devices', 'smartphone', top,
    h('div', { class: 'row' }, button({ label: 'Connect a phone', icon: 'smartphone', kind: 'primary', onClick: () => { void openConnect(showNetwork); } }),
      button({ label: 'Remove the browser warning', icon: 'shield-check', onClick: () => { void openCertificateGuide(); } })),
    h('h3', {}, 'Logged in now'), list,
    h('div', {}, button({ label: 'Log out all devices', kind: 'danger', onClick: () => { void attempt(async () => {
      if (await ask({ title: 'Log out all devices?', text: 'Every device, also this one, has to log in again.', confirm: 'Log out all' })) { await api('/api/logout-all', {}); location.reload(); }
    }); } })));
  return { element, connect: () => { void openConnect(showNetwork); }, stop: onNews('paired', () => { void attempt(loadSessions); }) };
}

const STARTUP = {
  on: 'Veil starts when you log in to this computer.',
  off: 'Veil only runs after you open it.',
  other: 'Another copy of Veil starts when you log in. Switch this on to use this copy instead.',
  unavailable: 'This system offers no simple way to do this.',
};

function background() {
  const area = h('div', { class: 'stack fill' });
  /** @param {{ state: keyof typeof STARTUP }} startup */
  const show = ({ state }) => {
    const { element, input } = switchField({
      label: 'Run Veil automatically in the background', help: STARTUP[state], checked: state === 'on', disabled: state === 'unavailable',
      onChange: enabled => { void attempt(async () => {
        try { show(await api('/api/startup', { enabled })); } catch (error) { input.checked = !enabled; throw error; }
      }); },
    });
    fill(area, element, state === 'other' && h('div', {}, button({ label: 'Remove the other one', onClick: () => { void attempt(async () => show(await api('/api/startup', { enabled: false }))); } })));
  };
  const uninstall = h('div', {});
  void attempt(async () => show(await api('/api/startup')));
  void attempt(async () => {
    if ((await api('/api/update')).can_remove) fill(uninstall, button({ label: 'Uninstall Veil', icon: 'trash', kind: 'danger', onClick: () => { void attempt(openUninstall); } }));
  });
  return section('This computer', 'power', area,
    h('div', { class: 'stack stack-tight' }, h('p', { class: 'soft small' }, 'Closing this page does not end Veil.'),
      button({ label: 'Quit Veil', icon: 'power', kind: 'danger', onClick: () => { void attempt(async () => {
        if (!await ask({ title: 'Quit Veil?', text: 'All devices lose the connection until Veil is opened again on the computer.', confirm: 'Quit' })) return;
        await api('/api/quit', {});
        fill(document.body, h('div', { class: 'empty' }, icon('power'), h('h1', {}, 'Veil has ended'), h('p', { class: 'soft' }, 'You can close this page.')));
      }); } })), uninstall);
}

function openPasswordDialog() {
  const current = textField({ label: 'Current password', type: 'password', autocomplete: 'current-password', first: true });
  const next = textField({ label: 'New password', type: 'password', autocomplete: 'new-password', help: 'At least 8 characters.' });
  const repeat = textField({ label: 'Repeat the new password', type: 'password', autocomplete: 'new-password' });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const dialog = openDialog({ title: 'Change password', content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {Event} */ event) => {
    event.preventDefault();
    try {
      if (next.input.value !== repeat.input.value) throw new Error('The two new passwords are different.');
      await api('/api/password', { current: current.input.value, password: next.input.value });
      location.reload(); // The page needs the new session.
    } catch (error) { fill(problem, explain(error)); }
  } } }, current.element, next.element, repeat.element, h('p', { class: 'soft small' }, 'All other devices are logged out.'), problem,
  h('div', { class: 'dialog-actions' }, button({ label: 'Change password', type: 'submit', kind: 'primary' })))] });
  return dialog;
}

function openOwnCertificate() {
  const certificate = textField({ label: 'Certificate', multiline: true, placeholder: '-----BEGIN CERTIFICATE-----', first: true });
  const key = textField({ label: 'Private key', multiline: true, help: 'It is stored encrypted on the computer where Veil runs.' });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const names = h('p', { class: 'soft' });
  const remove = button({ label: 'Remove it', kind: 'danger', onClick: () => { void send('/api/certificate/own/remove', {}); } });
  /** @param {string} path @param {Record<string, unknown>} [data] */
  const send = async (path, data) => {
    fill(problem);
    try {
      const { own_names: own } = await api(path, data);
      remove.hidden = !own.length;
      fill(names, own.length ? `In use for: ${own.join(', ')}` : 'Veil uses its own certificate now, which is right for almost everybody. This is for people who have a domain.');
      if (data) toast('Saved.');
    } catch (error) { fill(problem, explain(error)); }
  };
  remove.hidden = true;
  openDialog({ title: 'Own certificate', content: [names, h('form', { class: 'stack fill', noValidate: true, on: { submit: (/** @type {Event} */ event) => {
    event.preventDefault();
    void send('/api/certificate/own', { certificate: certificate.input.value, key: key.input.value });
  } } }, certificate.element, key.element, problem, h('div', { class: 'dialog-actions' }, remove, button({ label: 'Use it', type: 'submit', kind: 'primary' })))] });
  void send('/api/certificate/status');
}

/**
 * @param {AddonInfo[]} addons
 * @param {string} version
 * @param {(addon: AddonInfo) => void} changed
 */
export function settingsPage(addons, version, changed) {
  const device = devices();
  const programs = programsSection();
  const updates = updatesSection();
  const updatesCard = section('Updates', 'refresh-cw', updates.element);
  void attempt(updates.load);
  void attempt(programs.load);
  const element = h('div', { class: 'settings' }, h('h1', { tabIndex: -1 }, 'Settings'),
    addons.filter(addon => addon.settings.length).map(addon => addonSection(addon, changed)),
    section('Helper programs', 'wrench', programs.element), device.element, appearance(), controls(), updatesCard, background(),
    section('Security', 'key-round', h('div', { class: 'row' },
      button({ label: 'Change password', onClick: () => { openPasswordDialog(); } }),
      button({ label: 'Own certificate', kind: 'quiet', onClick: openOwnCertificate }),
      button({ label: 'Log out', icon: 'log-out', onClick: () => { void attempt(async () => { await api('/api/logout', {}); location.reload(); }); } }))),
    section('About', 'info', h('p', {}, `Veil ${version}`), h('p', { class: 'soft' }, 'Free software by Elly and contributors, under the AGPL-3.0. ',
      h('a', { href: 'https://github.com/lkotlarenko/Veil', target: '_blank', rel: 'noopener noreferrer' }, 'Source code'))));
  /** Go to one part of the settings. The icon next to the clock links to them. @param {string} path */
  const show = path => {
    if (path === 'updates') {
      updatesCard.tabIndex = -1;
      updatesCard.focus();
      updatesCard.scrollIntoView({ block: 'start' });
    } else if (path === 'connect') device.connect();
    else if (path === 'uninstall') void attempt(openUninstall);
  };
  return { element, show, stop: device.stop };
}
