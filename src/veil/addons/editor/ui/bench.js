/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What editing pictures, videos and sound has in common: the bar at the top with undo, redo, before and
// export, and the tools as a few tabs. Only one tool is shown at a time. On a phone, the tabs are at the bottom,
// where the thumb is, and the tool opens above them. Another tap on the same tab closes it, so that more is seen.

import { t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ undo: () => void, redo: () => void, canUndo: () => boolean, canRedo: () => boolean }} Steps
 */

/** The same as in the style: there is no room for the tools next to the picture. */
const DOCKED = matchMedia('not ((min-width: 60rem) or ((min-width: 36rem) and (max-height: 32rem)))');

/**
 * ``parts`` are the tools with the ids of ``sections``. ``above`` and ``below`` stay with all of them.
 * ``opened`` learns which tool is shown, ``compared`` whether the original is wanted.
 * @param {Host} host
 * @param {{ sections: [string, string, string][], first: string, parts: Record<string, { element: HTMLElement }>, steps: Steps,
 *   above?: HTMLElement[], below?: HTMLElement[], opened: (section: string) => void, compared: (on: boolean) => void }} options
 */
export function createBench(host, { sections, first, parts, steps, above = [], below = [], opened, compared }) {
  const { h, button } = host;
  let section = first;
  let before = false;
  /** Whether only the tabs are shown. */
  let shut = false;

  const undo = button({ label: t('Undo'), icon: 'undo-2', iconOnly: true, onClick: steps.undo });
  const redo = button({ label: t('Redo'), icon: 'redo-2', iconOnly: true, onClick: steps.redo });
  const compare = button({ label: t('Before'), icon: 'contrast', iconOnly: true, pressed: false, onClick: () => showBefore(!before) });
  const finish = button({ label: t('Export'), icon: 'download', iconOnly: true, kind: 'primary', onClick: () => { open('export'); host.focusElement(firstOf('export') || tabOf('export')); } });
  finish.classList.add('ed-finish');
  finish.append(h('span', {}, t('Export')));
  const bar = h('div', { class: 'ed-bar', role: 'group', 'aria-label': t('Edits') }, undo, redo, compare, finish);

  const tabs = sections.map(([id, name, symbol]) => h('button', { type: 'button', 'aria-pressed': 'false', data: { section: id }, on: { click: () => (DOCKED.matches && id === section && !shut ? close(true) : open(id)) } }, host.icon(symbol), h('span', {}, name)));
  const row = h('div', { class: 'choice ed-tabs', role: 'group', 'aria-label': t('Tools') }, tabs);
  const sheet = h('div', { class: 'ed-sheet' }, above, Object.values(parts).map(part => part.element), below);
  const panel = h('div', { class: 'ed-panel stack fill', data: { column: '' } }, row, sheet);

  /** @param {string} id */
  const tabOf = id => tabs[sections.findIndex(entry => entry[0] === id)];
  /** The first thing to do in a tool. @param {string} id */
  const firstOf = id => /** @type {HTMLElement[]} */ ([...parts[id].element.querySelectorAll('button:not(:disabled), input, summary')]).find(item => item.checkVisibility() && !item.closest('.slider-head'));
  /** @param {boolean} on */
  const showBefore = on => {
    if (on === before) return;
    before = on;
    compare.setAttribute('aria-pressed', String(on));
    compared(on);
  };
  /** Leave out a tool that is of no use here. @param {string} id @param {boolean} away */
  const leaveOut = (id, away) => {
    if (tabOf(id).hidden === away) return;
    tabOf(id).hidden = away;
    if (away && section === id) open(first);
  };
  /** @param {boolean} on */
  const close = on => { shut = on; panel.classList.toggle('ed-shut', on); };
  /** @param {string} next */
  const open = next => {
    close(false);
    if (next !== section) sheet.scrollTop = 0;
    section = next;
    for (const tab of tabs) tab.setAttribute('aria-pressed', String(tab.dataset.section === next));
    for (const [id, part] of Object.entries(parts)) part.element.hidden = id !== next;
    opened(next);
  };

  /** What the buttons of a gamepad do in every workspace. @param {string} action */
  const act = action => {
    if (action === 'extra') { showBefore(!before); return true; }
    if (action !== 'search' || document.documentElement.dataset.input !== 'gamepad') return false;
    steps.undo();
    return true;
  };
  host.onAction(bar, ({ action }) => act(action));

  return {
    bar, panel, open, leaveOut, showBefore, act,
    section: () => section,
    before: () => before,
    /** Go to the tool next to this one. The focus goes along if it was in the tools. @param {number} step */
    next: step => {
      const active = document.activeElement;
      const [inside, onTab] = [panel.contains(active), row.contains(active)];
      const ids = sections.map(([id]) => id).filter(id => !tabOf(id).hidden);
      open(ids[(ids.indexOf(section) + step + ids.length) % ids.length]);
      if (inside) host.focusElement((!onTab && firstOf(section)) || tabOf(section));
    },
    focus: () => tabOf(section).focus({ preventScroll: true }),
    /** Something has changed. @param {HTMLElement} workspace */
    update: workspace => {
      undo.disabled = !steps.canUndo();
      redo.disabled = !steps.canRedo();
      // A button that cannot be used any more must not keep the focus.
      const active = document.activeElement;
      if (active?.matches(':disabled') && (workspace.contains(active) || bar.contains(active))) host.focusElement(tabOf(section));
    },
    /** Keys that work everywhere on the page. @param {() => boolean} isOpen */
    listen: isOpen => document.addEventListener('keydown', event => {
      if (!isOpen() || !(event.ctrlKey || event.metaKey) || event.altKey || host.isTextField(event.target) || document.querySelector('dialog[open]')) return;
      const key = event.key.toLowerCase();
      if (key !== 'z' && key !== 'y') return;
      event.preventDefault();
      if (key === 'y' || event.shiftKey) steps.redo(); else steps.undo();
    }, { signal: host.signal }),
  };
}

/** Rarely needed controls, behind one line. @param {Host} host @param {string} title @param {(Node | false | null | undefined)[]} content */
export const fold = ({ h }, title, ...content) => h('details', { class: 'ed-fold' }, h('summary', {}, title), h('div', { class: 'stack fill' }, content));
