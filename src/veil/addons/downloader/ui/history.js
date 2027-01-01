/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What somebody downloaded: find it again, load it once more, or forget it.

import { LOCALE, t } from '../../kit/i18n.js';

/**
 * ``file`` is the number of the file if it is still where Veil saved it. ``kept`` says that Veil saved it in a folder.
 * @typedef {{ id: number, moment: number, url: string, title: string, site: string, name: string, size: number, sound: boolean,
 *   state: 'done' | 'failed' | 'kept', note: string, place: string, file: number | null, kept: boolean }} Entry
 */

const PAUSE = 250;
const WHEN = new Intl.DateTimeFormat(LOCALE, { dateStyle: 'medium', timeStyle: 'short' });

/**
 * ``again`` follows a download that began, and ``other`` opens the address with all choices.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ again: (job: import('../../../web/static/kit/events.js').Job, id: number) => void, other: (url: string) => void }} options
 */
export function createHistory(host, { again, other }) {
  const { h, fill, button, icon, sizeText, attempt, toast } = host;
  let words = '';
  let shown = 'all';
  let any = true;
  /** @type {number | undefined} */
  let timer;
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Search your downloads'), 'aria-label': t('Search your downloads'), autocomplete: 'off', on: { input: () => {
    clearTimeout(timer);
    timer = setTimeout(() => { words = field.value.trim(); void load(); }, PAUSE);
  } } });
  const filters = [['all', t('All')], ['done', t('Saved')], ['failed', t('Did not work')]].map(([key, label]) => h('button', { type: 'button', class: 'chip', 'aria-pressed': String(key === shown), on: { click: (/** @type {Event} */ event) => {
    shown = key;
    for (const one of filters) { one.setAttribute('aria-pressed', String(one === event.currentTarget)); one.classList.toggle('chosen', one === event.currentTarget); }
    void load();
  } } }, label));
  filters[0].classList.add('chosen');
  const clear = button({ label: t('Clear history'), icon: 'trash', onClick: async () => {
    if (!await host.ask({ title: t('Clear the history?'), text: t('Veil forgets all downloads in this list. The files stay where they are.'), confirm: t('Clear history') })) return;
    if (await attempt(() => host.api('history/remove', { all: true }))) { toast(t('The history is empty.')); await load(); }
  } });
  const tools = h('div', { class: 'stack fill' }, h('div', { class: 'row row-apart' }, h('div', { class: 'grow roomy' }, host.searchBox(field)), clear), h('div', { class: 'chips', role: 'group', 'aria-label': t('What is shown') }, filters));
  const list = h('ul', { class: 'list', 'aria-label': t('History') });

  /** @param {Entry} entry */
  async function more(entry) {
    const kind = host.kindOf(entry.name);
    const next = await host.choose(entry.title, [
      { value: 'other', label: t('Choose another quality'), icon: 'sliders-horizontal' },
      { value: 'copy', label: t('Copy the address'), icon: 'copy' },
      ...(entry.file !== null && host.canSend([{ kind, name: entry.name }]) ? [{ value: 'send', label: t('Use in another tool'), icon: 'wrench' }] : []),
      { value: 'forget', label: t('Remove from the history'), icon: 'trash' },
    ]);
    if (next === 'other') other(entry.url);
    else if (next === 'copy') await host.copyText(entry.url);
    else if (next === 'send') await host.sendTo([{ id: /** @type {number} */ (entry.file), name: entry.name, kind, size: entry.size, thumb: '' }]);
    else if (next === 'forget' && await attempt(() => host.api('history/remove', { id: entry.id }))) await load();
  }

  /** @param {Entry} entry */
  function draw(entry) {
    const { file, title, name } = entry;
    const good = entry.state !== 'failed';
    const facts = [WHEN.format(entry.moment * 1000), entry.site, good && sizeText(entry.size), good && entry.place && t`In ${entry.place}`].filter(Boolean).join(' · ');
    return h('li', { data: { row: String(entry.id) } }, h('div', { class: 'dl-past' }, icon(good ? entry.sound ? 'file-music' : 'film' : 'triangle-exclamation-point'),
      h('div', { class: 'dl-about stack stack-none' }, h('p', { class: 'any-name' }, h('strong', {}, name || title)), h('p', { class: 'soft small any-name' }, facts),
        !good && h('p', { class: 'problem small' }, entry.note), good && entry.kept && file === null && h('p', { class: 'soft small' }, t('The file was moved or deleted.'))),
      h('div', { class: 'row dl-do' },
        file !== null && button({ label: t('Download'), about: title, icon: 'download', onClick: () => { location.assign(host.url(`saved/${file}`)); } }),
        button({ label: good ? t('Download again') : t('Try again'), about: title, icon: 'rotate-ccw', iconOnly: file !== null, kind: file !== null ? 'quiet' : undefined, onClick: () => attempt(async () => { again((await host.api('history/again', { id: entry.id })).job, entry.id); }) }),
        button({ label: t('More'), about: title, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void more(entry); } }))));
  }

  const entries = host.growingList({ list, draw,
    empty: () => (any ? host.emptyState({ icon: 'search', title: t('No matches'), text: t('Try another word, or show all downloads.') })
      : host.emptyState({ icon: 'rotate-ccw-clock', title: t('No downloads yet'), text: host.addon.values.history ? t('What you save appears here, so that you find it again.') : t('The history is switched off. You can switch it on in the settings of this tool.') })),
    load: async from => {
      const found = await host.api(`history?${new URLSearchParams({ words, shown, from: String(from) })}`);
      any = found.any;
      tools.hidden = !any;
      return found;
    } });
  const load = () => attempt(() => entries.start());
  const element = h('section', { class: 'stack fill', 'aria-label': t('History'), hidden: true });
  fill(element, tools, entries.element);
  return { element, load, focus: () => { host.focusElement(tools.hidden ? element : field); } };
}
