/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The reader: a full screen with the pages, and bars that only show when somebody wants them.

import { t } from '../../kit/i18n.js';
import { displayPanel } from './display.js';
import { createPaged } from './paged.js';
import { looksLikeStrip } from './pages.js';
import { chapterName, progressText } from './parts.js';
import { createStrip } from './strip.js';

const KEY = 'veil.folio.reader';
const HIDE_AFTER = 3000;
const SAVE_AFTER = 700;
const DOUBLE_TAP = 260;
/** So many chapters are ready to be opened. */
const MAX_BOOKS = 4;
/** So many chapters before and after the current one are in the list. */
const NEAR = 50;

/** @typedef {import('./frames.js').Book} Book @typedef {import('./paged.js').Look} Look */

/** @returns {Look} */
/** @param {import('./parts.js').Host} host */
function savedLook(host) {
  /** @type {Look} */
  const usual = { fit: 'page', zoom: 100, spread: 'auto', alone: true, paper: 'black', original: false };
  try { return { ...usual, ...JSON.parse(host.memory.getItem(KEY) || '{}') }; } catch { return usual; }
}

/**
 * @param {import('./parts.js').Host} host @param {number} first the chapter @param {number} page -1 is where somebody stopped
 * @returns {Promise<{ work: number, chapter: number }>} the work and its last chapter, when the reader closes
 */
export async function openReader(host, first, page) {
  const { h, fill, icon, button } = host;
  const look = savedLook(host);
  /** @type {Book | null} */
  let book = null;
  let at = 0;
  let last = 0;
  let work = 0;
  let chapter = first;
  let mode = 'ltr';
  let hideTimer = 0;
  let saveTimer = 0;
  let run = 0;
  /** What Veil knows already, as chapter and page. */
  let saved = '';

  // --- Parts of the screen ---

  const area = h('div', { class: 'fo-area', tabIndex: 0, role: 'group', 'aria-label': t('Pages'), data: { first: '' } });
  const title = h('strong', { class: 'cut' });
  const subtitle = h('span', { class: 'cut small soft' });
  const position = h('output', { class: 'small fo-position' });
  const range = h('input', { type: 'range', class: 'range', min: 0, max: 0, value: 0, 'aria-label': t('Page'), on: { input: () => { position.textContent = `${Number(range.value) + 1} / ${book?.sizes.length || 0}`; clearTimeout(slide); slide = window.setTimeout(() => way().go(Number(range.value)), 120); } } });
  let slide = 0;
  /** @param {string} label @param {string} name @param {() => void} onClick @param {boolean} [pressed] */
  const tool = (label, name, onClick, pressed) => button({ label, icon: name, iconOnly: true, onClick, pressed });
  const previous = tool(t('Previous chapter'), 'chevron-left', () => jump(-1));
  const next = tool(t('Next chapter'), 'chevron-right', () => jump(1));
  const markButton = tool(t('Bookmark'), 'bookmark', () => { void toggleMark(); }, false);
  const listButton = tool(t('Chapters'), 'list', () => { void toggleList(); }, false);
  const lookButton = tool(t('Display'), 'sliders-horizontal', () => toggleLook(), false);
  const fullButton = tool(t('Full screen'), 'maximize', () => { void toggleFullScreen(); });
  const zoomButtons = [tool(t('Zoom out'), 'zoom-out', () => way().zoom(1 / 1.4)), tool(t('Zoom in'), 'zoom-in', () => way().zoom(1.4))];
  for (const item of [...zoomButtons, fullButton]) item.classList.add('wide-only');
  const scrubber = h('div', { class: 'fo-scrubber' }, previous, range, position, next);
  const top = h('div', { class: 'stage-bar top' }, tool(t('Close'), 'arrow-left', () => dialog.close()), h('div', { class: 'fo-text grow' }, title, subtitle), markButton);
  const bottom = h('div', { class: 'stage-bar' }, scrubber, h('div', { class: 'stage-buttons' }, listButton, lookButton, zoomButtons, document.fullscreenEnabled && fullButton));
  const stage = h('div', { class: 'stage fo-stage' }, area, top, bottom);
  const dialog = h('dialog', { class: 'viewer', 'aria-label': t('Reader') }, stage);
  host.showPrompts(dialog, [[['l1', 'r1'], t('Turn page')], [['l2', 'r2'], t('Zoom')], [['stick'], t('Move')], [['south'], t('Menu')], [['west'], t('Bookmark')], [['north'], t('Chapters')], [['east'], t('Close')]]);
  const panel = h('aside', { class: 'stage-panel' });

  const wake = () => {
    stage.classList.remove('quiet');
    clearTimeout(hideTimer);
    hideTimer = window.setTimeout(() => { if (!stage.querySelector('.stage-bar :focus, .stage-bar:hover, .stage-panel')) stage.classList.add('quiet'); }, HIDE_AFTER);
  };
  const rest = () => { clearTimeout(hideTimer); stage.classList.add('quiet'); };

  // --- Chapters ---

  /** @type {Map<number, Promise<Book>>} */
  const books = new Map();
  /** @param {number} id */
  const fetchBook = id => {
    const known = books.get(id);
    if (known) return known;
    const coming = host.api(`open/${id}`);
    books.set(id, coming);
    coming.catch(() => books.delete(id));
    for (const old of books.keys()) { if (books.size <= MAX_BOOKS) break; if (old !== book?.id) books.delete(old); }
    return coming;
  };
  /** @param {number} id @param {number} place */
  const open = async (id, place) => {
    const mine = run += 1;
    save();
    clearWays();
    fill(area, h('div', { class: 'empty' }, icon('loader-circle', 'spinner')));
    try {
      const found = await fetchBook(id);
      if (mine !== run || !dialog.open) return;
      book = found;
      work = found.work; chapter = found.id;
      // It is read again by the next one who opens it, so that the place is never an old one.
      books.delete(id);
      const count = found.sizes.length;
      show(place === -1 ? (found.read && found.page >= count - 1 ? 0 : found.page) : place === -2 ? count - 1 : Math.min(place, count - 1));
    } catch (error) {
      if (mine !== run || !dialog.open) return;
      wake();
      const again = () => { void open(id, place); };
      const first = /** @type {{ code?: string }} */ (error).code === 'download_first';
      const action = first ? button({ label: t('Download'), icon: 'download', kind: 'primary', onClick: () => { void downloadThen(id, again); } }) : button({ label: t('Try again'), icon: 'refresh-cw', onClick: again });
      fill(area, h('div', { class: 'fo-sheet' }, h('div', { class: 'fo-note' }, icon(first ? 'cloud-download' : 'triangle-exclamation-point'), h('p', {}, host.explain(error)), action, button({ label: t('Close'), icon: 'x', onClick: () => dialog.close() }))));
      if (document.activeElement === area) action.focus();
    }
  };
  /** Some catalogs only have whole files. @param {number} id @param {() => void} then */
  const downloadThen = (id, then) => host.attempt(async () => {
    const mine = run;
    const { job } = await host.api('download', { ids: [id] });
    const card = host.jobCard(job, done => { if (done.state === 'succeeded') { if (mine === run) then(); return []; } return host.jobProblem(done, { label: t('Close'), run: () => dialog.close() }); });
    fill(area, h('div', { class: 'fo-sheet' }, h('div', { class: 'fo-note' }, card.element)));
    /** @type {HTMLElement | null} */ (card.element.querySelector('button'))?.focus();
  });
  /** The card before the first and after the last page. @param {Book} from @param {number} step */
  const border = (from, step) => {
    const other = step > 0 ? from.next : from.previous;
    return h('div', { class: 'fo-note' }, h('p', { class: 'soft small' }, step > 0 ? (other ? t('Next') : t('You have reached the end')) : other ? t('Before this') : t('This is the beginning')), h('p', { class: 'any-name' }, h('strong', {}, other ? chapterName(other) : from.work_title)),
      other ? button({ label: step > 0 ? t('Next chapter') : t('Previous chapter'), icon: step > 0 ? 'arrow-right' : 'arrow-left', onClick: () => { void open(other.id, step > 0 ? 0 : -2); area.focus(); } }) : button({ label: t('Close'), icon: 'x', onClick: () => dialog.close() }));
  };
  /** @param {number} step */
  const jump = step => {
    const other = step > 0 ? book?.next : book?.previous;
    if (other) void open(other.id, 0); else host.toast(step > 0 ? t('This is the last chapter.') : t('This is the first chapter.'));
  };

  // --- Where somebody is ---

  /** @param {Book} now @param {number} from @param {number} to */
  const moved = (now, from, to) => {
    const other = book !== now;
    book = now;
    at = from;
    last = to;
    const count = now.sizes.length;
    title.textContent = now.work_title;
    subtitle.textContent = chapterName(now);
    range.max = String(count - 1);
    range.value = String(from);
    range.setAttribute('aria-valuetext', t`Page ${from + 1} of ${count}`);
    position.textContent = `${from === to ? from + 1 : `${from + 1}–${to + 1}`} / ${count}`;
    area.setAttribute('aria-label', t`${chapterName(now)}, page ${from + 1} of ${count}`);
    previous.disabled = !now.previous;
    next.disabled = !now.next;
    showMark();
    if (other || !location.hash.includes(`/read/${now.id}`)) history.replaceState(null, '', `#/${host.addon.id}/read/${now.id}`);
    clearTimeout(saveTimer);
    saveTimer = window.setTimeout(save, SAVE_AFTER);
  };
  const save = () => {
    clearTimeout(saveTimer);
    if (!book || saved === `${book.id}-${last}` ) return;
    saved = `${book.id}-${last}`;
    host.api('progress', { id: book.id, page: last }).catch(() => { saved = ''; });
  };
  const whenHidden = () => { if (document.visibilityState === 'hidden') save(); };
  document.addEventListener('visibilitychange', whenHidden);

  /** Learn the size of a page from the internet. Nobody knows it before the picture is there. @param {Book} now @param {number} page @param {HTMLImageElement} image */
  const measured = (now, page, image) => {
    if (!now.live || now.sizes[page][0] || !image.naturalWidth) return;
    now.sizes = now.sizes.map((size, index) => (index === page ? [image.naturalWidth, image.naturalHeight] : size));
    const found = now.sizes.filter(([width]) => width);
    if (now === book && !now.mode && mode !== 'strip' && found.length > 1 && looksLikeStrip(found)) show(at); else way().layout();
  };
  /** @type {import('./paged.js').Context} */
  const context = { host, area, look, moved, measured, fetchBook, border, open: (id, place) => { void open(id, place); }, finished: from => { host.api('progress', { id: from.id, page: from.sizes.length - 1 }).catch(() => {}); } };
  const paged = createPaged(context, () => mode === 'rtl');
  const strip = createStrip(context);
  const way = () => (mode === 'strip' ? strip : paged);
  const clearWays = () => { paged.clear(); strip.clear(); };
  /** @param {number} place */
  const show = place => {
    if (!book) return;
    clearWays();
    mode = book.mode || (looksLikeStrip(book.sizes) ? 'strip' : 'ltr');
    stage.dataset.mode = mode;
    scrubber.dir = mode === 'rtl' ? 'rtl' : 'ltr';
    way().show(book, place);
  };

  // --- Bookmarks ---

  const showMark = () => {
    const on = !!book?.marks.some(mark => mark.page >= at && mark.page <= last);
    markButton.setAttribute('aria-pressed', String(on));
    fill(markButton, icon('bookmark', on ? 'icon-filled' : ''));
  };
  const toggleMark = async () => {
    if (!book) return;
    const now = book;
    const own = now.marks.find(mark => mark.page >= at && mark.page <= last);
    if (own?.note && !await host.ask({ title: t('Remove this bookmark?'), text: t`Its note is deleted, too: “${own.note}”`, confirm: t('Remove') })) return;
    const target = own ? own.page : at;
    await host.attempt(async () => { now.marks = (await host.api('mark', { id: now.id, page: target, note: own ? null : '' })).marks; });
    showMark();
    if (!own) host.toast(t`Bookmark set on page ${target + 1}.`, { action: { label: t('Add a note'), run: () => {
      void host.askText({ title: t('Note'), label: t('What is on this page?'), confirm: t('Save') }, async note => { now.marks = (await host.api('mark', { id: now.id, page: target, note })).marks; });
    } } });
  };

  // --- Panels ---

  let shownPanel = '';
  /** @param {string} name @param {string} label @param {() => Promise<import('../../../web/static/kit/dom.js').Child[]> | import('../../../web/static/kit/dom.js').Child[]} content */
  const togglePanel = async (name, label, content) => {
    const close = shownPanel === name;
    shownPanel = close ? '' : name;
    listButton.setAttribute('aria-pressed', String(shownPanel === 'list'));
    lookButton.setAttribute('aria-pressed', String(shownPanel === 'look'));
    if (close) { panel.remove(); area.focus(); wake(); return; }
    /** @type {import('../../../web/static/kit/dom.js').Child[]} */
    let inside = [];
    await host.attempt(async () => { inside = await content(); });
    if (shownPanel !== name || !dialog.open) return;
    panel.setAttribute('aria-label', label);
    fill(panel, h('div', { class: 'dialog-head' }, h('h2', {}, label), button({ label: t`Close ${label.toLowerCase()}`, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { void togglePanel(name, label, content); } })), h('div', { class: 'dialog-body fill' }, inside));
    stage.append(panel);
    wake();
    host.focusElement(/** @type {HTMLElement} */ (panel.querySelector('[data-first]') || panel.querySelector('button')));
  };
  const closePanel = () => { if (shownPanel === 'list') void toggleList(); else if (shownPanel) toggleLook(); };
  const toggleList = () => togglePanel('list', t('Chapters'), async () => {
    if (!book) return [];
    const now = book;
    /** @type {{ list: import('./parts.js').Chapter[] }} */
    const { list } = await host.api(`work/${now.work}`);
    const place = list.findIndex(chapter => chapter.id === now.id);
    const from = Math.max(0, place - NEAR);
    return [h('ul', { class: 'fo-chapters' }, list.slice(from, place + NEAR + 1).map(chapter => h('li', {}, h('button', {
      type: 'button', class: 'fo-open', 'aria-current': chapter.id === now.id ? 'true' : null, data: chapter.id === now.id ? { first: '' } : {}, on: { click: () => { closePanel(); if (chapter.id !== now.id) void open(chapter.id, -1); } },
    }, icon(chapter.id === now.id ? 'book-open' : chapter.read ? 'circle-check' : 'circle'), h('span', { class: 'fo-text' }, h('span', { class: 'any-name' }, chapterName(chapter)), h('span', { class: 'soft small' }, progressText(chapter))))))),
    now.marks.length > 0 && h('h3', {}, t('Bookmarks in this chapter')), now.marks.length > 0 && h('ul', { class: 'fo-chapters' }, now.marks.map(mark => h('li', {}, h('button', { type: 'button', class: 'fo-open', on: { click: () => { closePanel(); way().go(mark.page); } } }, icon('bookmark'), h('span', { class: 'fo-text' }, h('span', {}, t`Page ${mark.page + 1}`), mark.note && h('span', { class: 'soft small any-name' }, mark.note)))))),
    list.length > 1 && h('div', {}, button({ label: t('Show the whole list'), icon: 'list', onClick: () => { dialog.close(); location.replace(`#/${host.addon.id}/work/${now.work}`); } }))];
  });
  const toggleLook = () => { void togglePanel('look', t('Display'), () => displayPanel(host, look, { mode: book?.chosen_mode || '', strip: mode === 'strip', changed, choose: chooseMode })); };
  const paint = () => { stage.dataset.paper = look.paper; };
  /** @param {boolean} pictures whether other pictures are needed */
  const changed = pictures => {
    try { host.memory.setItem(KEY, JSON.stringify(look)); } catch { /* A private window may refuse. */ }
    paint();
    if (pictures) show(at); else way().layout();
  };
  /** @param {string} chosen */
  const chooseMode = async chosen => {
    if (!book) return;
    const now = book;
    await host.attempt(async () => {
      await host.api('work', { id: now.work, mode: chosen });
      books.clear();
      const fresh = await host.api(`open/${now.id}`);
      if (book !== now) return;
      book = fresh;
      show(at);
    });
  };
  const toggleFullScreen = async () => { try { if (document.fullscreenElement) await document.exitFullscreen(); else await stage.requestFullscreen(); } catch { /* Refused by the browser. */ } };

  // --- Touch and mouse ---

  /** @param {number} side -1 is left @returns {number} the step in the order of reading */
  const sideways = side => (mode === 'rtl' ? -side : side);
  const canScroll = (/** @type {number} */ step) => (step > 0 ? area.scrollTop + area.clientHeight < area.scrollHeight - 2 : area.scrollTop > 2);
  const crossable = () => area.scrollWidth > area.clientWidth + 2;
  let tapTimer = 0;
  let dragged = false;
  let start = { x: 0, y: 0, time: 0, id: -1 };
  area.addEventListener('click', event => {
    if (dragged || /** @type {Element} */ (event.target).closest('button, a')) return;
    const box = area.getBoundingClientRect();
    const x = (event.clientX - box.left) / box.width;
    const y = (event.clientY - box.top) / box.height;
    if (mode === 'strip' ? y < 0.25 || y > 0.75 : x < 0.3 || x > 0.7) { rest(); way().turn(mode === 'strip' ? (y < 0.5 ? -1 : 1) : sideways(x < 0.5 ? -1 : 1)); return; }
    if (tapTimer) { clearTimeout(tapTimer); tapTimer = 0; way().zoom(way().zoomed() ? 0 : 2.2, event.clientX - box.left, event.clientY - box.top); return; }
    tapTimer = window.setTimeout(() => { tapTimer = 0; if (stage.classList.contains('quiet')) wake(); else rest(); }, DOUBLE_TAP);
  });
  area.addEventListener('pointerdown', event => { dragged = false; if (event.isPrimary && !event.button) start = { x: event.clientX, y: event.clientY, time: event.timeStamp, id: event.pointerId }; });
  area.addEventListener('pointermove', event => {
    if (event.pointerType !== 'mouse') return;
    if (event.buttons !== 1 || start.id !== event.pointerId) { if (Math.abs(event.movementX) + Math.abs(event.movementY) > 2) wake(); return; }
    if (Math.hypot(event.clientX - start.x, event.clientY - start.y) > 6) dragged = true;
    if (dragged) area.scrollBy(-event.movementX, -event.movementY);
  });
  area.addEventListener('pointerup', event => {
    if (event.pointerId !== start.id || event.pointerType === 'mouse') return;
    const dx = event.clientX - start.x;
    const dy = event.clientY - start.y;
    if (Math.hypot(dx, dy) > 12) dragged = true;
    if (mode !== 'strip' && !crossable() && event.timeStamp - start.time < 800 && Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) { rest(); way().turn(sideways(dx < 0 ? 1 : -1)); }
  });
  let spread = 0;
  /** @param {TouchList} touches */
  const fingers = touches => { const box = area.getBoundingClientRect(); return { distance: Math.hypot(touches[0].clientX - touches[1].clientX, touches[0].clientY - touches[1].clientY), x: (touches[0].clientX + touches[1].clientX) / 2 - box.left, y: (touches[0].clientY + touches[1].clientY) / 2 - box.top }; };
  area.addEventListener('touchmove', event => {
    if (event.touches.length !== 2) { spread = 0; return; }
    event.preventDefault();
    dragged = true;
    start.id = -1;
    const now = fingers(event.touches);
    if (spread) way().zoom(now.distance / spread, now.x, now.y);
    spread = now.distance;
  }, { passive: false });
  area.addEventListener('touchend', () => { spread = 0; });
  let lastWheel = 0;
  area.addEventListener('wheel', event => {
    const box = area.getBoundingClientRect();
    if (event.ctrlKey) { event.preventDefault(); way().zoom(event.deltaY < 0 ? 1.15 : 1 / 1.15, event.clientX - box.left, event.clientY - box.top); return; }
    if (mode === 'strip' || !event.deltaY || canScroll(event.deltaY)) { lastWheel = event.timeStamp; return; }
    event.preventDefault();
    if (event.timeStamp - lastWheel < 350) return; // The rest of the same movement.
    lastWheel = event.timeStamp;
    way().turn(event.deltaY > 0 ? 1 : -1);
  }, { passive: false });

  // --- Keys and gamepad ---

  /** One screen further, and then to the next page. @param {number} step */
  const advance = step => { if (mode !== 'strip' && canScroll(step)) area.scrollBy({ top: step * area.clientHeight * 0.85 }); else way().turn(step); };
  host.onAction(dialog, ({ action, x, y, repeated }) => {
    const inPanel = panel.contains(document.activeElement);
    const onArea = !inPanel && (document.activeElement === dialog || area.contains(document.activeElement));
    if (action === 'back') { if (shownPanel) { closePanel(); return true; } if (!onArea) { area.focus(); rest(); return true; } return false; }
    if (action === 'extra') { void toggleMark(); return true; }
    if (action === 'search') { void toggleList(); return true; }
    if (action === 'menu') { toggleLook(); return true; }
    if (inPanel) return false;
    if (action === 'zoomIn' || action === 'zoomOut') { if (mode === 'strip') area.scrollBy({ top: (action === 'zoomIn' ? 0.5 : -0.5) * area.clientHeight }); else way().zoom(action === 'zoomIn' ? 1.25 : 0.8); return true; }
    if (action === 'pan') { area.scrollBy(x * 24, y * 24); return true; }
    if (action === 'prevTab' || action === 'nextTab') { if (!repeated) way().turn(action === 'nextTab' ? 1 : -1); return true; }
    if (document.activeElement === range && mode === 'rtl' && (action === 'left' || action === 'right')) {
      if (action === 'left') range.stepUp(); else range.stepDown();
      range.dispatchEvent(new Event('input', { bubbles: true }));
      return true;
    }
    if (!onArea) return false;
    if (action === 'confirm') { if (document.activeElement !== area) return false; wake(); listButton.focus(); return true; }
    if (action === 'left' || action === 'right') { way().turn(mode === 'strip' ? (action === 'right' ? 1 : -1) : sideways(action === 'right' ? 1 : -1)); return true; }
    const step = action === 'down' ? 1 : -1;
    if (canScroll(step)) area.scrollBy({ top: step * area.clientHeight * 0.25 });
    else { const inside = /** @type {HTMLElement | null} */ (step > 0 && document.activeElement === area ? area.querySelector('.fo-note button') : null); wake(); (inside || (step > 0 ? listButton : markButton)).focus(); }
    return true;
  });
  dialog.addEventListener('keydown', event => {
    if (event.ctrlKey || event.altKey || event.metaKey || event.target !== area) return;
    const count = book?.sizes.length || 0;
    /** @type {Record<string, () => void>} */
    const keys = { ' ': () => advance(event.shiftKey ? -1 : 1), PageDown: () => advance(1), PageUp: () => advance(-1), Home: () => way().go(0), End: () => way().go(count - 1), Enter: () => { wake(); listButton.focus(); }, b: () => { void toggleMark(); }, f: () => { void toggleFullScreen(); }, d: toggleLook };
    const run = keys[event.key.length === 1 ? event.key.toLowerCase() : event.key];
    if (!run) return;
    event.preventDefault();
    if (!event.repeat || event.key === ' ' || event.key.startsWith('Page')) run();
  });
  dialog.addEventListener('focusin', event => { if (event.target !== area) wake(); });
  dialog.addEventListener('cancel', event => { if (shownPanel) { event.preventDefault(); closePanel(); } });

  // --- Start and end ---

  paint();
  const closed = host.showModal(dialog);
  let size = '';
  const resized = new ResizeObserver(() => { const now = `${area.clientWidth}x${area.clientHeight}`; if (size && now !== size) way().layout(); size = now; });
  resized.observe(area);
  wake();
  void open(first, page);
  await closed;
  save();
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  document.removeEventListener('visibilitychange', whenHidden);
  resized.disconnect();
  for (const timer of [hideTimer, saveTimer, tapTimer, slide]) clearTimeout(timer);
  clearWays();
  return { work, chapter };
}
