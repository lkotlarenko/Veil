/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The workspace for videos: player, timeline and tools.

import * as cuts from './cuts.js';
import { createHistory, same } from './edits.js';
import { cutSection, filmExport, shapeSection, soundSection } from './film-panel.js';
import { createPlayer } from './player.js';
import { choices } from './sections.js';
import { createTimeline } from './timeline.js';

/**
 * @typedef {import('./cuts.js').Part} Part
 * @typedef {import('./cuts.js').Source} Source
 * @typedef {import('./cuts.js').Spot} Spot
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 */

const KEPT = 'veil.editor.film';
const SECTIONS = [['cut', 'Cut', 'scissors'], ['shape', 'Shape', 'crop'], ['sound', 'Speed and sound', 'volume-2'], ['export', 'Export', 'download']];

/**
 * ``add`` asks for more videos.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ started: (job: import('../../../web/static/kit/events.js').Job) => void, add: () => void, lost: (ref: string) => void }} options
 */
export function createFilm(host, { started, add, lost }) {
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
  let section = 'cut';
  let before = false;
  let open = false;

  const history = createHistory(/** @type {Part[]} */ ([]), () => update());
  const parts = () => history.now();
  const source = (/** @type {string} */ ref) => sources.get(ref);
  const name = (/** @type {string} */ ref) => files.find(file => file.ref === ref)?.name || 'Video';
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
  const set = (next, step = '') => { showBefore(false); history.set(next, step); };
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
    if (!cuts.canSplit(parts(), spot)) { toast('Go to a place inside of this part first.'); return; }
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
    toast('Part deleted. Undo brings it back.');
    if (parts().length < 2) host.focusElement(tabs[0]);
  };

  // --- Parts of the page ---

  const subtitles = host.createSubtitles({ changed: () => { captions.setAttribute('aria-pressed', String(subtitles.isOn())); drawSubtitles(); } });
  /** @type {ReturnType<typeof host.openDialog> | null} */
  let subtitlesOpen = null;
  const drawSubtitles = () => {
    if (!subtitlesOpen) return;
    const items = [...subtitlesOpen.body.querySelectorAll('button, input')];
    const place = items.findIndex(item => item === document.activeElement);
    host.fill(subtitlesOpen.body, h('p', { class: 'soft small' }, 'Only for watching here. The finished video does not contain them.'), ...subtitles.controls());
    if (place >= 0) { const now = [...subtitlesOpen.body.querySelectorAll('button, input')]; /** @type {HTMLElement} */ (now[Math.min(place, now.length - 1)]).focus(); }
  };
  const captions = button({ label: 'Subtitles', icon: 'captions', iconOnly: true, pressed: false, onClick: async () => {
    subtitlesOpen = host.openDialog({ title: 'Subtitles', content: [] });
    drawSubtitles();
    await subtitlesOpen.closed;
    subtitlesOpen = null;
  } });
  const player = createPlayer(host, {
    source, subtitles, moved: next => { const other = next.index !== spot.index; spot = next; if (other) { update(); timeline.reveal(spot.index); } else { timeline.move(spot.at); showTime(); } if (!player.playing()) update(); },
    played: on => { play.firstChild?.replaceWith(host.icon(on ? 'pause' : 'play', 'icon-filled')); play.setAttribute('aria-label', on ? 'Pause' : 'Play'); play.title = on ? 'Pause' : 'Play'; },
    cropped: frame => set(cuts.restyle(parts(), spot.index, everything(), () => ({ crop: same(frame, [0, 0, 1, 1]) ? null : frame })), `crop ${part().id}`),
  });
  const timeline = createTimeline(host, { source, name, trim, stepOf, seek: at => goTo({ index: spot.index, at }), choose: index => goTo({ index, at: parts()[index].from }) });
  const toggle = () => { if (player.playing()) player.pause(); else { showBefore(false); player.play(); } };
  const play = button({ label: 'Play', icon: 'play', iconOnly: true, onClick: toggle });
  const undo = button({ label: 'Undo', icon: 'undo-2', iconOnly: true, onClick: () => history.undo() });
  const redo = button({ label: 'Redo', icon: 'redo-2', iconOnly: true, onClick: () => history.redo() });
  const compare = button({ label: 'Before', icon: 'contrast', pressed: false, onClick: () => showBefore(!before) });
  const time = h('p', { class: 'soft small grow ed-time' });
  const showTime = () => { time.textContent = `${cuts.timeText(cuts.timeOf(parts(), spot))} of ${cuts.timeText(cuts.totalOf(parts()))}`; };
  /** @param {boolean} on */
  const showBefore = on => { if (on === before) return; before = on; compare.setAttribute('aria-pressed', String(on)); update(); };

  const now = () => ({ parts: parts(), spot, part: part(), seconds: seconds() });
  const output = filmExport(host, { now, started, changed: () => update() });
  /** @type {Record<string, import('./film-panel.js').Section>} */
  const sections = {
    cut: cutSection(host, { split: splitHere, remove: removePart, trim, add, here: () => spot.at, move: way => { player.pause(); const next = cuts.move(parts(), spot.index, way); if (next === parts()) return; spot = { index: spot.index + way, at: spot.at }; set(next); timeline.reveal(spot.index); } }),
    shape: shapeSection(host, { restyle, turn: way => set(cuts.turnPart(parts(), spot.index, everything(), way)), flip: down => set(cuts.flipPart(parts(), spot.index, everything(), down)) }),
    sound: soundSection(host, { restyle, source }),
    export: output,
  };
  const scope = choices(host, { label: 'Changes count for', options: [['all', 'All parts'], ['one', 'Only this one']], choose: key => { forAll = key === 'all'; update(); } });
  const tabs = SECTIONS.map(([id, text, symbol]) => h('button', { type: 'button', 'aria-pressed': 'false', data: { section: id }, on: { click: () => openSection(id) } }, host.icon(symbol), text));
  const tabRow = h('div', { class: 'choice ed-tabs', role: 'group', 'aria-label': 'Tools' }, tabs);
  const panel = h('div', { class: 'ed-panel stack fill' }, tabRow, scope.element, Object.values(sections).map(item => item.element));
  const view = h('div', { class: 'ed-view' }, h('div', { class: 'ed-frame-area' }, player.element, h('div', { class: 'ed-bar', role: 'group', 'aria-label': 'Video' }, play, captions, undo, redo, compare, time), timeline.bar), timeline.row);
  const element = h('div', { class: 'ed-work ed-film', hidden: true }, view, panel);

  // --- Showing ---

  const keep = () => {
    try { if (files.length) sessionStorage.setItem(KEPT, JSON.stringify({ files, parts: parts(), placed: [...placed] })); else sessionStorage.removeItem(KEPT); } catch { /* Then only a reload loses the work. */ }
  };
  const update = () => {
    const list = parts();
    if (!list.length) return;
    keep();
    // Undo can bring back a list with fewer parts.
    if (!list[spot.index]) spot = cuts.spotAt(list, cuts.totalOf(list));
    if (!open) return;
    undo.disabled = !history.canUndo();
    redo.disabled = !history.canRedo();
    scope.set(forAll ? 'all' : 'one');
    scope.element.hidden = list.length < 2 || section === 'cut' || section === 'export';
    for (const item of Object.values(sections)) item.update(now());
    player.show(list, spot, { together: output.together(), cropping: section === 'shape', before });
    timeline.update(list, spot);
    showTime();
    // A button that cannot be used any more must not keep the focus.
    if (document.activeElement?.matches(':disabled') && element.contains(document.activeElement)) host.focusElement(tabs[SECTIONS.findIndex(([id]) => id === section)]);
  };
  /** @param {string} next */
  const openSection = next => {
    section = next;
    for (const tab of tabs) tab.setAttribute('aria-pressed', String(tab.dataset.section === next));
    for (const [id, item] of Object.entries(sections)) item.element.hidden = id !== next;
    if (next === 'shape') player.pause();
    const tab = tabs.find(item => item.dataset.section === next);
    if (tab) tabRow.scrollTo({ left: tab.offsetLeft - (tabRow.clientWidth - tab.offsetWidth) / 2 });
    update();
  };

  // --- Keys and gamepad ---

  host.showPrompts(element, [[['south'], 'Select or play'], [['east'], 'Back'], [['l1', 'r1'], 'Next cut or tool'], [['l2', 'r2'], 'Go back or forward'], [['west'], 'Before'], [['north'], 'Undo']]);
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
        const index = (SECTIONS.findIndex(([id]) => id === section) + way + SECTIONS.length) % SECTIONS.length;
        openSection(SECTIONS[index][0]);
        host.focusElement(tabs[index]);
        return true;
      }
      case 'extra': showBefore(!before); return true;
      case 'search': if (document.documentElement.dataset.input !== 'gamepad') return false; history.undo(); return true;
      default: return false;
    }
  });
  document.addEventListener('keydown', event => {
    if (!open || !element.checkVisibility() || !(event.ctrlKey || event.metaKey) || event.altKey || host.isTextField(event.target) || document.querySelector('dialog[open]')) return;
    const key = event.key.toLowerCase();
    if (key !== 'z' && key !== 'y') return;
    event.preventDefault();
    if (key === 'y' || event.shiftKey) history.redo(); else history.undo();
  });

  /** Learn about new videos and put them at the end. Those that cannot be read are left out. */
  const prepare = async () => {
    let list = parts();
    for (const { ref } of files) {
      if (sources.has(ref) && placed.has(ref)) continue;
      try {
        if (!sources.has(ref)) sources.set(ref, await host.api('films/look', { file: ref }));
        if (placed.has(ref)) continue;
        if (list.length >= cuts.MAX_PARTS) { toast(`A video can have up to ${cuts.MAX_PARTS} parts.`); break; }
        placed.add(ref);
        list = cuts.append(list, ref, source(ref)?.seconds || 0);
      } catch (error) { toast(`${name(ref)}: ${host.explain(error)}`, { problem: true }); lost(ref); }
    }
    list = list.filter(item => sources.has(item.ref));
    if (!parts().length) history.start(list); else if (!same(list, parts())) history.set(list);
  };

  return {
    element, owner: output.owner, load: output.load, setFormats: output.setFormats,
    dirty: () => history.canUndo(),
    /** The chosen videos. Parts of others are removed. @param {InputFile[]} next */
    take: next => {
      const known = new Set(next.map(file => file.ref));
      files = next;
      placed = new Set([...placed].filter(ref => known.has(ref)));
      if (parts().some(item => !known.has(item.ref))) { spot = { index: 0, at: 0 }; history.start(parts().filter(item => known.has(item.ref))); }
      keep();
    },
    /** What was there before the page was loaded again. @returns {{ files: InputFile[], use: () => void } | null} */
    kept: () => {
      try {
        const old = JSON.parse(sessionStorage.getItem(KEPT) || 'null');
        return Array.isArray(old?.files) && Array.isArray(old.parts) ? { files: old.files, use: () => { placed = new Set(old.placed); history.start(old.parts); } } : null;
      } catch { return null; }
    },
    /** @returns {Promise<boolean>} whether there is something to edit */
    open: async () => {
      await prepare();
      if (!parts().length) return false;
      open = true;
      element.hidden = false;
      openSection(section);
      return true;
    },
    pause: () => player.pause(),
    close: () => { open = false; element.hidden = true; player.close(); },
    focus: () => tabs[SECTIONS.findIndex(([id]) => id === section)].focus({ preventScroll: true }),
  };
}
