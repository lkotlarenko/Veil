/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All cards: search, look at them, and change many at once.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { createContent, createPlayer } from './content.js';
import { askText, attempt, choose, chooseDeck, FLAGS, flagSign, focusLost } from './parts.js';

/**
 * @typedef {{ id: number, note: number, title: string, deck: string, tags: string[], flag: number, state: string, when: string, now: boolean, number: number, lapses: number }} Item
 */

/** @type {[string, string][]} */
const STATES = [['', t('All cards')], ['new', t('New')], ['learning', t('In learning')], ['review', t('In review')], ['due', t('Due now')], ['suspended', t('Paused')], ['buried', t('Waiting until tomorrow')], ['flagged', t('With a flag')], ['leech', t('Difficult')]];
/** @type {[string, string][]} */
const ORDERS = [['newest', t('Newest first')], ['oldest', t('Oldest first')], ['due', t('Next due first')], ['text', t('By text')], ['hard', t('Most difficult first')]];
const PAUSE = 200;

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createBrowser(host) {
  const { h, fill, icon, button } = host;
  const player = createPlayer();
  const content = createContent(host, player);
  const query = { deck: 0, state: '', tag: '', search: '', order: 'newest' };
  let deckName = '';
  /** @type {Item[]} */
  let items = [];
  let total = 0;
  let selecting = false;
  let everything = false;
  /** @type {Set<number>} */
  const chosen = new Set();
  let turn = 0;

  const search = h('input', { class: 'input', type: 'search', placeholder: t('Search in all cards'), 'aria-label': t('Search in all cards'), autocomplete: 'off', maxLength: 300, data: { search: '', first: '' } });
  let timer = 0;
  search.addEventListener('input', () => { clearTimeout(timer); timer = window.setTimeout(() => { query.search = search.value; void find().catch(() => {}); }, PAUSE); });
  /** @param {string} sign @param {() => Promise<void>} run */
  const filter = (sign, run) => {
    const text = h('span', { class: 'cd-name' });
    const element = h('button', { type: 'button', class: 'pill', on: { click: () => { void attempt(host, run); } } }, icon(sign), text);
    return { element, set: (/** @type {string} */ label, /** @type {boolean} */ on) => { fill(text, label); element.classList.toggle('on', on); } };
  };
  const byDeck = filter('layers', async () => { const found = await chooseDeck(host, t('Deck'), { all: t('All decks'), current: query.deck }); if (found) { query.deck = found.id; deckName = found.name; await find(); } });
  const byState = filter('funnel', async () => { const found = await choose(host, t('Show'), STATES.map(([value, label]) => ({ value, label })), query.state); if (found !== undefined) { query.state = found; await find(); } });
  const byTag = filter('tag', async () => {
    const { tags } = await host.api('kinds');
    const found = await choose(host, t('Tag'), [{ value: '', label: t('All tags') }, ...tags.map((/** @type {string} */ tag) => ({ value: tag, label: tag }))], query.tag);
    if (found !== undefined) { query.tag = found; await find(); }
  });
  const byOrder = filter('arrow-up-down', async () => { const found = await choose(host, t('Order'), ORDERS.map(([value, label]) => ({ value, label })), query.order); if (found) { query.order = found; await find(); } });
  const count = h('p', { class: 'grow', role: 'status' });
  const select = button({ label: t('Select'), icon: 'list-checks', onClick: () => setSelecting(!selecting) });
  const list = h('ul', { class: 'cd-list' });
  const moreButton = button({ label: t('Show more'), onClick: () => { void attempt(host, more); } });
  const all = button({ label: t('All'), onClick: () => { everything = !everything && chosen.size < total; chosen.clear(); if (everything) items.forEach(item => chosen.add(item.id)); mark(); } });
  /** @param {string} label @param {string} sign @param {() => void} run @param {string} [kind] */
  const act = (label, sign, run, kind = '') => button({ label, icon: sign, kind, onClick: run });
  const bar = h('div', { class: 'cd-actions', role: 'group', 'aria-label': t('Change the chosen cards') }, all,
    act(t('Move'), 'layers', () => { void moveThem(); }), act(t('Tags'), 'tag', () => { void tagThem(); }), act(t('Flag'), 'flag', () => { void flagThem(); }),
    act(t('Pause'), 'pause', () => { void run('suspend'); }), act(t('Resume'), 'play', () => { void run('resume'); }), act(t('Not today'), 'moon', () => { void run('bury'); }),
    act(t('Start over'), 'rotate-ccw', () => { void reset(); }), act(t('Delete'), 'trash', () => { void remove(); }, 'danger'));
  const element = h('div', { class: 'stack fill' }, h('label', { class: 'search' }, icon('search'), search), h('div', { class: 'row' }, byDeck.element, byState.element, byTag.element, byOrder.element),
    h('div', { class: 'row row-apart' }, count, select), list, h('div', { class: 'cd-more' }, moreButton), bar);

  const size = () => (everything ? total : chosen.size);
  const mark = () => {
    for (const row of /** @type {Iterable<HTMLElement>} */ (list.querySelectorAll('[data-card]'))) {
      if (selecting) row.setAttribute('aria-pressed', String(chosen.has(Number(row.dataset.card)))); else row.removeAttribute('aria-pressed');
    }
    bar.hidden = !selecting;
    select.setAttribute('aria-pressed', String(selecting));
    for (const item of /** @type {Iterable<HTMLButtonElement>} */ (bar.children)) if (item !== all) item.disabled = !size();
    all.setAttribute('aria-pressed', String(everything));
    fill(count, selecting ? t`${size().toLocaleString(LOCALE)} of ${many(total, '{n} card', '{n} cards')} chosen` : many(total, '{n} card', '{n} cards'));
  };
  /** @param {boolean} on */
  const setSelecting = on => { selecting = on; chosen.clear(); everything = false; mark(); };

  /** @param {Item} item */
  const row = item => h('li', {}, h('button', { type: 'button', class: 'cd-item', data: { card: String(item.id) }, on: { click: () => {
    if (!selecting) { void look(item); return; }
    if (everything) { everything = false; }
    if (!chosen.delete(item.id)) chosen.add(item.id);
    mark();
  } } }, icon('circle-check', 'tick'), h('span', { class: 'grow stack stack-none fill' }, h('span', { class: 'cd-title' }, item.title || t('Only pictures or sound'), item.number > 0 && h('span', { class: 'soft small' }, ` · ${item.number}`)),
    h('span', { class: 'soft small cut' }, [item.deck.replaceAll('::', ' › '), ...item.tags].join(' · '))), flagSign(host, item.flag), h('span', { class: `small cd-when ${item.now ? 'cd-due' : 'soft'}` }, item.when)));

  const address = (/** @type {number} */ start) => `find?${new URLSearchParams({ ...query, deck: String(query.deck), start: String(start) })}`;
  const find = async (/** @type {boolean} */ keep = false) => {
    const mine = turn += 1;
    byDeck.set(query.deck ? deckName.replaceAll('::', ' › ') : t('All decks'), !!query.deck);
    byState.set(STATES.find(([value]) => value === query.state)?.[1] || '', !!query.state);
    byTag.set(query.tag || t('All tags'), !!query.tag);
    byOrder.set(ORDERS.find(([value]) => value === query.order)?.[1] || '', false);
    const reply = await host.api(address(0));
    if (mine !== turn) return;
    const active = document.activeElement instanceof HTMLElement && list.contains(document.activeElement) ? document.activeElement.dataset.card : '';
    ({ items, total } = reply);
    if (!keep) { chosen.clear(); everything = false; }
    fill(list, items.map(row));
    moreButton.parentElement?.toggleAttribute('hidden', items.length >= total);
    mark();
    if (active) /** @type {HTMLElement | null} */ (list.querySelector(`[data-card="${active}"]`) || list.querySelector('button'))?.focus({ preventScroll: true });
  };
  const more = async () => {
    const mine = turn;
    const reply = await host.api(address(items.length));
    if (mine !== turn) return;
    const known = new Set(items.map(item => item.id));
    const added = reply.items.filter((/** @type {Item} */ item) => !known.has(item.id));
    items.push(...added);
    if (everything) added.forEach((/** @type {Item} */ item) => chosen.add(item.id));
    const rows = added.map(row);
    list.append(...rows);
    moreButton.parentElement?.toggleAttribute('hidden', !added.length || items.length >= total);
    mark();
    rows[0]?.querySelector('button')?.focus();
  };

  // --- Changing ---

  /** @param {string} action @param {Record<string, unknown>} [data] @param {number[]} [ids] */
  const run = async (action, data = {}, ids) => {
    const which = ids ? { ids } : everything ? { all: true, query } : { ids: [...chosen] };
    await attempt(host, async () => {
      const done = await host.api('chosen', { action, ...which, ...data });
      host.toast(action === 'delete' ? t`${many(done.count, '{n} note', '{n} notes')} deleted.` : t`${many(done.count, '{n} card', '{n} cards')} changed.`);
      if (!ids) setSelecting(false);
      await find();
    });
    if (focusLost()) (selecting ? all : select).focus();
  };
  /** @param {number[]} [ids] */
  const moveThem = async ids => { const deck = await chooseDeck(host, t('Move to')).catch(() => undefined); if (deck) await run('move', { deck: deck.id }, ids); };
  /** @param {number[]} [ids] @param {number} [flag] */
  const flagThem = async (ids, flag) => { const found = await choose(host, t('Flag'), FLAGS.map((label, index) => ({ value: index, label, sign: flagSign(host, index) || icon('x') })), flag); if (found !== undefined) await run('flag', { flag: found }, ids); };
  const tagThem = async () => {
    const what = await choose(host, t('Tags'), [{ value: 'tag', label: t('Add tags'), icon: 'plus' }, { value: 'untag', label: t('Remove tags'), icon: 'x' }]);
    if (!what) return;
    let tags = '';
    if (await askText(host, what === 'tag' ? t('Add tags') : t('Remove tags'), t('Tags, with spaces between them'), '', what === 'tag' ? t('Add') : t('Remove'), async text => { tags = text; }) && tags.trim()) await run(what, { tags });
  };
  /** @param {number[]} [ids] */
  const reset = async ids => { if (await host.ask({ title: t('Start over?'), text: t`Veil forgets what you learned about ${ids ? t('this card') : many(size(), '{n} card', '{n} cards')}. Then ${ids || size() === 1 ? t('it is') : t('they are')} new again.`, confirm: t('Start over') })) await run('reset', {}, ids); };
  /** @param {number[]} [ids] */
  const remove = async ids => { if (await host.ask({ title: t('Delete?'), text: t`${ids ? t('This card') : many(size(), '{n} card', '{n} cards')} and all other cards made from the same text are deleted. This cannot be undone.`, confirm: t('Delete') })) await run('delete', {}, ids); };

  /** Show one card with both sides. @param {Item} item */
  const look = async item => {
    let sides;
    try { sides = await host.api(`card/${item.id}`); } catch (error) { host.toast(host.explain(error), { problem: true }); return; }
    /** @type {(() => unknown) | null} */
    let next = null;
    /** @param {string} label @param {string} sign @param {() => unknown} run @param {string} [kind] */
    const step = (label, sign, run, kind = '') => button({ label, icon: sign, kind, onClick: () => { next = run; dialog.close(); } });
    const ids = [item.id];
    const paused = item.state === 'suspended' || item.state === 'buried';
    const dialog = host.openDialog({ title: item.title.slice(0, 60) || t('Card'), className: 'large', content: [
      h('div', { class: 'cd-sides' }, h('section', { class: 'cd-side', 'aria-label': t('Front') }, content.draw(sides.front, h('span', { class: 'soft small' }, t('Here you type the answer.'))).element), h('section', { class: 'cd-side', 'aria-label': t('Back side') }, content.draw(sides.back).element)),
      h('p', { class: 'soft small' }, [item.when, item.deck.replaceAll('::', ' › '), item.lapses > 0 && t`Forgotten ${many(item.lapses, '{n} time', '{n} times')}`, ...item.tags].filter(Boolean).join(' · ')),
      h('div', { class: 'row' }, Object.assign(step(t('Edit'), 'pencil', () => host.go(`edit/${item.note}`), 'primary'), { autofocus: true }), step(t('Move'), 'layers', () => moveThem(ids)), step(t('Flag'), 'flag', () => flagThem(ids, item.flag)),
        paused ? step(t('Resume'), 'play', () => run('resume', {}, ids)) : step(t('Pause'), 'pause', () => run('suspend', {}, ids)), step(t('Start over'), 'rotate-ccw', () => reset(ids)), step(t('Delete'), 'trash', () => remove(ids), 'danger'))] });
    dialog.body.classList.add('fill');
    await dialog.closed;
    player.stop();
    await /** @type {any} */ (next)?.();
  };

  host.onAction(element, ({ action, repeated }) => {
    const item = document.activeElement instanceof HTMLElement ? document.activeElement.dataset.card : '';
    if (action === 'extra' && !repeated) {
      if (!selecting) setSelecting(true); else if (!item) setSelecting(false);
      if (item) /** @type {HTMLElement} */ (document.activeElement).click();
      return true;
    }
    if (action === 'back' && selecting) { setSelecting(false); if (focusLost()) select.focus(); return true; }
    return false;
  });
  host.showPrompts(element, [[['south'], t('Open')], [['west'], t('Choose several')], [['north'], t('Search')], [['l2', 'r2'], t('Scroll')], [['east'], t('Back')]]);

  return {
    element,
    show: async id => {
      if (id && id !== query.deck) {
        query.deck = id;
        deckName = (await host.api('overview')).decks.find((/** @type {any} */ deck) => deck.id === id)?.name || '';
        if (!deckName) query.deck = 0;
      }
      await find(true);
    },
    changed: () => { if (!document.querySelector('dialog[open]')) find(true).catch(() => { query.deck = 0; }); },
  };
}
