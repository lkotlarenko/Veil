/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What is where in the settings. The list at the side, the overview on phones and every search read it.
// tests/test_ui_settings.py compares it with the real pages.

/** @typedef {{ title: string, options?: string[], words?: string, owner?: boolean, hidden?: string[] }} Card ``words`` are other names that people may look for. ``hidden`` options are only for the owner. */
/** @typedef {{ id: string, name: string, icon: string, text: string, cards: Card[], owner?: boolean, member?: string }} Section ``member`` is the text for people who are not the owner. */
/** @typedef {{ path: string, title: string, where: string, icon: string }} Place */

/** @type {Section[]} */
export const SECTIONS = [
  { id: 'general', name: 'General & Appearance', icon: 'palette', text: 'Theme, size of text, start and updates', member: 'Theme and size of text', cards: [
    { title: 'Theme', options: ['Make your own theme', 'Open a theme file'], words: 'dark light night colour color mode look' },
    { title: 'Easier to see and use', options: ['Size of text and buttons', 'Contrast', 'Motion', 'Wide frame around the selected element'], words: 'accessibility high contrast reduced font zoom bigger larger animation focus' },
    { title: 'Shape of everything', options: ['Space between things', 'Corners'], words: 'density compact rounded' },
    { title: 'Pictures', options: ['Blur pictures and videos', 'Strength of the blur'], words: 'privacy hide' },
    { title: 'This computer', owner: true, options: ['Run Veil automatically in the background', 'Show the icon next to the clock', 'Quit Veil'], words: 'start startup autostart boot login tray stop close exit' },
    { title: 'Updates', owner: true, options: ['Check for updates', 'Look for updates once a day'], words: 'version upgrade new' },
    { title: 'About', words: 'version licence license source code' }] },
  { id: 'navigation', name: 'Navigation & Home', icon: 'house', text: 'Homepage, summaries and the bar', cards: [
    { title: 'Homepage', options: ['Greeting', 'Tools', 'In groups', 'Background', 'When Veil opens, begin with', 'Order of the tools'], words: 'home layout cards list favourite start page' },
    { title: 'At a glance', words: 'summary summaries widgets' },
    { title: 'Navigation bar', options: ['Order', 'Navigation at the side'], words: 'menu sidebar rail tabs pin hide' },
    { title: 'Start over', options: ['Reset the homepage'], words: 'default defaults' }] },
  { id: 'addons', name: 'Addons', icon: 'blocks', text: 'Switch tools off and on, and set them up', cards: [
    { title: 'Built-in addons', words: 'tools apps enable disable' },
    { title: 'Addons by other people', options: ['Allow addons by other people'], hidden: ['Allow addons by other people'], words: 'install repository store extensions plugins' }] },
  { id: 'notifications', name: 'Notifications', icon: 'bell', text: 'What Veil may tell you, where and when', cards: [
    { title: 'Notifications', words: 'alerts messages bell' },
    { title: 'Where', options: ['Messages of this browser', 'Messages of the computer that runs Veil', 'Show details', 'Send a test notification'], hidden: ['Messages of the computer that runs Veil'], words: 'push desktop popup' },
    { title: 'What', words: 'reminder tasks backups' },
    { title: 'Quiet times', options: ['Do not disturb', 'Quiet hours'], words: 'night silence mute sleep' }] },
  { id: 'statistics', name: 'Statistics', icon: 'chart-column', text: 'How you use Veil, and how learning goes', cards: [
    { title: 'How you use Veil', words: 'usage most used numbers chart' },
    { title: 'Room of your things', words: 'storage space disk size backups' },
    { title: 'Learning and habits', words: 'streak retention mastery adherence' },
    { title: 'Your numbers', options: ['Count how often I open my tools', 'Reset my usage statistics'], words: 'privacy delete' }] },
  { id: 'household', name: 'Household', icon: 'users', owner: true, text: 'People who share this Veil', cards: [
    { title: 'People', options: ['Add a person'], words: 'profiles family members users accounts user account child children guest password folders permission' },
    { title: 'Shared by everybody', words: 'household family common together' }] },
  { id: 'services', name: 'Services & Cloud', icon: 'cloud', owner: true, text: 'Storage that you already have', cards: [
    { title: 'Services', options: ['Connect a service'], words: 'cloud s3 webdav nas nextcloud storage account' }] },
  { id: 'backup', name: 'Backup & Restore', icon: 'archive', text: 'Keep everything safe and bring it back', cards: [
    { title: 'Make a backup', options: ['Kind of backup'], words: 'export save copy' },
    { title: 'Automatic backups', owner: true, words: 'schedule cloud regularly' },
    { title: 'Restore', words: 'import bring back undo' }] },
  { id: 'gamepad', name: 'Gamepad & Input', icon: 'gamepad-2', text: 'Buttons, pointer and keyboard', cards: [
    { title: 'Your gamepad', options: ['Test the buttons'], words: 'controller joystick' },
    { title: 'Buttons', words: 'remap assign controller' },
    { title: 'Pointer', options: ['A pointer like the one of a mouse', 'Speed of the pointer', 'Fine control'], words: 'cursor mouse stick' },
    { title: 'Sticks', options: ['Rest area', 'Speed of scrolling', 'Scroll the other way round', 'Letters on the buttons'], words: 'dead zone deadzone drift invert xbox playstation nintendo' },
    { title: 'Keyboard', options: ['On-screen keyboard', 'Keyboard shortcuts'], words: 'keys typing virtual' },
    { title: 'Start over', options: ['Reset to defaults'], words: 'default' }] },
  { id: 'security', name: 'Privacy & Security', icon: 'shield-check', text: 'Devices, password and certificate', cards: [
    { title: 'Devices', options: ['Allow devices on my Wi-Fi', 'Connect a phone', 'Remove the browser warning', 'Log out all devices'], hidden: ['Allow devices on my Wi-Fi'], words: 'network lan pair qr code tablet sessions https wifi wi-fi' },
    { title: 'Password and certificate', options: ['Change password', 'Own certificate', 'Log out'], hidden: ['Own certificate'], words: 'login tls https key' }] },
  { id: 'advanced', name: 'Advanced', icon: 'sliders-horizontal', owner: true, text: 'Memory, address, helper programs and removing Veil', cards: [
    { title: 'Memory and speed', options: ['Put unused tools to rest', 'Step back while this computer is busy', 'Programs that need the whole computer', 'Server health'], words: 'ram cpu hibernate performance game recording fast slow monitor uptime' },
    { title: 'Address of Veil', options: ['Port'], words: 'number network' },
    { title: 'Helper programs', words: 'ffmpeg yt-dlp deno tesseract languages text recognition ocr set up download tools' },
    { title: 'Your own tool', options: ['Build an addon'], words: 'studio developer sdk javascript make' },
    { title: 'Remove Veil', words: 'uninstall delete' }] },
];

/** What somebody finds in the settings. Only the owner changes how Veil runs. @param {{ person: { owner: boolean } }} list @returns {Section[]} */
export const sectionsFor = ({ person }) => (person.owner ? SECTIONS : SECTIONS.filter(section => !section.owner).map(section => ({ ...section, text: section.member || section.text,
  cards: section.cards.filter(card => !card.owner).map(card => ({ ...card, options: card.options?.filter(option => !card.hidden?.includes(option)) })) })));

/** Addresses of earlier versions, and places that something links to, such as the icon next to the clock. @type {Record<string, string>} */
export const MOVED = { program: 'general', appearance: 'general', home: 'navigation', bar: 'navigation/navigation-bar', updates: 'general/updates' };

/** The part of an address for a title. @param {string} title */
export const slug = title => title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

/** Text without capitals, accents and special dashes. @param {string} text */
export const plain = text => text.normalize('NFKD').replace(/\p{M}/gu, '').replace(/[\u2010-\u2015]/g, '-').toLowerCase();

/** Every place in the settings, from the largest to the smallest. @param {import('./settings-addons.js').AddonList} list @returns {(Place & { text: string })[]} */
function places(list) {
  const { addons, all } = list;
  const own = sectionsFor(list).flatMap(({ id, name, icon, text, cards }) => [{ path: id, title: name, where: text, icon, text: plain(`${name} ${text}`) },
    ...cards.flatMap(({ title, options = [], words = '' }) => [{ path: `${id}/${slug(title)}`, title, where: name, icon, text: plain(`${title} ${words}`) },
      ...options.map(option => ({ path: `${id}/${slug(title)}/${slug(option)}`, title: option, where: `${name} · ${title}`, icon, text: plain(`${option} ${title}`) }))])]);
  const tools = all.filter(item => !item.by_others).flatMap(item => [{ path: `addons/built-in-addons/${item.id}`, title: item.name, where: 'Addons', icon: item.icon, text: plain(`${item.name} ${item.description}`) },
    ...(addons.find(addon => addon.id === item.id)?.settings || []).map(setting => ({ path: `addons/built-in-addons/${item.id}/${slug(setting.label)}`, title: setting.label, where: `Addons · ${item.name}`, icon: item.icon, text: plain(`${setting.label} ${item.name}`) }))]);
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
