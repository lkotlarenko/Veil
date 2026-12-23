/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Every other function that an extension can call. Whatever needs more than numbers and texts is a question
// to Veil: requests to the internet, pictures and scripts. Veil checks each of them.

import { ask } from '../../../core/sandbox/channel.js';
import { readDate } from './dates.js';
import * as dom from './dom.js';
import { pageFunctions } from './pages.js';
import { bool, decode, float, list, text, whole } from './postcard.js';
import { path, stroke } from './shapes.js';

/**
 * @typedef {import('./store.js').Store} Store @typedef {import('./store.js').Picture} Picture @typedef {import('./store.js').Request} Request
 * @typedef {[string, any]} Saved a value that stays, with its kind
 * @typedef {{ store: Store, saved: Map<string, Saved>, changes: Record<string, Saved | null>, limit: number[] | null, partial: (data: Uint8Array) => void }} Run
 */

const METHODS = ['GET', 'POST', 'PUT', 'HEAD', 'DELETE', 'PATCH', 'OPTIONS'];
const [MAX_STEPS, MAX_EDGE, MAX_SLEEP] = [50_000, 32_768, 30];
/** How values that stay are written. The place in this list is their kind. @type {[string, import('./postcard.js').Shape<any>][]} */
const KINDS = [['data', text], ['bool', bool], ['int', whole], ['float', float], ['text', text], ['texts', list(text)]];

/** @param {Uint8Array} data */
const toText = data => { let found = ''; for (const part of data) found += String.fromCharCode(part); return btoa(found); };
/** @param {string} coded */
const fromText = coded => Uint8Array.from(atob(coded), letter => letter.charCodeAt(0));

/** Draw what an extension put together, and return it as a file. @param {Picture} picture @param {boolean} last whether people see it like this @returns {Uint8Array<ArrayBuffer>} */
export function fileOf(picture, last = false) {
  if (!picture.data) {
    const { width, height, steps, pictures } = /** @type {import('./store.js').Drawing} */ (picture.drawing);
    const { head, parts } = ask({ ask: 'draw', width, height, steps, last }, pictures.map(item => fileOf(item)));
    if (head.error) throw new Error('This picture could not be drawn.');
    if (last) return parts[0];
    [picture.data, picture.drawing] = [parts[0], null];
  }
  return picture.data;
}

/** @param {Store} store @param {Uint8Array<ArrayBuffer>} data @returns {number} 0 if this is no picture */
export function keepPicture(store, data) {
  const { head } = ask({ ask: 'measure' }, [data]);
  return head.width ? store.keep({ picture: { width: head.width, height: head.height, data, drawing: null } }) : 0;
}

/** @param {import('./store.js').Response} response */
function words({ data, headers }) {
  const start = new TextDecoder('latin1').decode(data.subarray(0, 2048));
  const name = /charset\s*=\s*["']?([\w-]+)/i.exec(headers['content-type'] || '')?.[1] || /<meta[^>]+charset\s*=\s*["']?([\w-]+)/i.exec(start)?.[1] || 'utf-8';
  try { return new TextDecoder(name).decode(data); } catch { return new TextDecoder().decode(data); }
}

/** @param {Run} run @param {number[]} numbers @returns {number[]} */
function sendRequests(run, numbers) {
  const { store } = run;
  /** @type {{ at: number, request: Request }[]} */
  const going = [];
  /** @type {number[]} */
  const results = numbers.map((number, at) => {
    const { request } = store.get(number);
    if (!request) return -1;
    if (!request.url) return -9;
    going.push({ at, request });
    return 0;
  });
  if (!going.length) return results;
  /** @type {Uint8Array[]} */
  const bodies = [];
  const { head, parts } = ask({ ask: 'fetch', limit: run.limit, requests: going.map(({ request: { method, url, headers, timeout, body } }) => ({ method, url, headers, timeout, body: body ? bodies.push(body) - 1 : -1 })) }, bodies);
  going.forEach(({ at, request }, index) => {
    const answer = head.answers[index];
    if (answer.error) { results[at] = -10; return; }
    request.response = { status: answer.status, url: answer.url, headers: answer.headers, data: parts[answer.body] };
  });
  return results;
}

/** @param {Run} run @returns {Record<string, Record<string, (...values: number[]) => number | bigint | void>>} */
export function functionsFor(run) {
  const { store, saved } = run;
  /** @param {number} number @param {(response: import('./store.js').Response) => number} work */
  const received = (number, work) => { const { request } = store.get(number); return !request ? -1 : !request.response ? -8 : work(request.response); };
  /** @param {number} number @param {(request: Request) => number} work */
  const asked = (number, work) => { const { request } = store.get(number); return request ? work(request) : -1; };
  /** @param {number} number @param {any} step @param {Picture} [picture] */
  const drawn = (number, step, picture) => {
    const { drawing } = store.get(number);
    if (!drawing) return -1;
    if (drawing.steps.length >= MAX_STEPS || !Object.values(step).flat(3).every(value => typeof value !== 'number' || Number.isFinite(value))) return -6;
    if (picture) { let at = drawing.pictures.indexOf(picture); if (at < 0) at = drawing.pictures.push(picture) - 1; step.picture = at; }
    drawing.steps.push(step);
    return 0;
  };
  /** @param {number} number @param {number} at @param {number} size @param {string} how */
  const evaluated = (number, at, size, how) => {
    const [{ script }, code] = [store.get(number), store.text(at, size)];
    if (script === undefined) return -2;
    if (code === null) return -3;
    const { head } = ask({ ask: 'script', script, do: how, code });
    return typeof head.value === 'string' ? store.keepText(head.value) : -1;
  };
  let scripts = 0;
  // Pages with their own browser do not exist here. Extensions get a clear "no".
  const noBrowser = Object.fromEntries(['create', 'set_rule_list', 'load', 'load_html', 'wait_for_load', 'eval', 'eval_async', 'add_user_script', 'get_cookies', 'delete_cookie'].map(name => [`webview_${name}`, () => -1]));

  return {
    env: {
      abort: () => {},
      print: () => {},
      sleep: seconds => { ask({ ask: 'sleep', seconds: Math.min(MAX_SLEEP, Math.max(0, seconds)) }); },
      send_partial_result: at => { try { run.partial(store.item(at)); } catch { /* The whole result comes later. */ } },
    },
    std: {
      destroy: number => { store.things.delete(number); },
      buffer_len: number => store.get(number).data?.length ?? -1,
      read_buffer: (number, at, size) => { const { data } = store.get(number); if (!data) return -1; if (size >>> 0 > data.length) return -2; try { store.write(at, data.subarray(0, size >>> 0)); return 0; } catch { return -3; } },
      current_date: () => Date.now() / 1000,
      utc_offset: () => BigInt(new Date().getTimezoneOffset() * 60),
      parse_date: (at, size, patternAt, patternSize, localeAt, localeSize, zoneAt, zoneSize) => {
        const [date, pattern] = [store.text(at, size), store.text(patternAt, patternSize)];
        if (date === null || pattern === null) return -4;
        return readDate(date, pattern, localeSize > 0 ? store.text(localeAt, localeSize) || '' : '', zoneSize > 0 ? store.text(zoneAt, zoneSize) || '' : '') ?? -5;
      },
    },
    defaults: {
      get: (at, size) => {
        const key = store.text(at, size);
        if (key === null) return -1;
        const value = saved.get(key);
        if (!value) return -2;
        const shape = KINDS.find(([kind]) => kind === value[0]);
        if (!shape) return -3;
        return value[0] === 'data' ? store.keep({ data: fromText(value[1]) }) : store.keepValue(shape[1], value[1]);
      },
      set: (at, size, kind, valueAt) => {
        const key = store.text(at, size);
        if (key === null) return -1;
        if (kind === 6) { saved.delete(key); run.changes[key] = null; return 0; }
        const shape = KINDS[kind];
        if (!shape) return -2;
        try {
          const data = store.item(valueAt);
          /** @type {Saved} */
          const value = [shape[0], kind === 0 ? toText(data) : decode(shape[1], data)];
          saved.set(key, value);
          run.changes[key] = value;
          return 0;
        } catch { return -4; }
      },
    },
    net: {
      init: method => (METHODS[method] ? store.keep({ request: { method: METHODS[method], url: '', headers: {}, body: null, timeout: 0, response: null } }) : -3),
      send: number => sendRequests(run, [number])[0],
      send_all: (at, count) => {
        if (count >>> 0 > 1000) return -10;
        const data = store.bytes(at, count * 4);
        const results = sendRequests(run, Array.from({ length: count }, (_, index) => new DataView(data.buffer).getInt32(index * 4, true)));
        store.write(at, new Uint8Array(Int32Array.from(results).buffer));
        return results.some(result => result) ? -10 : 0;
      },
      set_url: (number, at, size) => asked(number, request => { const url = store.text(at, size); if (url === null) return -2; if (!/^https?:/i.test(url) || !URL.canParse(url)) return -4; request.url = new URL(url).href; return 0; }),
      set_header: (number, at, size, valueAt, valueSize) => asked(number, request => {
        const [name, value] = [store.text(at, size)?.toLowerCase(), store.text(valueAt, valueSize)];
        if (!name || value === null) return -2;
        request.headers[name] = value;
        return 0;
      }),
      set_body: (number, at, size) => asked(number, request => { request.body = store.bytes(at, size); return 0; }),
      set_timeout: (number, seconds) => asked(number, request => { request.timeout = Number.isFinite(seconds) ? Math.max(0, seconds) : 0; return 0; }),
      data_len: number => received(number, ({ data }) => data.length),
      read_data: (number, at, size) => received(number, ({ data }) => { if (size >>> 0 > data.length) return -6; try { store.write(at, data.subarray(0, size >>> 0)); return 0; } catch { return -11; } }),
      get_image: number => received(number, ({ data }) => keepPicture(store, data) || -12),
      get_status_code: number => received(number, ({ status }) => status),
      get_url: number => received(number, ({ url }) => store.keepText(url)),
      get_header: (number, at, size) => received(number, ({ headers }) => { const name = store.text(at, size); if (name === null) return -2; const value = headers[name.toLowerCase()]; return value ? store.keepText(value) : -7; }),
      html: number => received(number, response => store.keep({ node: dom.parse(words(response), response.url) })),
      set_rate_limit: (permits, period, unit) => { run.limit = [permits, period * [1, 60, 3600][unit] || 0]; },
    },
    html: pageFunctions(store),
    js: {
      context_create: () => store.keep({ script: scripts++ }),
      context_eval: (number, at, size) => evaluated(number, at, size, 'eval'),
      context_eval_async: (number, at, size) => evaluated(number, at, size, 'wait'),
      context_get: (number, at, size) => evaluated(number, at, size, 'get'),
      ...noBrowser,
    },
    canvas: {
      new_context: (width, height) => { const [across, down] = [Math.trunc(width), Math.trunc(height)]; return across > 0 && down > 0 && across <= MAX_EDGE && down <= MAX_EDGE ? store.keep({ drawing: { width: across, height: down, steps: [], pictures: [] } }) : -6; },
      set_transform: (number, x, y, across, down, angle) => drawn(number, { do: 'place', by: [x, y, across, down, angle] }),
      copy_image: (number, image, ...box) => { const { picture } = store.get(image); return picture ? (box[2] > 0 && box[3] > 0 ? drawn(number, { do: 'copy', from: box.slice(0, 4), to: box.slice(4) }, picture) : -4) : -2; },
      draw_image: (number, image, ...box) => { const { picture } = store.get(image); return picture ? drawn(number, { do: 'copy', from: [0, 0, picture.width, picture.height], to: box }, picture) : -2; },
      fill: (number, at, ...color) => { let found; try { found = decode(path, store.item(at)); } catch { return -7; } return drawn(number, { do: 'fill', path: shapeOf(found), color }); },
      stroke: (number, at, styleAt) => {
        let [found, style] = /** @type {any[]} */ ([null, null]);
        try { found = decode(path, store.item(at)); } catch { return -7; }
        try { style = decode(stroke, store.item(styleAt)); } catch { return -8; }
        return drawn(number, { do: 'stroke', path: shapeOf(found), color: [style.red, style.green, style.blue, style.alpha], width: style.width });
      },
      draw_text: (number, at, size, height, x, y, font, ...color) => { const phrase = store.text(at, size); if (phrase === null) return -9; const known = store.get(font).font; return known === undefined ? -10 : drawn(number, { do: 'text', text: phrase.slice(0, 5000), size: height, at: [x, y], bold: known > 4, color }); },
      get_image: number => { const { drawing } = store.get(number); return drawing ? store.keep({ picture: { width: drawing.width, height: drawing.height, data: null, drawing: { ...drawing, steps: [...drawing.steps], pictures: [...drawing.pictures] } } }) : -1; },
      // Texts are always drawn with the one font that Veil has.
      new_font: () => store.keep({ font: 3 }),
      system_font: weight => store.keep({ font: weight }),
      load_font: () => store.keep({ font: 3 }),
      new_image: (at, size) => keepPicture(store, store.bytes(at, size)) || -3,
      get_image_data: number => { const { picture } = store.get(number); if (!picture) return -2; try { return store.keep({ data: fileOf(picture) }); } catch { return -5; } },
      get_image_width: number => store.get(number).picture?.width ?? -2,
      get_image_height: number => store.get(number).picture?.height ?? -2,
    },
  };
}

/** The lines and curves of a path as numbers only. @param {{ ops: any[] }} lines */
const shapeOf = ({ ops }) => ops.slice(0, 10_000).map(({ type, to, by, then, centre, radius, start, sweep }) => {
  switch (type) {
    case 'quad': return ['quad', by.x, by.y, to.x, to.y];
    case 'cubic': return ['cubic', by.x, by.y, then.x, then.y, to.x, to.y];
    case 'arc': return ['arc', centre.x, centre.y, radius, start, sweep];
    case 'close': return ['close'];
    default: return [type, to.x, to.y];
  }
});
