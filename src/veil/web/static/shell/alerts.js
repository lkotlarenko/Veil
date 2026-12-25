/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Messages of this browser. They are only for this device, and only appear while no page of Veil can be seen.

import { WATCHED, stayConnected, staysConnected } from '../kit/events.js';
import { t } from '../kit/i18n.js';

/** @typedef {{ title: string, text: string }} Outside */

const WORKER = '/shell/alerts-worker.js';

/** Why this browser cannot do it, in words for people. Nothing if it can. */
export function whyNot() {
  if (!isSecureContext) return t('This browser does not trust the certificate of Veil yet, so it does not allow messages.');
  if (!('Notification' in window) || !('serviceWorker' in navigator) || !('locks' in navigator)) return t('This browser does not offer messages to pages like this one.');
  if (Notification.permission === 'denied') return t('This browser does not allow messages from Veil. You can change that in the settings of the browser, next to the address of this page.');
  return '';
}

export const alertsOn = () => staysConnected() && !whyNot() && Notification.permission === 'granted';

const registration = () => navigator.serviceWorker.getRegistration(WORKER);

/** Only call this after somebody pressed something, or the browser refuses. */
export async function allowAlerts() {
  const problem = whyNot();
  if (problem) throw new Error(problem);
  if (await Notification.requestPermission() !== 'granted') throw new Error(whyNot() || t('This browser did not allow messages. Nothing was changed.'));
  try { await navigator.serviceWorker.register(WORKER); } catch { throw new Error(t('This browser could not prepare messages. In a private window, that is normal.')); }
  stayConnected(true);
}

export async function stopAlerts() {
  stayConnected(false);
  const known = 'serviceWorker' in navigator ? await registration() : null;
  for (const shown of await known?.getNotifications() || []) shown.close();
  await known?.unregister();
}

/** @param {string} id @param {string} place @param {Outside} outside */
export async function showAlert(id, place, { title, text }) {
  // Phones only show messages that belong to a worker.
  await (await registration())?.showNotification(title, { body: text, tag: id, icon: '/favicon.svg', data: { place } });
}

/** Whether somebody can see any page of Veil in this browser. */
export async function isWatched() {
  return !!(await navigator.locks.query()).held?.some(lock => lock.name === WATCHED);
}

/** The messages that this browser shows now. */
const shownNow = async () => (alertsOn() && await (await registration())?.getNotifications()) || [];

/** Which messages can be seen. Ask before loading the list, because a newer message is not in it. */
export async function shownAlerts() { return (await shownNow()).map(shown => shown.tag); }

/** Take back messages that were dealt with somewhere else. @param {string[]} before from ``shownAlerts`` @param {string[]} ids that are still open */
export async function tidyAlerts(before, ids) {
  const over = before.filter(id => !ids.includes(id));
  if (over.length) for (const shown of await shownNow()) if (over.includes(shown.tag)) shown.close();
}

/** Go to the place of a message that somebody pressed. */
export function followAlerts() {
  if (!('serviceWorker' in navigator)) return;
  navigator.serviceWorker.addEventListener('message', event => { if (event.data?.veil === 'open') location.hash = `#/${event.data.place}`; });
}
