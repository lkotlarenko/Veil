/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The pages of a PDF or a comic: a picture, and above it the invisible words, so that they can be selected, marked and
// read aloud like in any other book.

/** So large is a page with the size "whole page" or "full width" at most, in dots of the screen. */
const SHARPEST = 4000;

/**
 * @param {import('./parts.js').Host} host @param {number} book @param {[number, number][]} sizes @param {import('./look.js').Look} look
 * @param {typeof import('../../../web/static/kit/places.js').createPlaces} createPlaces
 */
export function createSheets(host, book, sizes, look, createPlaces) {
  const { h } = host;
  const canvas = document.createElement('canvas').getContext('2d');

  /** How wide a page is on the screen now. @param {number} section @param {HTMLElement} area */
  const widthOf = (section, area) => {
    const [width, height] = sizes[section];
    const style = getComputedStyle(area);
    const room = { width: area.clientWidth - parseFloat(style.paddingInlineStart) - parseFloat(style.paddingInlineEnd), height: area.clientHeight };
    const whole = Math.min(room.width, (room.height * width) / height);
    return Math.max(40, Math.round((look.fit === 'width' ? room.width : whole) * (look.zoom / 100)));
  };
  /** @param {HTMLElement} layer @param {[number, number, number, number, string][]} lines */
  const write = (layer, lines) => {
    layer.replaceChildren(...lines.map(([x, y, width, height, text]) => {
      const line = h('span', { class: 'sheet-line' }, text);
      line.style.left = `${x}px`;
      line.style.top = `${y}px`;
      line.style.fontSize = `${height}px`;
      if (canvas) {
        canvas.font = `${height}px sans-serif`;
        const usual = canvas.measureText(text.trimEnd()).width;
        if (usual) line.style.transform = `scaleX(${width / usual})`;
      }
      return line;
    }));
  };
  return {
    /** @param {number} section @param {HTMLElement} area @param {[number, number, number, number, string][]} lines @returns {import('./flow.js').Part} */
    make: (section, area, lines) => {
      const [width, height] = sizes[section];
      const shown = widthOf(section, area);
      const edge = Math.min(SHARPEST, Math.ceil(shown * Math.max(1, height / width) * Math.min(3, devicePixelRatio || 1)));
      const layer = h('div', { class: 'bk-words', dir: 'ltr' });
      layer.style.width = `${width}px`;
      layer.style.height = `${height}px`;
      layer.style.transform = `scale(${shown / width})`;
      const sheet = h('div', { class: 'bk-sheet' }, h('img', { src: host.url(`page/${book}`, { at: String(section), edge: String(edge) }), alt: '', width: shown, height: Math.round((shown * height) / width), decoding: 'async', draggable: false }), layer);
      sheet.style.width = `${shown}px`;
      write(layer, lines);
      const element = h('section', { class: 'bk-sheet-place', data: { section } }, sheet);
      return { element, places: createPlaces(layer) };
    },
  };
}

/** One page of a PDF or a comic at a time. @param {import('./flow.js').Context} context @returns {import('./flow.js').Way} */
export function createSingle({ host, area, count, rtl, make, moved, edge, failed }) {
  const { fill } = host;
  /** @type {import('./flow.js').Part | null} */
  let part = null;
  let section = 0;
  let run = 0;
  const seen = () => ({ at: { section, letter: 0 }, to: { section, letter: part?.places.length() || 0 }, page: 0, pages: 1 });
  /** @type {import('./flow.js').Way['show']} */
  const show = async wanted => {
    const mine = run += 1;
    try {
      const next = await make(wanted.section);
      if (mine !== run) return;
      part = next;
      section = wanted.section;
      fill(area, next.element);
      area.scrollTop = 'end' in wanted ? area.scrollHeight : 0;
      area.scrollLeft = rtl ? area.scrollWidth : 0;
      moved(seen());
    } catch (error) { if (mine === run) failed(error); }
  };
  return {
    show, seen: () => (part ? seen() : null), find: wanted => (wanted === section ? part : null),
    turn: step => {
      // A page that is higher than the screen is read to its end first.
      const room = step > 0 ? area.scrollHeight - area.clientHeight - area.scrollTop : area.scrollTop;
      if (room > 4) { area.scrollBy({ top: step * area.clientHeight * 0.85 }); return; }
      if (section + step < 0 || section + step >= count) edge(step); else void show(step > 0 ? { section: section + 1, letter: 0 } : { section: section - 1, end: true });
    },
    layout: () => { if (part) void show({ section, letter: 0 }); },
    reveal: async (wanted, start) => {
      if (wanted !== section || !part) await show({ section: wanted, letter: 0 });
      const box = part?.places.box(start);
      const view = area.getBoundingClientRect();
      if (box && (box.top < view.top || box.bottom > view.bottom)) area.scrollTop += box.top - view.top - view.height / 3;
    },
    clear: () => { run += 1; part = null; area.replaceChildren(); },
    jump: where => { void show({ section: where === 'start' ? 0 : count - 1, letter: 0 }); },
  };
}
