/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The sections next to a video: cut, shape, speed and sound, export.

import { many, sentences, t } from '../../kit/i18n.js';
import { fold } from './bench.js';
import { readTime, timeText, toSend, totalOf } from './cuts.js';
import { createDetails } from './details.js';
import { same } from './edits.js';
import { reelPart } from './motion-panel.js';
import { choices } from './sections.js';
import { lookToSend } from './sound-look.js';

/**
 * ``part`` is the chosen one. ``restyle`` changes it, or all of them.
 * @typedef {import('./cuts.js').Part} Part
 * @typedef {import('./cuts.js').Look} Look
 * @typedef {import('./cuts.js').Spot} Spot
 * @typedef {import('./cuts.js').Source} Source
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 * @typedef {{ parts: Part[], spot: Spot, part: Part, seconds: number, look: import('./sound-look.js').Look }} Now
 * @typedef {{ element: HTMLElement, update: (now: Now) => void }} Section
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 */

const INSIDE = t('Edited');
const PAUSE = 400;
/** @type {[string, string, [number, number] | null][]} */
const RATIOS = [['free', t('Free'), null], ['16:9', '16:9', [16, 9]], ['9:16', '9:16', [9, 16]], ['1:1', '1:1', [1, 1]], ['4:5', '4:5', [4, 5]]];
/** @type {[string, string][]} */
const SPEEDS = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4].map(value => [String(value), `${value}×`]);
/** @type {[string, string][]} */
const SIZES = [['0', t('Unchanged')], ['2160', '2160'], ['1080', '1080'], ['720', '720'], ['480', '480']];

/**
 * @param {Host} host
 * @param {{ split: () => void, remove: () => void, move: (way: 1 | -1) => void, trim: (side: 'from' | 'to', at: number) => void, add: () => void, here: () => number, addLabel?: string }} actions
 * @returns {Section}
 */
export function cutSection(host, { split, remove, move, trim, add, here, addLabel = t('Add videos') }) {
  const { h, button } = host;
  const drop = button({ label: t('Delete this part'), icon: 'trash', onClick: remove });
  const problem = h('p', { class: 'problem small', role: 'alert' });
  /** @type {Part | undefined} */
  let part;
  /** @param {'from' | 'to'} side @param {string} label */
  const field = (side, label) => {
    const { element, input } = host.textField({ label, maxLength: 14, inputMode: 'text', on: { change: () => read(), blur: () => read(), keydown: (/** @type {KeyboardEvent} */ event) => { if (event.key === 'Enter') read(); } } });
    const read = () => {
      if (!part || input.value === timeText(part[side], 2)) { host.fill(problem); return; }
      const at = readTime(input.value);
      host.fill(problem, at === null && t('Write a time such as 1:05 or 12.5.'));
      if (at !== null) trim(side, at);
      if (part) input.value = timeText(part[side], 2);
    };
    return { element, input };
  };
  const from = field('from', t('From'));
  const to = field('to', t('To'));
  const earlier = button({ label: t('Earlier'), icon: 'arrow-left', onClick: () => move(-1) });
  const later = button({ label: t('Later'), icon: 'arrow-right', onClick: () => move(1) });
  const order = h('div', { class: 'field wide' }, h('span', { class: 'label' }, t('Place of this part')), h('div', { class: 'ed-pairs' }, earlier, later));
  return {
    element: h('div', { class: 'stack fill' },
      h('div', { class: 'ed-pairs' }, button({ label: t('Split here'), icon: 'scissors', onClick: split }), drop),
      h('p', { class: 'soft small' }, t('To cut something out, split before it and after it, and delete the part between.')),
      h('div', { class: 'ed-pairs' }, button({ label: t('Begin here'), icon: 'chevron-right', onClick: () => trim('from', here()) }), button({ label: t('End here'), icon: 'chevron-left', onClick: () => trim('to', here()) })),
      h('div', {}, button({ label: addLabel, icon: 'plus', onClick: add })),
      fold(host, t('Exact times and order'), h('div', { class: 'ed-pairs' }, from.element, to.element), problem, order)),
    update: ({ parts, spot, part: now }) => {
      part = now;
      drop.disabled = order.hidden = parts.length < 2;
      earlier.disabled = !spot.index;
      later.disabled = spot.index === parts.length - 1;
      if (document.activeElement !== from.input) from.input.value = timeText(now.from, 2);
      if (document.activeElement !== to.input) to.input.value = timeText(now.to, 2);
    },
  };
}

/**
 * @param {Host} host
 * @param {{ restyle: (values: Partial<Look>, name?: string) => void, turn: (way: 1 | -1) => void, flip: (upsideDown: boolean) => void }} actions
 * @returns {Section}
 */
export function shapeSection(host, { restyle, turn, flip }) {
  const { h, button } = host;
  const ratio = choices(host, { label: t('Shape'), options: RATIOS.map(([key, text]) => [key, text]), choose: key => {
    const next = RATIOS.find(entry => entry[0] === key)?.[2] || null;
    restyle(next ? { ratio: next, crop: null } : { ratio: null });
  } });
  return {
    element: h('div', { class: 'stack fill' }, ratio.element,
      h('div', { class: 'ed-pairs' },
        button({ label: t('Turn left'), icon: 'rotate-ccw', onClick: () => turn(-1) }), button({ label: t('Turn right'), icon: 'rotate-cw', onClick: () => turn(1) }),
        button({ label: t('Mirror'), icon: 'arrow-left-right', onClick: () => flip(false) }), button({ label: t('Rotate 180°'), icon: 'arrow-up-down', onClick: () => flip(true) })),
      h('p', { class: 'soft small' }, t('Drag the corners of the frame. With keys or a gamepad: choose a corner, press it, move it with the arrows, and press again.')),
      h('div', {}, button({ label: t('Reset this section'), icon: 'rotate-ccw', kind: 'quiet', onClick: () => restyle({ turn: 0, mirror: false, crop: null, ratio: null }) }))),
    update: ({ part }) => ratio.set(RATIOS.find(entry => same(entry[2], part.ratio))?.[0] || ''),
  };
}

/** @param {Host} host @param {{ restyle: (values: Partial<Look>, name?: string) => void, source: (ref: string) => Source | undefined }} actions @returns {Section} */
export function soundSection(host, { restyle, source }) {
  const { h } = host;
  let loud = 100;
  const speed = choices(host, { label: t('Speed'), options: SPEEDS, choose: key => restyle({ speed: Number(key) }) });
  const volume = host.sliderField({ label: t('Volume'), min: 0, max: 200, value: 100, usual: 100, text: value => `${value} %`, changed: (value, reset) => restyle({ volume: value }, reset ? '' : 'volume') });
  const mute = host.switchField({ label: t('No sound'), checked: false, onChange: on => restyle({ volume: on ? 0 : loud }) });
  const silent = h('p', { class: 'soft small' }, t('This video has no sound.'));
  return {
    element: h('div', { class: 'stack fill' }, speed.element, h('p', { class: 'soft small' }, t('Voices stay as high or low as they are.')), mute.element, volume.element, silent),
    update: ({ part }) => {
      const heard = source(part.ref)?.sound !== false;
      if (part.volume) loud = part.volume;
      speed.set(String(part.speed));
      mute.input.checked = !part.volume;
      volume.element.hidden = !heard || !part.volume;
      mute.element.hidden = !heard;
      silent.hidden = heard;
      if (Number(volume.input.value) !== part.volume) volume.set(part.volume);
    },
  };
}

/**
 * @param {Host} host
 * @param {{ now: () => Now, started: (job: Job) => void, changed: () => void, made: (file: import('../../../web/static/components/send-to.js').InputFile, here: boolean) => void }} actions ``made`` gets a file with the frames of a part
 */
export function filmExport(host, { now, started, changed, made }) {
  const { h, button } = host;
  let format = 'mp4';
  let side = '0';
  let together = true;
  let quick = false;
  let picture = 'jpg';
  /** @type {import('../../../web/static/components/preset-cards.js').Preset[]} */
  let sounds = [];
  const formats = h('div', { class: 'stack fill' });
  const files = choices(host, { label: t('Create'), options: [['one', t('One video')], ['each', t('One file for each part')]], choose: key => { together = key === 'one'; changed(); } });
  const size = choices(host, { label: t('Shorter side in pixels'), options: SIZES, choose: key => { side = key; changed(); } });
  const fast = host.switchField({ label: t('Fast cut in original quality'), help: t('Copies the picture instead of making it anew. Cuts can move a little, because they only fit at certain places.'), checked: false, onChange: on => { quick = on; changed(); } });
  let written = '';
  const texts = choices(host, { label: t('Subtitles in a file next to the video'), options: [['', t('None')], ['srt', 'SRT'], ['vtt', 'VTT']], choose: key => { written = key; texts.set(key); } });
  texts.set(written);
  texts.element.hidden = true;
  const folder = host.folderField({ inside: INSIDE, both: true });
  // Only the kinds of files without a place for it leave out a field, see core/media/metadata.py.
  const details = createDetails(host, { first: () => now().parts[0]?.ref || '', files: () => [...new Set(now().parts.map(part => part.ref))], fits: name => format !== 'wav' || name !== 'author', remove: true, where: folder.question, started, changed });
  const guess = h('div', { class: 'stack stack-tight', role: 'status' });
  const go = button({ label: t('Export'), icon: 'download', kind: 'primary', onClick: () => { void begin(); } });
  const kind = choices(host, { label: t('A single picture'), options: [['jpg', 'JPG'], ['png', 'PNG']], choose: key => { picture = key; kind.set(key); } });
  const still = button({ label: t('Save the picture that is shown'), icon: 'camera', onClick: () => { void save(); } });
  kind.set(picture);

  const question = () => ({ parts: now().parts.map(toSend), format, side: Number(side), together, quick, look: lookToSend(now().look) });
  const begin = async () => {
    go.disabled = true;
    try {
      const { job } = await host.api('films/start', { ...question(), subtitles: texts.element.hidden ? '' : written, ...folder.question(), ...details.question() });
      started(job);
    } catch (error) { host.toast(host.explain(error), { problem: true }); } finally { go.disabled = false; }
  };
  const save = async () => {
    const { part, spot, seconds } = now();
    const at = Math.max(0, Math.min(spot.at, seconds - 0.1));
    still.disabled = true;
    try {
      const { job } = await host.api('films/still', { part: { ...toSend(part), from: at, to: at + 0.1, speed: 1 }, format: picture, ...folder.question() });
      const stop = host.watchJob(job, news => {
        if (!['succeeded', 'failed', 'cancelled'].includes(news.state)) return;
        stop();
        still.disabled = false;
        if (news.state !== 'succeeded') { host.toast(news.error || t('The picture was not saved.'), { problem: true }); return; }
        if (news.file) host.downloadJob(news);
        host.toast(news.file ? t('The picture is ready.') : t`Picture saved in “${news.result.folder} / ${news.result.inside}”.`);
      });
    } catch (error) { still.disabled = false; host.toast(host.explain(error), { problem: true }); }
  };

  let timer = 0;
  let asked = '';
  const check = () => {
    clearTimeout(timer);
    timer = window.setTimeout(async () => {
      if (element.hidden || !now().parts.length) return;
      const wanted = JSON.stringify(question());
      if (wanted === asked) return;
      asked = wanted;
      try {
        const reply = await host.api('films/check', JSON.parse(wanted));
        if (wanted !== asked) return;
        const onlySound = sounds.some(item => item.id === format);
        const moved = now().parts.filter((part, index) => part.from - reply.starts[index] > 0.05).length;
        host.fill(guess,
          h('p', {}, [t`About ${timeText(reply.seconds, 0)}`, host.sizeText(reply.bytes), !onlySound && reply.files === 1 && t`${reply.width} × ${reply.height} pixels`].filter(Boolean).join(' · ')),
          !onlySound && h('p', { class: 'soft small' }, reply.copied ? sentences(t('The picture is copied, so it stays exactly as it is.'), moved > 0 && many(moved, 'One part begins a little earlier.', '{n} parts begin a little earlier.')) : t('The picture is made anew in good quality. That takes a while for long videos.')));
      } catch (error) { asked = ''; host.fill(guess, h('p', { class: 'soft small' }, host.explain(error))); }
    }, PAUSE);
  };

  const more = fold(host, t('Size and quality'), size.element, fast.element);
  const element = h('div', { class: 'stack fill' }, files.element, formats,
    h('div', { class: 'field wide' }, h('span', { class: 'label' }, t('Save results to')), folder.element),
    texts.element, more, details.element, guess, h('div', {}, go),
    h('p', { class: 'soft small' }, t('Your original files always stay as they are.')),
    fold(host, t('Save a single picture'), kind.element, h('div', {}, still)),
    reelPart(host, { part: () => now().part, made }));
  return {
    element, load: folder.load, owner: folder.owner, together: () => together,
    /** Whether speech was written down, so that there can be subtitles. @param {boolean} some */
    setSpeech: some => { texts.element.hidden = !some; },
    written: details.written, setWritten: details.setWritten,
    /** @param {{ films: typeof sounds, sounds: typeof sounds }} options */
    setFormats: options => {
      sounds = options.sounds;
      host.fill(formats, host.presetCards({ label: t('Format'), presets: [...options.films, ...sounds.map(item => ({ ...item, name: t`Only the sound, ${item.name}` }))], value: format, onChange: id => { format = id; changed(); } }));
    },
    /** @param {Now} state */
    update: ({ parts }) => {
      const onlySound = sounds.some(item => item.id === format);
      files.element.hidden = parts.length < 2;
      folder.expect(together ? 1 : parts.length);
      files.set(together ? 'one' : 'each');
      size.set(side);
      more.hidden = onlySound;
      details.update();
      go.disabled = !totalOf(parts);
      go.lastChild?.replaceWith(onlySound ? t('Export the sound') : together || parts.length < 2 ? t('Export video') : t`Export ${parts.length} videos`);
      check();
    },
  };
}
