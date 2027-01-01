/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The order of the files, and which of them are shown.

import { t } from '../../kit/i18n.js';
import { WEB } from './parts.js';

/** @typedef {'' | 'image' | 'moving' | 'video' | 'audio'} Kind */
/** @typedef {'newest' | 'oldest' | 'taken' | 'taken-old' | 'name' | 'longest' | 'shortest' | 'largest' | 'smallest' | 'sharpest' | 'coarsest' | 'best' | 'random'} Sort */
/** @typedef {{ kind: Kind, sort: Sort, folder: string, tags: string[], stars: string, when: string, from: string, to: string, shape: string, edge: string, captions: boolean, subtitles: boolean }} Choice */
/** @typedef {'small' | 'medium' | 'large'} Size */

const KEY = 'veil.gallery.view';
/** @type {[Kind, string][]} */
const KINDS = [['', t('Pictures and videos')], ['image', t('Pictures')], ['moving', t('Moving pictures')], ['video', t('Videos')], ['audio', t('Sound')]];
/** @type {[Sort, string][]} */
const SORTS = [
  ['newest', t('Newest first')], ['oldest', t('Oldest first')], ['taken', t('Date taken, newest first')], ['taken-old', t('Date taken, oldest first')], ['name', t('Name')],
  ['longest', t('Longest videos first')], ['shortest', t('Shortest videos first')], ['largest', t('Largest files first')], ['smallest', t('Smallest files first')],
  ['sharpest', t('Highest resolution first')], ['coarsest', t('Lowest resolution first')], ['best', t('Highest rating first')], ['random', t('Shuffled')],
];
/** @type {[Size, string][]} */
const SIZES = [['small', t('Small')], ['medium', t('Medium')], ['large', t('Large')]];
/** @type {[string, string][]} */
const STARS = [['', t('All')], ['1', t('1 or more')], ['2', t('2 or more')], ['3', t('3 or more')], ['4', t('4 or more')], ['5', t('Only 5')]];
/** @type {[string, string][]} */
const TIMES = [['', t('Any time')], ['7', t('Last 7 days')], ['30', t('Last 30 days')], ['365', t('Last 12 months')], ['other', t('Other')]];
/** @type {[string, string][]} */
const SHAPES = [['', t('All')], ['wide', t('Landscape')], ['tall', t('Portrait')], ['square', t('Square')]];
/** @type {[string, string][]} */
const EDGES = [['', t('All')], ['1280', t('1280 or more')], ['1920', t('1920 or more')], ['3840', t('3840 or more')]];
const TAGS_SHOWN = 40;
const DAY = 86400;
/** @type {Choice} */
const NOTHING = { kind: '', sort: 'newest', folder: '', tags: [], stars: '', when: '', from: '', to: '', shape: '', edge: '', captions: false, subtitles: false };
/** What is only one press away. @type {[string, Partial<Choice>, Partial<Choice>][]} its name, what it sets, and what ends it */
const QUICK = [
  [t('Pictures'), { kind: 'image' }, { kind: '' }], [t('Videos'), { kind: 'video' }, { kind: '' }],
  [t('Portrait'), { shape: 'tall' }, { shape: '' }], [t('Landscape'), { shape: 'wide' }, { shape: '' }],
  [t('With a description'), { captions: true }, { captions: false }], [t('With subtitles'), { subtitles: true }, { subtitles: false }],
];

/** Read a year, a month or a day. @param {string} text @returns {[number, number] | null} where it begins and ends, in seconds */
export function readDate(text) {
  const match = /^\s*(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?\s*$/.exec(text);
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2] || 1);
  const day = Number(match[3] || 1);
  const start = new Date(year, month - 1, day);
  if (year < 1971 || start.getMonth() !== month - 1 || start.getDate() !== day) return null;
  const end = match[3] ? new Date(year, month - 1, day + 1) : match[2] ? new Date(year, month, 1) : new Date(year + 1, 0, 1);
  return [start.getTime() / 1000, end.getTime() / 1000];
}

/**
 * @param {import('./parts.js').Host} host
 * @param {{ library: () => import('./parts.js').Library, changed: () => void, byFolder: () => boolean, tools: () => { label: string, icon: string, run: () => void }[], resized: () => void }} options
 *   ``byFolder`` tells whether a folder is open already
 */
export function createFilters(host, { library, changed, byFolder, tools, resized }) {
  const { h, button, choiceField } = host;
  /** @type {Choice} */
  const choice = { ...NOTHING };
  /** @type {Size} */
  let size = 'medium';
  try { // Only the order and the type are kept for the next visit.
    const { kind, sort, size: last } = JSON.parse(host.memory.getItem(KEY) || '{}');
    choice.kind = KINDS.find(([key]) => key === kind)?.[0] || '';
    choice.sort = SORTS.find(([key]) => key === sort)?.[0] || 'newest';
    size = SIZES.find(([key]) => key === last)?.[0] || 'medium';
  } catch { /* Start with the usual order. */ }

  let place = '';
  /** What was chosen for all files, while an album is open. @type {Choice | null} */
  let kept = null;
  // An album has its own filters, but the order and the size of the pictures belong to all files.
  const remember = () => { const { kind, sort } = place && kept ? kept : choice; host.memory.setItem(KEY, JSON.stringify({ kind, sort, size })); };

  /** @param {Partial<Choice>} change */
  const set = change => {
    Object.assign(choice, change);
    if (!place) remember();
    drawQuick();
    changed();
  };

  const quick = h('div', { class: 'chips gallery-quick', role: 'group', 'aria-label': t('Quick filters') }, QUICK.map(([label, on, off]) => h('button', { type: 'button', class: 'chip', on: { click: () => set(isOn(on) ? off : on) } }, label)));
  /** @param {Partial<Choice>} change */
  const isOn = change => Object.entries(change).every(([key, value]) => /** @type {any} */ (choice)[key] === value);
  const drawQuick = () => { [...quick.children].forEach((chip, index) => { const on = isOn(QUICK[index][1]); chip.classList.toggle('chosen', on); chip.setAttribute('aria-pressed', String(on)); }); };
  drawQuick();
  /** @param {Size} next */
  const resize = next => { size = next; remember(); resized(); };

  /** What limits the list now, with the change that ends it. @returns {[string, Partial<Choice>][]} */
  const limits = () => {
    const folder = choice.folder === String(WEB) ? t('From the web') : library().folders.find(({ id }) => String(id) === choice.folder)?.name;
    const text = (/** @type {[string, string][]} */ list, /** @type {string} */ key) => list.find(entry => entry[0] === key)?.[1] || '';
    /** @type {[string, Partial<Choice>][]} */
    const found = choice.tags.map(tag => [t`Tag “${tag}”`, { tags: choice.tags.filter(other => other !== tag) }]);
    // What the quick filters show already needs no second button.
    if (choice.kind && !['image', 'video'].includes(choice.kind)) found.push([text(KINDS, choice.kind), { kind: '' }]);
    if (choice.folder) found.push([t`In “${folder || t('a folder that is gone')}”`, { folder: '' }]);
    if (choice.stars) found.push([t`Stars: ${text(STARS, choice.stars)}`, { stars: '' }]);
    if (choice.when && (choice.when !== 'other' || readDate(choice.from) || readDate(choice.to))) {
      found.push([choice.when !== 'other' ? text(TIMES, choice.when) : `${readDate(choice.from) ? t`From ${choice.from.trim()}` : ''} ${readDate(choice.to) ? t`until ${choice.to.trim()}` : ''}`.trim(), { when: '', from: '', to: '' }]);
    }
    if (choice.shape === 'square') found.push([text(SHAPES, choice.shape), { shape: '' }]);
    if (choice.edge) found.push([t`${text(EDGES, choice.edge)} pixels`, { edge: '' }]);
    return found;
  };

  const tagButtons = () => {
    const { tags } = library();
    const shown = [...new Set([...choice.tags, ...tags.map(item => item.tag)])].slice(0, TAGS_SHOWN);
    if (!shown.length) return null;
    return h('div', { class: 'field wide' }, h('span', { class: 'label' }, t('Tags')), h('div', { class: 'chips', role: 'group', 'aria-label': t('Tags') }, shown.map(tag => {
      const chip = h('button', { type: 'button', class: `chip ${choice.tags.includes(tag) ? 'chosen' : ''}`, 'aria-pressed': choice.tags.includes(tag), on: { click: () => {
        const on = !choice.tags.includes(tag);
        chip.classList.toggle('chosen', on);
        chip.setAttribute('aria-pressed', String(on));
        set({ tags: on ? [...choice.tags, tag] : choice.tags.filter(other => other !== tag) });
      } } }, tag);
      return chip;
    })), h('span', { class: 'soft small' }, tags.length > TAGS_SHOWN ? t('These are the tags that you use most. The search finds all of them.') : t('Shows files that have all chosen tags.')));
  };

  const dates = () => {
    const problem = h('p', { class: 'problem', role: 'alert' });
    /** @param {'from' | 'to'} key @param {string} label */
    const field = (key, label) => host.textField({ label, value: choice[key], maxLength: 10, placeholder: '2024-07', on: { change: (/** @type {Event} */ event) => {
      const { value } = /** @type {HTMLInputElement} */ (event.target);
      const good = !value.trim() || readDate(value);
      host.fill(problem, !good && t('Type a year such as 2024, a month such as 2024-07, or a day such as 2024-07-31.'));
      if (good) set({ [key]: value });
    } } });
    const from = field('from', t('From'));
    const to = field('to', t('Until'));
    const other = h('div', { class: 'stack fill' }, from.element, to.element, problem);
    other.hidden = choice.when !== 'other';
    return h('div', { class: 'stack fill' }, choiceField({ label: t('Date'), options: TIMES, value: choice.when, onChange: when => { other.hidden = when !== 'other'; set({ when }); } }), other);
  };

  return {
    /** The filters above the files. */
    quick,
    /** Whether anything is left out of the list now. */
    isOn: () => limits().length > 0 || QUICK.some(([, on]) => isOn(on)),
    /** How large the pictures are. */
    size: () => size,
    /** The next larger or smaller pictures. @param {1 | -1} step */
    zoom: step => { const at = SIZES.findIndex(([key]) => key === size) + step; if (SIZES[at]) resize(SIZES[at][0]); },
    /** What the server needs to know. */
    query: () => {
      const { kind, sort, tags, stars, folder, shape, edge, when, captions, subtitles } = choice;
      const from = when === 'other' ? readDate(choice.from)?.[0] : when ? Math.floor(Date.now() / 1000 - Number(when) * DAY) : 0;
      const until = when === 'other' ? readDate(choice.to)?.[1] : 0;
      return { kind, sort, tags, stars: Number(stars), shape, edge: Number(edge), folder: folder ? Number(folder) : null, since: from || 0, until: until || 0, captions, subtitles };
    },
    set, limits,
    /** Another list is shown. Albums and saved files begin without a filter. @param {string} next */
    enter: next => {
      if (next === place) return;
      if (!place) kept = { ...choice };
      Object.assign(choice, next || !kept ? NOTHING : kept);
      place = next;
      drawQuick();
    },
    /** Somebody opens a folder, so none has to be chosen here. */
    leaveFolder: () => { choice.folder = ''; },
    /** Show everything again. The order stays. */
    clear: () => { const { sort } = choice; Object.assign(choice, NOTHING, { sort }); set({}); },
    /** The same, for a page that asks for a new list anyway. */
    forget: () => { const { sort } = choice; Object.assign(choice, NOTHING, { sort }); drawQuick(); },
    open: () => {
      const { folders, links } = library();
      /** @type {[string, string][]} */
      const places = [['', t('All')], ...folders.map(({ id, name }) => /** @type {[string, string]} */ ([String(id), name])), .../** @type {[string, string][]} */ (links ? [[String(WEB), t('From the web')]] : [])];
      const dialog = host.openDialog({ title: t('Sort and filter'), content: [
        choiceField({ label: t('Order'), options: SORTS, value: choice.sort, onChange: sort => set({ sort }) }),
        choiceField({ label: t('Size of the previews'), options: SIZES, value: size, onChange: next => resize(/** @type {Size} */ (next)) }),
        choiceField({ label: t('Show'), options: KINDS, value: choice.kind, onChange: kind => set({ kind }) }),
        places.length > 2 && !byFolder() && choiceField({ label: t('Folder'), options: places, value: choice.folder, onChange: folder => set({ folder }) }),
        tagButtons(),
        choiceField({ label: t('Stars'), options: STARS, value: choice.stars, onChange: stars => set({ stars }) }),
        dates(),
        choiceField({ label: t('Shape'), options: SHAPES, value: choice.shape, onChange: shape => set({ shape }) }),
        host.switchField({ label: t('Only with a description'), checked: choice.captions, onChange: (/** @type {boolean} */ captions) => set({ captions }) }).element,
        host.switchField({ label: t('Only with subtitles'), help: t('Made by Veil, or in a file beside the video.'), checked: choice.subtitles, onChange: (/** @type {boolean} */ subtitles) => set({ subtitles }) }).element,
        choiceField({ label: t('Longer side in pixels'), options: EDGES, value: choice.edge, onChange: edge => set({ edge }) }),
        h('div', { class: 'stack stack-tight fill' }, h('h3', {}, t('Your files')),
          h('div', { class: 'row' }, tools().map(({ label, icon, run }) => button({ label, icon, onClick: () => { dialog.close(); run(); } }))),
          h('p', { class: 'soft small' }, t('Previews are made when you first see a picture. Preparing all of them takes a while and makes scrolling faster afterwards.'))),
      ] });
      /** @type {HTMLElement | null} */ (dialog.body.querySelector('[aria-pressed="true"]'))?.focus();
    },
  };
}
