/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What is where in the settings. The list at the side, the overview on phones and every search read it.
// tests/test_ui_settings.py compares it with the real pages.

import { original, t } from '../kit/i18n.js';

/** @typedef {{ title: string, options?: string[], words?: string, owner?: boolean, hidden?: string[] }} Card ``words`` are other names that people may look for. ``hidden`` options are only for the owner. */
/** @typedef {{ id: string, name: string, icon: string, text: string, cards: Card[], owner?: boolean, member?: string }} Section ``member`` is the text for people who are not the owner. */
/** @typedef {{ path: string, title: string, where: string, icon: string }} Place */

/** @type {Section[]} */
export const SECTIONS = [
  { id: 'general', name: t('General & Appearance'), icon: 'palette', text: t('Theme, language, size of text, start and updates'), member: t('Theme, language and size of text'), cards: [
    { title: t('Theme'), options: [t('Make your own theme'), t('Open a theme file')], words: t('dark light night colour color mode look') },
    { title: t('Language'), options: [t('Language of Veil')], words: 'idioma lengua língua language english español português' },
    { title: t('Easier to see and use'), options: [t('Size of text and buttons'), t('Contrast'), t('Motion'), t('Wide frame around the selected element')], words: t('accessibility high contrast reduced font zoom bigger larger animation focus') },
    { title: t('Shape of everything'), options: [t('Space between things'), t('Corners')], words: t('density compact rounded') },
    { title: t('Pictures'), options: [t('Blur pictures and videos'), t('Strength of the blur')], words: t('privacy hide') },
    { title: t('This computer'), owner: true, options: [t('Run Veil automatically in the background'), t('Show the icon next to the clock'), t('Put Veil on the desktop'), t('Quit Veil')], words: t('start startup autostart boot login tray stop close exit shortcut icon') },
    { title: t('Veil as an app'), words: t('install pwa web app home screen shortcut') },
    { title: t('Updates'), owner: true, options: [t('Check for updates'), t('Look for updates once a day')], words: t('version upgrade new') }] },
  { id: 'navigation', name: t('Navigation & Home'), icon: 'house', text: t('Homepage, summaries and the bar'), cards: [
    { title: t('Homepage'), options: [t('Greeting'), t('Tools'), t('In groups'), t('Background'), t('When Veil opens, begin with'), t('Get my favourite tools ready'), t('Order of the tools')], words: t('home layout cards list favourite start page preload fast') },
    { title: t('At a glance'), words: t('summary summaries widgets') },
    { title: t('Navigation bar'), options: [t('Order'), t('Navigation at the side')], words: t('menu sidebar rail tabs pin hide') },
    { title: t('Start over'), options: [t('Reset the homepage')], words: t('default defaults') }] },
  { id: 'addons', name: t('Addons'), icon: 'blocks', text: t('Switch tools off and on, and set them up'), cards: [
    { title: t('Built-in addons'), words: t('tools apps enable disable') },
    { title: t('Addons by other people'), options: [t('Allow addons by other people')], hidden: [t('Allow addons by other people')], words: t('install repository store extensions plugins community discover') }] },
  { id: 'notifications', name: t('Notifications'), icon: 'bell', text: t('What Veil may tell you, where and when'), cards: [
    { title: t('Notifications'), words: t('alerts messages bell') },
    { title: t('Where'), options: [t('Messages in this browser'), t('Messages on the computer that runs Veil'), t('Show details'), t('Send a test notification')], hidden: [t('Messages on the computer that runs Veil')], words: t('push desktop popup') },
    { title: t('What'), words: t('reminder tasks backups hide sensitive private details locked phone') },
    { title: t('Quiet times'), options: [t('Do not disturb'), t('Quiet hours')], words: t('night silence mute sleep') }] },
  { id: 'statistics', name: t('Statistics'), icon: 'chart-column', text: t('How you use Veil, and how learning goes'), cards: [
    { title: t('How you use Veil'), words: t('usage most used numbers chart') },
    { title: t('Each tool'), words: t('genres pages budget adherence all time') },
    { title: t('Space used by your things'), words: t('storage space disk size backups') },
    { title: t('Learning and habits'), words: t('streak retention mastery adherence') },
    { title: t('Your numbers'), options: [t('Count how often I open my tools'), t('Reset my usage statistics')], words: t('privacy delete') }] },
  { id: 'users', name: t('Users'), icon: 'users', text: t('Your profile, and the people who use this Veil'), member: t('How the others see you'), cards: [
    { title: t('You'), options: [t('Greet me by name')], words: t('name picture photo avatar colour profile') },
    { title: t('People'), owner: true, options: [t('Add a person')], words: t('profiles family members users accounts user account child children guest password folders permission') },
    { title: t('Shared things'), words: t('share give offer inbox notes albums') },
    { title: t('Shared by everybody'), owner: true, words: t('household family common together') }] },
  { id: 'services', name: t('Services & Cloud'), icon: 'cloud', owner: true, text: t('Storage that you already have'), cards: [
    { title: t('Services'), options: [t('Connect a service')], words: t('cloud s3 webdav nas nextcloud storage account') }] },
  { id: 'backup', name: t('Backup & Restore'), icon: 'archive', text: t('Keep everything safe and bring it back'), cards: [
    { title: t('Make a backup'), options: [t('Kind of backup')], words: t('export save copy') },
    { title: t('Automatic backups'), owner: true, words: t('schedule cloud regularly') },
    { title: t('Restore'), words: t('import bring back undo') }] },
  { id: 'gamepad', name: t('Gamepad & Input'), icon: 'gamepad-2', text: t('Buttons, pointer and keyboard'), cards: [
    { title: t('Your gamepad'), options: [t('Test the buttons')], words: t('controller joystick') },
    { title: t('Buttons'), words: t('remap assign controller') },
    { title: t('Pointer'), options: [t('A pointer like the one of a mouse'), t('Speed of the pointer'), t('Fine control')], words: t('cursor mouse stick') },
    { title: t('Sticks'), options: [t('Rest area'), t('Speed of scrolling'), t('Scroll the other way round'), t('Letters on the buttons')], words: t('dead zone deadzone drift invert xbox playstation nintendo') },
    { title: t('Keyboard'), options: [t('On-screen keyboard'), t('Keyboard shortcuts')], words: t('keys typing virtual') },
    { title: t('Start over'), options: [t('Reset to defaults')], words: t('default') }] },
  { id: 'security', name: t('Privacy & Security'), icon: 'shield-check', text: t('Devices, password and certificate'), cards: [
    { title: t('Devices'), options: [t('Allow devices on my Wi-Fi'), t('Connect a phone'), t('Remove the browser warning'), t('Log out all devices')], hidden: [t('Allow devices on my Wi-Fi')], words: t('network lan pair qr code tablet sessions https wifi wi-fi') },
    { title: t('Password and certificate'), options: [t('Change password'), t('Own certificate'), t('Log out')], hidden: [t('Own certificate')], words: t('login tls https key') },
    { title: t('Security activity'), options: [t('Clear this list')], words: t('activity log failed wrong password attempts history who security') }] },
  { id: 'advanced', name: t('Advanced'), icon: 'sliders-horizontal', owner: true, text: t('Memory, address, helper programs, bug reports and removing Veil'), cards: [
    { title: t('Memory and speed'), options: [t('Put unused tools to rest'), t('Step back while this computer is busy'), t('Programs that need the whole computer'), t('Server health')], words: t('ram cpu hibernate performance game recording fast slow monitor uptime') },
    { title: t('Address of Veil'), options: [t('Port')], words: t('number network') },
    { title: t('Helper programs'), words: t('ffmpeg yt-dlp deno tesseract languages text recognition ocr set up download tools') },
    { title: t('Diagnostics and bug reports'), options: [t('Create a bug report'), t('Start in safe mode')], words: t('crash error log problem broken help repair support') },
    { title: t('Your own tool'), options: [t('Build an addon')], words: t('studio developer sdk javascript make') },
    { title: t('Remove Veil'), words: t('uninstall delete') }] },
  { id: 'credits', name: t('Credits & About'), icon: 'heart', text: t('Who made Veil, and what it is made with'), cards: [
    { title: t('About Veil'), options: [t('Source code'), t('Report a problem'), t('Show the first steps again')], words: t('version licence license source code bug') },
    { title: t('People'), words: t('creator author contributors translators designers thanks') },
    { title: t('Libraries and licences'), options: [t('Search libraries and licences')], words: t('third party open source license mit gpl') }] },
];

/** What somebody finds in the settings. Only the owner changes how Veil runs. @param {{ person: { owner: boolean } }} list @returns {Section[]} */
export const sectionsFor = ({ person }) => (person.owner ? SECTIONS : SECTIONS.filter(section => !section.owner).map(section => ({ ...section, text: section.member || section.text,
  cards: section.cards.filter(card => !card.owner).map(card => ({ ...card, options: card.options?.filter(option => !card.hidden?.includes(option)) })) })));

/** Addresses of earlier versions, and places that something links to, such as the icon next to the clock. @type {Record<string, string>} */
export const MOVED = { program: 'general', household: 'users', appearance: 'general', home: 'navigation', bar: 'navigation/navigation-bar', updates: 'general/updates', about: 'credits', diagnostics: 'advanced/diagnostics-and-bug-reports' };

/** The part of an address for a title. @param {string} title */
export const slug = title => original(title).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

/** Text without capitals, accents and special dashes. @param {string} text */
export const plain = text => text.normalize('NFKD').replace(/\p{M}/gu, '').replace(/[\u2010-\u2015]/g, '-').toLowerCase();

/** Every place in the settings, from the largest to the smallest. @param {import('./settings-addons.js').AddonList} list @returns {(Place & { text: string })[]} */
function places(list) {
  const { addons, all } = list;
  const own = sectionsFor(list).flatMap(({ id, name, icon, text, cards }) => [{ path: id, title: name, where: text, icon, text: plain(`${name} ${text}`) },
    ...cards.flatMap(({ title, options = [], words = '' }) => [{ path: `${id}/${slug(title)}`, title, where: name, icon, text: plain(`${title} ${words}`) },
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
