/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Versions before 0.12.0 kept saved posts, pins and avoided tags in the browser.
// They are handed over to Veil once, so that all devices see them.

/** @param {string} key @returns {any[]} */
function read(key) {
  try {
    const value = JSON.parse(localStorage.getItem(key) || '[]');
    return Array.isArray(value) ? value : [];
  } catch { return []; }
}

/**
 * @param {import('./index.js').Host} host
 * @param {import('./index.js').Source[]} sources
 */
export async function moveOldLists(host, sources) {
  for (const { id: source } of sources) {
    const [saved, pinned, avoid] = ['saved', 'pinned', 'avoid'].map(kind => `veil.${kind}.${source.replace(/[^a-z0-9_-]/g, '_')}.v1`);
    const posts = read(saved).reverse().slice(0, 1000);
    // Posts of an address that no longer belongs to the source cannot be kept.
    if (posts.length) await host.api('library/save', { source, items: posts }).catch(error => { if (error.code === 'offline') throw error; });
    localStorage.removeItem(saved);
    for (const entry of read(pinned).slice(-50)) if (Array.isArray(entry?.tags) && entry.tags.length) await host.api('library/pin', { source, tags: entry.tags.join(','), pinned: true });
    localStorage.removeItem(pinned);
    const tags = read(avoid);
    if (tags.length) await host.api('avoid', { source, tags });
    localStorage.removeItem(avoid);
  }
}
