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
const isApp = () => matchMedia('(display-mode: standalone)').matches || /** @type {any} */ (navigator).standalone === true;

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
async function keepReady() {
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

/** @typedef {{ name: 'secure' | 'about' | 'pictures' | 'offer', fine: boolean }} Check */

/** A public file as the browser itself gets it for an app: without saying who asks. @param {string} path */
async function asStranger(path) {
  const answer = await fetch(path, { credentials: 'omit', cache: 'no-store' });
  if (!answer.ok) throw new Error(path);
  return answer;
}

/** Look at everything that a browser wants before it makes an app, one after the other. @returns {Promise<Check[]>} */
export async function checkApp() {
  const secure = await keepReady();
  let about = false;
  let pictures = false;
  try {
    const link = /** @type {HTMLLinkElement} */ (document.querySelector('link[rel="manifest"]'));
    const answer = await asStranger(link.href);
    const said = await answer.json();
    about = (answer.headers.get('content-type') || '').startsWith('application/manifest+json') && !!said.name && !!said.id && said.start_url === '/' && said.scope === '/' && said.display === 'standalone';
    const wanted = new Set(['192x192 any', '512x512 any', '192x192 maskable', '512x512 maskable']);
    for (const icon of said.icons) {
      const picture = await createImageBitmap(await (await asStranger(icon.src)).blob());
      if (icon.sizes === `${picture.width}x${picture.height}` && icon.type === 'image/png') wanted.delete(`${icon.sizes} ${icon.purpose}`);
      picture.close();
    }
    pictures = !wanted.size;
  } catch { /* What did not arrive is not fine. */ }
  return [{ name: 'secure', fine: secure }, { name: 'about', fine: about }, { name: 'pictures', fine: pictures }, { name: 'offer', fine: !!offer || isApp() }];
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
