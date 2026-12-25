/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How the computer and Veil are doing. Only the owner gets here, and it only measures while somebody looks.

import { sizeText } from '../components/job-card.js';
import { api } from '../kit/api.js';
import { liveLine, tableOf } from '../kit/chart.js';
import { toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { attempt, section } from './settings-parts.js';
import { facts } from './statistics.js';

/** @typedef {{ at: number, processor: [number, number] | null, veil: number, cores: number, memory: { veil: number | null, free: number | null }, disk: { free: number, total: number, floor: number },
 *   jobs: { running: number, waiting: number }, room: { busy: boolean, why: string, holds: boolean }, uptime: number }} Now */
/** @typedef {{ id: string, name: string, icon: string, state: 'cold' | 'warm' | 'resting', pinned: boolean, wakes: number, rests_in: number | null }} Tool */
/** @typedef {{ id: string, name: string, state: 'cold' | 'warm' | 'resting', rests_in: number | null }} Person */
/** @typedef {{ addons: Tool[], people: Person[], freed: { before: number, after: number } | null, devices: { id: string, name: string, count: number }[] }} Computer */

const PAUSE = 2000;
const POINTS = 45;
const EVERY = 5; // So many measurements until the table is asked again.
/** @type {Record<Tool['state'], [string, string]>} */
const STATES = { cold: ['Cold', 'circle'], warm: ['Warm', 'zap'], resting: ['Hibernated', 'moon'] };
/** @type {Record<string, string>} */
const REASONS = { processor: 'other programs use most of the processor', graphics: 'the graphics card is busy', memory: 'little memory is free', screen: 'something fills the whole screen', program: 'a program that you chose is running' };

/** @param {number} seconds */
function timeText(seconds) {
  if (seconds < 90) return 'about a minute';
  const minutes = Math.round(seconds / 60);
  if (minutes < 90) return `${minutes} minutes`;
  const hours = Math.round(minutes / 60);
  return hours < 48 ? `${hours} hours` : `${Math.round(hours / 24)} days`;
}
/** @param {number} value */
const percent = value => `${value.toLocaleString(undefined, { maximumFractionDigits: value < 10 ? 1 : 0 })} %`;

export function healthPage() {
  const lines = {
    computer: liveLine({ label: 'Processor of this computer', most: 100, points: POINTS }), veil: liveLine({ label: 'Processor used by Veil', points: POINTS }),
    memory: liveLine({ label: 'Memory of Veil', points: POINTS }), disk: liveLine({ label: 'Free on the disk', points: POINTS }),
  };
  const state = h('div', { class: 'stack fill', role: 'status' });
  const numbers = h('div', { class: 'fill' });
  const table = h('div', { class: 'fill' });
  const problem = h('p', { class: 'problem', role: 'alert', hidden: true });
  const tools = h('ul', { class: 'list' });
  const people = h('div', { class: 'stack fill' });
  const programs = h('div', { class: 'stack fill' }, h('p', { class: 'soft' }, 'One moment…'));
  /** @type {Now | null} */
  let before = null;
  /** @type {Computer | null} */
  let computer = null;
  let over = false;
  let count = 0;
  let said = '';
  /** @type {number | undefined} */
  let timer;
  let measuring = false;

  /** @param {Now} now */
  const draw = now => {
    const clock = new Date().toLocaleTimeString();
    const mark = (/** @type {number | null} */ value, /** @type {(value: number) => string} */ write) => ({ name: clock, value, text: value === null ? '' : write(value) });
    if (before && now.at > before.at) {
      const all = before.processor && now.processor ? now.processor[1] - before.processor[1] : 0;
      lines.computer.push(mark(before.processor && now.processor && all > 0 ? (100 * (now.processor[0] - before.processor[0])) / all : null, percent), 'with all programs together');
      lines.veil.push(mark(Math.max(0, (100 * (now.veil - before.veil)) / (now.at - before.at) / now.cores), percent), 'of the whole computer, with this page open');
    }
    before = now;
    const freed = computer?.freed;
    lines.memory.push(mark(now.memory.veil, sizeText), freed ? `At the last rest: ${sizeText(freed.before)}, then ${sizeText(freed.after)}` : now.memory.free === null ? '' : `${sizeText(now.memory.free)} are free on this computer`);
    lines.disk.push(mark(now.disk.free, sizeText), `of ${sizeText(now.disk.total)}. Veil always leaves ${sizeText(now.disk.floor)} free`);
    const text = now.room.busy ? `Host busy — throttling, because ${REASONS[now.room.why] || 'other programs need the computer'}` : 'Normal';
    if (text !== said) {
      said = text;
      fill(state, h('p', { class: 'row' }, icon(now.room.busy ? 'gauge' : 'circle-check'), h('strong', {}, text)), h('p', { class: 'soft small' }, now.room.busy ? 'Veil steps back. Work that nobody waits for starts later, and everything else runs one after the other.' : 'This computer has time, so Veil works as usual.'));
    }
    fill(numbers, facts([['Veil has been running for', timeText(now.uptime)], ['Running tasks', now.jobs.running.toLocaleString()], ['Waiting tasks', now.jobs.waiting.toLocaleString()]]));
  };
  const measure = async () => {
    if (over || measuring || document.hidden) return;
    measuring = true;
    clearTimeout(timer);
    try {
      const now = await api('/api/computer/now');
      if (over) return;
      if (count % EVERY === 0) { const next = await api('/api/computer'); if (over) return; drawTable(next); }
      count += 1;
      draw(now);
      problem.hidden = true;
    } catch (error) { if (!over) { problem.hidden = false; fill(problem, explain(error)); } } finally { measuring = false; }
    if (!over) timer = window.setTimeout(() => { void measure(); }, PAUSE);
  };

  /** @param {string} path @param {Record<string, unknown>} data @param {string} [done] */
  const change = (path, data, done) => attempt(async () => { drawTable(await api(`/api/computer/${path}`, data)); if (done) toast(done); });
  /** @param {Tool | Person} item */
  const stateText = item => { const [name, sign] = STATES[item.state]; return [h('span', { class: 'rest-state' }, icon(sign), 'pinned' in item && item.pinned ? `${name}, pinned` : name), item.state === 'warm' && item.rests_in !== null && h('span', { class: 'soft small' }, `hibernates in ${timeText(item.rests_in)} without use`)]; };
  /** @param {Computer} next */
  function drawTable(next) {
    computer = next;
    const active = document.activeElement instanceof HTMLElement && (tools.contains(document.activeElement) || people.contains(document.activeElement)) ? document.activeElement.getAttribute('aria-label') : '';
    fill(tools, next.addons.map(tool => h('li', { class: 'rest-row' }, icon(tool.icon), h('span', { class: 'grow stack stack-tight' }, h('strong', {}, tool.name), h('span', { class: 'row' }, stateText(tool))),
      h('span', { class: 'rest-buttons' }, button({ label: 'Hibernate now', about: tool.name, disabled: tool.state !== 'warm', onClick: () => { void change('rest', { addon: tool.id }); } }),
      button({ label: 'Pin warm', about: tool.name, icon: 'pin', pressed: tool.pinned, onClick: () => { void change('pin', { addon: tool.id, pinned: !tool.pinned }); } })))));
    /** @param {string} id */
    const devices = id => { const found = next.devices.find(item => item.id === id)?.count || 0; return `${found} ${found === 1 ? 'device is' : 'devices are'} logged in`; };
    const owner = next.devices.find(item => !next.people.some(person => person.id === item.id));
    fill(people, h('ul', { class: 'list' }, owner && h('li', { class: 'rest-row' }, icon('user'), h('span', { class: 'grow stack stack-tight' }, h('strong', {}, owner.name), h('span', { class: 'soft small' }, devices(owner.id))), h('span', { class: 'rest-state' }, 'Always open')),
      next.people.map(person => h('li', { class: 'rest-row' }, icon('user'), h('span', { class: 'grow stack stack-tight' }, h('strong', {}, person.name), h('span', { class: 'row' }, stateText(person)), h('span', { class: 'soft small' }, devices(person.id))),
        button({ label: 'Hibernate now', about: person.name, disabled: person.state !== 'warm', onClick: () => { void change('rest', { profile: person.id }); } })))));
    if (active) {
      const same = /** @type {HTMLButtonElement | undefined} */ ([.../** @type {NodeListOf<HTMLButtonElement>} */ (element.querySelectorAll('.rest-row button'))].find(item => item.getAttribute('aria-label') === active));
      (same?.disabled ? /** @type {HTMLElement | null} */ (same.parentElement?.querySelector('button:not(:disabled)')) : same)?.focus({ preventScroll: true });
    }
  }
  const showTable = () => fill(table, h('div', { class: 'stack fill' }, Object.values(lines).map(line => h('div', {}, h('h3', {}, line.label), tableOf('Time', line.label, line.marks())))));
  const all = button({ label: 'Hibernate unused now', icon: 'moon', onClick: () => { void change('rest', {}, 'Everything that nobody uses is hibernated now.'); } });
  const element = h('div', { class: 'settings-part' }, problem,
    section('Right now', 'heart-pulse', state, h('div', { class: 'live-lines' }, Object.values(lines).map(line => line.element)), numbers,
      h('div', {}, button({ label: 'Show the measurements as tables', icon: 'table', onClick: showTable })), table,
      h('p', { class: 'soft small' }, 'Veil only measures while this page is open, and keeps nothing.')),
    section('Tools', 'blocks', h('p', { class: 'soft' }, 'A tool is cold until you use it. When you have not needed it for a while, it hibernates: it closes and keeps nothing open. A pinned tool stays warm once it is.'), h('div', {}, all), tools),
    section('People and devices', 'users', h('p', { class: 'soft' }, 'The space of a person who is not there is closed, with all of its data. It opens again when that person comes back.'), people),
    section('Helper programs', 'wrench', programs));

  void attempt(async () => {
    const found = (await api('/api/programs')).programs.filter((/** @type {any} */ program) => program.state !== 'missing' && !program.part_of);
    fill(programs, found.length ? h('ul', { class: 'list' }, found.map((/** @type {any} */ program) => h('li', {}, h('span', { class: 'grow' }, program.name), h('span', { class: 'soft' }, program.state === 'own' ? `Version ${program.version}` : 'From this computer')))) : h('p', { class: 'soft' }, 'No helper programs are set up.'));
  });
  const seen = () => { if (!document.hidden) { before = null; void measure(); } else clearTimeout(timer); };
  document.addEventListener('visibilitychange', seen);
  void measure();
  return { element, stop: () => { over = true; clearTimeout(timer); document.removeEventListener('visibilitychange', seen); } };
}
