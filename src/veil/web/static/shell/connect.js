/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Connecting another device: one switch, a QR code, and help with the certificate.

import { api } from '../kit/api.js';
import { openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon, svg } from '../kit/dom.js';
import { choiceField, switchField } from '../kit/form.js';
import { prefs, setPrefs } from '../kit/prefs.js';
import { onNews } from '../kit/events.js';

/** @typedef {{ enabled: boolean, can_change: boolean, address: string, port: number, usual_port: number, can_change_port: boolean, for_owner?: boolean }} Network ``for_owner`` means that somebody else decides. */
/** @typedef {'iphone' | 'android' | 'windows' | 'mac' | 'other'} Device */

/** @param {string} agent of a browser */
export function deviceName(agent) {
  const system = [['iPhone', 'iPhone'], ['iPad', 'iPad'], ['Android', 'Android'], ['Windows', 'Windows'], ['Mac OS', 'Mac'], ['Linux', 'Linux']]
    .find(([part]) => agent.includes(part))?.[1] || 'Unknown device';
  const browser = [['Edg/', 'Edge'], ['Firefox/', 'Firefox'], ['FxiOS/', 'Firefox'], ['Chrome/', 'Chrome'], ['CriOS/', 'Chrome'], ['Safari/', 'Safari']]
    .find(([part]) => agent.includes(part))?.[1];
  return browser ? `${browser} on ${system}` : system;
}

/** @returns {Device} */
function thisDevice() {
  const agent = navigator.userAgent;
  // An iPad says that it is a Mac, but a Mac has no touch screen.
  if (/iPhone|iPad/.test(agent) || (agent.includes('Mac OS') && navigator.maxTouchPoints > 1)) return 'iphone';
  if (agent.includes('Android')) return 'android';
  if (agent.includes('Windows')) return 'windows';
  return agent.includes('Mac OS') ? 'mac' : 'other';
}

/** The switch that lets other devices in. @param {Network} network @param {(network: Network) => void} changed */
export function networkSwitch(network, changed) {
  const { input, element } = switchField({
    label: 'Allow devices on my Wi-Fi',
    help: network.can_change ? 'Only devices that somebody connects or that know a password can use Veil.' : network.for_owner ? 'The owner of this Veil decides about this.' : 'This was chosen when Veil was started and cannot be changed here.',
    checked: network.enabled, disabled: !network.can_change,
    onChange: async enabled => {
      input.disabled = true;
      try { changed(await api('/api/network', { enabled })); } catch (error) {
        input.checked = !enabled;
        toast(explain(error), { problem: true });
      } finally { input.disabled = !network.can_change; }
    },
  });
  return element;
}

/** @param {{ size: number, path: string }} qr */
export function qrPicture(qr) {
  const picture = svg('svg', { viewBox: `0 0 ${qr.size} ${qr.size}`, class: 'qr', role: 'img', 'aria-label': 'QR code to connect a device', 'shape-rendering': 'crispEdges' });
  picture.append(svg('path', { d: qr.path }));
  return picture;
}

/** @param {(network: Network) => void} [changed] */
export async function openConnect(changed = () => {}) {
  const area = h('div', { class: 'pairing' });
  const top = h('div', {});
  const dialog = openDialog({ title: 'Connect a phone or another device', content: [top, area] });
  let timer = 0;
  let turn = 0;

  const offer = async () => {
    clearInterval(timer);
    try {
      const pairing = await api('/api/pairing', { turn });
      let left = pairing.seconds;
      const clock = h('span', {});
      const tick = () => {
        fill(clock, left > 0 ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}` : '');
        if (left <= 0) { clearInterval(timer); fill(area, h('p', {}, 'This code has ended.'), button({ label: 'Show a new code', icon: 'refresh-cw', kind: 'primary', onClick: () => { void offer(); } })); }
        left -= 1;
      };
      fill(area, h('p', {}, 'Scan this with the camera of the other device. It must be in the same Wi-Fi.'), qrPicture(pairing.qr),
        h('p', { class: 'soft' }, 'No camera? Open ', h('strong', {}, pairing.address), ', choose “Use a code instead” and enter:'),
        h('p', { class: 'code' }, `${pairing.code.slice(0, 3)} ${pairing.code.slice(3)}`),
        h('p', { class: 'soft small' }, 'Works once. Ends in ', clock),
        pairing.more && button({ label: 'Page does not open? Try another address', icon: 'refresh-cw', kind: 'quiet', onClick: () => { turn += 1; void offer(); } }),
        h('details', {}, h('summary', {}, 'The device shows a warning. Is that normal?'),
          h('p', { class: 'soft' }, 'Yes, the first time. The connection is encrypted with a certificate that your own computer made, so the device does not know it yet. Choose “Advanced” or “Show details” and continue. Veil then shows how to get rid of the warning for good.')));
      tick();
      timer = setInterval(tick, 1000);
    } catch (error) { fill(area, h('p', { class: 'problem' }, explain(error))); }
  };
  /** @param {Network} network */
  const show = network => {
    clearInterval(timer);
    fill(top, networkSwitch(network, next => { changed(next); show(next); }));
    if (network.enabled) void offer();
    else fill(area, h('p', { class: 'soft' }, 'Switch this on to use Veil on your phone, tablet or TV.'));
  };
  const stop = onNews('paired', detail => { dialog.close(); toast(`${deviceName(detail.device)} is connected.`); });
  void dialog.closed.then(() => { clearInterval(timer); stop(); api('/api/pairing/cancel', {}).catch(() => {}); });
  try { show(await api('/api/network')); } catch (error) { fill(area, h('p', { class: 'problem' }, explain(error))); }
  /** @type {HTMLElement | null} */ (top.querySelector('input'))?.focus();
}

/** @type {Record<Device, { name: string, steps: string[] }>} */
const GUIDES = {
  iphone: { name: 'iPhone, iPad', steps: [
    'Download the certificate and allow it. If it is in the Files app, tap it there.',
    'Open the Settings app, tap “Profile Downloaded” and install it.',
    'In Settings, open General, About, Certificate Trust Settings and switch on Veil.'] },
  android: { name: 'Android', steps: [
    'Download the certificate.',
    'Open the Settings app and search for “CA certificate”.',
    'Choose “Install anyway” and pick the file veil.crt.'] },
  windows: { name: 'Windows', steps: [
    'Download the certificate, open it and choose “Install Certificate”.',
    'Choose “Current User”, then “Place all certificates in the following store”.',
    'Pick “Trusted Root Certification Authorities”, finish, and restart the browser.'] },
  mac: { name: 'Mac', steps: [
    'Download the certificate and open it. It is added to Keychain Access.',
    'In Keychain Access, double-click “Veil”.',
    'Open “Trust”, choose “Always Trust” and restart the browser.'] },
  other: { name: 'Linux', steps: [
    'Download the certificate.',
    'In the settings of your browser, search for “certificates” and open the list of authorities.',
    'Import the file veil.crt and allow it for websites.'] },
};

/** How this device stops warning about Veil. */
export async function openCertificateGuide() {
  const list = h('ol', { class: 'steps' });
  const print = h('p', { class: 'fingerprint soft' });
  /** @param {Device} device */
  const show = device => fill(list, GUIDES[device].steps.map(step => h('li', {}, h('span', {}, step))));
  const device = thisDevice();
  show(device);
  openDialog({ title: 'Remove the browser warning', content: [
    h('p', { class: 'soft' }, 'With Veil’s certificate, this device knows that it is really talking to your computer.'),
    h('a', { class: 'button primary', href: '/api/certificate', download: 'veil.crt', data: { first: '' } }, icon('download'), 'Download certificate'),
    list,
    h('details', {}, h('summary', {}, 'Another kind of device, or check the certificate'),
      h('div', { class: 'stack' },
        choiceField({ label: 'Steps for', options: /** @type {[Device, string][]} */ (Object.entries(GUIDES).map(([key, guide]) => [key, guide.name])), value: device, onChange: show }),
        h('p', { class: 'soft small' }, 'The certificate that you install should show this SHA-256 fingerprint:'), print)),
  ] });
  setPrefs({ guideSeen: true });
  try { fill(print, (await api('/api/certificate/status')).fingerprint); } catch { /* Only extra information. */ }
}

/** Offer the guide once on a device that came over the network. */
export function offerCertificateGuide() {
  if (location.protocol !== 'https:' || prefs.guideSeen) return null;
  const card = h('section', { class: 'card stack' }, h('h2', {}, 'This device is connected'),
    h('p', { class: 'soft' }, 'If your browser showed a warning, three short steps make it go away for good.'),
    h('div', { class: 'row' },
      button({ label: 'Show me how', icon: 'shield-check', kind: 'primary', onClick: () => { card.remove(); void openCertificateGuide(); } }),
      button({ label: 'No, thanks', kind: 'quiet', onClick: () => { card.remove(); setPrefs({ guideSeen: true }); } })));
  return card;
}
