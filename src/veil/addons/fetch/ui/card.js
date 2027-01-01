/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One download: what it is, how far it is with every connection, what goes wrong, and where the finished file can go.

import { number, t } from '../../kit/i18n.js';
import { askSum, createBar, duration, percent, say, signOf } from './parts.js';
import { createSites } from './sites.js';
import { speeds } from './speeds.js';

/**
 * @typedef {import('./parts.js').Item} Item
 * @typedef {import('./parts.js').Now} Now
 * @typedef {{ element: HTMLElement, draw: (item: Item, now?: Now) => void }} Card
 * @typedef {{ change: (path: string, data: Record<string, unknown>) => Promise<boolean>, send: (path: string, data: Record<string, unknown>) => Promise<void>, reload: () => Promise<void>, remove: (items: Item[]) => Promise<void>,
 *   items: () => Item[], single: (item: Item) => import('./parts.js').Package | undefined, keeps: () => boolean, selected: () => Set<number> | null, select: (id: number, on: boolean) => void }} Desk What the cards need of the list
 */

/** @type {[string, string, string][]} */
export const PLACES = [['first', t('To the top'), 'arrow-up'], ['up', t('Up'), 'chevron-up'], ['down', t('Down'), 'chevron-down'], ['last', t('To the end'), 'arrow-down']];
/** What is offered with one press beside a finished file, if it is switched on and takes such files. Everything else is one step further. */
const QUICK = ['tunes', 'editor'];

/** As other addons get it. @param {Item} item */
export const fileOf = item => ({ id: item.id, name: item.saved, kind: item.kind, size: item.size, thumb: '' });

/** @param {import('./parts.js').Host} host @param {Desk} desk */
export function createCards(host, desk) {
  const { h, fill, button, icon, sizeText, choose, askText, toast, attempt } = host;
  const { speedText, askSpeed } = speeds(host);
  const sites = createSites(host);

  /** @param {Item} item @param {Now} [now] @returns {[string, string]} the kind and the name of what happens now */
  function stage(item, now) {
    if (item.state === 'failed') return ['bad', item.checked === 'wrong' ? t('Wrong checksum') : t('Failed')];
    if (item.state === 'done') return item.checked === 'wrong' ? ['bad', t('Wrong checksum')] : ['good', t('Done')];
    if (item.state === 'paused') return ['wait', t('Paused')];
    if (!now) return ['wait', t('Waiting')];
    return /** @type {Record<Now['doing'], [string, string]>} */ ({ resolving: ['busy', t('Connecting')], loading: ['busy', t('Downloading')], waiting: ['wait', t('Trying again soon')], checking: ['busy', t('Verifying')], unpacking: ['busy', t('Unpacking')] })[now.doing];
  }
  /** @param {Item} item @param {Now} [now] */
  const describe = (item, now) => {
    if (item.state === 'done') return [sizeText(item.size), item.checked === 'right' && t('The checksum is right'), item.unpacked && t`Unpacked into “${item.unpacked}”`, item.note, desk.single(item)?.place].filter(Boolean).join(' · ');
    const size = now?.size ?? item.size, loaded = now?.loaded ?? item.loaded;
    const amount = size >= 0 ? (loaded ? t`${sizeText(loaded)} of ${sizeText(size)}` : sizeText(size)) : loaded ? sizeText(loaded) : '';
    const moving = now?.doing === 'loading' && now.speed;
    return [amount, loaded && size > 0 && percent(loaded / size), moving && t`${sizeText(now.speed)} per second`, moving && size > loaded && t`${duration((size - loaded) / now.speed)} left`,
      now?.doing === 'waiting' && t('The server does not answer'), item.limit && t`Limited to ${speedText(item.limit)}`, item.host].filter(Boolean).join(' · ');
  };
  /** One login is enough for every file of this site. @param {Item} item */
  const signIn = async item => { if (await sites.signIn({ id: item.id }, item.host)) await desk.change('retry', { ids: desk.items().filter(other => other.state === 'failed' && other.host === item.host && other.checked !== 'wrong').map(other => other.id) }); };
  /** @param {Item} item */
  const openSeen = item => attempt(async () => { const { addon, page } = await host.api('seen', { id: item.id }); location.hash = `#/${addon}${page ? `/${page}` : ''}`; });
  /** @param {Item[]} items */
  const use = items => host.sendTo(items.map(fileOf), [], { save: true });
  /** @param {Item} item */
  const usable = item => item.ready && (desk.keeps() || (!!item.kind && host.canSend([fileOf(item)])));

  /** @param {Item} first @returns {Card} */
  function create(first) {
    let item = first;
    const box = h('input', { type: 'checkbox', on: { change: () => desk.select(item.id, box.checked) } });
    const sign = h('span', { class: 'fetch-type' });
    const name = h('p', { class: 'any-name' });
    const pill = h('span', { class: 'fetch-stage' });
    const note = h('span', { class: 'soft small any-name' });
    const count = h('span', { 'aria-hidden': 'true' }), counted = h('span', { class: 'hidden-label' });
    const lines = h('span', { class: 'fetch-stage', data: { kind: 'count' } }, count, counted);
    const bar = createBar(host);
    const problem = h('div', { class: 'row fetch-problem' });
    const hold = button({ label: t('Pause'), about: item.name, icon: 'pause', iconOnly: true, kind: 'quiet', onClick: () => { void desk.change(item.state === 'waiting' ? 'pause' : 'resume', { ids: [item.id] }); } });
    const quick = h('span', { class: 'row fetch-tools' });
    const save = button({ label: t('Save on this device'), about: item.name, icon: 'download', iconOnly: true, kind: 'quiet', onClick: () => { h('a', { href: host.url(`file/${item.id}`), download: '' }).click(); } });
    const more = button({ label: t('More'), about: item.name, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void menu(item); } });
    const element = h('li', { class: 'fetch-item', data: { item: `item/${first.id}` } }, box, sign, h('div', { class: 'grow stack stack-tight fill' }, name, bar.element, h('div', { class: 'row fetch-facts' }, pill, lines, note)), h('div', { class: 'row actions' }, quick, hold, save, more), problem);
    let shape = '';
    return { element, draw: (next, now) => {
      item = next;
      const running = item.state === 'waiting' ? now : undefined;
      const shown = item.state === 'done' ? item.saved : item.name;
      say(name, shown);
      const size = running?.size ?? item.size, loaded = running?.loaded ?? item.loaded;
      bar.element.hidden = item.state === 'done' || (item.state === 'failed' && !item.loaded);
      if (!bar.element.hidden) bar.draw({ name: shown, size, loaded, parts: running?.doing === 'loading' ? running.parts : [], busy: !!running && running.doing !== 'waiting' });
      const [kind, word] = stage(item, running);
      pill.dataset.kind = kind;
      say(pill, word);
      say(note, describe(item, running));
      lines.hidden = !(running?.doing === 'loading' && running.connections > 1);
      if (running && !lines.hidden) { say(count, `${number(running.connections)}×`); say(counted, t`${running.connections} connections`); }
      const selected = desk.selected();
      box.hidden = !selected;
      box.checked = !!selected?.has(item.id);
      const look = [item.state, item.checked, item.ready, item.name, item.note, item.login, item.seen?.id, desk.keeps()].join();
      if (look === shape) return;
      shape = look;
      const had = element.contains(document.activeElement);
      box.setAttribute('aria-label', item.name);
      const [picture, colour] = signOf(item);
      sign.dataset.kind = colour;
      fill(sign, icon(picture));
      const wrong = item.checked === 'wrong', bad = item.state === 'failed';
      problem.hidden = !bad && !(item.state === 'done' && wrong);
      fill(problem, icon('triangle-exclamation-point'), h('span', { class: 'grow' }, bad ? item.note : t('The file is not the one that belongs to the checksum. Do not open it.')),
        bad && item.login && !item.plain && button({ label: t('Sign in'), about: item.host, icon: 'key-round', onClick: () => { void signIn(item); } }),
        bad && button({ label: wrong ? t('Download it again') : t('Try again'), about: item.name, icon: 'rotate-cw', onClick: () => { void desk.change('retry', { ids: [item.id] }); } }));
      const label = item.state === 'waiting' ? t('Pause') : t('Continue');
      hold.hidden = item.state === 'done' || bad;
      hold.setAttribute('aria-label', `${label}: ${item.name}`);
      hold.title = label;
      fill(hold, icon(item.state === 'waiting' ? 'pause' : 'play'));
      save.hidden = !item.ready;
      more.setAttribute('aria-label', `${t('More')}: ${item.name}`);
      const openers = item.ready && item.kind && !wrong ? host.openers(item.kind).filter(({ id }) => QUICK.includes(id) && id !== item.seen?.id) : [];
      fill(quick, item.seen && !wrong && button({ label: t`Open in ${item.seen.name}`, about: item.saved, icon: 'external-link', iconOnly: true, kind: 'quiet', onClick: () => { void openSeen(item); } }),
        openers.map(({ id, icon: signed, action }) => button({ label: action, about: item.saved, icon: signed, iconOnly: true, kind: 'quiet', onClick: () => host.openIn(id, [fileOf(item)]) })),
        usable(item) && !wrong && button({ label: t('Use in another tool'), about: item.saved, icon: 'wrench', iconOnly: true, kind: 'quiet', onClick: () => { void use([item]); } }));
      if (had && (!element.contains(document.activeElement) || element.querySelector('button[hidden]:focus'))) more.focus();
    } };
  }

  /** Everything that can be done with one download. @param {Item} item */
  async function menu(item) {
    const wrong = item.state === 'failed' && item.checked === 'wrong';
    const open = item.state !== 'done';
    const next = await choose(item.name, [
      ...(wrong ? [{ value: 'keep-anyway', label: t('Keep the file anyway'), icon: 'check', note: t('Only if you know why the checksum differs.') }] : []),
      ...(item.state === 'failed' && !wrong && !item.plain ? [{ value: 'login', label: t('Sign in to site'), icon: 'key-round', note: item.host }] : []),
      ...(open ? PLACES.map(([value, label, sign]) => ({ value: `move ${value}`, label, icon: sign })) : []),
      ...(open ? [{ value: 'limit', label: t('Speed limit'), icon: 'gauge', note: speedText(item.limit) }, { value: 'name', label: t('Rename'), icon: 'pencil' }] : []),
      { value: 'sum', label: item.checksum ? t('Change the checksum') : t('Compare a checksum'), icon: 'shield-check' },
      { value: 'remove', label: t('Remove'), icon: 'trash', danger: true, note: open ? t('What was loaded so far is deleted.') : item.here ? t('The file is deleted.') : t('The file stays where it is.') },
    ]);
    if (!next) return;
    if (next === 'keep-anyway') await desk.change(next, { id: item.id });
    else if (next === 'login') await signIn(item);
    else if (next.startsWith('move ')) { const alone = desk.single(item); await desk.change('move', { ...(alone ? { package: alone.id } : { id: item.id }), where: next.slice(5) }); }
    else if (next === 'limit') { const speed = await askSpeed(t('Speed limit for this file'), item.limit); if (speed !== undefined) await desk.change('limit', { id: item.id, speed }); }
    else if (next === 'name') await askText({ title: t('Rename'), label: t('File name'), value: item.name, confirm: t('Rename'), maxLength: 200 }, name => desk.send('rename', { id: item.id, name }));
    else if (next === 'sum') await askSum(host, item.checksum, async checksum => {
      const { job } = await host.api('checksum', { id: item.id, checksum });
      if (job) host.watchJob(job, now => { if (now.state === 'succeeded') toast(now.result.right ? t`“${item.saved}” is right.` : t`“${item.saved}” is not the file that belongs to this checksum. Do not open it.`, { problem: !now.result.right }); if (now.state === 'failed') toast(now.error, { problem: true }); });
      await desk.reload();
    });
    else if (next === 'remove') await desk.remove([item]);
  }

  return { create, use, usable, openSeen };
}
