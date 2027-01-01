/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The only place that talks to Veil.

import { t } from './i18n.js';

let csrf = '';
/** @type {() => Promise<void>} */
let askForLogin = () => Promise.reject(new Error(t('Please log in again.')));

export class VeilError extends Error {
  /**
   * @param {string} message
   * @param {string} code
   */
  constructor(message, code) {
    super(message);
    this.code = code;
  }
}

/** The page of an addon by others cannot reach Veil itself, and the demo has none. There, something else answers. @type {((path: string, data?: Record<string, unknown>) => Promise<any>) | null} */
let instead = null;

/** @type {(address: string) => string} */
let placed = address => address;

/** Let something else answer. ``place`` says where the files are that a page shows or saves. @param {NonNullable<typeof instead>} ask @param {typeof placed} [place] */
export function askThrough(ask, place = placed) { instead = ask; placed = place; }

/** Where a file for a picture or a download is. @param {string} address */
export const placeOf = address => placed(address);

/** Whether something else answers for Veil, so that there is no connection to it. */
export const isAlone = () => !!instead;

/** @param {string} token */
export function setCsrf(token) { csrf = token; }

/**
 * Register what to do if the session has ended.
 * @param {() => Promise<void>} handler
 */
export function onLoginNeeded(handler) { askForLogin = handler; }

/**
 * @param {string} path
 * @param {unknown} data
 * @param {(response: Response) => Promise<any>} [read] what to do with a good answer that is not JSON
 */
async function send(path, data, read) {
  /** @type {RequestInit} */
  const options = data === undefined ? {} : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Veil-CSRF': csrf },
    body: JSON.stringify(data),
  };
  let response;
  try {
    response = await fetch(path, { ...options, credentials: 'same-origin', cache: 'no-store' });
  } catch {
    throw new VeilError(t('Veil does not answer. Check that it is still running.'), 'offline');
  }
  if (read && response.ok) return read(response);
  const reply = await response.json().catch(() => ({}));
  if (!response.ok || !reply.ok) throw new VeilError(reply.error || t('Something went wrong in Veil. Please try again.'), reply.code || '');
  return reply;
}

/**
 * Request something. With ``data`` it is a change. If the session has ended,
 * the user can log in and the request is sent again.
 * @param {string} path
 * @param {Record<string, unknown>} [data]
 * @returns {Promise<any>}
 */
export function api(path, data) { return instead ? instead(path, data) : withLogin(() => send(path, data)); }

/**
 * Ask for a picture that depends on a lot of data.
 * @param {string} path
 * @param {Record<string, unknown>} data
 * @returns {Promise<ImageBitmap>}
 */
export function apiPicture(path, data) {
  return withLogin(() => send(path, data, async response => createImageBitmap(await response.blob())));
}

/**
 * Get the content of a small file.
 * @param {string} path
 * @returns {Promise<ArrayBuffer>}
 */
export function apiBytes(path) {
  return instead ? instead(path) : withLogin(() => send(path, undefined, response => response.arrayBuffer()));
}

/** Get a sound that is only there once. @param {string} path @param {Record<string, unknown>} data @returns {Promise<ArrayBuffer>} */
export const apiSound = (path, data) => withLogin(() => send(path, data, response => response.arrayBuffer()));

/** Get a file without its bytes ever being in the memory of the page as a whole: browsers keep large ones on the disk. @param {string} path @returns {Promise<Blob>} */
export const apiBlob = path => withLogin(() => send(path, undefined, response => response.blob()));

/** @param {() => Promise<any>} attempt */
async function withLogin(attempt) {
  try {
    return await attempt();
  } catch (problem) {
    if (!(problem instanceof VeilError) || !['login_required', 'csrf'].includes(problem.code)) throw problem;
    await askForLogin();
    return attempt();
  }
}

const SILENCE = 20000; // Milliseconds without any news until a connection counts as lost.

/**
 * Send a file or a part of one. Only this kind of request reports how far it is.
 * @param {string} path
 * @param {File | Blob} file
 * @param {(part: number) => void} progress
 * @param {AbortSignal} signal
 * @returns {Promise<any>}
 */
export async function upload(path, file, progress, signal) {
  if (instead) return instead(path, { file });
  const attempt = () => new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    let timer = 0;
    const alive = () => { clearTimeout(timer); timer = window.setTimeout(() => request.abort(), SILENCE); };
    const stop = () => request.abort();
    request.onloadend = () => { clearTimeout(timer); signal.removeEventListener('abort', stop); };
    const lost = () => reject(new VeilError(t('The file could not be sent. Please try again.'), 'offline'));
    request.open('POST', path);
    request.setRequestHeader('Content-Type', 'application/octet-stream');
    request.setRequestHeader('X-Veil-CSRF', csrf);
    if (file instanceof File) request.setRequestHeader('X-Veil-Name', encodeURIComponent(file.name));
    request.upload.onprogress = event => { alive(); progress(event.total ? event.loaded / event.total : 0); };
    request.upload.onload = () => clearTimeout(timer); // Now Veil works on it, which may take longer.
    request.onerror = lost;
    request.onabort = lost;
    request.onload = () => {
      let reply;
      try { reply = JSON.parse(request.responseText); } catch { reply = {}; }
      if (reply.ok) resolve(reply); else reject(new VeilError(reply.error || t('The file could not be sent. Please try again.'), reply.code || ''));
    };
    signal.addEventListener('abort', stop);
    alive();
    request.send(file);
  });
  return withLogin(attempt);
}

/**
 * A request that must not open the login page, because it belongs to it.
 * @param {string} path
 * @param {Record<string, unknown>} [data]
 * @returns {Promise<any>}
 */
export function apiWithoutLogin(path, data) { return instead ? instead(path, data) : send(path, data); }
