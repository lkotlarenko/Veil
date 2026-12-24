/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All decks with what is due, and what can be done with a deck.

import { askText, attempt, choose, duration, focusLost, newDeck, some } from './parts.js';
import { deckOptions } from './options.js';
import { exportCards, importCards } from './transfer.js';

/** @typedef {import('./parts.js').Deck} Deck */

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View & { importFiles: (files?: import('../../../web/static/components/send-to.js').InputFile[]) => void }} */
export function createDecks(host) {
  const { h, fill, icon, button } = host;
  /** Decks whose inner decks are hidden. @type {Set<number>} */
  const closed = new Set();
  /** @type {{ decks: Deck[], today: { answers: number, seconds: number } } | null} */
  let state = null;
  const list = h('ul', { class: 'cd-decks' });
  const today = h('p', { class: 'soft', role: 'status' });
  /** @param {import('../../../web/static/components/send-to.js').InputFile[]} [files] */
  const importFiles = files => { void importCards(host, files).then(load); };
  const actions = h('div', { class: 'row' },
    button({ label: 'Add card', icon: 'plus', kind: 'primary', onClick: () => host.go('add') }),
    button({ label: 'New deck', icon: 'layers', onClick: () => { void newDeck(host).then(load); } }),
    button({ label: 'Import', icon: 'upload', onClick: () => importFiles() }),
    button({ label: 'Export', icon: 'download', onClick: () => { void exportCards(host); } }));
  const nothing = host.emptyState({ icon: 'layers', title: 'Learn with cards', text: 'Write a question and its answer. Veil shows each card again right before you would forget it. Packages from Anki work, too.', action: { label: 'Create a deck', icon: 'plus', run: () => { void newDeck(host).then(load); } } });
  nothing.append(button({ label: 'Import cards', icon: 'upload', onClick: () => importFiles() }));
  const element = h('div', { class: 'stack fill' }, actions, nothing, list, today);

  /** @param {Deck} deck */
  const menu = async deck => {
    const chosen = await choose(host, deck.name.replaceAll('::', ' › '), [
      { value: 'add', label: 'Add a card', icon: 'plus' }, { value: 'browse', label: 'Show its cards', icon: 'search' }, { value: 'stats', label: 'Statistics', icon: 'chart-column' },
      { value: 'options', label: 'Learning options', icon: 'sliders-horizontal' }, { value: 'rename', label: 'Rename or move', icon: 'pencil' }, { value: 'export', label: 'Export', icon: 'download' },
      { value: 'delete', label: 'Delete', icon: 'trash', danger: true },
    ]);
    if (chosen === 'add' || chosen === 'browse' || chosen === 'stats') host.go(`${chosen}/${deck.id}`);
    else if (chosen === 'options') await deckOptions(host, deck);
    else if (chosen === 'rename') await askText(host, 'Rename or move', 'Name. Two colons put a deck into another one, such as Language::Words.', deck.name, 'Save', name => host.api('rename', { id: deck.id, name }));
    else if (chosen === 'export') await exportCards(host, deck);
    else if (chosen === 'delete' && await host.ask({ title: `Delete “${deck.short}”?`, text: `All cards in it${deck.inside ? ' and in the decks inside of it' : ''} are deleted, with everything you learned about them. This cannot be undone.`, confirm: 'Delete' })) {
      await attempt(host, async () => { host.toast(`Deleted, with ${some((await host.api('delete', { id: deck.id })).cards, 'card')}.`); });
    }
    await load();
    const row = /** @type {HTMLElement | null} */ (list.querySelector(`[data-menu="${deck.id}"]`));
    if (focusLost()) (row || /** @type {HTMLElement} */ (actions.firstElementChild)).focus();
  };

  /** @param {Deck} deck */
  const row = deck => {
    const counts = /** @type {[string, number, string][]} */ ([['new', deck.new, 'new'], ['learning', deck.learning, 'in learning'], ['review', deck.review, 'to review']]);
    const due = counts.filter(([, count]) => count).map(([, count, text]) => `${count} ${text}`).join(', ');
    const item = h('li', { class: 'cd-deck' },
      deck.inside ? button({ label: `${closed.has(deck.id) ? 'Show' : 'Hide'} the decks in ${deck.short}`, icon: closed.has(deck.id) ? 'chevron-right' : 'chevron-down', iconOnly: true, kind: 'quiet', onClick: () => {
        if (!closed.delete(deck.id)) closed.add(deck.id);
        draw();
        /** @type {HTMLElement | null} */ (list.querySelector(`[data-fold="${deck.id}"]`))?.focus();
      } }) : h('span', { class: 'cd-fold' }),
      h('button', { type: 'button', class: 'cd-open', data: { deck: String(deck.id) }, 'aria-label': `Learn ${deck.name.replaceAll('::', ', ')}. ${due || 'Nothing is due'}`, on: { click: () => host.go(`study/${deck.id}`) } },
        h('span', { class: 'cd-name grow' }, deck.short), h('span', { class: 'cd-counts', 'aria-hidden': 'true' }, due ? counts.map(([kind, count, text]) => h('span', { class: `cd-count ${count ? kind : 'none'}`, title: text }, count.toLocaleString(), h('span', { class: 'cd-word small' }, ` ${text}`))) : icon('check'))),
      button({ label: `More for ${deck.short}`, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void menu(deck); } }));
    item.style.setProperty('--depth', String(Math.min(deck.depth, 5)));
    if (deck.inside) /** @type {HTMLElement} */ (item.firstElementChild).dataset.fold = String(deck.id);
    /** @type {HTMLElement} */ (item.lastElementChild).dataset.menu = String(deck.id);
    return item;
  };
  const draw = () => {
    if (!state) return;
    const { decks } = state;
    const active = document.activeElement instanceof HTMLElement && list.contains(document.activeElement) ? { ...document.activeElement.dataset } : null;
    actions.hidden = list.hidden = !decks.length;
    nothing.hidden = !!decks.length;
    let hiddenBelow = Infinity;
    fill(list, decks.length > 0 && h('li', { class: 'cd-head small soft', 'aria-hidden': 'true' }, h('span', {}, 'New'), h('span', {}, 'Learning'), h('span', {}, 'Review')), decks.filter(deck => {
      if (deck.depth > hiddenBelow) return false;
      hiddenBelow = closed.has(deck.id) ? deck.depth : Infinity;
      return true;
    }).map(row));
    const first = list.querySelector('.cd-open');
    if (first instanceof HTMLElement) first.dataset.first = '';
    fill(today, state.today.answers > 0 && `Today: ${some(state.today.answers, 'answer')} in ${duration(state.today.seconds)}.`);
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
    const lost = nothing.contains(document.activeElement); // This button goes away with the first deck.
    draw();
    if (lost && nothing.hidden) /** @type {HTMLElement | null} */ (list.querySelector('.cd-open'))?.focus();
  };
  return { element, show: load, changed: () => { load().catch(() => {}); }, importFiles };
}
