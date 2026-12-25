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

// --- Open the own Veil ---

const KEY = 'veil.own-address';

/** Whether a name can only be a computer at home. This page never leads to another site. @param {string} name */
function atHome(name) {
  if (name === 'localhost' || name === '[::1]' || /^\[f[cd][0-9a-f]{2}:/.test(name)) return true;
  if (/^[\d.]+$/.test(name)) return /^(127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(name);
  return !/[.:]/.test(name) || /\.(local|lan|home\.arpa|localhost)$/.test(name);
}

/** @param {string} text @returns {string} the address of a Veil at home, or nothing */
function ownAddress(text) {
  const written = text.trim();
  try {
    const url = new URL(/^[a-z]+:\/\//i.test(written) ? written : `http://${written}`);
    return /^https?:$/.test(url.protocol) && !url.username && !url.password && atHome(url.hostname) ? `${url.origin}/` : '';
  } catch { return ''; }
}

const own = document.querySelector('#own');
const field = /** @type {HTMLInputElement} */ (document.querySelector('#address'));
const said = /** @type {HTMLElement} */ (document.querySelector('#said'));
const forget = /** @type {HTMLButtonElement} */ (document.querySelector('#forget'));
/** @param {string | null} address */
const remember = address => { try { if (address) localStorage.setItem(KEY, address); else localStorage.removeItem(KEY); } catch { /* A private window may refuse. */ } };
let kept = '';
try { kept = ownAddress(localStorage.getItem(KEY) || ''); } catch { /* Nothing is kept. */ }
field.value = kept;
forget.hidden = !kept;
if (own instanceof HTMLElement) own.hidden = false;
field.form?.addEventListener('submit', event => {
  event.preventDefault();
  const address = ownAddress(field.value || field.placeholder);
  if (!address) {
    said.textContent = 'This is not an address in your home network. Copy it from the address bar of your Veil.';
    field.setAttribute('aria-invalid', 'true');
    field.focus();
    return;
  }
  remember(address);
  location.assign(address);
});
field.addEventListener('input', () => { said.textContent = ''; field.removeAttribute('aria-invalid'); });
forget.addEventListener('click', () => { remember(null); field.value = ''; forget.hidden = true; said.textContent = 'Forgotten.'; field.focus(); });
