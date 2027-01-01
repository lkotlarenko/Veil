/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The homepage. Every card comes from the list of addons, and people choose how it looks.

import { api } from '../kit/api.js';
import { attempt } from '../kit/attempt.js';
import { emptyState } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { isFinished, listedJobs, onNews } from '../kit/events.js';
import { learn, t } from '../kit/i18n.js';
import { createLive } from '../kit/live.js';
import { prefs } from '../kit/prefs.js';
import { isRemote } from '../kit/remote.js';
import { inOrder } from './home-choices.js';
import { openJobs } from './jobs.js';
import { personButton } from './person.js';
import { searchBar } from './search-bar.js';
import { signOf } from './sign.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */
/** @typedef {import('./settings-addons.js').AddonList} AddonList */
/** @typedef {import('./home-choices.js').HomeChoices} HomeChoices */
/** @typedef {{ id: string, name: string, icon: string, from: string }} WidgetInfo */
/** @typedef {WidgetInfo & { value: string, text: string, path: string, part: number | null, addon: string, picture: string, moving: string, again: boolean }} Glance */

const QUESTION = t('What would you like to do?');

/** @param {HomeChoices} home @param {Date} [now] @param {string} [name] who is there @returns {[string, string]} */
export function greetingOf({ greeting, title, subtitle }, now = new Date(), name = '') {
  if (greeting === 'none') return ['', ''];
  if (greeting === 'own') return [title || QUESTION, subtitle];
  if (greeting === 'question') return [QUESTION, ''];
  const hour = now.getHours();
  if (greeting === 'name' && name) return [hour < 5 ? t`Good night, ${name}` : hour < 12 ? t`Good morning, ${name}` : hour < 18 ? t`Good afternoon, ${name}` : t`Good evening, ${name}`, ''];
  return [hour < 5 ? t('Good night') : hour < 12 ? t('Good morning') : hour < 18 ? t('Good afternoon') : t('Good evening'), ''];
}

/**
 * @param {Pick<AddonInfo, 'id' | 'name' | 'icon' | 'description'> & { frame?: AddonInfo['frame'], badge?: string }} addon
 * @param {boolean} brief without the description @param {string} [elsewhere] where it is, if it cannot be used here
 */
function card(addon, brief, elsewhere) {
  return h('a', { class: `addon-card ${elsewhere ? 'away' : ''}`, href: elsewhere || `#/${addon.id}`, title: brief ? addon.description : null, data: { addon: addon.id } },
    h('span', { class: 'mark' }, icon(addon.icon)),
    h('span', { class: 'addon-text' }, h('span', { class: 'name' }, addon.name, !elsewhere && signOf(addon)), !brief && h('span', { class: 'soft' }, addon.description), !brief && addon.frame && h('span', { class: 'soft small by' }, t`By ${addon.frame.author}`),
      elsewhere && h('span', { class: 'by' }, h('span', { class: 'badge' }, icon('monitor'), t('Desktop app')))));
}

/** @typedef {AddonInfo | import('./settings-addons.js').AddonOverview} Tool */
/** @param {{ name: string, items: Tool[] }[]} groups @param {(addon: Tool) => Element} draw */
function drawGroups(groups, draw) {
  const filled = groups.filter(group => group.items.length);
  return filled.map(group => {
    // Headings only help if there is more than one.
    const title = filled.length > 1 ? group.name : '';
    return h('section', { class: 'group', 'aria-label': title || t('Addons') }, title && h('h2', {}, title), h('div', { class: 'cards' }, group.items.map(draw)));
  });
}

/** @param {AddonList} list */
function groupsOf(list) {
  const { home, categories, demo } = list;
  const brief = home.layout === 'compact' || home.layout === 'minimal' || !home.descriptions;
  const tools = inOrder(list).filter(addon => !addon.aside || !list.bar.hidden.includes(addon.id));
  const pinned = tools.filter(addon => home.pinned.includes(addon.id));
  const rest = tools.filter(addon => !pinned.includes(addon));
  const groups = home.grouped && !demo ? [{ name: t('Pinned'), items: pinned }, ...Object.entries(categories).map(([key, name]) => ({ name, items: rest.filter(addon => addon.category === key) }))]
    : [{ name: t('Try them now'), items: [...pinned, ...rest] }];
  const elements = drawGroups(demo ? [...groups, { name: t('In the desktop app'), items: list.all.filter(addon => !addon.enabled) }] : groups, addon => card(addon, brief, demo && 'enabled' in addon && !addon.enabled ? demo.href : ''));
  /** @type {HTMLElement | undefined} */ (elements[0])?.querySelector('.addon-card')?.setAttribute('data-first', '');
  return elements;
}

/** One summary, and how to stop it if it does something by itself. @param {Glance} glance @param {(id: string) => void} again @returns {{ parts: (Element | false)[], stop?: () => void }} */
function drawGlance({ id, addon, path, icon: sign, name, value, text, part, picture, moving, again: more }, again) {
  const href = `#/${[addon, path].filter(Boolean).join('/')}`;
  if (id === 'veil/computer') {
    const place = h('a', { class: 'glance glance-computer', href }, icon(sign), h('span', { class: 'glance-text' }, h('span', { class: 'soft small' }, name), h('strong', {}, t('One moment…'))));
    let stop = () => {};
    let over = false;
    void import('./home-computer.js').then(({ watchComputer }) => { if (!over) stop = watchComputer(place, name); }, () => {});
    return { parts: [place], stop: () => { over = true; stop(); } };
  }
  const sign_ = picture ? pictureOf(addon, picture, moving) : icon(sign);
  const inside = [sign_, h('span', { class: 'glance-text' }, h('span', { class: 'soft small' }, name), h('strong', { class: 'cut' }, value), text && h('span', { class: 'soft small cut' }, text)),
    part !== null && h('span', { class: 'glance-bar', 'aria-hidden': 'true' }, bar(part))];
  if (id === 'veil/tasks') return { parts: [h('button', { type: 'button', class: 'glance', on: { click: openJobs } }, inside)] };
  const next = more && button({ label: t('Show another one'), about: name, icon: 'shuffle', iconOnly: true, kind: 'quiet', onClick: () => again(id) });
  if (next) next.classList.add('glance-again');
  return { parts: [h('a', { class: `glance ${picture ? 'pictured' : ''} ${more ? 'large' : ''}`, href }, inside), next] };
}

/** A small picture of an addon. It is blurred like all others, and only moves for people who like that. @param {string} addon @param {string} picture @param {string} moving */
function pictureOf(addon, picture, moving) {
  const address = (/** @type {string} */ path) => `/api/addons/${addon}/${path}`;
  const calm = document.documentElement.dataset.motion !== 'full';
  const image = h('img', { class: 'private', src: address(moving && !calm ? moving : picture), alt: '', draggable: false, decoding: 'async', on: { error: () => { if (image.src.endsWith(address(picture))) image.remove(); else image.src = address(picture); } } });
  return h('span', { class: 'glance-picture' }, image);
}

/** @param {number} part */
function bar(part) {
  const element = h('span', {});
  element.style.setProperty('--part', String(part));
  return element;
}

/** The summaries. They are asked again when something changes, and never by themselves. @param {() => AddonList} list */
function glanceStrip(list) {
  const element = h('ul', { class: 'glances', 'aria-label': t('At a glance'), hidden: true });
  /** @type {(() => void)[]} */
  let ends = [];
  const end = () => { ends.forEach(stop => stop()); ends = []; };
  /** @param {Glance} glance */
  const fillOne = glance => { const { parts, stop } = drawGlance(glance, another); if (stop) ends.push(stop); return parts; };
  /** Ask one of them for something else. @param {string} id */
  const another = id => { void attempt(async () => {
    const { glances: [glance] } = /** @type {{ glances: Glance[] }} */ (await api(`/api/home/glances?only=${encodeURIComponent(id)}`));
    const place = element.querySelector(`[data-glance="${CSS.escape(id)}"]`);
    if (!place || !glance) { void reload(); return; }
    fill(/** @type {HTMLElement} */ (place), fillOne(glance));
    /** @type {HTMLElement | null} */ (place.querySelector('.glance-again'))?.focus({ preventScroll: true });
  }); };
  const { reload } = createLive({
    load: () => (list().home.widgets.length ? api('/api/home/glances') : Promise.resolve({ glances: [] })),
    draw: (/** @type {{ glances: Glance[] }} */ { glances }) => {
      const at = [...element.children].findIndex(item => item.contains(document.activeElement));
      end();
      fill(element, glances.map(glance => h('li', { data: { glance: glance.id } }, fillOne(glance))));
      element.hidden = !glances.length;
      if (at >= 0) /** @type {HTMLElement | null} */ (element.children[Math.min(at, glances.length - 1)]?.firstElementChild)?.focus({ preventScroll: true });
    },
    failed: () => {}, // The tools are what matters. The next change asks again.
  });
  const running = () => listedJobs().filter(job => !isFinished(job)).length;
  let known = running();
  const stops = [
    onNews('missed', () => { void reload(); }),
    onNews('jobs', () => { if (running() === known) return; known = running(); if (list().home.widgets.includes('veil/tasks')) void reload(); }),
    ...list().addons.map(addon => onNews(`addon:${addon.id}`, () => { if (list().home.widgets.some(name => name.startsWith(`${addon.id}/`))) void reload(); })),
  ];
  return { element, reload, stop: () => { end(); stops.forEach(stop => stop()); } };
}

/**
 * @param {import('./home-choices.js').Shell & { search: () => void }} shell
 * @param {import('./connect.js').Network} network
 * @param {() => void} refresh
 */
export function homePage(shell, network, refresh) {
  const { list } = shell;
  const { demo } = list();
  const open = () => attempt(async () => { await learn('shell'); await (await import('./connect.js')).openConnect(refresh); });
  const title = h('h1', { tabIndex: -1 });
  const subtitle = h('p', { class: 'soft home-subtitle' });
  const strip = glanceStrip(list);
  const tools = h('div', { class: 'home-tools' });
  const place = h('div', { class: 'home-arrange' });
  /** @type {ReturnType<typeof import('./home-arrange.js').arranging> | null} */
  let open_ = null;
  const arrange = button({ label: t('Arrange'), icon: 'sliders-horizontal', onClick: () => attempt(async () => {
    await learn('shell');
    const { arranging } = await import('./home-arrange.js');
    open_ = open_ ? null : arranging(shell, () => arrange.click());
    arrange.setAttribute('aria-expanded', String(!!open_));
    fill(place, open_?.element);
    if (open_) /** @type {HTMLElement | null} */ (place.querySelector('[data-first]'))?.focus(); else arrange.focus();
  }) });
  arrange.className = 'pill';
  arrange.setAttribute('aria-expanded', 'false');
  const connect = button({ label: t('Connect a phone'), icon: 'smartphone', onClick: open });
  connect.className = 'pill';
  const newer = button({ label: '', icon: 'sparkles', onClick: () => attempt(async () => { await learn('shell'); await (await import('./upkeep.js')).openUpdate(); }) });
  newer.className = 'pill on';
  // Offered once on a device that came over the network.
  const guide = h('div', { hidden: true });
  if (!demo && location.protocol === 'https:' && !isRemote() && !prefs.guideSeen) void learn('shell').then(() => import('./connect.js')).then(({ certificateOffer }) => { guide.append(certificateOffer(() => { guide.hidden = true; })); guide.hidden = false; }, () => {});
  const element = h('div', { class: 'home' },
    h('header', { class: 'home-head' }, h('div', { class: 'home-title' }, title, subtitle), searchBar(shell.search),
      h('div', { class: 'status' },
        personButton(list), newer,
        !demo && [h('button', { type: 'button', class: `pill ${network.enabled ? 'on' : ''}`, on: { click: open } }, icon(network.enabled ? 'wifi' : 'monitor'), network.enabled ? t('Open to your Wi-Fi') : t('Only on this computer')),
          connect, h('a', { class: 'pill', href: '#/settings/addons' }, icon('blocks'), t('Manage addons'))], arrange)),
    demo ? h('section', { class: 'card demo-note', 'aria-label': t('About this demo') }, h('div', { class: 'stack stack-tight' }, h('h2', {}, t('This is Veil in your browser')),
      h('p', { class: 'soft' }, t('These are the real tools. What you do here stays in this browser. Tools for your own files need the free desktop app.'))),
    h('a', { class: 'button primary', href: demo.href }, icon('download'), t('Get Veil'))) : guide,
    place, strip.element, tools);
  const draw = () => {
    const now = list();
    const [large, small] = greetingOf(now.home, new Date(), now.person.name);
    title.textContent = large || t('Home');
    title.classList.toggle('hidden-label', !large);
    subtitle.textContent = small;
    subtitle.hidden = !small;
    newer.hidden = !now.update;
    fill(newer, icon('sparkles'), t`Veil ${now.update || ''} is here`);
    element.dataset.layout = now.home.layout;
    const active = tools.contains(document.activeElement) ? /** @type {HTMLElement} */ (document.activeElement).dataset.addon : '';
    fill(tools, now.addons.some(addon => addon.has_page) ? groupsOf(now)
      : emptyState({ icon: 'blocks', title: t('All addons are switched off'), text: t('Choose in the settings what you would like to use.'), action: { label: t('Choose addons'), run: () => { location.hash = '#/settings/addons'; } } }));
    if (active) /** @type {HTMLElement | null} */ (tools.querySelector(`[data-addon="${active}"]`))?.focus({ preventScroll: true });
    open_?.draw();
    void strip.reload();
  };
  draw();
  return { element, draw, stop: strip.stop };
}
