/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Backups: making one, automatic ones at a service, and restoring.

import { downloadJob, jobCard, jobProblem, sizeText } from '../components/job-card.js';
import { api, upload } from '../kit/api.js';
import { ask, openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { onNews } from '../kit/events.js';
import { choiceField, switchField, textField } from '../kit/form.js';
import { LOCALE, many, sentences, t } from '../kit/i18n.js';
import { attempt, section } from './settings-parts.js';
import { restart } from './upkeep.js';
import { openFiles } from '../kit/open-files.js';

/** @typedef {{ often: string, at: string, service: string, files: string[], encrypted: boolean, keep: number, has_passphrase: boolean }} Plan */
/** @typedef {{ version: string, created: number, encrypted: boolean, size: number, media: number, brought: string[], secrets: boolean, people: number }} About ``people`` is how many others are in it. */
/** @typedef {{ plan: Plan, choices: { often: string[], keep: number[] }, last: number, next: number, problem: string, failures: number, restore: { state: string, about: About, at: number, size: number } }} State */
/** @typedef {{ id: string, addon: string, label: string, large: boolean, count: number, size: number }} Files */
/** @typedef {{ database: number, files: Files[] }} Contents */
/** @typedef {{ name: string, created: number, version: string, files: boolean, encrypted: boolean, own: boolean, size: number }} Snapshot */
/** @typedef {{ id: string, name: string, ready: boolean }} Service */

const OFTEN = /** @type {Record<string, string>} */ ({ off: t('Off'), daily: t('Every day'), three_days: t('Every 3 days'), weekly: t('Every week'), monthly: t('Every month') });
const HIDDEN = t('Keep a copy of the passphrase in a safe place, such as a password manager or on paper. Without it, nobody can open the backup, not even Veil.');
const SEALED = 'veil-sealed-1\n';

/** @param {number} seconds */
const moment = seconds => new Date(seconds * 1000).toLocaleString(LOCALE, { dateStyle: 'medium', timeStyle: 'short' });

/** Which files of addons belong to a backup. @param {Contents} contents @param {string[]} chosen @param {() => void} changed */
function filesField(contents, chosen, changed) {
  const picked = new Set(chosen);
  const fields = contents.files.map(files => switchField({
    label: `${files.addon}: ${files.label.toLowerCase()}`, checked: picked.has(files.id), help: files.count ? `${many(files.count, '{n} file', '{n} files')}, ${sizeText(files.size)}` : t('Nothing yet'),
    onChange: on => { if (on) picked.add(files.id); else picked.delete(files.id); changed(); },
  }).element);
  return { element: h('div', { class: 'stack stack-tight fill', role: 'group', 'aria-label': t('Files of addons') }, fields),
    read: () => contents.files.map(files => files.id).filter(id => picked.has(id)),
    size: () => contents.files.reduce((sum, files) => sum + (picked.has(files.id) ? files.size : 0), contents.database) };
}

/** A new passphrase, typed twice. @param {string} [saved] text if there is one already */
function passphraseField(saved = '') {
  const one = textField({ label: t('Passphrase'), type: 'password', autocomplete: 'new-password', placeholder: saved, help: t('At least 10 characters. A few words are easy to remember.') });
  const two = textField({ label: t('Repeat the passphrase'), type: 'password', autocomplete: 'new-password' });
  return { element: h('div', { class: 'stack fill' }, one.element, two.element, h('p', { class: 'small soft row' }, icon('key-round'), h('span', { class: 'grow' }, HIDDEN))),
    read: () => { if (one.input.value !== two.input.value) { two.input.focus(); throw new Error(t('The two passphrases are not the same.')); } return one.input.value; } };
}

const LEFT_OUT = t('Never part of a backup: the pictures and videos in your folders, files in Drop, temporary files, addons by other people, passwords for Veil itself, and the certificates of this computer.');

/** @param {Contents} contents @param {AddonList} list */
function makeSection(contents, { person: { owner }, household }) {
  return section(t('Make a backup'), 'archive', h('p', { class: 'soft' }, owner ? t('One file with everything that belongs to Veil. Keep it on another drive, and use it if this computer breaks or you get a new one.') : t('One file with everything that you have in Veil, and nothing that belongs to others. Keep it on another drive or device.')),
    owner && household && h('p', { class: 'row' }, icon('users'), h('span', { class: 'grow' }, t('It holds the things of everybody who uses this Veil. If it is not encrypted, anybody who has the file can read all of them.'))), makeForm(contents));
}

/**
 * Choose what a backup holds, make it and save it.
 * @param {Contents} contents @param {() => void} [saved] called after somebody saved it
 */
export function makeForm(contents, saved = () => {}) {
  let encrypted = true;
  const phrase = passphraseField();
  const size = h('p', { class: 'small' });
  const files = filesField(contents, contents.files.filter(item => !item.large).map(item => item.id), () => draw());
  const about = h('p', { class: 'soft small' });
  const area = h('div', { class: 'stack fill' });
  const draw = () => {
    phrase.element.hidden = !encrypted;
    about.textContent = encrypted ? t('Everything, with the passwords and keys of your services and sources. Nobody can read it without the passphrase.')
      : t('Without any password or key. You enter those for services and sources again after a restore. Anybody who has the file can read the rest, such as your notes.');
    size.textContent = t`About ${sizeText(files.size())}: ${sizeText(contents.database)} settings, notes, cards and lists, and ${sizeText(files.size() - contents.database)} files.`;
  };
  const make = async () => {
    const { job } = await api('/api/backup/make', { files: files.read(), encrypted, passphrase: encrypted ? phrase.read() : '' });
    const card = jobCard(job, now => (now.state === 'succeeded'
      ? [h('p', { class: 'row' }, icon('circle-check'), h('span', { class: 'grow' }, t('The backup is ready.'))), h('p', { class: 'soft small' }, t('Save it on another drive or device. Veil deletes its own copy in an hour.')),
        h('div', { class: 'row' }, button({ label: t('Save the backup'), icon: 'download', kind: 'primary', onClick: () => { downloadJob(now); saved(); } }), button({ label: t('Done'), onClick: form }))]
      : jobProblem(now, { label: t('Back'), run: form })));
    fill(area, card.element);
    card.element.querySelector('button')?.focus();
  };
  const form = () => {
    draw();
    fill(area, choiceField({ label: t('Kind of backup'), value: encrypted ? 'full' : 'open', options: [['full', t('Encrypted (recommended)')], ['open', t('Not encrypted')]], onChange: value => { encrypted = value === 'full'; draw(); } }),
      about, files.element, size, phrase.element, h('div', {}, button({ label: t('Make a backup'), icon: 'archive', kind: 'primary', onClick: () => { void attempt(make); } })), h('p', { class: 'soft small' }, LEFT_OUT));
  };
  form();
  return area;
}

/** @param {State} state @param {Contents} contents @param {Service[]} services @param {(state: State) => void} saved */
function planSection(state, contents, services, saved) {
  const { plan } = state;
  if (!services.length) {
    return section(t('Automatic backups'), 'calendar-clock', h('p', { class: 'soft' }, t('Veil can store a backup at a cloud or a device at home by itself. Connect one first.')), h('div', {}, h('a', { class: 'button', href: '#/settings/services' }, icon('cloud'), t('Connect a service'))));
  }
  let { often, encrypted } = plan;
  let service = plan.service || services[0].id;
  let keep = String(plan.keep);
  const files = filesField(contents, plan.files, () => {});
  const phrase = passphraseField(plan.has_passphrase ? t('Saved. Leave it empty to keep it.') : '');
  const at = textField({ label: t('Preferred time'), value: plan.at, maxLength: 5, placeholder: t('Any time'), help: t('Hours and minutes, for example 03:30. Leave it empty if any time is fine. If the computer is off or asleep then, Veil makes the backup when it is back.') });
  const open = h('p', { class: 'problem small' }, t('Whoever can open the files at the service can read your notes and lists. Passwords and keys are never in such a backup.'));
  const details = h('div', { class: 'stack fill' });
  const draw = () => { details.hidden = often === 'off'; phrase.element.hidden = !encrypted; open.hidden = encrypted; };
  const save = async () => {
    const next = await api('/api/backup/plan', { plan: { often, at: at.input.value, service, files: files.read(), encrypted, passphrase: encrypted && often !== 'off' ? phrase.read() : '', keep: Number(keep) } });
    saved(next);
    toast(often === 'off' ? t('Automatic backups are off.') : t('Saved.'));
  };
  fill(details,
    choiceField({ label: t('Where'), value: service, options: services.map(item => [item.id, item.name]), onChange: value => { service = value; } }),
    at.element,
    h('div', { class: 'stack stack-tight fill' }, h('span', { class: 'label' }, t('Settings, notes, cards and lists are always part of it. Also include:')), files.element),
    switchField({ label: t('Encrypt the backups'), help: t('Recommended. Veil keeps the passphrase safely on this computer.'), checked: encrypted, onChange: on => { encrypted = on; draw(); } }).element,
    phrase.element, open,
    choiceField({ label: t('How many to keep'), value: keep, options: state.choices.keep.map(count => [String(count), String(count)]), onChange: value => { keep = value; } }),
    h('p', { class: 'soft small' }, t('Older ones of this computer are deleted after a new one has arrived safely, never before.')));
  draw();
  const now = button({ label: t('Back up to the cloud now'), icon: 'cloud', onClick: () => { void attempt(async () => { await api('/api/backup/send', {}); toast(t('The backup is on its way. You find it under “Tasks”.')); }); } });
  return section(t('Automatic backups'), 'calendar-clock',
    h('p', { class: 'soft' }, t('Veil stores a backup at one of your services by itself. As long as this is off, nothing runs and nothing is sent.')),
    statusText(state),
    choiceField({ label: t('How often'), value: often, options: state.choices.often.map(name => [name, OFTEN[name]]), onChange: value => { often = value; draw(); } }),
    details, h('div', { class: 'row' }, button({ label: t('Save'), about: t('Automatic backups'), kind: 'primary', onClick: () => { void attempt(save); } }), plan.service && now));
}

/** @param {State} state */
function statusText({ last, next, problem, plan }) {
  if (!last && plan.often === 'off') return null;
  return h('div', { class: 'stack stack-tight fill' },
    h('p', { class: 'small' }, h('strong', {}, t('Last backup:')), ' ', last ? moment(last) : t('none yet'), next > 0 && [' · ', h('strong', {}, t('Next:')), ' ', moment(next)]),
    problem && h('p', { class: 'problem small row' }, icon('triangle-exclamation-point'), h('span', { class: 'grow' }, sentences(t('The last try did not work.'), problem, next > 0 && t('Veil tries again by itself.')))));
}

/**
 * Let Veil check a backup, and ask before anything changes.
 * @param {{ about: string, encrypted: boolean, service?: string, name?: string, file?: File }} source
 * @param {() => void} ready
 */
function openRestore({ about, encrypted, service = '', name = '', file }, ready) {
  const stopper = new AbortController();
  const phrase = textField({ label: t('Passphrase of this backup'), type: 'password', autocomplete: 'off', first: true });
  const result = h('div', { class: 'stack fill', role: 'status' });
  let sent = !file;
  const go = button({ label: t('Check the backup'), type: 'submit', kind: 'primary', first: !encrypted });
  const check = async () => {
    go.disabled = true;
    try {
      if (file && !sent) {
        const bar = h('progress', { class: 'progress', max: 1, value: 0, 'aria-label': t('Sending the file') });
        fill(result, h('p', { class: 'soft small' }, t('Sending the file to the computer with Veil…')), bar);
        await upload('/api/backup/file', file, part => { bar.value = part; }, stopper.signal);
        sent = true;
      }
      const { job } = await api('/api/backup/restore', { service, name, passphrase: phrase.input.value });
      const card = jobCard(job, now => {
        go.disabled = false;
        if (now.state === 'succeeded') { dialog.close(); void dialog.closed.then(ready); return []; }
        return [h('p', { class: 'problem' }, now.state === 'failed' ? now.error : t('Stopped. Nothing was changed.'))];
      });
      fill(result, card.element);
    } catch (error) { go.disabled = false; fill(result, h('p', { class: 'problem' }, explain(error))); }
  };
  const dialog = openDialog({ title: t('Restore a backup'), content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); if (!go.disabled) void check(); } } },
    h('p', { class: 'any-name' }, about), encrypted && phrase.element,
    h('p', { class: 'soft small' }, t('First, Veil only checks the backup. Nothing changes until you say so.')), result, h('div', { class: 'dialog-actions' }, button({ label: t('Cancel'), onClick: () => dialog.close() }), go))] });
  void dialog.closed.then(() => stopper.abort());
}

/** @param {Service[]} services @param {() => void} ready */
function restoreSection(services, ready) {
  const input = h('input', { type: 'file', accept: '.veilbackup', hidden: true, 'aria-label': t('Backup file'), on: { change: () => { void attempt(async () => {
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    openRestore({ about: `${file.name}, ${sizeText(file.size)}`, encrypted: await file.slice(0, SEALED.length).text() === SEALED, file }, ready);
  }); } } });
  const list = h('div', { class: 'stack fill' });
  /** @param {Service} service */
  const look = service => attempt(async () => {
    fill(list, h('p', { class: 'row', role: 'status' }, icon('loader-circle', 'spinner'), t`Asking ${service.name}…`));
    try { show(service, (await api(`/api/backup/snapshots?${new URLSearchParams({ service: service.id })}`)).snapshots); } catch (error) { fill(list); throw error; }
  });
  /** @param {Service} service @param {Snapshot[]} snapshots */
  const show = (service, snapshots) => {
    fill(list, h('h3', { tabIndex: -1 }, t`Backups at ${service.name}`), snapshots.length ? h('ul', { class: 'stack stack-tight fill' }, snapshots.map(item => h('li', { class: 'card stack stack-tight fill' },
      h('div', { class: 'row' }, icon(item.encrypted ? 'lock' : 'archive'), h('div', { class: 'grow' }, h('strong', {}, moment(item.created)),
        h('p', { class: 'soft small' }, [t`Veil ${item.version}`, sizeText(item.size), item.encrypted ? t('Encrypted') : t('Not encrypted'), item.files ? t('With files of addons') : t('Settings only'), !item.own && t('From another computer')].filter(Boolean).join(' · ')))),
      h('div', { class: 'row' }, button({ label: t('Restore'), about: moment(item.created), icon: 'refresh-cw', onClick: () => openRestore({ about: t`From ${moment(item.created)}, ${sizeText(item.size)}`, encrypted: item.encrypted, service: service.id, name: item.name }, ready) }),
        h('a', { class: 'button', href: `/api/backup/snapshots/${item.name}?${new URLSearchParams({ service: service.id })}`, download: item.name, 'aria-label': t`Download: ${moment(item.created)}` }, icon('download'), t('Download'))))))
      : h('p', { class: 'soft' }, t('There are no backups of Veil yet.')));
    list.querySelector('h3')?.focus();
  };
  return section(t('Restore'), 'refresh-cw', h('p', { class: 'soft' }, t('Bring back everything as it was at the time of a backup. What Veil knows now is kept for 14 days, so you can go back.')),
    h('div', { class: 'row' }, button({ label: t('Choose a file…'), icon: 'folder-open', onClick: () => { void openFiles(input); } }), services.map(service => button({ label: t`Look at ${service.name}`, icon: 'cloud', disabled: !service.ready, onClick: () => { void look(service); } }))), input, list);
}

/** What happened with the last restore, and what to do now. @param {State} state @param {() => void} reload @param {boolean} owner */
function restoreNotice({ restore }, reload, owner) {
  const { state, about, at, size } = restore;
  if (!state) return null;
  const dismiss = () => attempt(async () => { await api('/api/backup/dismiss', {}); reload(); });
  if (state === 'ready') {
    return section(t('This backup is ready to be restored'), 'circle-check',
      h('p', {}, sentences(t`It is from ${moment(about.created)} and was made by Veil ${about.version}.`, !about.encrypted && t('It has no passwords and keys, so you enter those of your services and sources again.'))),
      h('p', { class: 'soft' }, owner ? t('Veil restarts and then shows everything as it was at that time. If that does not work, it goes back by itself. The password of this computer stays the same. What you changed since the backup is not in it.')
        : t('Your things are then as they were at that time. If that does not work, Veil goes back by itself. Your password stays the same, and nothing changes for anybody else. What you changed since the backup is not in it.')),
      owner && about.people > 0 && h('p', {}, t`It also has the things of ${many(about.people, '{n} other person', '{n} other people')} who used it. People who are new on this computer need a code from you before they can log in.`),
      h('div', { class: 'row' }, button({ label: owner ? t('Restore and restart') : t('Restore'), kind: 'primary', first: true, onClick: () => { void attempt(() => restart('/api/backup/apply')); } }), button({ label: t('Cancel'), onClick: () => { void dismiss(); } })));
  }
  if (state === 'done') {
    return section(t('The backup was restored'), 'circle-check',
      h('p', {}, t`Veil now has the data from ${moment(about.created)}. ${about.encrypted ? '' : t('Enter the passwords and keys of your services and sources again.')}`),
      h('p', { class: 'soft' }, size ? t`The data from before is kept until ${moment(at + 14 * 86400)} and takes up ${sizeText(size)}.` : t`The data from before is kept until ${moment(at + 14 * 86400)}.`),
      h('div', { class: 'row' },
        button({ label: t('Go back to the data from before'), icon: 'undo-2', onClick: () => { void attempt(async () => { if (await ask({ title: t('Go back?'), text: `${owner ? t('Veil restarts with the data from before the restore.') : t('You get the data from before the restore.')} ${t('What you changed since then is lost.')}`, confirm: t('Go back') })) await restart('/api/backup/back'); }); } }),
        button({ label: t('Delete the data from before'), icon: 'trash', kind: 'quiet', onClick: () => { void attempt(async () => { if (await ask({ title: t('Delete the data from before?'), text: t('Then you cannot go back any more.'), confirm: t('Delete') })) await dismiss(); }); } })));
  }
  return section(state === 'failed' ? t('The backup was not restored') : t('Everything is as it was before'), state === 'failed' ? 'triangle-exclamation-point' : 'circle-check',
    h('p', {}, state === 'failed' ? t('Veil did not work with the data of the backup, so it went back by itself. Nothing was lost.') : t('Veil uses the data from before the restore again.')), h('div', {}, button({ label: 'OK', about: t('Restore'), onClick: () => { void dismiss(); } })));
}

/** What this page shows of a service. @param {Service} service */
const place = ({ id, name, ready }) => [id, name, ready];

/** @typedef {import('./settings-addons.js').AddonList} AddonList */
/** @param {AddonList} list */
export function backupPart(list) {
  const { owner } = list.person;
  /** Only the owner has services. @returns {Promise<Service[]>} */
  const loadServices = async () => (owner ? (await api('/api/services')).services.filter((/** @type {{ purpose: string }} */ { purpose }) => purpose === 'storage') : []);
  const element = h('div', { class: 'settings-part' });
  const [notice, make, plan, restore] = [0, 1, 2, 3].map(() => h('div', {}));
  let shown = '';
  /** @type {Contents} */
  let contents = { database: 0, files: [] };
  /** @type {Service[]} */
  let services = [];
  /** @param {State} state */
  const show = state => {
    // Drawing a form again would delete what somebody is typing, so only do that if it says something new.
    const news = JSON.stringify(state.restore);
    if (news !== shown) {
      shown = news;
      fill(notice, restoreNotice(state, () => { void load(); }, owner));
    }
    if (owner && (!plan.contains(document.activeElement) || !plan.firstChild)) fill(plan, planSection(state, contents, services, next => { fill(plan); show(next); }));
  };
  const load = () => attempt(async () => { show(await api('/api/backup')); });
  const ready = async () => { await load(); /** @type {HTMLElement | null} */ (notice.querySelector('button'))?.focus(); };
  const begin = () => attempt(async () => {
    const [state, found, known] = await Promise.all([api('/api/backup'), api('/api/backup/contents'), loadServices()]);
    [contents, services] = [found, known];
    fill(make, makeSection(contents, list));
    fill(restore, restoreSection(services, ready));
    fill(plan);
    show(state);
  });
  /** Another service, but a form that somebody fills in stays. */
  const again = () => attempt(async () => {
    const known = await loadServices();
    if (JSON.stringify(known.map(place)) === JSON.stringify(services.map(place))) return;
    services = known;
    fill(restore, restoreSection(services, ready));
    await load();
  });
  fill(element, notice, make, plan, restore);
  void begin();
  const stops = [onNews('backup', () => { void load(); }), onNews('services', () => { void again(); })];
  return { element, stop: () => stops.forEach(stop => stop()) };
}
