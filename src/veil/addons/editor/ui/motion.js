/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The workspace for moving pictures: every frame, their times, and the edits of a photo on all of them.

import { LOCALE, t } from '../../kit/i18n.js';
import { createBench } from './bench.js';
import { createHistory, flipped, PLAIN, same, turned } from './edits.js';
import * as frames from './frames.js';
import { framesSection, motionExport, speedSection } from './motion-panel.js';
import { createReel } from './reel.js';
import { adjustSection, cropSection, effectsSection } from './sections.js';
import { createSheets, paint } from './sheets.js';
import { createStage } from './stage.js';

/**
 * @typedef {import('./frames.js').Step} Step
 * @typedef {import('./edits.js').Recipe} Recipe
 * @typedef {{ steps: Step[], plays: number, recipe: Partial<Recipe> }} State
 * @typedef {{ moving: boolean, delays: number[], plays: number }} Source
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 */

const KEPT = 'veil.editor.motion';
/** @type {[string, string, string][]} */
const SECTIONS = [['frames', t('Frames'), 'film'], ['speed', t('Speed'), 'gauge'], ['crop', t('Crop'), 'crop'], ['adjust', t('Adjust'), 'sliders-horizontal'], ['effects', t('Effects'), 'sparkles'], ['export', t('Export'), 'download']];
/** @type {State} */
const NOTHING = { steps: [], plays: 0, recipe: {} };

/**
 * ``add`` asks for more pictures. ``named`` learns what is being edited, and ``lost`` that a file cannot be used.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ started: (job: import('../../../web/static/kit/events.js').Job) => void, add: () => void, lost: (ref: string) => void, named: (text: string) => void }} options
 */
export function createMotion(host, { started, add, lost, named }) {
  const { h, button, toast } = host;
  /** @type {InputFile[]} */
  let files = [];
  /** @type {Map<string, Source>} */
  const sources = new Map();
  /** Files whose frames are here, or were. Deleted frames do not come back by themselves. @type {Set<string>} */
  let placed = new Set();
  let most = 5000;
  let at = 0;
  let several = false;
  /** @type {Set<number>} */
  let chosen = new Set();
  /** @type {Step[]} */
  let known = [];
  let open = false;

  const history = createHistory(NOTHING, () => update());
  const steps = () => history.now().steps;
  const recipe = () => /** @type {Recipe} */ ({ ...PLAIN, ...history.now().recipe });
  const count = (/** @type {string} */ ref) => sources.get(ref)?.delays.length || 1;
  const picked = () => (several && chosen.size ? [...chosen].sort((one, two) => one - two) : [at]);
  const everyPlace = () => steps().map((_step, place) => place);

  // --- Changes ---

  /** Use other frames, and say which of them are chosen then. @param {Step[]} next @param {{ at?: number, chosen?: Iterable<number>, name?: string }} [more] */
  const setSteps = (next, { at: place = at, chosen: marks = [], name = '' } = {}) => {
    if (next.length > most) { toast(t`A moving picture can have up to ${most.toLocaleString(LOCALE)} frames.`, { problem: true }); return; }
    pause();
    at = frames.clamp(place, 0, next.length - 1);
    chosen = new Set(marks);
    known = next;
    history.set({ ...history.now(), steps: next }, name);
    reel.reveal(at);
  };
  /** @param {(delay: number, index: number) => number} change @param {string} [name] */
  const retime = (change, name = '') => setSteps(frames.retime(steps(), several && chosen.size ? picked() : everyPlace(), change), { chosen, name });
  /** @param {Partial<Recipe>} values @param {string} [name] */
  const restyle = (values, name = '') => {
    bench.showBefore(false);
    const next = Object.entries({ ...recipe(), ...values }).filter(([key, value]) => !same(value, /** @type {any} */ (PLAIN)[key]));
    history.set({ ...history.now(), recipe: Object.fromEntries(next) }, name);
  };
  /** @param {number} place */
  const go = place => { pause(); at = frames.clamp(place, 0, steps().length - 1); update(); };
  /** @param {number} place @param {boolean} upTo */
  const choose = (place, upTo) => {
    if (upTo && !several) { several = true; chosen = new Set([at]); }
    if (several) {
      if (upTo) for (let one = Math.min(at, place); one <= Math.max(at, place); one += 1) chosen.add(one);
      else if (chosen.has(place)) chosen.delete(place); else chosen.add(place);
    }
    go(place);
  };

  // --- Playing ---

  const sheets = createSheets(host, { edge: 480, most: 4, count });
  const thumbs = createSheets(host, { edge: 96, most: 120, count });
  const moving = h('canvas', { class: 'private ed-moving', width: 1, height: 1, role: 'img', 'aria-label': t('Moving picture') });
  let playing = false;
  let timer = 0;
  let round = 0;
  let run = 0;
  /** What a preview needs of the edits. */
  const seen = () => { const now = bench.before() ? {} : { ...history.now().recipe }; delete now.size; return now; };
  /** Draw a frame, and wait for the next one after its time. @param {number} place @param {number} mine */
  const playFrom = async (place, mine) => {
    const now = steps();
    const [ref, number, delay] = now[place];
    const begin = performance.now();
    try { paint(moving, await sheets.get(ref, number, seen())); } catch (error) { if (mine === run) { pause(); toast(host.explain(error), { problem: true }); } return; }
    if (mine !== run) return;
    stage.instead(moving);
    at = place;
    show();
    const next = (place + 1) % now.length;
    if (!next) round += 1;
    for (const [soon, which] of [now[next], now[(place + 16) % now.length]]) sheets.get(soon, which, seen()).catch(() => {}); // So that they are there in time.
    const { plays } = history.now();
    timer = window.setTimeout(() => {
      if (!next && plays && round >= plays) pause(); else void playFrom(next, mine);
    }, Math.max(4, delay - (performance.now() - begin)));
  };
  function pause() {
    run += 1;
    clearTimeout(timer);
    if (!playing) return;
    playing = false;
    stage.instead(null);
    update();
  }
  const play = () => {
    if (playing || steps().length < 2) return;
    playing = true;
    round = 0;
    run += 1;
    if (history.now().plays && at === steps().length - 1) at = 0;
    void playFrom(at, run);
    update();
  };
  const toggle = () => { if (playing) pause(); else play(); };
  document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); }, { signal: host.signal });

  // --- Parts of the page ---

  const stage = createStage(host, { path: 'motion/show', cropped: frame => restyle({ crop: same(frame, [0, 0, 1, 1]) ? null : frame }, 'crop') });
  const reel = createReel(host, { sheets: thumbs, choose, go });
  const playButton = button({ label: t('Play'), icon: 'play', iconOnly: true, onClick: toggle });
  const counter = h('p', { class: 'soft small grow ed-time' });
  const bar = h('div', { class: 'ed-play', role: 'group', 'aria-label': t('Moving picture') }, button({ label: t('One frame back'), icon: 'step-back', iconOnly: true, onClick: () => step(-1) }), playButton,
    button({ label: t('One frame forward'), icon: 'step-forward', iconOnly: true, onClick: () => step(1) }), counter);
  /** From the last frame, it goes on with the first one. @param {number} by */
  const step = by => { const all = steps().length; go((((at + by) % all) + all) % all); reel.reveal(at); };
  const editor = { host, recipe, file: () => steps()[at]?.[0] || '', format: () => 'png', moving: () => steps()[at]?.[1] || 0, set: restyle };
  /** All files that have a frame here. */
  const refsHere = () => [...new Set(steps().map(([ref]) => ref))];
  const output = motionExport(host, {
    started, size: () => recipe().size[0], resize: edge => restyle({ size: [edge, edge] }),
    first: () => steps()[at]?.[0] || '', files: refsHere,
    ask: () => {
      const refs = refsHere();
      return { files: refs, steps: steps().map(([ref, number, delay]) => [refs.indexOf(ref), number, delay]), plays: history.now().plays, recipe: history.now().recipe };
    },
  });
  /** Save the frame that is shown, with its edits. @param {string} form */
  const save = form => new Promise(done => {
    const [file, number] = steps()[at];
    void host.attempt(async () => {
      const { job } = await host.api('motion/still', { file, at: number, recipe: history.now().recipe, format: form, folder: output.folder() });
      const stop = host.watchJob(job, news => {
        if (!['succeeded', 'failed', 'cancelled'].includes(news.state)) return;
        stop();
        done(true);
        if (news.state !== 'succeeded') { toast(news.error || t('The frame was not saved.'), { problem: true }); return; }
        if (news.file) host.downloadJob(news);
        toast(news.file ? t('The frame is ready.') : t`Frame saved in “${news.result.folder} / ${news.result.inside}”.`);
      });
    }).then(good => { if (!good) done(false); });
  });
  const effects = effectsSection(editor);
  const parts = {
    frames: framesSection(host, {
      add, save,
      several: () => { several = !several; chosen = new Set(several ? [at] : []); update(); },
      choose: what => {
        const [low, high] = [Math.min(...chosen), Math.max(...chosen)];
        chosen = new Set(what === 'none' ? [] : everyPlace().filter(place => what === 'all' || (what === 'second' ? place % 2 === 1 : place >= low && place <= high)));
        update();
      },
      remove: () => { const gone = picked(); if (gone.length < steps().length) setSteps(frames.remove(steps(), gone), { at: at - gone.filter(place => place < at).length }); },
      duplicate: () => { const twice = picked(); setSteps(frames.duplicate(steps(), twice), { at: at + twice.filter(place => place < at).length, chosen: several ? twice.map((place, index) => place + index) : [] }); },
      move: way => {
        const before = picked();
        const { steps: next, places } = frames.move(steps(), before, way);
        const place = before.indexOf(at);
        setSteps(next, { at: place < 0 ? at : places[place], chosen: several ? places : [] });
      },
      trim: side => { if (side === 'from') setSteps(frames.trim(steps(), at, steps().length - 1), { at: 0 }); else setSteps(frames.trim(steps(), 0, at)); },
    }),
    speed: speedSection(host, {
      time: delay => retime(() => delay, 'time'), rate: each => retime(frames.evenly(each), 'rate'), faster: factor => retime(delay => delay / factor),
      reverse: () => setSteps(frames.reverse(steps()), { at: steps().length - 1 - at }), boomerang: () => setSteps(frames.boomerang(steps())),
      plays: number => { pause(); history.set({ ...history.now(), plays: number }, 'plays'); },
    }),
    crop: cropSection(editor, {
      turn: way => restyle(turned(recipe(), way)), flip: down => restyle({ ...flipped(recipe(), down), angle: -recipe().angle || 0 }),
      reset: () => restyle({ turn: PLAIN.turn, mirror: PLAIN.mirror, angle: PLAIN.angle, crop: PLAIN.crop, ratio: PLAIN.ratio }),
    }),
    adjust: adjustSection(editor), effects, export: output,
  };
  const bench = createBench(host, {
    sections: SECTIONS, first: 'frames', parts, steps: history, compared: on => { pause(); stage.compare(on); },
    opened: section => { if (section === 'crop') pause(); update(); },
  });
  const zoomButtons = h('div', { class: 'ed-zoom' }, button({ label: t('Smaller'), icon: 'zoom-out', iconOnly: true, onClick: () => { pause(); stage.zoom.zoom(1 / 1.5); } }), button({ label: t('Larger'), icon: 'zoom-in', iconOnly: true, onClick: () => { pause(); stage.zoom.zoom(1.5); } }));
  const view = h('div', { class: 'ed-view' }, h('div', { class: 'ed-frame-area' }, h('div', { class: 'ed-screen-area' }, stage.element, zoomButtons), bar, reel.element));
  const element = h('div', { class: 'ed-work ed-film ed-motion', hidden: true }, view, bench.panel);

  // --- Showing ---

  const keep = () => {
    try { if (files.length) sessionStorage.setItem(KEPT, JSON.stringify({ files, state: history.now(), placed: [...placed] })); else sessionStorage.removeItem(KEPT); } catch { /* Then only a reload loses the edits. */ }
  };
  /** What changes with every frame while it plays. */
  const show = () => {
    const now = steps();
    counter.textContent = t`${(at + 1).toLocaleString(LOCALE)} of ${now.length.toLocaleString(LOCALE)}`;
    const label = playing ? t('Pause') : t('Play');
    if (playButton.getAttribute('aria-label') !== label) {
      host.fill(playButton, host.icon(playing ? 'pause' : 'play', 'icon-filled'));
      playButton.setAttribute('aria-label', label);
      playButton.title = label;
    }
    reel.update({ steps: now, at, chosen, several });
    if (playing) reel.reveal(at);
  };
  const update = () => {
    const { steps: now, plays } = history.now();
    if (!now.length) return;
    keep();
    // Undo can bring back other frames, and then the marks mean nothing any more.
    if (now !== known) { known = now; chosen = new Set(); at = Math.min(at, now.length - 1); }
    if (!open) return;
    const names = [...new Set(now.map(([ref]) => ref))];
    named(names.length > 1 ? t`${names.length} pictures` : files.find(file => file.ref === names[0])?.name || t('Moving picture'));
    const state = { steps: now, plays, at, picked: picked(), several, chosen: chosen.size };
    parts.frames.update(state);
    parts.speed.update(state);
    output.update(state);
    for (const part of [parts.crop, parts.adjust, effects]) part.update(recipe());
    playButton.disabled = now.length < 2;
    const section = bench.section();
    element.classList.toggle('cropping', section === 'crop');
    stage.whole(section === 'crop' ? 'crop' : '');
    if (!playing) stage.show({ ref: now[at][0], name: t`Frame ${at + 1}`, recipe: recipe(), format: 'png', frame: now[at][1] });
    show();
    bench.update(element);
  };

  // --- Keys and gamepad ---

  let presses = 0;
  host.showPrompts(element, [[['south'], t('Select or play')], [['east'], t('Back')], [['l1', 'r1'], t('Next frame or tool')], [['l2', 'r2'], t('Go back or forward')], [['west'], t('Before')], [['north'], t('Undo')]]);
  element.addEventListener('keydown', event => {
    if (event.ctrlKey || event.metaKey || event.altKey || host.isTextField(event.target) || event.target instanceof HTMLInputElement) return;
    if (event.key === ',' || event.key === '.') { event.preventDefault(); step(event.key === '.' ? 1 : -1); return; }
    if (event.key !== ' ' || event.target instanceof HTMLButtonElement) return;
    event.preventDefault();
    toggle();
  });
  host.onAction(element, ({ action, repeated, x, y }) => {
    const active = document.activeElement;
    const zoomed = stage.zoom.scale() > 1;
    switch (action) {
      case 'confirm': if (active !== stage.element) return false; toggle(); return true;
      case 'zoomIn': case 'zoomOut': {
        if (active instanceof HTMLInputElement) return false;
        presses = repeated ? presses + 1 : 0;
        step((presses < 5 ? 1 : Math.max(2, Math.round(steps().length / 50))) * (action === 'zoomIn' ? 1 : -1));
        return true;
      }
      case 'prevTab': case 'nextTab': {
        const way = action === 'nextTab' ? 1 : -1;
        if (!view.contains(active)) { bench.next(way); return true; }
        const inside = reel.holds();
        step(way);
        if (inside) reel.reveal(at, true);
        return true;
      }
      case 'pan': if (!zoomed) return false; stage.zoom.pan(x * -18, y * -18); return true;
      case 'back': if (!zoomed) return false; stage.zoom.zoom(0); return true;
      default: return bench.act(action);
    }
  });
  bench.listen(() => open && element.checkVisibility());

  /** Learn about new files and put their frames at the end. */
  const prepare = async () => {
    const news = files.filter(({ ref }) => !sources.has(ref) || !placed.has(ref));
    const unknown = news.filter(({ ref }) => !sources.has(ref)).map(({ ref }) => ref);
    if (unknown.length) await learn(unknown);
    let next = steps();
    let { plays } = history.now();
    for (const { ref } of news) {
      const source = sources.get(ref);
      if (!source || placed.has(ref)) continue;
      placed.add(ref);
      if (next.length + source.delays.length > most) { toast(t`A moving picture can have up to ${most.toLocaleString(LOCALE)} frames.`, { problem: true }); lost(ref); continue; }
      if (!next.length) ({ plays } = source);
      next = [...next, ...source.delays.map((delay, place) => /** @type {Step} */ ([ref, place, Math.max(frames.SHORTEST, delay)]))];
    }
    if (next === steps()) return;
    known = next;
    const state = { ...history.now(), steps: next, plays };
    if (steps().length) history.set(state); else { at = 0; history.start(state); }
  };
  /** @param {string[]} refs */
  const learn = async refs => { for (const [ref, source] of Object.entries((await host.api('motion/look', { files: refs })).files)) sources.set(ref, source); };

  return {
    element, bar: bench.bar, owner: output.owner, load: output.load, learn,
    /** Whether a picture moves. Nobody knows before ``learn``. @param {string} ref */
    moves: ref => sources.get(ref)?.moving,
    /** @param {{ formats: import('./motion-panel.js').Format[], most: number }} options @param {any[]} presets */
    setOptions: (options, presets) => { ({ most } = options); output.setFormats(options.formats); effects.show(presets); },
    dirty: () => history.canUndo(),
    /** The chosen pictures. Frames of others are removed. @param {InputFile[]} next */
    take: next => {
      const refs = new Set(next.map(file => file.ref));
      files = next;
      placed = new Set([...placed].filter(ref => refs.has(ref)));
      if (steps().some(([ref]) => !refs.has(ref))) {
        pause();
        at = 0;
        const rest = steps().filter(([ref]) => refs.has(ref));
        history.start(rest.length ? { ...history.now(), steps: rest } : NOTHING);
      }
      keep();
    },
    /** What was there before the page was loaded again. @returns {{ files: InputFile[], use: () => void } | null} */
    kept: () => {
      try {
        const old = JSON.parse(sessionStorage.getItem(KEPT) || 'null');
        return Array.isArray(old?.files) && Array.isArray(old.state?.steps) ? { files: old.files, use: () => { placed = new Set(old.placed); history.start({ ...NOTHING, ...old.state }); } } : null;
      } catch { return null; }
    },
    /** @returns {Promise<boolean>} whether there is something to edit */
    open: async () => {
      try { await prepare(); } catch (error) { toast(host.explain(error), { problem: true }); return false; }
      if (!steps().length) return false;
      open = true;
      element.hidden = false;
      bench.open(bench.section());
      reel.reveal(at);
      return true;
    },
    pause,
    close: () => { open = false; pause(); element.hidden = true; sheets.clear(); },
    focus: bench.focus,
  };
}
