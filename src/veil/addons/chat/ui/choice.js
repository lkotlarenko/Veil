/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Which model answers, and whether somebody agrees to send their questions to a cloud.

import { t } from '../../kit/i18n.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').Model} Model */

const SERVICE = 'service:';
const ICONS = { here: 'monitor', home: 'house', cloud: 'cloud' };
const places = { here: () => t('On this computer. Nothing leaves it.'), home: () => t('In your home network'), cloud: () => t('On the internet') };

/** The service of a model, such as ``service:3``, or an empty text. @param {string} id */
const serviceOf = id => (id.startsWith(SERVICE) ? id.split('/')[0] : '');

/** What a chat shows about its model. @param {string} id @param {Model[]} models */
export function modelOf(id, models) {
  const found = models.find(one => one.id === id) || models.find(one => serviceOf(one.id) && serviceOf(one.id) === serviceOf(id));
  if (!found) return null;
  const name = serviceOf(id) ? id.slice(id.indexOf('/') + 1) || found.note : found.name;
  return { id, name, where: found.where, service: found.service ? found.note : '', icon: ICONS[found.where], sees: found.sees };
}

/** The model for a new chat: the last one, or the first one that stays on this computer. @param {string} usual @param {Model[]} models */
export const firstModel = (usual, models) => (modelOf(usual, models) ? usual : (models.find(({ where }) => where === 'here') || models.find(one => one.id.split('/')[1]) || models[0])?.id || '');

/**
 * Warn before anything goes to a cloud. Everybody decides that for themselves, once for each service.
 * @param {Host} host @param {string} id @param {Model[]} models @returns {Promise<boolean>}
 */
export async function agree(host, id, models) {
  const { h, icon, button } = host;
  const model = modelOf(id, models);
  let yes = false;
  const dialog = host.openDialog({ title: t`Send your questions to “${model?.service || ''}”?`, content: [
    h('p', { class: 'row' }, icon('cloud'), h('strong', { class: 'grow' }, t('What you write in this chat leaves your home.'))),
    h('ul', { class: 'stack stack-tight' },
      h('li', {}, t('Your questions, all earlier messages of the chat, and the files that you attach are sent to this service.')),
      h('li', {}, t('Its rules decide how long it keeps them, and whether it learns from them.')),
      h('li', {}, t('It may cost money. The owner of this Veil pays for it.'))),
    h('p', { class: 'soft' }, t('Do not send passwords, health data or things about other people that they would not want to be sent. A model on this computer keeps everything here.')),
    h('div', { class: 'dialog-actions' },
      button({ label: t('Do not send'), first: true, onClick: () => dialog.close() }),
      button({ label: t('I agree'), kind: 'primary', onClick: async () => { if (await host.attempt(() => host.api('allow', { model: id, allowed: true }))) { yes = true; dialog.close(); } } })),
  ] });
  await dialog.closed;
  return yes;
}

/** Let somebody choose a model. @param {Host} host @param {Model[]} models @param {string} current @returns {Promise<string | undefined>} */
export async function chooseModel(host, models, current) {
  const ALL = 'all:', MANAGE = 'manage';
  const services = models.filter(one => one.service);
  const options = [
    ...models.filter(one => !one.service || one.id.split('/')[1]).map(one => ({ value: one.id, label: one.name, note: one.service ? `${one.note} · ${places[one.where]()}` : [one.note, places[one.where]()].filter(Boolean).join(' · '), icon: ICONS[one.where] })),
    ...services.map(one => ({ value: `${ALL}${one.service}`, label: t`All models of ${one.note}`, note: places[one.where](), icon: 'list' })),
    { value: MANAGE, label: t('Download or manage models'), note: '', icon: 'brain' },
  ];
  const inside = options.some(one => one.value === current);
  if (!inside && modelOf(current, models)) { const model = /** @type {NonNullable<ReturnType<typeof modelOf>>} */ (modelOf(current, models)); if (current.split('/')[1]) options.unshift({ value: current, label: model.name, note: model.service, icon: model.icon }); }
  const chosen = await host.choose(t('Who answers?'), options, current);
  if (chosen === MANAGE) { host.go('models'); return undefined; }
  if (!chosen?.startsWith(ALL)) return chosen;
  const service = chosen.slice(ALL.length);
  /** @type {string[]} */
  let names = [];
  if (!await host.attempt(async () => { names = (await host.api(`service?${new URLSearchParams({ id: service })}`)).models; })) return undefined;
  if (!names.length) { host.toast(t('This service did not name any models.'), { problem: true }); return undefined; }
  return host.choose(t('Choose a model'), names.map(name => ({ value: `${SERVICE}${service}/${name}`, label: name })), current);
}
