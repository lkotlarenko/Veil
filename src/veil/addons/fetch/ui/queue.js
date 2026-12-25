/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The list of downloads: how far they are, their order, and what can be done with them.

import { many, t } from '../../kit/i18n.js';
import { askSum } from './links.js';

/**
 * @typedef {{ id: number, name: string, host: string, size: number, loaded: number, state: 'waiting' | 'paused' | 'done' | 'failed', note: string, checksum: string, checked: '' | 'right' | 'wrong',
 *   limit: number, kind: string, plain: boolean, here: boolean, ready: boolean, saved: string, unpacked: string, archive: boolean }} Item
 * @typedef {{ id: number, name: string, place: string, items: Item[] }} Package
 * @typedef {{ loaded: number, size: number, speed: number, doing: string }} Now
 * @typedef {{ version: number, running: boolean, speed: number, now: Record<string, Now>, packages: Package[] }} State
 * @typedef {{ element: HTMLElement, draw: (item: Item, now?: Now) => void }} Row
 * @typedef {{ element: HTMLElement, draw: (group: Package, now: Record<string, Now>) => void }} Group
 */

const OPEN_UP_TO = 20; // Larger groups start closed.
const STEP = 100; // So many files of a group are drawn at first.
const PRESETS = [0, 1000, 5000, 10000];
/** @type {[string, string, string][]} */
const PLACES = [['first', t('To the top'), 'arrow-up'], ['up', t('Up'), 'chevron-up'], ['down', t('Down'), 'chevron-down'], ['last', t('To the end'), 'arrow-down']];

/** @param {number} seconds */
function duration(seconds) {
  for (const [length, say] of /** @type {[number, (count: number) => string][]} */ ([
    [86400, count => many(count, '{n} day', '{n} days')], [3600, count => many(count, '{n} hour', '{n} hours')], [60, count => many(count, '{n} minute', '{n} minutes')]])) {
    const count = Math.round(seconds / length);
    if (count >= 1) return say(count);
  }
  return t('less than a minute');
}

/** Show exactly these elements, without taking the focus away from one that stays. @param {HTMLElement} list @param {HTMLElement[]} elements */
function arrange(list, elements) {
  if (elements.length === list.children.length && elements.every((element, index) => list.children[index] === element)) return;
  const focused = document.activeElement;
  list.replaceChildren(...elements);
  if (focused instanceof HTMLElement && list.contains(focused)) focused.focus({ preventScroll: true });
}

/** @param {import('../../../web/static/shell/host.js').Host} host */
export function createQueue(host) {
  const { h, fill, button, icon, sizeText, choose, askText, ask, attempt, toast } = host;
  /** @type {Map<number, Row>} */
  const rows = new Map();
  /** @type {Map<number, Group>} */
  const groups = new Map();
  /** @type {State | null} */
  let state = null;

  const speedText = (/** @type {number} */ speed) => (speed ? t`${sizeText(speed * 1000)} per second` : t('No limit'));

  /** Change something. The answer may be older than what the list shows already, so the newest state is asked for. @param {string} path @param {Record<string, unknown>} data */
  const send = async (path, data) => { await host.api(path, data); await live.reload(); };
  /** @param {string} path @param {Record<string, unknown>} data */
  const change = (path, data) => attempt(() => send(path, data));

  // --- One download ---

  /** @param {Item} item @param {Now} [now] */
  const describe = (item, now) => {
    if (item.state === 'failed') return item.note;
    if (item.state === 'done') return [sizeText(item.size), item.checked === 'right' && t('The checksum is right'), item.checked === 'wrong' && t('The checksum is wrong'), item.unpacked && t`Unpacked into “${item.unpacked}”`, item.note].filter(Boolean).join(' · ');
    const size = now?.size ?? item.size;
    const loaded = now?.loaded ?? item.loaded;
    const amount = size >= 0 ? (loaded ? t`${sizeText(loaded)} of ${sizeText(size)}` : sizeText(size)) : loaded ? sizeText(loaded) : '';
    const doing = { loading: '', checking: t('Checking the checksum'), unpacking: t('Unpacking'), waiting: t('The server does not answer. Trying again soon') }[now?.doing || 'loading'] ?? '';
    return [item.state === 'paused' ? t('Paused') : now ? doing : t('Waiting'), amount, now?.speed && !doing ? t`${sizeText(now.speed)} per second` : '',
      now?.speed && !doing && size > loaded ? t`${duration((size - loaded) / now.speed)} left` : '', item.limit ? t`At most ${speedText(item.limit)}` : '', item.host].filter(Boolean).join(' · ');
  };

  /** @param {Item} first @returns {Row} */
  function createRow(first) {
    let item = first;
    /** @type {Now | undefined} */
    let running;
    const sign = h('span', { class: 'fetch-sign' });
    const name = h('p', { class: 'any-name' });
    const note = h('p', { class: 'small any-name' });
    const bar = h('progress', { class: 'progress', max: 1, value: 0 });
    const hold = button({ label: t('Pause'), about: item.name, icon: 'pause', iconOnly: true, kind: 'quiet', onClick: () => { void change(item.state === 'waiting' ? 'pause' : 'resume', { ids: [item.id] }); } });
    const save = button({ label: t('Save on this device'), about: item.name, icon: 'download', iconOnly: true, kind: 'quiet', onClick: () => { const link = h('a', { href: host.url(`file/${item.id}`), download: '' }); link.click(); } });
    const more = button({ label: t('More'), about: item.name, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void menu(item); } });
    const element = h('li', { data: { item: `item/${first.id}` } }, sign, h('div', { class: 'grow stack stack-tight' }, name, bar, note), h('div', { class: 'row actions' }, hold, save, more));
    let shape = '';
    return { element, draw: (next, now) => {
      item = next;
      running = item.state === 'waiting' ? now : undefined;
      const shown = item.state === 'done' ? item.saved : item.name;
      if (name.textContent !== shown) { fill(name, shown); bar.setAttribute('aria-label', shown); }
      const size = running?.size ?? item.size;
      bar.hidden = item.state === 'done' || (item.state === 'failed' && !item.loaded);
      if (running && (size < 0 || running.doing !== 'loading' && running.doing !== 'waiting')) bar.removeAttribute('value');
      else bar.value = size > 0 ? Math.min(1, (running?.loaded ?? item.loaded) / size) : 0;
      const words = describe(item, running);
      if (note.textContent !== words) fill(note, words);
      const look = [item.state, item.checked, !!running, item.ready, item.name].join();
      if (look === shape) return;
      shape = look;
      const bad = item.state === 'failed' || item.checked === 'wrong';
      note.classList.toggle('problem', bad);
      note.classList.toggle('soft', !bad);
      fill(sign, icon(bad ? 'triangle-exclamation-point' : item.state === 'done' ? 'circle-check' : item.state === 'paused' ? 'pause' : running ? 'download' : 'clock'));
      const had = element.contains(document.activeElement);
      const label = item.state === 'waiting' ? t('Pause') : item.state === 'failed' ? t('Try again') : t('Go on');
      hold.hidden = item.state === 'done' || item.checked === 'wrong';
      hold.setAttribute('aria-label', `${label}: ${item.name}`);
      hold.title = label;
      fill(hold, icon(item.state === 'waiting' ? 'pause' : item.state === 'failed' ? 'rotate-cw' : 'play'));
      save.hidden = !item.ready;
      if (had && element.querySelector('button[hidden]:focus')) more.focus();
      else if (had && !element.contains(document.activeElement)) more.focus();
    } };
  }

  /** Everything that can be done with one download. @param {Item} item */
  async function menu(item) {
    const file = { id: item.id, name: item.saved, kind: item.kind, size: item.size, thumb: '' };
    const wrong = item.state === 'failed' && item.checked === 'wrong';
    const open = item.state !== 'done';
    const next = await choose(item.name, [
      ...(wrong ? [{ value: 'keep-anyway', label: t('Keep the file anyway'), icon: 'check', note: t('Only if you know why the checksum differs.') }, { value: 'again', label: t('Download it again'), icon: 'rotate-cw' }] : []),
      ...(item.ready && item.kind && host.canSend([file]) ? [{ value: 'send', label: t('Use in another tool'), icon: 'wrench' }] : []),
      ...(open ? PLACES.map(([value, label, sign]) => ({ value: `move ${value}`, label, icon: sign })) : []),
      ...(open ? [{ value: 'limit', label: t('Highest speed'), icon: 'gauge', note: speedText(item.limit) }, { value: 'name', label: t('Rename'), icon: 'pencil' }] : []),
      { value: 'sum', label: item.checksum ? t('Change the checksum') : t('Compare a checksum'), icon: 'shield-check' },
      { value: 'remove', label: t('Remove'), icon: 'trash', danger: true, note: open ? t('What was loaded so far is deleted.') : item.here ? t('The file is deleted.') : t('The file stays where it is.') },
    ]);
    if (!next) return;
    if (next === 'keep-anyway' || next === 'again') await change(next, { id: item.id });
    else if (next === 'send') await host.sendTo([file]);
    else if (next.startsWith('move ')) await change('move', { id: item.id, where: next.slice(5) });
    else if (next === 'limit') { const speed = await askSpeed(t('Highest speed of this file'), item.limit); if (speed !== undefined) await change('limit', { id: item.id, speed }); }
    else if (next === 'name') await askText({ title: t('Rename'), label: t('Name of the file'), value: item.name, confirm: t('Rename'), maxLength: 200 }, name => send('rename', { id: item.id, name }));
    else if (next === 'sum') await askSum(host, item.checksum, async checksum => {
      const { job } = await host.api('checksum', { id: item.id, checksum });
      if (job) host.watchJob(job, now => { if (now.state === 'succeeded') toast(now.result.right ? t`“${item.saved}” is right.` : t`“${item.saved}” is not the file that belongs to this checksum. Do not open it.`, { problem: !now.result.right }); if (now.state === 'failed') toast(now.error, { problem: true }); });
      await live.reload();
    });
    else if (next === 'remove') await remove([item]);
  }

  /** @param {Item[]} items */
  async function remove(items) {
    const lost = items.filter(item => item.here || item.state !== 'done');
    if (lost.length && !await ask({ title: items.length === 1 ? t`Remove “${items[0].name}”?` : t`Remove ${items.length} downloads?`, text: lost.some(item => item.here) ? t('Files that are kept in Fetch are deleted. Files in your folders stay.') : t('What was loaded so far is deleted. Finished files in your folders stay.'), confirm: t('Remove') })) return;
    const inside = element.contains(document.activeElement);
    await change('remove', { ids: items.map(item => item.id) });
    if (inside || !document.activeElement || document.activeElement === document.body) host.focusElement(/** @type {HTMLElement} */ (element.hidden ? host.root.querySelector('[data-first]') || host.root.querySelector('h1') : element.querySelector('button:not([hidden])')));
  }

  /** @param {string} title @param {number} current in KB per second @returns {Promise<number | undefined>} */
  async function askSpeed(title, current) {
    const next = await choose(title, [...PRESETS.map(speed => ({ value: speed, label: speedText(speed) })), { value: -1, label: t('Another speed…') }], PRESETS.includes(current) ? current : -1);
    if (next !== -1) return next;
    /** @type {number | undefined} */
    let own;
    await askText({ title, label: t('MB per second'), value: current ? String(current / 1000) : '', confirm: t('Use it'), maxLength: 8, help: t('For example 2.5. The least is 0.01.') }, async text => {
      const speed = Math.round(Number(text.trim().replace(',', '.')) * 1000);
      if (!(speed >= 10 && speed <= 1_000_000)) throw new Error(t('Enter a number from 0.01 to 1,000.'));
      own = speed;
    });
    return own;
  }

  // --- One group ---

  /** @param {Package} first @returns {Group} */
  function createGroup(first) {
    let group = first;
    let most = STEP;
    const name = h('h3', { class: 'any-name' });
    const note = h('span', { class: 'soft small' });
    const list = h('ul', { class: 'list fetch-items' });
    const further = button({ label: t('Show more'), onClick: () => { most += STEP; draw(group, state?.now || {}); /** @type {HTMLElement | null} */ (list.children[most - STEP]?.querySelector('button:not([hidden])'))?.focus(); } });
    const more = button({ label: t('More'), about: t`group ${first.name}`, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: async () => {
      const open = group.items.filter(item => item.state === 'waiting');
      const held = group.items.filter(item => item.state === 'paused' || item.state === 'failed');
      const next = await choose(group.name, [
        ...(open.length ? [{ value: 'pause', label: t('Pause'), icon: 'pause' }] : []), ...(held.length ? [{ value: 'resume', label: t('Go on'), icon: 'play' }] : []),
        ...(groups.size > 1 ? PLACES.map(([value, label, sign]) => ({ value: `move ${value}`, label, icon: sign })) : []),
        { value: 'name', label: t('Rename'), icon: 'pencil' }, { value: 'remove', label: t('Remove'), icon: 'trash', danger: true },
      ]);
      if (next === 'pause' || next === 'resume') await change(next, { ids: (next === 'pause' ? open : held).map(item => item.id) });
      else if (next?.startsWith('move ')) await change('move', { package: group.id, where: next.slice(5) });
      else if (next === 'name') await askText({ title: t('Rename'), label: t('Name of this group'), value: group.name, confirm: t('Rename'), maxLength: 100 }, text => send('rename', { package: group.id, name: text }));
      else if (next === 'remove') await remove(group.items);
    } });
    const details = h('details', { class: 'grow', open: first.items.length <= OPEN_UP_TO, on: { toggle: () => { draw(group, state?.now || {}); } } }, h('summary', {}, h('span', { class: 'grow stack stack-none' }, name, note)), list, further);
    const element = h('section', { class: 'card fetch-group' }, more, details);
    /** @type {Group['draw']} */
    const draw = (next, now) => {
      group = next;
      if (name.textContent !== group.name) { fill(name, group.name); more.setAttribute('aria-label', t`More: group ${group.name}`); }
      const done = group.items.filter(item => item.state === 'done').length;
      const failed = group.items.filter(item => item.state === 'failed').length;
      const words = [t`${done} of ${many(group.items.length, '{n} file', '{n} files')} finished`, failed && t`${failed} with a problem`, group.place || t('In Fetch')].filter(Boolean).join(' · ');
      if (note.textContent !== words) fill(note, words);
      if (!details.open) return;
      const items = group.items.slice(0, most);
      arrange(list, items.map(item => {
        let row = rows.get(item.id);
        if (!row) { row = createRow(item); rows.set(item.id, row); }
        row.draw(item, now[item.id]);
        return row.element;
      }));
      further.hidden = group.items.length <= most;
    };
    return { element, draw };
  }

  // --- All together ---

  const head = h('h2', {}, t('Downloads'));
  const total = h('p', { class: 'soft small' });
  const holdAll = button({ label: t('Pause all'), icon: 'pause', onClick: () => { void change('pause', {}); } });
  const goAll = button({ label: t('Go on with all'), icon: 'play', onClick: () => { void change('resume', {}); } });
  const speed = button({ label: t('Speed'), icon: 'gauge', onClick: async () => { const next = await askSpeed(t('Highest speed of all downloads together'), state?.speed || 0); if (next !== undefined) await change('limit', { speed: next }); } });
  const tidy = button({ label: t('Remove finished'), icon: 'trash', onClick: () => { void remove(items().filter(item => item.state === 'done')); } });
  const list = h('div', { class: 'stack fill' });
  const element = h('section', { class: 'stack fill', 'aria-label': t('Downloads'), hidden: true }, h('div', { class: 'stack stack-tight fill' }, head, total), h('div', { class: 'row' }, holdAll, goAll, speed, tidy), list);
  const items = () => (state?.packages || []).flatMap(group => group.items);

  /** The list only comes with an answer if it changed. @param {Omit<State, 'packages'> & { packages?: Package[] }} next @returns {State} */
  const merge = next => ({ ...next, packages: next.packages || state?.packages || [] });

  /** @param {State} next */
  const draw = next => {
    state = next;
    const all = items();
    const known = new Set(all.map(item => item.id));
    for (const id of rows.keys()) if (!known.has(id)) rows.delete(id);
    for (const id of groups.keys()) if (!state.packages.some(group => group.id === id)) groups.delete(id);
    const hadFocus = element.contains(document.activeElement);
    arrange(list, state.packages.map(group => {
      let shown = groups.get(group.id);
      if (!shown) { shown = createGroup(group); groups.set(group.id, shown); }
      shown.draw(group, next.now);
      return shown.element;
    }));
    const waiting = all.filter(item => item.state === 'waiting');
    const active = waiting.filter(item => next.now[item.id]);
    const pace = active.reduce((sum, item) => sum + next.now[item.id].speed, 0);
    const left = waiting.reduce((sum, item) => sum + Math.max(0, (next.now[item.id]?.size ?? item.size) - (next.now[item.id]?.loaded ?? item.loaded)), 0);
    const words = [active.length ? t`Loading ${many(active.length, '{n} file', '{n} files')}` : waiting.length ? t('Starting') : t('Nothing is loading'),
      pace && t`${sizeText(pace)} per second`, pace && left && t`${duration(left / pace)} left`, next.speed && t`At most ${speedText(next.speed)}`].filter(Boolean).join(' · ');
    if (total.textContent !== words) fill(total, words);
    element.hidden = !all.length;
    holdAll.hidden = !waiting.length;
    goAll.hidden = !all.some(item => item.state === 'paused');
    tidy.hidden = !all.some(item => item.state === 'done');
    if (hadFocus && !element.hidden && !element.contains(document.activeElement)) host.focusElement(/** @type {HTMLElement} */ (element.querySelector('button:not([hidden])')));
    else if (hadFocus && document.activeElement instanceof HTMLElement && document.activeElement.hidden) host.focusElement(holdAll.hidden ? goAll.hidden ? speed : goAll : holdAll);
  };

  const live = host.live(async () => merge(await host.api(`state${state ? `?version=${state.version}` : ''}`)), draw);
  return { element, load: live.reload };
}
