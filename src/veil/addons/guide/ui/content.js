/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What Guide says. Tools describe themselves, so only what connects several of them is here.

import { t } from '../../kit/i18n.js';

/** ``href`` is a place in Veil, and ``go`` says what is there. @typedef {{ id: string, icon: string, title: string, text: string, href?: string, go?: string, owner?: boolean }} Step ``owner`` marks what only the owner of Veil can do. */
/** @typedef {{ tool: string, text: string }} Part */

/** The pages of Guide, as cards on its first one. @type {{ id: string, icon: string, title: string, text: string }[]} */
export const PAGES = [
  { id: 'start', icon: 'rocket', title: t('First steps'), text: t('The most useful things to set up, one after the other.') },
  { id: 'phone', icon: 'smartphone', title: t('Connect a phone'), text: t('Use Veil on every device in your home.') },
  { id: 'together', icon: 'workflow', title: t('Tools that work together'), text: t('Ideas that take one minute.') },
  { id: 'gamepad', icon: 'gamepad-2', title: t('Gamepad'), text: t('What each button does now.') },
  { id: 'keyboard', icon: 'keyboard', title: t('Keyboard'), text: t('Keys that work everywhere.') },
  { id: 'privacy', icon: 'shield-check', title: t('Privacy and security'), text: t('Where your data is, and who can see it.') },
];

/** Things to do, which people tick off. @type {Record<string, { intro: string, steps: Step[] }>} */
export const WALKS = {
  start: { intro: t('You do not need all of this. Choose what sounds useful, and check it off when it is done.'), steps: [
    { id: 'look', icon: 'palette', title: t('Make it look right'), text: t('Light or dark, larger text, more contrast, less motion: each device has its own choice.'), href: 'settings/appearance', go: t('Choose a look') },
    { id: 'home', icon: 'house', title: t('Arrange the homepage'), text: t('Put the tools that you use at the front, and choose small summaries for the top.'), href: 'settings/navigation/homepage', go: t('Arrange the homepage') },
    { id: 'tools', icon: 'blocks', title: t('Leave out what you do not need'), text: t('A tool that is switched off needs nothing and appears nowhere. What it has stored stays.'), href: 'settings/addons', go: t('Choose the tools') },
    { id: 'phone', icon: 'smartphone', title: t('Connect a phone'), text: t('With a code to scan. This takes about a minute.'), href: 'guide/phone', go: t('Show me how') },
    { id: 'people', icon: 'users', title: t('Share Veil at home'), text: t('Everyone gets their own password and their own things. You choose which folders the others may see.'), href: 'settings/users', go: t('Add a person'), owner: true },
    { id: 'programs', icon: 'package', title: t('Set up the helpers'), text: t('Some tools need free programs, such as FFmpeg for videos. Veil loads and checks them for you.'), href: 'settings/advanced/helper-programs', go: t('See the helpers'), owner: true },
    { id: 'notes', icon: 'bell', title: t('Let Veil tell you'), text: t('Reminders and finished tasks. Everything is off until you choose it.'), href: 'settings/notifications', go: t('Choose notifications') },
    { id: 'room', icon: 'gauge', title: t('Keep room for games'), text: t('Veil uses less of this computer while other programs need it. You choose how early.'), href: 'settings/advanced/performance', go: t('See the choices'), owner: true },
    { id: 'backup', icon: 'archive', title: t('Make a first backup'), text: t('One file with your settings and everything that you wrote. Keep it on another device.'), href: 'settings/backup', go: t('Make a backup') },
  ] },
  phone: { intro: t('Do this on the computer that runs Veil. The phone, tablet or TV has to be in the same Wi-Fi.'), steps: [
    { id: 'allow', icon: 'wifi', title: t('Allow devices on your Wi-Fi'), text: t('At first, only the computer itself can open Veil. One switch changes that. A password protects everything.'), href: 'settings/security/devices/allow-devices-on-my-wi-fi', go: t('Open the switch') },
    { id: 'code', icon: 'qr-code', title: t('Scan the code'), text: t('Choose “Connect a phone”, and point the camera of the phone at the code. It works once, for two minutes. A device without a camera takes the short code.'), href: 'settings/security/devices/connect-a-phone', go: t('Show me the code') },
    { id: 'trust', icon: 'shield-check', title: t('Remove the warning of the browser'), text: t('Veil protects the connection with a certificate that it made itself, so the browser asks once. The guide shows the steps for your device.'), href: 'settings/security/devices/remove-the-browser-warning', go: t('Open the guide') },
    { id: 'icon', icon: 'house', title: t('Keep it at hand'), text: t('In the menu of the browser on the phone, choose “Add to Home Screen”. Veil then has an icon of its own.') },
    { id: 'try', icon: 'inbox', title: t('Try it'), text: t('Write a note or add a file on the phone. It is on the computer at once.') },
  ] },
};

/** Several tools, one after the other. @type {{ id: string, icon: string, title: string, text: string, parts: Part[] }[]} */
export const FLOWS = [
  { id: 'paper', icon: 'scan-text', title: t('From a paper to something you know'), text: t('For a list of words, a recipe or a letter.'), parts: [
    { tool: 'scan', text: t('Photograph the page with your phone, and choose “Recognise text”.') },
    { tool: 'notes', text: t('Choose “Use the text” to keep it as a note, with folder and tags.') },
    { tool: 'cards', text: t('Or choose “Make cards”. A line such as “casa = house” becomes a card for learning.') }] },
  { id: 'voice', icon: 'mic', title: t('From a voice memo to a clean text'), text: t('For ideas on the way.'), parts: [
    { tool: 'notes', text: t('Record a memo on your phone with the button for sound, and choose “Transcribe”.') },
    { tool: 'text', text: t('Choose “Clean up the text”. Text removes what is too much and finds hidden characters.') },
    { tool: 'notes', text: t('Copy the result back, and it is on all your devices.') }] },
  { id: 'video', icon: 'captions', title: t('A video with clear sound and subtitles'), text: t('For a talk, a birthday or a lesson.'), parts: [
    { tool: 'editor', text: t('Open the video. Under “Clean up”, take away noise and make the voice evenly loud.') },
    { tool: 'editor', text: t('Under “Speech”, Veil writes the subtitles. Correct what was misheard.') },
    { tool: 'gallery', text: t('Choose “Save next to the video”, and watch it on the TV with the subtitles.') }] },
  { id: 'health', icon: 'pill', title: t('Never forget a dose'), text: t('For medicines, vitamins, or those of someone you care for.'), parts: [
    { tool: 'meds', text: t('Write down what to take and when, and how much is left.') },
    { tool: 'calendar', text: t('Under “Calendars”, switch on the doses and refills. They stand next to your appointments.') },
    { tool: 'meds', text: t('In the settings, under “Notifications”, let Meds remind you.') }] },
  { id: 'wellness', icon: 'heart-pulse', title: t('Look after yourself'), text: t('Water, sleep and mood in ten seconds a day.'), parts: [
    { tool: 'health', text: t('Tap a cup when you drink something, and tell once a day how you slept and how you feel.') },
    { tool: 'meds', text: t('Under “Trends” in Health, choose “Compare with another tool” to see the doses you took below your sleep or mood.') },
    { tool: 'drop', text: t('Send the health export of your phone to this computer, and choose it in Health under “Import or export data”.') }] },
  { id: 'money', icon: 'wallet', title: t('Never miss a bill'), text: t('For rent, subscriptions and everything that comes back.'), parts: [
    { tool: 'finances', text: t('Under “Plans”, write down what comes back, and how many days before you want to know.') },
    { tool: 'calendar', text: t('Under “Calendars”, switch on the bills. They stand next to your appointments, without amounts.') },
    { tool: 'scan', text: t('Photograph a receipt, and choose “Use as a receipt” to keep it with what you spent.') }] },
  { id: 'due', icon: 'list-checks', title: t('A list with days'), text: t('For bills, a trip or the household.'), parts: [
    { tool: 'notes', text: t('Make a checklist, and put a day into a line with the button “Day”.') },
    { tool: 'calendar', text: t('Under “Calendars”, switch on “Checklist items”. Each line stands on its day.') }] },
  { id: 'share', icon: 'eye-off', title: t('Share a picture without its secrets'), text: t('For a sale, a forum or a chat.'), parts: [
    { tool: 'gallery', text: t('Open the picture and hand it to the Editor.') },
    { tool: 'editor', text: t('Hide names and numbers. Under “Export”, all details such as the place are removed.') },
    { tool: 'drop', text: t('Save the result in Drop, and take it from there on your phone.') }] },
  { id: 'words', icon: 'captions', title: t('Find a picture by what it shows'), text: t('For thousands of photos without good names.'), parts: [
    { tool: 'gallery', text: t('Open a picture and press “Details”. Under “Description”, set up the model with one click.') },
    { tool: 'gallery', text: t('Press “Select”, then “More”, and describe everything that is shown as search words. This waits while you play.') },
    { tool: 'caption', text: t('For a post or a website, choose “Alternative text”, correct it, and copy it.') }] },
  { id: 'ocr', icon: 'scan-text', title: t('Get the text out of a photo'), text: t('For a letter, a receipt or a page of a book, in many languages.'), parts: [
    { tool: 'scan', text: t('Choose “Extract text from a photo”. The text recognition (OCR) works on this computer.') },
    { tool: 'scan', text: t('Copy the text, or choose “Searchable PDF” to find the words in the file later.') },
    { tool: 'notes', text: t('Choose “Use the text” in Scan to keep it as a note.') }] },
  { id: 'form', icon: 'signature', title: t('Fill in and sign a form'), text: t('For a contract, a school or the authorities.'), parts: [
    { tool: 'scan', text: t('Photograph the form with your phone. If you have it as a PDF already, begin with the next step.') },
    { tool: 'docs', text: t('Choose “Edit a PDF”. Write into the fields or anywhere on the page, and draw your signature.') },
    { tool: 'drop', text: t('Save the finished PDF in Drop, and take it from there on any device.') }] },
  { id: 'reading', icon: 'book-open-text', title: t('Remember what you read'), text: t('For a textbook, or a book in another language.'), parts: [
    { tool: 'books', text: t('Select a passage to mark it. Choose “Make a card” for what you want to remember.') },
    { tool: 'cards', text: t('The card comes back right before you would forget it.') },
    { tool: 'notes', text: t('In Books, choose “Save as a note or a file” to get all marked passages in one place.') }] },
  { id: 'song', icon: 'music', title: t('From a recording to your music'), text: t('For a concert of your own, or a talk that you may keep.'), parts: [
    { tool: 'downloader', text: t('Choose sound instead of video. The cover and the names are put into the file.') },
    { tool: 'editor', text: t('Cut away the beginning and the end, and make it evenly loud.') },
    { tool: 'tunes', text: t('Listen to it, and put it into a playlist.') }] },
  { id: 'files', icon: 'folder-down', title: t('From a list of links to every device'), text: t('For large files that take a while.'), parts: [
    { tool: 'fetch', text: t('Paste the links and choose Drop as the place. You can close the page meanwhile.') },
    { tool: 'drop', text: t('Open Drop on the other device, and the files are there.') }] },
];

/** What people want to know before they trust a program. @type {Step[]} */
export const PRIVACY = [
  { id: 'place', icon: 'hard-drive', title: t('Everything stays on your computer'), text: t('There is no account and no company behind it. Veil only counts which tools you open, for your own statistics. No one else sees them, and you can switch that off.'), href: 'settings/statistics', go: t('See your statistics') },
  { id: 'closed', icon: 'lock', title: t('Closed until you open it'), text: t('At first, no other device can reach Veil. If you allow it, each one needs your password or a code that works once.'), href: 'settings/security/devices', go: t('See your devices') },
  { id: 'people', icon: 'users', title: t('Everyone has a place of their own'), text: t('If several people use this Veil, no one finds the things of someone else in it. Only the person who looks after the computer can reach all files on it.') },
  { id: 'line', icon: 'shield-check', title: t('Encrypted in your home'), text: t('What goes to your phone or tablet is encrypted, so that no one in the same Wi-Fi can read it.') },
  { id: 'keys', icon: 'key-round', title: t('Passwords are kept like passwords'), text: t('Keys of services are stored encrypted. No page ever shows them again.'), href: 'settings/services', go: t('See your services'), owner: true },
  { id: 'files', icon: 'images', title: t('Your files stay as they are'), text: t('Tools make new files. Your own pictures and videos are never encrypted, and never replaced.') },
  { id: 'internet', icon: 'globe', title: t('The internet only when you ask'), text: t('For example, when you download something or use a calendar of a service. Looking for updates every day is off until you switch it on.'), href: 'settings/general/updates', go: t('See the updates'), owner: true },
  { id: 'others', icon: 'puzzle', title: t('Tools by other people are locked in'), text: t('They cannot see your files, your passwords or other tools. You see what they may do before you install one.'), href: 'settings/addons', go: t('See your tools') },
  { id: 'copy', icon: 'archive', title: t('A copy for bad days'), text: t('An encrypted backup is safe at any place. No one can open it without your passphrase, so keep that well.'), href: 'settings/backup', go: t('Make a backup') },
];
