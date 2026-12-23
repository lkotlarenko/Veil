/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the shell offers to the page of an addon. Addons import nothing themselves.

import { fileField, pickOne } from '../components/file-picker.js';
import { fileTool } from '../components/file-tool.js';
import { folderField } from '../components/folder-field.js';
import { downloadJob, jobCard, jobProblem, sizeText } from '../components/job-card.js';
import { presetCards } from '../components/preset-cards.js';
import { setupCard } from '../components/programs.js';
import { resultCard } from '../components/result-card.js';
import { chooseReceiver, receivers } from '../components/send-to.js';
import { chooseSharedFolder } from '../components/shared-folder.js';
import { sliderField } from '../components/slider-field.js';
import { createSubtitles } from '../components/subtitles.js';
import { api, apiBytes, apiPicture, upload } from '../kit/api.js';
import { askText, attempt, choose } from '../kit/choose.js';
import { ask, emptyState, openDialog, showLoading, showModal, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon, svg } from '../kit/dom.js';
import { createFeed } from '../kit/feed.js';
import { pickFolder } from '../kit/folders.js';
import { choiceField, settingsForm, switchField, textField } from '../kit/form.js';
import { createGrid } from '../kit/grid.js';
import { tagInput } from '../kit/tags.js';
import { openViewer } from '../kit/viewer.js';
import { createWindow } from '../kit/window.js';
import { createZoom } from '../kit/zoom.js';
import { isTextField, onAction } from '../input/actions.js';
import { focusElement } from '../input/focus.js';
import { definePrompts } from '../input/prompts.js';
import { isFinished, jobs, noteJob, onNews } from '../kit/events.js';

/**
 * @typedef {{ id: string, name: string, description: string, icon: string, category: string, has_page: boolean, has_style: boolean,
 *   accepts: { action: string, kinds: string[] } | null, programs: string[],
 *   settings: import('../kit/form.js').Setting[], values: Record<string, any> }} AddonInfo
 */

/**
 * The page of an addon is ``ui/index.js``. Its default export receives this host
 * and returns ``show``, which is called every time the page appears. If it needs
 * time until there is something to focus, it returns a promise. ``receive`` gets
 * files that another addon handed over, after ``show``. ``settingsChanged`` is called after a
 * change on the settings page. Without it, the page is made again.
 * @typedef {ReturnType<typeof createHost>} Host
 * @typedef {{ show: (path: string) => void | Promise<unknown>, hide?: () => void, receive?: (files: import('../components/send-to.js').InputFile[]) => void, settingsChanged?: () => void }} Page
 * @typedef {(host: Host) => Page} StartPage
 */

/**
 * @param {AddonInfo} addon
 * @param {HTMLElement} root where the page draws itself
 * @param {{ addons: () => AddonInfo[], open: (id: string, files: import('../components/send-to.js').InputFile[]) => void }} shell
 */
export function createHost(addon, root, shell) {
  const base = `/api/addons/${addon.id}/`;
  let prompts = 0;
  /** What ends together with the page. @type {(() => void)[]} */
  const stops = [];
  /** @type {typeof onNews} */
  const follow = (kind, handler) => { const stop = onNews(kind, handler); stops.push(stop); return stop; };
  const host = {
    addon, root,
    /** Ask the own routes. With ``data`` it is a change. @param {string} path @param {Record<string, unknown>} [data] @returns {Promise<any>} */
    api: (path, data) => api(base + path, data),
    /** Ask an own route for a picture. @param {string} path @param {Record<string, unknown>} data */
    picture: (path, data) => apiPicture(base + path, data),
    /** Get the content of a small file from an own route. @param {string} path @param {Record<string, string>} query */
    bytes: (path, query) => apiBytes(host.url(path, query)),
    /** Choose one file: of this device, which is a ``File``, or of another addon. */
    pickOne,
    /** The addons that take new files, see ``Addon.keeps_files``. @returns {Promise<{ id: string, name: string }[]>} */
    keepers: async () => (await api('/api/files')).keepers,
    /** Send a part of a file to an own route. @param {string} path @param {Record<string, string>} query @param {Blob} part @param {(done: number) => void} progress @param {AbortSignal} signal @returns {Promise<any>} */
    upload: (path, query, part, progress, signal) => upload(host.url(path, query), part, progress, signal),
    /** Learn that something changed on the server, perhaps because of another device. @param {() => void} handler */
    onChange: handler => { follow(`addon:${addon.id}`, handler); follow('missed', handler); },
    /** The addon was switched off: hear nothing any more. */
    end: () => { stops.forEach(stop => stop()); },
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
      /** @type {HTMLElement | null} */ (dialog.body.querySelector('input, button'))?.focus();
      await dialog.closed;
      return saved;
    },
    /** Change some settings of this addon without a dialog. @param {Record<string, unknown>} values */
    saveSettings: async values => { addon.values = (await api('/api/settings', { addon: addon.id, values })).values; },
    /** Let the owner choose a folder and add it to a setting. @param {string} name @returns {Promise<boolean>} whether one was added */
    addFolder: async name => {
      const folder = await pickFolder();
      if (!folder) return false;
      const ids = addon.values[name].map((/** @type {{ id: string }} */ item) => item.id);
      try { addon.values = (await api('/api/settings', { addon: addon.id, values: { [name]: [...ids, folder.id] } })).values; } catch (error) { toast(explain(error), { problem: true }); return false; }
      return true;
    },
    /** Ask into which folder new files go. */
    chooseSharedFolder,
    /** Whether another addon can use files of these kinds. @param {string[]} kinds */
    canSend: kinds => receivers(shell.addons(), kinds, addon.id).length > 0,
    /** Open own files in another addon, or do something else with them. @param {{ id: string | number, name: string, kind: string, size: number, thumb: string }[]} items @param {import('../components/send-to.js').Extra[]} [extras] */
    sendTo: async (items, extras) => {
      const files = items.map(({ id, name, kind, size, thumb }) => ({ ref: `${addon.id}:${id}`, name, kind, size, thumb }));
      const chosen = await chooseReceiver(receivers(shell.addons(), [...new Set(files.map(file => file.kind))], addon.id), files, extras);
      if (chosen) shell.open(chosen.id, files);
    },
    /**
     * A card that sets up the programs this addon needs, or null if they are there. ``ready`` runs afterwards.
     * @param {string} reason @param {() => void} ready
     */
    setupCard: (reason, ready) => setupCard({ programs: addon.programs, reason, ready }),
    /** Follow a job. @param {import('../kit/events.js').Job} job @param {(job: import('../kit/events.js').Job) => void} [changed] */
    watchJob: (job, changed) => {
      noteJob(job);
      if (!changed) return () => {};
      const stop = follow(`job:${job.id}`, changed);
      queueMicrotask(() => changed(jobs.get(job.id) || job)); // It may be further already.
      return stop;
    },
    /** The newest own job that is not finished. */
    runningJob: () => [...jobs.values()].find(job => job.addon === addon.id && !isFinished(job)),
    /** Say what the buttons of a gamepad do while the focus is inside an element. @param {HTMLElement} element @param {[string[], string][]} set */
    showPrompts: (element, set) => { const id = `${addon.id}-${prompts += 1}`; definePrompts(id, set); element.dataset.prompts = id; },
    h, svg, icon, button, fill, explain, ask, askText, attempt, choose, toast, openDialog, showModal, emptyState, showLoading, textField, switchField, choiceField, settingsForm,
    createFeed, createWindow, createGrid, openViewer, sizeText, tagInput, focusElement, jobCard, jobProblem, downloadJob, resultCard, presetCards, folderField, fileField, sliderField, createSubtitles,
    createZoom, onAction, isTextField,
    /** The whole page of a tool that makes new files from chosen ones. @param {import('../components/file-tool.js').FileTool} tool @returns {Page} */
    fileTool: tool => fileTool(/** @type {any} */ (host), tool),
  };
  return host;
}
