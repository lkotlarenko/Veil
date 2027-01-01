/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Reaching Veil from outside the home, through a private network between the own devices.

import { api } from '../kit/api.js';
import { copyText } from '../kit/clipboard.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { isFinished, jobs, noteJob, onNews } from '../kit/events.js';
import { t, woven } from '../kit/i18n.js';
import { openRemotePairing } from './connect.js';
import { section } from './settings-parts.js';
import { deviceSection } from './settings-security.js';

/** @typedef {'missing' | 'asleep' | 'login' | 'waiting' | 'paused' | 'old' | 'no_name' | 'off' | 'lost' | 'on' | 'public'} State */
/** @typedef {{ state: State, on: boolean, address: string, name: string, here: boolean }} Tunnel */

const DOWNLOAD = 'https://tailscale.com/download';
const PHONES = { android: 'https://play.google.com/store/apps/details?id=com.tailscale.ipn', iphone: 'https://apps.apple.com/app/tailscale/id1470499037' };
const ACCOUNT = 'https://login.tailscale.com/';

/** What the sign at the top says. @type {Record<State, [string, string, string]>} */
const SIGNS = {
  on: ['shield-check', t('On: only your own devices'), 'good'],
  public: ['shield-exclamation-point', t('Not private'), 'bad'],
  lost: ['shield-exclamation-point', t('Interrupted'), 'bad'],
  off: ['circle', t('Off'), ''],
  missing: ['circle', t('Not set up'), ''],
  login: ['key-round', t('Needs sign-in'), ''],
  asleep: ['circle', t('Tailscale is not running'), ''], waiting: ['clock', t('Waiting for approval'), ''], paused: ['circle', t('Tailscale is off'), ''],
  old: ['circle', t('Needs an update'), ''], no_name: ['circle', t('Needs a name'), ''],
};

/** What to do next, as long as Tailscale is not ready. @type {Partial<Record<State, string>>} */
const NEXT = {
  missing: t('Install Tailscale on this computer. It is free for personal use and needs an account. Afterwards, come back to this page.'),
  asleep: t('Tailscale is installed, but it is not running. Open it once, and come back to this page.'),
  login: t('Open Tailscale on this computer and sign in. Then come back to this page.'),
  waiting: t('Whoever manages your Tailscale account has to approve this computer first.'),
  paused: t('Tailscale is switched off on this computer. Open it and connect.'),
  old: t('This Tailscale is too old. Update it first.'),
  no_name: t('This computer has no name in your Tailscale network. Switch on MagicDNS in your Tailscale account.'),
};

/** @param {string} href @param {string} text */
const outside = (href, text) => h('a', { class: 'button', href, target: '_blank', rel: 'noopener noreferrer' }, icon('external-link'), text);

function remoteCard() {
  const sign = h('p', { class: 'remote-sign', role: 'status' });
  const body = h('div', { class: 'stack fill', tabIndex: -1 });
  const problem = h('p', { class: 'problem', role: 'alert' });
  let run = 0;
  let busy = false;
  let stopWaiting = () => {};

  /** @param {Parameters<typeof fill>[1][]} content */
  const show = (...content) => {
    const inside = body.contains(document.activeElement);
    fill(body, ...content);
    /** @type {HTMLElement | null} */
    const first = inside ? body.querySelector('button, a') : null;
    (first || (inside ? body : null))?.focus();
  };
  const again = () => button({ label: t('Look again'), icon: 'refresh-cw', onClick: () => { void load(); } });

  const load = async () => {
    if (busy) return;
    run += 1;
    const mine = run;
    try {
      const now = /** @type {Tunnel} */ (await api('/api/tunnel'));
      if (mine !== run || busy) return;
      fill(problem);
      draw(now);
    } catch (error) { if (mine === run) fill(problem, explain(error)); }
  };

  /** Let Veil change something, and say what happens. @param {'on' | 'off' | 'allow'} what */
  const change = async what => {
    if (busy) return;
    busy = true;
    fill(problem);
    show(h('p', { class: 'soft', role: 'status' }, what === 'allow' ? t('Your system asks for your password in its own window …') : t('One moment …')));
    /** @type {any} */
    let result = null;
    try {
      const { job } = await api('/api/tunnel', { what });
      const end = await new Promise(resolve => {
        const look = () => { const now = jobs.get(job.id); if (now && isFinished(now)) { stopWaiting(); resolve(now); } };
        stopWaiting = onNews(`job:${job.id}`, look);
        noteJob(job);
        look();
      });
      if (end.state === 'succeeded') ({ result } = end); else fill(problem, end.error || t('Something went wrong. Please try again.'));
    } catch (error) { fill(problem, explain(error)); }
    busy = false;
    if (result?.agree?.startsWith(ACCOUNT)) drawAgree(result.agree);
    else if (result?.denied) drawDenied();
    else {
      if (result?.left) fill(problem, t('Veil no longer answers from outside. Tailscale could not be asked to forget the address. It leads nowhere now.'));
      const kept = problem.textContent;
      await load();
      if (kept) fill(problem, kept);
    }
  };

  /** @param {string} address */
  const drawAgree = address => show(
    h('p', {}, t('Your Tailscale account has to allow encrypted addresses once. Open this page, agree there, and come back.')),
    h('div', { class: 'row' }, outside(address, t('Open the page of Tailscale')), button({ label: t('I have agreed, go on'), kind: 'primary', onClick: () => { void change('on'); } })));

  const drawDenied = () => show(
    h('p', {}, t('On this system, only an administrator may change Tailscale. Veil can ask your system to allow it for your user account from now on. It asks for your password in its own window, and Veil never sees it.')),
    h('div', { class: 'row' }, button({ label: t('Ask my system'), icon: 'key-round', kind: 'primary', onClick: () => { void change('allow'); } }), again()));

  /** @param {Tunnel} now */
  const draw = now => {
    const [picture, text, kind] = SIGNS[now.state] || SIGNS.off;
    sign.className = `remote-sign ${kind}`;
    fill(sign, icon(picture), h('span', {}, text));
    const ready = ['off', 'on', 'lost', 'public'].includes(now.state);
    const turnOff = now.on && button({ label: t('Turn off'), icon: 'x', kind: 'danger', onClick: () => { void change('off'); } });
    if (now.state === 'public') {
      show(h('p', {}, t('Somebody has opened this address to the whole internet in Tailscale. Veil refuses all those visitors, but the address should be private. Turn it off here, and then on again.')), turnOff);
      return;
    }
    show(h('ol', { class: 'steps' },
      h('li', {}, h('div', { class: 'stack stack-tight' }, h('strong', {}, t('Tailscale on this computer')),
        ready ? h('p', { class: 'soft' }, t('Installed and signed in.')) : h('p', {}, NEXT[now.state]),
        !ready && h('div', { class: 'row' }, ['missing', 'old'].includes(now.state) && outside(DOWNLOAD, t('Get Tailscale')), again()))),
      h('li', {}, h('div', { class: 'stack stack-tight' }, h('strong', {}, t('Private remote access')),
        now.state === 'on' ? h('p', {}, woven(t('Your devices reach Veil at {0}'), h('strong', { class: 'any-name' }, now.address)))
          : h('p', { class: 'soft' }, now.state === 'lost' ? t('The address leads somewhere else now. Somebody changed it in Tailscale, or this computer uses another account.') : t('Veil gets an address that only your own devices can open. No port of your router is opened.')),
        h('div', { class: 'row' }, now.state === 'on' ? button({ label: t('Copy the address'), icon: 'copy', onClick: () => { void copyText(now.address); } })
          : ready && button({ label: now.state === 'lost' ? t('Repair it') : t('Turn on private remote access'), icon: 'shield-check', kind: 'primary', onClick: () => { void change('on'); } }), turnOff))),
      h('li', {}, h('div', { class: 'stack stack-tight' }, h('strong', {}, t('Your phone')),
        h('p', { class: 'soft' }, t('Install Tailscale on the phone, sign in with the same account, and scan the code.')),
        h('div', { class: 'row' }, outside(PHONES.android, t('For Android')), outside(PHONES.iphone, t('For iPhone')),
          now.state === 'on' && button({ label: t('Show the code'), icon: 'qr-code', kind: 'primary', onClick: () => { void openRemotePairing(); } }))))));
  };

  // Whoever comes back from Tailscale sees the new state. Nothing is asked while nobody looks.
  const back = () => { if (!document.hidden) void load(); };
  document.addEventListener('visibilitychange', back);
  void load();
  const element = section(t('Away from home and blocked Wi-Fi'), 'route',
    h('p', { class: 'soft' }, t('Use Veil with mobile data, or in a Wi-Fi that keeps devices apart, such as in a hotel. Your devices find each other through Tailscale, a private network that is never open to the internet. Everybody still has to log in to Veil.')),
    sign, body, problem);
  return { element, stop: () => { document.removeEventListener('visibilitychange', back); stopWaiting(); run += 1; } };
}

/** @param {import('./settings-addons.js').AddonList} list */
export function remotePart({ person: { owner } }) {
  const device = deviceSection(owner);
  const remote = owner ? remoteCard() : null;
  return {
    element: h('div', { class: 'settings-part' }, device.element, remote?.element), stop: () => { device.stop(); remote?.stop(); },
    open: (/** @type {string} */ place) => { if (place === 'connect') device.connect(); },
  };
}
