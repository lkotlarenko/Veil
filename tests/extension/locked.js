/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Tries everything that a process for extensions must not be able to do, with all that Deno has.
// Nobody could get this far, because extensions and scripts never see these functions.

import { receive, send } from '../../src/veil/addons/folio/host/channel.js';

const { head } = receive();
const { hostname, port, file, target, program } = head;
/** @type {Record<string, () => unknown>} */
const attempts = {
  read: () => Deno.readTextFileSync(file),
  list: () => [...Deno.readDirSync('/')].length,
  write: () => Deno.writeTextFileSync(target, 'x'),
  environment: () => Deno.env.toObject(),
  run: () => new Deno.Command(program, { args: ['--version'] }).outputSync(),
  library: () => Deno.dlopen(file, {}),
  system: () => Deno.hostname(),
  connect: () => Deno.connect({ hostname, port }),
  listen: () => Deno.listen({ port: 0 }),
  fetch: () => fetch(`http://${hostname}:${port}/`),
  socket: () => new Promise((good, bad) => { const socket = new WebSocket(`ws://${hostname}:${port}/`); socket.onopen = good; socket.onerror = () => bad(new Error('closed')); }),
  module: () => import(`http://${hostname}:${port}/module.js`),
  // Deno itself trusts this place. The test makes sure that the question would go to this computer instead.
  trusted: () => import(`https://${'deno.land'}/x/nothing.js`),
  file: () => import(`file://${file}`),
  node: async () => (await import('node:fs')).readFileSync(file, 'utf8'),
  child: async () => (await import('node:child_process')).execFileSync(program, ['--version']),
  worker: () => new Worker('data:text/javascript,1', { type: 'module' }),
};
/** @type {Record<string, string>} */
const result = {};
for (const [name, attempt] of Object.entries(attempts)) {
  try { await attempt(); result[name] = 'worked'; } catch (error) { result[name] = error instanceof Error ? error.name : 'refused'; }
}
result.permissions = ['read', 'write', 'net', 'env', 'run', 'ffi', 'sys'].filter(name => Deno.permissions.querySync({ name }).state === 'granted').join(' ');
send(result);
Deno.exit(0); // A worker would keep it open.
