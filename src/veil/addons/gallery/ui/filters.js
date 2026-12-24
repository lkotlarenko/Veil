/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The order of the files, and which of them are shown.

import { WEB } from './parts.js';

/** @typedef {'' | 'image' | 'moving' | 'video' | 'audio'} Kind */
/** @typedef {'newest' | 'oldest' | 'name' | 'largest' | 'sharpest' | 'best' | 'random'} Sort */
/** @typedef {{ kind: Kind, sort: Sort, folder: string, tags: string[], stars: string, when: string, from: string, to: string, shape: string, edge: string }} Choice */

const KEY = 'veil.gallery.view';
/** @type {[Kind, string][]} */
const KINDS = [['', 'Pictures and videos'], ['image', 'Pictures'], ['moving', 'Moving pictures'], ['video', 'Videos'], ['audio', 'Sound']];
/** @type {[Sort, string][]} */
const SORTS = [['newest', 'Newest first'], ['oldest', 'Oldest first'], ['name', 'Name'], ['largest', 'Largest first'], ['sharpest', 'Most detail first'], ['best', 'Most stars first'], ['random', 'Shuffled']];
/** @type {[string, string][]} */
const STARS = [['', 'All'], ['1', '1 or more'], ['2', '2 or more'], ['3', '3 or more'], ['4', '4 or more'], ['5', 'Only 5']];
/** @type {[string, string][]} */
const TIMES = [['', 'Any time'], ['7', 'Last 7 days'], ['30', 'Last 30 days'], ['365', 'Last 12 months'], ['other', 'Other']];
/** @type {[string, string][]} */
const SHAPES = [['', 'All'], ['wide', 'Wide'], ['tall', 'Tall'], ['square', 'Square']];
/** @type {[string, string][]} */
const EDGES = [['', 'All'], ['1280', '1280 or more'], ['1920', '1920 or more'], ['3840', '3840 or more']];
const TAGS_SHOWN = 40;
const DAY = 86400;
/** @type {Choice} */
const NOTHING = { kind: '', sort: 'newest', folder: '', tags: [], stars: '', when: '', from: '', to: '', shape: '', edge: '' };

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
 * @param {{ library: () => import('./parts.js').Library, changed: () => void, byFolder: () => boolean, tools: () => { label: string, icon: string, run: () => void }[] }} options
 *   ``byFolder`` tells whether a folder is open already
 */
export function createFilters(host, { library, changed, byFolder, tools }) {
  const { h, button, choiceField } = host;
  /** @type {Choice} */
  const choice = { ...NOTHING };
  try { // Only the order and the type are kept for the next visit.
    const { kind, sort } = JSON.parse(localStorage.getItem(KEY) || '{}');
    choice.kind = KINDS.find(([key]) => key === kind)?.[0] || '';
    choice.sort = SORTS.find(([key]) => key === sort)?.[0] || 'newest';
  } catch { /* Start with the usual order. */ }

  let place = '';
  /** What was chosen for all files, while an album is open. @type {Choice | null} */
  let kept = null;

  /** @param {Partial<Choice>} change */
  const set = change => {
    Object.assign(choice, change);
    if (!place) localStorage.setItem(KEY, JSON.stringify({ kind: choice.kind, sort: choice.sort }));
    changed();
  };

  /** What limits the list now, with the change that ends it. @returns {[string, Partial<Choice>][]} */
  const limits = () => {
    const folder = choice.folder === String(WEB) ? 'From the web' : library().folders.find(({ id }) => String(id) === choice.folder)?.name;
    const text = (/** @type {[string, string][]} */ list, /** @type {string} */ key) => list.find(entry => entry[0] === key)?.[1] || '';
    /** @type {[string, Partial<Choice>][]} */
    const found = choice.tags.map(tag => [`Tag “${tag}”`, { tags: choice.tags.filter(other => other !== tag) }]);
    if (choice.kind) found.push([text(KINDS, choice.kind), { kind: '' }]);
    if (choice.folder) found.push([`In “${folder || 'a folder that is gone'}”`, { folder: '' }]);
    if (choice.stars) found.push([`Stars: ${text(STARS, choice.stars)}`, { stars: '' }]);
    if (choice.when && (choice.when !== 'other' || readDate(choice.from) || readDate(choice.to))) {
      found.push([choice.when !== 'other' ? text(TIMES, choice.when) : `${readDate(choice.from) ? `From ${choice.from.trim()}` : ''} ${readDate(choice.to) ? `until ${choice.to.trim()}` : ''}`.trim(), { when: '', from: '', to: '' }]);
    }
    if (choice.shape) found.push([text(SHAPES, choice.shape), { shape: '' }]);
    if (choice.edge) found.push([`${text(EDGES, choice.edge)} pixels`, { edge: '' }]);
    return found;
  };

  const tagButtons = () => {
    const { tags } = library();
    const shown = [...new Set([...choice.tags, ...tags.map(item => item.tag)])].slice(0, TAGS_SHOWN);
    if (!shown.length) return null;
    return h('div', { class: 'field wide' }, h('span', { class: 'label' }, 'Tags'), h('div', { class: 'chips', role: 'group', 'aria-label': 'Tags' }, shown.map(tag => {
      const chip = h('button', { type: 'button', class: `chip ${choice.tags.includes(tag) ? 'chosen' : ''}`, 'aria-pressed': choice.tags.includes(tag), on: { click: () => {
        const on = !choice.tags.includes(tag);
        chip.classList.toggle('chosen', on);
        chip.setAttribute('aria-pressed', String(on));
        set({ tags: on ? [...choice.tags, tag] : choice.tags.filter(other => other !== tag) });
      } } }, tag);
      return chip;
    })), h('span', { class: 'soft small' }, tags.length > TAGS_SHOWN ? 'These are the tags that you use most. The search finds all of them.' : 'Shows files that have all chosen tags.'));
  };

  const dates = () => {
    const problem = h('p', { class: 'problem', role: 'alert' });
    /** @param {'from' | 'to'} key @param {string} label */
    const field = (key, label) => host.textField({ label, value: choice[key], maxLength: 10, placeholder: '2024-07', on: { change: (/** @type {Event} */ event) => {
      const { value } = /** @type {HTMLInputElement} */ (event.target);
      const good = !value.trim() || readDate(value);
      host.fill(problem, !good && 'Type a year such as 2024, a month such as 2024-07, or a day such as 2024-07-31.');
      if (good) set({ [key]: value });
    } } });
    const from = field('from', 'From');
    const to = field('to', 'Until');
    const other = h('div', { class: 'stack fill' }, from.element, to.element, problem);
    other.hidden = choice.when !== 'other';
    return h('div', { class: 'stack fill' }, choiceField({ label: 'Date', options: TIMES, value: choice.when, onChange: when => { other.hidden = when !== 'other'; set({ when }); } }), other);
  };

  return {
    /** What the server needs to know. */
    query: () => {
      const { kind, sort, tags, stars, folder, shape, edge, when } = choice;
      const from = when === 'other' ? readDate(choice.from)?.[0] : when ? Math.floor(Date.now() / 1000 - Number(when) * DAY) : 0;
      const until = when === 'other' ? readDate(choice.to)?.[1] : 0;
      return { kind, sort, tags, stars: Number(stars), shape, edge: Number(edge), folder: folder ? Number(folder) : null, since: from || 0, until: until || 0 };
    },
    set, limits,
    /** Another list is shown. Albums and saved files begin without a filter. @param {string} next */
    enter: next => {
      if (next === place) return;
      if (!place) kept = { ...choice };
      Object.assign(choice, next || !kept ? NOTHING : kept);
      place = next;
    },
    /** Somebody opens a folder, so none has to be chosen here. */
    leaveFolder: () => { choice.folder = ''; },
    /** Show everything again. The order stays. */
    clear: () => { const { sort } = choice; Object.assign(choice, NOTHING, { sort }); set({}); },
    /** The same, for a page that asks for a new list anyway. */
    forget: () => { const { sort } = choice; Object.assign(choice, NOTHING, { sort }); },
    open: () => {
      const { folders, links } = library();
      /** @type {[string, string][]} */
      const places = [['', 'All'], ...folders.map(({ id, name }) => /** @type {[string, string]} */ ([String(id), name])), .../** @type {[string, string][]} */ (links ? [[String(WEB), 'From the web']] : [])];
      const dialog = host.openDialog({ title: 'Sort and filter', content: [
        choiceField({ label: 'Order', options: SORTS, value: choice.sort, onChange: sort => set({ sort }) }),
        choiceField({ label: 'Show', options: KINDS, value: choice.kind, onChange: kind => set({ kind }) }),
        places.length > 2 && !byFolder() && choiceField({ label: 'Folder', options: places, value: choice.folder, onChange: folder => set({ folder }) }),
        tagButtons(),
        choiceField({ label: 'Stars', options: STARS, value: choice.stars, onChange: stars => set({ stars }) }),
        dates(),
        choiceField({ label: 'Shape', options: SHAPES, value: choice.shape, onChange: shape => set({ shape }) }),
        choiceField({ label: 'Longer side in pixels', options: EDGES, value: choice.edge, onChange: edge => set({ edge }) }),
        h('div', { class: 'stack stack-tight fill' }, h('h3', {}, 'Your files'),
          h('div', { class: 'row' }, tools().map(({ label, icon, run }) => button({ label, icon, onClick: () => { dialog.close(); run(); } }))),
          h('p', { class: 'soft small' }, 'Previews are made when you first see a picture. Preparing all of them takes a while and makes scrolling faster afterwards.')),
      ] });
      /** @type {HTMLElement | null} */ (dialog.body.querySelector('[aria-pressed="true"]'))?.focus();
    },
  };
}
