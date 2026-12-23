/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The workspace for sound: waveform, player and tools.

import { createBench } from './bench.js';
import * as cuts from './cuts.js';
import { createHistory, same } from './edits.js';
import { cutSection } from './film-panel.js';
import { MAX_CUTS, needsTrying, lookToSend, PLAIN, silenceLevel, withoutSilence } from './sound-look.js';
import { cleanSection, soundExport, toneSection } from './sound-panel.js';
import { createSoundPlayer } from './sound-player.js';
import { createWave } from './wave.js';

/**
 * @typedef {import('./cuts.js').Part} Part
 * @typedef {import('./cuts.js').Spot} Spot
 * @typedef {import('./sound-look.js').Look} Look
 * @typedef {import('./sound-look.js').Wave} Wave
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 * @typedef {{ seconds: number, step: number, tags: Partial<import('./sound-panel.js').Tags> }} Source
 * @typedef {{ parts: Part[], look: Look }} State
 */

const KEPT = 'veil.editor.sound';
/** @type {[string, string, string][]} */
const SECTIONS = [['cut', 'Trim', 'scissors'], ['clean', 'Clean up', 'wand-sparkles'], ['tone', 'Sound', 'volume-2'], ['export', 'Export', 'download']];
const STEP = 0.05;

/**
 * ``add`` asks for more sounds. ``named`` learns what is being edited.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ started: (job: Job) => void, add: () => void, lost: (ref: string) => void, named: (text: string) => void }} options
 */
export function createSound(host, { started, add, lost, named }) {
  const { h, button, toast } = host;
  /** @type {InputFile[]} */
  let files = [];
  /** @type {Map<string, Source>} */
  const sources = new Map();
  /** @type {Map<string, Wave>} */
  const waves = new Map();
  /** Sounds that were put in once. A deleted part does not come back by itself. @type {Set<string>} */
  let placed = new Set();
  /** @type {Spot} */
  let spot = { index: 0, at: 0 };
  let loop = false;
  let open = false;

  const history = createHistory(/** @type {State} */ ({ parts: [], look: PLAIN }), () => update());
  const parts = () => history.now().parts;
  const look = () => history.now().look;
  const source = (/** @type {string} */ ref) => sources.get(ref);
  const name = (/** @type {string} */ ref) => files.find(file => file.ref === ref)?.name || 'Sound';
  const part = () => parts()[spot.index];
  const seconds = () => source(part()?.ref)?.seconds || 0;

  // --- Going through the sound ---

  let presses = 0;
  /** Small steps at first, and larger ones the longer a button is held. @param {boolean} repeated */
  const stepOf = repeated => {
    presses = repeated ? presses + 1 : 0;
    return presses < 5 ? STEP : presses < 15 ? 0.25 : presses < 30 ? 1 : Math.max(1, seconds() / 60);
  };
  /** @param {Spot} next */
  const goTo = next => {
    player.pause();
    const other = next.index !== spot.index;
    spot = { index: next.index, at: cuts.clamp(next.at, 0, source(parts()[next.index]?.ref)?.seconds || 0) };
    if (other) { update(); reveal(); } else { wave.move(spot.at); showTime(); player.show(parts(), spot, before() ? PLAIN : look()); }
  };
  /** A place of the shown file. It belongs to the part that contains it, if there is one. @param {number} at */
  const seek = at => {
    const { ref, from, to } = part();
    const index = at >= from && at <= to ? spot.index : parts().findIndex(item => item.ref === ref && at >= item.from && at <= item.to);
    goTo({ index: index < 0 ? spot.index : index, at });
  };
  /** @param {number} by */
  const scrub = by => { if (part()) goTo(cuts.spotAt(parts(), cuts.clamp(cuts.timeOf(parts(), spot) + by, 0, cuts.totalOf(parts())))); };
  /** @param {1 | -1} way */
  const jump = way => goTo(cuts.spotAt(parts(), cuts.nextMark(parts(), cuts.timeOf(parts(), spot), way)));

  // --- Changes ---

  const before = () => bench.before();
  /** @param {Partial<State>} next @param {string} [step] */
  const set = (next, step = '') => { bench.showBefore(false); stopTrying(); history.set({ ...history.now(), ...next }, step); };
  /** @param {'from' | 'to'} side @param {number} at */
  const trim = (side, at) => {
    player.pause();
    const next = cuts.trim(parts(), spot.index, side, at, seconds());
    spot = { index: spot.index, at: next[spot.index][side] };
    set({ parts: next }, `${side} ${part().id}`);
    update();
  };
  const splitHere = () => {
    if (!cuts.canSplit(parts(), spot, MAX_CUTS)) { toast('Go to a place inside of this part first.'); return; }
    player.pause();
    const next = cuts.split(parts(), spot, MAX_CUTS);
    spot = { index: spot.index + 1, at: spot.at };
    set({ parts: next });
    reveal();
  };
  const removePart = () => {
    if (parts().length < 2) return;
    player.pause();
    const next = cuts.remove(parts(), spot.index);
    const index = Math.min(spot.index, next.length - 1);
    spot = { index, at: next[index].from };
    set({ parts: next });
    toast('Part deleted. Undo brings it back.');
    if (parts().length < 2) bench.focus();
  };
  /** @param {number} level @param {boolean} everywhere */
  const silence = (level, everywhere) => {
    if (parts().some(item => !waves.has(item.ref))) { toast('Veil is still reading this sound. Try again in a moment.'); return; }
    const next = withoutSilence(parts(), ref => waves.get(ref), level, everywhere);
    if (next === parts()) { toast('No silence was found.'); return; }
    if (next.length > MAX_CUTS) { toast(`This would be more than ${MAX_CUTS} parts. Choose a lower value for silence.`); return; }
    player.pause();
    const less = cuts.totalOf(parts()) - cuts.totalOf(next);
    spot = { index: 0, at: next[0].from };
    set({ parts: next });
    toast(`${cuts.timeText(less)} of silence cut out. Undo brings it back.`);
  };

  // --- Reading the sounds ---

  /** @type {Map<string, () => void>} */
  const reading = new Map();
  /** Get the picture of a sound. Veil has to read it once. @param {string} ref */
  const read = async ref => {
    const file = source(ref);
    if (!file || waves.has(ref) || reading.has(ref)) return;
    reading.set(ref, () => {});
    const failed = (/** @type {string} */ text) => { reading.delete(ref); if (part()?.ref === ref) host.fill(wave.status, h('p', { class: 'small' }, text)); };
    const take = async () => {
      const points = new Uint8Array(await host.bytes('sounds/wave', { file: ref }));
      waves.set(ref, { points, step: file.step });
      reading.delete(ref);
      clean.suggest(silenceLevel([...waves.values()]));
      if (open) update();
    };
    try {
      const { job } = await host.api('sounds/measure', { file: ref });
      if (!job) { await take(); return; }
      const stop = host.watchJob(job, news => {
        if (part()?.ref === ref && news.state === 'running') host.fill(wave.status, h('p', { class: 'small' }, `Reading the sound … ${Math.round((news.done / Math.max(1, news.total)) * 100)} %`));
        if (!['succeeded', 'failed', 'cancelled'].includes(news.state)) return;
        stop();
        if (news.state === 'succeeded') take().catch(error => failed(host.explain(error))); else failed(news.error || 'The picture of this sound could not be made. You can still edit it.');
      });
      reading.set(ref, stop);
    } catch (error) { failed(host.explain(error)); }
  };

  // --- Listening to everything, as it will be ---

  const tried = h('audio', { hidden: true });
  let trying = '';
  /** @type {() => void} */
  let stopWatching = () => {};
  const showTrying = () => {
    const busy = trying === 'busy';
    listen.disabled = busy;
    listen.firstChild?.replaceWith(host.icon(busy ? 'loader-circle' : trying ? 'pause' : 'play', busy ? 'spinner' : 'icon-filled'));
    listen.lastChild?.replaceWith(busy ? 'Preparing …' : trying ? 'Stop' : 'Listen with all changes');
  };
  const stopTrying = () => { if (!trying) return; stopWatching(); stopWatching = () => {}; trying = ''; tried.pause(); tried.removeAttribute('src'); showTrying(); };
  const tryOut = async () => {
    if (trying) { stopTrying(); return; }
    player.pause();
    trying = 'busy';
    showTrying();
    try {
      const { job } = await host.api('sounds/try', { parts: parts().map(({ ref, from, to }) => ({ ref, from, to })), look: lookToSend(look()), at: cuts.timeOf(parts(), spot) });
      const stop = host.watchJob(job, news => {
        if (!['succeeded', 'failed', 'cancelled'].includes(news.state)) return;
        stop();
        if (trying !== 'busy') return;
        if (news.state !== 'succeeded') { stopTrying(); toast(news.error || 'This could not be prepared.', { problem: true }); return; }
        trying = 'playing';
        showTrying();
        tried.src = host.url('sounds/heard', { job: job.id });
        tried.play().catch(() => { stopTrying(); toast('Your browser did not start the sound. Press the button again.'); });
      });
      stopWatching = stop;
    } catch (error) { stopTrying(); toast(host.explain(error), { problem: true }); }
  };
  const listen = button({ label: 'Listen with all changes', icon: 'play', onClick: () => { void tryOut(); } });
  tried.addEventListener('ended', stopTrying);
  const listening = h('div', { class: 'stack stack-tight ed-listen' }, h('div', {}, listen), h('p', { class: 'soft small' }, 'Noise and loudness are only heard here: 15 seconds from the position on. Everything else is heard at once.'));

  // --- Parts of the page ---

  const player = createSoundPlayer(host, {
    moved: next => { const other = next.index !== spot.index; spot = next; if (other) { update(); reveal(); } else { wave.move(spot.at); showTime(); } },
    played: on => { play.firstChild?.replaceWith(host.icon(on ? 'pause' : 'play', 'icon-filled')); play.setAttribute('aria-label', on ? 'Pause' : 'Play'); play.title = on ? 'Pause' : 'Play'; },
    unknown: () => toast('This browser cannot play this kind of sound. “Listen with all changes” works, and so does the result.'),
  });
  const wave = createWave(host, { seek, trim, stepOf });
  const toggle = () => { stopTrying(); if (player.playing()) player.pause(); else player.play(); };
  const play = button({ label: 'Play', icon: 'play', iconOnly: true, onClick: toggle });
  const again = button({ label: 'Repeat this part', icon: 'repeat', iconOnly: true, pressed: false, onClick: () => { loop = !loop; again.setAttribute('aria-pressed', String(loop)); player.setLoop(loop); } });
  const time = h('p', { class: 'soft small grow ed-time' });
  const showTime = () => { const speed = before() ? 1 : look().speed; time.textContent = `${cuts.timeText(cuts.timeOf(parts(), spot) / speed)} of ${cuts.timeText(cuts.totalOf(parts()) / speed)}`; };
  const row = h('div', { class: 'ed-parts', role: 'group', 'aria-label': 'Parts' });
  /** @type {HTMLButtonElement[]} */
  let tiles = [];
  const drawRow = () => {
    const list = parts();
    row.hidden = list.length < 2;
    while (tiles.length > list.length) tiles.pop()?.remove();
    while (tiles.length < list.length) {
      const index = tiles.length;
      const tile = h('button', { type: 'button', class: 'ed-part ed-part-sound', on: { click: () => goTo({ index, at: parts()[index].from }) } }, h('span', { class: 'cut small' }), h('span', { class: 'small soft' }));
      tiles.push(tile);
      row.append(tile);
    }
    list.forEach((item, index) => {
      const tile = tiles[index];
      const length = cuts.timeText(cuts.lengthOf(item));
      tile.setAttribute('aria-pressed', String(index === spot.index));
      tile.setAttribute('aria-label', `Part ${index + 1}: ${name(item.ref)}, ${length}`);
      /** @type {HTMLElement} */ (tile.firstChild).textContent = `${index + 1}. ${name(item.ref)}`;
      /** @type {HTMLElement} */ (tile.lastChild).textContent = length;
    });
  };
  /** Scroll the row of parts, never the page. @param {boolean} [focus] */
  const reveal = (focus = false) => {
    const tile = tiles[spot.index];
    if (!tile) return;
    if (focus) tile.focus({ preventScroll: true });
    row.scrollTo({ left: tile.offsetLeft - (row.clientWidth - tile.offsetWidth) / 2 });
  };

  /** @type {import('./sound-panel.js').Change} */
  const change = (values, step) => set({ look: { ...look(), ...values } }, step);
  const output = soundExport(host, { now: () => history.now(), tagsOf: () => source(parts()[0]?.ref)?.tags || {}, started: job => { stopTrying(); started(job); }, changed: () => update() });
  const cut = cutSection(host, {
    split: splitHere, remove: removePart, trim, add, here: () => spot.at, addLabel: 'Add sounds',
    move: way => { player.pause(); const next = cuts.move(parts(), spot.index, way); if (next === parts()) return; spot = { index: spot.index + way, at: spot.at }; set({ parts: next }); reveal(); },
  });
  const clean = cleanSection(host, { change, silence });
  const tone = toneSection(host, { change });
  const bench = createBench(host, {
    sections: SECTIONS, first: 'cut', parts: { cut, clean, tone, export: output }, steps: history, below: [listening],
    compared: () => update(), opened: section => { listening.classList.toggle('ed-quiet', section === 'cut'); update(); },
  });
  const view = h('div', { class: 'ed-view' }, h('div', { class: 'ed-frame-area' }, wave.element, h('div', { class: 'ed-play', role: 'group', 'aria-label': 'Playing' }, play, again, time, wave.wider, wave.closer)), row, player.element, tried);
  const element = h('div', { class: 'ed-work ed-sound', hidden: true }, view, bench.panel);

  // --- Showing ---

  const keep = () => {
    try { if (files.length) sessionStorage.setItem(KEPT, JSON.stringify({ files, state: history.now(), placed: [...placed], tags: output.written() })); else sessionStorage.removeItem(KEPT); } catch { /* Then only a reload loses the work. */ }
  };
  const update = () => {
    const list = parts();
    if (!list.length) return;
    keep();
    // Undo can bring back a list with fewer parts.
    if (!list[spot.index]) spot = cuts.spotAt(list, cuts.totalOf(list));
    if (!open) return;
    const { ref } = part();
    const names = new Set(list.map(item => item.ref));
    named(names.size > 1 ? `${names.size} sounds` : name(ref));
    cut.update({ parts: list, spot, part: part(), seconds: seconds() });
    for (const item of [clean, tone, output]) item.update(history.now());
    listen.classList.toggle('primary', needsTrying(look()));
    if (waves.has(ref)) host.fill(wave.status); else void read(ref);
    wave.update({ wave: waves.get(ref), seconds: seconds(), parts: list.filter(item => item.ref === ref), part: part(), position: spot.at });
    player.show(list, spot, before() ? PLAIN : look());
    drawRow();
    showTime();
    bench.update(element);
  };

  // --- Keys and gamepad ---

  host.showPrompts(element, [[['south'], 'Select'], [['east'], 'Back'], [['l1', 'r1'], 'Next cut or tool'], [['l2', 'r2'], 'Go back or forward'], [['west'], 'Before'], [['north'], 'Undo']]);
  element.addEventListener('keydown', event => {
    if (event.key !== ' ' || event.target instanceof HTMLButtonElement || host.isTextField(event.target) || event.target instanceof HTMLInputElement || (event.target instanceof Element && event.target.closest('summary'))) return;
    event.preventDefault();
    toggle();
  });
  host.onAction(element, ({ action, repeated }) => {
    const active = document.activeElement;
    switch (action) {
      case 'zoomIn': case 'zoomOut': if (active instanceof HTMLInputElement) return false; scrub(stepOf(repeated) * (action === 'zoomIn' ? 1 : -1)); return true;
      case 'prevTab': case 'nextTab': {
        const way = action === 'nextTab' ? 1 : -1;
        if (view.contains(active)) { jump(way); if (row.contains(active)) reveal(true); return true; }
        bench.next(way);
        return true;
      }
      default: return bench.act(action);
    }
  });
  bench.listen(() => open && element.checkVisibility());

  /** Learn about new sounds and put them at the end. Those that cannot be read are left out. */
  const prepare = async () => {
    let list = parts();
    for (const { ref } of files) {
      if (sources.has(ref) && placed.has(ref)) continue;
      try {
        if (!sources.has(ref)) sources.set(ref, await host.api('sounds/look', { file: ref }));
        if (placed.has(ref)) continue;
        if (list.length >= MAX_CUTS) { toast(`A sound can have up to ${MAX_CUTS} parts.`); break; }
        placed.add(ref);
        list = cuts.append(list, ref, source(ref)?.seconds || 0);
      } catch (error) { toast(`${name(ref)}: ${host.explain(error)}`, { problem: true }); lost(ref); }
    }
    list = list.filter(item => sources.has(item.ref));
    if (!parts().length) history.start({ parts: list, look: look() }); else if (!same(list, parts())) history.set({ parts: list, look: look() });
  };

  return {
    element, bar: bench.bar, owner: output.owner, load: output.load, setFormats: output.setFormats,
    dirty: () => history.canUndo(),
    /** The chosen sounds. Parts of others are removed. @param {InputFile[]} next */
    take: next => {
      const known = new Set(next.map(file => file.ref));
      files = next;
      placed = new Set([...placed].filter(ref => known.has(ref)));
      for (const ref of waves.keys()) if (!known.has(ref)) waves.delete(ref);
      if (parts().some(item => !known.has(item.ref))) {
        spot = { index: 0, at: 0 };
        const rest = parts().filter(item => known.has(item.ref));
        if (!rest.length) output.setWritten({});
        history.start({ parts: rest, look: rest.length ? look() : PLAIN });
      }
      keep();
    },
    /** What was there before the page was loaded again. @returns {{ files: InputFile[], use: () => void } | null} */
    kept: () => {
      try {
        const old = JSON.parse(sessionStorage.getItem(KEPT) || 'null');
        return Array.isArray(old?.files) && Array.isArray(old.state?.parts) ? { files: old.files, use: () => { placed = new Set(old.placed); output.setWritten(old.tags || {}); history.start({ parts: old.state.parts, look: { ...PLAIN, ...old.state.look } }); } } : null;
      } catch { return null; }
    },
    /** @returns {Promise<boolean>} whether there is something to edit */
    open: async () => {
      await prepare();
      if (!parts().length) return false;
      open = true;
      element.hidden = false;
      bench.open(bench.section());
      return true;
    },
    pause: () => { player.pause(); stopTrying(); },
    close: () => { open = false; element.hidden = true; stopTrying(); player.close(); for (const stop of reading.values()) stop(); reading.clear(); },
    focus: bench.focus,
  };
}
