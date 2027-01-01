/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What an addon adds to its own settings, such as how much space something needs.

import { sizeText } from '../components/job-card.js';
import { api } from '../kit/api.js';
import { ask, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { isFinished, jobs, onNews } from '../kit/events.js';
import { learn } from '../kit/i18n.js';

/** @param {string} id */
const kitFor = id => ({
  h, fill, icon, button, explain, toast, ask, sizeText,
  /** Ask the own routes. With ``data`` it is a change. @param {string} path @param {Record<string, unknown>} [data] @returns {Promise<any>} */
  api: (path, data) => api(`/api/addons/${id}/${path}`, data),
  /** Hear about the unfinished work of the addon, for as long as the settings are open. @param {HTMLElement} element @param {(own: import('../kit/events.js').Job[]) => void} handler */
  onWork: (element, handler) => {
    const stop = onNews('jobs', () => { if (!element.isConnected) stop(); else handler([...jobs.values()].filter(job => job.addon === id && !isFinished(job))); });
  },
});
/** @typedef {ReturnType<typeof kitFor>} SettingsKit */

/** @param {{ id: string, settings_part?: boolean }} addon @returns {(() => Promise<import('../kit/form.js').Extra>) | undefined} */
export function extraOf({ id, settings_part: has }) {
  if (!has) return undefined;
  return async () => {
    await learn(id);
    return (await import(`../addons/${id}/settings-part.js`)).default(kitFor(id));
  };
}
