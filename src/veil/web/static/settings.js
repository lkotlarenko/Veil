/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The settings dialog. The fields come from the tools, so a new tool needs no change here.

import { apiFetch } from './session.js';

const $ = id => document.getElementById(id);

/**
 * @param {string} path
 * @param {unknown} [data]
 */
async function ask(path, data) {
  const response = await apiFetch(path, data);
  const reply = await response.json().catch(() => ({}));
  if (!response.ok || !reply.ok) throw new Error(reply.error || 'Something went wrong in Veil. Please try again.');
  return reply;
}

/** @param {() => Promise<string>} action */
async function attempt(action) {
  $('settings-error').textContent = '';
  $('settings-status').textContent = '';
  try { $('settings-status').textContent = await action(); } catch (problem) { $('settings-error').textContent = problem.message; }
}

/**
 * @param {any} setting
 * @param {any} value
 */
function field(setting, value) {
  const label = document.createElement('label');
  const input = document.createElement(setting.kind === 'choice' ? 'select' : 'input');
  if (input instanceof HTMLSelectElement) input.append(...setting.choices.map(choice => new Option(choice, choice)));
  else input.type = { switch: 'checkbox', number: 'number', secret: 'password' }[setting.kind] || 'text';
  if (input instanceof HTMLInputElement && setting.kind === 'switch') input.checked = !!value;
  else if (setting.kind === 'secret') input.placeholder = value ? 'Saved. Enter a new value to change it.' : '';
  else input.value = value ?? '';
  if (setting.kind === 'folder') input.placeholder = 'For example D:\\Pictures or /media/pictures';
  input.name = setting.name;
  input.autocomplete = 'off';
  label.append(setting.label, input);
  if (setting.help) {
    const help = document.createElement('small');
    help.textContent = setting.help;
    label.append(help);
  }
  const read = () => {
    if (input instanceof HTMLInputElement && setting.kind === 'switch') return input.checked;
    return setting.kind === 'number' ? Number(input.value) : input.value;
  };
  const before = read();
  return { label, name: setting.name, changed: () => read() !== before, read };
}

async function showTools() {
  const { tools } = await ask('/api/tools');
  const form = /** @type {HTMLFormElement} */ ($('settings-form'));
  const groups = tools.filter(tool => tool.settings.length).map(tool => {
    const title = document.createElement('h3');
    title.textContent = tool.name;
    const fields = tool.settings.map(setting => field(setting, tool.values[setting.name]));
    return { id: tool.id, fields, nodes: [title, ...fields.map(item => item.label)] };
  });
  const save = document.createElement('button');
  save.type = 'submit';
  save.className = 'soft-button';
  save.textContent = 'Save';
  form.replaceChildren(...groups.flatMap(group => group.nodes), save);
  form.onsubmit = event => {
    event.preventDefault();
    void attempt(async () => {
      for (const group of groups) {
        const changed = group.fields.filter(item => item.changed());
        if (changed.length) await ask('/api/settings', { tool: group.id, values: Object.fromEntries(changed.map(item => [item.name, item.read()])) });
      }
      // The start page shows these settings, so load it again.
      window.location.reload();
      return 'Saved.';
    });
  };
}

async function showKeys() {
  const { sources } = await ask('/api/tools/booru/sources');
  const keyed = sources.filter(source => source.needs_key);
  const form = /** @type {HTMLFormElement} */ ($('settings-keys'));
  form.hidden = !keyed.length;
  /** @type {HTMLSelectElement} */ ($('settings-key-source')).replaceChildren(
    ...keyed.map(source => new Option(`${source.alias}${source.has_key ? ' (key saved)' : ' (no key yet)'}`, source.id)));
  form.onsubmit = event => {
    event.preventDefault();
    const value = id => /** @type {HTMLInputElement} */ ($(id)).value;
    void attempt(async () => {
      await ask('/api/tools/booru/sources/key', { id: value('settings-key-source'), user_id: value('settings-key-user'), api_key: value('settings-key-value') });
      form.reset();
      await showKeys();
      return 'The key is saved.';
    });
  };
}

/** @param {any} network */
function describeNetwork(network) {
  const input = /** @type {HTMLInputElement} */ ($('settings-network'));
  input.checked = network.enabled;
  input.disabled = !network.can_change;
  $('settings-network-text').textContent = !network.enabled
    ? 'Only this computer can open Veil.'
    : `On the other device, open ${network.address || 'this computer’s address with https://'} in a browser. The connection is encrypted. The browser shows a warning until the device trusts Veil’s certificate, which you can download below.`;
}

async function open() {
  $('settings-dialog').hidden = false;
  $('settings-close').focus();
  await attempt(async () => {
    await Promise.all([showTools(), showKeys(), ask('/api/network').then(describeNetwork)]);
    return '';
  });
}

function close() {
  $('settings-dialog').hidden = true;
  $('settings-open').focus();
}

$('settings-open').addEventListener('click', () => { void open(); });
$('settings-close').addEventListener('click', close);
$('settings-dialog').addEventListener('click', event => { if (event.target === event.currentTarget) close(); });
$('settings-dialog').addEventListener('keydown', event => { if (event.key === 'Escape') { event.stopPropagation(); close(); } });
$('settings-network').addEventListener('change', event => {
  const input = /** @type {HTMLInputElement} */ (event.currentTarget);
  void attempt(async () => {
    try { describeNetwork(await ask('/api/network', { enabled: input.checked })); } catch (problem) { input.checked = !input.checked; throw problem; }
    return '';
  });
});
