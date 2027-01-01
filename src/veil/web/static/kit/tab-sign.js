/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The small sign in the tab of the browser: black, with the main colour of the theme. ``tab.svg`` is the same before a page has a theme.

import { contrast, readable } from './theme.js';

const TILE = '#0c1211';

/** The sign as a picture. @param {string} accent @param {boolean} dark whether the bar around it is probably dark */
export function tabSign(accent, dark) {
  const mark = readable(accent, [TILE], 5, true);
  const edge = dark || contrast(TILE, '#ffffff') < 3 ? ` stroke="${mark}" stroke-opacity=".45" stroke-width="3"` : '';
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect x="1.5" y="1.5" width="61" height="61" rx="15" fill="${TILE}"${edge}/><path d="M17 18 32 47 47 18" fill="none" stroke="${mark}" stroke-width="7.5" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}

/** @param {string} accent such as ``#0a6157`` @param {boolean} dark */
export function drawTabSign(accent, dark) {
  const link = document.querySelector('link[rel="icon"]');
  if (!link || !/^#[0-9a-f]{6}$/i.test(accent)) return;
  const address = `data:image/svg+xml,${encodeURIComponent(tabSign(accent, dark))}`;
  if (link.getAttribute('href') !== address) link.setAttribute('href', address);
}
