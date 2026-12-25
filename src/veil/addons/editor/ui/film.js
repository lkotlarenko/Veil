/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The workspace for videos: player, timeline and tools.

import { t } from '../../kit/i18n.js';
import { createBench } from './bench.js';
import * as cuts from './cuts.js';
import { createHistory, same } from './edits.js';
import { cutSection, filmExport, shapeSection, soundSection } from './film-panel.js';
import { createPlayer } from './player.js';
import { choices } from './sections.js';
import { PLAIN } from './sound-look.js';
import { cleanSection, toneSection } from './sound-panel.js';
import { createTrying } from './sound-try.js';
import { createSpeech } from './speech.js';
import { createTimeline } from './timeline.js';

/**
 * @typedef {import('./cuts.js').Part} Part
 * @typedef {import('./cuts.js').Source} Source
 * @typedef {import('./cuts.js').Spot} Spot
 * @typedef {{ parts: Part[], look: import('./sound-look.js').Look }} State ``look`` is what is done to the sound of all parts
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 */

const KEPT = 'veil.editor.film';
/** @type {[string, string, string][]} */
const SECTIONS = [['cut', t('Trim'), 'scissors'], ['shape', t('Crop'), 'crop'], ['sound', t('Sound'), 'volume-2'], ['clean', t('Clean up'), 'wand-sparkles'], ['speech', t('Speech'), 'captions'], ['export', t('Export'), 'download']];

/**
 * ``add`` asks for more videos. ``made`` gets a file with the frames of a part. ``named`` learns what is being edited.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ started: (job: import('../../../web/static/kit/events.js').Job) => void, add: () => void, lost: (ref: string) => void, named: (text: string) => void, made: (file: InputFile, here: boolean) => void }} options
 */
export function createFilm(host, { started, add, lost, named, made: framed }) {
  const { h, button, toast } = host;
  /** @type {InputFile[]} */
  let files = [];
  /** @type {Map<string, Source>} */
  const sources = new Map();
  /** Videos that are in the film, or were. A deleted part does not come back by itself. @type {Set<string>} */
  let placed = new Set();
  /** @type {Spot} */
  let spot = { index: 0, at: 0 };
  let forAll = true;
  let open = false;

  const history = createHistory(/** @type {State} */ ({ parts: [], look: PLAIN }), () => update());
  const parts = () => history.now().parts;
  const look = () => history.now().look;
  const source = (/** @type {string} */ ref) => sources.get(ref);
  const name = (/** @type {string} */ ref) => files.find(file => file.ref === ref)?.name || t('Video');
  const part = () => parts()[spot.index];
  const seconds = () => source(part()?.ref)?.seconds || 0;
  const everything = () => forAll && parts().length > 1;

  // --- Going through the film ---

  let presses = 0;
  /** One picture at first, and faster the longer a button is held. @param {boolean} repeated */
  const stepOf = repeated => {
    presses = repeated ? presses + 1 : 0;
    const one = 1 / (source(part()?.ref)?.rate || 25);
    return presses < 5 ? one : presses < 15 ? 0.2 : presses < 30 ? 1 : Math.max(1, seconds() / 60);
  };
  /** @param {Spot} next */
  const goTo = next => {
    player.pause();
    const other = next.index !== spot.index;
    spot = { index: next.index, at: cuts.clamp(next.at, 0, source(parts()[next.index]?.ref)?.seconds || 0) };
    update();
    if (other) timeline.reveal(spot.index);
  };
  /** Move through the film, from one part into the next. @param {number} by */
  const scrub = by => { if (part()) goTo(cuts.spotAt(parts(), cuts.clamp(cuts.timeOf(parts(), spot) + by, 0, cuts.totalOf(parts())))); };
  /** @param {1 | -1} way */
  const jump = way => goTo(cuts.spotAt(parts(), cuts.nextMark(parts(), cuts.timeOf(parts(), spot), way)));

  // --- Changes ---

  /** @param {Part[]} next @param {string} [step] */
  const set = (next, step = '') => { bench.showBefore(false); trying.stop(); history.set({ parts: next, look: look() }, step); };
  /** @type {import('./sound-panel.js').Change} */
  const change = (values, step) => { bench.showBefore(false); trying.stop(); history.set({ parts: parts(), look: { ...look(), ...values } }, step); };
  /** @param {'from' | 'to'} side @param {number} at */
  const trim = (side, at) => {
    player.pause();
    const next = cuts.trim(parts(), spot.index, side, at, seconds());
    spot = { index: spot.index, at: next[spot.index][side] };
    set(next, `${side} ${part().id}`);
    update();
  };
  /** @param {Partial<import('./cuts.js').Look>} values @param {string} [step] */
  const restyle = (values, step = '') => set(cuts.restyle(parts(), spot.index, everything(), () => values), step && `${step} ${part().id} ${forAll}`);
  const splitHere = () => {
    if (!cuts.canSplit(parts(), spot)) { toast(t('Go to a place inside of this part first.')); return; }
    player.pause();
    const next = cuts.split(parts(), spot);
    spot = { index: spot.index + 1, at: spot.at };
    set(next);
    timeline.reveal(spot.index);
  };
  const removePart = () => {
    if (parts().length < 2) return;
    player.pause();
    const next = cuts.remove(parts(), spot.index);
    const index = Math.min(spot.index, next.length - 1);
    spot = { index, at: next[index].from };
    set(next);
    toast(t('Part deleted. Undo brings it back.'));
    if (parts().length < 2) bench.focus();
  };

  // --- Parts of the page ---

  const speech = createSpeech(host, {
    film: true, parts, shown: () => part()?.ref || '', files: () => [...new Set(parts().map(item => item.ref))].filter(ref => source(ref)?.sound !== false), here: () => spot.at,
    // The same place can be in another part, or in none.
    seek: at => { const { ref, from, to } = part(); const index = at >= from && at < to ? spot.index : parts().findIndex(item => item.ref === ref && at >= item.from && at < item.to); goTo({ index: index < 0 ? spot.index : index, at }); },
    changed: made => {
      const ref = part()?.ref;
      if (!open || !ref) return;
      output.setSpeech(speech.any());
      void speech.track(ref).then(track => { if (track && part()?.ref === ref) subtitles.offer(track, made); }, () => {});
    },
  });
  const subtitles = host.createSubtitles({ made: ref => speech.track(ref), changed: () => { captions.setAttribute('aria-pressed', String(subtitles.isOn())); drawSubtitles(); } });
  /** @type {ReturnType<typeof host.openDialog> | null} */
  let subtitlesOpen = null;
  const drawSubtitles = () => {
    if (!subtitlesOpen) return;
    const items = [...subtitlesOpen.body.querySelectorAll('button, input')];
    const place = items.findIndex(item => item === document.activeElement);
    host.fill(subtitlesOpen.body, h('p', { class: 'soft small' }, t('Only for watching here. The finished video does not contain them.')), ...subtitles.controls(),
      !speech.any() && source(part()?.ref)?.sound !== false && h('div', {}, button({ label: t('Make them from speech'), icon: 'wand-sparkles', onClick: () => { subtitlesOpen?.close(); bench.open('speech'); void speech.begin(); } })));
    if (place >= 0) { const now = [...subtitlesOpen.body.querySelectorAll('button, input')]; /** @type {HTMLElement} */ (now[Math.min(place, now.length - 1)]).focus(); }
  };
  const captions = button({ label: t('Subtitles'), icon: 'captions', iconOnly: true, pressed: false, onClick: async () => {
    subtitlesOpen = host.openDialog({ title: t('Subtitles'), content: [] });
    drawSubtitles();
    await subtitlesOpen.closed;
    subtitlesOpen = null;
  } });
  const player = createPlayer(host, {
    source, subtitles, moved: next => { const other = next.index !== spot.index; spot = next; if (other) { update(); timeline.reveal(spot.index); } else { timeline.move(spot.at); showTime(); } if (!player.playing()) update(); },
    played: on => { play.firstChild?.replaceWith(host.icon(on ? 'pause' : 'play', 'icon-filled')); play.setAttribute('aria-label', on ? t('Pause') : t('Play')); play.title = on ? t('Pause') : t('Play'); },
    cropped: frame => set(cuts.restyle(parts(), spot.index, everything(), () => ({ crop: same(frame, [0, 0, 1, 1]) ? null : frame })), `crop ${part().id}`),
  });
  const timeline = createTimeline(host, { source, name, trim, stepOf, seek: at => goTo({ index: spot.index, at }), choose: index => goTo({ index, at: parts()[index].from }) });
  const toggle = () => { trying.stop(); if (player.playing()) player.pause(); else { bench.showBefore(false); player.play(); } };
  const play = button({ label: t('Play'), icon: 'play', iconOnly: true, onClick: toggle });
  const time = h('p', { class: 'soft small grow ed-time' });
  const showTime = () => { time.textContent = t`${cuts.timeText(cuts.timeOf(parts(), spot))} of ${cuts.timeText(cuts.totalOf(parts()))}`; };
  const now = () => ({ parts: parts(), spot, part: part(), seconds: seconds(), look: look() });
  const trying = createTrying(host, {
    ask: 'films/try', heard: 'films/heard', begin: () => player.pause(),
    question: () => ({ parts: parts().map(cuts.toSend), look: look(), at: cuts.timeOf(parts(), spot) }),
  });
  const cleaning = [cleanSection(host, { change }), toneSection(host, { change, film: true })];
  const output = filmExport(host, { now, made: framed, started, changed: () => update() });
  /** @type {Record<string, import('./film-panel.js').Section>} */
  const sections = {
    cut: cutSection(host, { split: splitHere, remove: removePart, trim, add, here: () => spot.at, move: way => { player.pause(); const next = cuts.move(parts(), spot.index, way); if (next === parts()) return; spot = { index: spot.index + way, at: spot.at }; set(next); timeline.reveal(spot.index); } }),
    shape: shapeSection(host, { restyle, turn: way => set(cuts.turnPart(parts(), spot.index, everything(), way)), flip: down => set(cuts.flipPart(parts(), spot.index, everything(), down)) }),
    sound: soundSection(host, { restyle, source }),
    clean: {
      element: h('div', { class: 'stack fill' }, trying.element, cleaning.map(item => item.element)),
      update: state => { for (const item of cleaning) item.update(state); trying.update(state.look); },
    },
    speech,
    export: output,
  };
  const scope = choices(host, { label: t('Changes count for'), options: [['all', t('All parts')], ['one', t('Only this one')]], choose: key => { forAll = key === 'all'; update(); } });
  const bench = createBench(host, {
    sections: SECTIONS, first: 'cut', parts: sections, steps: history, above: [scope.element], compared: () => update(),
    opened: section => { if (section === 'shape') player.pause(); update(); },
  });
  const view = h('div', { class: 'ed-view' }, h('div', { class: 'ed-frame-area' }, player.element, h('div', { class: 'ed-play', role: 'group', 'aria-label': t('Video') }, play, time, captions), timeline.bar), timeline.row);
  const element = h('div', { class: 'ed-work ed-film', hidden: true }, view, bench.panel);

  // --- Showing ---

  const keep = () => {
    try { if (files.length) sessionStorage.setItem(KEPT, JSON.stringify({ files, parts: parts(), look: look(), placed: [...placed], tags: output.written() })); else sessionStorage.removeItem(KEPT); } catch { /* Then only a reload loses the work. */ }
  };
  const update = () => {
    const list = parts();
    if (!list.length) return;
    keep();
    // Undo can bring back a list with fewer parts.
    if (!list[spot.index]) spot = cuts.spotAt(list, cuts.totalOf(list));
    if (!open) return;
    for (const id of ['clean', 'speech']) bench.leaveOut(id, list.every(item => source(item.ref)?.sound === false));
    const section = bench.section();
    const names = new Set(list.map(item => item.ref));
    named(names.size > 1 ? t`${names.size} videos` : name(list[0].ref));
    scope.set(forAll ? 'all' : 'one');
    scope.element.hidden = list.length < 2 || !['shape', 'sound'].includes(section);
    for (const item of Object.values(sections)) item.update(now());
    player.show(list, spot, { together: output.together(), cropping: section === 'shape', before: bench.before(), look: look() });
    timeline.update(list, spot);
    showTime();
    bench.update(element);
  };
  // --- Keys and gamepad ---

  host.showPrompts(element, [[['south'], t('Select or play')], [['east'], t('Back')], [['l1', 'r1'], t('Next cut or tool')], [['l2', 'r2'], t('Go back or forward')], [['west'], t('Before')], [['north'], t('Undo')]]);
  player.element.addEventListener('click', event => { if (event.target instanceof Element && !event.target.closest('.ed-crop')) toggle(); });
  element.addEventListener('keydown', event => {
    if (event.key !== ' ' || event.target instanceof HTMLButtonElement || host.isTextField(event.target) || event.target instanceof HTMLInputElement) return;
    event.preventDefault();
    toggle();
  });
  host.onAction(element, ({ action, repeated }) => {
    const active = document.activeElement;
    switch (action) {
      case 'zoomIn': case 'zoomOut': if (active instanceof HTMLInputElement) return false; scrub(stepOf(repeated) * (action === 'zoomIn' ? 1 : -1)); return true;
      case 'prevTab': case 'nextTab': {
        const way = action === 'nextTab' ? 1 : -1;
        if (view.contains(active)) { jump(way); if (timeline.row.contains(active)) timeline.reveal(spot.index, true); return true; }
        bench.next(way);
        return true;
      }
      default: return bench.act(action);
    }
  });
  bench.listen(() => open && element.checkVisibility());

  /** Learn about new videos and put them at the end. Those that cannot be read are left out. */
  const prepare = async () => {
    let list = parts();
    for (const { ref } of files) {
      if (sources.has(ref) && placed.has(ref)) continue;
      try {
        if (!sources.has(ref)) sources.set(ref, await host.api('films/look', { file: ref }));
        if (placed.has(ref)) continue;
        if (list.length >= cuts.MAX_PARTS) { toast(t`A video can have up to ${cuts.MAX_PARTS} parts.`); break; }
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
    /** The chosen videos. Parts of others are removed. @param {InputFile[]} next */
    take: next => {
      const known = new Set(next.map(file => file.ref));
      files = next;
      placed = new Set([...placed].filter(ref => known.has(ref)));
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
        return Array.isArray(old?.files) && Array.isArray(old.parts) ? { files: old.files, use: () => { placed = new Set(old.placed); output.setWritten(old.tags || {}); history.start({ parts: old.parts, look: { ...PLAIN, ...old.look } }); } } : null;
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
    pause: () => { player.pause(); trying.stop(); },
    close: () => { open = false; element.hidden = true; trying.stop(); speech.close(); player.close(); },
    focus: bench.focus,
  };
}
