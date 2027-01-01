/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The list of downloads, in packages. It shows all of them or those of one filter, and many can be changed at once.

import { many, number, t } from '../../kit/i18n.js';
import { PLACES, createCards } from './card.js';
import { arrange, percent, say } from './parts.js';

/**
 * @typedef {import('./parts.js').Item} Item
 * @typedef {import('./parts.js').Package} Package
 * @typedef {import('./parts.js').State} State
 * @typedef {'all' | 'loading' | 'waiting' | 'done' | 'failed'} Filter
 * @typedef {{ element: HTMLElement, draw: (group: Package, shown: Item[]) => void }} Group
 */

const OPEN_UP_TO = 20; // Larger packages start closed.
const STEP = 100; // So many files of a package are drawn at first.
const MOST_AT_ONCE = 100; // As many files as another tool takes.

/** Whether a download belongs to a filter. @param {Filter} filter @param {Item} item @param {State['now']} now */
export function belongs(filter, item, now) {
  if (filter === 'loading') return item.state === 'waiting' && !!now[item.id];
  if (filter === 'waiting') return item.state === 'paused' || (item.state === 'waiting' && !now[item.id]);
  return filter === 'all' || item.state === filter;
}

/** @param {import('./parts.js').Host} host @param {{ add: () => void, reload: () => Promise<void> }} page */
export function createQueue(host, { add, reload }) {
  const { h, button, icon, sizeText, choose, askText, ask, attempt } = host;
  /** @type {Map<number, import('./card.js').Card>} */
  const cards = new Map();
  /** @type {Map<number, Group>} */
  const groups = new Map();
  /** @type {State | null} */
  let state = null;
  /** @type {Filter} */
  let filter = 'all';
  /** @type {Set<number> | null} */
  let selected = null;
  let keeps = false;
  void host.keepers('').then(found => { keeps = found.some(({ kinds }) => !kinds); if (state) draw(state); }).catch(() => {});

  const items = () => (state?.packages || []).flatMap(group => group.items);
  /** Change something. The answer may be older than what the list shows already, so the newest state is asked for. @param {string} path @param {Record<string, unknown>} data */
  const send = async (path, data) => { await host.api(path, data); await reload(); };
  /** @param {string} path @param {Record<string, unknown>} data */
  const change = (path, data) => attempt(() => send(path, data));

  /** @param {Item[]} gone */
  async function remove(gone) {
    if (!gone.length) return;
    const lost = gone.filter(item => item.here || item.state !== 'done');
    if (lost.length && !await ask({ title: gone.length === 1 ? t`Remove “${gone[0].name}”?` : t`Remove ${gone.length} downloads?`, text: lost.some(item => item.here) ? t('Files that are kept in Fetch are deleted. Files in your folders stay.') : t('What was loaded so far is deleted. Finished files in your folders stay.'), confirm: t('Remove') })) return;
    const inside = element.contains(document.activeElement);
    await change('remove', { ids: gone.map(item => item.id) });
    if (inside || !document.activeElement || document.activeElement === document.body) host.focusElement(/** @type {HTMLElement} */ (host.root.querySelector('[data-first]')));
  }
  const used = createCards(host, {
    change, send, reload, remove, items, single: item => state?.packages.find(group => group.items.length === 1 && group.items[0].id === item.id), keeps: () => keeps, selected: () => selected,
    select: (id, on) => { if (on) selected?.add(id); else selected?.delete(id); drawSelection(); },
  });

  const redraw = () => { if (state) draw(state); };

  // --- One package ---

  /** @param {Package} first @returns {Group} */
  function createGroup(first) {
    let group = first;
    /** @type {Item[]} */
    let shown = [];
    let most = STEP;
    const box = h('input', { type: 'checkbox', on: { change: () => { for (const item of shown) if (box.checked) selected?.add(item.id); else selected?.delete(item.id); redraw(); } } });
    const name = h('h3', { class: 'any-name' });
    const note = h('span', { class: 'soft small' });
    const sign = h('span', { class: 'fetch-type', data: { kind: 'package' } }, icon('package'));
    const inside = h('span');
    const bar = h('span', { class: 'fetch-bar thin', 'aria-hidden': 'true' }, h('span', {}, inside));
    const list = h('ul', { class: 'list fetch-items' });
    const further = button({ label: t('Show more'), onClick: () => { most += STEP; draw(group, shown); /** @type {HTMLElement | null} */ (list.children[most - STEP]?.querySelector('button:not([hidden])'))?.focus(); } });
    const more = button({ label: t('More'), about: t`group ${first.name}`, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: async () => {
      const of = (/** @type {Item['state'][]} */ ...states) => group.items.filter(item => states.includes(item.state)).map(item => item.id);
      const finished = group.items.filter(item => used.usable(item)).slice(0, MOST_AT_ONCE);
      const seen = group.items.find(item => item.seen);
      const next = await choose(group.name, [
        ...(of('waiting').length ? [{ value: 'pause', label: t('Pause'), icon: 'pause' }] : []), ...(of('paused').length ? [{ value: 'resume', label: t('Continue'), icon: 'play' }] : []),
        ...(of('failed').length ? [{ value: 'retry', label: t('Try failed ones again'), icon: 'rotate-cw' }] : []),
        ...(seen?.seen ? [{ value: 'seen', label: t`Open in ${seen.seen.name}`, icon: 'external-link' }] : []),
        ...(finished.length > 1 ? [{ value: 'use', label: t('Use the finished files in another tool'), icon: 'wrench' }] : []),
        ...(groups.size > 1 ? PLACES.map(([value, label, arrow]) => ({ value: `move ${value}`, label, icon: arrow })) : []),
        { value: 'name', label: t('Rename'), icon: 'pencil' }, { value: 'remove', label: t('Remove'), icon: 'trash', danger: true },
      ]);
      if (next === 'pause') await change(next, { ids: of('waiting') });
      else if (next === 'resume') await change(next, { ids: of('paused') });
      else if (next === 'retry') await change(next, { ids: of('failed') });
      else if (next === 'seen' && seen) await used.openSeen(seen);
      else if (next === 'use') await used.use(finished);
      else if (next?.startsWith('move ')) await change('move', { package: group.id, where: next.slice(5) });
      else if (next === 'name') await askText({ title: t('Rename'), label: t('Name of this group'), value: group.name, confirm: t('Rename'), maxLength: 100 }, text => send('rename', { package: group.id, name: text }));
      else if (next === 'remove') await remove(group.items);
    } });
    const details = h('details', { class: 'grow', open: first.items.length <= OPEN_UP_TO, on: { toggle: () => { draw(group, shown); } } }, h('summary', {}, sign, h('span', { class: 'grow stack stack-none' }, name, note, bar)), h('div', { class: 'fetch-inside' }, list, further));
    const element = h('section', { class: 'card fetch-group' }, box, details, more);
    /** @type {Group['draw']} */
    const draw = (next, some) => {
      group = next;
      shown = some;
      const single = group.items.length === 1; // Then the file says everything.
      element.classList.toggle('single', single);
      if (single) details.open = true;
      say(name, group.name);
      more.setAttribute('aria-label', t`More: group ${group.name}`);
      box.setAttribute('aria-label', t`All files of “${group.name}”`);
      const now = state?.now || {};
      const done = group.items.filter(item => item.state === 'done').length, failed = group.items.filter(item => item.state === 'failed').length;
      const sizes = group.items.map(item => [now[item.id]?.loaded ?? item.loaded, Math.max(now[item.id]?.size ?? item.size, 0)]);
      const size = sizes.reduce((sum, [, one]) => sum + one, 0), loaded = sizes.reduce((sum, [one, all]) => sum + Math.min(one, all), 0);
      const known = group.items.every(item => (now[item.id]?.size ?? item.size) >= 0);
      say(note, [t`${done} of ${many(group.items.length, '{n} file', '{n} files')} finished`, size && (known ? sizeText(size) : t`at least ${sizeText(size)}`), done < group.items.length && known && size && loaded && percent(loaded / size), failed && t`${failed} with a problem`, group.place || t('In Fetch')].filter(Boolean).join(' · '));
      bar.hidden = done === group.items.length || group.items.length < 2;
      inside.style.scale = `${size ? loaded / size : 0} 1`;
      box.hidden = !selected;
      const picked = shown.filter(item => selected?.has(item.id)).length;
      box.checked = !!picked && picked === shown.length;
      box.indeterminate = !!picked && picked < shown.length;
      if (!details.open) return;
      arrange(list, shown.slice(0, most).map(item => {
        let card = cards.get(item.id);
        if (!card) { card = used.create(item); cards.set(item.id, card); }
        card.draw(item, now[item.id]);
        return card.element;
      }));
      further.hidden = shown.length <= most;
    };
    return { element, draw };
  }

  // --- Many at once ---

  const chosen = () => items().filter(item => selected?.has(item.id));
  /** @param {string} path @param {(item: Item) => boolean} fits @param {Record<string, unknown>} [more] */
  const all = (path, fits, more = {}) => async () => { const ids = chosen().filter(fits).map(item => item.id); if (ids.length) await change(path, { ids, ...more }); };
  const text = h('p', { class: 'grow', role: 'status' });
  /** @type {[HTMLButtonElement, (item: Item) => boolean][]} */
  const works = [
    [button({ label: t('Pause'), icon: 'pause', onClick: all('pause', item => item.state === 'waiting') }), item => item.state === 'waiting'],
    [button({ label: t('Resume'), icon: 'play', onClick: all('resume', item => item.state === 'paused') }), item => item.state === 'paused'],
    [button({ label: t('Retry failed'), icon: 'rotate-cw', onClick: all('retry', item => item.state === 'failed') }), item => item.state === 'failed'],
    [button({ label: t('Move to top'), icon: 'arrow-up', onClick: all('move', item => item.state !== 'done') }), item => item.state !== 'done'],
    [button({ label: t('Remove'), icon: 'trash', kind: 'danger', onClick: () => { void remove(chosen()); } }), () => true],
  ];
  const everything = button({ label: t('Choose all'), onClick: () => { const shown = visible(); const on = shown.some(item => !selected?.has(item.id)); for (const item of shown) if (on) selected?.add(item.id); else selected?.delete(item.id); if (state) draw(state); } });
  const selection = h('div', { class: 'addon-selection', role: 'group', 'aria-label': t('Selected downloads'), hidden: true }, button({ label: t('Stop selecting'), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => setSelecting(false) }), text, everything, works.map(([work]) => work));
  const select = button({ label: t('Select'), icon: 'circle-check', pressed: false, onClick: () => setSelecting(!selected) });
  /** @param {boolean} on */
  const setSelecting = on => {
    const inside = selection.contains(document.activeElement);
    selected = on ? new Set() : null;
    select.setAttribute('aria-pressed', String(on));
    if (state) draw(state);
    if (inside) host.focusElement(select);
  };
  const drawSelection = () => {
    selection.hidden = !selected;
    if (!selected) return;
    const some = chosen();
    say(text, some.length ? t`${number(some.length)} selected` : t('Choose the downloads that you want to change.'));
    for (const [work, fits] of works) work.disabled = !some.some(fits);
    say(everything, visible().every(item => selected?.has(item.id)) && some.length ? t('Choose none') : t('Choose all'));
  };
  const visible = () => items().filter(item => belongs(filter, item, state?.now || {}));

  // --- All together ---

  const tidy = button({ label: t('Remove finished'), icon: 'trash', onClick: () => { void remove(items().filter(item => item.state === 'done')); } });
  const retry = button({ label: t('Retry failed'), icon: 'rotate-cw', onClick: () => { void change('retry', {}); } });
  const tools = h('div', { class: 'row' }, select, retry, tidy);
  const list = h('div', { class: 'stack fill' });
  const empty = host.emptyState({ icon: 'folder-down', title: t('Ready for your links'), text: t('Paste links or a whole text with links here, or drop a text file anywhere on this page. Fetch loads many files at once, each over several connections, and goes on after a restart.'), action: { label: t('Add links'), icon: 'plus', run: add } });
  const none = h('p', { class: 'soft', role: 'status' });
  const element = h('section', { class: 'stack fill', 'aria-label': t('Downloads') }, h('h2', { class: 'hidden-label' }, t('Downloads')), tools, selection, list, none, empty);

  /** @param {State} next */
  const draw = next => {
    state = next;
    const every = items(), known = new Set(every.map(item => item.id));
    for (const id of cards.keys()) if (!known.has(id)) cards.delete(id);
    for (const id of selected || []) if (!known.has(id)) selected?.delete(id);
    for (const id of groups.keys()) if (!next.packages.some(group => group.id === id)) groups.delete(id);
    const hadFocus = element.contains(document.activeElement);
    if (selected && !every.length) { selected = null; select.setAttribute('aria-pressed', 'false'); }
    /** @type {HTMLElement[]} */
    const elements = [];
    for (const group of next.packages) {
      const shown = group.items.filter(item => belongs(filter, item, next.now));
      if (!shown.length) continue;
      let drawn = groups.get(group.id);
      if (!drawn) { drawn = createGroup(group); groups.set(group.id, drawn); }
      drawn.draw(group, shown);
      elements.push(drawn.element);
    }
    arrange(list, elements);
    empty.hidden = every.length > 0;
    say(none, every.length && !elements.length ? { all: '', loading: t('Nothing is loading now.'), waiting: t('Nothing waits.'), done: t('Nothing is finished yet.'), failed: t('Nothing went wrong.') }[filter] : '');
    tools.hidden = !every.length;
    retry.hidden = !every.some(item => item.state === 'failed');
    tidy.hidden = !every.some(item => item.state === 'done');
    drawSelection();
    if (hadFocus && !element.contains(document.activeElement)) host.focusElement(/** @type {HTMLElement} */ (host.root.querySelector('[data-first]')));
  };
  return { element, draw, show: (/** @type {Filter} */ next) => { filter = next; if (state) draw(state); } };
}
