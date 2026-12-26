/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Guide: every tool with its tips, things to do step by step, and what the buttons and keys do.

import { t } from '../../kit/i18n.js';
import { FLOWS, PAGES, PRIVACY, WALKS } from './content.js';

/** What somebody ticked off. It belongs to this browser. */
const KEY = 'veil.guide.done';

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button, icon } = host;
  /** @typedef {ReturnType<typeof host.tools>['groups'][number]['tools'][number]} Tool */

  const readDone = () => {
    try { const saved = JSON.parse(host.memory.getItem(KEY) || '[]'); return new Set(Array.isArray(saved) ? saved.filter(item => typeof item === 'string').slice(0, 100) : []); } catch { return new Set(); }
  };
  const done = readDone();
  /** @param {string} id @param {boolean} now */
  const tick = (id, now) => {
    if (now) done.add(id); else done.delete(id);
    try { host.memory.setItem(KEY, JSON.stringify([...done])); } catch { /* Then it lasts until the page is closed. */ }
  };
  const allTools = () => host.tools().groups.flatMap(group => group.tools);
  /** @param {string} name @param {string} [size] */
  const sign = (name, size = '') => h('span', { class: `gd-sign ${size}` }, icon(name));
  /** @param {string} href @param {string} label @param {string} symbol @param {string} [about] @param {boolean} [main] */
  const link = (href, label, symbol, about = '', main = false) => h('a', { class: main ? 'button primary' : 'button', href, 'aria-label': about ? `${label}: ${about}` : null }, icon(symbol), label);

  /** Whether something is for this person. @param {{ owner?: boolean }} item */
  const mine = item => !item.owner || host.isOwner;
  /** @param {string} id */
  const stepsOf = id => WALKS[id]?.steps.filter(mine);

  /** What to press for a tool: open it, or switch it on first. @param {Tool} tool @param {string} [demo] */
  const way = (tool, demo = '') => {
    if (tool.open) return link(`#/${tool.id}`, t('Open tool'), 'arrow-right', tool.name);
    if (tool.enabled) return h('p', { class: 'soft small' }, t('It works in the background and has no page.'));
    if (demo) return h('a', { class: 'button', href: demo, 'aria-label': t`Get the desktop app: ${tool.name}` }, icon('download'), t('Get the desktop app'));
    return link(`#/settings/addons/${tool.by_others ? 'addons-by-other-people' : `built-in-addons/${tool.id}`}`, t('Switch on'), 'power', tool.name);
  };

  // --- Every tool ---

  /** @param {Tool} tool @param {string} demo */
  const toolCard = (tool, demo) => h('li', { class: `card stack fill gd-tool${tool.enabled ? '' : ' off'}`, 'data-tool': tool.id },
    h('div', { class: 'gd-head' }, sign(tool.icon), h('div', { class: 'grow' }, h('h3', { class: 'any-name' }, tool.name), !tool.enabled && h('p', { class: 'soft small' }, demo ? t('Not in this demo') : t('Switched off')), tool.by_others && h('p', { class: 'soft small' }, t('By other people')))),
    h('p', {}, tool.description),
    tool.tips.length > 0 && h('details', {}, h('summary', { 'aria-label': t`Tips for ${tool.name}` }, tool.tips.length === 1 ? t('One tip') : t`${tool.tips.length} tips`), h('ul', { class: 'gd-tips' }, tool.tips.map(tip => h('li', {}, icon('lightbulb'), h('span', {}, tip))))),
    h('div', { class: 'gd-way' }, way(tool, demo)));

  let sought = '';
  const list = h('div', { class: 'stack fill' });
  const none = h('p', { class: 'soft', role: 'status' });
  const drawTools = () => {
    const words = sought.toLowerCase().split(/\s+/).filter(Boolean);
    const { groups, demo } = host.tools();
    const found = groups.map(({ name, tools }) => ({ name, tools: tools.filter(tool => { const text = [tool.name, tool.description, ...tool.tips].join('\n').toLowerCase(); return words.every(word => text.includes(word)); }) })).filter(group => group.tools.length);
    fill(list, found.map(({ name, tools }) => h('section', { class: 'stack fill', 'aria-label': name }, h('h2', {}, name), h('ul', { class: 'gd-grid' }, tools.map(tool => toolCard(tool, demo))))));
    fill(none, found.length ? '' : t('No tool fits. Try another word.'));
  };
  const field = host.textField({ label: t('What do you want to do?'), placeholder: t('Subtitles, passwords, receipts …'), maxLength: 100, on: { input: () => { sought = field.input.value; drawTools(); } } });
  field.input.dataset.search = '';
  const drawFirst = () => {
    drawTools();
    return [
      h('p', {}, t('What would you like to know? The search of the homepage finds these pages, too.')),
      h('ul', { class: 'gd-grid' }, PAGES.map(page => {
        const steps = stepsOf(page.id);
        const count = steps?.filter(step => done.has(`${page.id}/${step.id}`)).length || 0;
        return h('li', {}, h('a', { class: 'card gd-page', href: `#/guide/${page.id}` }, sign(page.icon), h('span', { class: 'grow' }, h('strong', {}, page.title), h('span', { class: 'soft small' }, count && steps ? count === steps.length ? t('All done') : t`${count} of ${steps.length} done` : page.text)), icon('chevron-right')));
      })),
      h('h2', {}, t('Every tool')), field.element, list, none,
      h('p', { class: 'soft' }, t('Veil was made by people, with the work of many others.'), ' ', h('a', { href: '#/settings/credits' }, t('See who made Veil')))];
  };

  // --- Step by step ---

  /** @param {string} id */
  const drawWalk = id => {
    const { intro } = WALKS[id];
    const steps = stepsOf(id) || [];
    const bar = h('progress', { max: String(steps.length), 'aria-label': t('How much is done') });
    const text = h('p', { role: 'status' });
    const count = () => {
      const now = steps.filter(step => done.has(`${id}/${step.id}`)).length;
      bar.value = now;
      fill(text, now === steps.length ? t('All done. Enjoy Veil!') : t`${now} of ${steps.length} done`);
    };
    const rows = steps.map((step, index) => {
      const key = `${id}/${step.id}`;
      const row = h('li', { class: 'card gd-step' });
      const mark = button({ label: t('Done'), about: step.title, icon: 'check', pressed: done.has(key), onClick: () => { tick(key, !done.has(key)); mark.setAttribute('aria-pressed', String(done.has(key))); row.classList.toggle('done', done.has(key)); count(); } });
      row.classList.toggle('done', done.has(key));
      fill(row, sign(step.icon), h('div', { class: 'grow stack fill' }, h('h2', {}, `${index + 1}. ${step.title}`), h('p', {}, step.text), h('div', { class: 'row' }, step.href && link(`#/${step.href}`, step.go || t('Open'), 'arrow-right', '', true), mark)));
      return row;
    });
    count();
    return [h('p', {}, intro), h('div', { class: 'stack' }, text, bar), h('ol', { class: 'gd-list' }, rows)];
  };

  const drawFlows = () => {
    const tools = new Map(allTools().map(tool => [tool.id, tool]));
    const { demo } = host.tools();
    return [h('p', {}, t('Every tool can hand its result to the next one. Here are some ideas.')), ...FLOWS.map(flow => h('section', { class: 'card stack fill', 'data-flow': flow.id },
      h('div', { class: 'gd-head' }, sign(flow.icon), h('div', { class: 'grow' }, h('h2', {}, flow.title), h('p', { class: 'soft' }, flow.text))),
      h('ol', { class: 'gd-parts' }, flow.parts.flatMap(({ tool: id, text }) => {
        const tool = tools.get(id);
        return tool ? [h('li', {}, sign(tool.icon, 'small'), h('div', { class: 'grow' }, h('strong', {}, tool.name), h('p', {}, text)))] : [];
      })),
      h('div', { class: 'row' }, [...new Set(flow.parts.map(part => part.tool))].flatMap(id => {
        const tool = tools.get(id);
        if (!tool || (demo && !tool.open)) return [];
        return [tool.open ? link(`#/${id}`, t`Open ${tool.name}`, tool.icon) : link(`#/settings/addons/built-in-addons/${id}`, t`Switch on ${tool.name}`, 'power')];
      }))))];
  };

  /** Made once, because it follows the gamepad. @type {HTMLElement | null} */
  let pad = null;
  /** @type {Record<string, () => (HTMLElement | false)[]>} */
  const draws = {
    start: () => drawWalk('start'), phone: () => drawWalk('phone'), together: drawFlows,
    gamepad: () => [h('p', {}, t('Connect a gamepad and press any button. These are your own buttons, with the letters of your gamepad.')), pad ??= host.padSheet(),
      h('div', { class: 'row' }, link('#/settings/gamepad/buttons', t('Change the buttons'), 'sliders-horizontal'), link('#/settings/gamepad/your-gamepad', t('Test the buttons'), 'gamepad-2'))],
    keyboard: () => [...host.keySheets().map(([title, keys]) => h('section', { class: 'card stack fill' }, h('h2', {}, title), keys)), h('p', { class: 'soft' }, t('Some tools have keys of their own. You find them in the help of the tool.'))],
    privacy: () => [h('ul', { class: 'gd-grid' }, PRIVACY.filter(mine).map(item => h('li', { class: 'card stack fill gd-tool' }, h('div', { class: 'gd-head' }, sign(item.icon), h('h2', { class: 'grow' }, item.title)), h('p', {}, item.text), item.href && h('div', { class: 'gd-way' }, link(`#/${item.href}`, item.go || t('Open'), 'arrow-right')))))],
  };

  let current = '';
  const title = h('h1', { tabIndex: -1 }, host.addon.name);
  const back = button({ label: t('Back'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: () => host.go('') });
  const place = h('div', { class: 'stack fill' });
  fill(host.root, h('div', { class: 'tool gd' }, h('div', { class: 'gd-top' }, back, title), place));
  host.onAction(host.root, ({ action }) => {
    if (action !== 'back' || !current) return false;
    host.go('');
    return true;
  });

  return { canClose: () => true, show: path => {
    const [name = ''] = path.split('/');
    current = Object.hasOwn(draws, name) ? name : '';
    fill(title, PAGES.find(page => page.id === current)?.title || host.addon.name);
    back.hidden = !current;
    fill(place, current ? draws[current]() : drawFirst());
  } };
}
