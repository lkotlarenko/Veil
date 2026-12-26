/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The reader: a full screen with one book, and bars that only show when somebody wants them.

import { t } from '../../kit/i18n.js';
import { createAloud } from './aloud.js';
import { endCard } from './end.js';
import { createPages, createScroll } from './flow.js';
import { lookPanel, paint, savedLook } from './look.js';
import { createContents } from './contents.js';
import { editMark, lasting, makeCard, percentText } from './parts.js';
import { createPicking } from './picking.js';
import { createSheets, createSingle } from './sheets.js';

const HIDE_AFTER = 3500;
const SAVE_AFTER = 1500;
/** So long somebody may look at one place until it does not count as reading any more. */
const PAUSE = 150;
/** The time is told to Veil at least this often while somebody reads. */
const TELL_AFTER = 45;
/** Letters in a second, until Veil knows how fast somebody reads. */
const USUAL_SPEED = 17;
const RIGHT_TO_LEFT = /^(ar|he|fa|ur|yi|ps|sd|ug|dv)\b/i;
const NEAR = 4; // Parts of a book that are kept ready.

/**
 * @typedef {{ book: import('./parts.js').Book, text: boolean, contents: [number, string, number, string][], letters: number[], sizes: [number, number][], at: import('./flow.js').Place, marks: import('./parts.js').Mark[], language: string, keepers: import('./parts.js').Keeper[] }} Open
 * ``mark`` or ``place`` say where to begin instead of the last place.
 * @typedef {{ mark?: number, place?: import('./flow.js').Place }} Wish
 */

/** @param {import('./parts.js').Host} host @param {number} id @param {Wish} wish */
export async function openReader(host, id, wish) {
  const { h, fill, icon, button } = host;
  const { richText, named, createPlaces, sentencesOf } = await host.richText();
  const look = savedLook(host);
  /** @type {Open | null} */
  let open = null;
  /** @type {import('./flow.js').Way | null} */
  let way = null;
  /** @type {ReturnType<typeof createSheets> | null} */
  let sheets = null;
  /** @type {import('./flow.js').Seen | null} */
  let seen = null;
  let before = 0; // Letters or pages of the book in front of each part.
  /** @type {number[]} */
  let starts = [];
  /** Where somebody was before a link led away. @type {import('./flow.js').Place[]} */
  const trail = [];
  let hideTimer = 0;
  let saveTimer = 0;
  let steps = 0;

  // --- Parts of the screen ---

  const area = h('div', { class: 'bk-area', tabIndex: 0, role: 'group', data: { first: '' } });
  const foot = h('div', { class: 'bk-foot small', 'aria-hidden': 'true' });
  const title = h('strong', { class: 'cut' });
  const subtitle = h('span', { class: 'cut small soft' });
  const position = h('output', { class: 'small bk-position' });
  let slide = 0;
  const range = h('input', { type: 'range', class: 'range', min: 0, max: 1000, value: 0, 'aria-label': t('Place in the book'), on: { input: () => {
    const place = placeAt(Number(range.value) / 1000);
    position.textContent = percentText(Number(range.value) / 10);
    clearTimeout(slide);
    slide = window.setTimeout(() => { void go(place, true); }, 180);
  } } });
  /** @param {string} label @param {string} name @param {() => void} onClick @param {boolean} [pressed] */
  const tool = (label, name, onClick, pressed) => button({ label, icon: name, iconOnly: true, onClick, pressed });
  const backButton = tool(t('Back to where you were'), 'undo-2', () => { const last = trail.pop(); backButton.hidden = !trail.length; if (last) void go(last); });
  backButton.hidden = true;
  const markButton = tool(t('Bookmark'), 'bookmark', () => { void toggleMark(); }, false);
  const listButton = tool(t('Contents and search'), 'list', () => togglePanel('list'), false);
  const lookButton = tool(t('Display'), 'a-large-small', () => togglePanel('look'), false);
  const pickButton = tool(t('Mark a passage'), 'highlighter', () => { rest(); picking.begin(); });
  const aloudButton = tool(t('Read aloud'), 'volume-2', () => { if (aloud.active()) aloud.stop(); else void readAloud(); }, false);
  const fullButton = tool(t('Full screen'), 'maximize', () => { void toggleFullScreen(); });
  fullButton.classList.add('wide-only');
  const top = h('div', { class: 'stage-bar top' }, tool(t('Close'), 'arrow-left', () => dialog.close()), h('div', { class: 'bk-names grow' }, title, subtitle), backButton, markButton);

  /** @param {import('./flow.js').Place} place */
  const share = place => (starts.length ? ((starts[place.section] || 0) + (open?.text ? place.letter : 0)) / Math.max(1, before) : 0);
  /** @param {number} part between 0 and 1 @returns {import('./flow.js').Place} */
  const placeAt = part => {
    const wanted = Math.min(before - 1, Math.max(0, Math.round(part * before)));
    let section = starts.findLastIndex(start => start <= wanted);
    if (section < 0) section = 0;
    return { section, letter: open?.text ? wanted - starts[section] : 0 };
  };
  /** @param {number} section */
  const chapterAt = section => open?.contents.findLast(entry => entry[2] <= section && entry[2] >= 0)?.[1] || '';

  // --- What the parts of the book are made of ---

  /** @type {Map<number, Promise<any>>} */
  const loaded = new Map();
  /** @param {number} section */
  const load = section => {
    const known = loaded.get(section);
    if (known) return known;
    // The pages of a comic have no words.
    const coming = open && !open.text && !open.letters[section] ? Promise.resolve([]) : host.api(`section/${id}?at=${section}`).then(({ content }) => content);
    loaded.set(section, coming);
    coming.catch(() => loaded.delete(section));
    for (const old of loaded.keys()) { if (loaded.size <= NEAR * 2) break; if (Math.abs(old - section) > NEAR) loaded.delete(old); }
    return coming;
  };
  /** @param {number} section @param {import('./flow.js').Part} part */
  const showMarks = (section, part) => {
    part.places.unwrap('mark[data-mark]');
    for (const mark of open?.marks || []) {
      if (mark.section !== section || mark.kind !== 'highlight') continue;
      part.places.wrap(mark.start, mark.finish, () => h('mark', { class: 'bk-mark', data: { mark: mark.id, colour: mark.colour }, title: mark.note || undefined }));
    }
  };
  /** @param {number} section @returns {Promise<import('./flow.js').Part>} */
  const make = async section => {
    const content = await load(section);
    if (open && section + 1 < (open.text ? open.letters.length : open.sizes.length)) load(section + 1).catch(() => {});
    /** @type {import('./flow.js').Part} */
    let part;
    if (sheets) part = sheets.make(section, area, content);
    else {
      const element = h('section', { class: 'rt bk-text', lang: open?.language || undefined, dir: RIGHT_TO_LEFT.test(open?.language || '') ? 'rtl' : 'auto', data: { section } }, richText(content, {
        picture: key => host.url(`picture/${id}`, { key }), top: 1,
        link: { address: ([at]) => `#/${host.addon.id}/read/${id}/at/${at}/0`, open: to => { void follow(to); } },
      }));
      part = { element, places: createPlaces(element) };
    }
    showMarks(section, part);
    return part;
  };
  /** Follow a link inside of the book. @param {[number, string]} to */
  const follow = async ([section, name]) => {
    if (seen) { trail.push(seen.at); if (trail.length > 30) trail.shift(); backButton.hidden = false; }
    await go({ section, letter: 0 });
    const part = way?.find(section);
    const target = name && part && named(part.element, name);
    if (target && part) await way?.reveal(section, part.places.of(target));
  };
  /** @param {import('./flow.js').Place} place @param {boolean} [far] whether to remember where somebody was */
  const go = async (place, far = false) => {
    if (far && seen && steps++ === 0) { trail.push(seen.at); backButton.hidden = false; setTimeout(() => { steps = 0; }, 3000); }
    await way?.show(place);
  };

  // --- Where somebody is, and for how long ---

  let active = performance.now();
  let seconds = 0;
  let saved = '';
  /** Somebody did something, so the time since then was spent with reading. */
  const alive = () => { const now = performance.now(); seconds += Math.min(PAUSE, (now - active) / 1000); active = now; };
  const save = () => {
    clearTimeout(saveTimer);
    if (!open || !seen) return;
    const { section, letter } = seen.to.section === (open.text ? open.letters.length : open.sizes.length) - 1 && (way?.seen()?.page ?? 0) >= seen.pages - 1 ? seen.to : seen.at;
    const key = `${section}/${letter}`;
    if (key === saved && seconds < 5) return;
    const spent = seconds;
    seconds = 0; saved = key;
    host.api('place', { id, section, letter, seconds: Math.round(spent) }).then(({ percent, status }) => { if (open) Object.assign(open.book, { percent, status, seconds: open.book.seconds + spent }); }).catch(() => { seconds += spent; saved = ''; });
  };
  const whenHidden = () => { if (document.visibilityState === 'hidden') { alive(); save(); } else active = performance.now(); };
  document.addEventListener('visibilitychange', whenHidden);
  addEventListener('pagehide', save);

  /** @param {import('./flow.js').Seen} now */
  const moved = now => {
    if (!open) return;
    alive();
    seen = now;
    const part = share(now.at);
    const last = share(now.to) >= 1;
    const percent = percentText(last ? 100 : part * 100);
    range.value = String(Math.round((last ? 1 : part) * 1000));
    range.setAttribute('aria-valuetext', percent);
    position.textContent = percent;
    const chapter = chapterAt(now.at.section);
    subtitle.textContent = [chapter, open.text ? '' : t`Page ${now.at.section + 1} of ${open.sizes.length}`].filter(Boolean).join(' · ');
    area.setAttribute('aria-label', [open.book.title, chapter, open.text ? (now.pages > 1 ? t`Page ${now.page + 1} of ${now.pages} in this part` : '') : t`Page ${now.at.section + 1} of ${open.sizes.length}`].filter(Boolean).join(', '));
    fill(foot, h('span', { class: 'cut' }, chapter || open.book.title), h('span', {}, leftText(now)), h('span', {}, percent));
    showBookmark();
    clearTimeout(saveTimer);
    if (seconds > TELL_AFTER) save(); else saveTimer = window.setTimeout(save, SAVE_AFTER);
  };
  /** How long the chapter still takes. @param {import('./flow.js').Seen} now */
  const leftText = now => {
    if (!open?.text) return open ? `${now.at.section + 1} / ${open.sizes.length}` : '';
    const next = open.contents.find(entry => entry[2] > now.at.section)?.[2] ?? open.letters.length;
    const letters = (starts[next] ?? before) - (starts[now.at.section] || 0) - now.at.letter;
    const { seconds: spent, percent } = open.book;
    const speed = spent > 900 && percent > 3 ? Math.min(60, Math.max(5, (before * percent) / 100 / spent)) : USUAL_SPEED;
    return letters > 0 ? t`${lasting(letters / speed)} left in this chapter` : '';
  };

  // --- Marks ---

  const own = () => (open && seen ? open.marks.filter(mark => {
    if (mark.kind !== 'bookmark' || !seen) return false;
    const from = [seen.at.section, open?.text ? seen.at.letter : 0];
    const to = [seen.to.section, open?.text ? seen.to.letter : 1];
    const after = mark.section > from[0] || (mark.section === from[0] && mark.start >= from[1]);
    return after && (mark.section < to[0] || (mark.section === to[0] && (mark.start < to[1] || mark.start === from[1])));
  }) : []);
  const showBookmark = () => {
    const on = own().length > 0;
    markButton.setAttribute('aria-pressed', String(on));
    fill(markButton, icon('bookmark', on ? 'icon-filled' : ''));
    stage.toggleAttribute('data-marked', on);
  };
  const toggleMark = async () => {
    if (!open || !seen) return;
    const now = open;
    const [mark] = own();
    await host.attempt(async () => {
      if (mark) { await host.api('mark/delete', { id: mark.id }); now.marks = now.marks.filter(one => one.id !== mark.id); return; }
      const { section, letter } = /** @type {import('./flow.js').Seen} */ (seen).at;
      const quote = way?.find(section)?.places.range(letter, letter + 160)?.toString().trim() || '';
      now.marks = [...now.marks, (await host.api('mark/save', { book: id, kind: 'bookmark', section, start: letter, quote })).mark];
      host.toast(t('Bookmark set.'));
    });
    showBookmark();
  };
  /** @param {number} section */
  const redraw = section => { const part = way?.find(section); if (part) showMarks(section, part); };
  /** @param {import('./parts.js').Mark} mark @param {(() => void)} [leave] closes what is above the book */
  const edit = async (mark, leave) => {
    if (!open) return;
    const now = open;
    const changed = await editMark(host, mark, { keepers: now.keepers, open: leave && (() => { leave(); void way?.reveal(mark.section, mark.start); }) });
    if (changed === undefined) return;
    now.marks = changed ? now.marks.map(one => (one.id === mark.id ? changed : one)) : now.marks.filter(one => one.id !== mark.id);
    redraw(mark.section);
  };
  /** @param {'mark' | 'note' | 'card' | 'copy' | 'aloud'} action @param {import('./picking.js').Passage} passage @param {string} colour */
  const act = async (action, passage, colour) => {
    area.focus({ preventScroll: true });
    if (action === 'copy') { await host.copyText(passage.quote); return; }
    if (action === 'aloud') { await aloud.start(passage.section, passage.start); return; }
    if (!open) return;
    const now = open;
    await host.attempt(async () => {
      const { mark } = await host.api('mark/save', { book: id, kind: 'highlight', section: passage.section, start: passage.start, finish: passage.finish, quote: passage.quote, colour });
      now.marks = [...now.marks, mark];
      redraw(passage.section);
      if (action === 'note') void edit(mark); else if (action === 'card') void makeCard(host, mark, now.keepers);
    });
  };
  const sentences = (/** @type {number} */ section) => { const part = way?.find(section); return part ? sentencesOf(part.element, part.places, open?.language || '') : []; };
  const picking = createPicking({ host, area, way: () => /** @type {import('./flow.js').Way} */ (way), sentences, act: (action, passage, colour) => { void act(action, passage, colour); }, cards: () => !!open?.keepers.length, closed: () => area.focus({ preventScroll: true }) });

  // --- Reading aloud ---

  const aloud = createAloud({
    host, look, language: () => open?.language || document.documentElement.lang, sentences,
    prepare: async section => { if (!open || section >= (open.text ? open.letters.length : open.sizes.length)) return false; if (!way?.find(section)) await way?.show({ section, letter: 0 }); return !!way?.find(section); },
    now: (section, sentence) => {
      const part = way?.find(section);
      part?.places.unwrap('.bk-spoken');
      if (!part || !sentence) return;
      alive();
      void way?.reveal(section, sentence.start).then(() => { part.places.wrap(sentence.start, sentence.finish, () => h('span', { class: 'bk-spoken' })); });
    },
    changed: () => { aloudButton.setAttribute('aria-pressed', String(aloud.active())); wake(); },
  });
  const readAloud = async () => { if (seen) await aloud.start(seen.at.section, seen.at.letter); };

  // --- Bars and panels ---

  const scrubber = h('div', { class: 'bk-scrubber' }, range, position);
  const bottom = h('div', { class: 'stage-bar' }, aloud.bar, scrubber, h('div', { class: 'stage-buttons' }, listButton, lookButton, pickButton, aloudButton, document.fullscreenEnabled && fullButton));
  const stage = h('div', { class: 'stage bk-stage' }, area, foot, top, bottom, picking.bar);
  const dialog = h('dialog', { class: 'viewer', 'aria-label': t('Reader') }, stage);
  host.showPrompts(dialog, [[['l1', 'r1'], t('Turn page')], [['l2', 'r2'], t('Size of the text')], [['south'], t('Menu')], [['west'], t('Bookmark')], [['north'], t('Contents')], [['east'], t('Close')]]);
  const panel = h('aside', { class: 'stage-panel' });
  let shownPanel = '';

  const wake = () => {
    stage.classList.remove('quiet');
    clearTimeout(hideTimer);
    hideTimer = window.setTimeout(() => { if (!stage.querySelector('.stage-bar :focus-visible, .stage-panel') && !aloud.active()) stage.classList.add('quiet'); }, HIDE_AFTER);
  };
  const rest = () => { clearTimeout(hideTimer); stage.classList.add('quiet'); };

  /** @param {string} name */
  const togglePanel = name => {
    const close = shownPanel === name || !open;
    shownPanel = close ? '' : name;
    listButton.setAttribute('aria-pressed', String(shownPanel === 'list'));
    lookButton.setAttribute('aria-pressed', String(shownPanel === 'look'));
    if (close || !open) { panel.remove(); shownPanel = ''; area.focus({ preventScroll: true }); wake(); return; }
    const label = name === 'list' ? t('Contents and search') : t('Display');
    const now = open;
    panel.setAttribute('aria-label', label);
    const inside = name === 'look' ? lookPanel(host, look, { text: now.text, pdf: now.book.kind === 'PDF', changed })
      : [createContents(host, { open: now, here: () => seen?.at.section ?? 0, go: async (section, letter, finish, link) => {
        if (innerWidth < 768) togglePanel('list');
        if (link) { await follow([section, link]); return; }
        await go({ section, letter }, true);
        await way?.reveal(section, letter);
        flash(section, letter, finish);
      }, edit: mark => { void edit(mark, () => togglePanel('list')); }, changed: () => { showBookmark(); } })];
    fill(panel, h('div', { class: 'dialog-head' }, h('h2', {}, label), button({ label: t('Close'), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => togglePanel(name) })), h('div', { class: 'dialog-body fill' }, inside));
    stage.append(panel);
    wake();
    host.focusElement(/** @type {HTMLElement} */ (panel.querySelector('[data-first]') || panel.querySelector('button')));
  };
  /** Show for a moment what was looked for. @param {number} section @param {number} start @param {number} finish */
  const flash = (section, start, finish) => {
    const part = way?.find(section);
    if (!part || finish <= start) return;
    part.places.unwrap('.bk-found');
    part.places.wrap(start, finish, () => h('span', { class: 'bk-found' }));
  };
  /** @param {boolean} again */
  const changed = again => { paint(stage, look); if (again) begin(seen?.at); else way?.layout(); };
  const toggleFullScreen = async () => { try { if (document.fullscreenElement) await document.exitFullscreen(); else await stage.requestFullscreen(); } catch { /* Refused by the browser. */ } };
  /** @param {number} by */
  const resize = by => { if (open?.text) look.size = Math.max(70, Math.min(260, look.size + by)); else look.zoom = Math.max(50, Math.min(300, look.zoom + by)); changed(!open?.text); };

  // --- The book ---

  /** @param {unknown} problem */
  const failed = problem => {
    wake();
    const again = button({ label: t('Try again'), icon: 'refresh-cw', kind: 'primary', onClick: () => { void start(); } });
    fill(area, h('div', { class: 'bk-notice' }, icon('triangle-exclamation-point'), h('p', {}, host.explain(problem)), h('div', { class: 'row' }, again, button({ label: t('Close'), icon: 'x', onClick: () => dialog.close() }))));
    if (document.activeElement === area) again.focus();
  };
  /** @param {number} step */
  const edge = step => {
    if (step < 0 || !open) { host.toast(t('This is the beginning of the book.')); return; }
    save();
    void endCard(host, open.book, () => dialog.close());
  };
  /** @param {import('./flow.js').Place} [place] */
  const begin = place => {
    if (!open) return;
    way?.clear();
    const count = open.text ? open.letters.length : open.sizes.length;
    const rtl = RIGHT_TO_LEFT.test(open.language);
    sheets = open.text ? null : createSheets(host, id, open.sizes, look, createPlaces);
    stage.dataset.mode = look.mode;
    stage.dataset.kind = open.text ? 'text' : 'pages';
    /** @type {import('./flow.js').Context} */
    const context = { host, area, look, count, rtl, make, moved, edge, failed };
    way = look.mode === 'scroll' ? createScroll(context) : open.text ? createPages(context) : createSingle(context);
    const { section, letter } = place || open.at;
    void way.show({ section: Math.max(0, Math.min(count - 1, section)), letter });
  };
  const start = async () => {
    fill(area, h('div', { class: 'empty' }, icon('loader-circle', 'spinner'), h('p', {}, t('Opening the book …'))));
    try {
      let found = await host.api('open', { id });
      if (found.job) {
        const done = await new Promise(resolve => { const stop = host.watchJob(found.job, job => { if (!['queued', 'running'].includes(job.state)) { stop(); resolve(job); } }); });
        if (done.state !== 'succeeded') throw new Error(done.error || t('This book could not be opened.'));
        found = await host.api('open', { id });
      }
      if (!dialog.open || found.job) return;
      const now = /** @type {Open} */ (found);
      open = now;
      starts = []; before = 0;
      for (const size of now.text ? now.letters : now.sizes.map(() => 1)) { starts.push(before); before += size; }
      title.textContent = now.book.title;
      active = performance.now();
      const mark = now.marks.find(one => one.id === wish.mark);
      const finished = now.book.status === 'finished' && now.book.percent >= 99.5;
      begin(mark ? { section: mark.section, letter: mark.start } : wish.place || (finished ? { section: 0, letter: 0 } : now.at));
      wake();
    } catch (error) { if (dialog.open) failed(error); }
  };

  // --- Touch and mouse ---

  let tap = { x: 0, y: 0, time: 0 };
  let swiped = false;
  area.addEventListener('pointerdown', event => { swiped = false; tap = { x: event.clientX, y: event.clientY, time: event.timeStamp }; });
  area.addEventListener('pointerup', event => {
    if (event.pointerType === 'mouse' || look.mode === 'scroll') return;
    const [dx, dy] = [event.clientX - tap.x, event.clientY - tap.y];
    if (Math.abs(dx) < 45 || Math.abs(dx) < Math.abs(dy) * 1.5 || event.timeStamp - tap.time > 800 || picking.active() || area.scrollWidth > area.clientWidth + 2) return;
    swiped = true;
    rest();
    way?.turn((dx < 0 ? 1 : -1) * (area.querySelector('[dir="rtl"]') ? -1 : 1));
  });
  area.addEventListener('click', event => {
    const target = /** @type {HTMLElement} */ (event.target);
    if (swiped || event.timeStamp - tap.time > 600 || Math.hypot(event.clientX - tap.x, event.clientY - tap.y) > 8 || target.closest('a, button')) return;
    if (picking.active()) { if (!picking.stepping()) picking.close(); return; }
    if (getSelection()?.isCollapsed === false) return;
    const number = Number(/** @type {HTMLElement | null} */ (target.closest('mark[data-mark]'))?.dataset.mark || 0);
    const mark = number && open?.marks.find(one => one.id === number);
    if (mark) { void edit(mark); return; }
    const box = area.getBoundingClientRect();
    const [x, y] = [(event.clientX - box.left) / box.width, (event.clientY - box.top) / box.height];
    const side = look.mode === 'scroll' ? (y < 0.2 ? -1 : y > 0.8 ? 1 : 0) : (x < 0.3 ? -1 : x > 0.7 ? 1 : 0) * (area.querySelector('[dir="rtl"]') ? -1 : 1);
    if (side) { rest(); way?.turn(side); } else if (stage.classList.contains('quiet')) wake(); else rest();
  });
  let wheeled = 0;
  area.addEventListener('wheel', event => {
    if (event.ctrlKey) { event.preventDefault(); if (event.timeStamp - wheeled > 90) { wheeled = event.timeStamp; resize(event.deltaY < 0 ? 6 : -6); } return; }
    if (look.mode === 'scroll' || !event.deltaY) return;
    if (!open?.text && (event.deltaY > 0 ? area.scrollTop + area.clientHeight < area.scrollHeight - 2 : area.scrollTop > 2)) { wheeled = event.timeStamp; return; }
    event.preventDefault();
    if (event.timeStamp - wheeled < 300) return; // The rest of the same movement.
    wheeled = event.timeStamp;
    way?.turn(event.deltaY > 0 ? 1 : -1);
  }, { passive: false });
  stage.addEventListener('pointermove', event => { if (event.pointerType === 'mouse' && stage.classList.contains('quiet')) { const { height } = stage.getBoundingClientRect(); if (event.clientY < 24 || event.clientY > height - 24) wake(); } });

  // --- Keys and gamepad ---

  host.onAction(dialog, ({ action, repeated }) => {
    const inPanel = panel.contains(document.activeElement);
    const onArea = !inPanel && (document.activeElement === dialog || area.contains(document.activeElement));
    if (picking.stepping()) {
      if (action === 'back') { picking.close(); area.focus({ preventScroll: true }); return true; }
      if (action === 'prevTab' || action === 'nextTab') { picking.grow(action === 'nextTab' ? 1 : -1); return true; }
      if (action === 'zoomIn' || action === 'zoomOut') { picking.move(action === 'zoomIn' ? 1 : -1); return true; }
      return false;
    }
    if (action === 'back') { if (shownPanel) { togglePanel(shownPanel); return true; } if (picking.active()) { picking.close(); return true; } if (!onArea) { area.focus({ preventScroll: true }); rest(); return true; } return false; }
    if (action === 'extra') { void toggleMark(); return true; }
    if (action === 'search') { if (shownPanel === 'list') { const field = /** @type {HTMLElement | null} */ (panel.querySelector('[data-search]')); if (field) host.focusElement(field); } else togglePanel('list'); return true; }
    if (action === 'menu') { togglePanel('look'); return true; }
    if (inPanel) return false;
    if (action === 'zoomIn' || action === 'zoomOut') { resize(action === 'zoomIn' ? 6 : -6); return true; }
    if (action === 'prevTab' || action === 'nextTab') { if (!repeated) { rest(); way?.turn(action === 'nextTab' ? 1 : -1); } return true; }
    if (!onArea) return false;
    if (action === 'confirm') { if (document.activeElement !== area) return false; wake(); listButton.focus(); return true; }
    if (action === 'left' || action === 'right') { rest(); way?.turn((action === 'right' ? 1 : -1) * (area.querySelector('[dir="rtl"]') ? -1 : 1)); return true; }
    if (action === 'up' || action === 'down') {
      const step = action === 'down' ? 1 : -1;
      const room = step > 0 ? area.scrollHeight - area.clientHeight - area.scrollTop : area.scrollTop;
      if (room > 2 && (look.mode === 'scroll' || !open?.text)) area.scrollBy({ top: step * area.clientHeight * 0.25 }); else { wake(); (step > 0 ? listButton : markButton).focus(); }
      return true;
    }
    return false;
  });
  dialog.addEventListener('keydown', event => {
    if (event.ctrlKey || event.altKey || event.metaKey || event.target !== area) return;
    /** @type {Record<string, () => void>} */
    const keys = { ' ': () => way?.turn(event.shiftKey ? -1 : 1), PageDown: () => way?.turn(1), PageUp: () => way?.turn(-1), Home: () => way?.jump('start'), End: () => way?.jump('end'), Enter: () => { wake(); listButton.focus(); }, b: () => { void toggleMark(); }, m: () => { rest(); picking.begin(); }, f: () => { void toggleFullScreen(); }, d: () => togglePanel('look'), c: () => togglePanel('list'), r: () => { if (aloud.active()) aloud.stop(); else void readAloud(); } };
    const run = keys[event.key.length === 1 ? event.key.toLowerCase() : event.key];
    if (!run) return;
    event.preventDefault();
    if (!event.repeat || event.key === ' ' || event.key.startsWith('Page')) run();
  });
  dialog.addEventListener('focusin', event => { if (event.target !== area && !area.contains(/** @type {Node} */ (event.target))) wake(); });
  dialog.addEventListener('cancel', event => { if (shownPanel) { event.preventDefault(); togglePanel(shownPanel); } else if (picking.active()) { event.preventDefault(); picking.close(); } });

  // --- Start and end ---

  paint(stage, look);
  const closed = host.showModal(dialog);
  let size = '';
  const resized = new ResizeObserver(() => { const now = `${area.clientWidth}x${area.clientHeight}`; if (size && now !== size) { if (sheets) begin(seen?.at); else way?.layout(); } size = now; });
  resized.observe(area);
  await start();
  await closed;
  aloud.stop();
  picking.close();
  alive();
  save();
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  document.removeEventListener('visibilitychange', whenHidden);
  removeEventListener('pagehide', save);
  resized.disconnect();
  for (const timer of [hideTimer, saveTimer, slide]) clearTimeout(timer);
  /** @type {import('./flow.js').Way | null} */ (way)?.clear();
}
