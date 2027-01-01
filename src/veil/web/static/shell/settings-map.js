/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What is where in the settings. The list at the side, the overview on phones and every search read it.
// tests/test_ui_settings.py compares it with the real pages.

import { original, t } from '../kit/i18n.js';

/** @typedef {{ title: string, options?: string[], words?: string, owner?: boolean, hidden?: string[] }} Card ``words`` are other names that people may look for. ``hidden`` options are only for the owner. */
/** @typedef {{ id: string, group: string, name: string, icon: string, text: string, cards: Card[], owner?: boolean, member?: string }} Section ``member`` is the text for people who are not the owner. */
/** @typedef {{ path: string, title: string, where: string, icon: string }} Place */

/** The headings between the parts, from what people change every day to what most never need. */
export const GROUPS = [{ id: 'personal', name: t('Personal') }, { id: 'tools', name: t('Tools and data') }, { id: 'people', name: t('People and safety') }, { id: 'system', name: t('System') }];

/** @type {Section[]} */
export const SECTIONS = [
  { id: 'general', group: 'personal', name: t('General'), icon: 'settings', text: t('Language, startup, app installation and updates'), member: t('Language, time format and app installation'), cards: [
    { title: t('Language and region'), options: [t('Language of Veil'), t('Time format'), t('First day of the week')], words: t('idioma lengua língua language english español português clock hour 12 24 am pm date calendar monday sunday') },
    { title: t('Voice for reading aloud'), options: [t('Choose a voice')], words: t('speech speak tts listen read voices') },
    { title: t('This computer'), owner: true, options: [t('Run Veil automatically in the background'), t('Show the icon next to the clock'), t('Put Veil on the desktop'), t('Restart Veil'), t('Quit Veil')], words: t('start startup autostart boot login tray stop close exit shortcut icon') },
    { title: t('Veil as an app'), words: t('install pwa web app home screen shortcut') },
    { title: t('Updates'), owner: true, options: [t('Check for updates'), t('Check for updates daily')], words: t('version upgrade new') }] },
  { id: 'appearance', group: 'personal', name: t('Appearance'), icon: 'palette', text: t('Theme, layout, animations and accessibility'), cards: [
    { title: t('Theme'), options: [t('Make your own theme'), t('Open a theme file')], words: t('dark light night colour color mode look') },
    { title: t('Layout & style'), options: [t('Spacing'), t('Corners'), t('Card style'), t('Animations')], words: t('density compact rounded radius border shadow flat motion animation') },
    { title: t('Accessibility'), options: [t('Text and button size'), t('Contrast'), t('Thicker focus outline')], words: t('readability display high contrast font zoom bigger larger focus') },
    { title: t('Privacy blur'), options: [t('Blur pictures and videos'), t('Blur strength')], words: t('privacy hide') }] },
  { id: 'navigation', group: 'personal', name: t('Home & Navigation'), icon: 'house', text: t('Your homepage, its summaries and the navigation bar'), cards: [
    { title: t('Homepage'), options: [t('Greeting'), t('Tools'), t('Group by category'), t('Show descriptions'), t('Background'), t('Start page'), t('Preload my most used tools'), t('Order of the tools')], words: t('home layout cards list favourite start page preload fast') },
    { title: t('At a glance'), words: t('summary summaries widgets') },
    { title: t('Navigation bar'), options: [t('Order'), t('Sidebar'), t('Place'), t('Hide the bar automatically'), t('Show names at the bottom'), t('Show dividing lines'), t('Show signs for news')], words: t('menu sidebar rail tabs pin hide alphabetical sort position full screen badge') },
    { title: t('Start over'), options: [t('Reset the homepage')], words: t('default defaults') }] },
  { id: 'notifications', group: 'personal', name: t('Notifications'), icon: 'bell', text: t('What Veil notifies you about, where and when'), cards: [
    { title: t('Notifications'), words: t('alerts messages bell') },
    { title: t('Delivery'), options: [t('Messages in this browser'), t('Messages on the computer that runs Veil'), t('Show details'), t('Send a test notification')], hidden: [t('Messages on the computer that runs Veil')], words: t('push desktop popup') },
    { title: t('Notification types'), words: t('reminder tasks backups hide sensitive private details locked phone') },
    { title: t('Quiet times'), options: [t('Do not disturb'), t('Quiet hours')], words: t('night silence mute sleep') }] },
  { id: 'gamepad', group: 'personal', name: t('Gamepad & Input'), icon: 'gamepad-2', text: t('Gamepad buttons, pointer and keyboard'), cards: [
    { title: t('Your gamepad'), options: [t('Test the buttons')], words: t('controller joystick') },
    { title: t('Buttons'), words: t('remap assign controller') },
    { title: t('Pointer'), options: [t('Mouse-style pointer'), t('Pointer speed'), t('Fine control')], words: t('cursor mouse stick') },
    { title: t('Sticks'), options: [t('Dead zone'), t('Scroll speed'), t('Invert scrolling'), t('Button labels')], words: t('dead zone deadzone drift invert xbox playstation nintendo') },
    { title: t('Keyboard'), options: [t('On-screen keyboard'), t('Microphone in search fields'), t('Keyboard shortcuts')], words: t('keys typing virtual speak voice dictation speech') },
    { title: t('Start over'), options: [t('Reset to defaults')], words: t('default') }] },
  { id: 'addons', group: 'tools', name: t('Addons'), icon: 'blocks', text: t('Turn tools on or off and adjust their settings'), cards: [
    { title: t('Built-in addons'), words: t('tools apps enable disable') },
    { title: t('Third-party addons'), options: [t('Allow third-party addons'), t('Security & permissions')], hidden: [t('Allow third-party addons')], words: t('install repository store extensions plugins community discover security rights revoke quarantine blocked') }] },
  { id: 'folders', group: 'tools', name: t('Folders'), icon: 'folder', text: t('The folders that your tools use, and where new files go'), cards: [
    { title: t('Default folder'), words: t('save location usual destination downloads export') },
    { title: t('Your folders'), words: t('gallery library directory path add rename order members access permission') }] },
  { id: 'services', group: 'tools', name: t('Services & Cloud'), icon: 'cloud', owner: true, text: t('Connect your own storage and services'), cards: [
    { title: t('Services'), options: [t('Connect a service')], words: t('cloud s3 webdav nas nextcloud storage account') }] },
  { id: 'backup', group: 'tools', name: t('Backup & Restore'), icon: 'archive', text: t('Back up your data and restore it'), cards: [
    { title: t('Make a backup'), options: [t('Kind of backup')], words: t('export save copy') },
    { title: t('Automatic backups'), owner: true, words: t('schedule cloud regularly') },
    { title: t('Restore'), words: t('import bring back undo') }] },
  { id: 'statistics', group: 'tools', name: t('Statistics'), icon: 'chart-column', text: t('Your usage, storage and learning progress'), cards: [
    { title: t('How you use Veil'), words: t('usage most used numbers chart') },
    { title: t('Each tool'), words: t('genres pages budget adherence all time') },
    { title: t('Storage'), words: t('storage space disk size backups') },
    { title: t('Learning and habits'), words: t('streak retention mastery adherence') },
    { title: t('Usage data'), options: [t('Track how often I open tools'), t('Reset my usage statistics')], words: t('privacy delete') }] },
  { id: 'users', group: 'people', name: t('Users'), icon: 'users', text: t('Your profile, and the people who use this Veil'), member: t('How the others see you'), cards: [
    { title: t('You'), options: [t('Greet me by name')], words: t('name picture photo avatar colour profile') },
    { title: t('People'), owner: true, options: [t('Add a person')], words: t('profiles family members users accounts user account child children guest password folders permission') },
    { title: t('Shared things'), words: t('share give offer inbox notes albums') },
    { title: t('Shared with everyone'), owner: true, words: t('household family common together') }] },
  { id: 'remote', group: 'people', name: t('Phone & Remote Access'), icon: 'smartphone', text: t('Your devices at home, and a private way from outside'), member: t('Your devices, and how to connect another one'), cards: [
    { title: t('Devices'), options: [t('Allow devices on my Wi-Fi'), t('Connect a phone'), t('Remove the browser warning'), t('Log out all devices')], hidden: [t('Allow devices on my Wi-Fi')], words: t('network lan pair qr code tablet sessions https wifi wi-fi') },
    { title: t('Away from home and blocked Wi-Fi'), owner: true, words: t('tailscale vpn tunnel remote mobile data 4g 5g hotel campus internet outside anywhere') }] },
  { id: 'security', group: 'people', name: t('Privacy & Security'), icon: 'shield-check', text: t('Password, certificate and security activity'), cards: [
    { title: t('Password and certificate'), options: [t('Change password'), t('Own certificate'), t('Log out')], hidden: [t('Own certificate')], words: t('login tls https key') },
    { title: t('Security activity'), options: [t('Clear this list')], words: t('activity log failed wrong password attempts history who security') }] },
  { id: 'advanced', group: 'system', name: t('Advanced'), icon: 'sliders-horizontal', owner: true, text: t('Performance, network port, helper programs, diagnostics and uninstalling'), cards: [
    { title: t('Performance'), options: [t('Hibernate unused tools'), t('Give way to other programs'), t('Priority programs'), t('Restart Veil')], words: t('ram cpu hibernate performance game recording fast slow restart reboot') },
    { title: t('Network port'), options: [t('Port')], words: t('number network address') },
    { title: t('Helper programs'), words: t('ffmpeg yt-dlp deno whisper tesseract languages text recognition ocr set up download tools') },
    { title: t('Diagnostics and bug reports'), options: [t('Create a bug report'), t('Start in safe mode')], words: t('crash error log problem broken help repair support') },
    { title: t('Addon Creator'), options: [t('Show in the navigation bar')], words: t('build create new visual designer developer sdk code') },
    { title: t('How addons are made'), options: [t('Open the studio')], words: t('studio developer sdk javascript make') },
    { title: t('Uninstall Veil'), words: t('uninstall delete remove') }] },
  { id: 'health', group: 'system', name: t('Server health'), icon: 'heart-pulse', owner: true, text: t('How this computer and Veil are doing, and what went wrong before'), cards: [
    { title: t('Right now'), options: [t('Show the measurements as tables')], words: t('cpu ram memory disk processor monitor uptime load chart') },
    { title: t('Problems and faults'), words: t('crash hang error log history bug report failed stopped') },
    { title: t('Tools'), options: [t('Hibernate unused now')], words: t('memory hibernate sleep awake pin') },
    { title: t('People and devices'), words: t('sessions logged in') },
    { title: t('Helper programs'), words: t('ffmpeg yt-dlp version missing') }] },
  { id: 'credits', group: 'system', name: t('Credits & About'), icon: 'heart', text: t('Who made Veil and what it is built with'), cards: [
    { title: t('About Veil'), options: [t('Source code'), t('Report a problem'), t('Show the introduction again')], words: t('version licence license source code bug') },
    { title: t('People'), words: t('creator author contributors translators designers thanks') },
    { title: t('Libraries and licences'), options: [t('Search libraries and licences')], words: t('third party open source license mit gpl') }] },
];

/** What somebody finds in the settings. Only the owner changes how Veil runs. @param {{ person: { owner: boolean } }} list @returns {Section[]} */
export const sectionsFor = ({ person }) => (person.owner ? SECTIONS : SECTIONS.filter(section => !section.owner).map(section => ({ ...section, text: section.member || section.text,
  cards: section.cards.filter(card => !card.owner).map(card => ({ ...card, options: card.options?.filter(option => !card.hidden?.includes(option)) })) })));

/** Addresses of earlier versions, and places that something links to, such as the icon next to the clock. @type {Record<string, string>} */
export const MOVED = { 'notifications/where': 'notifications/delivery', 'notifications/what': 'notifications/notification-types', program: 'general', household: 'users', home: 'navigation', bar: 'navigation/navigation-bar', updates: 'general/updates', about: 'credits', diagnostics: 'advanced/diagnostics-and-bug-reports',
  'general/theme': 'appearance/theme', 'general/easier-to-see-and-use': 'appearance/accessibility', 'general/shape-of-everything': 'appearance/layout-style', 'general/pictures': 'appearance/privacy-blur', 'general/language': 'general/language-and-region',
  'advanced/memory-and-speed': 'advanced/performance', 'advanced/address-of-veil': 'advanced/network-port', 'advanced/remove-veil': 'advanced/uninstall-veil', 'addons/addons-by-other-people': 'addons/third-party-addons' };

/** The part of an address for a title. @param {string} title */
export const slug = title => original(title).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

/** Text without capitals, accents and special dashes. @param {string} text */
export const plain = text => text.normalize('NFKD').replace(/\p{M}/gu, '').replace(/[\u2010-\u2015]/g, '-').toLowerCase();

/** Every place in the settings, from the largest to the smallest. @param {import('./settings-addons.js').AddonList} list @returns {(Place & { text: string })[]} */
function places(list) {
  const { addons, all } = list;
  const own = sectionsFor(list).flatMap(({ id, name, icon, text, cards }) => [{ path: id, title: name, where: text, icon, text: plain(`${name} ${text}`) },
    ...cards.flatMap(({ title, options = [], words = '' }) => [{ path: `${id}/${slug(title)}`, title, where: name, icon, text: plain(`${title} ${words} ${name}`) },
      ...options.map(option => ({ path: `${id}/${slug(title)}/${slug(option)}`, title: option, where: `${name} · ${title}`, icon, text: plain(`${option} ${title}`) }))])]);
  const tools = all.filter(item => !item.by_others).flatMap(item => [{ path: `addons/built-in-addons/${item.id}`, title: item.name, where: t('Addons'), icon: item.icon, text: plain(`${item.name} ${item.description}`) },
    ...(addons.find(addon => addon.id === item.id)?.settings || []).map(setting => ({ path: `addons/built-in-addons/${item.id}/${slug(setting.label)}`, title: setting.label, where: t`Addons · ${item.name}`, icon: item.icon, text: plain(`${setting.label} ${item.name}`) }))]);
  return [...own, ...tools];
}

/**
 * Find places by words. All of them have to be there, and names that begin with them come first.
 * @param {import('./settings-addons.js').AddonList} list @param {string} query @param {number} [limit] @returns {Place[]}
 */
export function findSettings(list, query, limit = 20) {
  const words = plain(query).split(/\s+/).filter(Boolean).slice(0, 8);
  if (!words.length) return [];
  /** @param {Place} place */
  const rank = place => { const title = plain(place.title); return title.startsWith(words[0]) ? 0 : words.every(word => title.includes(word)) ? 1 : 2; };
  return places(list).filter(place => words.every(word => place.text.includes(word))).map(place => ({ place, rank: rank(place) }))
    .sort((a, b) => a.rank - b.rank).slice(0, limit).map(({ place: { path, title, where, icon } }) => ({ path, title, where, icon }));
}
