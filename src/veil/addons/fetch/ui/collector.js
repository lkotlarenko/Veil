/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The link collector: batches of links wait here, with what is behind them. One choice of settings starts them all.

import { many, number, t } from '../../kit/i18n.js';
import { arrange, askSum, say, signOf } from './parts.js';
import { createSites } from './sites.js';
import { createTerms } from './terms.js';

/**
 * @typedef {import('./parts.js').Link} Link
 * @typedef {import('./parts.js').Batch} Batch
 * @typedef {{ element: HTMLElement, draw: (link: Link, batch: Batch) => void }} Row
 * @typedef {{ element: HTMLElement, draw: (batch: Batch) => void }} Group
 */

const FILTER_FROM = 6; // A shorter list needs no filter.
const STEP = 100; // So many files of a batch are drawn at first.

/**
 * @param {import('./parts.js').Host} host
 * @param {{ add: () => void, reload: () => Promise<void>, started: () => void }} page
 */
export function createCollector(host, { add, reload, started }) {
  const { h, fill, button, icon, sizeText, choose, askText, ask, attempt, toast } = host;
  const sites = createSites(host);
  /** @type {Batch[]} */
  let batches = [];
  let filter = '';
  /** @type {Map<number, Row>} */
  const rows = new Map();
  /** @type {Map<number, Group>} */
  const groups = new Map();
  /** What somebody chose a moment ago. An older answer must not undo it. @type {Map<number, { chosen: boolean, turn: number }>} */
  const fresh = new Map();
  let turns = 0;

  /** @param {string} path @param {Record<string, unknown>} data */
  const send = async (path, data) => { await host.api(path, data); await reload(); };
  const isChosen = (/** @type {Link} */ link) => fresh.get(link.id)?.chosen ?? link.chosen;
  const usable = (/** @type {Link} */ link) => link.state === 'ready' || link.state === 'page';
  const ready = (/** @type {Batch[]} */ some) => some.flatMap(batch => batch.links.filter(link => usable(link) && isChosen(link)));
  const fits = (/** @type {Link} */ link) => !filter || `${link.name} ${link.host}`.toLowerCase().includes(filter);

  /** @param {Batch} batch @param {Link[]} links @param {boolean} chosen */
  const mark = async (batch, links, chosen) => {
    const turn = turns += 1;
    for (const { id } of links) fresh.set(id, { chosen, turn });
    draw(batches);
    await attempt(() => send('collector/change', { batch: batch.id, ids: links.map(link => link.id), chosen }));
    for (const { id } of links) if (fresh.get(id)?.turn === turn) fresh.delete(id);
    draw(batches);
  };
  /** @param {Batch} batch @param {number[]} [ids] */
  const lookAgain = (batch, ids) => attempt(() => send('look', { batch: batch.id, ...(ids ? { ids } : {}) }));
  /** One login is enough for all files of a site. @param {Batch} batch @param {Link[]} links */
  const signIn = async (batch, links) => { if (await sites.signIn({ url: links[0].from || links[0].url }, links[0].host)) await lookAgain(batch, links.map(link => link.id)); };

  // --- One file ---

  /** @param {Link} first @param {Batch} from @returns {Row} */
  function createRow(first, from) {
    let link = first, batch = from;
    const box = h('input', { type: 'checkbox', on: { change: () => { void mark(batch, [link], box.checked); } } });
    const sign = h('span', { class: 'fetch-type' });
    const name = h('span', { class: 'any-name' });
    const note = h('span', { class: 'soft small any-name' });
    const pill = h('span', { class: 'fetch-stage' });
    const tools = h('span', { class: 'row fetch-tools' });
    const edit = button({ label: t('Rename'), about: link.name, icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: () => rename() });
    const more = button({ label: t('More'), about: link.name, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void menu(); } });
    const label = h('label', { class: 'grow stack stack-none fetch-choice' }, name, h('span', { class: 'row fetch-facts' }, pill, note));
    const element = h('li', {}, box, sign, label, tools, edit, more);

    /** Write the new name right where it stands. */
    const rename = () => {
      if (element.querySelector('form')) return;
      const input = h('input', { class: 'input', value: link.name, maxLength: 200, 'aria-label': t('File name'), autocomplete: 'off', on: {
        keydown: (/** @type {KeyboardEvent} */ event) => { if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); leave(); } } } });
      const leave = () => { form.replaceWith(label); element.classList.remove('writing'); host.focusElement(edit); };
      const form = h('form', { class: 'grow row fetch-rename', on: { submit: async (/** @type {SubmitEvent} */ event) => {
        event.preventDefault();
        const next = input.value.trim();
        if (!next) { toast(t('Give the file a name.'), { problem: true }); return; }
        if (next === link.name || await attempt(() => send('collector/change', { batch: batch.id, ids: [link.id], name: next }))) leave();
      } } }, input, button({ label: t('Save'), icon: 'check', iconOnly: true, type: 'submit' }), button({ label: t('Cancel'), icon: 'x', iconOnly: true, kind: 'quiet', onClick: leave }));
      label.replaceWith(form);
      element.classList.add('writing');
      host.focusElement(input);
      input.setSelectionRange(0, Math.max(0, link.name.lastIndexOf('.')) || link.name.length);
    };
    const menu = async () => {
      const next = await choose(link.name, [
        ...(usable(link) ? [{ value: 'sum', label: link.checksum ? t('Change the checksum') : t('Add a checksum'), icon: 'shield-check', note: t('If the website shows one, Fetch makes sure that the file is right.') }] : []),
        ...(link.plain ? [] : [{ value: 'login', label: t('Sign in to site'), icon: 'key-round', note: t('If the site only shows the file to people who are signed in.') }]),
        { value: 'again', label: t('Look at it again'), icon: 'rotate-cw' },
        { value: 'copy', label: t('Copy the link'), icon: 'link' },
      ]);
      if (next === 'sum') await askSum(host, link.checksum, checksum => send('collector/change', { batch: batch.id, ids: [link.id], checksum }));
      else if (next === 'login') await signIn(batch, [link]);
      else if (next === 'again') await lookAgain(batch, [link.id]);
      else if (next === 'copy') { await host.copyText(link.url); toast(t('The link is copied.')); }
    };
    let shape = '';
    return { element, draw: (nextLink, nextBatch) => {
      link = nextLink;
      batch = nextBatch;
      say(name, link.name);
      box.checked = usable(link) && isChosen(link);
      box.disabled = !usable(link);
      const looking = link.state === 'new' && !!batch.job;
      const [kind, word] = looking ? ['busy', t('Looking')] : link.state === 'new' ? ['wait', t('Not looked at')] : link.login ? ['login', t('Needs a login')] : link.state === 'refused' ? ['bad', t('Not available')]
        : link.page ? ['wait', t('Web page')] : ['good', t('Ready')];
      const look = [link.state, link.name, link.kind, link.archive, kind, word].join();
      say(note, [link.state === 'refused' && !link.login ? link.error : '', usable(link) && !link.page ? link.size >= 0 ? sizeText(link.size) : t('Unknown size') : '', link.from ? t`Found on ${link.host}` : link.host, link.checksum && t('With checksum'), link.plain && usable(link) && t('Not encrypted')].filter(Boolean).join(' · '));
      if (look === shape) return;
      shape = look;
      box.setAttribute('aria-label', link.name);
      edit.setAttribute('aria-label', `${t('Rename')}: ${link.name}`);
      more.setAttribute('aria-label', `${t('More')}: ${link.name}`);
      edit.hidden = !usable(link);
      more.hidden = link.state === 'new';
      pill.dataset.kind = kind;
      say(pill, word);
      const [name_, colour] = signOf(link);
      sign.dataset.kind = colour;
      fill(sign, icon(name_));
      fill(tools, link.page ? host.linkTools().map(tool => button({ label: tool.action, icon: tool.icon, onClick: () => { host.openLink(tool.id, link.url); } })) : []);
    } };
  }

  // --- One batch ---

  /** @param {Batch} first @returns {Group} */
  function createGroup(first) {
    let batch = first;
    let most = STEP;
    const box = h('input', { type: 'checkbox', on: { change: () => { void mark(batch, batch.links.filter(link => usable(link) && fits(link)), box.checked); } } });
    const name = h('h3', { class: 'any-name' });
    const note = h('span', { class: 'soft small' });
    const list = h('ul', { class: 'list fetch-links' });
    const logins = h('div', { class: 'stack stack-tight fill' });
    const further = button({ label: t('Show more'), onClick: () => { most += STEP; draw(batch); } });
    const busy = h('div', { class: 'row fetch-busy', role: 'status' }, icon('loader-circle', 'spinner'), h('span', { class: 'grow' }, t('Fetch asks the servers what is behind the links.')), button({ label: t('Stop'), icon: 'x', onClick: () => { void attempt(() => host.api('collector/stop', { batch: batch.id })); } }));
    const rest = h('div', { class: 'row fetch-busy' }, icon('info'), h('span', { class: 'grow' }, t('Some links were not looked at yet.')), button({ label: t('Look at them'), icon: 'search', onClick: () => { void lookAgain(batch); } }));
    const more = button({ label: t('More'), about: first.name, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: async () => {
      const next = await choose(batch.name, [
        ...(batches.length > 1 && ready([batch]).length ? [{ value: 'start', label: t('Start only this batch'), icon: 'download' }] : []),
        { value: 'name', label: t('Rename'), icon: 'pencil' },
        ...(!batch.job && batch.links.some(link => !usable(link)) ? [{ value: 'again', label: t('Look again at what did not work'), icon: 'rotate-cw' }] : []),
        { value: 'remove', label: t('Remove'), icon: 'trash', danger: true, note: t('Nothing of it was loaded.') },
      ]);
      if (next === 'start') await begin([batch], true);
      else if (next === 'name') await askText({ title: t('Rename'), label: t('Name of this batch'), value: batch.name, confirm: t('Rename'), maxLength: 100 }, text => send('collector/change', { batch: batch.id, name: text }));
      else if (next === 'again') await lookAgain(batch);
      else if (next === 'remove' && (batch.links.length < 3 || await ask({ title: t`Remove “${batch.name}”?`, text: t('The links in it are forgotten.'), confirm: t('Remove') }))) { await attempt(() => send('collector/remove', { batch: batch.id })); host.focusElement(/** @type {HTMLElement} */ (host.root.querySelector('[data-first]'))); }
    } });
    const details = h('details', { class: 'grow', open: true, on: { toggle: () => draw(batch) } }, h('summary', {}, h('span', { class: 'grow stack stack-none' }, name, note)));
    const body = h('div', { class: 'stack stack-tight fill fetch-inside' }, busy, rest, logins, list, further);
    details.append(body);
    const element = h('section', { class: 'card fetch-group' }, box, details, more);

    /** @type {Group['draw']} */
    const draw = next => {
      batch = next;
      const can = batch.links.filter(usable), chosen = ready([batch]);
      const size = chosen.reduce((sum, link) => sum + Math.max(0, link.size), 0);
      say(name, batch.name);
      say(note, [chosen.length === batch.links.length ? many(chosen.length, '{n} file', '{n} files') : many(batch.links.length, '{0} of {n} file chosen', '{0} of {n} files chosen', number(chosen.length)),
        size ? chosen.some(link => link.size < 0) ? t`at least ${sizeText(size)}` : sizeText(size) : ''].filter(Boolean).join(' · '));
      box.setAttribute('aria-label', t`All files of “${batch.name}”`);
      more.setAttribute('aria-label', `${t('More')}: ${batch.name}`);
      box.disabled = !can.length;
      box.checked = !!can.length && chosen.length === can.length;
      box.indeterminate = !!chosen.length && chosen.length < can.length;
      busy.hidden = !batch.job;
      rest.hidden = !!batch.job || !batch.links.some(link => link.state === 'new');
      if (!details.open) return;
      const shown = batch.links.filter(fits);
      drawLogins();
      arrange(list, shown.slice(0, most).map(link => {
        let row = rows.get(link.id);
        if (!row) { row = createRow(link, batch); rows.set(link.id, row); }
        row.draw(link, batch);
        return row.element;
      }));
      further.hidden = shown.length <= most;
    };
    let asked = '';
    /** Sites that want to know who asks: one calm line for each of them. */
    const drawLogins = () => {
      /** @type {Map<string, Link[]>} */
      const wanted = new Map();
      for (const link of batch.links) if (link.login) wanted.set(link.host, [...wanted.get(link.host) || [], link]);
      const sign = [...wanted].map(([site, of]) => `${site} ${of.length}`).join();
      if (sign === asked) return;
      asked = sign;
      fill(logins, [...wanted].slice(0, 5).map(([site, of]) => h('div', { class: 'row fetch-login' }, icon('lock'),
        h('span', { class: 'grow' }, many(of.length, '{0} only gives out this file to people who are signed in.', '{0} only gives out {n} of these files to people who are signed in.', site)),
        button({ label: t`Sign in to ${site}`, icon: 'key-round', onClick: () => { void signIn(batch, batch.links.filter(link => link.login && link.host === site)); } }))));
    };
    return { element, draw };
  }

  // --- All together ---

  const terms = createTerms(host, () => ready(batches));
  const start = button({ label: t('Start batch'), icon: 'download', kind: 'primary', onClick: () => { void begin(batches, true); } });
  const later = button({ label: t('Only add to the list'), kind: 'quiet', onClick: () => { void begin(batches, false); } });
  /** @param {Batch[]} some @param {boolean} now */
  const begin = async (some, now) => {
    const wanted = some.filter(batch => ready([batch]).length);
    start.disabled = later.disabled = true;
    try {
      const reply = await host.api('collector/start', { batches: wanted.map(batch => batch.id), start: now, ...terms.values() });
      terms.started();
      if (reply.left_out.length) tellLeftOut(reply.added, reply.left_out); else toast(many(reply.added, '{n} file is on the list.', '{n} files are on the list.'));
      await reload();
      if (reply.added) started();
    } catch (error) { toast(host.explain(error), { problem: true }); } finally { draw(batches); }
  };
  /** @param {number} there @param {{ name: string, why: string }[]} files */
  const tellLeftOut = (there, files) => {
    const dialog = host.openDialog({ title: many(files.length, '{n} file was left out', '{n} files were left out'), content: [
      h('p', { class: 'soft' }, there ? many(there, '{n} file is on the list.', '{n} files are on the list.') : t('Nothing new was added.')),
      h('ul', { class: 'list' }, files.map(({ name, why }) => h('li', {}, h('span', { class: 'grow stack stack-none' }, h('span', { class: 'any-name' }, name), h('span', { class: 'soft small' }, why))))),
      h('div', { class: 'dialog-actions' }, button({ label: t('Close'), first: true, onClick: () => dialog.close() }))] });
  };

  const field = h('input', { class: 'input', type: 'search', placeholder: t('Filter by name or website'), 'aria-label': t('Filter by name or website'), autocomplete: 'off', on: { input: () => { filter = field.value.trim().toLowerCase(); draw(batches); } } });
  const search = h('div', { class: 'search' }, icon('search'), field);
  const none = h('p', { class: 'soft', role: 'status' });
  const plain = h('p', { class: 'row small fetch-plain' }, icon('info'), h('span', { class: 'grow' }, t('Some of these links begin with http://. Others in between could see or change such files. If the website shows a checksum, add it.')));
  const list = h('div', { class: 'stack fill' });
  const bar = h('section', { class: 'card fetch-terms', 'aria-label': t('Settings for these downloads') }, terms.element, h('div', { class: 'row fetch-go' }, start, later));
  const empty = host.emptyState({ icon: 'layers', title: t('The link collector is empty'), text: t('Add one link or many. They wait here until you start them, with their names, sizes and settings.'), action: { label: t('Add links'), icon: 'plus', run: add } });
  const element = h('section', { class: 'stack fill', 'aria-label': t('Link collector') }, h('h2', { class: 'hidden-label' }, t('Link collector')), bar, search, list, none, plain, empty);

  /** @param {Batch[]} next */
  const draw = next => {
    batches = next;
    const links = batches.flatMap(batch => batch.links);
    const known = new Set(links.map(link => link.id));
    for (const id of rows.keys()) if (!known.has(id)) rows.delete(id);
    for (const id of groups.keys()) if (!batches.some(batch => batch.id === id)) groups.delete(id);
    if (links.length < FILTER_FROM && filter) { filter = ''; field.value = ''; }
    search.hidden = links.length < FILTER_FROM;
    bar.hidden = !batches.length;
    empty.hidden = !!batches.length;
    arrange(list, batches.filter(batch => !filter || batch.links.some(fits)).map(batch => {
      let group = groups.get(batch.id);
      if (!group) { group = createGroup(batch); groups.set(batch.id, group); }
      group.draw(batch);
      return group.element;
    }));
    say(none, filter && !links.some(fits) ? t('No link fits this filter.') : '');
    const chosen = ready(batches);
    plain.hidden = !chosen.some(link => link.plain);
    start.disabled = later.disabled = !chosen.length;
    start.lastChild?.replaceWith(many(chosen.length, 'Start batch ({n} file)', 'Start batch ({n} files)'));
    terms.draw();
  };
  return { element, draw };
}
