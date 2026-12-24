/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The only thing that the browser runs without a page: it opens Veil when somebody presses a message of this browser.
// It never loads, stores or changes anything, and it only exists while messages of this browser are on.

const worker = /** @type {any} */ (globalThis);

worker.addEventListener('notificationclick', (/** @type {any} */ event) => {
  event.notification.close();
  const place = String(event.notification.data?.place || '');
  event.waitUntil((async () => {
    const [page] = await worker.clients.matchAll({ type: 'window', includeUncontrolled: true });
    if (!page) { await worker.clients.openWindow(`/#/${place}`); return; }
    page.postMessage({ veil: 'open', place });
    await page.focus();
  })());
});
