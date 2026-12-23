/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The tools next to a sound: clean up, sound and export. Trimming is the same as for videos.

import { fold } from './bench.js';
import { timeText, totalOf } from './cuts.js';
import { same } from './edits.js';
import { choices } from './sections.js';
import { BANDS, lookToSend, PLAIN, TONES } from './sound-look.js';

/**
 * ``change`` sets something of the look. ``name`` joins quick changes of the same kind into one step.
 * @typedef {import('./cuts.js').Part} Part
 * @typedef {import('./sound-look.js').Look} Look
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ title: string, artist: string, album: string }} Tags
 * @typedef {{ parts: Part[], look: Look }} Now
 * @typedef {{ element: HTMLElement, update: (now: Now) => void }} Section
 * @typedef {(values: Partial<Look>, name?: string) => void} Change
 */

const INSIDE = 'Edited';
const PAUSE = 400;
const NOISE = 50;
const RUMBLE = 80;
const HISS = 8000;
/** @type {[string, string][]} */
const SPEEDS = [0.5, 0.75, 1, 1.25, 1.5, 2, 3].map(value => [String(value), `${value}×`]);
/** @param {number} value */
const signed = value => `${value > 0 ? '+' : ''}${value} dB`;
/** @param {number} value */
const pitch = value => (value < 1000 ? `${value} Hz` : `${value / 1000} kHz`);

/**
 * ``silence`` cuts out pauses: only at the ends, or everywhere.
 * @param {Host} host @param {{ change: Change, silence: (level: number, everywhere: boolean) => void }} actions
 */
export function cleanSection(host, { change, silence }) {
  const { h, button } = host;
  let level = -45;
  let own = false;
  /** A switch, and a slider that only shows up while it is on. @param {string} label @param {string} help @param {number} usual @param {'noise' | 'low' | 'high'} key @param {{ label: string, min: number, max: number, step?: number, text: (value: number) => string }} slider */
  const pair = (label, help, usual, key, slider) => {
    const toggle = host.switchField({ label, help, checked: false, onChange: on => change({ [key]: on ? usual : 0 }) });
    const strength = host.sliderField({ ...slider, value: usual, usual, changed: (value, reset) => change({ [key]: value }, reset ? '' : key) });
    return {
      element: h('div', { class: 'stack fill stack-tight' }, toggle.element, strength.element),
      update: (/** @type {Look} */ look) => {
        toggle.input.checked = look[key] > 0;
        strength.element.hidden = !look[key];
        if (look[key] && Number(strength.input.value) !== look[key]) strength.set(look[key]);
      },
    };
  };
  const pairs = [
    pair('Remove background noise', 'For a fan, traffic or a hissing microphone.', NOISE, 'noise', { label: 'Strength', min: 5, max: 100, text: value => `${value} %` }),
    pair('Remove rumble', 'Takes away what lies below a voice, such as wind and steps.', RUMBLE, 'low', { label: 'Remove below', min: 20, max: 300, step: 5, text: pitch }),
    pair('Remove hiss', 'Takes away the highest tones.', HISS, 'high', { label: 'Remove above', min: 3000, max: 16000, step: 500, text: pitch }),
  ];
  const hum = choices(host, { label: 'Hum of power lines', options: [['0', 'Leave it'], ['50', '50 Hz'], ['60', '60 Hz']], choose: key => change({ hum: Number(key) }) });
  const border = host.sliderField({ label: 'Counts as silence below', min: -60, max: -20, value: level, usual: level, text: value => `${value} dB`, changed: value => { level = value; own = true; } });
  return {
    element: h('div', { class: 'stack fill' }, pairs.map(item => item.element),
      fold(host, 'Hum of power lines', hum.element, h('p', { class: 'soft small' }, '50 Hz in most countries, 60 Hz in North America and parts of Asia.')),
      h('div', { class: 'field wide' }, h('span', { class: 'label' }, 'Cut out silence'), h('div', { class: 'ed-pairs' },
        button({ label: 'At the ends', icon: 'scissors', onClick: () => silence(level, false) }), button({ label: 'Everywhere', icon: 'scissors', onClick: () => silence(level, true) }))),
      fold(host, 'What counts as silence', border.element)),
    /** A good value for these sounds. The user's own one stays. @param {number} value */
    suggest: value => { if (own) return; level = value; border.set(value); },
    /** @param {Now} now */
    update: ({ look }) => { for (const item of pairs) item.update(look); hum.set(String(look.hum)); },
  };
}

/** @param {Host} host @param {{ change: Change }} actions @returns {Section} */
export function toneSection(host, { change }) {
  const { h, button } = host;
  /** @type {Look} */
  let last = PLAIN;
  const loudness = choices(host, { label: 'Even loudness', options: [['off', 'Leave it'], ['voice', 'Podcast'], ['music', 'Music'], ['broadcast', 'Radio and TV']], choose: key => change({ loudness: key }) });
  const gain = host.sliderField({ label: 'Volume', min: -30, max: 30, value: 0, text: signed, changed: (value, reset) => change({ gain: value }, reset ? '' : 'gain') });
  const tone = choices(host, { label: 'Tone', options: TONES.map(([key, name]) => [key, name]), choose: key => change({ bands: TONES.find(entry => entry[0] === key)?.[2] || PLAIN.bands }) });
  const bands = BANDS.map((band, index) => host.sliderField({ label: pitch(band), min: -12, max: 12, value: 0, text: signed, changed: (value, reset) => change({ bands: last.bands.with(index, value) }, reset ? '' : `band-${index}`) }));
  const speed = choices(host, { label: 'Speed', options: SPEEDS, choose: key => change({ speed: Number(key) }) });
  const tape = host.switchField({ label: 'Voices change like on a tape', help: 'Faster is higher, slower is deeper.', checked: false, onChange: on => change({ tape: on }) });
  const fades = /** @type {const} */ (['fade_in', 'fade_out']).map(key => ({ key, field: host.sliderField({ label: key === 'fade_in' ? 'Fade in' : 'Fade out', min: 0, max: 30, step: 0.5, value: 0, text: value => `${value} s`, changed: (value, reset) => change({ [key]: value }, reset ? '' : key) }) }));
  const sides = choices(host, { label: 'Channels', options: [['stereo', 'As it is'], ['mono', 'Mono']], choose: key => change({ mono: key === 'mono' }) });
  return {
    element: h('div', { class: 'stack fill' }, loudness.element, gain.element, tone.element,
      fold(host, 'Own equalizer', ...bands.map(field => field.element)), speed.element, tape.element,
      fold(host, 'Fades and channels', ...fades.map(({ field }) => field.element), sides.element),
      h('div', {}, button({ label: 'Reset this section', icon: 'rotate-ccw', kind: 'quiet', onClick: () => { const { noise, hum, low, high } = last; change({ ...PLAIN, noise, hum, low, high }); } }))),
    update: ({ look }) => {
      last = look;
      loudness.set(look.loudness);
      if (Number(gain.input.value) !== look.gain) gain.set(look.gain);
      tone.set(TONES.find(([, , values]) => same(values, look.bands))?.[0] || '');
      bands.forEach((field, index) => { if (Number(field.input.value) !== look.bands[index]) field.set(look.bands[index]); });
      speed.set(String(look.speed));
      tape.input.checked = look.tape;
      tape.element.hidden = look.speed === 1;
      for (const { key, field } of fades) if (Number(field.input.value) !== look[key]) field.set(look[key]);
      sides.set(look.mono ? 'mono' : 'stereo');
    },
  };
}

/**
 * ``tagsOf`` tells the tags of the first file.
 * @param {Host} host
 * @param {{ now: () => Now, tagsOf: () => Partial<Tags>, started: (job: import('../../../web/static/kit/events.js').Job) => void, changed: () => void }} actions
 */
export function soundExport(host, { now, tagsOf, started, changed }) {
  const { h, button } = host;
  let format = 'mp3';
  let together = true;
  /** What the user wrote. Everything else comes from the first file. @type {Partial<Tags>} */
  let written = {};
  const formats = h('div', { class: 'stack fill' });
  const files = choices(host, { label: 'Make', options: [['one', 'One sound'], ['each', 'One file for each part']], choose: key => { together = key === 'one'; changed(); } });
  const names = /** @type {[keyof Tags, string][]} */ ([['title', 'Title'], ['artist', 'Artist'], ['album', 'Album']]).map(([key, label]) => {
    const { element: field, input } = host.textField({ label, maxLength: 200, autocapitalize: 'sentences', on: { input: () => { written = { ...written, [key]: input.value }; changed(); } } });
    return { key, field, input };
  });
  const fields = h('div', { class: 'stack fill' }, names.map(({ field }) => field));
  const strip = host.switchField({ label: 'Remove all details', help: 'Leaves out the title and everything else that was noted in the file.', checked: false, onChange: () => changed() });
  const folder = host.folderField({ inside: INSIDE });
  const guess = h('div', { class: 'stack stack-tight', role: 'status' });
  const go = button({ label: 'Export', icon: 'download', kind: 'primary', onClick: () => { void begin(); } });

  const question = () => ({ parts: now().parts.map(({ ref, from, to }) => ({ ref, from, to })), look: lookToSend(now().look), format, together });
  const begin = async () => {
    go.disabled = true;
    try {
      const details = strip.input.checked ? {} : { keep_tags: true, tags: written };
      const { job } = await host.api('sounds/start', { ...question(), ...details, folder: folder.value()?.id || '' });
      started(job);
    } catch (error) { host.toast(host.explain(error), { problem: true }); } finally { go.disabled = false; }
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
        const reply = await host.api('sounds/check', JSON.parse(wanted));
        if (wanted !== asked) return;
        host.fill(guess, h('p', {}, `About ${timeText(reply.seconds, 0)} · ${host.sizeText(reply.bytes)}`), reply.copied && h('p', { class: 'soft small' }, 'The sound is copied, so it stays exactly as it is.'));
      } catch (error) { asked = ''; host.fill(guess, h('p', { class: 'soft small' }, host.explain(error))); }
    }, PAUSE);
  };

  const element = h('div', { class: 'stack fill' }, files.element, formats,
    h('div', { class: 'field wide' }, h('span', { class: 'label' }, 'Where the results go'), folder.element),
    fold(host, 'Title, artist and album', strip.element, fields), guess, h('div', {}, go), h('p', { class: 'soft small' }, 'Your original files always stay as they are.'));
  return {
    element, load: folder.load, owner: folder.owner,
    written: () => written,
    /** @param {Partial<Tags>} tags */
    setWritten: tags => { written = tags; },
    /** @param {import('../../../web/static/components/preset-cards.js').Preset[]} list */
    setFormats: list => host.fill(formats, host.presetCards({ label: 'Format', presets: list, value: format, onChange: id => { format = id; changed(); } })),
    /** @param {Now} state */
    update: ({ parts }) => {
      files.element.hidden = parts.length < 2;
      files.set(together ? 'one' : 'each');
      fields.hidden = strip.input.checked;
      const usual = tagsOf();
      for (const { key, input } of names) { const text = written[key] ?? usual[key] ?? ''; if (input.value !== text) input.value = text; }
      go.disabled = !totalOf(parts);
      go.lastChild?.replaceWith(together || parts.length < 2 ? 'Export sound' : `Export ${parts.length} sounds`);
      check();
    },
  };
}
