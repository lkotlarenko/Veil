/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What an agent does for an answer: its steps, and the question before it changes something.

import { LOCALE, many, t } from '../../kit/i18n.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').Step} Step @typedef {import('./types.js').Message} Message @typedef {import('./types.js').Schema} Schema */
/** @typedef {{ id: number, yes: boolean, given?: Record<string, unknown>, site?: boolean }} Decision */

const SIGNS = { asked: 'shield-check', allowed: 'clock', running: 'clock', succeeded: 'circle-check', failed: 'info', denied: 'ban' };
const LONG = 400; // Characters of one value, before it gets its own place to scroll.

/** What a value of a tool is called. Tools of servers have names of their own. @param {string} name */
function labelOf(name) {
  const known = {
    title: t('Title'), text: t('Text'), name: t('Name'), address: t('Address'), start: t('Start'), end: t('End'), place: t('Place'), note: t('Note'), remind: t('Reminder (minutes before)'), deck: t('Deck'), cards: t('Cards'),
    front: t('Front'), back: t('Back'), id: t('Number'), version: t('Version'), words: t('Words'), first: t('From'), last: t('To'), sum: t('Calculation'), folder: t('Folder'), section: t('Section'), city: t('City'),
  };
  return /** @type {Record<string, string>} */ (known)[name] || name.replace(/[_-]+/g, ' ').trim() || name;
}

/** @param {unknown} value */
const asText = value => (typeof value === 'string' ? value : typeof value === 'boolean' ? (value ? t('Yes') : t('No')) : typeof value === 'number' ? String(value) : JSON.stringify(value, null, 2));

/** What a tool gets, for reading. @param {Host} host @param {Record<string, unknown>} given @returns {HTMLElement} */
function shown({ h }, given) {
  const entries = Object.entries(given);
  /** @param {unknown} value @returns {HTMLElement} */
  const one = value => (Array.isArray(value) && value.length && value.every(item => item && typeof item === 'object' && !Array.isArray(item))
    ? h('ol', { class: 'agent-items' }, value.map(item => h('li', {}, shown(/** @type {Host} */ ({ h }), item))))
    : h('p', { class: `chat-plain ${asText(value).length > LONG ? 'agent-long' : ''}`, ...(asText(value).length > LONG ? { tabIndex: 0 } : {}) }, asText(value)));
  return entries.length ? h('dl', { class: 'agent-given' }, entries.map(([name, value]) => h('div', {}, h('dt', { class: 'soft small' }, labelOf(name)), h('dd', {}, one(value))))) : h('p', { class: 'soft small' }, t('It needs no details.'));
}

/**
 * Fields to change what a tool gets. What has no simple form is shown as it is written.
 * @param {Host} host @param {Schema} schema @param {Record<string, unknown>} given
 * @returns {{ element: HTMLElement, read: () => Record<string, unknown> }}
 */
function editor(host, schema, given) {
  const { h, button, fill } = host;
  /** @type {[string, () => unknown][]} */
  const readers = [];
  const names = [...new Set([...Object.keys(given), ...Object.keys(schema.properties || {})])];
  const fields = names.map(name => {
    const about = (schema.properties || {})[name] || {};
    const value = given[name];
    const kind = Array.isArray(about.type) ? about.type[0] : about.type || typeof value;
    const label = labelOf(name);
    if (kind === 'boolean') {
      const made = host.switchField({ label, checked: value === true });
      readers.push([name, () => (made.input.checked || value !== undefined ? made.input.checked : undefined)]);
      return made.element;
    }
    if (kind === 'array' && about.items?.type === 'object') {
      const inner = about.items;
      const list = h('ol', { class: 'agent-items' });
      /** @type {{ element: HTMLElement, read: () => Record<string, unknown> }[]} */
      let rows = [];
      const draw = () => fill(list, rows.map((row, index) => h('li', {}, row.element, button({ label: t`Remove number ${index + 1}`, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => { rows = rows.filter(other => other !== row); draw(); } }))));
      rows = (Array.isArray(value) ? value : []).map(item => editor(host, inner, item && typeof item === 'object' ? item : {}));
      draw();
      readers.push([name, () => rows.map(row => row.read())]);
      return h('div', { class: 'stack fill' }, h('p', {}, label), list);
    }
    const number = kind === 'integer' || kind === 'number';
    const plain = number || kind === 'string';
    const text = value === undefined ? '' : asText(value);
    const long = kind === 'string' && ((about.maxLength || 0) > 2000 || text.length > 100 || text.includes('\n'));
    const made = host.textField({ label, value: text, maxLength: number ? undefined : Math.min(about.maxLength || 200000, 200000), ...(number ? { type: 'number', step: kind === 'integer' ? 1 : 'any' } : {}), multiline: long || !plain, rows: long || !plain ? Math.min(12, Math.max(3, text.split('\n').length + 1)) : undefined });
    readers.push([name, () => {
      const now = made.input.value;
      if (now === '' && !(schema.required || []).includes(name)) return undefined;
      return number ? Number(now) : plain ? now : JSON.parse(now);
    }]);
    return made.element;
  });
  return { element: h('div', { class: 'stack fill' }, fields), read: () => Object.fromEntries(readers.map(([name, read]) => [name, read()]).filter(([, value]) => value !== undefined)) };
}

/** @param {string} address */
const siteOf = address => { try { return new URL(address).hostname; } catch { return address; } };
/** @param {number} seconds */
const duration = seconds => (seconds < 0.1 ? t('at once') : t`${seconds.toLocaleString(LOCALE, { maximumFractionDigits: 1 })} s`);

/** @param {Step['state']} state */
function stateText(state) {
  switch (state) {
    case 'asked': return t('Waits for you');
    case 'allowed': return t('Comes next');
    case 'running': return t('Works…');
    case 'succeeded': return t('Done');
    case 'denied': return t('Not allowed');
    default: return t('Did not work');
  }
}

/**
 * The steps of one answer.
 * @param {Host} host @param {Message} message
 * @param {(steps: Decision[]) => Promise<unknown>} decide
 */
export function createSteps(host, message, decide) {
  const { h, fill, icon, button } = host;
  const title = h('span', { class: 'grow' });
  const badges = h('span', { class: 'row agent-badges' });
  const list = h('ol', { class: 'agent-steps' });
  const details = h('details', { class: 'agent-work' }, h('summary', {}, icon('bot'), title, badges), list);
  const questions = h('div', { class: 'agent-questions' });
  const element = h('div', { class: 'agent' }, details, questions);
  /** @type {Step[]} */
  let steps = [];

  /** @param {Step} step */
  const nameOf = step => step.about.title || t`Unknown tool “${step.tool}”`;

  /** @param {Step} step @param {boolean} opened */
  const row = (step, opened) => {
    const answer = h('p', { class: 'chat-plain agent-long', tabIndex: 0 }, step.answer);
    const all = step.cut && button({ label: t('Show everything'), kind: 'quiet', onClick: () => { void host.attempt(async () => { answer.textContent = (await host.api(`step?${new URLSearchParams({ id: String(step.id) })}`)).answer; all && all.remove(); }); } });
    return h('li', { class: 'agent-step', data: { state: step.state } },
      step.thought && h('details', { class: 'chat-thought' }, h('summary', {}, t('What the model thought')), h('p', { class: 'chat-plain chat-thought-words soft' }, step.thought)),
      step.text && h('p', { class: 'chat-plain' }, step.text),
      h('details', { open: opened, data: { step: String(step.id) } },
        h('summary', {}, step.state === 'running' ? h('span', { class: 'spinner' }) : icon(SIGNS[step.state] || 'clock'),
          h('span', { class: 'stack stack-none grow' }, h('span', {}, nameOf(step)), h('span', { class: 'soft small' }, [step.about.source, step.title, step.state === 'succeeded' ? duration(step.took) : stateText(step.state)].filter(Boolean).join(' · ')))),
        h('div', { class: 'stack stack-tight fill agent-inside' }, h('h3', {}, t('What it got')), step.readable ? shown(host, step.given) : h('p', { class: 'soft small' }, t('Nobody could read what the model wrote.')),
          step.answer && h('h3', {}, t('What came back')), step.answer && answer, all,
          step.path && step.state === 'succeeded' && h('a', { class: 'button quiet', href: `#/${step.path}` }, icon('arrow-right'), t('Open')))));
  };

  /** @param {Step} step */
  const question = step => {
    const { about } = step;
    const address = about.site && typeof step.given[about.site] === 'string' ? String(step.given[about.site]) : '';
    const site = address && siteOf(address);
    const inside = h('div', { class: 'stack fill' }, shown(host, step.given));
    const problem = h('p', { class: 'problem', role: 'alert' });
    const foot = h('div', { class: 'row' });
    /** @type {ReturnType<typeof editor> | null} */
    let changing = null;
    const always = site && !about.changes ? host.switchField({ label: t`Always allow ${site} in this chat`, checked: false }) : null;
    /** @param {boolean} yes */
    const answer = async yes => {
      /** @type {Decision} */
      const decision = { id: step.id, yes };
      if (yes && changing) { try { decision.given = changing.read(); } catch { fill(problem, t('One of the values cannot be read. Check the brackets and quotation marks.')); return; } }
      if (yes && always?.input.checked) decision.site = true;
      for (const one of foot.querySelectorAll('button')) one.disabled = true;
      try { await decide([decision]); } catch (error) { fill(problem, host.explain(error)); for (const one of foot.querySelectorAll('button')) one.disabled = false; }
    };
    const change = button({ label: t('Change'), icon: 'pencil', onClick: () => {
      changing = editor(host, about.fields || {}, step.given);
      fill(inside, changing.element);
      change.remove();
      /** @type {HTMLElement | null} */ (inside.querySelector('input, textarea'))?.focus();
    } });
    fill(foot, button({ label: t('Allow'), icon: 'check', kind: 'primary', onClick: () => answer(true) }), Object.keys(step.given).length > 0 && change, button({ label: t('Do not allow'), icon: 'x', onClick: () => answer(false) }));
    const heading = h('h3', { id: `agent-${step.id}` }, nameOf(step));
    return h('section', { class: 'agent-question', 'aria-labelledby': heading.id },
      h('div', { class: 'row agent-question-head' }, icon(about.icon || 'wrench'), h('div', { class: 'stack stack-none grow' }, h('p', { class: 'soft small' }, about.changes ? t`The model wants to do this in ${about.source || t('Veil')}:` : t('The model wants to do this:')), heading)),
      site && h('p', {}, t`This goes to ${site}. The website sees the whole address below.`),
      about.private && h('p', {}, t('What it reads here is very personal.')), inside, always?.element, problem, foot);
  };

  const draw = () => {
    const waiting = steps.filter(step => step.state === 'asked');
    const busy = message.state === 'writing' || message.state === 'waiting';
    const open = new Set([...list.querySelectorAll('details[open][data-step]')].map(one => /** @type {HTMLElement} */ (one).dataset.step));
    const took = steps.reduce((sum, step) => sum + step.took, 0);
    element.hidden = !steps.length;
    fill(title, many(steps.length, '{n} step', '{n} steps'), took >= 0.1 && h('span', { class: 'soft small' }, ` · ${duration(took)}`));
    const { way } = message.facts;
    fill(badges, way && h('span', { class: 'agent-badge small', title: way === 'native' ? t('This model learned to use tools by itself.') : t('This model writes down what it needs, and Veil reads it. That works with every model.') }, way === 'native' ? t('Native tools') : t('Universal ReAct mode')));
    fill(list, steps.map(step => row(step, open.has(String(step.id)))));
    if (!details.dataset.touched) details.open = busy;
    // A question that somebody is changing stays as it is.
    const asked = waiting.map(step => step.id).join();
    if (questions.dataset.asked !== asked) { questions.dataset.asked = asked; fill(questions, waiting.map(question)); }
  };
  details.querySelector('summary')?.addEventListener('click', () => { details.dataset.touched = 'yes'; });
  steps = message.steps;
  draw();
  return {
    element,
    /** @param {Step[]} next */
    set: next => { steps = next; draw(); },
    /** Whether somebody is changing what a tool gets. */
    busy: () => !!questions.querySelector('input:not([role=switch]), textarea'),
  };
}
