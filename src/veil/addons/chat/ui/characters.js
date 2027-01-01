/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All characters in the panel next to the chat, and who somebody is in their stories.

import { many, t } from '../../kit/i18n.js';
import { editCharacter, portrait } from './character.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').Person} Person @typedef {import('./types.js').Persona} Persona @typedef {import('./types.js').Overview} Overview */

const plain = (/** @type {string} */ text) => text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase();
const ENDED = ['succeeded', 'failed', 'cancelled'];

/**
 * @param {Host} host
 * @param {{ about: () => Overview, begin: (id: number) => Promise<unknown>, chatsWith: (who: Person) => void }} place ``begin`` opens a new chat, and ``chatsWith`` shows those there are
 */
export function createCharacters(host, { about, begin, chatsWith }) {
  const { h, button, fill, icon } = host;
  /** @type {Person[]} */
  let people = [];
  /** @type {Persona[]} */
  let personas = [];
  let tag = '';
  const list = h('ul', { class: 'chat-people' });
  const finder = host.searchField({ label: t('Search in characters'), search: () => draw(), down: () => list.querySelector('button')?.focus() });
  const tags = h('div', { class: 'row' });
  const status = h('p', { class: 'soft small', role: 'status' });
  const me = button({ label: '', kind: 'quiet', onClick: () => { void openPersonas(); } });
  me.classList.add('chat-me');
  const element = h('div', { class: 'chat-side-part' },
button({ label: t('New character'), icon: 'plus', kind: 'primary', onClick: () => { void edit(null); } }),
    button({ label: t('Import characters'), icon: 'upload', kind: 'quiet', onClick: () => { void bring(); } }),
    finder.element, tags, status, list, me);

  /** @param {{ characters: Person[], personas: Persona[] }} found */
  const take = found => { people = found.characters; ({ personas } = found); draw(); };
  const load = () => host.attempt(async () => take(await host.api('characters')));

  /** @param {Person} who */
  const row = who => h('li', { class: 'chat-person', data: { character: String(who.id) } },
    h('button', { type: 'button', class: 'chat-person-open', 'aria-label': t`Chat with ${who.name}`, on: { click: () => { void begin(who.id); } } }, portrait(host, who),
      h('span', { class: 'stack stack-none grow' }, h('span', { class: 'row' }, who.pinned && icon('pin'), h('strong', { class: 'cut' }, who.name)), who.tagline && h('span', { class: 'soft small chat-tagline' }, who.tagline), who.tags.length > 0 && h('span', { class: 'soft small cut' }, who.tags.slice(0, 4).map(one => `#${one}`).join(' ')))),
    button({ label: t('More'), about: who.name, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void menu(who); } }));
  const draw = () => {
    const words = plain(finder.input.value).split(/\s+/).filter(Boolean);
    const known = [...new Set(people.flatMap(who => who.tags))].sort((a, b) => a.localeCompare(b));
    if (!known.includes(tag)) tag = '';
    const found = people.filter(who => (!tag || who.tags.includes(tag)) && words.every(word => plain(`${who.name} ${who.tagline} ${who.tags.join(' ')}`).includes(word)));
    const focused = document.activeElement instanceof HTMLElement && list.contains(document.activeElement) ? document.activeElement.closest('li')?.dataset.character : undefined;
    finder.element.hidden = people.length < 2;
    fill(tags, known.length > 0 && button({ label: t`Tag: ${tag || t('all')}`, icon: 'tag', pressed: !!tag, onClick: async () => {
      const chosen = await host.choose(t('Tag'), [{ value: '', label: t('All') }, ...known.map(one => ({ value: one, label: one }))], tag);
      if (chosen !== undefined) { tag = chosen; draw(); }
      tags.querySelector('button')?.focus();
    } }));
    fill(list, found.map(row));
    fill(status, people.length ? (found.length ? '' : t('No matches.')) : t('Make somebody to talk to, or add a character card that you have.'));
    const now = personas.find(one => one.chosen);
    fill(me, icon('user'), h('span', { class: 'cut' }, t`You are ${now?.name || ''}`));
    me.hidden = !now;
    if (focused) /** @type {HTMLElement | null} */ (list.querySelector(`[data-character="${focused}"] button`))?.focus();
  };

  /** @param {number | null} id */
  const edit = async id => {
    const kept = await editCharacter(host, about, id);
    if (!kept) return;
    await load();
    if (!id) /** @type {HTMLElement | null} */ (list.querySelector(`[data-character="${kept}"] button`))?.focus();
  };
  /** @param {number} id @param {string} what */
  const change = (id, what) => host.attempt(async () => take(await host.api('character/do', { id, do: what })));

  /** What can be done with a character, also from its chat. @param {Person} who */
  const menu = async who => {
    const known = people.find(one => one.id === who.id) || who;
    const chosen = await host.choose(who.name, [
      { value: 'begin', label: t`New chat with ${who.name}`, icon: 'square-pen' },
      { value: 'chats', label: t`All chats with ${who.name}`, note: known.chats ? many(known.chats, '{n} chat', '{n} chats') : '', icon: 'message-circle' },
      { value: 'edit', label: t('Change the character'), icon: 'pencil' },
      { value: 'me', label: t('Who you are in the story'), icon: 'user' },
      { value: 'pin', label: known.pinned ? t('Do not keep on top') : t('Keep on top'), icon: 'pin' },
      { value: 'copy', label: t('Duplicate'), icon: 'copy' },
      { value: 'export', label: t('Save as a character card'), icon: 'download' },
      ...(host.canShare ? [{ value: 'share', label: t('Share with someone'), icon: 'share-2' }] : []),
      { value: 'remove', label: t('Delete'), icon: 'trash', danger: true },
    ]);
    if (chosen === 'begin') await begin(who.id);
    if (chosen === 'chats') chatsWith(known);
    if (chosen === 'edit') await edit(who.id);
    if (chosen === 'me') await openPersonas();
    if (chosen === 'pin') await change(who.id, known.pinned ? 'unpin' : 'pin');
    if (chosen === 'copy') await change(who.id, 'copy');
    if (chosen === 'export') await give(known);
    if (chosen === 'share') await host.share('character', who.id, who.name);
    if (chosen === 'remove' && await host.ask({ title: t`Delete “${who.name}”?`, text: t('Your chats with this character stay, but go on without it.'), confirm: t('Delete') })) await change(who.id, 'remove');
  };

  // --- Cards ---

  /** @param {Person} who */
  const give = async who => {
    const format = await host.choose(t('Save as a character card'), [
      ...(who.picture ? [{ value: 'png', label: t('As a picture'), note: t('The portrait with the character inside. Most programs read it.'), icon: 'image' }] : []),
      { value: 'json', label: t('As text'), note: t('A JSON file without the portrait.'), icon: 'file-text' },
    ]);
    if (!format) return;
    await host.attempt(async () => {
      const { job } = await host.api('character/export', { id: who.id, format });
      const end = host.watchJob(job, now => {
        if (!ENDED.includes(now.state)) return;
        end();
        if (now.state === 'succeeded') host.downloadJob(now); else host.toast(now.error || t('That did not work'), { problem: true });
      });
    });
  };
  const bring = async () => {
    /** @type {import('../../../web/static/components/send-to.js').InputFile[]} */
    let files = [];
    const note = h('div', { role: 'status' });
    const go = button({ label: t('Add'), kind: 'primary', disabled: true, onClick: async () => {
      go.disabled = true;
      fill(note, h('p', {}, h('span', { class: 'spinner' }), ' ', t('Veil reads the cards…')));
      try {
        const { job } = await host.api('character/import', { files: files.map(({ ref }) => ref) });
        const end = host.watchJob(job, now => {
          if (!ENDED.includes(now.state)) return;
          end();
          const result = /** @type {{ text: string, problems: string[] } | null} */ (/** @type {unknown} */ (now.result));
          if (now.state !== 'succeeded' || !result) { fill(note, h('p', { class: 'problem' }, now.error || t('That did not work'))); go.disabled = false; return; }
          void load();
          if (!result.problems.length) { host.toast(result.text); dialog.close(); return; }
          fill(note, h('p', {}, result.text), h('ul', { class: 'stack stack-tight any-name' }, result.problems.map(text => h('li', { class: 'problem' }, text))));
        });
      } catch (error) { fill(note, h('p', { class: 'problem' }, host.explain(error))); go.disabled = false; }
    } });
    const picker = host.fileField({ kinds: ['image', 'text'], changed: next => { files = next; go.disabled = !next.length || picker.busy(); } });
    const dialog = host.openDialog({ title: t('Import characters'), content: [h('p', { class: 'soft' }, t('Veil reads the usual character cards: PNG pictures with a character inside, and JSON files. Nothing in a card is run, and no address in it is opened.')), picker.element, note],
      foot: [button({ label: t('Close'), onClick: () => dialog.close() }), go] });
    dialog.body.classList.add('fill');
    await dialog.closed;
  };

  // --- Who somebody is ---

  /** @param {Persona | null} one */
  const writePersona = async one => {
    const name = host.textField({ label: t('Name'), value: one?.name || '', maxLength: 80, autocapitalize: 'words' });
    const text = host.textField({ label: t('About you'), help: t('What characters should know about you. You can leave this empty.'), value: one?.about || '', multiline: true, rows: 5, maxLength: 100000, spellcheck: true, autocapitalize: 'sentences' });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const dialog = host.openDialog({ title: one ? t`Change ${one.name}` : t('Somebody new'), content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {Event} */ event) => {
      event.preventDefault();
      try { take(await host.api('persona', { ...(one ? { id: one.id } : {}), name: name.input.value, about: text.input.value })); dialog.close(); } catch (error) { fill(problem, host.explain(error)); }
    } } }, name.element, text.element, problem, h('div', { class: 'dialog-actions' }, button({ label: t('Cancel'), onClick: () => dialog.close() }), button({ label: t('Save'), kind: 'primary', type: 'submit' })))] });
    dialog.body.classList.add('fill');
    name.input.focus();
    await dialog.closed;
  };
  const openPersonas = async () => {
    const rows = h('ul', { class: 'chat-personas' });
    /** @param {Record<string, unknown>} data */
    const send = data => host.attempt(async () => { take(await host.api('persona', data)); drawRows(); });
    const drawRows = () => {
      const at = rows.contains(document.activeElement) ? /** @type {HTMLElement} */ (document.activeElement).closest('li')?.dataset.persona : undefined;
      fill(rows, personas.map(one => h('li', { class: 'row', data: { persona: String(one.id) } },
        h('button', { type: 'button', class: 'chat-persona grow', 'aria-pressed': String(one.chosen), on: { click: () => { void send({ do: 'choose', id: one.id }); } } }, icon(one.chosen ? 'circle-check' : 'circle'), h('span', { class: 'stack stack-none grow' }, h('span', { class: 'cut' }, one.name), h('span', { class: 'soft small cut' }, one.id ? one.about : t('Your name in Veil')))),
        one.id > 0 && button({ label: t('Change'), about: one.name, icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: async () => { await writePersona(one); drawRows(); } }),
        one.id > 0 && button({ label: t('Delete'), about: one.name, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => { void send({ do: 'remove', id: one.id }).then(() => rows.querySelector('button')?.focus()); } }))));
      if (at !== undefined) /** @type {HTMLElement | null} */ (rows.querySelector(`[data-persona="${at}"] button`))?.focus();
    };
    const dialog = host.openDialog({ title: t('Who you are in the story'), content: [h('p', { class: 'soft' }, t('Characters call you by this name. It counts for all chats with characters.')), rows],
      foot: [button({ label: t('Somebody new'), icon: 'plus', onClick: async () => { await writePersona(null); drawRows(); } }), button({ label: t('Done'), kind: 'primary', onClick: () => dialog.close() })] });
    dialog.body.classList.add('fill');
    if (!personas.length) await load();
    drawRows();
    await dialog.closed;
  };

  return { element, load, menu, edit, openPersonas, get people() { return people; } };
}
