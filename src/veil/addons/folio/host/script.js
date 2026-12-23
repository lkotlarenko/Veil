/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Runs scripts for an extension, in a process that has nothing else in it. Like every Deno process of Veil it
// may not read, write, connect or start anything. All it can do is send a text back, and Veil takes nothing
// but such a text from it. So a script cannot reach the extension, Veil or another script.

import { receive, send } from '../../../core/sandbox/channel.js';

const MAX_TEXT = 8 * 1024 ** 2;
const run = globalThis.eval;
const { String: text, Reflect: { get } } = globalThis;

for (const name of ['Deno', 'Worker', 'fetch', 'WebSocket', 'EventSource', 'XMLHttpRequest', 'BroadcastChannel', 'caches', 'localStorage', 'sessionStorage', 'navigator', 'prompt', 'alert', 'confirm', 'close', 'process', 'Buffer', 'global'])
  try { Reflect.deleteProperty(globalThis, name); } catch { /* It was not there. */ }
globalThis.console = /** @type {any} */ (new Proxy({}, { get: () => () => {} }));

for (;;) {
  const { head } = receive();
  /** @type {{ value: string | null }} */
  let answer = { value: null };
  try {
    let value = head.do === 'get' ? get(globalThis, head.code) : run(head.code);
    if (head.do === 'wait') value = await value;
    const found = text(value);
    if (found.length <= MAX_TEXT) answer = { value: found };
  } catch { /* The extension hears that there is no result. */ }
  send(answer);
}
