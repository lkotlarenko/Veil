/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the shell offers to the page of an addon. Addons import nothing themselves.

import { api } from '../kit/api.js';
import { ask, emptyState, openDialog, showLoading, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { createFeed } from '../kit/feed.js';
import { choiceField, settingsForm, switchField, textField } from '../kit/form.js';
import { createGrid } from '../kit/grid.js';
import { tagInput } from '../kit/tags.js';
import { openViewer } from '../kit/viewer.js';
import { focusElement } from '../input/focus.js';
import { jobs, noteJob, onNews } from './events.js';

/**
 * @typedef {{ id: string, name: string, description: string, icon: string, group: string, has_page: boolean,
 *   settings: import('../kit/form.js').Setting[], values: Record<string, any> }} AddonInfo
 */

/**
 * The page of an addon is ``ui/index.js``. Its default export receives this host
 * and returns ``show``, which is called every time the page appears. If it needs
 * time until there is something to focus, it returns a promise.
 * @typedef {ReturnType<typeof createHost>} Host
 * @typedef {{ show: (path: string) => void | Promise<unknown>, hide?: () => void }} Page
 * @typedef {(host: Host) => Page} StartPage
 */

/**
 * @param {AddonInfo} addon
 * @param {HTMLElement} root where the page draws itself
 */
export function createHost(addon, root) {
  const base = `/api/addons/${addon.id}/`;
  return {
    addon, root,
    /** Ask the own routes. With ``data`` it is a change. @param {string} path @param {Record<string, unknown>} [data] @returns {Promise<any>} */
    api: (path, data) => api(base + path, data),
    /** The address of an own route, for pictures and downloads. @param {string} path @param {Record<string, string>} [query] */
    url: (path, query = {}) => `${base}${path}${Object.keys(query).length ? `?${new URLSearchParams(query)}` : ''}`,
    /** Change the part of the address behind the name of the addon. @param {string} path */
    go: path => { location.hash = `#/${addon.id}${path ? `/${path}` : ''}`; },
    /** Change the settings of this addon. @returns {Promise<boolean>} whether they were saved */
    openSettings: async () => {
      let saved = false;
      const dialog = openDialog({ title: `${addon.name} settings`, content: [settingsForm({ settings: addon.settings, values: addon.values, save: async values => {
        addon.values = (await api('/api/settings', { addon: addon.id, values })).values;
        saved = true;
        dialog.close();
      } })] });
      dialog.body.classList.add('fill');
      dialog.body.querySelector('input')?.focus();
      await dialog.closed;
      return saved;
    },
    /** Follow a job. @param {import('./events.js').Job} job @param {(job: import('./events.js').Job) => void} [changed] */
    watchJob: (job, changed) => {
      noteJob(job);
      if (!changed) return () => {};
      const stop = onNews(`job:${job.id}`, changed);
      queueMicrotask(() => changed(jobs.get(job.id) || job)); // It may be further already.
      return stop;
    },
    h, icon, button, fill, explain, ask, toast, openDialog, emptyState, showLoading, textField, switchField, choiceField,
    createFeed, createGrid, openViewer, tagInput, focusElement,
  };
}
