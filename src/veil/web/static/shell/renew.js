/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A page that stays open while Veil gets a new version still has the files of the old one. The tools that it loads later are
// new, and the two do not fit together. So the page loads again before that, as soon as nothing would be lost.

import { api } from '../kit/api.js';
import { emptyState } from '../kit/dialog.js';
import { explain } from '../kit/dom.js';
import { t } from '../kit/i18n.js';

const MARK = 'veil.renewed';
const mine = document.documentElement.dataset.version || '';
/** The version of the program that answers now. */
let theirs = mine;

/** What the program says about itself. @param {string} version */
export function noteVersion(version) { if (version) theirs = version; }

/** Whether this page is older than the program, or newer. */
export const isOld = () => theirs !== mine;

/** Load the page again at the same address, once for each version. @returns {boolean} whether it does */
export function renew() {
  if (!isOld()) return false;
  try {
    if (sessionStorage.getItem(MARK) === theirs) return false; // It did not help the last time.
    sessionStorage.setItem(MARK, theirs);
  } catch { return false; }
  location.reload();
  return true;
}

/**
 * What to do about a page that could not be opened. Returns nothing if everything loads again.
 * @param {unknown} error
 * @param {{ safe: () => boolean, again: () => void }} inside ``safe`` tells whether nothing would be lost
 */
export async function troubleNotice(error, { safe, again }) {
  // This page may not have heard yet that Veil started again.
  try { noteVersion((await api('/api/addons')).version); } catch { /* Then the error below says why. */ }
  if (isOld()) {
    if (safe() && renew()) return null;
    return emptyState({ page: true, icon: 'refresh-cw', title: t('Veil has a new version'), text: t('Load this page again to go on. What you have not saved in other tools would be lost.'), action: { label: t('Load again'), run: () => location.reload() } });
  }
  // Some browsers never ask again for a file that failed once. Only loading the whole page helps there.
  return emptyState({ page: true, icon: 'triangle-exclamation-point', title: t('This page could not be opened'), text: explain(error), action: { label: t('Try again'), run: () => { if (safe()) location.reload(); else again(); } } });
}
