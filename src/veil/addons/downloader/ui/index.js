/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Paste an address, see what the page offers, choose, save.

import { t } from '../../kit/i18n.js';

/** @typedef {import('../../../web/static/kit/events.js').Job} Job */
/** @typedef {{ url: string, title: string, by: string, site: string, duration: number, several: boolean, sizes: { height: number, bytes: number }[], sound: { bytes: number } | null }} Found */

/** @type {Record<number, string>} */
const NAMES = { 4320: '8K', 2160: '4K', 1440: '1440p', 1080: t('Full HD (1080p)'), 720: 'HD (720p)', 480: '480p', 360: '360p', 240: '240p', 144: '144p' };
/** @type {Record<number, string>} */
const HELP = { 4320: t('For very large screens'), 2160: t('For large televisions'), 1440: t('Sharper than Full HD'), 1080: t('Sharp on every usual screen'), 720: t('Good on phones and tablets'), 480: t('Small file'), 360: t('Smaller file'), 240: t('Very small file'), 144: t('The smallest file') };

/** @param {number} seconds */
function length(seconds) {
  const parts = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, Math.floor(seconds) % 60];
  return parts.slice(parts[0] ? 0 : 1).map((part, index) => (index ? String(part).padStart(2, '0') : String(part))).join(':');
}

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button, icon, textField, toast, explain, sizeText, presetCards, jobCard, jobProblem, downloadJob } = host;
  const area = h('div', { class: 'stack fill' });
  const folder = host.folderField({ inside: t('Downloads') });
  let following = '';
  let address = '';

  /** Before anything else, the owner has to want this. */
  function drawOff() {
    const allow = button({ label: t('Switch it on'), kind: 'primary', first: true, onClick: async () => {
      allow.disabled = true;
      try { await host.saveSettings({ enabled: true }); await draw(); host.focusElement(/** @type {HTMLElement} */ (area.querySelector('input, button'))); } catch (error) { allow.disabled = false; toast(explain(error), { problem: true }); }
    } });
    fill(area, h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('info'), t('Before you start')),
      h('p', {}, t('The Video Downloader is switched off until you want it.')),
      h('ul', { class: 'stack stack-tight' },
        h('li', {}, t('Only save videos that you may copy, such as your own, freely licensed ones, or with permission.')),
        h('li', {}, t('Veil does not get around copy protection and does not use your accounts.')),
        h('li', {}, t('The website sees the address of your internet connection, as with every visit.'))),
      h('div', {}, allow), h('p', { class: 'soft small' }, t('You can switch it off again in the settings.'))));
  }

  /** @param {Job} job @param {(job: Job) => import('../../../web/static/kit/dom.js').Child[]} finished */
  function follow(job, finished) {
    following = job.id;
    const { element } = jobCard(job, now => { following = ''; return now.state === 'succeeded' ? finished(now) : jobProblem(now, { label: t('Back'), run: () => { drawForm(); } }); });
    fill(area, element);
    host.focusElement(/** @type {HTMLElement} */ (element.querySelector('button, input')));
  }

  function drawForm() {
    const field = textField({ label: t('Address of the page'), type: 'url', inputMode: 'url', value: address, placeholder: 'https://', autocomplete: 'off', maxLength: 2000 });
    const go = button({ label: t('Look for the video'), icon: 'search', kind: 'primary', type: 'submit' });
    const form = h('form', { class: 'card stack fill', on: { submit: async (/** @type {Event} */ event) => {
      event.preventDefault();
      address = field.input.value.trim();
      go.disabled = true;
      try { follow((await host.api('look', { url: address })).job, drawFound); } catch (error) { toast(explain(error), { problem: true }); } finally { go.disabled = false; }
    } } }, field.element, h('p', { class: 'soft small' }, t('Open the video in your browser, copy its address and paste it here.')), h('div', {}, go));
    fill(area, form);
    host.focusElement(field.input);
  }

  /** The choices for one video. @param {Job} job */
  function drawFound(job) {
    const found = /** @type {Found} */ (job.result);
    const size = (/** @type {number} */ bytes) => (bytes ? t`, about ${sizeText(Number(bytes.toPrecision(2)))}` : '');
    const presets = [
      ...found.sizes.map(({ height, bytes }) => ({ id: `v${height}`, icon: 'film', name: height ? NAMES[height] || `${height}p` : t('Video'), help: `${height ? HELP[height] || t('Video') : t('As the website offers it')}${size(bytes)}` })),
      ...(found.sound ? [{ id: 'm4a', icon: 'file-music', name: t('Only sound (M4A)'), help: t`Good quality${size(found.sound.bytes)}` }, { id: 'mp3', icon: 'file-music', name: t('Only sound (MP3)'), help: t('For older players') }] : []),
    ];
    let choice = (presets.find(preset => preset.id === 'v1080') || presets[0]).id;
    const save = button({ label: t('Save'), icon: 'download', kind: 'primary', onClick: async () => {
      save.disabled = true;
      const video = choice.startsWith('v');
      try {
        follow((await host.api('start', { url: found.url, title: found.title, height: video ? Number(choice.slice(1)) : 0, sound: video ? '' : choice, folder: folder.value()?.id || '' })).job, drawSaved);
      } catch (error) { toast(explain(error), { problem: true }); } finally { save.disabled = false; }
    } });
    const facts = [found.by, found.duration ? length(found.duration) : '', new URL(found.url).hostname].filter(Boolean).join(' · ');
    return [h('h2', {}, found.title), h('p', { class: 'soft small' }, facts),
      found.several && h('p', { class: 'row' }, icon('info'), h('span', { class: 'grow' }, t('This page has several videos. Veil takes the first one. For another one, open its own page.'))),
      presetCards({ label: t('What to save'), presets, value: choice, onChange: id => { choice = id; } }),
      h('h3', {}, t('Where it goes')), folder.element,
      h('div', { class: 'row' }, save, button({ label: t('Another address'), kind: 'quiet', onClick: () => { address = ''; drawForm(); } }))];
  }

  /** @param {Job} job */
  function drawSaved(job) {
    const { files: [file], folder: name, inside } = job.result;
    const place = folder.owner();
    return [h('h2', { class: 'row' }, icon('circle-check'), t('Saved')), h('p', {}, h('strong', {}, file.name), `, ${sizeText(file.after)}`), name && h('p', { class: 'soft' }, t`In “${name} / ${inside}”.`),
      h('div', { class: 'row' }, job.file && button({ label: t('Download'), icon: 'download', kind: 'primary', onClick: () => downloadJob(job) }),
        name && place && button({ label: t`Open the ${place.name}`, icon: 'images', onClick: () => { location.hash = `#/${place.id}`; } }),
        button({ label: t('Another video'), onClick: () => { address = ''; drawForm(); } }))];
  }

  async function draw() {
    if (!host.addon.values.enabled) { drawOff(); return; }
    const setup = await host.setupCard(t('Veil needs a few free programs to find videos and save them.'), () => { void draw(); });
    if (setup) { fill(area, setup); return; }
    const running = host.runningJob();
    if (running) follow(running, running.kind === 'look' ? drawFound : drawSaved);
    else drawForm();
  }

  fill(host.root, h('div', { class: 'tool' }, h('div', { class: 'stack stack-tight' }, h('h1', { tabIndex: -1 }, host.addon.name), h('p', { class: 'soft' }, host.addon.description)), area));
  return {
    receiveLink: url => {
      if (following || !host.addon.values.enabled) { toast(t('The Video Downloader is still busy. Try again in a moment.')); return; }
      address = url;
      drawForm();
    },
    show: async () => {
      await folder.load();
      // Keep what is on the page, unless the switch was changed meanwhile.
      if (!following && (!area.childElementCount || !host.addon.values.enabled || area.querySelector('[data-first]'))) await draw();
    },
  };
}
