/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All decks with what is due, and what can be done with a deck.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { askText, attempt, choose, duration, focusLost, newDeck } from './parts.js';
import { findDecks } from './find.js';
import { deckOptions } from './options.js';
import { exportCards, importCards } from './transfer.js';

/** @typedef {import('./parts.js').Deck} Deck */

const KEY = 'veil-cards-decks';
const MOST = 1000; // Decks that are drawn at once.
/** @type {[string, string, (deck: Deck) => boolean][]} */
const FILTERS = [
  ['', t('All'), () => true], ['due', t('Due now'), deck => deck.new + deck.learning + deck.review > 0], ['recent', t('Recently studied'), deck => deck.studied !== null],
  ['pinned', t('Pinned'), deck => deck.pinned], ['empty', t('Empty'), deck => !deck.cards],
];
/** @param {Deck} deck */
const due = deck => deck.learning + deck.review + deck.new;
/** @type {[string, string, (one: Deck, other: Deck) => number][]} */
const ORDERS = [
  ['', t('By name'), () => 0], ['due', t('Most due'), (one, other) => due(other) - due(one)], ['recent', t('Last studied'), (one, other) => (one.studied ?? Infinity) - (other.studied ?? Infinity) || 0],
  ['cards', t('Most cards'), (one, other) => other.cards - one.cards],
];
const plain = (/** @type {string} */ text) => text.normalize('NFD').replace(/\p{M}/gu, '').toLocaleLowerCase();

/** Whether a deck fits: each word is in its name or its tags. ``>100``, ``<20`` and ``50`` are about the number of its cards. @param {Deck} deck @param {string[]} words @param {string[]} tags */
export function fitsWords(deck, words, tags) {
  const text = plain(`${deck.name.replaceAll('::', ' ')} ${tags.join(' ')}`);
  return words.every(word => {
    const [, sign, digits] = /^([<>])?(\d+)$/.exec(word) || [];
    if (sign) return sign === '>' ? deck.cards > Number(digits) : deck.cards < Number(digits);
    return text.includes(word.replace(/^#/, '')) || (!!digits && deck.cards === Number(digits));
  });
}

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View & { importFiles: (files?: import('../../../web/static/components/send-to.js').InputFile[]) => void, importDropped: (files: File[]) => void }} */
export function createDecks(host) {
  const { h, fill, icon, button } = host;
  /** Decks whose inner decks are hidden. @type {Set<number>} */
  const closed = new Set();
  const choice = { filter: '', order: '' };
  let words = /** @type {string[]} */ ([]);
  /** The tags of each deck, once somebody searches. @type {Record<string, string[]> | null} */
  let tags = null;
  try {
    const saved = JSON.parse(host.memory.getItem(KEY) || '{}');
    if (ORDERS.some(([key]) => key === saved.order)) choice.order = saved.order;
    if (Array.isArray(saved.closed)) saved.closed.forEach((/** @type {unknown} */ id) => { if (typeof id === 'number') closed.add(id); });
  } catch { /* Then the usual choice stays. */ }
  const remember = () => { try { host.memory.setItem(KEY, JSON.stringify({ order: choice.order, closed: [...closed].slice(-500) })); } catch { /* A private window may refuse. */ } };
  /** @type {{ decks: Deck[], today: { answers: number, seconds: number } } | null} */
  let state = null;
  const list = h('ul', { class: 'cd-decks' });
  const today = h('p', { class: 'soft', role: 'status' });
  /** @param {import('../../../web/static/components/send-to.js').InputFile[]} [files] */
  const importFiles = files => { void importCards(host, { files }).then(load); };
  let closeFinder = () => {};
  /** @param {File[]} dropped */
  const importDropped = dropped => { closeFinder(); void importCards(host, { dropped }).then(load); };
  const find = async () => { if (await findDecks(host, () => importFiles(), close => { closeFinder = close; })) await load(); closeFinder = () => {}; };
  const actions = h('div', { class: 'row' },
    button({ label: t('Add card'), icon: 'plus', kind: 'primary', onClick: () => host.go('add') }),
    button({ label: t('New deck'), icon: 'layers', onClick: () => { void newDeck(host).then(load); } }),
    button({ label: t('Import'), icon: 'upload', onClick: () => importFiles() }),
    button({ label: t('Find decks'), icon: 'compass', onClick: () => { void find(); } }),
    button({ label: t('Export'), icon: 'download', onClick: () => { void exportCards(host); } }));
  const nothing = host.emptyState({ icon: 'layers', title: t('Learn with cards'), text: t('Write a question and its answer. Veil shows each card again right before you would forget it. Packages from Anki work, too.'), action: { label: t('Create a deck'), icon: 'plus', run: () => { void newDeck(host).then(load); } } });
  nothing.append(h('div', { class: 'row' }, button({ label: t('Import cards'), icon: 'upload', onClick: () => importFiles() }), button({ label: t('Find decks'), icon: 'compass', onClick: () => { void find(); } })));
  const search = host.searchField({ label: t('Search decks'), search: () => { words = plain(search.input.value).split(/\s+/).filter(Boolean); draw(); if (words.length && !tags) void loadTags(); }, down: () => /** @type {HTMLElement | null} */ (list.querySelector('.cd-open'))?.focus() });
  const pills = h('div', { class: 'choice', role: 'group', 'aria-label': t('Which decks') });
  const order = button({ label: t('Order'), icon: 'arrow-up-down', onClick: async () => {
    const chosen = await choose(host, t('Order'), ORDERS.map(([value, label]) => ({ value, label })), choice.order);
    if (chosen === undefined) return;
    choice.order = chosen;
    remember();
    draw();
  } });
  const tools = h('div', { class: 'stack stack-tight fill' }, h('div', { class: 'cd-look' }, search.element, order), pills);
  const none = h('p', { class: 'soft', role: 'status' });
  const element = h('div', { class: 'stack fill' }, actions, nothing, tools, none, list, today);
  actions.hidden = nothing.hidden = tools.hidden = true; // Until it is known what there is.
  const loadTags = async () => { try { tags = (await host.api('deck-tags')).tags; draw(); } catch { /* Then only the names are searched. */ } };

  /** @param {Deck} deck */
  const menu = async deck => {
    const chosen = await choose(host, deck.name.replaceAll('::', ' › '), [
      { value: 'add', label: t('Add a card'), icon: 'plus' }, deck.pinned ? { value: 'unpin', label: t('Unpin'), icon: 'pin-off' } : { value: 'pin', label: t('Pin'), icon: 'pin' }, { value: 'browse', label: t('Show its cards'), icon: 'search' }, { value: 'stats', label: t('Statistics'), icon: 'chart-column' },
      { value: 'options', label: t('Learning options'), icon: 'sliders-horizontal' }, { value: 'rename', label: t('Rename or move'), icon: 'pencil' }, { value: 'export', label: t('Export'), icon: 'download' },
      ...(host.canShare ? [{ value: 'share', label: t('Share with someone'), icon: 'share-2' }] : []),
      { value: 'delete', label: t('Delete'), icon: 'trash', danger: true },
    ]);
    if (chosen === 'add' || chosen === 'browse' || chosen === 'stats') host.go(`${chosen}/${deck.id}`);
    else if (chosen === 'pin' || chosen === 'unpin') await attempt(host, () => host.api('pin', { id: deck.id, pinned: chosen === 'pin' }));
    else if (chosen === 'options') await deckOptions(host, deck);
    else if (chosen === 'rename') await askText(host, t('Rename or move'), t('Name. Two colons put a deck into another one, such as Language::Words.'), deck.name, t('Save'), name => host.api('rename', { id: deck.id, name }));
    else if (chosen === 'export') await exportCards(host, deck);
    else if (chosen === 'share') await host.share('deck', deck.id, deck.short);
    else if (chosen === 'delete' && await host.ask({ title: t`Delete “${deck.short}”?`, text: deck.inside ? t('All cards in it and in the decks inside of it are deleted, with everything you learned about them. This cannot be undone.') : t('All cards in it are deleted, with everything you learned about them. This cannot be undone.'), confirm: t('Delete') })) {
      await attempt(host, async () => { host.toast(t`Deleted, with ${many((await host.api('delete', { id: deck.id })).cards, '{n} card', '{n} cards')}.`); });
    }
    await load();
    const row = /** @type {HTMLElement | null} */ (list.querySelector(`[data-menu="${deck.id}"]`));
    if (focusLost()) (row || /** @type {HTMLElement} */ (actions.firstElementChild)).focus();
  };

  /** @param {Deck} deck @param {boolean} flat whether it stands alone, and not below the deck around it */
  const row = (deck, flat) => {
    const counts = /** @type {[string, number, string][]} */ ([['new', deck.new, t('new')], ['learning', deck.learning, t('in learning')], ['review', deck.review, t('to review')]]);
    const due = counts.filter(([, count]) => count).map(([, count, text]) => `${count} ${text}`).join(', ');
    const item = h('li', { class: 'cd-deck' },
      flat ? null : deck.inside ? button({ label: t`${closed.has(deck.id) ? t('Show') : t('Hide')} the decks in ${deck.short}`, icon: closed.has(deck.id) ? 'chevron-right' : 'chevron-down', iconOnly: true, kind: 'quiet', onClick: () => {
        if (!closed.delete(deck.id)) closed.add(deck.id);
        remember();
        draw();
        /** @type {HTMLElement | null} */ (list.querySelector(`[data-fold="${deck.id}"]`))?.focus();
      } }) : h('span', { class: 'cd-fold' }),
      h('button', { type: 'button', class: 'cd-open', data: { deck: String(deck.id) }, 'aria-label': t`Learn ${deck.name.replaceAll('::', ', ')}. ${due || t('Nothing is due')}`, on: { click: () => host.go(`study/${deck.id}`) } },
        h('span', { class: 'cd-name grow' }, deck.pinned && icon('pin'), flat ? deck.name.replaceAll('::', ' › ') : deck.short, h('span', { class: 'cd-size soft small' }, many(deck.cards, '{n} card', '{n} cards'))), h('span', { class: 'cd-counts', 'aria-hidden': 'true' }, due ? counts.map(([kind, count, text]) => h('span', { class: `cd-count ${count ? kind : 'none'}`, title: text }, count.toLocaleString(LOCALE), h('span', { class: 'cd-word small' }, ` ${text}`))) : icon('check'))),
      button({ label: t`More for ${deck.short}`, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void menu(deck); } }));
    item.style.setProperty('--depth', String(flat ? 0 : Math.min(deck.depth, 5)));
    if (deck.inside && !flat) /** @type {HTMLElement} */ (item.firstElementChild).dataset.fold = String(deck.id);
    /** @type {HTMLElement} */ (item.lastElementChild).dataset.menu = String(deck.id);
    return item;
  };
  const draw = () => {
    if (!state) return;
    const { decks } = state;
    const active = document.activeElement instanceof HTMLElement && list.contains(document.activeElement) ? { ...document.activeElement.dataset } : null;
    actions.hidden = list.hidden = tools.hidden = !decks.length;
    nothing.hidden = !!decks.length;
    const flat = words.length > 0 || !!choice.filter || !!choice.order;
    const fits = FILTERS.find(([key]) => key === choice.filter)?.[2] || (() => true);
    const compare = ORDERS.find(([key]) => key === choice.order)?.[2] || (() => 0);
    // A deck also fits with a tag that only the decks in it have, but these are listed themselves.
    const shown = flat ? decks.filter(deck => fits(deck) && fitsWords(deck, words, tags?.[deck.id] || [])).sort(compare) : decks;
    fill(pills, FILTERS.map(([key, label, test]) => h('button', { type: 'button', 'aria-pressed': key === choice.filter, data: { filter: key }, on: { click: () => { choice.filter = key; draw(); /** @type {HTMLElement | null} */ (pills.querySelector(`[data-filter="${key}"]`))?.focus(); } } }, key ? `${label} (${decks.filter(test).length.toLocaleString(LOCALE)})` : label)));
    fill(order, icon('arrow-up-down'), ORDERS.find(([key]) => key === choice.order)?.[1]);
    fill(none, decks.length > 0 && !shown.length && (choice.filter === 'pinned' && !words.length ? t('No deck is pinned. The button with three dots next to a deck pins it.') : t('No deck fits.')));
    let hiddenBelow = Infinity;
    fill(list, shown.length > 0 && h('li', { class: 'cd-head small soft', 'aria-hidden': 'true' }, h('span', {}, t('New')), h('span', {}, t('Learning')), h('span', {}, t('Review'))), (flat ? shown.slice(0, MOST) : decks.filter(deck => {
      if (deck.depth > hiddenBelow) return false;
      hiddenBelow = closed.has(deck.id) ? deck.depth : Infinity;
      return true;
    }).slice(0, MOST)).map(deck => row(deck, flat)), shown.length > MOST && h('li', { class: 'soft small' }, t('There are more decks. Search to see them.')));
    const first = list.querySelector('.cd-open');
    if (first instanceof HTMLElement) first.dataset.first = '';
    fill(today, state.today.answers > 0 && t`Today: ${many(state.today.answers, '{n} answer', '{n} answers')} in ${duration(state.today.seconds)}.`);
    // Another device may have changed something while somebody is in the list.
    const [key, value] = Object.entries(active || {}).find(([name]) => name !== 'first') || [];
    if (key) /** @type {HTMLElement | null} */ (list.querySelector(`[data-${key}="${value}"]`))?.focus({ preventScroll: true });
  };
  let run = 0;
  const load = async () => {
    const mine = run += 1;
    const now = await host.api('overview');
    if (mine !== run) return;
    state = now;
    if (tags && words.length) void loadTags(); else tags = null;
    const lost = nothing.contains(document.activeElement); // This button goes away with the first deck.
    draw();
    if (lost && nothing.hidden) /** @type {HTMLElement | null} */ (list.querySelector('.cd-open'))?.focus();
  };
  return { element, show: load, changed: () => { load().catch(() => {}); }, importFiles, importDropped };
}
