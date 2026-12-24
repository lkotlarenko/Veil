/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Everything the map of the studio says. The names of functions are those of docs/ADDON_SDK.md.

/**
 * ``calls`` are a function and what it does. ``side`` says who can call it: the page, the program, or both.
 * @typedef {{ call: string, text: string, side?: 'page' | 'program' | 'both' }} Call
 * @typedef {{ id: string, icon: string, name: string, short: string, text: string, can: string[], cannot: string[], calls: Call[], more: string }} Place
 */

/** @type {Place[]} */
export const PLACES = [
  { id: 'page', icon: 'panel-left', name: 'Your page', short: 'ui/index.js, in a frame',
    text: 'The part that people see. The browser shows it in a frame with an origin of its own, as if it came from another website. It exists only while somebody looks at it.',
    can: ['Draw anything inside its frame', 'Use the buttons, fields and dialogs of Veil', 'Load the files in its own folder'],
    cannot: ['See the rest of Veil, its cookies or its data', 'Send a request to any website on its own', 'Run code that is not in the package'],
    calls: [
      { call: 'export default host => ({ show, receive })', text: 'Builds the page once. Veil calls show whenever its address changes.' },
      { call: 'host.root', text: 'The element that belongs to you.' },
      { call: 'host.addon', text: 'Its name, version and current settings.' },
    ], more: 'the-page' },
  { id: 'program', icon: 'cpu', name: 'Your program', short: 'backend.js, optional',
    text: 'For secrets, heavy work and files. Veil starts it for one question and ends it after the answer. It runs in Deno without a single permission, in a process of its own with limited time and memory.',
    can: ['Answer questions of the page', 'Work on a task for up to six hours, and show how far it is', 'Read secret settings, such as an API key'],
    cannot: ['Open files or folders', 'Reach the internet or start other programs on its own', 'Keep running when nobody asked for something'],
    calls: [
      { call: 'routes: { async look(data, veil) {} }', text: 'Short questions, asked with host.run.' },
      { call: 'tasks: { async report(data, veil) {} }', text: 'Long work, started with host.startTask. People can stop it at any time.' },
    ], more: 'the-program' },
  { id: 'bridge', icon: 'arrow-left-right', name: 'The bridge', short: 'host and veil',
    text: 'The only way out of both. It carries messages, never objects of Veil. The page gets it as “host”, the program as “veil”, and both work the same way.',
    can: ['Ask Veil for what the addon was allowed', 'Hear news at once, on all open devices', 'Follow the theme, the text size and the gamepad of the user'],
    cannot: ['Pass on passwords, keys or addresses of services', 'Reach a function that is not on the list'],
    calls: [
      { call: 'host.run(name, data)', text: 'Asks your program.', side: 'page' },
      { call: 'host.startTask(name, { files })', text: 'Starts long work, with progress and a button to stop.', side: 'page' },
      { call: 'host.live(load, draw)', text: 'Draws something again whenever the program says that it changed.', side: 'page' },
      { call: 'veil.tellPages(data)', text: 'Lets every open page know, on all devices.', side: 'program' },
      { call: 'host.has(name)', text: 'Whether this version of Veil offers something.', side: 'both' },
    ], more: 'what-host-offers' },
  { id: 'gate', icon: 'shield-check', name: 'The gate', short: 'your veil-addon.json',
    text: 'Every question passes here. Veil compares it with the permissions that the owner has read and confirmed, on the computer and not in the browser. What is missing is refused.',
    can: ['Let through what is written in the description', 'Limit sizes, times and the number of questions', 'Switch off an addon that crashes again and again'],
    cannot: ['Be opened by the addon itself', 'Give an update more rights without asking the owner again'],
    calls: [
      { call: '"permissions": { "library": true }', text: 'Fewer permissions mean more trust. Each one is shown with its risk.' },
      { call: '"network": ["api.example.org"]', text: 'Only these servers, also after a redirect.' },
    ], more: 'services-and-permissions' },
  { id: 'core', icon: 'layers', name: 'What Veil lends you', short: 'database, files, tasks and more',
    text: 'The same abilities that the built-in addons use, each with a wall around your addon. Nothing here can reach the data of another addon.',
    can: ['Keep a database and files of its own', 'Hand files to other addons, and take some from them', 'Convert videos, sound and pictures with FFmpeg'],
    cannot: ['Read the files or the database of somebody else', 'Fill the disk: 1 GB always stays free', 'Give FFmpeg options that Veil does not know'],
    calls: [
      { call: 'store.get(key), store.set(key, value)', text: 'Small values.', side: 'both' },
      { call: 'db.all(sql, values), db.run(sql, values)', text: 'A SQLite database of its own. Its tables come from “migrations”.', side: 'both' },
      { call: 'library.add(name, data), library.list()', text: 'Files that stay, up to 10 GB.', side: 'both' },
      { call: 'host.chooseFiles({ kinds }), veil.files.read(ref)', text: 'Files that somebody hands over.' },
      { call: 'veil.ffmpeg.run({ inputs, options, name })', text: 'Veil starts FFmpeg and checks every option.', side: 'program' },
      { call: 'cards.keep(keeper, deck, cards)', text: 'Flash cards for an addon that keeps them.', side: 'both' },
      { call: 'badge(text), widget(id, { value, text })', text: 'A sign next to its name, and short texts on the homepage.', side: 'both' },
      { call: 'host.onGamepad(name, action)', text: 'What a button of a gamepad does on your page.', side: 'page' },
    ], more: 'services-and-permissions' },
  { id: 'outside', icon: 'globe', name: 'The world outside', short: 'internet and cloud services',
    text: 'Veil itself makes every request. It only talks to public addresses, checks each redirect again, and stops at a limit. Your addon never opens a connection.',
    can: ['Ask the servers on its list', 'Keep files in one folder at a service that the owner chose'],
    cannot: ['Reach devices in the home network or this computer', 'Learn the address, the name or the password of the service', 'Leave its folder veil-addon-<id> there'],
    calls: [
      { call: 'fetch(url, { method, headers, body })', text: 'One request through Veil. No cookies.', side: 'both' },
      { call: 'library.fetch(url, name)', text: 'Loads a large file straight to the disk, in a task.', side: 'program' },
      { call: 'service.list(), service.read(name)', text: 'The files in your folder at the service.', side: 'both' },
      { call: 'veil.service.send({ id }, name)', text: 'Sends one of your files there.', side: 'program' },
    ], more: 'a-folder-in-the-cloud' },
];

/** What is connected with what. @type {[string, string][]} */
export const WAYS = [['page', 'bridge'], ['program', 'bridge'], ['bridge', 'gate'], ['gate', 'core'], ['gate', 'outside']];
