/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Sets up free programs such as FFmpeg with one click: as a card in an addon and in the settings.

import { api } from '../kit/api.js';
import { ask, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { jobs } from '../kit/events.js';
import { jobCard, jobProblem, sizeText } from './job-card.js';

/**
 * @typedef {{ id: string, name: string, purpose: string, licence: string, homepage: string, state: 'own' | 'system' | 'missing',
 *   version: string, newest: string, size: number, offered: boolean, outdated: boolean, can_look: boolean, previous: string, job: string, needed_by: string[] }} Program
 */

/** @returns {Promise<Program[]>} */
async function loadPrograms() { return (await api('/api/programs')).programs; }

/** @param {Program} program */
function facts(program) {
  return h('span', {}, `${program.licence} · `, h('a', { href: program.homepage, target: '_blank', rel: 'noopener noreferrer' }, `About ${program.name}`));
}

/**
 * Follow the set-up in ``area`` and call ``done`` if it worked.
 * @param {HTMLElement} area
 * @param {string[]} ids
 * @param {() => void} done
 * @param {string} [running] a set-up that began earlier
 */
async function setUp(area, ids, done, running) {
  const again = () => { void setUp(area, ids, done); };
  try {
    const job = running ? jobs.get(running) || (await api(`/api/jobs/${running}`)).job : (await api('/api/programs/install', { programs: ids })).job;
    const card = jobCard(job, now => {
      if (now.state !== 'succeeded') return jobProblem(now, { label: 'Try again', run: again });
      queueMicrotask(done);
      return [h('p', { class: 'row' }, icon('circle-check'), 'Ready.')];
    });
    fill(area, card.element);
    card.element.querySelector('button')?.focus();
  } catch (error) { toast(explain(error), { problem: true }); }
}

/**
 * A card that offers to fetch what is missing. Returns null if everything is there.
 * @param {{ programs: string[], reason: string, ready: () => void }} options ``programs`` are the ids that an addon needs
 */
export async function setupCard({ programs, reason, ready }) {
  const missing = (await loadPrograms()).filter(program => programs.includes(program.id) && program.state === 'missing');
  if (!missing.length) return null;
  const area = h('div', { class: 'stack fill' });
  const unavailable = missing.filter(program => !program.offered);
  const size = missing.reduce((sum, program) => sum + program.size, 0);
  const names = missing.map(program => program.name).join(', ').replace(/, ([^,]+)$/, ' and $1');
  const ids = missing.map(program => program.id);
  const running = missing.find(program => program.job)?.job;
  fill(area, h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('wrench'), 'One step to set up'), h('p', {}, reason),
    unavailable.length ? h('p', {}, `There is no ready-made copy of ${names} for this kind of computer. Install it with the software manager of your system. Veil finds it then.`)
      : h('p', { class: 'soft' }, `Veil can download ${names} now (${sizeText(size)}) and keep it in its own folder. Nothing else on your computer changes, and you can remove it in the settings.`),
    h('div', {}, unavailable.length ? button({ label: 'Look again', kind: 'primary', onClick: ready }) : button({ label: 'Set up', icon: 'cloud-download', kind: 'primary', first: true, onClick: () => { void setUp(area, ids, ready); } })),
    h('details', {}, h('summary', {}, 'What is this?'), h('ul', { class: 'list' }, missing.map(program => h('li', {}, h('div', { class: 'grow' }, h('p', {}, h('strong', {}, `${program.name} ${program.newest}`)), h('p', {}, program.purpose), h('p', { class: 'soft small' }, facts(program)))))))));
  if (running) void setUp(area, ids, ready, running);
  return area;
}

const STATES = { own: 'Set up by Veil', system: 'Already on this computer', missing: 'Not set up' };

/** The list in the settings. */
export function programsSection() {
  const list = h('ul', { class: 'list' });
  const progress = h('div', { class: 'stack fill' });
  const load = async () => {
    const programs = await loadPrograms();
    fill(list, programs.map(row));
    const running = programs.find(program => program.job);
    if (running && !progress.childElementCount) void setUp(progress, [running.id], done, running.job);
  };
  const done = () => { fill(progress); void load().catch(error => toast(explain(error), { problem: true })); };
  /** @param {Program} program */
  const remove = async program => {
    if (!await ask({ title: `Remove ${program.name}?`, text: 'Tools that need it ask you to set it up again. Your files are not touched.', confirm: 'Remove' })) return;
    try { await api('/api/programs/remove', { program: program.id }); await load(); } catch (error) { toast(explain(error), { problem: true }); }
  };
  /** @param {Program} program @param {string} action @param {(now: Program) => string} say */
  const change = async (program, action, say) => {
    try {
      const { programs } = await api(`/api/programs/${action}`, { program: program.id });
      fill(list, programs.map(row));
      toast(say(programs.find((/** @type {Program} */ now) => now.id === program.id)));
    } catch (error) { toast(explain(error), { problem: true }); }
  };
  /** Newer versions, for programs that change often. @param {Program} program */
  const versions = program => program.state === 'own' && (program.can_look || program.previous) && h('div', { class: 'row' },
    program.can_look && !program.outdated && button({ label: 'Look for a newer version', kind: 'quiet', onClick: () => {
      void change(program, 'look', now => (now.outdated ? `Version ${now.newest} is ready.` : `${now.name} is up to date.`));
    } }),
    program.previous && button({ label: `Go back to ${program.previous}`, kind: 'quiet', onClick: () => { void change(program, 'previous', now => `${now.name} ${now.version} is in use again.`); } }));
  /** @param {Program} program */
  const row = program => h('li', {}, h('div', { class: 'row row-apart' },
    h('div', { class: 'grow' }, h('p', {}, h('strong', {}, program.name), program.version && ` ${program.version}`), h('p', { class: 'soft small' }, program.purpose, ' ', facts(program)),
      h('p', { class: 'small' }, STATES[program.state], program.outdated && ` · Version ${program.newest} is ready`, program.needed_by.length > 0 && ` · Used by ${program.needed_by.join(', ')}`)),
    program.offered && (program.state === 'missing' || program.outdated) && button({ label: program.outdated ? 'Update' : 'Set up', icon: 'cloud-download', onClick: () => { void setUp(progress, [program.id], done); } }),
    program.state === 'own' && button({ label: `Remove ${program.name}`, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => { void remove(program); } })), versions(program));
  return { element: h('div', { class: 'stack fill' }, h('p', { class: 'soft' }, 'Free programs that some tools use. Veil checks each download before it uses it.'), progress, list), load };
}
