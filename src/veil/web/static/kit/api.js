/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The only place that talks to Veil.

let csrf = '';
/** @type {() => Promise<void>} */
let askForLogin = () => Promise.reject(new Error('Please log in again.'));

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
 */
async function send(path, data) {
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
    throw new VeilError('Veil does not answer. Check that it is still running.', 'offline');
  }
  const reply = await response.json().catch(() => ({}));
  if (!response.ok || !reply.ok) throw new VeilError(reply.error || 'Something went wrong in Veil. Please try again.', reply.code || '');
  return reply;
}

/**
 * Request something. With ``data`` it is a change. If the session has ended,
 * the user can log in and the request is sent again.
 * @param {string} path
 * @param {Record<string, unknown>} [data]
 * @returns {Promise<any>}
 */
export async function api(path, data) {
  try {
    return await send(path, data);
  } catch (problem) {
    if (!(problem instanceof VeilError) || !['login_required', 'csrf'].includes(problem.code)) throw problem;
    await askForLogin();
    return send(path, data);
  }
}

/**
 * A request that must not open the login page, because it belongs to it.
 * @param {string} path
 * @param {Record<string, unknown>} [data]
 * @returns {Promise<any>}
 */
export function apiWithoutLogin(path, data) { return send(path, data); }
