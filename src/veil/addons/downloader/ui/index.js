/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Paste an address, see what the page offers, choose, save.

import { many, t } from '../../kit/i18n.js';
import { createChoices } from './choices.js';
import { createHistory } from './history.js';
import { createList, length } from './list.js';
import { createSpeechWish } from './speech.js';

/**
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 * @typedef {{ url: string, title: string, by: string, site: string, duration: number, items?: import('./list.js').Item[], more?: boolean } & import('./choices.js').Offer} Found
 * @typedef {{ name: string, state: 'done' | 'failed', after: number, note: string, id: number | null }} File
 */

const LAST_PLACE = 'veil.downloader.sound-place'; // The addon that got the last sound.

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button, icon, textField, toast, explain, sizeText, manyField, attempt, jobCard, jobProblem, downloadJob } = host;
  const area = h('div', { class: 'stack fill' });
  const folder = host.folderField({ inside: t('Downloads') });
  let following = '';
  let address = '';
  /** What the page learned at last. @type {{ presets: import('./choices.js').Preset[], keepers: { id: string, name: string, kinds?: string[] }[], libraries: import('../../../web/static/components/sound-place.js').Library[] }} */
  let state = { presets: [], keepers: [], libraries: [] };

  /** Before anything else, the owner has to want this. */
  function drawOff() {
    const allow = button({ label: t('Switch it on'), kind: 'primary', first: true, onClick: async () => {
      allow.disabled = true;
      try { await host.saveSettings({ enabled: true }); tabs.hidden = false; await draw(); host.focusElement(/** @type {HTMLElement} */ (area.querySelector('input, button'))); } catch (error) { allow.disabled = false; toast(explain(error), { problem: true }); }
    } });
    fill(area, h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('info'), t('Before you start')),
      h('p', {}, t('The Media Downloader is switched off until you want it.')),
      h('ul', { class: 'stack stack-tight' },
        h('li', {}, t('Only save videos that you may copy, such as your own, freely licensed ones, or with permission.')),
        h('li', {}, t('Veil does not get around copy protection and does not use your accounts.')),
        h('li', {}, t('The website sees the address of your internet connection, as with every visit.'))),
      h('div', {}, allow), h('p', { class: 'soft small' }, t('You can switch it off again in the settings.'))));
  }

  /** What to do if a download did not work. @param {Job} job @param {() => void} again */
  function problem(job, again) {
    const back = jobProblem(job, { label: t('Back'), run: () => { drawForm(); } });
    if (job.state !== 'failed' || !job.result.newer_helps) return back;
    if (!host.isOwner) return [...back, h('p', { class: 'soft small' }, t('A newer version of yt-dlp can help. Ask the owner of this Veil to update it in the settings.'))];
    const renew = button({ label: t('Update yt-dlp and try again'), icon: 'cloud-download', onClick: async () => {
      renew.disabled = true;
      try { await host.renewProgram(area, 'yt-dlp', again); } catch (error) { renew.disabled = false; toast(explain(error), { problem: true }); }
    } });
    return [...back, h('p', { class: 'soft small' }, t('Websites change often, and a newer version of yt-dlp can help.')), h('div', {}, renew)];
  }

  /** @param {Job} job @param {(job: Job) => import('../../../web/static/kit/dom.js').Child[]} finished @param {() => void} again starts the same task once more */
  function follow(job, finished, again) {
    following = job.id;
    const { element } = jobCard(job, now => { following = ''; return now.state === 'succeeded' ? finished(now) : problem(now, again); });
    fill(area, element);
    host.focusElement(/** @type {HTMLElement} */ (element.querySelector('button, input')));
  }

  async function look() {
    try { follow((await host.api('look', { url: address })).job, drawFound, () => { void look(); }); } catch (error) { toast(explain(error), { problem: true }); if (!area.querySelector('form')) drawForm(); }
  }

  function drawForm() {
    const field = textField({ label: t('Address of the page'), type: 'url', inputMode: 'url', value: address, placeholder: 'https://', autocomplete: 'off', maxLength: 2000 });
    const go = button({ label: t('Look for videos'), icon: 'search', kind: 'primary', type: 'submit' });
    const form = h('form', { class: 'card stack fill', on: { submit: async (/** @type {Event} */ event) => {
      event.preventDefault();
      address = field.input.value.trim();
      go.disabled = true;
      await look();
      go.disabled = false;
    } } }, field.element, h('p', { class: 'soft small' }, t('Open the video in your browser, copy its address and paste it here. A playlist or a channel works, too.')), h('div', {}, go));
    fill(area, form);
    host.focusElement(field.input);
  }

  /** The addons that take such a file. @param {string} kind */
  const keepersOf = kind => state.keepers.filter(({ kinds }) => !kinds || kinds.includes(kind));

  /** Save what somebody chose. @param {Record<string, unknown>} order */
  async function start(order) {
    try {
      const { job } = await host.api('start', order);
      state = await host.api('state').catch(() => state);
      follow(job, drawSaved, () => { void start(order); });
    } catch (error) { toast(explain(error), { problem: true }); }
  }

  /** The choices for one video or a whole list. @param {Job} job */
  function drawFound(job) {
    const found = /** @type {Found} */ (job.result);
    let keeper = '';
    let sound = false;
    /** Where the songs go in a library, if somebody chose one. @type {ReturnType<typeof host.soundPlaceField> | null} */
    let library = null;
    const inside = h('div', { class: 'stack fill' });
    /** @param {string} next */
    const use = next => {
      keeper = next;
      const found = sound ? state.libraries.find(({ id }) => id === keeper) : undefined;
      library = found ? host.soundPlaceField(found) : null;
      fill(inside, library?.element);
      folder.element.hidden = !!keeper;
    };
    const place = h('div', { class: 'stack fill' });
    const drawPlace = () => {
      const keepers = keepersOf(sound ? 'audio' : 'video');
      const last = sound ? host.memory.getItem(LAST_PLACE) || '' : keeper;
      use(keepers.some(({ id }) => id === last) ? last : '');
      fill(place, keepers.length > 0 && manyField({ label: t('Save to'), one: true, options: [{ value: '', label: t('A folder or this device') }, ...keepers.map(({ id, name }) => ({ value: id, label: sound && state.libraries.some(one => one.id === id) ? t`Library of ${name}` : name }))], chosen: [keeper], onChange: ([next]) => { use(next || ''); if (sound) host.memory.setItem(LAST_PLACE, keeper); } }), inside, folder.element);
    };
    const save = button({ label: t('Save'), icon: 'download', kind: 'primary', onClick: async () => {
      save.disabled = true;
      await start({ url: found.url, title: found.title, ...choices.value(), ...list?.value(), subtitles: sound ? null : speech.value(), folder: keeper ? '' : folder.value()?.id || '', keeper, by: found.by, ...(library ? { library: { library: keeper, ...library.value() } } : {}) });
      save.disabled = false;
    } });
    const speech = createSpeechWish(host);
    const choices = createChoices(host, { offer: found.items ? null : found, presets: state.presets, changed: only => { sound = only; speech.element.hidden = only; folder.prefer(only ? 'audio' : 'video'); drawPlace(); } });
    const list = found.items ? createList(host, { items: found.items, more: !!found.more, changed: count => { save.disabled = !count; } }) : null;
    const facts = [found.by, found.duration ? length(found.duration) : '', new URL(found.url).hostname].filter(Boolean).join(' · ');
    return [h('h2', { class: 'any-name' }, found.title), h('p', { class: 'soft small' }, facts), list?.element, choices.element, speech.element, place,
      h('div', { class: 'row' }, save, button({ label: t('Another address'), kind: 'quiet', onClick: () => { address = ''; drawForm(); } }))];
  }

  /** Buttons that put a saved file into other addons. @param {Job} job @param {File} file @param {string} [shown] the addon that shows it already */
  function further(job, file, shown = '') {
    const item = { id: file.id ?? '', name: file.name, kind: host.kindOf(file.name), size: file.after, thumb: '' };
    if (!file.id && !job.file) return [];
    const keepers = keepersOf(item.kind).filter(({ id }) => id !== shown);
    return [...keepers.map(({ id, name }) => button({ label: t`Save to ${name}`, icon: 'inbox', onClick: event => attempt(async () => {
      const pressed = /** @type {HTMLButtonElement} */ (event.currentTarget);
      const reply = await (file.id ? host.api('give', { id: file.id, keeper: id }) : host.api('keep', { job: job.id, keeper: id }));
      pressed.replaceWith(h('p', { class: 'row', role: 'status', tabIndex: -1 }, icon('check'), t`“${reply.name}” is in ${name}.`));
    }) })), ...(file.id ? host.openers(item.kind).map(({ id, icon: sign, action }) => button({ label: action, icon: sign, onClick: () => { host.openIn(id, [item]); } })) : [host.canSend([item]) && button({ label: t('Use in another tool'), icon: 'wrench', onClick: () => { void host.sendJob(job); } })])];
  }

  /** @param {Job} job */
  function drawSaved(job) {
    /** @type {{ files: File[], folder: string, inside: string, keeper: string }} */
    const { files, folder: name, inside, keeper } = job.result;
    const place = folder.owner();
    const done = files.filter(file => file.state === 'done');
    const single = files.length === 1;
    const again = button({ label: t('Another video'), onClick: () => { address = ''; drawForm(); } });
    return [h('h2', { class: 'row' }, icon('circle-check'), single ? t('Saved') : many(files.length, '{0} of {n} video saved', '{0} of {n} videos saved', String(done.length))),
      single && h('p', { class: 'any-name' }, h('strong', {}, files[0].name), `, ${sizeText(files[0].after)}`),
      single && files[0].note && h('p', { class: 'soft' }, files[0].note),
      (keeper || name) && h('p', { class: 'soft' }, keeper ? t`In ${keeper}.` : t`In “${name} / ${inside}”.`),
      h('div', { class: 'row' }, job.file && button({ label: t('Download'), icon: 'download', kind: 'primary', onClick: () => downloadJob(job) }),
        name && place && button({ label: t`Open ${place.name}`, icon: 'folder', onClick: () => { location.hash = `#/${place.id}`; } }),
        single && further(job, files[0], place && name ? place.id : ''), again),
      !single && h('ul', { class: 'list' }, files.map(file => h('li', { class: 'dl-saved' }, icon(file.state === 'done' ? 'circle-check' : 'triangle-exclamation-point'),
        h('div', { class: 'grow' }, h('p', { class: 'any-name' }, file.name), h('p', { class: `small ${file.state === 'done' ? 'soft' : 'problem'}` }, file.state === 'done' ? [sizeText(file.after), file.note].filter(Boolean).join(' · ') : file.note)),
        file.id && host.canSend([{ kind: host.kindOf(file.name), name: file.name }]) && button({ label: t('Use in another tool'), about: file.name, icon: 'wrench', iconOnly: true, kind: 'quiet', onClick: () => { void host.sendTo([{ id: /** @type {number} */ (file.id), name: file.name, kind: host.kindOf(file.name), size: file.after, thumb: '' }], [], { save: true }); } }))))];
  }

  /** Follow what the history began, or leave it to the list of tasks if something else is on the page. @param {Job} job @param {number} id */
  function again(job, id) {
    if (following) { toast(t('It is in the list of tasks.')); return; }
    host.go('');
    follow(job, drawSaved, () => { void host.attempt(async () => again((await host.api('history/again', { id })).job, id)); });
  }
  const history = createHistory(host, { again, other: url => {
    if (following) { toast(t('The Media Downloader is still busy. Try again in a moment.')); return; }
    address = url;
    host.go('');
    void look();
  } });
  const pages = [['', t('New download'), 'cloud-download'], ['history', t('History'), 'rotate-ccw-clock']].map(([path, label, sign]) => h('button', { type: 'button', class: 'chip', data: { page: path }, on: { click: () => host.go(path) } }, icon(sign), h('span', {}, label)));
  const tabs = h('div', { class: 'chips', role: 'group', 'aria-label': t('What is shown') }, pages);

  async function draw() {
    if (!host.addon.values.enabled) { drawOff(); return; }
    const setup = await host.setupCard(t('Veil needs a few free programs to find videos and save them.'), () => { void draw(); }, ['yt-dlp', 'deno', 'ffmpeg', 'ffprobe']);
    if (setup) { fill(area, setup); return; }
    state = await host.api('state');
    const running = host.runningJob();
    if (running) follow(running, running.kind === 'look' ? drawFound : drawSaved, drawForm);
    else drawForm();
  }

  fill(host.root, h('div', { class: 'tool' }, h('div', { class: 'stack stack-tight' }, h('h1', { tabIndex: -1 }, host.addon.name), h('p', { class: 'soft' }, host.addon.description)), tabs, area, history.element));
  return {
    receiveLink: url => {
      if (following || !host.addon.values.enabled) { toast(t('The Media Downloader is still busy. Try again in a moment.')); return; }
      address = url;
      host.go('');
      drawForm();
    },
    show: async path => {
      tabs.hidden = !host.addon.values.enabled;
      const past = path === 'history' && !tabs.hidden;
      for (const one of pages) { const on = one.dataset.page === (past ? 'history' : ''); one.setAttribute('aria-pressed', String(on)); one.classList.toggle('chosen', on); }
      area.hidden = past;
      history.element.hidden = !past;
      if (past) { await history.load(); return; }
      await folder.load();
      // Keep what is on the page, unless the switch was changed meanwhile.
      if (!following && (!area.childElementCount || !host.addon.values.enabled || area.querySelector('[data-first]'))) await draw();
    },
  };
}
