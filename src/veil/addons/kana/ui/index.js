/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Kana.

import { t } from '../../kit/i18n.js';
import { createDrill, MODES } from './drill.js';
import { createGrammar } from './grammar.js';
import { createLessonRun } from './lesson.js';
import { createLibrary } from './library.js';
import { createChart, createLesson, createPractise, createWords } from './pages.js';
import { createDesk } from './parts.js';
import { createPath } from './path.js';
import { createReading } from './reading.js';
import { createTexts } from './texts.js';
import { createTyping } from './typing.js';

/** The pages with a way back. */
const INSIDE = ['learn', 'practise', 'reading', 'speed', 'lesson'];

/** @type {[string, string][]} */
const TABS = [['', t('Learning path')], ['training', t('Practise')], ['chart', t('Characters')], ['words', t('Words')], ['library', t('N5 to N1')], ['grammar', t('Grammar')], ['texts', t('Texts')]];

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button } = host;
  /** @type {import('./parts.js').Desk | null} */
  let desk = null;
  /** @type {Map<string, import('./parts.js').View>} */
  const views = new Map();
  /** @type {ReturnType<typeof createDrill> | null} */
  let drill = null;
  /** @type {ReturnType<typeof createLessonRun> | null} */
  let run = null;
  /** What somebody wants to practise in a round of their own. @type {string[] | undefined} */
  let round;
  let current = '';
  /** Where the way back leads: to the learning path, or to everything there is to practise. */
  const home = () => (current === 'lesson' ? from : 'training');
  let from = '';
  let inText = false;

  const title = h('h1', { tabIndex: -1 }, host.addon.name);
  const back = button({ label: t('Back'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: () => host.go(inText ? 'texts' : home()) });
  const tabs = h('div', { class: 'choice', role: 'group', 'aria-label': t('Parts of Kana') }, TABS.map(([name, label]) => h('button', { type: 'button', on: { click: () => host.go(name) } }, label)));
  const place = h('div');
  fill(host.root, h('div', { class: 'stack fill kn-page' }, h('div', { class: 'row' }, back, title), tabs, place));

  host.onAction(host.root, ({ action }) => {
    if (action !== 'back') return false;
    if (current === 'texts' && inText) { host.go('texts'); return true; }
    if (!INSIDE.includes(current)) return false;
    host.go(home());
    return true;
  });
  host.onChange(() => {
    if (!desk || !host.root.isConnected) return;
    const mine = desk;
    void mine.reload().then(() => views.get(current)?.changed?.()).catch(() => {});
  });

  /** @param {import('./parts.js').Desk} own @param {string} name */
  const view = (own, name) => {
    const known = views.get(name);
    if (known) return known;
    const made = name === 'chart' ? createChart(own) : name === 'words' ? createWords(own) : name === 'training' ? createPractise(own) : name === 'library' ? createLibrary(own) : name === 'texts' ? createTexts(own)
      : name === 'grammar' ? createGrammar(own, { practise: items => { round = items; host.go('lesson/review'); } }) : name === 'learn' ? createLesson(own) : name === 'reading' ? createReading(own) : name === 'speed' ? createTyping(own) : createPath(own);
    views.set(name, made);
    return made;
  };

  /** Where questions come from. @param {import('./parts.js').Desk} own @param {string} mode @param {string} rest */
  const roundOf = (own, mode, rest) => {
    const row = own.row(rest);
    let items = (row ? [row] : own.chosen()).flatMap(item => item.kana);
    const wanted = /** @type {import('./drill.js').Mode} */ (mode in MODES ? mode : 'read');
    if (wanted === 'review') {
      const due = own.state.reviews.due.map(own.get);
      return due.length ? { mode: wanted, items: due } : { mode: /** @type {const} */ ('read'), items: items.length ? items : own.rows[0].kana };
    }
    if (wanted === 'match') items = items.filter(kana => kana.twin);
    if (wanted === 'pairs') {
      const scripts = own.scripts();
      const pairs = own.content.pairs.filter(pair => scripts.includes(own.get(pair.ids[0]).script));
      const ids = [...new Set(pairs.flatMap(pair => pair.ids))];
      return { mode: wanted, items: ids.map(own.get), pairs };
    }
    return { mode: wanted, items: items.length ? items : own.rows[0].kana };
  };

  return {
    show: async next => {
      if (!desk) {
        host.showLoading(place);
        const [content, state] = await Promise.all([host.api('content'), host.api('state')]);
        desk = createDesk(host, content, state);
        drill = createDrill(desk, { leave: () => host.go('training'), title: text => fill(title, text) });
        run = createLessonRun(desk, { title: text => fill(title, text) });
      }
      const own = desk;
      const [name = '', mode = '', rest = ''] = next.split('/');
      const known = TABS.some(([tab]) => tab === name) || INSIDE.includes(name) ? name : '';
      if (known === 'lesson' && current !== 'lesson') from = current;
      if (current === 'practise') drill?.hide(); else if (current === 'lesson') run?.hide(); else if (current !== known) views.get(current)?.hide?.();
      current = known;
      const inside = INSIDE.includes(known);
      tabs.hidden = inside;
      inText = known === 'texts' && !!mode;
      back.hidden = !inside && !inText;
      [...tabs.children].forEach((tab, index) => { if (TABS[index][0] === known) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current'); });
      if (known === 'practise' && drill) { fill(place, drill.element); drill.start(roundOf(own, mode, rest)); return; }
      if (known === 'lesson' && run) {
        fill(place, run.element);
        const items = round;
        round = undefined;
        if (!run.start(mode, mode === 'review' ? items : undefined)) host.go(from);
        return;
      }
      fill(title, known === 'learn' ? t('New characters') : known === 'reading' ? t('Read sentences') : known === 'speed' ? t('Type Japanese') : host.addon.name);
      const now = view(own, known);
      if (now.element.parentElement !== place) fill(place, now.element);
      await now.show(mode);
    },
    canClose: () => true,
    hide: () => { if (current === 'practise') drill?.hide(); else if (current === 'lesson') run?.hide(); else views.get(current)?.hide?.(); },
    settingsChanged: () => {},
  };
}
