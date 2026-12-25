/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What Guide says. Tools describe themselves, so only what connects several of them is here.

/** ``href`` is a place in Veil, and ``go`` says what is there. @typedef {{ id: string, icon: string, title: string, text: string, href?: string, go?: string, owner?: boolean }} Step ``owner`` marks what only the owner of Veil can do. */
/** @typedef {{ tool: string, text: string }} Part */

/** The pages of Guide, as cards on its first one. @type {{ id: string, icon: string, title: string, text: string }[]} */
export const PAGES = [
  { id: 'start', icon: 'rocket', title: 'First steps', text: 'The most useful things to set up, one after the other.' },
  { id: 'phone', icon: 'smartphone', title: 'Connect a phone', text: 'Use Veil on every device in your home.' },
  { id: 'together', icon: 'workflow', title: 'Tools that work together', text: 'Ideas that take one minute.' },
  { id: 'gamepad', icon: 'gamepad-2', title: 'Gamepad', text: 'What each button does now.' },
  { id: 'keyboard', icon: 'keyboard', title: 'Keyboard', text: 'Keys that work everywhere.' },
  { id: 'privacy', icon: 'shield-check', title: 'Privacy and security', text: 'Where your data is, and who can see it.' },
];

/** Things to do, which people tick off. @type {Record<string, { intro: string, steps: Step[] }>} */
export const WALKS = {
  start: { intro: 'You do not need all of this. Choose what sounds useful, and tick it off when it is done.', steps: [
    { id: 'look', icon: 'palette', title: 'Make it look right', text: 'Light or dark, larger text, more contrast, less motion: each device has its own choice.', href: 'settings/general', go: 'Choose a look' },
    { id: 'home', icon: 'house', title: 'Arrange the homepage', text: 'Put the tools that you use at the front, and choose small summaries for the top.', href: 'settings/navigation/homepage', go: 'Arrange the homepage' },
    { id: 'tools', icon: 'blocks', title: 'Leave out what you do not need', text: 'A tool that is switched off needs nothing and appears nowhere. What it has stored stays.', href: 'settings/addons', go: 'Choose the tools' },
    { id: 'phone', icon: 'smartphone', title: 'Connect a phone', text: 'With a code to scan. This takes about a minute.', href: 'guide/phone', go: 'Show me how' },
    { id: 'people', icon: 'users', title: 'Share Veil at home', text: 'Everybody gets an own password and own things. You choose which folders the others may see.', href: 'settings/household', go: 'Add a person', owner: true },
    { id: 'programs', icon: 'package', title: 'Set up the helpers', text: 'Some tools need free programs, such as FFmpeg for videos. Veil loads and checks them for you.', href: 'settings/advanced/helper-programs', go: 'See the helpers', owner: true },
    { id: 'notes', icon: 'bell', title: 'Let Veil tell you', text: 'Reminders and finished tasks. Everything is off until you choose it.', href: 'settings/notifications', go: 'Choose notifications' },
    { id: 'room', icon: 'gauge', title: 'Keep room for games', text: 'Veil uses less of this computer while other programs need it. You choose how early.', href: 'settings/advanced/memory-and-speed', go: 'See the choices', owner: true },
    { id: 'backup', icon: 'archive', title: 'Make a first backup', text: 'One file with your settings and everything that you wrote. Keep it on another device.', href: 'settings/backup', go: 'Make a backup' },
  ] },
  phone: { intro: 'Do this on the computer that runs Veil. The phone, tablet or TV has to be in the same Wi-Fi.', steps: [
    { id: 'allow', icon: 'wifi', title: 'Allow devices on your Wi-Fi', text: 'At first, only the computer itself can open Veil. One switch changes that. A password protects everything.', href: 'settings/security/devices/allow-devices-on-my-wi-fi', go: 'Open the switch' },
    { id: 'code', icon: 'qr-code', title: 'Scan the code', text: 'Choose “Connect a phone”, and point the camera of the phone at the code. It works once, for two minutes. A device without a camera takes the short code.', href: 'settings/security/devices/connect-a-phone', go: 'Show me the code' },
    { id: 'trust', icon: 'shield-check', title: 'Remove the warning of the browser', text: 'Veil protects the connection with a certificate that it made itself, so the browser asks once. The guide shows the steps for your device.', href: 'settings/security/devices/remove-the-browser-warning', go: 'Open the guide' },
    { id: 'icon', icon: 'house', title: 'Keep it at hand', text: 'In the menu of the browser on the phone, choose “Add to Home Screen”. Veil then has an icon of its own.' },
    { id: 'try', icon: 'inbox', title: 'Try it', text: 'Write a note or add a file on the phone. It is on the computer at once.' },
  ] },
};

/** Several tools, one after the other. @type {{ id: string, icon: string, title: string, text: string, parts: Part[] }[]} */
export const FLOWS = [
  { id: 'paper', icon: 'scan-text', title: 'From a paper to something you know', text: 'For a list of words, a recipe or a letter.', parts: [
    { tool: 'scan', text: 'Photograph the page with your phone, and choose “Recognise text”.' },
    { tool: 'notes', text: 'Choose “Use the text” to keep it as a note, with folder and tags.' },
    { tool: 'cards', text: 'Or choose “Make cards”. A line such as “casa = house” becomes a card for learning.' }] },
  { id: 'voice', icon: 'mic', title: 'From a voice memo to a clean text', text: 'For ideas on the way.', parts: [
    { tool: 'notes', text: 'Record a memo on your phone with the button for sound, and choose “Transcribe”.' },
    { tool: 'text', text: 'Choose “Clean up the text”. Text removes what is too much and finds hidden characters.' },
    { tool: 'notes', text: 'Copy the result back, and it is on all your devices.' }] },
  { id: 'video', icon: 'captions', title: 'A video with clear sound and subtitles', text: 'For a talk, a birthday or a lesson.', parts: [
    { tool: 'editor', text: 'Open the video. Under “Clean up”, take away noise and make the voice evenly loud.' },
    { tool: 'editor', text: 'Under “Speech”, Veil writes the subtitles. Correct what was misheard.' },
    { tool: 'gallery', text: 'Choose “Save next to the video”, and watch it on the TV with the subtitles.' }] },
  { id: 'health', icon: 'pill', title: 'Never forget a dose', text: 'For medicines, vitamins, or those of somebody you care for.', parts: [
    { tool: 'meds', text: 'Write down what to take and when, and how much is left.' },
    { tool: 'calendar', text: 'Under “Calendars”, switch on the doses and refills. They stand next to your appointments.' },
    { tool: 'meds', text: 'In the settings, under “Notifications”, let Meds remind you.' }] },
  { id: 'due', icon: 'list-checks', title: 'A list with days', text: 'For bills, a trip or the household.', parts: [
    { tool: 'notes', text: 'Make a list to tick off, and put a day into a line with the button “Day”.' },
    { tool: 'calendar', text: 'Under “Calendars”, switch on “Things to tick off”. Each line stands on its day.' }] },
  { id: 'share', icon: 'eye-off', title: 'Share a picture without its secrets', text: 'For a sale, a forum or a chat.', parts: [
    { tool: 'gallery', text: 'Open the picture and hand it to the Editor.' },
    { tool: 'editor', text: 'Hide names and numbers. Under “Export”, all details such as the place are removed.' },
    { tool: 'drop', text: 'Save the result in Drop, and take it from there on your phone.' }] },
  { id: 'files', icon: 'folder-down', title: 'From a list of links to every device', text: 'For large files that take a while.', parts: [
    { tool: 'fetch', text: 'Paste the links and choose Drop as the place. You can close the page meanwhile.' },
    { tool: 'drop', text: 'Open Drop on the other device, and the files are there.' }] },
];

/** What people want to know before they trust a program. @type {Step[]} */
export const PRIVACY = [
  { id: 'place', icon: 'hard-drive', title: 'Everything stays on your computer', text: 'There is no account and no company behind it. Veil only counts which tools you open, for your own statistics. Nobody else sees them, and you can switch that off.', href: 'settings/statistics', go: 'See your statistics' },
  { id: 'closed', icon: 'lock', title: 'Closed until you open it', text: 'At first, no other device can reach Veil. If you allow it, each one needs your password or a code that works once.', href: 'settings/security/devices', go: 'See your devices' },
  { id: 'people', icon: 'users', title: 'Everybody has a place of their own', text: 'If several people use this Veil, nobody finds the things of somebody else in it. Only the person who looks after the computer can reach all files on it.' },
  { id: 'line', icon: 'shield-check', title: 'Encrypted in your home', text: 'What goes to your phone or tablet is encrypted, so that nobody in the same Wi-Fi can read it.' },
  { id: 'keys', icon: 'key-round', title: 'Passwords are kept like passwords', text: 'Keys of services are stored encrypted. No page ever shows them again.', href: 'settings/services', go: 'See your services', owner: true },
  { id: 'files', icon: 'images', title: 'Your files stay as they are', text: 'Tools make new files. Your own pictures and videos are never encrypted, and never replaced.' },
  { id: 'internet', icon: 'globe', title: 'The internet only when you ask', text: 'For example, when you download something or use a calendar of a service. Looking for updates every day is off until you switch it on.', href: 'settings/general/updates', go: 'See the updates', owner: true },
  { id: 'others', icon: 'puzzle', title: 'Tools by other people are locked in', text: 'They cannot see your files, your passwords or other tools. You see what they may do before you install one.', href: 'settings/addons', go: 'See your tools' },
  { id: 'copy', icon: 'archive', title: 'A copy for bad days', text: 'An encrypted backup is safe at any place. Nobody can open it without your passphrase, so keep that well.', href: 'settings/backup', go: 'Make a backup' },
];
