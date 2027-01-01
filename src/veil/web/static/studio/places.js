/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Everything the map of the studio says. The names of functions are those of docs/ADDON_SDK.md.

import { t } from '../kit/i18n.js';

/**
 * ``calls`` are a function and what it does. ``side`` says who can call it: the page, the program, or both.
 * @typedef {{ call: string, text: string, side?: 'page' | 'program' | 'both' }} Call
 * @typedef {{ id: string, icon: string, name: string, short: string, text: string, can: string[], cannot: string[], calls: Call[], more: string }} Place
 */

/** @type {Place[]} */
export const PLACES = [
  { id: 'page', icon: 'panel-left', name: t('Your page'), short: 'ui/index.js, in a frame',
    text: t('The part that people see. The browser shows it in a frame with an origin of its own, as if it came from another website. It exists only while someone looks at it.'),
    can: [t('Draw anything inside its frame'), t('Use the buttons, fields and dialogs of Veil'), t('Load the files in its own folder')],
    cannot: [t('See the rest of Veil, its cookies or its data'), t('Send a request to any website on its own'), t('Run code that is not in the package')],
    calls: [
      { call: 'export default host => ({ show, receive })', text: t('Builds the page once. Veil calls show whenever its address changes.') },
      { call: 'host.root', text: t('The element that belongs to you.') },
      { call: 'host.addon', text: t('Its name, version and current settings.') },
    ], more: 'the-page' },
  { id: 'program', icon: 'cpu', name: t('Your program'), short: 'backend.js, optional',
    text: t('For secrets, heavy work and files. Veil starts it for one question and ends it after the answer. It runs in Deno without a single permission, in a process of its own with limited time and memory.'),
    can: [t('Answer questions of the page'), t('Work on a task for up to six hours, and show how far it is'), t('Read secret settings, such as an API key')],
    cannot: [t('Open files or folders'), t('Reach the internet or start other programs on its own'), t('Keep running when no one asked for something')],
    calls: [
      { call: 'routes: { async look(data, veil) {} }', text: t('Short questions, asked with host.run.') },
      { call: 'tasks: { async report(data, veil) {} }', text: t('Long work, started with host.startTask. People can stop it at any time.') },
    ], more: 'the-program' },
  { id: 'bridge', icon: 'arrow-left-right', name: t('The bridge'), short: 'host and veil',
    text: t('The only way out of both. It carries messages, never objects of Veil. The page gets it as “host”, the program as “veil”, and both work the same way.'),
    can: [t('Ask Veil for what the addon was allowed'), t('Get updates immediately, on all open devices'), t('Follow the theme, the text size and the gamepad of the user')],
    cannot: [t('Pass on passwords, keys or addresses of services'), t('Reach a function that is not on the list')],
    calls: [
      { call: 'host.run(name, data)', text: t('Asks your program.'), side: 'page' },
      { call: 'host.startTask(name, { files })', text: t('Starts long work, with progress and a button to stop.'), side: 'page' },
      { call: 'host.live(load, draw)', text: t('Draws something again whenever the program says that it changed.'), side: 'page' },
      { call: 'veil.tellPages(data)', text: t('Lets every open page know, on all devices.'), side: 'program' },
      { call: 'host.has(name)', text: t('Whether this version of Veil offers something.'), side: 'both' },
    ], more: 'what-host-offers' },
  { id: 'gate', icon: 'shield-check', name: t('The gate'), short: 'your veil-addon.json',
    text: t('Every question passes here. Veil compares it with the permissions that the owner has read and confirmed, on the computer and not in the browser. What is missing is refused.'),
    can: [t('Let through what is written in the description'), t('Limit sizes, times and the number of questions'), t('Switch off an addon that crashes again and again')],
    cannot: [t('Be opened by the addon itself'), t('Give an update more rights without asking the owner again')],
    calls: [
      { call: '"permissions": { "library": true }', text: t('Fewer permissions mean more trust. Each one is shown with its risk.') },
      { call: '"network": ["api.example.org"]', text: t('Only these servers, also after a redirect.') },
    ], more: 'services-and-permissions' },
  { id: 'core', icon: 'layers', name: t('What Veil lends you'), short: 'database, files, tasks and more',
    text: t('The same abilities that the built-in addons use, each with a wall around your addon. Nothing here can reach the data of another addon.'),
    can: [t('Keep a database and files of its own'), t('Hand files to other addons, and take some from them'), t('Convert videos, sound and pictures with FFmpeg')],
    cannot: [t('Read the files or the database of someone else'), t('Fill the disk: 1 GB always stays free'), t('Give FFmpeg options that Veil does not know')],
    calls: [
      { call: 'store.get(key), store.set(key, value)', text: t('Small values.'), side: 'both' },
      { call: 'db.all(sql, values), db.run(sql, values)', text: t('A SQLite database of its own. Its tables come from “migrations”.'), side: 'both' },
      { call: 'library.add(name, data), library.list()', text: t('Files that stay, up to 10 GB.'), side: 'both' },
      { call: 'host.chooseFiles({ kinds }), veil.files.read(ref)', text: t('Files that someone hands over.') },
      { call: 'veil.ffmpeg.run({ inputs, options, name })', text: t('Veil starts FFmpeg and checks every option.'), side: 'program' },
      { call: 'cards.keep(keeper, deck, cards)', text: t('Flash cards for an addon that keeps them.'), side: 'both' },
      { call: 'badge(text), widget(id, { value, text })', text: t('A sign next to its name, and short texts on the homepage.'), side: 'both' },
      { call: 'notify(note), remind({ ...note, at })', text: t('Notifications, now or later.'), side: 'both' },
      { call: 'dates.set(feed, items), search.set(items)', text: t('What calendars and the search show. Nothing of your addon runs for it.'), side: 'both' },
      { call: 'measures.add(measure, amount)', text: t('Numbers of each day for the statistics.'), side: 'both' },
      { call: 'sharing.put(item), host.sharing.choose(id)', text: t('Lets people here show each other something. They choose who sees it.'), side: 'both' },
      { call: 'host.models.choose(), models.ask({ model, turns })', text: t('A language model that the person chose, with the answer as it grows.'), side: 'both' },
      { call: 'host.tools.use(name, given)', text: t('Another tool of Veil. The person allows each use.'), side: 'page' },
      { call: 'tools: { async look(given, veil) {} }', text: t('What a language model can use in a chat.'), side: 'program' },
      { call: 'folders.list(id), folders.read(file)', text: t('Folders that the person chose in the settings, only to read.'), side: 'both' },
      { call: 'calendar.read(source, feed), statistics.read(source, measure)', text: t('Dates and numbers of the other tools.'), side: 'both' },
      { call: 'veil.speech.write(file, { model }), veil.texts.read(file, languages)', text: t('Writes down speech, and reads the text in pictures.'), side: 'program' },
      { call: 'veil.wakeAt(time)', text: t('Runs the task “wake” once at a certain time.'), side: 'program' },
      { call: 'host.onGamepad(name, action)', text: t('What a button of a gamepad does on your page.'), side: 'page' },
    ], more: 'services-and-permissions' },
  { id: 'outside', icon: 'globe', name: t('The world outside'), short: 'internet and cloud services',
    text: t('Veil itself makes every request. It only talks to public addresses, checks each redirect again, and stops at a limit. Your addon never opens a connection.'),
    can: [t('Ask the servers on its list'), t('Keep files in one folder at a service that the owner chose')],
    cannot: [t('Reach devices in the home network or this computer'), t('Learn the address, the name or the password of the service'), t('Leave its folder veil-addon-<id> there')],
    calls: [
      { call: 'fetch(url, { method, headers, body })', text: t('One request through Veil. No cookies.'), side: 'both' },
      { call: 'library.fetch(url, name)', text: t('Loads a large file straight to the disk, in a task.'), side: 'program' },
      { call: 'service.list(), service.read(name)', text: t('The files in your folder at the service.'), side: 'both' },
      { call: 'veil.service.send({ id }, name)', text: t('Sends one of your files there.'), side: 'program' },
    ], more: 'a-folder-in-the-cloud' },
];

/** What is connected with what. @type {[string, string][]} */
export const WAYS = [['page', 'bridge'], ['program', 'bridge'], ['bridge', 'gate'], ['gate', 'core'], ['gate', 'outside']];
