/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the shell offers to the page of an addon. Addons import nothing themselves. Pages of addons by other
// people get the host in ``guest/host.js``.

import { movingPreview } from '../components/animated-player.js';
import { keySheets, padSheet } from '../components/controls.js';
import { fileField, pickOne } from '../components/file-picker.js';
import { fileTool } from '../components/file-tool.js';
import { folderField } from '../components/folder-field.js';
import { hostKit } from '../components/host-kit.js';
import { downloadJob, stopJob } from '../components/job-card.js';
import { keepJob } from '../components/keep-job.js';
import { manyField } from '../components/many-field.js';
import { soundPlaceField } from '../components/sound-place.js';
import { renewProgram, setupCard } from '../components/programs.js';
import { resultCard } from '../components/result-card.js';
import { actionFor, chooseReceiver, keepersFor, peopleFor, placesFor, receivers } from '../components/send-to.js';
import { shareFile } from '../components/share-file.js';
import { chooseSharedFolder } from '../components/shared-folder.js';
import { askSpeech } from '../components/speech-dialog.js';
import { createSubtitles } from '../components/subtitles.js';
import { askDay, askTime, colourField, dayField, timeField } from '../components/when-fields.js';
import { fieldOf } from '../input/actions.js';
import { definePrompts } from '../input/prompts.js';
import { api, apiBytes, apiPicture, placeOf, upload } from '../kit/api.js';
import * as days from '../kit/days.js';
import { currentScope, openDialog, toast } from '../kit/dialog.js';
import { explain, loadStyle } from '../kit/dom.js';
import { isFinished, jobs, noteJob, onNews } from '../kit/events.js';
import { pickFolder } from '../kit/folders.js';
import { settingsForm } from '../kit/form.js';
import { growingList } from '../kit/growing.js';
import { t } from '../kit/i18n.js';
import { kindOf } from '../kit/kinds.js';
import { createLive } from '../kit/live.js';
import { memory } from '../kit/memory.js';
import { prefs, setPrefs } from '../kit/prefs.js';
import { extraOf } from './settings-extra.js';

/**
 * @typedef {{ id: string, name: string, short_name: string, words?: string, description: string, icon: string, category: string, has_page: boolean, has_style: boolean, badge: string, aside?: boolean, lends?: string, shares?: boolean,
 *   frame: { token: string, entry: string, has_style: boolean, author: string, version: string, needs: string[], listens: boolean, pad_actions: { name: string, label: string, button: string }[] } | null,
 *   accepts: { action: string, actions: Record<string, string>, kinds: string[], endings: string[] } | null, links: { action: string, what: string } | null, shortcuts: { title: string, path: string, text: string, words: string, icon: string }[], programs: string[],
 *   settings: import('../kit/form.js').Setting[], values: Record<string, any>, settings_part?: boolean }} AddonInfo
 */

/**
 * The page of an addon is ``ui/index.js``. Its default export receives this host
 * and returns ``show``, which is called every time the page appears. If it needs
 * time until there is something to focus, it returns a promise. ``receive`` gets
 * files that another addon handed over, after ``show``, and ``receiveLink`` an address. ``canClose`` says that nothing would be
 * lost if the hidden page is closed. Then it makes room for others and is made again by the next visit. ``settingsChanged`` is called after a
 * change on the settings page. Without it, the page is made again.
 * @typedef {ReturnType<typeof createHost>} Host
 * @typedef {{ show: (path: string) => void | Promise<unknown>, hide?: () => void, canClose?: () => boolean, receive?: (files: import('../components/send-to.js').InputFile[]) => void, receiveLink?: (url: string) => void, settingsChanged?: () => void }} Page
 * @typedef {(host: Host) => Page} StartPage
 */

/**
 * @param {AddonInfo} addon
 * @param {HTMLElement} root where the page draws itself
 * @param {{ addons: () => AddonInfo[], list: () => import('./settings-addons.js').AddonList, open: (id: string, files: import('../components/send-to.js').InputFile[]) => void, openLink: (id: string, url: string) => void }} shell
 */
export function createHost(addon, root, shell) {
  const base = `/api/addons/${addon.id}/`;
  let prompts = 0;
  const life = new AbortController();
  /** What ends together with the page. @type {(() => void)[]} */
  const stops = [];
  /** @type {typeof onNews} */
  const follow = (kind, handler) => { const stop = onNews(kind, handler); stops.push(stop); return stop; };
  /** The finished file of an own job as another addon gets it. @param {import('../kit/events.js').Job} job */
  const finished = job => [{ ref: `job:${job.id}`, name: job.file, kind: kindOf(job.file), size: job.size, thumb: '' }];
  /** Somebody who uses this Veil can get one file. An addon that shares its own files has a better way. @param {{ kind: string, size?: number, ref?: string }[]} files */
  const people = files => (files.length === 1 ? peopleFor(files[0], { addons: shell.addons().filter(({ id }) => id !== addon.id), household: shell.list().household, ref: () => files[0].ref || '' }) : []);
  /** @param {import('../kit/events.js').Job} job */
  const sendJob = async job => {
    const chosen = await chooseReceiver(receivers(shell.addons(), finished(job), addon.id), finished(job), people(finished(job)));
    if (chosen) shell.open(chosen.id, finished(job));
  };
  /** @param {import('../kit/events.js').Job} job */
  const next = job => (receivers(shell.addons(), finished(job), addon.id).length || people(finished(job)).length ? () => sendJob(job) : undefined);
  const host = {
    addon, root,
    /** It is aborted when the page is closed for good. Everything that listens outside of ``root`` gets it. */
    signal: life.signal,
    /** Whether the owner of this Veil is logged in. Only the owner chooses folders and services. */
    get isOwner() { return shell.list().person.owner; },
    /** What this browser remembers for the person who is logged in, like ``localStorage``. */
    memory,
    /** Ask the own routes. With ``data`` it is a change. @param {string} path @param {Record<string, unknown>} [data] @returns {Promise<any>} */
    api: (path, data) => api(base + path, data),
    /** Ask an own route for a picture. @param {string} path @param {Record<string, unknown>} data */
    picture: (path, data) => apiPicture(base + path, data),
    /** Get the content of a small file from an own route. @param {string} path @param {Record<string, string>} query */
    bytes: (path, query) => apiBytes(host.url(path, query)),
    /** Choose one file: of this device, which is a ``File``, or of another addon. */
    pickOne,
    /** The kind of a file, by its name. */
    kindOf,
    /** The addons that take new files of this kind, see ``Addon.keeps_files``. @param {string} kind */
    keepers: kind => keepersFor([{ kind }], addon.id),
    /** Send a part of a file to an own route. @param {string} path @param {Record<string, string>} query @param {Blob} part @param {(done: number) => void} progress @param {AbortSignal} signal @returns {Promise<any>} */
    upload: (path, query, part, progress, signal) => upload(host.url(path, query), part, progress, signal),
    /** Learn that something changed on the server, perhaps because of another device. ``data`` is what the addon said about it. @param {(data?: any) => void} handler */
    onChange: handler => { follow(`addon:${addon.id}`, handler); follow('missed', handler); },
    /**
     * Load something now and whenever it may have changed on another device.
     * @template T @param {() => Promise<T>} load @param {(value: T) => void} draw
     */
    live: (load, draw) => {
      const live = createLive({ load, draw, failed: error => toast(explain(error), { problem: true }) });
      host.onChange(() => { void live.reload(); });
      return live;
    },
    /** The page is closed for good: hear nothing any more, and let go of sound, films and drawings. */
    end: () => {
      life.abort();
      stops.forEach(stop => stop());
      for (const media of /** @type {NodeListOf<HTMLMediaElement>} */ (root.querySelectorAll('video, audio'))) { media.pause(); media.removeAttribute('src'); media.load(); }
      for (const canvas of root.querySelectorAll('canvas')) canvas.width = 0; // Some phones only give the memory back this way.
      root.replaceChildren();
    },
    /** The address of an own route, for pictures and downloads. @param {string} path @param {Record<string, string>} [query] */
    url: (path, query = {}) => placeOf(`${base}${path}${Object.keys(query).length ? `?${new URLSearchParams(query)}` : ''}`),
    /** Change the part of the address behind the name of the addon. @param {string} path */
    go: path => { location.hash = `#/${addon.id}${path ? `/${path}` : ''}`; },
    /** Change the settings of this addon. @param {string} [name] the setting to begin with @returns {Promise<boolean>} whether they were saved */
    openSettings: async name => {
      let saved = false;
      const dialog = openDialog({ title: t`${addon.name} settings`, content: [settingsForm({ settings: addon.settings, values: addon.values, extra: extraOf(addon), save: async values => {
        addon.values = (await api('/api/settings', { addon: addon.id, values })).values;
        saved = true;
        dialog.close();
      } })] });
      dialog.body.classList.add('fill');
      /** @type {HTMLElement | null} */ ((name && dialog.body.querySelector(`[data-setting="${name}"] :is(input, button, select)`)) || dialog.body.querySelector('input, button'))?.focus();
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
    /** Whether another addon or person can get these files, or files of these kinds. @param {(string | { kind: string, name: string })[]} files */
    canSend: files => { const all = files.map(file => (typeof file === 'string' ? { kind: file, name: '' } : file)); return receivers(shell.addons(), all, addon.id).length > 0 || (!addon.shares && people(all).length > 0); },
    /**
     * Open own files in another addon, or do something else with them. With ``save``, small files can also go into a folder or into Drop.
     * @param {{ id: string | number, name: string, kind: string, size: number, thumb: string }[]} items @param {import('../components/send-to.js').Extra[]} [extras] @param {{ save?: boolean }} [options]
     */
    sendTo: async (items, extras = [], { save = false } = {}) => {
      const files = items.map(({ id, name, kind, size, thumb }) => ({ ref: `${addon.id}:${id}`, name, kind, size, thumb }));
      const chosen = await chooseReceiver(receivers(shell.addons(), files, addon.id), files, [...extras, ...(addon.shares ? [] : people(files)), ...(save ? await placesFor(files, { self: addon.id, inside: addon.name }) : [])]);
      if (chosen) shell.open(chosen.id, files);
    },
    /** What other addons do with one kind of files, for buttons that open a file there at once. @param {string} kind */
    openers: kind => receivers(shell.addons(), [{ kind }], addon.id).map(other => ({ id: other.id, icon: other.icon, action: actionFor(other, [{ kind }]), name: other.name })),
    /** Open own files in one of these addons. @param {string} id @param {{ id: string | number, name: string, kind: string, size: number, thumb: string }[]} items */
    openIn: (id, items) => { shell.open(id, items.map(item => ({ ...item, ref: `${addon.id}:${item.id}` }))); },
    /** Whether somebody else uses this Veil, with whom one could share something. */
    get canShare() { return shell.list().household; },
    /** Let others who use this Veil see something of one's own. The addon says what in ``shares``. @param {string} kind @param {string | number} item @param {string} title */
    share: (kind, item, title) => host.attempt(async () => { const { shareDialog } = await import('./shares.js'); await shareDialog({ addon: addon.id, kind, item, title }); }),
    /** Every tool in its group, also those that are off. ``demo`` leads to the downloads, and is only there on the website. */
    tools: () => {
      const { all, categories, demo } = shell.list();
      return { demo: demo?.href || '', groups: Object.entries(categories).map(([id, name]) => ({ name, tools: all.filter(item => item.category === id && item.id !== addon.id).map(item => ({ ...item, open: !!shell.addons().find(({ id: own }) => own === item.id)?.has_page })) })).filter(group => group.tools.length) };
    },
    /** The blur over all pictures and films of this device, for when others can see the screen. */
    blur: {
      isOn: () => prefs.blur,
      toggle: () => { setPrefs({ blur: !prefs.blur }); },
      /** Hear of it now and after every change, wherever it was made. @param {() => void} handler */
      follow: handler => { document.addEventListener('veil:prefs', handler, { signal: life.signal }); handler(); },
    },
    /** Keys that do something while the page is there, unless somebody writes or a dialog is open. @param {Record<string, () => void>} keys */
    onKey: keys => {
      document.addEventListener('keydown', event => {
        const { target, key } = event;
        if (event.defaultPrevented || event.repeat || event.ctrlKey || event.altKey || event.metaKey || !Object.hasOwn(keys, key.toLowerCase())) return;
        if (!root.checkVisibility() || currentScope() !== document.body || !(target instanceof HTMLElement) || fieldOf(target) || target.closest('select, [contenteditable]')) return;
        event.preventDefault();
        keys[key.toLowerCase()]();
      }, { signal: life.signal, capture: true }); // Before the keys that mean something on every page.
    },
    /** Hide the navigation of Veil while this page is shown, for somebody who only wants to see the page. It comes back with every other page. @param {boolean} on */
    setCalm: on => { document.documentElement.toggleAttribute('data-calm', on); },
    /** What the buttons of the gamepad do now. It follows every change until the page ends. */
    padSheet: () => { const sheet = padSheet(); stops.push(sheet.end); return sheet.element; },
    /** Charts with a table of the same numbers, see kit/chart.js. They are only loaded when a page shows some. */
    charts: async () => { const [charts] = await Promise.all([import('../kit/chart.js'), loadStyle(`kit/chart.css?v=${shell.list().version}`)]); return charts; },
    /** Bring a file of this device to Veil, as if somebody had chosen it. @param {File} file @returns {Promise<import('../components/send-to.js').InputFile>} */
    sendFile: async file => (await upload('/api/files/upload', file, () => {}, life.signal)).file,
    /** To make addons: try, check and install them, see shell/workshop.js. */
    workshop: async () => (await import('./workshop.js')).createWorkshop(shell),
    /** What shows formatted texts, see kit/rich-text.js, and finds places in them. It is only loaded when a page needs it. */
    richText: async () => { const [text, places] = await Promise.all([import('../kit/rich-text.js'), import('../kit/places.js'), loadStyle(`kit/rich-text.css?v=${shell.list().version}`)]); return { ...text, ...places }; },
    /** A long list that loads more while somebody reads it. @template T @param {Omit<Parameters<typeof growingList<T>>[0], 'signal'>} options */
    growingList: options => growingList({ ...options, signal: life.signal }),
    /** What the keys do on every page. */
    keySheets,
    /** A page of another addon, if that is there and offers it for its search, such as a calculator beside this one. @param {string} id @param {string} path */
    pageOf: (id, path) => {
      const other = id !== addon.id ? shell.addons().find(one => one.id === id) : undefined;
      const page = other?.shortcuts?.find(one => one.path === path);
      return other && page ? { title: page.title, name: other.name, icon: page.icon || other.icon, href: `#/${id}/${path}` } : null;
    },
    /** The addons that can do something with the address of a web page now, or of a podcast or a file. @param {string} [what] */
    linkTools: (what = 'page') => shell.addons().flatMap(({ id, icon, links }) => (links && links.what === what && id !== addon.id ? [{ id, icon, action: links.action }] : [])),
    /** Hand an address to another addon. @param {string} id @param {string} url */
    openLink: (id, url) => { shell.openLink(id, url); },
    /** Go on with the finished file of an own job in another addon. @param {import('../kit/events.js').Job} job */
    sendJob,
    /**
     * Offer what can be done with a file that this page made: save it on the device, put it into another addon, or open it there.
     * @param {{ name: string, kind: string, content: Blob }} file
     */
    shareFile: file => shareFile(file, { addons: shell.addons(), self: addon.id, open: shell.open, household: shell.list().household }),
    /**
     * A card that sets up the programs this addon needs, or null if they are there. ``ready`` runs afterwards.
     * An addon that needs some programs only for a part of its work names those in ``programs``.
     * @param {string} reason @param {() => void} ready @param {string[]} [programs]
     */
    setupCard: (reason, ready, programs = addon.programs) => setupCard({ programs, reason, ready }),
    /** Fetch a newer version of a program if there is one, and go on with ``done``. Only for the owner. */
    renewProgram,
    /** Descriptions of pictures, for an addon with a ``CaptionDesk``: see components/captions.js. It is only loaded when a page needs it. */
    captions: async () => {
      const { captionOf, captionPanel, describeMany, findTags } = await import('../components/captions.js');
      return {
        /** @param {Parameters<typeof captionPanel>[1]} picture */ panel: picture => captionPanel(host, picture),
        /** @param {Parameters<typeof captionOf>[1]} picture */ textOf: picture => captionOf(host, picture),
        /** @param {Parameters<typeof describeMany>[1]} work */ many: work => describeMany(host, work),
        /** @param {Parameters<typeof findTags>[1]} picture */ tags: picture => findTags(host, picture),
      };
    },
    /** Subtitles that Veil makes, for an addon with a ``SpeechDesk``: see components/spoken.js. */
    spoken: async () => {
      const [{ spokenPanel, subtitleMany, subtitleOpened }, { askSubtitles }] = await Promise.all([import('../components/spoken.js'), import('../components/subtitle-dialog.js')]);
      return {
        /** @param {Parameters<typeof spokenPanel>[1]} video */ panel: video => spokenPanel(host, video),
        /** @param {Parameters<typeof subtitleOpened>[1]} video */ opened: video => subtitleOpened(host, video),
        /** Only ask how. @param {Parameters<typeof askSubtitles>[1]} work */ choose: work => askSubtitles(host, work),
        /** @param {Parameters<typeof subtitleMany>[1]} work */ many: work => subtitleMany(host, work),
      };
    },
    /** Reading texts aloud, and choosing a voice: see components/reading.js. It is only loaded when a page needs it. */
    voices: async () => {
      const [{ createReader, soundFile, readingOptions }, { chooseVoice, voiceName }] = await Promise.all([import('../components/reading.js'), import('../components/voice-picker.js')]);
      return { createReader, soundFile, readingOptions, chooseVoice, voiceName };
    },
    /** Listening during a whole conversation: see components/ears.js. */
    ears: () => import('../components/ears.js'),
    /** Remember the voice that reads to this person, everywhere in Veil. @param {{ voice: string, speed: number }} choice */
    keepVoice: choice => api('/api/speech/choice', choice),
    /** Put the finished file of an own job into another addon. The addon needs the route ``keep``. @param {{ id: string }} job */
    keepJob: job => keepJob(base, job),
    /** The finished file of an own job, as if somebody had chosen it. @param {import('../kit/events.js').Job} job */
    fileOf: job => finished(job)[0],
    /** Follow a job. @param {import('../kit/events.js').Job} job @param {(job: import('../kit/events.js').Job) => void} [changed] */
    watchJob: (job, changed) => {
      noteJob(job);
      if (!changed) return () => {};
      const stop = follow(`job:${job.id}`, changed);
      queueMicrotask(() => changed(jobs.get(job.id) || job)); // It may be further already.
      return stop;
    },
    /** The newest own job that is not finished, or the newest of one kind. @param {string} [kind] */
    runningJob: kind => [...jobs.values()].find(job => job.addon === addon.id && !isFinished(job) && (!kind || job.kind === kind)),
    /** Say what the buttons of a gamepad do while the focus is inside an element. @param {HTMLElement} element @param {[string[], string][]} set */
    showPrompts: (element, set) => { const id = `${addon.id}-${prompts += 1}`; definePrompts(id, set); element.dataset.prompts = id; },
    ...hostKit,
    /** @param {Parameters<typeof hostKit.createGrid>[0]} options */
    createGrid: options => hostKit.createGrid({ ...options, signal: life.signal }),
    settingsForm, downloadJob, stopJob, folderField, fileField, manyField, soundPlaceField, createSubtitles, movingPreview, askSpeech,
    /** Days and times as texts, see kit/days.js, and how to choose them. */
    days, askDay, askTime, dayField, timeField, colourField,
    /** Follow a task that makes files. A finished file can be opened in another addon. @type {typeof resultCard} */
    resultCard: (job, options) => resultCard(job, { use: next, ...options }),
    /** The whole page of a tool that makes new files from chosen ones. @param {import('../components/file-tool.js').FileTool} tool @returns {Page} */
    fileTool: tool => fileTool(/** @type {any} */ (host), tool),
  };
  return host;
}
