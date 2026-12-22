/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Login, and the one function that talks to the server.

const $ = id => document.getElementById(id);

let csrf = '';
/** @type {Promise<void> | null} */
let loginInProgress = null;
/** @type {() => void} */
let afterNewLogin = () => {};

/**
 * Register what to do after the user had to log in again. The server has
 * forgotten the current search by then.
 * @param {() => void} callback
 */
export function onNewLogin(callback) { afterNewLogin = callback; }

/**
 * @param {string} path
 * @param {RequestInit} options
 */
async function send(path, options) {
  try {
    return await fetch(path, { ...options, credentials: 'same-origin', cache: 'no-store' });
  } catch {
    throw new Error('Veil does not answer. Check that it is still running.');
  }
}

/**
 * @param {string} path
 * @param {unknown} data
 */
function post(path, data) {
  return send(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Veil-CSRF': csrf },
    body: JSON.stringify(data)
  });
}

/** @param {Response} response */
async function answer(response) {
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.ok) throw new Error(data.error || `Veil reported a problem (${response.status}).`);
  return data;
}

/**
 * Request something from Veil. With ``data`` it is a POST request. If the
 * session has ended, the user can log in and the request is sent again.
 * @param {string} path
 * @param {unknown} [data]
 * @returns {Promise<Response>}
 */
export async function apiFetch(path, data) {
  const request = () => (data === undefined ? send(path, {}) : post(path, data));
  const response = await request();
  if (response.status !== 401 && response.status !== 403) return response;
  const { code } = await response.clone().json().catch(() => ({}));
  if (code !== 'login_required' && code !== 'csrf') return response;
  const isNew = await ensureSession();
  const second = await request();
  // A new search starts from scratch anyway. Everything else needs the old one back.
  if (isNew && path !== '/api/search' && path !== '/api/bootstrap') afterNewLogin();
  return second;
}

/** Take the one-time code out of the address, so that it stays in no history. */
function takeSetupCode() {
  const code = new URLSearchParams(window.location.hash.slice(1)).get('setup') || '';
  if (code) window.history.replaceState(null, '', window.location.pathname + window.location.search);
  return code;
}
const setupCode = takeSetupCode();

/**
 * Return once there is a session, asking the user if needed.
 * @returns {Promise<boolean>} whether the user had to log in
 */
export async function ensureSession() {
  const info = await answer(await send('/api/session', {}));
  csrf = info.csrf;
  if (info.authenticated) return false;
  loginInProgress ||= (info.setup_in_browser && !setupCode ? askForSetupPage() : askForLogin(info.setup_required, info.setup_in_browser)).finally(() => { loginInProgress = null; });
  await loginInProgress;
  return true;
}

/**
 * First start, but this page was not opened by Veil itself. Only someone at
 * this computer may choose the password, so Veil opens a new page there.
 * @returns {Promise<void>}
 */
function askForSetupPage() {
  const form = /** @type {HTMLFormElement} */ ($('login-form'));
  const submit = /** @type {HTMLButtonElement} */ ($('login-submit'));
  const error = $('login-error');
  const fields = /** @type {HTMLInputElement[]} */ (['login-code', 'login-password', 'login-repeat'].map($));
  for (const field of fields) { field.required = false; /** @type {HTMLElement} */ (field.closest('label')).hidden = true; }
  $('login-title').textContent = 'Welcome to Veil';
  $('login-text').textContent = 'To set up Veil, open the setup page on the computer where Veil is running.';
  submit.textContent = 'Open setup page';
  $('login-dialog').hidden = false;
  requestAnimationFrame(() => submit.focus());
  return new Promise(() => {
    form.onsubmit = async event => {
      event.preventDefault();
      submit.disabled = true;
      error.textContent = '';
      try {
        await answer(await post('/api/setup/link', {}));
        $('login-text').textContent = 'The setup page has opened in a new tab. You can close this one.';
      } catch (problem) { error.textContent = problem.message; } finally { submit.disabled = false; }
    };
  });
}

/**
 * @param {boolean} setup
 * @param {boolean} inBrowser whether Veil opened this page with a code
 * @returns {Promise<void>}
 */
function askForLogin(setup, inBrowser) {
  const dialog = $('login-dialog');
  const form = /** @type {HTMLFormElement} */ ($('login-form'));
  const code = /** @type {HTMLInputElement} */ ($('login-code'));
  const password = /** @type {HTMLInputElement} */ ($('login-password'));
  const repeat = /** @type {HTMLInputElement} */ ($('login-repeat'));
  const submit = /** @type {HTMLButtonElement} */ ($('login-submit'));
  const error = $('login-error');
  $('login-title').textContent = setup ? 'Set up Veil' : 'Log in to Veil';
  $('login-text').textContent = setup
    ? `${inBrowser ? 'Choose' : 'Enter the code from the window where Veil is running, then choose'} a password with at least 8 characters. You need it to open Veil in a browser.`
    : 'Enter your owner password.';
  submit.textContent = setup ? 'Set password' : 'Log in';
  $('login-code-field').hidden = !setup || inBrowser;
  if (setup && inBrowser) code.value = setupCode;
  $('login-repeat-field').hidden = !setup;
  code.required = repeat.required = setup;
  password.autocomplete = setup ? 'new-password' : 'current-password';
  error.textContent = '';
  dialog.hidden = false;
  requestAnimationFrame(() => (setup && !inBrowser ? code : password).focus());
  return new Promise(resolve => {
    form.onsubmit = async event => {
      event.preventDefault();
      if (submit.disabled) return;
      if (setup && password.value !== repeat.value) { error.textContent = 'The passwords do not match.'; repeat.focus(); return; }
      submit.disabled = true;
      error.textContent = '';
      try {
        const data = await answer(await (setup
          ? post('/api/setup', { code: code.value, password: password.value })
          : post('/api/login', { password: password.value })));
        csrf = data.csrf;
        form.reset();
        dialog.hidden = true;
        resolve();
      } catch (problem) {
        error.textContent = problem.message;
        password.select();
      } finally { submit.disabled = false; }
    };
  });
}

/** Log out this browser and start again. */
async function logout() {
  await answer(await post('/api/logout', {}));
  window.location.reload();
}

/** @param {string} agent */
function deviceName(agent) {
  const system = [['iPhone', 'iPhone'], ['iPad', 'iPad'], ['Android', 'Android'], ['Windows', 'Windows'], ['Mac OS', 'Mac'], ['Linux', 'Linux']]
    .find(([part]) => agent.includes(part))?.[1] || 'Unknown device';
  const browser = [['Edg/', 'Edge'], ['Firefox/', 'Firefox'], ['Chrome/', 'Chrome'], ['Safari/', 'Safari']]
    .find(([part]) => agent.includes(part))?.[1];
  return browser ? `${browser} on ${system}` : system;
}

async function showDevices() {
  const list = $('devices-list');
  const error = $('devices-error');
  error.textContent = '';
  try {
    const { sessions } = await answer(await apiFetch('/api/sessions'));
    list.replaceChildren(...sessions.map(session => {
      const row = document.createElement('li');
      const text = document.createElement('span');
      const started = new Date(session.started_at * 1000).toLocaleString();
      text.textContent = `${deviceName(session.device)}${session.current ? ' (this device)' : ''}`;
      const detail = document.createElement('small');
      detail.textContent = `${session.address} · since ${started}`;
      text.append(detail);
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'soft-button';
      button.textContent = 'Log out';
      button.setAttribute('aria-label', `Log out ${deviceName(session.device)}`);
      button.addEventListener('click', async () => {
        try {
          if (session.current) { await logout(); return; }
          await answer(await apiFetch('/api/sessions/end', { id: session.id }));
          await showDevices();
        } catch (problem) { error.textContent = problem.message; }
      });
      row.append(text, button);
      return row;
    }));
  } catch (problem) { error.textContent = problem.message; }
  if ($('devices-dialog').hidden) {
    $('devices-dialog').hidden = false;
    $('devices-close').focus();
  }
}

function closeDevices() {
  $('devices-dialog').hidden = true;
  $('devices-open').focus();
}

$('devices-open').addEventListener('click', () => { void showDevices(); });
$('devices-close').addEventListener('click', closeDevices);
$('devices-dialog').addEventListener('click', event => { if (event.target === event.currentTarget) closeDevices(); });
$('devices-dialog').addEventListener('keydown', event => { if (event.key === 'Escape') { event.stopPropagation(); closeDevices(); } });
$('devices-logout-all').addEventListener('click', async () => {
  try {
    await answer(await apiFetch('/api/logout-all', {}));
    window.location.reload();
  } catch (problem) { $('devices-error').textContent = problem.message; }
});
