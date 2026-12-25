/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The homepage. Every card comes from the list of addons, and people choose how it looks.

import { api } from '../kit/api.js';
import { emptyState } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { isFinished, jobs, onNews } from '../kit/events.js';
import { choiceField, switchField } from '../kit/form.js';
import { createLive } from '../kit/live.js';
import { offerCertificateGuide, openConnect } from './connect.js';
import { arrangeTools, createChanger, inOrder, LAYOUTS } from './home-choices.js';
import { openJobs } from './jobs.js';
import { personButton } from './person.js';
import { searchBar } from './search.js';
import { signOf } from './sign.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */
/** @typedef {import('./settings-addons.js').AddonList} AddonList */
/** @typedef {import('./home-choices.js').HomeChoices} HomeChoices */
/** @typedef {{ id: string, name: string, icon: string, from: string }} WidgetInfo */
/** @typedef {WidgetInfo & { value: string, text: string, path: string, part: number | null, addon: string }} Glance */

const QUESTION = 'What would you like to do?';

/** @param {HomeChoices} home @param {Date} [now] @returns {[string, string]} */
export function greetingOf({ greeting, title, subtitle }, now = new Date()) {
  if (greeting === 'none') return ['', ''];
  if (greeting === 'own') return [title || QUESTION, subtitle];
  if (greeting === 'question') return [QUESTION, ''];
  const hour = now.getHours();
  return [hour < 5 ? 'Good night' : hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening', ''];
}

/**
 * @param {Pick<AddonInfo, 'id' | 'name' | 'icon' | 'description'> & { frame?: AddonInfo['frame'], badge?: string }} addon
 * @param {boolean} brief without the description @param {string} [elsewhere] where it is, if it cannot be used here
 */
function card(addon, brief, elsewhere) {
  return h('a', { class: `addon-card ${elsewhere ? 'away' : ''}`, href: elsewhere || `#/${addon.id}`, title: brief ? addon.description : null, data: { addon: addon.id } },
    h('span', { class: 'mark' }, icon(addon.icon)),
    h('span', { class: 'addon-text' }, h('span', { class: 'name' }, addon.name, !elsewhere && signOf(addon)), !brief && h('span', { class: 'soft' }, addon.description), !brief && addon.frame && h('span', { class: 'soft small by' }, `By ${addon.frame.author}`),
      elsewhere && h('span', { class: 'by' }, h('span', { class: 'badge' }, icon('monitor'), 'Desktop app'))));
}

/** @typedef {AddonInfo | import('./settings-addons.js').AddonOverview} Tool */
/** @param {{ name: string, items: Tool[] }[]} groups @param {(addon: Tool) => Element} draw */
function drawGroups(groups, draw) {
  const filled = groups.filter(group => group.items.length);
  return filled.map(group => {
    // Headings only help if there is more than one.
    const title = filled.length > 1 ? group.name : '';
    return h('section', { class: 'group', 'aria-label': title || 'Addons' }, title && h('h2', {}, title), h('div', { class: 'cards' }, group.items.map(draw)));
  });
}

/** @param {AddonList} list */
function groupsOf(list) {
  const { home, categories, demo } = list;
  const brief = home.layout === 'compact' || home.layout === 'minimal';
  const tools = inOrder(list);
  const pinned = tools.filter(addon => home.pinned.includes(addon.id));
  const rest = tools.filter(addon => !pinned.includes(addon));
  const groups = home.grouped && !demo ? [{ name: 'Pinned', items: pinned }, ...Object.entries(categories).map(([key, name]) => ({ name, items: rest.filter(addon => addon.category === key) }))]
    : [{ name: 'Try them now', items: [...pinned, ...rest] }];
  const elements = drawGroups(demo ? [...groups, { name: 'In the desktop app', items: list.all.filter(addon => !addon.enabled) }] : groups, addon => card(addon, brief, demo && 'enabled' in addon && !addon.enabled ? demo.href : ''));
  /** @type {HTMLElement | undefined} */ (elements[0])?.querySelector('.addon-card')?.setAttribute('data-first', '');
  return elements;
}

/** @param {Glance} glance */
function drawGlance({ id, addon, path, icon: sign, name, value, text, part }) {
  const inside = [icon(sign), h('span', { class: 'glance-text' }, h('span', { class: 'soft small' }, name), h('strong', { class: 'cut' }, value), text && h('span', { class: 'soft small cut' }, text)),
    part !== null && h('span', { class: 'glance-bar', 'aria-hidden': 'true' }, bar(part))];
  if (id === 'veil/tasks') return h('button', { type: 'button', class: 'glance', on: { click: openJobs } }, inside);
  return h('a', { class: 'glance', href: `#/${[addon, path].filter(Boolean).join('/')}` }, inside);
}

/** @param {number} part */
function bar(part) {
  const element = h('span', {});
  element.style.setProperty('--part', String(part));
  return element;
}

/** The summaries. They are asked again when something changes, and never by themselves. @param {() => AddonList} list */
function glanceStrip(list) {
  const element = h('ul', { class: 'glances', 'aria-label': 'At a glance', hidden: true });
  const { reload } = createLive({
    load: () => (list().home.widgets.length ? api('/api/home/glances') : Promise.resolve({ glances: [] })),
    draw: (/** @type {{ glances: Glance[] }} */ { glances }) => {
      const at = [...element.children].findIndex(item => item.contains(document.activeElement));
      fill(element, glances.map(glance => h('li', {}, drawGlance(glance))));
      element.hidden = !glances.length;
      if (at >= 0) /** @type {HTMLElement | null} */ (element.children[Math.min(at, glances.length - 1)]?.firstElementChild)?.focus({ preventScroll: true });
    },
    failed: () => {}, // The tools are what matters. The next change asks again.
  });
  const running = () => [...jobs.values()].filter(job => !isFinished(job)).length;
  let known = running();
  const stops = [
    onNews('missed', () => { void reload(); }),
    onNews('jobs', () => { if (running() === known) return; known = running(); if (list().home.widgets.includes('veil/tasks')) void reload(); }),
    ...list().addons.map(addon => onNews(`addon:${addon.id}`, () => { if (list().home.widgets.some(name => name.startsWith(`${addon.id}/`))) void reload(); })),
  ];
  return { element, reload, stop: () => stops.forEach(stop => stop()) };
}

/** Everything that can be changed right here. @param {import('./home-choices.js').Shell} shell @param {() => void} done */
function arranging(shell, done) {
  const change = createChanger(shell, () => {});
  const { home } = shell.list();
  const tools = arrangeTools(shell);
  const element = h('section', { class: 'card arranging', 'aria-label': 'Arrange the homepage' },
    h('div', { class: 'row row-apart' }, h('h2', {}, 'Arrange the homepage'), button({ label: 'Done', kind: 'primary', first: true, onClick: done })),
    choiceField({ label: 'Tools', options: LAYOUTS, value: home.layout, onChange: layout => { void change({ layout }); } }),
    !shell.list().demo && switchField({ label: 'In groups', help: 'Otherwise all tools are in one list, in your own order.', checked: home.grouped, onChange: grouped => { void change({ grouped }); } }).element,
    h('p', { class: 'soft small' }, 'Move the tools with the arrows, or drag them with a mouse. Tools with a pin come first.'), tools.element,
    h('div', {}, h('a', { class: 'button', href: '#/settings/navigation' }, icon('sliders-horizontal'), 'Greeting, summaries and more')));
  return { element, draw: tools.draw };
}

/**
 * @param {import('./home-choices.js').Shell & { search: () => void }} shell
 * @param {import('./connect.js').Network} network
 * @param {() => void} refresh
 */
export function homePage(shell, network, refresh) {
  const { list } = shell;
  const { demo } = list();
  const open = () => { void openConnect(refresh); };
  const title = h('h1', { tabIndex: -1 });
  const subtitle = h('p', { class: 'soft home-subtitle' });
  const strip = glanceStrip(list);
  const tools = h('div', { class: 'home-tools' });
  const place = h('div', { class: 'home-arrange' });
  /** @type {ReturnType<typeof arranging> | null} */
  let open_ = null;
  const arrange = button({ label: 'Arrange', icon: 'sliders-horizontal', onClick: () => {
    open_ = open_ ? null : arranging(shell, () => arrange.click());
    arrange.setAttribute('aria-expanded', String(!!open_));
    fill(place, open_?.element);
    if (open_) /** @type {HTMLElement | null} */ (place.querySelector('[data-first]'))?.focus(); else arrange.focus();
  } });
  arrange.className = 'pill';
  arrange.setAttribute('aria-expanded', 'false');
  const connect = button({ label: 'Connect a phone', icon: 'smartphone', onClick: open });
  connect.className = 'pill';
  const element = h('div', { class: 'home' },
    h('header', { class: 'home-head' }, h('div', { class: 'home-title' }, title, subtitle), searchBar(shell.search),
      h('div', { class: 'status' },
        personButton(list),
        !demo && [h('button', { type: 'button', class: `pill ${network.enabled ? 'on' : ''}`, on: { click: open } }, icon(network.enabled ? 'wifi' : 'monitor'), network.enabled ? 'Open to your Wi-Fi' : 'Only on this computer'),
          connect, h('a', { class: 'pill', href: '#/settings/addons' }, icon('blocks'), 'Manage addons')], arrange)),
    demo ? h('section', { class: 'card demo-note', 'aria-label': 'About this demo' }, h('div', { class: 'stack stack-tight' }, h('h2', {}, 'This is Veil in your browser'),
      h('p', { class: 'soft' }, 'These are the real tools. What you do here stays in this browser. Tools for your own files need the free desktop app.')),
    h('a', { class: 'button primary', href: demo.href }, icon('download'), 'Get Veil')) : offerCertificateGuide(),
    place, strip.element, tools);
  const draw = () => {
    const now = list();
    const [large, small] = greetingOf(now.home);
    title.textContent = large || 'Home';
    title.classList.toggle('hidden-label', !large);
    subtitle.textContent = small;
    subtitle.hidden = !small;
    element.dataset.layout = now.home.layout;
    const active = tools.contains(document.activeElement) ? /** @type {HTMLElement} */ (document.activeElement).dataset.addon : '';
    fill(tools, now.addons.some(addon => addon.has_page) ? groupsOf(now)
      : emptyState({ icon: 'blocks', title: 'All addons are switched off', text: 'Choose in the settings what you would like to use.', action: { label: 'Choose addons', run: () => { location.hash = '#/settings/addons'; } } }));
    if (active) /** @type {HTMLElement | null} */ (tools.querySelector(`[data-addon="${active}"]`))?.focus({ preventScroll: true });
    open_?.draw();
    void strip.reload();
  };
  draw();
  return { element, draw, stop: strip.stop };
}
