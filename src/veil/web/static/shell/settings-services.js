/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Clouds and devices at home where Veil may keep files, or that describe pictures. The server describes the forms.

import { api } from '../kit/api.js';
import { ask, openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { onNews } from '../kit/events.js';
import { switchField, textField } from '../kit/form.js';
import { t, together } from '../kit/i18n.js';
import { attempt, section } from './settings-parts.js';

/** @typedef {{ name: string, kind: 'text' | 'address' | 'secret' | 'switch', label: string, help: string, required: boolean, default: any, placeholder: string }} Field */
/** @typedef {{ id: string, name: string, note: string, values: Record<string, any>, labels: Record<string, string>, helps: Record<string, string> }} Preset */
/** @typedef {{ type: string, name: string, note: string, purpose: string, fields: Field[], presets: Preset[] }} ServiceType */
/** @typedef {{ id: string, type: string, type_name: string, purpose: string, name: string, values: Record<string, any>, ready: boolean, used_by: string[] }} Service */

/** What the other kinds are there for. Nobody has to choose them in the settings of an addon. @type {Record<string, string>} */
const READY = { vision: t('Ready for everything that describes pictures.'), chat: t('Ready for everything that uses a language model.'), tools: t('You switch it on in a chat with an agent.'), search: t('Ready for every search on the web.') };

/** The form for a new service, or for one that is there. @param {ServiceType} type @param {Preset | null} preset @param {Service | null} service @param {(services: Service[]) => void} saved */
function openForm(type, preset, service, saved) {
  const name = textField({ label: t('Name'), help: t('How you want to call it in Veil.'), value: service?.name || (preset && preset.id !== type.type ? preset.name : type.name), maxLength: 60, first: !service });
  const fields = type.fields.map(field => {
    const label = preset?.labels[field.name] || field.label;
    const value = service ? service.values[field.name] ?? '' : preset?.values[field.name] ?? field.default;
    if (field.kind === 'switch') {
      const made = switchField({ label, help: field.help, checked: !!value, onChange: () => draw() });
      return { field, element: made.element, read: () => made.input.checked };
    }
    const made = textField({ label, help: preset?.helps[field.name] || field.help, value: field.kind === 'secret' ? '' : value, type: field.kind === 'secret' ? 'password' : 'text',
      inputMode: field.kind === 'address' ? 'url' : 'text', autocomplete: field.kind === 'secret' ? 'new-password' : 'off',
      placeholder: field.kind === 'secret' && service?.ready ? t('Saved. Leave it empty to keep it.') : field.placeholder });
    return { field, element: made.element, read: () => made.input.value };
  });
  const find = (/** @type {string} */ key) => fields.find(item => item.field.name === key);
  const warning = h('p', { class: 'problem small' }, t('Without encryption, others in your network can read what Veil sends, also your password or key.'));
  /** Whether a switch counts: nothing on this computer is at home, and only what is at home may do without encryption. @param {string} name @returns {boolean} */
  const counts = name => (name === 'home' ? !find('here')?.read() : name === 'plain' ? counts('home') && !!find('home')?.read() : true);
  /** Shows only the switches that matter. */
  const draw = () => {
    const [here, home, plain] = [find('here'), find('home'), find('plain')];
    if (!home || !plain) return;
    home.element.hidden = !!here?.read();
    plain.element.hidden = !counts('plain');
    warning.hidden = plain.element.hidden || !plain.read();
  };
  const values = () => Object.fromEntries(fields.map(({ field, read }) => [field.name, counts(field.name) && read()]));
  const result = h('p', { role: 'status' });
  /** @type {HTMLButtonElement[]} */
  let buttons = [];
  /** @param {string} waiting @param {() => Promise<void>} work */
  const run = async (waiting, work) => {
    buttons.forEach(item => { item.disabled = true; });
    fill(result, icon('loader-circle', 'spinner'), waiting);
    result.className = 'row';
    try { await work(); } catch (error) { result.className = 'problem'; fill(result, explain(error)); }
    buttons.forEach(item => { item.disabled = false; });
  };
  const place = { type: type.type, id: service?.id || '' };
  const test = button({ label: t('Test connection'), icon: 'globe', onClick: () => { void run(t('Asking the service…'), async () => {
    await api('/api/services/test', { ...place, values: values() });
    fill(result, icon('circle-check'), t('It works.'));
  }).then(() => test.focus()); } });
  const save = button({ label: t('Save'), type: 'submit', kind: 'primary' });
  buttons = [test, save];
  draw();
  const dialog = openDialog({ title: service ? t`Change ${service.name}` : preset?.name || type.name, content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: (/** @type {Event} */ event) => {
    event.preventDefault();
    if (save.disabled) return;
    void run(t('Trying it out…'), async () => {
      const { services } = await api('/api/services', { ...place, name: name.input.value, values: values() });
      saved(services);
      dialog.close();
      toast(t('Saved.'));
    });
  } } }, preset && h('p', { class: 'soft' }, preset.note), name.element, fields.flatMap(({ element, field }) => (field.name === 'plain' ? [element, warning] : [element])),
  h('p', { class: 'soft small' }, t('Passwords and keys are stored encrypted on the computer with Veil. No page ever shows them again.')), result, h('div', { class: 'dialog-actions' }, test, save))] });
}

/** @param {ServiceType[]} types @param {(services: Service[]) => void} saved */
function openChoice(types, saved) {
  const dialog = openDialog({ title: t('What would you like to connect?'), content: types.map(type => h('section', { class: 'stack stack-tight fill', 'aria-label': type.name }, h('h3', {}, type.name), type.note && h('p', { class: 'soft small' }, type.note),
    type.presets.map(preset => h('button', { type: 'button', class: 'preset', on: { click: () => { dialog.close(); openForm(type, preset, null, saved); } } },
      icon(preset.values.home || preset.values.here ? 'hard-drive' : 'cloud'), h('span', { class: 'grow' }, h('strong', {}, preset.name), h('br'), h('span', { class: 'soft small' }, preset.note)))))) });
}

export function servicesPart() {
  /** @type {ServiceType[]} */
  let types = [];
  const list = h('ul', { class: 'stack fill' });
  /** @param {Service[]} services */
  const show = services => {
    const focused = list.contains(document.activeElement);
    fill(list, services.map(service => h('li', { class: 'card stack fill' },
      h('div', { class: 'row' }, icon(service.values.home || service.values.here ? 'hard-drive' : 'cloud'), h('div', { class: 'grow' }, h('h3', { class: 'any-name' }, service.name), h('p', { class: 'soft small any-name' }, `${service.type_name} · ${service.values.url}`))),
      h('p', { class: 'soft small' }, service.used_by.length ? t`Used by ${together(service.used_by)}.` : READY[service.purpose] || t('Nothing uses it yet.')),
      !service.ready && h('p', { class: 'problem small' }, t('Its password or key is missing. Choose “Change” and enter it again.')),
      service.values.plain && h('p', { class: 'problem small' }, t('The connection is not encrypted.')),
      h('div', { class: 'row' },
        button({ label: t('Test connection'), about: service.name, icon: 'globe', disabled: !service.ready, onClick: () => { void attempt(async () => { toast(t('Asking the service…')); await api('/api/services/test', { id: service.id, values: service.values }); toast(t`${service.name} works.`); }); } }),
        button({ label: t('Change'), about: service.name, icon: 'pencil', onClick: () => { const type = types.find(item => item.type === service.type); if (type) openForm(type, null, service, show); } }),
        button({ label: t('Remove'), about: service.name, icon: 'trash', kind: 'quiet', onClick: () => { void attempt(async () => {
          if (await ask({ title: t`Remove ${service.name}?`, text: t('Veil forgets the address and the password. What it stored there stays.'), confirm: t('Remove') })) show((await api('/api/services/remove', { id: service.id })).services);
        }); } })))));
    empty.hidden = services.length > 0;
    if (focused && !list.contains(document.activeElement)) add.focus();
  };
  const empty = h('p', { class: 'soft' }, t('Nothing is connected. Veil works without it.'));
  const add = button({ label: t('Connect a service'), icon: 'plus', kind: 'primary', onClick: () => { openChoice(types, show); } });
  const load = () => attempt(async () => { const reply = await api('/api/services'); types = reply.types; show(reply.services); });
  void load();
  const element = h('div', { class: 'settings-part' }, section(t('Services'), 'cloud',
    h('p', { class: 'soft' }, t('Connect a cloud or a device at home that stores files. Drop can keep its files there, and Veil can put backups there. Veil only touches its own folders. You can also connect programs and clouds with language models or that describe pictures, and servers with tools for a chat.')), empty, h('div', {}, add)), list);
  return { element, stop: onNews('services', () => { void load(); }) };
}
