/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Files that somebody drags onto the page of Cards, from anywhere.

import { t } from '../../kit/i18n.js';
import { isDeck } from './transfer.js';

/** @param {import('./parts.js').Host} host @param {(files: File[]) => void} chosen */
export function createDropping(host, chosen) {
  const { h, icon } = host;
  const sign = h('div', { class: 'cd-drop', popover: 'manual', 'aria-hidden': 'true' }, h('div', { class: 'cd-drop-text' }, icon('download'), h('strong', {}, t('Drop your cards here')), h('span', {}, t('Packages from Anki, or tables as .csv or .tsv'))));
  let on = false;
  /** Above everything, also above a dialog. @param {boolean} shown */
  const show = shown => { if (sign.isConnected && sign.matches(':popover-open') !== shown) sign.togglePopover(shown); };
  // A dialog may have its own place for files. The one about finding decks asks for them.
  const wanted = (/** @type {DragEvent} */ event) => !!event.dataTransfer?.types.includes('Files') && !document.querySelector('dialog[open]:not(.cd-find)');
  /** @param {DragEvent} event */
  const over = event => {
    if (!wanted(event)) return;
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy';
    show(true);
  };
  /** @param {DragEvent} event */
  const leave = event => { if (!event.relatedTarget) show(false); };
  /** @param {DragEvent} event */
  const drop = event => {
    show(false);
    if (!wanted(event) || !event.dataTransfer) return;
    event.preventDefault();
    const files = [...event.dataTransfer.files];
    const good = files.filter(isDeck);
    if (good.length < files.length) host.toast(t('Cards takes packages from Anki, and tables as .csv or .tsv.'), { problem: !good.length });
    if (good.length) chosen(good);
  };
  /** @type {[string, (event: DragEvent) => void][]} */
  const heard = [['dragover', over], ['dragleave', leave], ['drop', drop]];
  return {
    element: sign,
    /** @param {boolean} next whether the page is there */
    turn: next => {
      if (next === on) return;
      on = next;
      show(false);
      for (const [name, act] of heard) if (on) document.addEventListener(name, /** @type {EventListener} */ (act)); else document.removeEventListener(name, /** @type {EventListener} */ (act));
    },
  };
}
