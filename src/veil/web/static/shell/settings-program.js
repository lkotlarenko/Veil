/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The program itself: how it starts and ends, updates, its address, and how to remove it.

import { programsSection } from '../components/programs.js';
import { api } from '../kit/api.js';
import { ask } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { switchField, textField } from '../kit/form.js';
import { moveTo } from './moving.js';
import { computerSection } from './settings-computer.js';
import { attempt, section } from './settings-parts.js';
import { openUninstall, updatesSection, whyNotRemoved } from './upkeep.js';

const STARTUP = {
  on: 'Veil starts when you log in to this computer.',
  off: 'Veil only runs after you open it.',
  other: 'Another copy of Veil starts when you log in. Switch this on to use this copy instead.',
  unavailable: 'This system offers no simple way to do this.',
};

function background() {
  const area = h('div', { class: 'stack fill' });
  /** @param {{ state: keyof typeof STARTUP, icon: boolean | null }} startup */
  const show = ({ state, icon: shown }) => {
    const { element, input } = switchField({
      label: 'Run Veil automatically in the background', help: STARTUP[state], checked: state === 'on', disabled: state === 'unavailable',
      onChange: enabled => { void attempt(async () => {
        try { show(await api('/api/startup', { enabled })); } catch (error) { input.checked = !enabled; throw error; }
      }); },
    });
    const iconSwitch = shown !== null && switchField({
      label: 'Show the icon next to the clock', checked: shown,
      help: shown ? 'It opens Veil, shows its state and can stop it.' : 'Veil runs without an icon. Open Veil on this computer again to come back to this page.',
      onChange: on => { void attempt(async () => show(await api('/api/icon', { enabled: on }))); },
    }).element;
    fill(area, element, state === 'other' && h('div', {}, button({ label: 'Remove the other one', onClick: () => { void attempt(async () => show(await api('/api/startup', { enabled: false }))); } })), iconSwitch);
  };
  void attempt(async () => show(await api('/api/startup')));
  return section('This computer', 'power', area,
    h('div', { class: 'stack stack-tight' }, h('p', { class: 'soft small' }, 'Closing this page does not end Veil.'),
      button({ label: 'Quit Veil', icon: 'power', kind: 'danger', onClick: () => { void attempt(async () => {
        if (!await ask({ title: 'Quit Veil?', text: 'All devices lose the connection until Veil is opened again on the computer.', confirm: 'Quit' })) return;
        await api('/api/quit', {});
        fill(document.body, h('div', { class: 'empty' }, icon('power'), h('h1', {}, 'Veil has ended'), h('p', { class: 'soft' }, 'You can close this page.')));
      }); } })));
}

/** Another port, for people whose usual one is taken or blocked. */
function address() {
  const area = h('div', { class: 'stack fill' });
  /** @param {import('./connect.js').Network} network */
  const show = network => {
    const field = textField({ label: 'Port', type: 'number', inputMode: 'numeric', min: 1024, max: 49151, value: network.usual_port, disabled: !network.can_change_port,
      help: network.can_change_port ? `The number at the end of Veil's address. The usual one is 8765.` : 'This was chosen when Veil was started and cannot be changed here.' });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const save = async (/** @type {Event} */ event) => {
      event.preventDefault();
      fill(problem);
      const port = Number(field.input.value);
      if (port === network.port) return;
      if (!await ask({ title: `Move Veil to port ${port}?`, text: 'This page opens again at the new address. Bookmarks and other devices have to use the new address too. For ten minutes, the old one still leads there.', confirm: 'Move' })) return;
      try { await moveTo((await api('/api/port', { port })).port); } catch (error) { fill(problem, explain(error)); field.input.focus(); }
    };
    fill(area, network.port !== network.usual_port && h('p', { class: 'row' }, icon('info'), h('span', { class: 'grow' }, `Another program uses port ${network.usual_port}, so Veil runs at ${network.port} this time.`)),
      h('form', { class: 'stack fill', noValidate: true, on: { submit: save } }, field.element, problem, network.can_change_port && h('div', {}, button({ label: 'Change port', type: 'submit' }))));
  };
  void attempt(async () => show(await api('/api/network')));
  return section('Address of Veil', 'link', area);
}

/** The cards about the program. How it runs is up to the owner. @param {import('./settings-addons.js').AddonList} list */
export function programCards({ version, person }) {
  const forOwner = () => {
    const updates = updatesSection();
    void attempt(updates.load);
    return [background(), section('Updates', 'refresh-cw', updates.element)];
  };
  return [...(person.owner ? forOwner() : []),
    section('About', 'info', h('p', {}, `Veil ${version}`), h('p', { class: 'soft' }, 'Free software by Elly and contributors, under the AGPL-3.0. ',
      h('a', { href: 'https://github.com/lkotlarenko/Veil', target: '_blank', rel: 'noopener noreferrer' }, 'Source code')))];
}

/** What most people never need. @returns {import('./settings.js').Part} */
export function advancedPart() {
  const programs = programsSection();
  void attempt(programs.load);
  const removal = h('div', { class: 'stack fill' });
  void attempt(async () => {
    const update = await api('/api/update');
    fill(removal, update.can_remove ? [h('p', { class: 'soft' }, 'Veil asks first what should happen to your settings and saved items. Your folders with pictures and videos are never touched.'),
      h('div', {}, button({ label: 'Uninstall Veil', icon: 'trash', kind: 'danger', onClick: () => { void attempt(openUninstall); } }))] : h('p', { class: 'soft' }, whyNotRemoved(update)));
  });
  return { element: h('div', { class: 'settings-part' }, computerSection(), address(), section('Helper programs', 'wrench', programs.element),
    section('Your own tool', 'hammer', h('p', { class: 'soft' }, 'Can you write some JavaScript? Then you can make an addon of your own. The studio shows how, and gives you the first files.'), h('div', {}, h('a', { class: 'button', href: '#/settings/studio' }, icon('hammer'), 'Build an addon'))),
    section('Remove Veil', 'trash', removal)),
  open: place => { if (place === 'uninstall') void attempt(openUninstall); } };
}
