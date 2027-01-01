/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A chat in the middle, and what somebody wants to see next to it: all chats on the left, and the settings of this one on the right.

import { t } from '../../kit/i18n.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').View} View */
/** @typedef {'side' | 'panel'} Name */

// In rem, so that larger letters need more room, too.
const ONE = 50; // A chat with one panel next to it.
const TWO = 76; // With both.
const LEAST = 30; // Below this, there is nothing that could distract.
const ICONS = { side: 'panel-left', panel: 'sliders-horizontal' };

/**
 * A panel stands next to the chat if there is room and this person wants it. Otherwise it slides over the chat for a moment.
 * @param {Host} host @param {HTMLElement} talk @param {Record<Name, HTMLElement>} panels
 */
export function createWorkspace(host, talk, panels) {
  const { h, button } = host;
  /** @type {View} */
  let view = { side: false, panel: false, focus: false };
  let room = 0;
  let here = false;
  /** What slides over the chat now. @type {{ name: Name, close: () => void } | null} */
  let drawer = null;
  const names = { side: t('Chats'), panel: t('Settings of this chat') };
  const places = { side: h('div', { class: 'chat-dock chat-dock-side' }, panels.side), panel: h('div', { class: 'chat-dock chat-dock-panel' }, panels.panel) };
  const element = h('div', { class: 'chat-space' }, places.side, talk, places.panel);

  /** @param {Name} name @param {string} key */
  const switchFor = (name, key) => {
    const made = button({ label: `${names[name]} (${key})`, icon: ICONS[name], iconOnly: true, kind: 'quiet', onClick: () => toggle(name) });
    made.setAttribute('aria-label', names[name]);
    made.setAttribute('aria-keyshortcuts', key.replace('Ctrl', 'Control'));
    return made;
  };
  const buttons = { side: switchFor('side', 'Ctrl+B'), panel: switchFor('panel', 'Ctrl+Shift+E') };
  const focus = button({ label: `${t('Only the chat')} (Ctrl+Shift+F)`, icon: 'maximize', iconOnly: true, kind: 'quiet', onClick: () => only(!view.focus) });
  focus.setAttribute('aria-label', t('Only the chat'));
  focus.setAttribute('aria-keyshortcuts', 'Control+Shift+F');

  const fits = (/** @type {Name} */ name) => room >= (view[name === 'side' ? 'panel' : 'side'] ? TWO : ONE);
  /** Whether a panel stands next to the chat. If only one has room, the chats are more important. @param {Name} name */
  const docked = name => !view.focus && view[name] && (name === 'side' ? room >= ONE : fits('panel'));
  const draw = () => {
    for (const name of /** @type {Name[]} */ (['side', 'panel'])) {
      places[name].hidden = !docked(name);
      element.toggleAttribute(`data-${name}`, docked(name));
      buttons[name].setAttribute('aria-expanded', String(docked(name) || drawer?.name === name));
    }
    const calm = view.focus && room >= LEAST;
    focus.hidden = room < LEAST;
    focus.setAttribute('aria-pressed', String(calm));
    element.toggleAttribute('data-calm', calm);
    if (here) host.setCalm(calm);
  };
  /** @param {Partial<View>} next */
  const set = next => {
    view = { ...view, ...next };
    draw();
    void host.attempt(() => host.api('view', { view: next }));
  };
  /** @param {Name} name */
  const slide = async name => {
    const dialog = host.openDialog({ title: names[name], content: [panels[name]], className: `chat-drawer chat-drawer-${name}` });
    dialog.body.classList.add('fill');
    drawer = { name, close: dialog.close };
    draw();
    await dialog.closed;
    drawer = null;
    places[name].append(panels[name]);
    draw();
  };
  /** @param {Name} name */
  const toggle = name => {
    if (drawer) { const same = drawer.name === name; drawer.close(); if (same) return; }
    if (docked(name)) { const inside = places[name].contains(document.activeElement); set({ [name]: false }); if (inside) buttons[name].focus(); return; }
    // Whoever opens a panel does not want to see the chat alone any more.
    if (view.focus && room >= ONE) { set({ focus: false, side: name === 'side', panel: name === 'panel' }); return; }
    if (room >= ONE && fits(name)) { set({ [name]: true }); return; }
    void slide(name);
  };
  /** @param {boolean} on */
  const only = on => { drawer?.close(); set({ focus: on }); };

  const size = new ResizeObserver(() => {
    const next = element.clientWidth / parseFloat(getComputedStyle(document.documentElement).fontSize);
    if (Math.abs(next - room) < 0.01 || !element.clientWidth) return;
    room = next;
    draw();
  });
  size.observe(element);
  host.signal.addEventListener('abort', () => size.disconnect());

  document.addEventListener('keydown', event => {
    if (!here || !event.ctrlKey || event.altKey || event.metaKey || event.repeat || !element.checkVisibility()) return;
    const key = event.key.toLowerCase();
    const wish = !event.shiftKey ? (key === 'b' ? () => toggle('side') : null) : key === 'e' ? () => toggle('panel') : key === 'f' ? () => only(!view.focus) : null;
    if (!wish) return;
    event.preventDefault();
    wish();
  }, { signal: host.signal });
  host.onAction(element, ({ action }) => {
    if (action === 'extra') toggle('side');
    else if (action === 'menu') toggle('panel');
    else if (action === 'back' && view.focus) only(false);
    else return false;
    return true;
  });
  host.showPrompts(element, [[['south'], t('Select')], [['west'], names.side], [['start'], t('Settings')], [['north'], t('Search')], [['east'], t('Back')]]);
  draw();
  return {
    element, buttons, focus, toggle,
    /** Show a panel, if it is not there yet. @param {Name} name */
    reveal: name => { if (!docked(name) && drawer?.name !== name) toggle(name); },
    /** What this person wanted to see the last time. @param {View} next */
    use: next => { view = { ...next }; draw(); },
    /** Whether the page is shown. @param {boolean} on */
    show: on => { here = on; if (on) draw(); },
    /** Close what slid over the chat, because somebody chose something in it. */
    settle: () => drawer?.close(),
  };
}
