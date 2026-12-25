/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The sections that only moving pictures have: frames, their times, and the export.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { fold } from './bench.js';
import { createDetails } from './details.js';
import { lengthOf, LONGEST, MAX_PLAYS, secondsText, SHORTEST } from './frames.js';
import { choices } from './sections.js';

/**
 * ``picked`` are the places that a change is about.
 * @typedef {import('./frames.js').Step} Step
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 * @typedef {{ steps: Step[], plays: number, at: number, picked: number[], several: boolean, chosen: number }} Now
 * @typedef {{ element: HTMLElement, update: (now: Now) => void }} Section
 * @typedef {{ id: string, name: string, help: string, film: boolean }} Format
 */

const INSIDE = t('Edited');
/** @type {[string, string][]} */
const SIZES = [['0', t('As it is')], ['1080', '1080'], ['720', '720'], ['480', '480'], ['320', '320']];

/**
 * @param {Host} host
 * @param {{ several: () => void, choose: (what: 'all' | 'second' | 'between' | 'none') => void, remove: () => void, duplicate: () => void, move: (way: 1 | -1) => void, trim: (side: 'from' | 'to') => void, add: () => void, save: (form: string) => Promise<unknown> }} actions
 * @returns {Section}
 */
export function framesSection(host, { several, choose, remove, duplicate, move, trim, add, save }) {
  const { h, button } = host;
  const status = h('p', { class: 'soft small', role: 'status' });
  const mode = button({ label: t('Choose several frames'), icon: 'list-checks', pressed: false, onClick: several });
  const quick = h('div', { class: 'ed-pairs' }, button({ label: t('All'), onClick: () => choose('all') }), button({ label: t('Every second one'), onClick: () => choose('second') }),
    button({ label: t('All between'), onClick: () => choose('between') }), button({ label: t('None'), onClick: () => choose('none') }));
  const away = button({ label: t('Delete'), icon: 'trash', onClick: remove });
  const [earlier, later] = [button({ label: t('Earlier'), icon: 'arrow-left', onClick: () => move(-1) }), button({ label: t('Later'), icon: 'arrow-right', onClick: () => move(1) })];
  const [from, to] = [button({ label: t('Begin here'), icon: 'step-forward', onClick: () => trim('from') }), button({ label: t('End here'), icon: 'step-back', onClick: () => trim('to') })];
  let form = 'png';
  const kind = choices(host, { label: t('Format'), options: [['png', 'PNG'], ['jpg', 'JPG']], choose: key => { form = key; kind.set(key); } });
  kind.set(form);
  const still = button({ label: t('Save the frame that is shown'), icon: 'camera', onClick: async () => { still.disabled = true; try { await save(form); } finally { still.disabled = false; } } });
  return {
    element: h('div', { class: 'stack fill' }, status, h('div', {}, mode), quick, h('div', { class: 'ed-pairs' }, away, button({ label: t('Duplicate'), icon: 'copy', onClick: duplicate }), earlier, later),
      h('div', { class: 'ed-pairs' }, from, to), h('p', { class: 'soft small' }, t('Begin and End leave out everything before or after the frame that is shown.')),
      h('div', {}, button({ label: t('Add pictures'), icon: 'plus', onClick: add })), fold(host, t('Save a single frame'), kind.element, h('div', {}, still))),
    update: ({ steps, at, picked, several: on, chosen }) => {
      status.textContent = `${many(steps.length, '{n} frame', '{n} frames')}, ${secondsText(lengthOf(steps))}${on ? `. ${chosen} chosen` : ''}`;
      mode.setAttribute('aria-pressed', String(on));
      quick.hidden = !on;
      away.disabled = picked.length >= steps.length;
      earlier.disabled = picked.every((place, index) => place === index);
      later.disabled = picked.every((place, index) => place === steps.length - picked.length + index);
      from.disabled = at === 0;
      to.disabled = at === steps.length - 1;
    },
  };
}

/**
 * @param {Host} host
 * @param {{ time: (delay: number) => void, rate: (each: number) => void, faster: (factor: number) => void, reverse: () => void, boomerang: () => void, plays: (count: number) => void }} actions
 * @returns {Section}
 */
export function speedSection(host, { time, rate, faster, reverse, boomerang, plays }) {
  const { h, button } = host;
  /** @param {Event} event @param {number} low @param {number} high @param {(value: number) => void} use */
  const read = (event, low, high, use) => { const value = Number(/** @type {HTMLInputElement} */ (event.target).value); if (value >= low && value <= high) use(value); };
  const seconds = host.textField({ label: t('Seconds for each frame'), type: 'number', inputMode: 'decimal', min: SHORTEST / 1000, max: LONGEST / 1000, step: 0.01, steps: true, placeholder: t('Different'), on: { input: (/** @type {Event} */ event) => read(event, SHORTEST / 1000, LONGEST / 1000, value => time(value * 1000)) } });
  const each = host.textField({ label: t('Frames each second'), type: 'number', inputMode: 'decimal', min: 1, max: 1000 / SHORTEST, step: 1, steps: true, placeholder: t('Different'), on: { input: (/** @type {Event} */ event) => read(event, 0.02, 1000 / SHORTEST, rate) } });
  let own = false;
  const times = choices(host, { label: t('How often it plays'), options: [['0', t('Without end')], ['1', t('Once')], ['2', t('Twice')], ['3', '3 times'], ['own', t('Other')]], choose: key => {
    own = key === 'own';
    if (own) { number.element.hidden = false; times.set('own'); number.input.focus(); } else plays(Number(key));
  } });
  const number = host.textField({ label: t('Number of times'), type: 'number', inputMode: 'numeric', min: 1, max: MAX_PLAYS, steps: true, on: { input: (/** @type {Event} */ event) => read(event, 1, MAX_PLAYS, value => plays(Math.round(value))) } });
  const about = h('p', { class: 'soft small', role: 'status' });
  /** Never change a field that somebody types into. @param {HTMLInputElement | HTMLTextAreaElement} input @param {string} value */
  const show = (input, value) => { if (input !== document.activeElement || !input.value) input.value = value; };
  return {
    element: h('div', { class: 'stack fill' }, about, h('div', { class: 'ed-pairs' }, seconds.element, each.element),
      h('div', { class: 'ed-pairs' }, button({ label: t('Half as fast'), icon: 'gauge', onClick: () => faster(0.5) }), button({ label: t('Twice as fast'), icon: 'zap', onClick: () => faster(2) })),
      h('div', { class: 'ed-pairs' }, button({ label: t('Backwards'), icon: 'arrow-left-right', onClick: reverse }), button({ label: t('Forth and back'), icon: 'repeat', onClick: boomerang })),
      times.element, number.element),
    update: ({ steps, plays: count, picked, several, chosen }) => {
      const some = several && chosen > 0;
      about.textContent = some ? many(chosen, 'Times count for the chosen frame.', 'Times count for the {n} chosen frames.') : t`Times count for all ${steps.length.toLocaleString(LOCALE)} frames. It takes ${secondsText(lengthOf(steps))}.`;
      const delays = (some ? picked.map(place => steps[place]) : steps).map(step => step[2]);
      const [low, high] = [Math.min(...delays), Math.max(...delays)];
      show(seconds.input, low === high ? String(low / 1000) : '');
      // Thirds of a second are 33 and 34 milliseconds in turns.
      show(each.input, high - low <= 1 ? String(Math.round((1000 * delays.length * 10) / delays.reduce((sum, delay) => sum + delay, 0)) / 10) : '');
      if (count > 3) own = true;
      times.set(own ? 'own' : String(count));
      number.element.hidden = !own;
      show(number.input, String(count || 1));
    },
  };
}

/**
 * @param {Host} host
 * @param {{ ask: () => Record<string, unknown>, size: () => number, resize: (edge: number) => void, started: (job: Job) => void, first: () => string, files: () => string[] }} options ``ask`` returns the frames and edits, ``first`` the file that is shown
 */
export function motionExport(host, { ask, size: edge, resize, started, first, files }) {
  const { h, button } = host;
  /** @type {Format[]} */
  let formats = [];
  let format = 'gif';
  let colours = '256';
  let dither = 'fine';
  let every = '1';
  const list = h('div', { class: 'fill' });
  const setup = h('div', { class: 'stack fill' });
  const size = choices(host, { label: t('Longest side in pixels'), options: SIZES, choose: key => resize(Number(key)) });
  const skip = choices(host, { label: t('Frames in the file'), options: [['1', t('All')], ['2', t('Every second')], ['3', t('Every third')]], choose: key => { every = key; skip.set(key); tell(); } });
  const amount = choices(host, { label: t('Colours'), options: [['256', '256'], ['128', '128'], ['64', '64'], ['32', '32'], ['16', '16']], choose: key => { colours = key; amount.set(key); } });
  const mix = choices(host, { label: t('Mix missing colours'), options: [['fine', t('Finely')], ['pattern', t('As a pattern')], ['none', t('Not at all')]], choose: key => { dither = key; mix.set(key); } });
  const quality = host.sliderField({ label: t('Quality'), min: 30, max: 100, value: 82, usual: 82, text: value => `${value} %`, changed: () => {} });
  const folder = host.folderField({ inside: INSIDE });
  const details = createDetails(host, { first, files, fits: name => name !== 'artist' && name !== 'album', remove: true, folder: () => folder.value()?.id || '', started, changed: () => {},
    note: t('A moving picture that you export never has details. Here you can look at those of the original, and save a copy that has others or none.') });
  const about = h('p', { class: 'soft small', role: 'status' });
  const go = button({ label: t('Export'), icon: 'download', kind: 'primary', onClick: () => { void begin(); } });
  const reduced = h('div', { class: 'stack fill' }, amount.element, mix.element);
  skip.set(every);
  amount.set(colours);
  mix.set(dither);

  const begin = async () => {
    if (chosen()?.film && !await checkProgram()) { host.focusElement(/** @type {HTMLElement} */ (setup.querySelector('button') || go)); return; }
    go.disabled = true;
    try {
      const { job } = await host.api('motion/start', { ...ask(), format, every: Number(every), colours: Number(colours), dither, quality: Number(quality.input.value), folder: folder.value()?.id || '' });
      started(job);
    } catch (error) { host.toast(host.explain(error), { problem: true }); } finally { go.disabled = false; }
  };
  const chosen = () => formats.find(item => item.id === format);
  const checkProgram = async () => {
    const card = chosen()?.film ? await host.setupCard(t('MP4 and WebM need FFmpeg, a free program. The other formats work without it.'), () => { void checkProgram(); }, ['ffmpeg']) : null;
    host.fill(setup, card);
    return !card;
  };
  let frames = 0;
  let time = 0;
  const tell = () => {
    const left = Math.ceil(frames / Number(every));
    about.textContent = `${many(left, '{n} frame', '{n} frames')}, ${secondsText(time)}. ${chosen()?.film ? t('A film plays once and has no sound.') : t('Fewer pixels and frames make the file much smaller.')}`;
    reduced.hidden = format !== 'gif';
    quality.element.hidden = format !== 'webp';
  };
  return {
    element: h('div', { class: 'stack fill' }, list, setup, h('div', { class: 'field wide' }, h('span', { class: 'label' }, t('Where the result goes')), folder.element),
      fold(host, t('Size and quality'), size.element, skip.element, reduced, quality.element), details.element, about, h('div', {}, go), h('p', { class: 'soft small' }, t('Your original files always stay as they are.'))),
    load: folder.load, owner: folder.owner, folder: () => folder.value()?.id || '',
    /** @param {Format[]} next */
    setFormats: next => {
      formats = next;
      host.fill(list, host.presetCards({ label: t('Format'), presets: formats, value: format, onChange: id => { format = id; tell(); void host.attempt(checkProgram); } }));
    },
    /** @param {Now} state */
    update: ({ steps }) => {
      [frames, time] = [steps.length, lengthOf(steps)];
      size.set(String(edge()));
      details.update();
      tell();
    },
  };
}

/**
 * In the workspace for videos: take the chosen part as frames. ``made`` gets the file with them.
 * @param {Host} host
 * @param {{ part: () => { ref: string, from: number, to: number }, made: (file: import('../../../web/static/components/send-to.js').InputFile, here: boolean) => void }} options ``here`` tells whether somebody still looks at this
 */
export function reelPart(host, { part, made }) {
  const { h, button } = host;
  let edge = '480';
  let rate = '15';
  const size = choices(host, { label: t('Longest side in pixels'), options: SIZES.slice(1), choose: key => { edge = key; size.set(key); } });
  const each = choices(host, { label: t('Frames each second'), options: [['10', '10'], ['15', '15'], ['25', '25'], ['30', '30']], choose: key => { rate = key; each.set(key); } });
  size.set(edge);
  each.set(rate);
  const progress = h('div', { class: 'fill' });
  const go = button({ label: t('Take the frames'), icon: 'image-play', onClick: async () => {
    go.disabled = true;
    try {
      const { ref, from, to } = part();
      const { job } = await host.api('motion/reel', { file: ref, from, to, edge: Number(edge), rate: Number(rate) });
      const stop = host.watchJob(job, news => {
        host.fill(progress, h('p', { class: 'soft small', role: 'status' }, t('Taking the frames. You find this in Tasks, too.')));
        if (!['succeeded', 'failed', 'cancelled'].includes(news.state)) return;
        stop();
        go.disabled = false;
        host.fill(progress);
        if (news.state === 'succeeded') made(host.fileOf(news), go.isConnected); else if (news.state === 'failed') host.toast(news.error || t('The frames could not be taken.'), { problem: true });
      });
    } catch (error) { go.disabled = false; host.toast(host.explain(error), { problem: true }); }
  } });
  return fold(host, t('Make a moving picture'), h('p', { class: 'soft small' }, t('For a GIF or WebP of the chosen part, up to 60 seconds. You can crop it and change everything else afterwards.')), size.element, each.element, h('div', {}, go), progress);
}
