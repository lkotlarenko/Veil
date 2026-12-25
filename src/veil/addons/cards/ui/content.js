/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Builds what a card shows from the tree that Veil sends. No text of a card is ever read as HTML here.

import { t } from '../../kit/i18n.js';

/**
 * @typedef {string | [string, Record<string, any>, Node[]]} Node see content.py
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 */

const KEPT = new Set(['b', 'i', 'u', 's', 'sub', 'sup', 'small', 'mark', 'br', 'hr', 'p', 'div', 'span', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'dl', 'dt', 'dd',
  'blockquote', 'pre', 'code', 'kbd', 'table', 'thead', 'tbody', 'tfoot', 'tr', 'td', 'th', 'caption', 'ruby', 'rt', 'rp', 'details', 'summary']);
const LOOKS = new Set(['gap', 'solved', 'bold', 'italic', 'under']);
const TONES = new Set(['red', 'green', 'amber', 'blue']);

/** Plays the sounds of a card one after another. */
export function createPlayer() {
  /** @type {HTMLAudioElement | null} */
  let audio = null;
  /** @type {string[]} */
  let waiting = [];
  const next = () => {
    const url = waiting.shift();
    if (!url) { audio = null; return; }
    audio = new Audio(url);
    audio.addEventListener('ended', next, { once: true });
    audio.addEventListener('error', next, { once: true });
    audio.play().catch(() => { waiting = []; }); // Some browsers want a touch first.
  };
  const stop = () => { waiting = []; audio?.pause(); audio = null; };
  /** @param {string[]} urls */
  const play = urls => { stop(); waiting = [...urls]; next(); };
  return { stop, play };
}

/** @param {Host} host @param {ReturnType<typeof createPlayer>} player */
export function createContent(host, player) {
  const { h, icon, button } = host;

  /**
   * @param {Node[]} tree
   * @param {HTMLElement} [typed] what stands where the answer is typed
   * @returns {{ element: HTMLElement, sounds: string[] }}
   */
  const draw = (tree, typed) => {
    /** @type {string[]} */
    const sounds = [];
    /** @param {Node} node @returns {globalThis.Node | string} */
    const make = node => {
      if (typeof node === 'string') return node;
      const [name, values, children] = node;
      if (name === 'img') {
        const picture = h('img', { src: host.url(`media/${values.media}`), alt: values.alt, decoding: 'async', draggable: false, on: { error: () => picture.replaceWith(lost(values.name)) } });
        return picture;
      }
      if (name === 'sound') {
        const url = host.url(`media/${values.media}`);
        sounds.push(url);
        return button({ label: t('Play sound'), icon: 'volume-2', iconOnly: true, onClick: () => player.play([url]) });
      }
      if (name === 'missing') return lost(values.name);
      if (values.look === 'typed') return typed || '';
      const inside = children.map(make);
      if (name === 'a') return h('a', { href: values.href, target: '_blank', rel: 'noopener noreferrer' }, inside);
      const element = document.createElement(KEPT.has(name) ? name : 'span');
      if (LOOKS.has(values.look)) element.classList.add(`cd-${values.look}`);
      if (TONES.has(values.tone)) element.classList.add(`cd-${values.tone}`);
      if (values.center) element.classList.add('cd-center');
      if (values.dir) element.dir = values.dir;
      if (values.lang) element.lang = values.lang;
      if (element instanceof HTMLTableCellElement) { element.colSpan = values.cols || 1; element.rowSpan = values.rows || 1; }
      element.append(...inside);
      return element;
    };
    return { element: h('div', { class: 'cd-content', dir: 'auto' }, tree.map(make)), sounds };
  };
  /** @param {string} name */
  const lost = name => h('span', { class: 'cd-lost small' }, icon('image'), name ? t`Missing: ${name}` : t('A picture from the internet was left out'));

  return { draw };
}
