/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The people who share this Veil: who may log in, which folders they may open, and what all of them share.

import { colourField } from '../components/when-fields.js';
import { api } from '../kit/api.js';
import { copyText } from '../kit/clipboard.js';
import { ask, openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { onNews } from '../kit/events.js';
import { choiceField, settingsForm, switchField, textField } from '../kit/form.js';
import { many, t, woven } from '../kit/i18n.js';
import { longList } from '../kit/long-list.js';
import { forgetOthers } from '../kit/memory.js';
import { qrPicture } from './connect.js';
import { avatar } from './person.js';
import { youSection } from './profile.js';
import { attempt, section } from './settings-parts.js';

/** @typedef {{ id: string, name: string, addon: string, addon_name: string, open: boolean, change: boolean }} Folder */
/** @typedef {import('./settings-addons.js').Person & { active: boolean, waiting: boolean, invited: boolean, trouble: string, devices: number, folders: Folder[] }} Profile */
/** @typedef {{ addon: string, name: string, description: string, settings: import('../kit/form.js').Setting[], values: Record<string, any> }} Together */
/** @typedef {{ profiles: Profile[], colours: string[], most: number, together: Together[] }} Users */
/** @typedef {{ profile: import('./settings-addons.js').Person, code: string, hours: number, address: string, link: string, qr: { size: number, path: string } | '' }} Invitation */

const API = '/api/users';

/** What the owner has to know about somebody, in a few words. @param {Profile} profile */
function stateOf({ owner, active, waiting, invited, trouble, devices, folders }) {
  if (trouble) return trouble;
  if (owner) return t('Owner · looks after this Veil');
  if (!active) return t('Switched off · cannot log in');
  if (waiting) return invited ? t('Has not chosen a password yet') : t('Needs a new code to log in');
  const open = folders.filter(folder => folder.open).length;
  return [devices ? t`Logged in on ${many(devices, '{n} device', '{n} devices')}` : t('Not logged in'), open ? many(open, '{n} folder', '{n} folders') : t('No folders')].join(' · ');
}

/** The code for somebody's first login, or for a new password. It is shown only now. @param {Invitation} invitation */
function showInvitation({ profile, code, hours, address, link, qr }) {
  const copy = button({ label: t('Copy the link'), icon: 'copy', onClick: () => { void attempt(async () => { await copyText(link); toast(t('Copied.')); }); } });
  openDialog({ title: t`A code for ${profile.name}`, content: [
    qr ? h('div', { class: 'pairing' }, h('p', {}, t`${profile.name} scans this with the camera of a phone in your Wi-Fi, and chooses a password.`), qrPicture(qr),
      h('p', { class: 'soft' }, woven(t('No camera? Open {0}, choose {1} and enter:'), h('strong', {}, address), profile.name)), h('p', { class: 'code' }, code), copy)
      : h('div', { class: 'pairing' }, h('p', {}, t`${profile.name} opens Veil on this computer, chooses a name and enters this code:`), h('p', { class: 'code' }, code),
        h('p', { class: 'soft' }, t('To let other devices in, switch on “Allow devices on my Wi-Fi” under “Phone & Remote Access”.')), copy),
    h('p', { class: 'soft small' }, t`The code works once and ends after ${hours} hours. Veil does not show it again, but you can always make a new one.`)] });
}

/** A name with a colour. @param {{ title: string, submit: string, name?: string, colour: string, save: (about: { name: string, colour: string }) => Promise<unknown> }} options */
function openAbout({ title, submit, name = '', colour, save }) {
  const field = textField({ label: t('Name'), value: name, maxLength: 40, autocomplete: 'off', first: true, help: t('Everyone who opens the page for logging in sees this name.') });
  const colours = colourField({ label: t('Colour'), value: colour });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const dialog = openDialog({ title, content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {Event} */ event) => {
    event.preventDefault();
    fill(problem);
    try { await save({ name: field.input.value, colour: colours.read() }); dialog.close(); } catch (error) { fill(problem, explain(error)); field.input.focus(); }
  } } }, field.element, colours.element, problem, h('div', { class: 'dialog-actions' }, button({ label: t('Cancel'), onClick: () => dialog.close() }), button({ label: submit, type: 'submit', kind: 'primary' })))] });
}

/** What somebody may do in a folder. @returns {[string, string][]} */
export const rights = () => [['none', t('Closed')], ['read', t('Only look')], ['change', t('Look and change')]];
/** @param {Folder} folder */
export const rightOf = folder => (!folder.open ? 'none' : folder.change ? 'change' : 'read');

/** Which folders of this computer somebody may open. @param {Profile} profile @param {(path: string, data: Record<string, unknown>) => Promise<unknown>} change */
function openFolders(profile, change) {
  const given = new Map(profile.folders.map(folder => [folder.id, rightOf(folder)]));
  const problem = h('p', { class: 'problem', role: 'alert' });
  const save = async () => {
    try {
      await change('folders', { id: profile.id, folders: profile.folders.filter(({ id }) => given.get(id) !== 'none').map(({ id, addon }) => ({ addon, folder: id, change: given.get(id) === 'change' })) });
      toast(t('Saved.'));
      dialog.close();
    } catch (error) { fill(problem, explain(error)); }
  };
  if (!profile.folders.length) {
    openDialog({ title: t`Folders for ${profile.name}`, content: [h('p', {}, t('You have not chosen any folders yet. Add them under “Folders” in the settings first. Then you can open them for other people here.'))] });
    return;
  }
  const rows = longList({ items: profile.folders, text: folder => `${folder.name} ${folder.addon_name}`, row: folder => h('section', { class: 'stack stack-tight fill' }, h('p', { class: 'row' }, icon('folder'), h('span', { class: 'grow cut' }, folder.name), h('span', { class: 'badge' }, folder.addon_name)),
      choiceField({ label: t`${profile.name} may`, options: rights(), value: /** @type {string} */ (given.get(folder.id)), onChange: right => { given.set(folder.id, right); } })) });
  const dialog = openDialog({ title: t`Folders for ${profile.name}`, top: rows.search ? [rows.search] : undefined,
    content: [h('p', { class: 'soft' }, t`${profile.name} only sees what you open here. “Look and change” also allows adding, editing, moving and deleting files.`), rows.element],
    foot: [problem, button({ label: t('Cancel'), onClick: () => dialog.close() }), button({ label: t('Save'), kind: 'primary', onClick: () => { void save(); } })] });
  void rows.start();
  void dialog.closed.then(rows.end);
}

/** Who somebody is, and for the owner also everybody else. @param {import('./home-choices.js').Shell} shell @returns {import('./settings.js').Part} */
export function usersPart(shell) {
  const you = youSection(shell);
  const things = section(t('Shared things'), 'share-2', h('p', { class: 'soft' }, t('Show someone a note, an album, a file in Drop, a deck of cards or an event. Everything else stays yours alone.')),
    h('div', {}, h('a', { class: 'button', href: '#/shared' }, icon('share-2'), t('Open shared things'))));
  if (!shell.list().person.owner) return { element: h('div', { class: 'settings-part' }, you.element, things), show: you.draw };
  const people = h('ul', { class: 'list' });
  const add = button({ label: t('Add a person'), icon: 'plus', kind: 'primary', onClick: () => { void addPerson(); } });
  const full = h('p', { class: 'soft', hidden: true });
  const shared = h('div', { class: 'stack fill' });
  /** @type {Users | null} */
  let state = null;
  let known = '';

  /** @param {string} path @param {Record<string, unknown>} data */
  const change = async (path, data) => { const next = await api(`${API}/${path}`, data); show(next); return next; };

  const addPerson = async () => {
    const used = state?.profiles.map(profile => profile.colour) || [];
    openAbout({ title: t('Add a person'), submit: t('Add'), colour: state?.colours.find(colour => !used.includes(colour)) || 'blue', save: async about => { const { invitation } = await change('create', about); queueMicrotask(() => showInvitation(invitation)); } });
  };

  /** Everything the owner can do for somebody. @param {Profile} profile */
  const manage = profile => {
    const { id, name, active, waiting } = profile;
    /** The dialog ends first, so that the next one comes back to the list. @param {() => void | Promise<unknown>} action */
    const then = action => () => { dialog.close(); void attempt(async () => { await dialog.closed; await action(); }); };
    const dialog = openDialog({ title: name, content: [h('p', { class: 'soft' }, stateOf(profile)), h('div', { class: 'stack fill' },
      active && button({ label: t('Folders'), icon: 'folder', onClick: then(() => openFolders(profile, change)) }),
      button({ label: t('Name and colour'), icon: 'pencil', onClick: then(() => openAbout({ title: t('Name and colour'), submit: t('Save'), name, colour: profile.colour, save: about => change('change', { id, ...about }) })) }),
      active && button({ label: waiting ? t('Show a new code') : t('New password'), icon: 'key-round', onClick: then(async () => {
        if (waiting || await ask({ title: t`A new password for ${name}?`, text: t`The old password stops working immediately, and all devices of ${name} are logged out. You get a code with which ${name} chooses a new one.`, confirm: t('Make a code') })) showInvitation((await change('invite', { id })).invitation);
      }) }),
      button({ label: active ? t('Switch off') : t('Switch on again'), icon: 'power', onClick: then(async () => {
        if (!active || await ask({ title: t`Switch off ${name}?`, text: t`${name} is logged out everywhere and cannot log in until you switch this on again. Everything ${name} has in Veil stays.`, confirm: t('Switch off') })) await change('switch', { id, active: !active });
      }) }),
      button({ label: t('Delete'), icon: 'trash', kind: 'danger', onClick: then(async () => {
        if (await ask({ title: t`Delete ${name}?`, text: t`Everything ${name} has in Veil is deleted permanently, such as notes, cards and saved items. Files in your own folders stay.`, confirm: t('Delete permanently') })) await change('delete', { id });
      }) }))] });
  };

  /** @param {Profile} profile */
  const row = profile => h('li', { data: { person: profile.id } }, avatar(profile), h('div', { class: 'grow' }, h('p', { class: 'cut' }, profile.name), h('p', { class: `small ${profile.trouble ? 'problem' : 'soft'}` }, stateOf(profile))),
    !profile.owner && button({ label: t`Manage ${profile.name}`, icon: 'settings', iconOnly: true, kind: 'quiet', onClick: () => manage(profile) }));

  /** @param {Together} item */
  const together = ({ addon, name, description, settings, values }) => {
    const control = switchField({ label: name, help: description, checked: values.on, onChange: on => { void attempt(async () => {
      try { await change('together', { addon, values: { on } }); } catch (error) { control.input.checked = !on; throw error; }
    }); } });
    control.input.dataset.together = addon;
    return h('div', { class: 'stack fill' }, control.element, values.on && settingsForm({ settings, values, save: async next => { await change('together', { addon, values: next }); toast(t('Saved.')); } }));
  };

  /** @param {Users} next */
  const show = next => {
    const news = JSON.stringify(next);
    if (news === known) return;
    const [before, focus] = [state, /** @type {HTMLElement | null} */ (document.activeElement)];
    const at = people.contains(focus) ? focus?.closest('li')?.dataset.person : '';
    const from = shared.contains(focus) && focus?.dataset.together;
    known = news;
    state = next;
    fill(people, next.profiles.map(row));
    add.hidden = next.profiles.length >= next.most;
    full.hidden = !add.hidden;
    fill(full, t`Veil can hold up to ${next.most} people.`);
    // Somebody may be typing there.
    if (JSON.stringify(before?.together) !== JSON.stringify(next.together)) fill(shared, next.together.map(together));
    if (at) (/** @type {HTMLElement | null} */ (people.querySelector(`[data-person="${at}"] button`)) || add).focus();
    if (from) /** @type {HTMLElement | null} */ (shared.querySelector(`[data-together="${from}"]`))?.focus();
    forgetOthers(next.profiles.map(profile => profile.id));
  };
  const load = async () => { show(await api(API)); };
  void attempt(load);
  const stops = ['users', 'missed'].map(kind => onNews(kind, () => { load().catch(() => {}); }));
  return { element: h('div', { class: 'settings-part' }, you.element,
    section(t('People'), 'users', h('p', { class: 'soft' }, t('Everyone gets their own password, and their own notes, cards, books, look and everything else. No one sees what belongs to someone else. The person who looks after this computer can always reach the files on it.')), people, h('div', {}, add, full)),
    things,
    section(t('Shared with everyone'), 'inbox', shared)),
  show: you.draw,
  stop: () => stops.forEach(stop => stop()) };
}
