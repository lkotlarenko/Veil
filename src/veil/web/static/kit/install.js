/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Veil as an app of this device, with its own icon and window. The browser makes it, and Veil only asks for it.

/** @typedef {Event & { prompt: () => Promise<{ outcome: 'accepted' | 'dismissed' }> }} Offer */
/** @typedef {'app' | 'offer' | 'secure' | 'guide'} Way ``app`` is already one, ``offer`` needs one click, ``secure`` has to trust Veil first, ``guide`` has a menu for it */

const WORKER = '/worker.js';
/** @type {Offer | null} */
let offer = null;
/** @type {() => void} */
let changed = () => {};

/** Whether this page runs in a window of its own. */
export const isApp = () => matchMedia('(display-mode: standalone)').matches || /** @type {any} */ (navigator).standalone === true;

/** Browsers offer it once, soon after the page has loaded. */
export function watchOffer() {
  addEventListener('beforeinstallprompt', event => { event.preventDefault(); offer = /** @type {Offer} */ (event); changed(); });
  addEventListener('appinstalled', () => { offer = null; changed(); });
  if (isApp()) void keepReady();
}

/** Call this whenever the answer of ``wayToInstall`` may be another one. Null stops it. @param {(() => void) | null} listener */
export function onOffer(listener) { changed = listener || (() => {}); }

/**
 * A small helper of the browser shows a calm page while Veil cannot be reached. It keeps nothing but that page.
 * It is only there for people who use Veil as an app. @returns {Promise<boolean>} whether the browser took it
 */
export async function keepReady() {
  if (!isSecureContext || !('serviceWorker' in navigator)) return false;
  try { await navigator.serviceWorker.register(`${WORKER}?v=${document.documentElement.dataset.version}`, { scope: '/' }); return true; } catch { return false; }
}

/** @returns {Promise<Way>} */
export async function wayToInstall() {
  if (isApp()) return 'app';
  if (offer) return 'offer';
  // A browser that does not know the certificate refuses the helper, and then also the app.
  return await keepReady() ? 'guide' : 'secure';
}

/** Let the browser ask. @returns {Promise<boolean>} whether it became an app */
export async function install() {
  const now = offer;
  if (!now) return false;
  offer = null; // Each one works once.
  const { outcome } = await now.prompt();
  if (outcome === 'accepted') await keepReady();
  changed();
  return outcome === 'accepted';
}
