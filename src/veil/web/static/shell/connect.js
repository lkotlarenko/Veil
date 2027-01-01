/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Connecting another device: one switch, a QR code, and help with the certificate.

import { api } from '../kit/api.js';
import { openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon, svg } from '../kit/dom.js';
import { choiceField, switchField } from '../kit/form.js';
import { t, woven } from '../kit/i18n.js';
import { setPrefs } from '../kit/prefs.js';
import { onNews } from '../kit/events.js';

/** @typedef {{ enabled: boolean, can_change: boolean, address: string, port: number, usual_port: number, can_change_port: boolean, for_owner?: boolean }} Network ``for_owner`` means that somebody else decides. */
/** @typedef {'iphone' | 'android' | 'firefox' | 'windows' | 'mac' | 'other'} Device */

/** @param {string} agent of a browser */
export function deviceName(agent) {
  const system = [['iPhone', 'iPhone'], ['iPad', 'iPad'], ['Android', 'Android'], ['Windows', 'Windows'], ['Mac OS', 'Mac'], ['Linux', 'Linux']]
    .find(([part]) => agent.includes(part))?.[1] || t('Unknown device');
  const browser = [['Edg/', 'Edge'], ['Firefox/', 'Firefox'], ['FxiOS/', 'Firefox'], ['Chrome/', 'Chrome'], ['CriOS/', 'Chrome'], ['Safari/', 'Safari']]
    .find(([part]) => agent.includes(part))?.[1];
  return browser ? t`${browser} on ${system}` : system;
}

/** @returns {Device} */
export function thisDevice() {
  const agent = navigator.userAgent;
  // An iPad says that it is a Mac, but a Mac has no touch screen.
  if (/iPhone|iPad/.test(agent) || (agent.includes('Mac OS') && navigator.maxTouchPoints > 1)) return 'iphone';
  if (agent.includes('Android')) return agent.includes('Firefox/') ? 'firefox' : 'android';
  if (agent.includes('Windows')) return 'windows';
  return agent.includes('Mac OS') ? 'mac' : 'other';
}

/** The switch that lets other devices in. @param {Network} network @param {(network: Network) => void} changed */
export function networkSwitch(network, changed) {
  const { input, element } = switchField({
    label: t('Allow devices on my Wi-Fi'),
    help: network.can_change ? t('Only devices that someone connects or that know a password can use Veil.') : network.for_owner ? t('The owner of this Veil decides about this.') : t('This was chosen when Veil was started and cannot be changed here.'),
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
  const picture = svg('svg', { viewBox: `0 0 ${qr.size} ${qr.size}`, class: 'qr', role: 'img', 'aria-label': t('QR code to connect a device'), 'shape-rendering': 'crispEdges' });
  picture.append(svg('path', { d: qr.path }));
  return picture;
}

/** The warning has another name in every browser, and in Firefox it looks like a failure. */
function firstTime() {
  /** @param {string} browser @param {string} title @param {string} way */
  const row = (browser, title, way) => h('li', {}, h('strong', {}, browser), h('span', {}, title), h('span', { class: 'soft' }, way));
  return h('section', { class: 'first-time' }, h('h3', {}, t('The first time, the device shows a warning')),
    h('p', { class: 'soft' }, t('That is normal. Your own computer made the certificate for this connection, so the device does not know it yet.')),
    h('ul', {},
      row(t('Firefox on Android'), t('“Secure Connection Failed”'), t('Tap “Advanced…”, then “Accept the Risk and Continue”.')),
      row(t('Chrome and others on Android'), t('“Your connection is not private”'), t('Tap “Advanced”, then “Proceed”.')),
      row(t('iPhone, iPad'), t('“This Connection Is Not Private”'), t('Tap “Show Details”, then “visit this website”.'))),
    h('p', { class: 'soft' }, t('Afterwards, Veil shows on the device how to remove the warning permanently.')));
}

/** @param {(network: Network) => void} [changed] */
export const openConnect = (changed = () => {}) => openPairing(changed);

/** Connect a device of the owner that comes from outside. The owner has switched that on before. */
export const openRemotePairing = () => openPairing(null);

/** @param {((network: Network) => void) | null} changed null for a device from outside */
async function openPairing(changed) {
  const area = h('div', { class: 'pairing' });
  const top = h('div', {});
  const dialog = openDialog({ title: t('Connect a phone or another device'), content: [top, area] });
  let timer = 0;
  let turn = 0;

  const offer = async () => {
    clearInterval(timer);
    try {
      const pairing = changed ? await api('/api/pairing', { turn }) : await api('/api/tunnel/pairing', {});
      let left = pairing.seconds;
      const clock = h('span', {});
      const tick = () => {
        fill(clock, left > 0 ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}` : '');
        if (left <= 0) { clearInterval(timer); fill(area, h('p', {}, t('This code has ended.')), button({ label: t('Show a new code'), icon: 'refresh-cw', kind: 'primary', onClick: () => { void offer(); } })); }
        left -= 1;
      };
      fill(area, h('p', {}, changed ? t('Scan this with the camera of the other device. It must be in the same Wi-Fi.') : t('Scan this with the camera of the phone. Tailscale must be switched on there, with the same account as on this computer.')), qrPicture(pairing.qr),
        h('p', { class: 'soft' }, woven(t('No camera? Open {0}, choose “Use a code instead” and enter:'), h('strong', {}, pairing.address))),
        h('p', { class: 'code' }, `${pairing.code.slice(0, 3)} ${pairing.code.slice(3)}`),
        h('p', { class: 'soft small' }, woven(t('Works once. Ends in {0}'), clock)),
        pairing.more && button({ label: t('Page does not open? Try another address'), icon: 'refresh-cw', kind: 'quiet', onClick: () => { turn += 1; void offer(); } }),
        changed && firstTime());
      tick();
      timer = setInterval(tick, 1000);
    } catch (error) { fill(area, h('p', { class: 'problem' }, explain(error))); }
  };
  /** @param {Network} network */
  const show = network => {
    clearInterval(timer);
    fill(top, networkSwitch(network, next => { changed?.(next); show(next); }));
    if (network.enabled) void offer();
    else fill(area, h('p', { class: 'soft' }, t('Switch this on to use Veil on your phone, tablet or TV.')));
  };
  const stop = onNews('paired', detail => { dialog.close(); toast(t`${deviceName(detail.device)} is connected.`); });
  void dialog.closed.then(() => { clearInterval(timer); stop(); api('/api/pairing/cancel', {}).catch(() => {}); });
  if (!changed) { await offer(); return; }
  try { show(await api('/api/network')); } catch (error) { fill(area, h('p', { class: 'problem' }, explain(error))); }
  /** @type {HTMLElement | null} */ (top.querySelector('input'))?.focus();
}

/** @type {Record<Device, { name: string, steps: string[] }>} */
const GUIDES = {
  iphone: { name: t('iPhone, iPad'), steps: [
    t('Download the certificate and allow it. If it is in the Files app, tap it there.'),
    t('Open the Settings app, tap “Profile Downloaded” and install it.'),
    t('In Settings, open General, About, Certificate Trust Settings and switch on Veil.')] },
  android: { name: 'Android', steps: [
    t('Download the certificate.'),
    t('Open the Settings app and search for “CA certificate”.'),
    t('Choose “Install anyway” and pick the file veil.crt.')] },
  firefox: { name: t('Firefox on Android'), steps: [
    t('Download the certificate.'),
    t('Open the Settings app of the device and search for “CA certificate”. Choose “Install anyway” and pick the file veil.crt.'),
    t('In Firefox, open Settings, then About Firefox, and tap the Firefox logo five times.'),
    t('Go back one step. Open “Secret Settings”, switch on “Use third party CA certificates” and restart Firefox.')] },
  windows: { name: 'Windows', steps: [
    t('Download the certificate, open it and choose “Install Certificate”.'),
    t('Choose “Current User”, then “Place all certificates in the following store”.'),
    t('Pick “Trusted Root Certification Authorities”, finish, and restart the browser.')] },
  mac: { name: 'Mac', steps: [
    t('Download the certificate and open it. It is added to Keychain Access.'),
    t('In Keychain Access, double-click “Veil”.'),
    t('Open “Trust”, choose “Always Trust” and restart the browser.')] },
  other: { name: 'Linux', steps: [
    t('Download the certificate.'),
    t('In the settings of your browser, search for “certificates” and open the list of authorities.'),
    t('Import the file veil.crt and allow it for websites.')] },
};

/** How this device stops warning about Veil. */
export async function openCertificateGuide() {
  const list = h('ol', { class: 'steps' });
  const print = h('p', { class: 'fingerprint soft' });
  /** @param {Device} device */
  const show = device => fill(list, GUIDES[device].steps.map(step => h('li', {}, h('span', {}, step))));
  const device = thisDevice();
  show(device);
  openDialog({ title: t('Remove the browser warning'), content: [
    h('p', { class: 'soft' }, t('With Veil’s certificate, this device knows that it is really talking to your computer.')),
    h('a', { class: 'button primary', href: '/api/certificate', download: 'veil.crt', data: { first: '' } }, icon('download'), t('Download certificate')),
    list,
    h('details', {}, h('summary', {}, t('Another kind of device, or check the certificate')),
      h('div', { class: 'stack' },
        choiceField({ label: t('Steps for'), options: /** @type {[Device, string][]} */ (Object.entries(GUIDES).map(([key, guide]) => [key, guide.name])), value: device, onChange: show }),
        h('p', { class: 'soft small' }, t('The certificate that you install should show this SHA-256 fingerprint:')), print)),
  ] });
  setPrefs({ guideSeen: true });
  try { fill(print, (await api('/api/certificate/status')).fingerprint); } catch { /* Only extra information. */ }
}

/** Offer the guide once on a device that came over the network. @param {() => void} done */
export function certificateOffer(done) {
  return h('section', { class: 'card stack' }, h('h2', {}, t('This device is connected')),
    h('p', { class: 'soft' }, t('If your browser showed a warning, a few short steps remove it permanently.')),
    h('div', { class: 'row' },
      button({ label: t('Show me how'), icon: 'shield-check', kind: 'primary', onClick: () => { done(); void openCertificateGuide(); } }),
      button({ label: t('No, thanks'), kind: 'quiet', onClick: () => { done(); setPrefs({ guideSeen: true }); } })));
}
