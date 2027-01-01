/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the browser keeps for people who use Veil as an app: one calm page for the time when Veil cannot be reached.
// It never stores anything else. Everything that belongs to somebody comes from Veil itself, each time, or not at all.

const helper = /** @type {any} */ (globalThis);
const version = new URLSearchParams(helper.location.search).get('v') || '';
const NAME = `veil-offline-${version}`;
const PAGE = '/offline.html';
const KEPT = [PAGE, '/tokens.css', '/base.css', '/offline.js', '/favicon.svg', '/tab.svg'];

helper.addEventListener('install', (/** @type {any} */ event) => {
  // Newer browsers then do not even ask this helper about what Veil answers.
  const past = event.addRoutes?.([{ condition: { urlPattern: { pathname: '/api/*' } }, source: 'network' }])?.catch(() => {});
  event.waitUntil(Promise.all([past, caches.open(NAME).then(kept => kept.addAll(KEPT.map(path => new Request(path, { cache: 'reload', credentials: 'omit' })))), helper.skipWaiting()]));
});

helper.addEventListener('activate', (/** @type {any} */ event) => {
  event.waitUntil(caches.keys().then(names => Promise.all(names.filter(name => name.startsWith('veil-offline-') && name !== NAME).map(name => caches.delete(name)))));
});

helper.addEventListener('fetch', (/** @type {any} */ event) => {
  const { request } = event;
  const { origin, pathname } = new URL(request.url);
  if (request.method !== 'GET' || origin !== helper.location.origin) return;
  const wanted = request.mode === 'navigate' ? PAGE : pathname;
  if (request.mode !== 'navigate' && !KEPT.includes(pathname)) return;
  event.respondWith(fetch(request).catch(async problem => {
    const found = await (await caches.open(NAME)).match(wanted);
    if (found) return found;
    throw problem;
  }));
});
