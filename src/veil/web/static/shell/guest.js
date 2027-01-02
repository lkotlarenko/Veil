/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of an addon by other people: a frame that cannot reach Veil, and everything that it may ask for.
// Nothing that comes out of the frame is trusted. ``guest/frame.js`` is the other side.

import { fileField } from '../components/file-picker.js';
import { download, downloadJob } from '../components/job-card.js';
import { keepJob } from '../components/keep-job.js';
import { setupCard } from '../components/programs.js';
import { shareFile } from '../components/share-file.js';
import { onAction, setInputKind } from '../input/actions.js';
import { focusElement, moveFocus } from '../input/focus.js';
import { frames } from '../input/pointer.js';
import { api, apiBlob, upload, VeilError } from '../kit/api.js';
import { saveFile } from '../kit/clipboard.js';
import { ask, emptyState, openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { jobs, noteJob, onNews } from '../kit/events.js';
import { settingsForm } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { ENDINGS, fits } from '../kit/kinds.js';
import { prefs } from '../kit/prefs.js';
import { memory } from '../kit/memory.js';
import { canSpeak } from '../kit/speak.js';
import { guestReach } from './guest-reach.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */
/** @typedef {import('../components/send-to.js').InputFile} InputFile */

const PATIENCE = 10000; // Milliseconds in which a page must open or react.
const MAX_WAITING = 32; // Questions of one page at the same time.
/** The name of an addon whose page is just opening. If it is still there later, that page froze the browser. */
const OPENING = 'veil.opening';
const KINDS = ['touch', 'mouse', 'keyboard', 'gamepad'];
const MOST_COPIED = 1_000_000; // Characters.
const MOST_SAVED = 100 * 1000 ** 2;
const MOST_OPENED = 500 * 1000 ** 2; // The browser keeps it in memory, or on its disk.
/** What a page may hand to other addons. A package or a backup could do more than a file, so people choose those themselves. */
const SHARED = ['image', 'video', 'audio', 'text', 'book', 'deck', 'subtitle'];
/** @param {unknown} value */
const words = value => (Array.isArray(value) ? value : []).map(String).slice(0, 20);
/** Settings that lead out of the addon. Its page only learns whether there is something. */
const OUTSIDE = ['service', 'folders'];
/** What only asks the server, and never a person. */
const ASKS_SERVER = ['service', 'run', 'task', 'library.add', 'library.open', 'models.ask', 'models.forget'];
const DIRECTIONS = /** @type {const} */ (['up', 'down', 'left', 'right']);

const opening = {
  read: () => { try { return memory.getItem(OPENING); } catch { return null; } },
  /** @param {string} id */
  note: id => { try { memory.setItem(OPENING, id); } catch { /* A private window may refuse. */ } },
  clear: () => { try { memory.removeItem(OPENING); } catch { /* A private window may refuse. */ } },
};

const chosenPrefs = () => ({ theme: prefs.theme, look: prefs.look, shape: prefs.shape, textSize: prefs.textSize, contrast: prefs.contrast, motion: prefs.motion, strongFocus: prefs.strongFocus, keyboard: prefs.keyboard, speak: prefs.speak, blur: prefs.blur, blurLevel: prefs.blurLevel, pad: prefs.pad });
const inputKind = () => ({ kind: document.documentElement.dataset.input, pad: document.documentElement.dataset.pad || 'generic', pointer: document.documentElement.dataset.pointer === 'on' });

/**
 * The frame only exists while somebody looks at it. So the addon does nothing in the background.
 * @param {AddonInfo} addon
 * @param {HTMLElement} root
 * @param {{ switchTab: (step: number) => void, back: () => void, search: () => void, list: () => import('./settings-addons.js').AddonList, addons: () => AddonInfo[], open: (id: string, files: InputFile[]) => void, openLink: (id: string, url: string) => void }} shell
 * @param {import('./workshop.js').Trial | null} [trial] only for an addon that somebody is just writing: how to show it
 * @returns {import('./host.js').Page & { end: () => void }}
 */
export function guestPage(addon, root, shell, trial = null) {
  const base = `/api/addons/${addon.id}/`;
  const about = /** @type {NonNullable<AddonInfo['frame']>} */ (addon.frame);
  /** @type {{ frame: HTMLIFrameElement, port: MessagePort, stops: (() => void)[] } | null} */
  let live = null;
  let asked = 0;
  let busy = 0;
  let dialogOpen = false;
  /** @type {Map<number, (problem?: string) => void>} */
  const waiting = new Map();
  const place = h('div', { class: 'guest-place' });
  const shownPrefs = () => ({ ...chosenPrefs(), ...(trial?.theme && { theme: trial.theme }) });
  const shownInput = () => ({ ...inputKind(), ...(trial?.kind && { kind: trial.kind }) });
  root.classList.add('guest');
  // A draft stands on a page that already has a title.
  if (trial) fill(root, place); else fill(root, h('div', { class: 'guest-bar' }, icon('blocks'), h('h1', { tabIndex: -1 }, addon.name), h('p', { class: 'grow cut' }, t`by ${about.author}. Not part of Veil.`),
    h('a', { href: '#/settings/addons' }, t('About'))), place);

  /** Say something to the frame, and wait until it has done it. @param {string} say @param {Record<string, unknown>} given @returns {Promise<void>} */
  function tell(say, given) {
    asked += 1;
    const id = asked;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { waiting.delete(id); reject(new VeilError(t`“${addon.name}” does not react.`, 'silent')); }, PATIENCE);
      waiting.set(id, problem => { clearTimeout(timer); waiting.delete(id); if (problem === undefined) resolve(); else reject(new VeilError(problem, 'page')); });
      if (live) live.port.postMessage({ say, id, given }); else waiting.get(id)?.();
    });
  }
  /** @param {string} say @param {Record<string, unknown>} [given] */
  const mention = (say, given = {}) => live?.port.postMessage({ say, given });

  function close() {
    if (!live) return;
    live.stops.forEach(stop => stop());
    live.port.close();
    live.frame.remove();
    live = null;
    for (const done of [...waiting.values()]) done();
    if (opening.read() === addon.id) opening.clear();
  }

  /** Say calmly that the page does not work, and offer to get rid of it. @param {string} text @param {string} path @param {string} [detail] what its author may want to know */
  function refuse(text, path, detail) {
    close();
    fill(place, h('div', { class: 'stack fill guest-notice' }, emptyState({ icon: 'triangle-exclamation-point', title: t`“${addon.name}” could not be opened`, text: t`${text} The rest of Veil is not affected.`,
      action: { label: t('Try again'), run: () => { void open(path).catch(error => refuseFor(error, path)); } } }),
    !trial && h('div', { class: 'row guest-choice' }, button({ label: t('Switch this addon off'), onClick: async () => { try { await (shell.list().person.owner ? api('/api/community/block', { addon: addon.id }) : api('/api/addons/switch', { addon: addon.id, enabled: false })); } catch (error) { toast(explain(error), { problem: true }); } } })),
    detail && h('details', { class: 'guest-detail' }, h('summary', {}, t('Technical details')), h('p', { class: 'small any-name' }, detail.slice(0, 300)))));
  }

  /** What a page says about its own mistakes is for its author. @param {unknown} error @param {string} path */
  function refuseFor(error, path) {
    if (error instanceof VeilError && error.code === 'page') refuse(t('Something in it is not working. An update of the addon may help.'), path, error.message);
    else refuse(explain(error), path);
  }

  /** Only one dialog at a time, so that a page cannot flood the screen. @template T @param {() => Promise<T>} show @returns {Promise<T>} */
  async function trusted(show) {
    if (dialogOpen) throw new VeilError(t('Another question is open already.'), '');
    dialogOpen = true;
    try { return await show(); } finally { dialogOpen = false; }
  }

  /** @param {unknown} id */
  const ownJob = id => {
    const job = jobs.get(String(id));
    if (!job || job.addon !== addon.id) throw new VeilError(t('This task is no longer available.'), '');
    return job;
  };

  /** Let the user choose files in Veil's own dialog. Only then the addon learns their names. @param {string[]} kinds @param {string[]} endings @param {number} most */
  async function chooseFiles(kinds, endings, most) {
    /** @type {InputFile[]} */
    let chosen = [];
    let agreed = false;
    const use = button({ label: t`Hand to ${addon.name}`, kind: 'primary', disabled: true, onClick: () => { agreed = true; dialog.close(); } });
    const field = fileField({ kinds, endings, most, changed: files => { chosen = files; use.disabled = !files.length; } });
    const dialog = openDialog({ title: most === 1 ? t('Choose a file') : t('Choose files'), content: [h('p', { class: 'soft' }, t`“${addon.name}” can read what you hand to it, and nothing else.`), field.element, h('div', { class: 'dialog-actions sticky' }, use)] });
    dialog.body.classList.add('fill');
    await field.load();
    /** @type {HTMLElement | null} */ (field.element.querySelector('button'))?.focus();
    await dialog.closed;
    return agreed && chosen.length ? (await api(`${base}give`, { refs: chosen.map(file => file.ref) })).files : [];
  }

  /** The values of the settings for the page. It learns whether a service or a folder was chosen, but not which one. */
  const seen = () => Object.fromEntries(Object.entries(addon.values).map(([name, value]) => [name, OUTSIDE.includes(addon.settings.find(setting => setting.name === name)?.kind || '') ? (Array.isArray(value) ? value.length > 0 : Boolean(value)) : value]));

  async function changeSettings() {
    let saved = false;
    const dialog = openDialog({ title: t`${addon.name} settings`, content: [settingsForm({ settings: addon.settings, values: addon.values, save: async values => {
      addon.values = (await api('/api/settings', { addon: addon.id, values })).values;
      saved = true;
      dialog.close();
    } })] });
    dialog.body.classList.add('fill');
    await dialog.closed;
    return { saved, values: seen() };
  }

  /** Ask what to do with a file that the page made. @param {string} name @param {string} kind @param {unknown} content */
  async function shareMade(name, kind, content) {
    const made = typeof content === 'string' ? new Blob([content]) : content;
    if (!(made instanceof Blob) || made.size > MOST_SAVED) throw new VeilError(t('This file is too large to hand over.'), '');
    // The ending decides what other addons do with the file, so it has to be true.
    if (!SHARED.includes(kind) || !fits({ kind, name }, [kind], ENDINGS[kind])) throw new VeilError(t`“${name}” is no file of the kind “${kind.slice(0, 20)}”.`, '');
    return shareFile({ name, kind, content: made }, { addons: shell.addons(), self: addon.id, open: shell.open, note: t`“${addon.name}” made “${name}”. Only use it if you expected it.` });
  }

  /** @param {string} url */
  async function openLink(url) {
    let address = null;
    try { address = new URL(url); } catch { /* Said below. */ }
    if (!address || !['https:', 'http:'].includes(address.protocol)) throw new VeilError(t('This is no address of a website.'), '');
    const dialog = openDialog({ title: t('Open this website?'), content: [h('p', {}, t`“${addon.name}” would like to open a website in a new tab.`), h('p', { class: 'any-name' }, address.href.slice(0, 500)),
      h('div', { class: 'dialog-actions' }, button({ label: t('Cancel'), first: true, onClick: () => dialog.close() }),
        h('a', { class: 'button primary', href: address.href, target: '_blank', rel: 'noopener noreferrer', on: { click: () => dialog.close() } }, t('Open')))] });
    await dialog.closed;
  }

  /** Everything that a page may ask for. @type {Record<string, (given: any) => unknown>} */
  const allowed = {
    ...guestReach({ addon, base, shell, trusted }),
    run: ({ name, data }) => api(`${base}run`, { name, data }),
    task: async ({ name, data, files, title, seconds }) => { const { job } = await api(`${base}task`, { name, data, files, title, seconds }); noteJob(job); return { job }; },
    service: ({ service, given }) => api(`${base}ask`, { service, given }),
    'jobs.stop': async ({ id }) => { await api('/api/jobs/cancel', { id: ownJob(id).id }); return {}; },
    'jobs.download': ({ id }) => { const job = ownJob(id); if (job.file) downloadJob(job); },
    'jobs.keep': ({ id }) => { const job = ownJob(id); return trusted(() => keepJob(base, job)); },
    'files.choose': ({ kinds, endings, most }) => trusted(() => chooseFiles(words(kinds), words(endings), Math.max(1, Math.min(100, Number(most) || 1)))),
    'library.add': async ({ name, content }) => {
      if (!(content instanceof Blob)) throw new VeilError(t('Give this file as a Blob.'), '');
      const { ok: _, ...file } = await upload(`${base}library?name=${encodeURIComponent(String(name).slice(0, 150))}`, content, () => {}, new AbortController().signal);
      return file;
    },
    'library.open': async ({ id }) => {
      const { answer } = await api(`${base}ask`, { service: 'library.about', given: { id: String(id) } });
      if (answer.size > MOST_OPENED) throw new VeilError(t`“${answer.name}” is too large to open as a whole. Read it in parts.`, '');
      return apiBlob(`${base}library/${answer.id}`);
    },
    'library.save': ({ id }) => trusted(async () => {
      const { answer } = await api(`${base}ask`, { service: 'library.about', given: { id: String(id) } });
      const agreed = await ask({ title: t`Save “${answer.name}”?`, text: t`“${addon.name}” keeps this file. Only save it if you expected it.`, confirm: t('Save') });
      if (agreed) download(`${base}library/${answer.id}`, answer.name);
      return agreed;
    }),
    'text.copy': async ({ text }) => {
      // Otherwise an addon could change what somebody has copied, for example the number of an account.
      if (!navigator.userActivation?.isActive) throw new VeilError(t('Copying needs a press on a button.'), '');
      if (typeof text !== 'string' || text.length > MOST_COPIED) throw new VeilError(t('This text is too long to copy.'), '');
      await navigator.clipboard.writeText(text);
    },
    'file.save': ({ name, content }) => trusted(async () => {
      const size = typeof content === 'string' ? content.length : content instanceof Blob ? content.size : Infinity;
      if (size > MOST_SAVED) throw new VeilError(t('This file is too large to save.'), '');
      const title = String(name).slice(0, 150);
      const agreed = await ask({ title: t`Save “${title}”?`, text: t`“${addon.name}” made this file. Only save it if you expected it.`, confirm: t('Save') });
      if (agreed) saveFile(title, content);
      return agreed;
    }),
    'file.share': ({ name, kind, content }) => trusted(() => shareMade(String(name).slice(0, 150), String(kind), content)),
    'sharing.choose': ({ id }) => trusted(async () => {
      // The title comes from the server, so that the dialog names what the others really get.
      const { answer } = await api(`${base}ask`, { service: 'sharing.list', given: {} });
      const item = answer.find((/** @type {{ id: string }} */ one) => one.id === String(id));
      if (!item) throw new VeilError(t('This is no longer available.'), '');
      const { shareDialog } = await import('./shares.js');
      await shareDialog({ addon: addon.id, kind: 'item', item: item.id, title: item.title });
    }),
    'settings.open': () => trusted(changeSettings),
    'settings.save': async ({ values }) => {
      // Where the files of the owner go is a decision of the owner.
      if (addon.settings.some(({ kind, name }) => OUTSIDE.includes(kind) && Object.hasOwn(Object(values), name))) throw new VeilError(t('Only you can choose services and folders, in the settings of the addon.'), '');
      addon.values = (await api('/api/settings', { addon: addon.id, values })).values;
      return { values: seen() };
    },
    link: ({ url }) => trusted(() => openLink(String(url))),
    go: ({ path }) => { if (trial) { const next = String(path || '').slice(0, 500); trial.moved?.(next); void tell('show', { path: next }).catch(() => {}); return; } location.hash = `#/${addon.id}${path ? `/${String(path).slice(0, 500).split('/').map(encodeURIComponent).join('/')}` : ''}`; },
    back: () => shell.back(),
    tab: ({ step }) => shell.switchTab(step === -1 ? -1 : 1),
    menu: () => { if (!trial) location.hash = '#/settings'; },
    search: () => { if (live && document.activeElement === live.frame) shell.search(); },
    leave: ({ direction }) => { if (live && document.activeElement === live.frame && DIRECTIONS.includes(direction)) moveFocus(direction); },
    input: ({ kind }) => { if (KINDS.includes(kind)) setInputKind(kind); },
  };

  /** @param {MessageEvent} event @param {MessagePort} port @param {(problem?: string) => void} opened */
  async function hear({ data }, port, opened) {
    if (!data || typeof data !== 'object') return;
    if (typeof data.done === 'number') { waiting.get(data.done)?.(data.problem === undefined ? undefined : String(data.problem)); return; }
    if (typeof data.id !== 'number') return;
    if (data.ask === 'ready') { opened(); return; }
    if (data.ask === 'failed') { trial?.heard?.({ ask: 'failed', given: {}, problem: String(data.given?.text).slice(0, 300), took: 0 }); opened(String(data.given?.text).slice(0, 300)); return; }
    /** @type {Record<string, unknown>} */
    let answer;
    const since = performance.now();
    busy += 1;
    try {
      if (busy > MAX_WAITING) throw new VeilError(t('Too many questions at once.'), 'busy');
      if (!Object.hasOwn(allowed, data.ask)) throw new VeilError(t('Veil does not know this question.'), '');
      const work = async () => allowed[data.ask](data.given && typeof data.given === 'object' ? data.given : {});
      answer = { answer: data.id, value: await (trial?.ask && ASKS_SERVER.includes(data.ask) ? trial.ask(work) : work()) };
    } catch (error) { answer = { answer: data.id, problem: explain(error), code: error instanceof VeilError ? error.code : '' }; } finally { busy -= 1; }
    trial?.heard?.({ ask: String(data.ask), given: data.given, problem: answer.problem === undefined ? '' : String(answer.problem), took: performance.now() - since });
    if (live?.port === port) port.postMessage(answer);
  }

  /** @param {string} path */
  async function open(path) {
    close();
    const setup = about.needs.length ? await setupCard({ programs: about.needs, reason: t`“${addon.name}” brings a program. Veil runs it in a sandbox: it can only do what you confirmed when you installed it.`, ready: () => { void open(path).catch(error => refuseFor(error, path)); } }) : null;
    if (setup) { fill(place, h('div', { class: 'guest-notice' }, setup)); return; }
    const frame = h('iframe', { class: 'guest-frame', title: t`${addon.name}, an addon by ${about.author}`, tabIndex: 0, data: { first: '' } });
    // Before the address, or the first page would load without it.
    frame.setAttribute('sandbox', 'allow-scripts');
    frame.setAttribute('referrerpolicy', 'no-referrer');
    const { port1, port2 } = new MessageChannel();
    let loads = 0;
    opening.note(addon.id);
    /** @type {Promise<void>} */
    const ready = new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new VeilError(t('Its page does not answer.'), 'silent')), PATIENCE);
      port1.onmessage = event => { void hear(event, port1, problem => { clearTimeout(timer); if (problem === undefined) resolve(); else reject(new VeilError(problem, 'page')); }); };
      frame.addEventListener('load', () => {
        loads += 1;
        if (loads > 1) { refuse(t('Its page tried to leave its place.'), path); return; }
        const own = [...jobs.values()].filter(job => job.addon === addon.id);
        // The frame has no origin that could be named here. Only this window can receive the message.
        frame.contentWindow?.postMessage({ addon: { id: addon.id, name: addon.name, description: addon.description, icon: addon.icon, author: about.author, version: about.version, values: seen(), pad_actions: about.pad_actions, listens: about.listens && canSpeak() },
          entry: about.entry, has_style: about.has_style, path, prefs: shownPrefs(), ...shownInput(), jobs: own }, '*', [port2]);
      });
    });
    const sayPrefs = () => mention('prefs', shownPrefs());
    const sayInput = () => mention('input', shownInput());
    // A browser that froze cannot say goodbye, so whoever can has only left early.
    const leaving = () => { if (opening.read() === addon.id) opening.clear(); };
    document.addEventListener('veil:prefs', sayPrefs);
    document.addEventListener('veil:input', sayInput);
    addEventListener('pagehide', leaving);
    /** @type {Map<string, import('../kit/events.js').Job>} */
    const told = new Map(jobs);
    live = { frame, port: port1, stops: [
      () => frames.delete(frame), () => removeEventListener('pagehide', leaving),
      () => document.removeEventListener('veil:prefs', sayPrefs), () => document.removeEventListener('veil:input', sayInput),
      onNews(`addon:${addon.id}`, data => mention('changed', { data })), onNews('missed', () => mention('changed')),
      onNews('jobs', () => {
        const fresh = [...jobs.values()].filter(job => job.addon === addon.id && told.get(job.id) !== job);
        fresh.forEach(job => told.set(job.id, job));
        if (fresh.length) mention('jobs', { jobs: fresh });
      }),
    ] };
    // The buttons of a gamepad only arrive out here.
    onAction(frame, detail => { mention('action', detail); return true; });
    frames.set(frame, gesture => mention('pointer', gesture));
    frame.addEventListener('focus', () => { if (['keyboard', 'gamepad'].includes(document.documentElement.dataset.input || '')) mention('enter'); });
    frame.src = `/guests/${about.token}/`;
    fill(place, frame);
    await ready;
    frame.classList.add('open');
    if (live?.frame === frame && opening.read() === addon.id) setTimeout(() => { if (opening.read() === addon.id) opening.clear(); }, 2000);
  }

  return {
    show: async path => {
      try {
        if (live) { await tell('show', { path }); return; }
        if (opening.read() === addon.id) { opening.clear(); refuse(t('The last time, its page did not finish opening.'), path); return; }
        await open(path);
      } catch (error) { refuseFor(error, path); }
    },
    hide: () => { close(); fill(place); },
    receive: files => {
      api(`${base}give`, { refs: files.map(file => file.ref) }).then(reply => tell('receive', { files: reply.files }))
        .then(() => { if (live) focusElement(live.frame); }).catch(error => toast(error instanceof VeilError && error.code === 'page' ? t`“${addon.name}” could not open these files.` : explain(error), { problem: true }));
    },
    receiveLink: url => {
      tell('link', { url }).then(() => { if (live) focusElement(live.frame); }).catch(error => toast(error instanceof VeilError && error.code === 'page' ? t`“${addon.name}” could not open this address.` : explain(error), { problem: true }));
    },
    settingsChanged: () => {}, // The page learns them when it opens.
    end: close,
  };
}
