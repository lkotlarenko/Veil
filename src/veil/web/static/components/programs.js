/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Sets up free programs such as FFmpeg, and their parts such as languages, with one click: as a card in an addon and
// in the settings.

import { api } from '../kit/api.js';
import { ask, openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { jobs } from '../kit/events.js';
import { sentences, t } from '../kit/i18n.js';
import { jobCard, jobProblem, sizeText } from './job-card.js';
import { manyField } from './many-field.js';

/**
 * @typedef {{ id: string, name: string, purpose: string, licence: string, homepage: string, state: 'own' | 'system' | 'missing',
 *   version: string, newest: string, size: number, offered: boolean, unavailable: string, from: string[], from_system: boolean, outdated: boolean, can_look: boolean,
 *   previous: string, job: string, needed_by: string[], part_of: string, parts_name: string, one_part: boolean, suits: string[], task: string }} Program
 * ``part_of`` is the id of the program that a part belongs to. ``unavailable`` says why Veil cannot fetch something here.
 */

/** @returns {Promise<Program[]>} */
async function loadPrograms() { return (await api('/api/programs')).programs; }

/** @param {Program} program */
function facts(program) {
  return h('span', {}, `${program.licence} · `, h('a', { href: program.homepage, target: '_blank', rel: 'noopener noreferrer' }, t`Website of ${program.name}`));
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
      if (now.state !== 'succeeded') return jobProblem(now, { label: t('Try again'), run: again });
      queueMicrotask(done);
      return [h('p', { class: 'row' }, icon('circle-check'), t('Ready.'))];
    });
    fill(area, card.element);
    card.element.querySelector('button')?.focus();
  } catch (error) { toast(explain(error), { problem: true }); }
}

/**
 * Look for a newer version of a program, fetch it if there is one, and go on with ``done``. Only the owner may do that.
 * @param {HTMLElement} area for the progress @param {string} id @param {() => void} done
 */
export async function renewProgram(area, id, done) {
  const { programs } = await api('/api/programs/look', { program: id });
  const program = /** @type {Program[]} */ (programs).find(one => one.id === id);
  if (program?.outdated && program.offered) { await setUp(area, [id], done); return; }
  toast(t`${program?.name || id} is up to date. Veil tries once more.`);
  done();
}

/** Names in a sentence. @param {string[]} names */
const listed = names => names.join(', ').replace(/, ([^,]+)$/, ' and $1');

/** The parts that fit the languages of this browser, or the first one. @param {Program[]} parts */
function suggested(parts) {
  const wishes = navigator.languages.map(name => name.toLowerCase());
  const found = parts.filter(({ suits }) => suits.some(suit => wishes.some(wish => wish === suit || wish.startsWith(`${suit}-`))));
  return found.length ? found : parts.slice(0, 1);
}

/**
 * Say what would be fetched from where, and let people choose the parts.
 * @param {{ missing: Program[], whole?: Program, parts: Program[], go: (ids: string[]) => void }} options ``parts`` belong to ``whole``
 * @returns {import('../kit/dom.js').Child[]}
 */
function offer({ missing, whole, parts, go }) {
  let chosen = suggested(parts).slice(0, whole?.one_part ? 1 : undefined);
  const text = h('p', { class: 'soft', role: 'status' });
  const start = button({ label: t('Set up'), icon: 'cloud-download', kind: 'primary', first: !parts.length, onClick: () => go([...missing, ...chosen].map(({ id }) => id)) });
  const draw = () => {
    const all = [...missing, ...chosen];
    start.disabled = parts.length > 0 && !chosen.length;
    fill(text, start.disabled ? t('Choose at least one.') : t`Veil can download ${listed(all.map(({ name }) => name))} now (${sizeText(all.reduce((sum, { size }) => sum + size, 0))}) from ${listed([...new Set(all.flatMap(({ from }) => from))])} and keep it in its own folder. Nothing else on your computer changes, and you can remove it in the settings.`);
  };
  draw();
  const order = [...chosen, ...parts.filter(part => !chosen.includes(part))];
  return [whole && parts.length > 0 && manyField({ label: whole.parts_name, one: whole.one_part, first: true, options: order.map(({ id, name, size }) => ({ value: id, label: name, note: sizeText(size) })), chosen: chosen.map(({ id }) => id),
    onChange: ids => { chosen = parts.filter(({ id }) => ids.includes(id)); draw(); } }), text, h('div', {}, start)];
}

/**
 * A card that offers to fetch what is missing. Returns null if everything is there. A program with parts, such as
 * languages, needs at least one of them. ``task`` names what its parts have to be good for, if it is not the usual one.
 * @param {{ programs: string[], reason: string, ready: () => void, task?: string }} options ``programs`` are the ids that an addon needs
 */
export async function setupCard({ programs, reason, ready, task = '' }) {
  const all = await loadPrograms();
  const missing = all.filter(program => programs.includes(program.id) && program.state === 'missing');
  const whole = all.find(program => programs.includes(program.id) && program.parts_name && !all.some(part => part.part_of === program.id && part.task === task && part.state !== 'missing'));
  const parts = all.filter(part => whole && part.part_of === whole.id && part.task === task);
  if (!missing.length && !parts.length) return null;
  const area = h('div', { class: 'stack fill' });
  const unavailable = [...missing, ...parts].filter(program => !program.offered);
  const start = (/** @type {string[]} */ ids) => { void setUp(area, ids, ready); };
  fill(area, h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('wrench'), unavailable.length ? t('Setup needed') : t('One step to set up')), h('p', {}, reason),
    ...(unavailable.length ? [[...new Set(unavailable.map(program => program.unavailable))].map(why => h('p', {}, why)), unavailable.some(program => program.from_system) && h('div', {}, button({ label: t('Look again'), kind: 'primary', onClick: ready }))]
      : offer({ missing, whole, parts, go: start })),
    missing.length > 0 && h('details', {}, h('summary', {}, t('What is this?')), h('ul', { class: 'list' }, missing.map(program => h('li', {}, h('div', { class: 'grow' }, h('p', {}, h('strong', {}, `${program.name} ${program.newest}`)), h('p', {}, program.purpose), h('p', { class: 'soft small' }, facts(program)))))))));
  const running = [...missing, ...parts].find(program => program.job);
  if (running) void setUp(area, [running.id], ready, running.job);
  return area;
}

const STATES = { own: t('Set up by Veil'), system: t('Already on this computer'), missing: t('Not set up') };

/** The list in the settings. */
export function programsSection() {
  const list = h('ul', { class: 'list' });
  const progress = h('div', { class: 'stack fill' });
  /** The programs whose parts are shown. @type {Set<string>} */
  const open = new Set();
  /** @param {Program[]} programs */
  const draw = programs => {
    const focused = document.activeElement instanceof HTMLElement && list.contains(document.activeElement) ? document.activeElement.closest('li')?.dataset.program : undefined;
    fill(list, programs.filter(program => !program.part_of).map(program => row(program, programs.filter(part => part.part_of === program.id))));
    if (focused) /** @type {HTMLElement | null} */ (list.querySelector(`[data-program="${focused}"] button, [data-program="${focused}"] summary`))?.focus();
  };
  const load = async () => {
    const programs = await loadPrograms();
    draw(programs);
    const running = programs.find(program => program.job);
    if (running && !progress.childElementCount) void setUp(progress, [running.id], done, running.job);
  };
  const done = () => { fill(progress); void load().catch(error => toast(explain(error), { problem: true })); };
  /** @param {Program} program */
  const remove = async program => {
    const text = program.part_of ? t('You can set it up again at any time. Your files are not touched.') : sentences(t('Tools that need it ask you to set it up again. Your files are not touched.'), program.parts_name && t`${program.parts_name} are removed, too.`);
    if (!await ask({ title: t`Remove ${program.name}?`, text, confirm: t('Remove') })) return;
    try { await api('/api/programs/remove', { program: program.id }); await load(); } catch (error) { toast(explain(error), { problem: true }); }
  };
  /** @param {Program} program @param {string} action @param {(now: Program) => string} say */
  const change = async (program, action, say) => {
    try {
      const { programs } = await api(`/api/programs/${action}`, { program: program.id });
      draw(programs);
      toast(say(programs.find((/** @type {Program} */ now) => now.id === program.id)));
    } catch (error) { toast(explain(error), { problem: true }); }
  };
  /** Something with parts, or a part, is first explained and then fetched. @param {Program} program @param {Program[]} parts */
  const fetchParts = (program, parts) => {
    const none = parts.every(part => part.state === 'missing');
    const dialog = openDialog({ title: t`Set up ${program.name}`, content: [h('p', {}, program.purpose), ...offer({ missing: [program], whole: program, parts: none ? parts.filter(part => !part.task) : [], go: ids => { dialog.close(); void setUp(progress, ids, done); } })] });
    dialog.body.classList.add('fill');
  };
  /** Newer versions, for programs that change often. @param {Program} program */
  const versions = program => program.state === 'own' && (program.can_look || program.previous) && h('div', { class: 'row' },
    program.can_look && !program.outdated && button({ label: t('Check for a newer version'), kind: 'quiet', onClick: () => {
      void change(program, 'look', now => (now.outdated ? t`Version ${now.newest} is ready.` : t`${now.name} is up to date.`));
    } }),
    program.previous && button({ label: t`Go back to ${program.previous}`, kind: 'quiet', onClick: () => { void change(program, 'previous', now => t`${now.name} ${now.version} is in use again.`); } }));
  /** @param {Program} program @param {Program[]} parts */
  const actions = (program, parts) => [
    program.offered && (program.state === 'missing' || program.outdated) && button({ label: program.outdated ? t('Update') : t('Set up'), about: program.part_of ? program.name : undefined, icon: 'cloud-download', onClick: () => {
      if (program.state === 'missing' && (program.part_of || parts.length)) fetchParts(program, parts); else void setUp(progress, [program.id], done);
    } }),
    program.state === 'own' && button({ label: t`Remove ${program.name}`, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => { void remove(program); } })];
  /** @param {Program} part */
  const partRow = part => h('li', { data: { program: part.id } }, h('div', { class: 'row row-apart' },
    h('p', { class: 'grow roomy' }, part.name, h('span', { class: 'soft small' }, ` · ${sizeText(part.size)}${part.state === 'missing' ? '' : ` · ${STATES[part.state]}`}${part.outdated ? ` · ${t('A newer version is ready')}` : ''}`)), actions(part, [])));
  /** @param {Program} program @param {Program[]} parts */
  const row = (program, parts) => {
    const there = parts.filter(part => part.state !== 'missing');
    const more = parts.length > 0 && program.state !== 'missing' && h('details', { open: open.has(program.id), on: { toggle: () => { if (/** @type {HTMLDetailsElement} */ (more).open) open.add(program.id); else open.delete(program.id); } } },
      h('summary', {}, `${program.parts_name} (${there.length ? listed(there.map(part => part.name)) : t('none yet')})`), h('ul', { class: 'list' }, [...there, ...parts.filter(part => !there.includes(part))].map(partRow)));
    return h('li', { data: { program: program.id } }, h('div', { class: 'grow stack stack-tight fill' }, h('div', { class: 'row row-apart' },
      h('div', { class: 'grow roomy' }, h('p', {}, h('strong', {}, program.name), program.version && ` ${program.version}`), h('p', { class: 'soft small' }, program.purpose, ' ', facts(program)),
        h('p', { class: 'small' }, STATES[program.state], program.outdated && ` · ${t`Version ${program.newest} is ready`}`, program.needed_by.length > 0 && ` · ${t`Used by ${program.needed_by.join(', ')}`}`),
        program.state === 'missing' && !program.offered && h('p', { class: 'small' }, program.unavailable)), actions(program, parts)), versions(program), more));
  };
  return { element: h('div', { class: 'stack fill' }, h('p', { class: 'soft' }, t('Free programs that some tools use. Veil checks each download before it uses it.')), progress, list), load };
}
