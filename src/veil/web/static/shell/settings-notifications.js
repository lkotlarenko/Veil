/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What Veil may say, where it appears, and when it stays quiet.

import { api } from '../kit/api.js';
import { toast } from '../kit/dialog.js';
import { button, explain, fill, h } from '../kit/dom.js';
import { onNews } from '../kit/events.js';
import { choiceField, settingsForm, switchField, textField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { alertsOn, allowAlerts, showAlert, stopAlerts, whyNot } from './alerts.js';
import { moment } from './notifications.js';
import { attempt, section } from './settings-parts.js';

/** @typedef {import('./settings-addons.js').AddonList} AddonList */
/** @typedef {import('./host.js').AddonInfo} AddonInfo */
/** @typedef {{ id: string, label: string, help: string, settings: string[], on: boolean, pops: boolean }} Topic */
/** @typedef {{ id: string, name: string, icon: string, on: boolean, hides: boolean, topics: Topic[] }} Source */
/**
 * @typedef {{ on: boolean, host: boolean, inside: boolean, gaming: 'planned' | 'nothing' | 'all', details: boolean, quiet: boolean, from: string, to: string, disturb: number,
 *   computer: { works: boolean, problem: string }, sources: Source[] }} Options ``disturb`` is 0, 1 for always, or when it ends.
 */

const API = '/api/notifications';

/**
 * @param {() => AddonList} list
 * @param {(addon: AddonInfo) => void} changed
 * @returns {import('./settings.js').Part}
 */
export function notificationsPart(list, changed) {
  const [main, where, what, quiet] = [0, 1, 2, 3].map(() => h('div', {}));
  const element = h('div', { class: 'settings-part' }, main, where, what, quiet);
  /** What each place showed last. @type {Map<Element, string>} */
  const shown = new Map();
  /** What the last test said. It stays when the rest is drawn again. */
  const status = h('p', { class: 'soft', role: 'status' });
  let over = false;

  /** Draw a place only if it says something new. The focus stays, and nobody loses what they are typing. @param {Element} place @param {unknown} about @param {() => import('../kit/dom.js').Child} make */
  const draw = (place, about, make) => {
    const news = JSON.stringify(about);
    const active = /** @type {HTMLElement | null} */ (document.activeElement);
    const inside = !!active && place.contains(active);
    if (shown.get(place) === news || (inside && active.matches('input.input'))) return;
    shown.set(place, news);
    const all = () => /** @type {HTMLElement[]} */ ([...place.querySelectorAll('input, button')]);
    const at = inside ? all().indexOf(active) : -1;
    fill(place, make());
    if (inside) all()[Math.min(at, all().length - 1)]?.focus();
  };

  /** Change something, and show what holds now, also if it did not work. @param {string} path @param {Record<string, unknown>} data */
  const change = (path, data) => attempt(async () => {
    try { show(await api(`${API}/${path}`, data)); } catch (error) { shown.clear(); await load(); throw error; }
  });
  /** @param {Record<string, unknown>} options */
  const set = options => change('options', { options });

  /** @param {Options} options */
  const mainSection = ({ on }) => section(t('Notifications'), 'bell',
    h('p', { class: 'soft' }, t('Veil can tell you when a long task is done, when a backup failed, or when it is time for something. None of this leaves your own devices, and while it is off, nothing runs for it.')),
    switchField({ label: t('Notifications'), help: t('A bell appears in the navigation. The list behind it is the same on all your devices.'), checked: on, onChange: next => { void set({ on: next }); } }).element);

  /** @param {Options} options */
  const whereSection = ({ host, inside, details, computer }) => {
    const reason = whyNot();
    const browser = switchField({ label: t('Messages in this browser'), checked: alertsOn(), disabled: !!reason && !alertsOn(),
      help: reason || t('Only for this device. They appear while Veil is open in the background, not while you look at it. Phones often stop pages in the background, so do not rely on it there.'),
      onChange: next => { void attempt(async () => { try { await (next ? allowAlerts() : stopAlerts()); } finally { shown.delete(where); await load(); } }); } });
    return section(t('Delivery'), 'monitor',
      !list().person.owner ? h('p', { class: 'soft' }, t('Your notifications are only for you. They never appear on the screen of the computer that runs Veil.'))
        : computer.works ? switchField({ label: t('Messages on the computer that runs Veil'), help: t('They also appear while no browser is open.'), checked: host, onChange: next => { void set({ host: next }); } }).element
        : h('p', { class: 'soft' }, t('The computer that runs Veil has no program that shows messages. The list and your browsers work all the same.')),
      browser.element,
      !isSecureContext && h('a', { class: 'button', href: '#/settings/connect' }, t('Connect this device properly')),
      switchField({ label: t('Messages inside Veil'), help: t('A short line at the bottom while you look at Veil. The list behind the bell always has everything.'), checked: inside, onChange: next => { void set({ inside: next }); } }).element,
      switchField({ label: t('Show details'), help: t('When off, messages outside of Veil only say that there is something new. Private details, such as names of files, are only in the list.'), checked: details, onChange: next => { void set({ details: next }); } }).element,
      h('div', { class: 'stack stack-tight' }, h('div', {}, button({ label: t('Send a test notification'), icon: 'send', onClick: async () => {
        try { fill(status, await test()); } catch (error) { fill(status, explain(error)); }
      } })), status));
  };

  /** Show an example everywhere, and say honestly what is known about it. */
  const test = async () => {
    const { computer, problem, quiet: silent } = await api(`${API}/test`, {});
    const said = [{ shown: t('The computer that runs Veil accepted the message. If you do not see it there, its own quiet mode may be on.'), problem, off: list().person.owner ? t('Messages on the computer are off.') : '' }[/** @type {'shown' | 'problem' | 'off'} */ (computer)]].filter(Boolean);
    if (alertsOn()) {
      await showAlert('test', 'settings/notifications', { title: 'Veil', text: t('Notifications look like this.') });
      said.push(t('This browser got one, too.'));
    }
    said.push(t('It is also in the list behind the bell.'));
    if (silent) said.push(t('It is quiet time now, so other notifications only go to the list.'));
    return said.join(' ');
  };

  /** @param {Source} source */
  const sourceItem = source => {
    const [first] = source.topics;
    const several = source.topics.length > 1;
    const addon = list().addons.find(item => item.id === source.id);
    const forms = (/** @type {Topic} */ topic) => {
      const settings = topic.on && addon ? addon.settings.filter(setting => topic.settings.includes(setting.name)) : [];
      return settings.length > 0 && addon && settingsForm({ settings, values: addon.values, save: async values => {
        addon.values = (await api('/api/settings', { addon: addon.id, values })).values;
        changed(addon);
        toast(t('Saved.'));
      } });
    };
    /** How much one kind of news may do. @param {Topic} topic */
    const reach = topic => {
      const now = !topic.on ? 'off' : topic.pops ? 'pops' : 'list';
      const field = choiceField({ label: topic.label, options: [['pops', t('Pop up')], ['list', t('Only in the list')], ...(several ? [/** @type {[string, string]} */ (['off', t('Off')])] : [])], value: now, onChange: next => { void attempt(async () => {
        const about = { source: source.id, topic: topic.id };
        if (next !== 'off') await api(`${API}/pops`, { ...about, pops: next === 'pops' });
        await change('topic', { ...about, enabled: next !== 'off' });
      }); } });
      if (topic.help) field.append(h('span', { class: 'soft small' }, topic.help));
      return field;
    };
    const hide = () => switchField({ label: t('Hide sensitive details'), help: t('Outside of Veil, such as on a locked phone or on the screen of the computer, a message then only says that there is something new, not which tool it comes from.'),
      checked: source.hides, onChange: hides => { void change('hide', { source: source.id, hides }); } }).element;
    return h('li', {}, h('div', { class: 'stack fill grow' },
      switchField({ label: source.name, help: source.on ? '' : several ? source.topics.map(topic => topic.label).join(' · ') : first.label, checked: source.on, onChange: enabled => { void change('topic', { source: source.id, topic: '', enabled }); } }).element,
      source.on && several && h('div', { class: 'stack fill inset' }, source.topics.flatMap(topic => [reach(topic), forms(topic)]), hide()),
      source.on && !several && h('div', { class: 'stack fill inset' }, reach(first), forms(first), hide())));
  };

  /** @param {Options} options */
  const whatSection = ({ sources }) => section(t('Notification types'), 'list-checks',
    h('p', { class: 'soft' }, t('Choose for each tool what it may tell you. “Pop up” appears on your screens, “Only in the list” waits quietly behind the bell.')), h('ul', { class: 'list' }, sources.map(sourceItem)));

  /** @param {Options} options */
  const quietSection = options => {
    const { disturb } = options;
    const [from, to] = /** @type {const} */ ([[t('Quiet from'), options.from], [t('Until'), options.to]]).map(([label, value]) => textField({ label, value, placeholder: '22:00', inputMode: 'numeric', maxLength: 5 }));
    const problem = h('p', { class: 'problem', role: 'alert' });
    const form = h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {Event} */ event) => {
      event.preventDefault();
      fill(problem);
      try { const next = await api(`${API}/options`, { options: { from: from.input.value.trim(), to: to.input.value.trim() } }); toast(t('Saved.')); options = next; } catch (error) { fill(problem, explain(error)); }
    } } }, h('div', { class: 'row hours' }, from.element, to.element), problem, h('div', {}, button({ label: t('Save'), type: 'submit', kind: 'primary' })));
    /** @type {[string, string][]} */
    const choices = [['off', t('Off')], ...(disturb > 1 ? [/** @type {[string, string]} */ (['', t`Until ${moment(disturb)}`])] : []), ['hour', t('1 hour')], ['tomorrow', t('Until tomorrow')], ['always', t('Until I switch it off')]];
    return section(t('Quiet times'), 'moon',
      h('p', { class: 'soft' }, t('Notifications are still collected in the list, but nothing pops up on any device.')),
      choiceField({ label: t('Do not disturb'), options: choices, value: disturb > 1 ? '' : disturb ? 'always' : 'off', onChange: until => { if (until) void change('disturb', { until }); } }),
      list().person.owner && choiceField({ label: t('While a game or a recording runs'), options: [['planned', t('Only reminders')], ['nothing', t('Nothing')], ['all', t('Everything')]], value: options.gaming, onChange: gaming => { void set({ gaming }); } }),
      list().person.owner && h('p', { class: 'soft small' }, t('This is about the screen of the computer that runs Veil. Your other devices hear about everything.')),
      switchField({ label: t('Quiet hours'), help: t('Every day at the same time, also over midnight.'), checked: options.quiet, onChange: next => { void set({ quiet: next }); } }).element,
      options.quiet && form);
  };

  /** @param {Options} options */
  const show = options => {
    if (over) return;
    const { on, host, inside, details, computer, sources } = options;
    const values = sources.map(source => list().addons.find(addon => addon.id === source.id)?.values);
    draw(main, on, () => mainSection(options));
    draw(where, on && [host, inside, details, computer.works, alertsOn(), whyNot()], () => on && whereSection(options));
    draw(what, on && [sources, values], () => on && whatSection(options));
    draw(quiet, on && [options.quiet, options.gaming, options.from, options.to, options.disturb], () => on && quietSection(options));
  };
  const load = async () => { show(await api(`${API}/options`)); };
  void attempt(load);
  const stops = [onNews('notifications', () => { load().catch(() => {}); }), onNews('missed', () => { load().catch(() => {}); })];
  return { element, show: () => { load().catch(() => {}); }, stop: () => { over = true; stops.forEach(stop => stop()); } };
}
