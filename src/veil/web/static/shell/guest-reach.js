/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the page of an addon by other people may ask for outside of itself: a language model, a tool of another addon,
// the viewer, or another addon for its files and links. Somebody decides each of these in a dialog of Veil, which the addon cannot draw.

import { chooseReceiver, receivers } from '../components/send-to.js';
import { setupCard } from '../components/programs.js';
import { api, placeOf, VeilError } from '../kit/api.js';
import { choose } from '../kit/choose.js';
import { openDialog } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { noteJob } from '../kit/events.js';
import { t } from '../kit/i18n.js';
import { canSpeak } from '../kit/speak.js';
import { openViewer } from '../kit/viewer.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */
/** @typedef {{ id: string, name: string, note: string, where: 'here' | 'home' | 'cloud', sees: boolean, service?: string }} Model */
/** @typedef {{ addons: () => AddonInfo[], open: (id: string, files: import('../components/send-to.js').InputFile[]) => void, openLink: (id: string, url: string) => void }} Shell */

const MOST = 100;
const ICONS = { here: 'monitor', home: 'house', cloud: 'cloud' };
const places = { here: () => t('On this computer. Nothing leaves it.'), home: () => t('In your home network'), cloud: () => t('On the internet') };
/** What the larger helpers need. @type {Record<string, { programs: string[], reason: () => string }>} */
const HELPERS = {
  speech: { programs: ['ffmpeg', 'whisper'], reason: () => t('This is needed to write down speech.') },
  texts: { programs: ['tesseract'], reason: () => t('This is needed to read the text in pictures.') },
};
/** @param {Model[]} models @param {string} id */
const withName = (models, id) => models.find(one => one.id === id) || models.find(one => one.service && one.id.split('/')[0] === id.split('/')[0]);

/**
 * @param {{ addon: AddonInfo, base: string, shell: Shell, trusted: <T>(show: () => Promise<T>) => Promise<T> }} place
 * @returns {Record<string, (given: any) => unknown>}
 */
export function guestReach({ addon, base, shell, trusted }) {
  /** Ask once more, in words that say what happens. @param {string} title @param {import('../kit/dom.js').Child[]} content @param {string} yes */
  async function sure(title, content, yes) {
    let agreed = false;
    const dialog = openDialog({ title, content: [...content, h('div', { class: 'dialog-actions sticky' }, button({ label: t('Do not allow'), first: true, onClick: () => dialog.close() }), button({ label: yes, kind: 'primary', onClick: () => { agreed = true; dialog.close(); } }))] });
    dialog.body.classList.add('fill');
    await dialog.closed;
    return agreed;
  }

  async function chooseModel() {
    /** @type {{ models: Model[] }} */
    const { models } = await api(`${base}models`);
    if (!models.length) throw new VeilError(t('There is no language model yet. The owner of this Veil can add one in Chat or under Services in the settings.'), 'no_model');
    const ALL = 'all:';
    const options = [
      ...models.filter(one => !one.service || one.id.split('/')[1]).map(one => ({ value: one.id, label: one.name, note: [one.note, places[one.where]()].filter(Boolean).join(' · '), icon: ICONS[one.where] })),
      ...models.filter(one => one.service).map(one => ({ value: ALL + one.service, label: t`All models of ${one.note}`, note: places[one.where](), icon: 'list' })),
    ];
    let id = await choose(t`Which model may “${addon.name}” use?`, options, '');
    if (id?.startsWith(ALL)) {
      const service = id.slice(ALL.length);
      const { names } = await api(`${base}models?${new URLSearchParams({ service })}`);
      if (!names.length) throw new VeilError(t('This service did not name any models.'), '');
      id = await choose(t('Choose a model'), names.map((/** @type {string} */ name) => ({ value: `service:${service}/${name}`, label: name })), '');
    }
    const model = id && withName(models, id);
    if (!id || !model) return null;
    if (model.where !== 'here') {
      const agreed = await sure(t`Let “${addon.name}” send texts to “${model.note}”?`, [
        h('p', { class: 'row' }, icon(ICONS[model.where]), h('strong', { class: 'grow' }, model.where === 'cloud' ? t('What you write in this addon leaves your home.') : t('What you write in this addon goes to another computer in your home.'))),
        h('ul', { class: 'stack stack-tight' }, h('li', {}, t('The addon decides what it sends: your words, and everything else that it can read.')),
          model.where === 'cloud' && h('li', {}, t('Its rules decide how long it keeps them, and whether it learns from them.')), model.where === 'cloud' && h('li', {}, t('It may cost money. The owner of this Veil pays for it.')))], t('I agree'));
      if (!agreed) return null;
    }
    const { ok: _, ...chosen } = await api(`${base}models`, { model: id });
    return chosen;
  }

  /** @param {string} name @param {unknown} given */
  async function useTool(name, given) {
    const values = given && typeof given === 'object' && !Array.isArray(given) ? given : {};
    const { answer } = await api(`${base}ask`, { service: 'tools.list', given: {} });
    const tool = answer.find((/** @type {{ name: string }} */ one) => one.name === name);
    if (!tool) throw new VeilError(t('This tool is not there any more.'), '');
    const agreed = await sure(t`Let “${addon.name}” do this?`, [
      h('p', { class: 'row' }, icon(tool.annotations.readOnlyHint ? 'search' : 'pencil'), h('strong', { class: 'grow any-name' }, `${tool.source} · ${tool.title}`)),
      h('p', { class: 'soft' }, tool.annotations.readOnlyHint ? t('The addon learns what is found.') : t('This changes something in the other tool.')),
      Object.keys(values).length > 0 && h('dl', { class: 'facts' }, Object.entries(values).flatMap(([key, value]) => [h('dt', {}, tool.inputSchema?.properties?.[key]?.title || key), h('dd', { class: 'any-name reach-value' }, typeof value === 'string' ? value : JSON.stringify(value))]))], t('Allow once'));
    if (!agreed) return { job: null };
    const { job } = await api(`${base}tool`, { name, arguments: values });
    noteJob(job);
    return { job };
  }

  /** Files of its own, as other addons know them. @param {unknown} ids */
  const ownFiles = async ids => {
    const wanted = (Array.isArray(ids) ? ids : [ids]).map(String).slice(0, MOST);
    const found = await Promise.all(wanted.map(async id => (await api(`${base}ask`, { service: 'library.about', given: { id } })).answer));
    return found.map(file => ({ ref: `${addon.id}:${file.id}`, name: file.name, kind: file.kind, size: file.size, thumb: '' }));
  };

  return {
    'models.choose': () => trusted(chooseModel),
    'models.forget': ({ id }) => api(`${base}models/forget`, { model: String(id) }),
    'models.ask': async given => { const { job } = await api(`${base}think`, given); noteJob(job); return { job }; },
    'tools.use': ({ name, given }) => trusted(() => useTool(String(name), given)),
    'library.send': ({ ids }) => trusted(async () => {
      const files = await ownFiles(ids);
      const others = receivers(shell.addons(), files, addon.id);
      if (!files.length || !others.length) throw new VeilError(t('No other tool can do something with this file.'), '');
      const chosen = await chooseReceiver(others, files, [], t`The files come from “${addon.name}”.`);
      if (chosen) shell.open(chosen.id, files);
      return Boolean(chosen);
    }),
    'link.send': ({ url }) => trusted(async () => {
      let address = null;
      try { address = new URL(String(url)); } catch { /* Said below. */ }
      if (!address || !['https:', 'http:'].includes(address.protocol)) throw new VeilError(t('This is no address of a website.'), '');
      const tools = shell.addons().filter(one => one.links && one.id !== addon.id);
      if (!tools.length) throw new VeilError(t('No other tool can do something with this address.'), '');
      const chosen = await choose(t('What would you like to do?'), tools.map(one => ({ value: one.id, label: one.links?.action || one.name, note: address.href.slice(0, 200), icon: one.icon })), '');
      if (chosen) shell.openLink(chosen, address.href);
      return Boolean(chosen);
    }),
    'speech.listen': () => trusted(async () => {
      if (!addon.frame?.listens) throw new VeilError(t('This addon has no permission for that.'), 'permission');
      if (!canSpeak()) throw new VeilError(t('This device cannot listen.'), '');
      const { listening } = await import('../components/listening.js');
      return listening({ from: addon.name });
    }),
    view: ({ files, start }) => trusted(async () => {
      /** @type {{ name: string, sources: { url: string, kind: string }[], download: string }[]} */
      const shown = (Array.isArray(files) ? files : []).slice(0, 1000).flatMap(file => {
        const inside = typeof file?.file === 'string';
        const id = String(inside ? file.file : file?.id);
        if (!/^[a-zA-Z0-9]{1,64}$/.test(id) || !['image', 'video'].includes(file.kind)) return [];
        const url = placeOf(`${base}${inside ? 'folder' : 'library'}/${id}`);
        return [{ name: String(file.name).slice(0, 200), sources: [{ url, kind: file.kind }], download: url }];
      });
      if (!shown.length) throw new VeilError(t('There is nothing here that Veil can show.'), '');
      return openViewer({ count: () => shown.length, item: at => shown[at] }, Math.max(0, Math.min(shown.length - 1, Math.trunc(Number(start)) || 0)));
    }),
    'helper.setup': ({ name }) => trusted(async () => {
      const helper = Object.hasOwn(HELPERS, name) ? HELPERS[name] : null;
      if (!helper) throw new VeilError(t('Veil does not know this question.'), '');
      let ready = false;
      const card = await setupCard({ programs: helper.programs, reason: helper.reason(), ready: () => { ready = true; dialog.close(); } });
      if (!card) return true;
      const area = h('div', { class: 'stack fill' });
      fill(area, card);
      const dialog = openDialog({ title: t('One step to set up'), content: [area] });
      dialog.body.classList.add('fill');
      await dialog.closed;
      return ready;
    }),
  };
}
