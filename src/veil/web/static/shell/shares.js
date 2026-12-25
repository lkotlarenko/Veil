/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What people who use this Veil show each other. One page shows every kind of thing, because each addon
// describes what it shares in the same words, see core/sharing.py.

import { sizeText } from '../components/job-card.js';
import { chooseReceiver, placesFor, receivers } from '../components/send-to.js';
import { dayField, timeField } from '../components/when-fields.js';
import { api } from '../kit/api.js';
import { attempt } from '../kit/attempt.js';
import { ask, emptyState, openDialog, showLoading, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { isFinished, jobs, noteJob, onNews } from '../kit/events.js';
import { choiceField, switchField, textField } from '../kit/form.js';
import { KIND_ICONS } from '../kit/grid.js';
import { LOCALE, many, t } from '../kit/i18n.js';
import { markdown } from '../kit/markdown.js';
import { openViewer } from '../kit/viewer.js';
import { avatar } from './person.js';
import { section } from './settings-parts.js';

/** @typedef {import('./settings-addons.js').AddonList} AddonList */
/** @typedef {import('./settings-addons.js').Person} Person */
/** @typedef {'read' | 'copy' | 'change'} Mode */
/** @typedef {{ id: string, addon: string, kind: string, item: string, title: string, mode: Mode, accepted: boolean, created: number, who: Person }} Share */
/** @typedef {{ got: Share[], given: Share[], people: Person[] }} Shares */
/** @typedef {{ id: string, name: string, kind: string, size: number, small: boolean, inside: boolean }} SharedFile */
/** @typedef {{ name: string, label: string, value: any, kind: 'text' | 'long' | 'day' | 'time' | 'switch', most: number }} Field */
/** @typedef {{ share: Share, title: string, detail: string, text: string, facts: [string, string][], pairs: [string, string][], more: number, files: SharedFile[], whole: boolean, fields: Field[], version: string }} Item */
/** @typedef {{ list: () => AddonList, open: (id: string, files: import('../components/send-to.js').InputFile[]) => void }} Shell */

/** @type {Record<Mode, string>} */
const MODES = { read: t('Only look'), copy: t('Look and copy'), change: t('Change together') };
const VISUAL = ['image', 'video'];

/** @param {number} time */
const dayOf = time => new Date(time * 1000).toLocaleDateString(LOCALE, { day: 'numeric', month: 'short', year: 'numeric' });

/** @param {AddonList} list @param {string} id */
const nameOf = (list, id) => list.all.find(addon => addon.id === id)?.name || id;
/** @param {AddonList} list @param {string} id */
const signOf = (list, id) => list.addons.find(addon => addon.id === id)?.icon || 'share-2';

/**
 * Choose who gets something, and what they may do with it.
 * @param {{ addon: string, kind: string, item: string | number, title: string }} what
 */
export async function shareDialog({ addon, kind, item, title }) {
  const about = { addon, kind, item: String(item) };
  /** @type {{ people: Person[], modes: Mode[], given: Share[] }} */
  const { people, modes, given } = await api(`/api/shares/of?${new URLSearchParams(about)}`);
  /** @type {Map<string, Mode | ''>} */
  const wanted = new Map(people.map(({ id }) => [id, given.find(share => share.who.id === id)?.mode || '']));
  const problem = h('p', { class: 'problem', role: 'alert' });
  const save = button({ label: t('Save'), kind: 'primary', onClick: async () => {
    try {
      await api('/api/shares/give', { ...about, people: Object.fromEntries(wanted) });
      toast([...wanted.values()].some(Boolean) ? t('Shared. The others see it as soon as they accept it.') : t('Nobody else sees it any more.'));
      dialog.close();
    } catch (error) { fill(problem, explain(error)); }
  } });
  const rows = people.map(person => {
    const share = given.find(one => one.who.id === person.id);
    const field = choiceField({ label: t`${person.name} may`, options: [/** @type {[string, string]} */ (['', t('Not see it')]), ...modes.map(mode => /** @type {[string, string]} */ ([mode, MODES[mode]]))], value: wanted.get(person.id) || '', onChange: mode => { wanted.set(person.id, /** @type {Mode | ''} */ (mode)); } });
    return h('li', {}, avatar(person), h('div', { class: 'grow stack stack-tight fill' }, field, share && !share.accepted && h('p', { class: 'soft small' }, t`${person.name} has not accepted it yet.`)));
  });
  const dialog = openDialog({ title: t`Share “${title}”`, content: people.length ? [
    h('p', { class: 'soft' }, t('It stays yours, and you can take it back at any time. Whoever may look at something can also remember or photograph it.')),
    h('ul', { class: 'list' }, rows), problem,
    h('div', { class: 'dialog-actions' }, button({ label: t('Cancel'), onClick: () => dialog.close() }), save)]
    : [h('p', {}, t('Nobody else uses this Veil yet. The owner can add people in the settings under “Users”.'))] });
  await dialog.closed;
}

/** Say yes or no to something. @param {Share} share @param {(shares: Shares) => void} show @param {AddonList} list */
function offer(share, show, list) {
  const answer = (/** @type {boolean} */ accept) => attempt(async () => {
    show(await api('/api/shares/answer', { id: share.id, accept }));
    if (accept) location.hash = `#/shared/${share.id}`;
  });
  return h('li', { class: 'offer', data: { share: share.id } }, avatar(share.who), h('div', { class: 'grow' }, h('p', { class: 'any-name' }, t`${share.who.name} shares “${share.title}”`),
    h('p', { class: 'soft small' }, `${nameOf(list, share.addon)} · ${MODES[share.mode]}`)),
  h('div', { class: 'row' }, button({ label: t('Accept'), kind: 'primary', onClick: () => { void answer(true); } }), button({ label: t('No, thanks'), onClick: () => { void answer(false); } })));
}

/** What waits for an answer, for the homepage. @param {() => AddonList} list */
export function offersNotice(list) {
  const element = h('section', { class: 'card offers', 'aria-label': t('Shared with you'), hidden: true });
  /** @param {Shares} shares */
  const show = ({ got }) => {
    const waiting = got.filter(share => !share.accepted);
    element.hidden = !waiting.length;
    fill(element, h('ul', { class: 'list fill' }, waiting.slice(0, 3).map(share => offer(share, show, list()))), waiting.length > 3 && h('a', { class: 'button', href: '#/shared' }, t`Show all ${waiting.length}`));
  };
  const load = async () => { show(await api('/api/shares')); };
  load().catch(() => {});
  const stop = onNews('shares', () => { load().catch(() => {}); });
  return { element, stop };
}

/** A card over the whole width. @param {Parameters<typeof section>} content */
const wide = (...content) => { const card = section(...content); card.classList.add('fill'); return card; };

/** Everything that somebody got or gave. @param {Shell} shell */
function overview({ list }) {
  const [waiting, got, given] = [0, 1, 2].map(() => h('div', { class: 'stack fill' }));
  let known = '';
  const inside = h('div', { class: 'stack fill' });
  /** @param {Share} share */
  const mine = share => h('li', {}, icon(signOf(list(), share.addon)), h('div', { class: 'grow' }, h('p', { class: 'any-name' }, share.title),
    h('p', { class: 'soft small' }, [t`For ${share.who.name}`, MODES[share.mode], share.accepted ? '' : t('not accepted yet')].filter(Boolean).join(' · '))),
  button({ label: t`Stop sharing “${share.title}” with ${share.who.name}`, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { void attempt(async () => { show(await api('/api/shares/end', { id: share.id })); toast(t`${share.who.name} does not see it any more.`); }); } }));
  /** @param {Share} share */
  const theirs = share => h('li', {}, icon(signOf(list(), share.addon)), h('a', { class: 'grow', href: `#/shared/${share.id}` }, h('p', { class: 'any-name' }, share.title),
    h('p', { class: 'soft small' }, [t`From ${share.who.name}`, MODES[share.mode], dayOf(share.created)].join(' · '))), icon('chevron-right'));
  /** @param {Shares} shares */
  const show = shares => {
    const news = JSON.stringify(shares);
    if (news === known) return;
    known = news;
    const focused = inside.contains(document.activeElement) && document.activeElement !== document.body;
    const [open, accepted] = [shares.got.filter(share => !share.accepted), shares.got.filter(share => share.accepted)];
    waiting.hidden = !open.length;
    fill(waiting, wide(t('Waiting for you'), 'inbox', h('ul', { class: 'list' }, open.map(share => offer(share, show, list())))));
    fill(got, wide(t('Shared with you'), 'users', accepted.length ? h('ul', { class: 'list things' }, accepted.map(theirs)) : h('p', { class: 'soft' }, t('Nothing yet. What others share with you appears here.'))));
    fill(given, wide(t('Shared by you'), 'share-2', shares.given.length ? h('ul', { class: 'list' }, shares.given.map(mine)) : h('p', { class: 'soft' }, t('Nothing yet. Look for “Share with somebody” at a note, an album, a file in Drop, a deck of cards or an event.'))));
    if (focused) /** @type {HTMLElement | null} */ (inside.querySelector('a, button'))?.focus();
  };
  fill(inside, waiting, got, given);
  const load = async () => { show(await api('/api/shares')); };
  void attempt(load);
  const stop = onNews('shares', () => { load().catch(() => {}); });
  return { element: h('div', { class: 'tool' }, h('h1', { tabIndex: -1 }, t('Shared things')), h('p', { class: 'soft' }, t('Everybody only sees what somebody shared with them on purpose.')), inside), stop };
}

/** Copy a note, a deck or an event. The answer comes when it is done. @param {string} id @param {AddonList} list */
async function keepCopy(id, list) {
  const { job } = await api('/api/shared/keep', { id });
  noteJob(job);
  const stop = onNews(`job:${job.id}`, () => finish());
  const finish = () => {
    const now = jobs.get(job.id) || job;
    if (!isFinished(now)) return;
    stop();
    if (now.state !== 'succeeded') { if (now.state === 'failed') toast(now.error, { problem: true }); return; }
    const { addon, path } = now.result;
    toast(t`Copied to your ${nameOf(list, addon)}.`, { action: { label: t('Open'), run: () => { location.hash = `#/${addon}/${path}`; } } });
  };
  queueMicrotask(finish);
}

/** One shared thing. @param {Shell} shell @param {string} id */
function onePage(shell, id) {
  const { list } = shell;
  const place = h('div', { class: 'stack fill' });
  let known = '';
  let editing = false;
  let over = false;
  /** @param {SharedFile} file @param {Record<string, string>} [more] */
  const address = (file, more = {}) => `/api/shared/${id}/file?${new URLSearchParams({ name: file.id, ...more })}`;
  const gone = (/** @type {unknown} */ error) => fill(place, emptyState({ page: true, icon: 'share-2', title: t('This cannot be shown'), text: explain(error), action: { label: t('All shared things'), run: () => { location.hash = '#/shared'; } } }));

  /** @param {SharedFile[]} files @param {boolean} mayCopy */
  const filesOf = (files, mayCopy) => {
    const shown = files.filter(file => !file.inside);
    const visual = shown.filter(file => VISUAL.includes(file.kind));
    const other = shown.filter(file => !VISUAL.includes(file.kind));
    const refs = shown.map(({ id: file, name, kind, size }) => ({ ref: `shared:${id}/${file}`, name, kind, size, thumb: '' }));
    const send = async (/** @type {typeof refs} */ some) => {
      const chosen = await chooseReceiver(receivers(shell.list().addons, some), some, await placesFor(some, { self: '', inside: t('Shared things') }));
      if (chosen) shell.open(chosen.id, some);
    };
    const open = (/** @type {number} */ at) => openViewer({ count: () => visual.length, item: index => ({ name: visual[index].name, sources: [{ url: address(visual[index]), kind: visual[index].kind }], download: mayCopy ? address(visual[index], { download: '1' }) : undefined }) }, at);
    return shown.length > 0 && [
      visual.length > 0 && h('div', { class: 'pick-grid' }, visual.map((file, at) => h('button', { type: 'button', class: 'pick', 'aria-label': file.name, title: file.name, on: { click: () => { void open(at); } } },
        h('span', { class: 'thumb' }, icon(KIND_ICONS[file.kind] || 'file'), file.small && h('img', { class: 'private', src: address(file, { small: '1' }), alt: '', loading: 'lazy', on: { error: (/** @type {Event} */ event) => /** @type {Element} */ (event.target).remove() } })), h('span', { class: 'cut small' }, file.name)))),
      other.length > 0 && h('ul', { class: 'list' }, other.map(file => h('li', {}, icon(KIND_ICONS[file.kind] || 'file'), h('div', { class: 'grow' }, h('p', { class: 'any-name' }, file.name), h('p', { class: 'soft small' }, sizeText(file.size)),
        file.kind === 'audio' && h('audio', { controls: true, preload: 'none', src: address(file) })),
      mayCopy && h('a', { class: 'button icon-only', href: address(file, { download: '1' }), download: file.name, 'aria-label': t`Download ${file.name}`, title: t('Download') }, icon('download'))))),
      mayCopy && h('div', {}, button({ label: shown.length === 1 ? t('Use this file') : t('Use these files'), icon: 'folder-down', onClick: () => { void attempt(() => send(refs)); } }))];
  };

  /** @param {Item} item */
  const editor = item => {
    const problem = h('p', { class: 'problem', role: 'alert' });
    const fields = item.fields.map(field => {
      if (field.kind === 'switch') { const { element, input } = switchField({ label: field.label, checked: field.value }); return { field, element, read: () => input.checked }; }
      if (field.kind === 'day') { const made = dayField({ label: field.label, value: field.value, today: field.value, clear: t('No day') }); return { field, element: made.element, read: made.read }; }
      if (field.kind === 'time') { const made = timeField({ label: field.label, value: field.value }); return { field, element: made.element, read: made.read }; }
      const { element, input } = textField({ label: field.label, value: field.value, multiline: field.kind === 'long', rows: field.kind === 'long' ? 14 : undefined, maxLength: field.most, autocapitalize: 'sentences', spellcheck: true });
      return { field, element, read: () => input.value };
    });
    const close = () => { editing = false; known = ''; void load(); };
    return h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {Event} */ event) => {
      event.preventDefault();
      fill(problem);
      try {
        await api('/api/shared/change', { id, version: item.version, values: Object.fromEntries(fields.map(({ field, read }) => [field.name, read()])) });
        toast(t('Saved.'));
        close();
      } catch (error) { fill(problem, explain(error)); }
    } } }, fields.map(({ element }) => element), problem, h('div', { class: 'row' }, button({ label: t('Save'), type: 'submit', kind: 'primary' }), button({ label: t('Cancel'), onClick: close })));
  };

  /** @param {Item} item */
  const show = item => {
    const news = JSON.stringify(item);
    if (editing || news === known) return;
    known = news;
    const { share, files } = item;
    const mayCopy = share.mode !== 'read';
    const act = document.activeElement !== document.body && place.contains(document.activeElement);
    /** @param {string} file @param {string} name */
    const inText = (file, name) => { const found = files.find(one => one.id === file); return found ? h('img', { class: 'private', src: address(found), alt: name, loading: 'lazy' }) : h('span', { class: 'soft' }, name); };
    /** @param {string} file @param {string} name */
    const heard = (file, name) => { const found = files.find(one => one.id === file); return found ? h('audio', { controls: true, preload: 'none', src: address(found), 'aria-label': name }) : h('span', { class: 'soft' }, name); };
    const body = h('div', { class: 'stack fill' }, item.text && markdown(item.text, { picture: inText, sound: heard }),
      item.facts.length > 0 && h('dl', { class: 'facts' }, item.facts.flatMap(([label, value]) => [h('dt', {}, label), h('dd', {}, value)])),
      item.pairs.length > 0 && h('dl', { class: 'facts' }, item.pairs.flatMap(([front, back]) => [h('dt', {}, front), h('dd', {}, back)])),
      filesOf(files, mayCopy), item.more > 0 && h('p', { class: 'soft' }, t`And ${many(item.more, '{n} more', '{n} more')}.`));
    const actions = h('div', { class: 'row' },
      item.fields.length > 0 && button({ label: t('Edit'), icon: 'pencil', kind: 'primary', onClick: () => { editing = true; fill(content, editor(item)); actions.hidden = true; /** @type {HTMLElement | null} */ (content.querySelector('input, textarea, button'))?.focus(); } }),
      item.whole && button({ label: t('Keep a copy'), icon: 'copy', onClick: () => { void attempt(() => keepCopy(id, list())); } }),
      button({ label: t('Remove from my list'), icon: 'x', onClick: () => { void attempt(async () => {
        if (!await ask({ title: t`Remove “${item.title}”?`, text: t`It stays with ${share.who.name}, who can share it with you again.`, confirm: t('Remove') })) return;
        await api('/api/shares/answer', { id, accept: false });
        location.hash = '#/shared';
      }); } }));
    const content = h('section', { class: 'card' }, body);
    fill(place, h('div', { class: 'stack stack-tight' }, h('h1', { tabIndex: -1, class: 'any-name' }, item.title), h('div', { class: 'whose' }, avatar(share.who), h('p', { class: 'soft' }, [t`From ${share.who.name}`, nameOf(list(), share.addon), MODES[share.mode], item.detail].filter(Boolean).join(' · ')))), actions, content);
    if (act) actions.querySelector('button')?.focus();
  };
  const load = async () => { try { const item = await api(`/api/shared/${id}`); if (!over) show(item); } catch (error) { if (!over && !editing) gone(error); } };
  showLoading(place);
  void load();
  const stops = [onNews('shares', about => { const which = /** @type {{ id?: string }} */ (about || {}).id; if (!which || which === id) void load(); }), onNews('missed', () => { void load(); })];
  return { element: h('div', { class: 'tool' }, h('div', {}, h('a', { class: 'button quiet', href: '#/shared' }, icon('arrow-left'), t('Shared things'))), place), stop: () => { over = true; stops.forEach(stop => stop()); } };
}

/** The page below ``#/shared``. @param {Shell} shell */
export function sharedPage(shell) {
  const element = h('div', { class: 'fill' });
  let path = '-';
  /** @type {{ element: HTMLElement, stop: () => void } | null} */
  let page = null;
  return {
    element,
    /** @param {string} next */
    show: next => {
      if (next === path) return;
      path = next;
      page?.stop();
      page = next ? onePage(shell, next) : overview(shell);
      fill(element, page.element);
    },
    stop: () => page?.stop(),
  };
}
