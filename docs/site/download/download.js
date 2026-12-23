/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Offers the right file first. The page works without this, too.

import { applyPrefs } from '../kit/prefs.js';

applyPrefs();

/** What this device runs, as far as the browser says. */
function system() {
  const hints = /** @type {any} */ (navigator).userAgentData;
  const text = `${hints?.platform || ''} ${navigator.userAgent}`;
  if (/android|iphone|ipad|ipod/i.test(text) || (/mac/i.test(text) && navigator.maxTouchPoints > 1)) return 'phone';
  if (/windows/i.test(text)) return 'windows';
  if (/mac/i.test(text)) return 'mac';
  return /linux|x11/i.test(text) ? 'linux' : '';
}

const kind = system();
const best = document.querySelector('#best');
const other = /** @type {HTMLElement} */ (document.querySelector('#other'));
if (kind === 'phone') {
  other.textContent = 'Veil runs on a computer with Windows, macOS or Linux. Open this page there. Your phone then uses Veil through its browser.';
  other.hidden = false;
} else {
  /** @type {NodeListOf<HTMLAnchorElement>} */
  const files = document.querySelectorAll(`.downloads [data-system="${kind}"]`);
  const button = best?.querySelector('a');
  if (files[0] && best instanceof HTMLElement && button) {
    button.href = files[0].href;
    button.textContent = `Download for ${files[0].dataset.name}`;
    best.hidden = false;
    // No browser says for sure which processor a Mac has.
    if (kind === 'mac') other.textContent = 'This is the file for Macs with Apple silicon, M1 or newer. A Mac with an Intel processor needs the other one below.';
    if (kind === 'linux') other.textContent = 'This file is for Ubuntu, Debian and Mint. For all other systems there is an AppImage below.';
    other.hidden = !other.textContent;
  }
}
