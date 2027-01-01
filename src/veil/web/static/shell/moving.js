/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Follows Veil to another port. A browser keeps what a page remembers for each port, so it is taken along.

import { api } from '../kit/api.js';
import { onNews } from '../kit/events.js';
import { isRemote } from '../kit/remote.js';
import { memory } from '../kit/memory.js';

const OWN = 'veil.';
let moving = false;

/** @param {number} port */
export async function moveTo(port) {
  // From outside, the address stays, and Veil itself lets it lead to the new port.
  if (moving || isRemote() || String(port) === location.port) return;
  moving = true;
  try {
    await api('/api/handover', { items: memory.all() });
  } catch { /* Then this device starts with the usual choices. */ }
  location.assign(`${location.protocol}//${location.hostname}:${port}/${location.hash}`);
}

/** Take back what was remembered at the old address. Return whether there was something. */
export async function takeAlong() {
  try {
    if (Object.keys(memory.all()).length) return false;
    const { items } = await api('/api/handover');
    const entries = Object.entries(items).filter(([key]) => key.startsWith(OWN));
    for (const [key, value] of entries) memory.setItem(key, String(value));
    return entries.length > 0;
  } catch { return false; /* A private window may refuse. */ }
}

export function followMoves() { onNews('moved', port => { void moveTo(port); }); }
