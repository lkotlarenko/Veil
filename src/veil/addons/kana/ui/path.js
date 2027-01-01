/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The learning path: units one below the other, and their lessons as steps.

import { many, t } from '../../kit/i18n.js';

/** @type {Record<import('./parts.js').Stage, { icon: string, name: string }>} */
const STAGES = {
  mastered: { icon: 'trophy', name: t('Mastered') }, done: { icon: 'check', name: t('Completed') }, skipped: { icon: 'skip-forward', name: t('Skipped') },
  open: { icon: 'play', name: t('Available') }, locked: { icon: 'lock', name: t('Locked') },
};
const FINISHED = ['mastered', 'done', 'skipped'];

/** @param {import('./parts.js').Desk} desk @returns {import('./parts.js').View} */
export function createPath(desk) {
  const { host, content } = desk;
  const { h, fill, button, icon } = host;
  const element = h('div', { class: 'stack fill' });
  /** The units that somebody opened or closed by hand. @type {Map<string, boolean>} */
  const wanted = new Map();

  /** Somebody knows more than the path thinks. @param {number} index of the unit */
  const jump = async index => {
    const unit = content.units[index];
    const before = content.units[index - 1];
    const test = button({ label: t('Take a short test'), icon: 'list-checks', kind: 'primary', onClick: () => { dialog.close(); host.go(`lesson/${before.lessons[before.lessons.length - 1].id}`); } });
    const open = button({ label: t('Open it without a test'), icon: 'skip-forward', onClick: () => { void (async () => {
      if (!await host.attempt(() => desk.openUnit(unit.id))) return;
      dialog.close();
      await dialog.closed;
      wanted.clear();
      draw();
      host.focusElement(/** @type {HTMLElement} */ (element.querySelector('[data-first]')));
    })(); } });
    const dialog = host.openDialog({ title: t`Jump ahead to ${unit.name}?`, content: [
      h('p', {}, t`The test has 15 questions about “${before.name}”. With 80 % right answers, everything before this unit counts as known.`),
      h('p', { class: 'soft' }, t('You can still do every lesson that you skip, whenever you like.')), h('div', { class: 'dialog-actions' }, open, test)] });
    await dialog.closed;
  };

  /** @param {import('./parts.js').Lesson} lesson */
  const node = lesson => {
    const stage = desk.state.walk.lessons[lesson.id] || 'locked';
    const { icon: sign, name } = STAGES[stage];
    return h('li', {}, h('button', { type: 'button', class: `kn-node ${stage} ${lesson.kind === 'check' ? 'check' : ''}`, data: { lesson: lesson.id }, 'aria-label': `${lesson.name}. ${name}`, on: { click: () => {
      if (stage === 'locked') { host.toast(t('This lesson opens after the ones before it. If you know them already, jump ahead to this unit.')); return; }
      host.go(`lesson/${lesson.id}`);
    } } }, h('span', { class: 'kn-step', 'aria-hidden': 'true' }, lesson.sign && stage !== 'locked' ? h('span', { lang: 'ja' }, lesson.sign) : icon(lesson.kind === 'check' ? 'flag' : lesson.kind === 'phrases' ? 'message-square' : lesson.kind === 'pairs' ? 'audio-lines' : stage === 'locked' ? 'lock' : 'book-open'),
      h('span', { class: 'kn-stage' }, icon(sign))), h('span', { class: 'small kn-node-name' }, lesson.name)));
  };

  const today = () => {
    const { walk, prefs } = desk.state;
    return h('section', { class: 'card stack fill' },
      h('div', { class: 'row row-apart' }, h('h2', { class: 'row' }, icon('flame'), walk.streak ? many(walk.streak, 'One day in a row', '{n} days in a row') : t('Ready when you are')), h('span', { class: 'small soft' }, many(walk.points, '{n} point in all', '{n} points in all'))),
      h('progress', { class: 'progress', max: prefs.goal, value: Math.min(walk.today, prefs.goal), 'aria-label': t('Goal for today') }),
      h('p', { class: 'small soft', role: 'status' }, walk.today >= prefs.goal ? t`You reached your goal for today: ${walk.today} points.` : t`${walk.today} of ${prefs.goal} points today`),
      host.choiceField({ label: t('Points each day'), options: [['15', t('15, relaxed')], ['30', t('30, steady')], ['60', t('60, ambitious')]], value: String(prefs.goal), onChange: value => { void host.attempt(async () => { await desk.prefer({ goal: Number(value) }); draw(); }); } }));
  };

  const review = () => {
    const waiting = desk.state.walk.due.length + desk.state.reviews.due.length;
    if (!waiting) return null;
    return h('section', { class: 'card row row-apart' }, h('div', {}, h('h2', { class: 'row' }, icon('repeat'), t('Review')), h('p', { class: 'soft' }, many(waiting, 'One thing waits. Repeat it before you forget it.', '{n} things wait. Repeat them before you forget them.'))),
      button({ label: t('Begin the review'), icon: 'play', onClick: () => host.go('lesson/review') }));
  };

  const draw = () => {
    const active = document.activeElement instanceof HTMLElement && element.contains(document.activeElement) ? document.activeElement : null;
    // Something else may have changed while somebody was here, so the same thing gets the focus again.
    const same = !active ? '' : active.dataset.lesson ? `[data-lesson="${CSS.escape(active.dataset.lesson)}"]` : active.getAttribute('aria-controls') ? `[aria-controls="${CSS.escape(active.getAttribute('aria-controls') || '')}"]` : active.matches('[data-first]') ? '[data-first]' : '';
    const { lessons } = desk.state.walk;
    const all = content.units.flatMap(unit => unit.lessons);
    const next = all.find(lesson => lessons[lesson.id] === 'open');
    const current = content.units.findIndex(unit => unit.lessons.some(lesson => lessons[lesson.id] === 'open'));
    const begun = all.some(lesson => lessons[lesson.id] === 'done' || lessons[lesson.id] === 'mastered');
    fill(element,
      next ? h('section', { class: 'card stack fill kn-go' }, h('div', {}, h('p', { class: 'small soft' }, t`Unit ${current + 1}: ${content.units[current].name}`), h('h2', {}, next.name)),
        begun ? null : h('p', { class: 'soft' }, t('A lesson takes about five minutes. You see something new, then you answer questions about it. Nothing can go wrong.')),
        h('div', { class: 'row' }, button({ label: begun ? t('Continue') : t('Start here'), icon: 'play', kind: 'primary', first: true, onClick: () => host.go(`lesson/${next.id}`) })))
        : h('section', { class: 'card stack' }, h('h2', { class: 'row' }, icon('trophy'), t('You reached the end of the path')), h('p', {}, t('Keep it fresh with reviews. Lessons that went well twice are mastered.'))),
      today(), review(),
      content.units.map((unit, index) => {
        const done = unit.lessons.filter(lesson => FINISHED.includes(lessons[lesson.id])).length;
        const open = wanted.get(unit.id) ?? index === Math.max(0, current);
        const locked = current >= 0 && index > current;
        const list = h('div', { class: 'stack fill', id: `kn-unit-${unit.id}`, hidden: !open }, h('p', { class: 'soft' }, unit.text),
          locked ? h('div', {}, button({ label: t('Jump ahead to this unit'), icon: 'skip-forward', onClick: () => { void jump(index); } })) : null,
          h('ol', { class: 'kn-steps-of' }, unit.lessons.map(node)));
        /** @type {HTMLButtonElement} */
        const toggle = h('button', { type: 'button', class: 'kn-unit', 'aria-expanded': String(open), 'aria-controls': `kn-unit-${unit.id}`, on: { click: () => {
          const now = !!list.hidden;
          wanted.set(unit.id, now);
          list.hidden = !now;
          toggle.setAttribute('aria-expanded', String(now));
        } } }, h('span', { class: 'kn-unit-number', 'aria-hidden': 'true' }, done === unit.lessons.length ? icon('check') : locked ? icon('lock') : String(index + 1)),
          h('span', { class: 'stack stack-tight grow' }, h('strong', {}, unit.name), h('span', { class: 'small soft' }, t`${done} of ${unit.lessons.length} lessons`)), icon('chevron-down'));
        return h('section', { class: 'card stack fill' }, h('h2', { class: 'kn-unit-title' }, toggle), list);
      }));
    if (same) /** @type {HTMLElement | null} */ (element.querySelector(same))?.focus({ preventScroll: true });
  };
  return { element, show: draw, changed: draw };
}
