/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The three pages around the questions: what to practise, all characters, and all words.

import { many, t, woven } from '../../kit/i18n.js';
import { detailOf, openDetail, sayButton } from './detail.js';
import { MODES } from './drill.js';
import { characters, LEVELS, SCRIPTS } from './parts.js';
import { openSend } from './send.js';

/** What there is to practise, in its order. "reading" and "speed" are pages of their own. @type {[string, string[]][]} */
const PARTS = [[t('Characters'), ['read', 'recall', 'draw', 'listen', 'match', 'pairs']], [t('Sounds'), ['marks', 'joined', 'length']], [t('Words and sentences'), ['words', 'loan', 'reading', 'speed']]];

/** @param {import('./parts.js').Desk} desk @returns {import('./parts.js').View} */
export function createPractise(desk) {
  const { host } = desk;
  const { h, fill, button, icon } = host;
  const element = h('div', { class: 'stack fill' });

  /** @param {Partial<import('./parts.js').Prefs>} prefs */
  const prefer = prefs => { void host.attempt(async () => { await desk.prefer(prefs); draw(); }); };

  /** @param {import('./parts.js').Row} row */
  const signs = row => h('span', { lang: 'ja', class: 'kn-row-signs' }, row.kana.map(kana => kana.sign).join(' '));

  const path = () => desk.scripts().map(script => {
    const next = desk.next(script);
    const own = desk.rows.filter(row => row.script === script);
    const done = own.filter(desk.learned).length;
    return h('section', { class: 'card stack fill kn-next' },
      h('div', { class: 'row row-apart' }, h('h2', {}, SCRIPTS[script]), h('span', { class: 'small soft' }, t`${done} of ${own.length} rows known`)),
      h('progress', { class: 'progress', max: own.length, value: done, 'aria-label': t`${SCRIPTS[script]}: rows known` }),
      next ? h('div', { class: 'row row-apart' }, h('div', {}, h('p', { class: 'small soft' }, next.kana.some(kana => desk.level(kana.id)) ? t('Go on with') : t('Learn next')), signs(next)),
        button({ label: next.kana.some(kana => desk.level(kana.id)) ? t('Continue') : t('Start'), icon: 'play', kind: 'primary', first: script === desk.scripts()[0], onClick: () => host.go(`learn/${next.id}`) }))
        : h('p', { class: 'row' }, icon('circle-check'), t('You know all rows. Keep them fresh with a round now and then.')));
  });

  /** What waits for a review. Whoever has not begun yet sees nothing of it. */
  const review = () => {
    const { reviews, progress } = desk.state;
    if (!Object.keys(progress).length) return null;
    const { due, next } = reviews;
    return h('section', { class: 'card stack fill' }, h('div', { class: 'row row-apart' }, h('div', {}, h('h2', { class: 'row' }, icon('repeat'), t('Review')),
      h('p', { class: 'soft' }, due.length ? many(due.length, '{n} character should come back now.', '{n} characters should come back now.') : next ? t`Nothing waits. The next one comes back ${when(next)}.` : t('Nothing waits.'))),
    due.length ? button({ label: t('Begin the review'), icon: 'play', kind: 'primary', onClick: () => host.go('practise/review') }) : null),
    due.length ? h('p', { lang: 'ja', class: 'kn-row-signs' }, due.slice(0, 12).map(id => desk.get(id).sign).join(' '), due.length > 12 ? ' …' : '') : null);
  };
  /** The day and the time on the clock of this device. @param {number} at */
  const wall = at => new Date(at - new Date(at).getTimezoneOffset() * 60000).toISOString().slice(0, 16).split('T');
  /** @param {number} at in seconds */
  const when = at => {
    const [day, clock] = wall(at * 1000);
    const [today] = wall(Date.now());
    const time = host.days.timeText(clock);
    return day === today ? t`today at ${time}` : day === host.days.addDays(today, 1) ? t`tomorrow at ${time}` : t`on ${host.days.dayText(day, { weekday: 'long', day: 'numeric', month: 'long' })}`;
  };

  const free = () => {
    /** @type {HTMLElement[]} */
    const groups = desk.scripts().flatMap(script => desk.content.groups.map(group => {
      const rows = desk.rows.filter(row => row.script === script && row.group === group.id);
      if (!rows.length) return h('span', { hidden: true });
      const all = rows.every(row => desk.state.prefs.rows.includes(row.id));
      return h('div', { class: 'stack stack-tight fill' }, h('div', { class: 'row row-apart' }, h('h3', {}, `${SCRIPTS[script]}: ${group.name}`),
        button({ label: all ? t('None') : t('All'), kind: 'quiet', onClick: () => { const ids = rows.map(row => row.id); prefer({ rows: all ? desk.state.prefs.rows.filter(id => !ids.includes(id)) : [...desk.state.prefs.rows, ...ids] }); } })),
      h('div', { class: 'row' }, rows.map(row => {
        const on = desk.state.prefs.rows.includes(row.id);
        return h('button', { type: 'button', class: `chip ${on ? 'chosen' : ''}`, 'aria-pressed': on, data: { row: row.id }, on: { click: () => prefer({ rows: on ? desk.state.prefs.rows.filter(id => id !== row.id) : [...desk.state.prefs.rows, row.id] }) } }, on ? icon('check') : null, signs(row));
      })));
    }));
    return [h('section', { class: 'card stack fill' }, h('h2', {}, t('Choose rows')), groups)];
  };

  const draw = () => {
    const active = document.activeElement instanceof HTMLElement && element.contains(document.activeElement) ? document.activeElement : null;
    const key = active?.dataset.row || active?.dataset.mode || (active?.textContent || '');
    const { prefs, keepers, progress } = desk.state;
    const count = desk.chosen().reduce((sum, row) => sum + row.kana.length, 0);
    const words = desk.readable().length;
    const twins = desk.chosen().some(row => row.kana.some(kana => kana.twin));
    /** @type {Record<string, string>} */
    const closed = { words: words >= 5 ? '' : t('Opens when you know enough characters for five words.'), match: twins ? '' : t('These sounds only exist in katakana.') };
    fill(element, review(),
      prefs.path === 'guided' ? path() : free(),
      h('div', { class: 'row kn-options' },
        host.choiceField({ label: t('Script'), options: [['h', t('Hiragana')], ['k', t('Katakana')], ['hk', t('Both')]], value: prefs.script, onChange: script => prefer({ script }) }),
        host.choiceField({ label: t('Way'), options: [['guided', t('Row by row')], ['free', t('My choice')]], value: prefs.path, onChange: way => prefer({ path: way }) }),
        host.choiceField({ label: t('Questions'), options: [['10', '10'], ['20', '20'], ['40', '40']], value: String(prefs.length), onChange: value => prefer({ length: Number(value) }) })),
      PARTS.map(([title, modes], index) => h('section', { class: 'stack fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, title), index ? null : h('span', { class: 'small soft' }, characters(count))),
        h('div', { class: 'presets' }, modes.map(mode => {
          const { name, note, icon: sign } = mode === 'reading' ? { name: t('Sentences'), note: t('Read short sentences with what you know.'), icon: 'message-square' } : mode === 'speed' ? { name: t('Type'), note: t('Type words in Latin letters, as in Japan.'), icon: 'keyboard' } : MODES[/** @type {import('./drill.js').Mode} */ (mode)];
          return h('button', { type: 'button', class: 'preset kn-mode', data: { mode }, on: { click: () => {
            if (closed[mode]) { host.toast(closed[mode]); return; }
            host.go(mode === 'reading' || mode === 'speed' ? mode : `practise/${mode}`);
          } } }, icon(sign), h('span', { class: 'stack stack-tight' }, h('strong', {}, name), h('span', { class: 'small soft' }, closed[mode] || note)));
        })))),
      h('div', { class: 'row' },
        keepers.length ? button({ label: t`Practise in ${keepers[0].name}`, icon: 'layers', onClick: () => { void openSend(desk); } }) : null,
        Object.keys(progress).length ? button({ label: t('Start over'), icon: 'rotate-ccw', kind: 'quiet', onClick: () => { void (async () => {
          if (!await host.ask({ title: t('Start over?'), text: t('Veil forgets how well you know each character. Your cards in other addons stay.'), confirm: t('Start over') })) return;
          if (await host.attempt(() => desk.reset())) { draw(); host.focusElement(/** @type {HTMLElement} */ (element.querySelector('[data-first], .preset'))); }
        })(); } }) : null));
    if (active && !active.isConnected) {
      const same = [...element.querySelectorAll('button')].find(item => (item.dataset.row || item.dataset.mode || item.textContent) === key && (item.closest('.choice') || !active.closest('.choice')));
      same?.focus({ preventScroll: true });
    }
  };
  return { element, show: draw, changed: draw };
}

/** Get to know the characters of one row. @param {import('./parts.js').Desk} desk @returns {import('./parts.js').View} */
export function createLesson(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill' });
  let row = desk.rows[0];
  let at = 0;
  /** @type {ReturnType<typeof detailOf> | null} */
  let detail = null;
  const draw = () => {
    const kana = row.kana[at];
    const end = at === row.kana.length - 1;
    detail?.stop();
    detail = detailOf(desk, kana, id => { void openDetail(desk, id); });
    const next = button({ label: end ? t('Practise this row') : t('Next'), icon: end ? 'play' : 'arrow-right', kind: 'primary', onClick: () => { if (end) host.go(`practise/read/${row.id}`); else { at += 1; draw(); } } });
    fill(element, h('div', { class: 'row kn-steps', role: 'group', 'aria-label': t('Characters of this row') }, row.kana.map((item, index) => h('button', { type: 'button', class: `chip kn-chip ${index === at ? 'chosen' : ''}`, lang: 'ja', 'aria-label': `${item.sign}, ${item.romaji}`, 'aria-current': index === at ? 'step' : undefined, on: { click: () => { at = index; draw(); } } }, item.sign))),
      h('section', { class: 'card' }, detail.element),
      h('div', { class: 'row kn-steps' }, at ? button({ label: t('Back'), icon: 'arrow-left', onClick: () => { at -= 1; draw(); } }) : null, next));
    detail.play();
    desk.voice.say(kana.sign);
    next.focus({ preventScroll: true });
    scrollTo(0, 0);
  };
  return { element, show: id => { row = desk.row(id) || desk.rows[0]; at = 0; draw(); }, hide: () => { detail?.stop(); desk.voice.stop(); } };
}

/** All characters in a table. @param {import('./parts.js').Desk} desk @returns {import('./parts.js').View} */
export function createChart(desk) {
  const { host } = desk;
  const { h, fill } = host;
  const element = h('div', { class: 'stack fill' });
  /** @type {'h' | 'k' | 'hk'} */
  let script = desk.state.prefs.script;
  const place = h('div', { class: 'stack fill' });

  /** @param {import('./parts.js').Kana} kana */
  const tile = kana => {
    const twin = script === 'hk' && kana.twin ? desk.get(kana.twin) : null;
    const level = twin ? Math.min(desk.level(kana.id), desk.level(twin.id)) : desk.level(kana.id);
    return h('button', { type: 'button', class: `kn-tile level-${level} ${twin ? 'both' : ''}`, data: { id: kana.id }, 'aria-label': `${kana.sign}${twin ? ` ${twin.sign}` : ''}, ${kana.romaji}. ${LEVELS[level]}`, on: { click: () => { void openDetail(desk, kana.id, draw); } } },
      h('span', { class: 'kn-sign', lang: 'ja' }, kana.sign, twin ? h('span', {}, twin.sign) : null), h('span', { class: 'small' }, kana.romaji),
      h('span', { class: 'kn-dots', 'aria-hidden': 'true' }, [1, 2, 3].map(step => h('span', { class: step <= level ? 'on' : '' }))));
  };

  const draw = () => {
    const active = document.activeElement instanceof HTMLElement ? document.activeElement.dataset.id : '';
    const main = script === 'k' ? 'k' : 'h';
    fill(place, desk.content.groups.map(group => {
      const rows = desk.rows.filter(row => row.group === group.id && (row.script === main || (script === 'hk' && group.id === 'new')));
      if (!rows.length) return null;
      return h('section', { class: 'stack fill' }, h('div', {}, h('h2', {}, group.name), h('p', { class: 'small soft' }, group.text)),
        h('div', { class: 'kn-chart' }, rows.map(row => h('div', { class: 'kn-line' }, [0, 1, 2, 3, 4].map(column => { const kana = row.kana.find(item => item.column === column); return kana ? tile(kana) : h('span', { class: 'kn-gap', 'aria-hidden': 'true' }); })))));
    }), extras());
    if (active) /** @type {HTMLElement | null} */ (place.querySelector(`[data-id="${active}"]`))?.focus({ preventScroll: true });
  };
  const ja = (/** @type {string} */ sign) => h('span', { lang: 'ja' }, sign);
  const extras = () => h('section', { class: 'card stack' }, h('h2', {}, t('Two signs without a sound of their own')),
    h('p', {}, h('span', { lang: 'ja', class: 'kn-word' }, 'っ ッ '), woven(t('The small tsu is a short stop. It doubles the letter that follows: {0} kitte, stamp.'), ja('きって'))),
    h('p', {}, h('span', { lang: 'ja', class: 'kn-word' }, 'ー '), woven(t('In katakana, this line makes a vowel long: {0} keeki, cake.'), ja('ケーキ'))),
    h('p', {}, woven(t('Hiragana adds a vowel instead: {0} okaasan, mother. A long o is mostly written with {1}: {2} gakkou, school.'), ja('おかあさん'), ja('う'), ja('がっこう'))),
    h('p', {}, woven(t('As small words, {0} is read wa, {1} is read e, and {2} is read o.'), ja('は'), ja('へ'), ja('を'))),
    h('p', { class: 'small soft' }, t('The drawings of the strokes come from KanjiVG by Ulrich Apel, shared under CC BY-SA.')));

  fill(element, h('div', { class: 'row row-apart kn-options' },
    host.choiceField({ label: t('Show'), options: [['h', t('Hiragana')], ['k', t('Katakana')], ['hk', t('Side by side')]], value: script, onChange: value => { script = value; draw(); } }),
    h('div', { class: 'row kn-legend', 'aria-hidden': 'true' }, LEVELS.map((name, level) => h('span', { class: 'row small' }, h('span', { class: `kn-swatch level-${level}` }), name)))), place);
  return { element, show: id => {
    const kana = desk.content.kana.some(item => item.id === id) ? desk.get(id) : null;
    if (kana) script = kana.script;
    draw();
    if (kana) void openDetail(desk, id, draw);
  }, changed: draw };
}

/** All words. @param {import('./parts.js').Desk} desk @returns {import('./parts.js').View} */
export function createWords(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  let only = false;
  /** @type {'words' | 'loanwords' | 'phrases'} */
  let kind = 'words';
  let search = '';
  let hidden = false;
  const field = h('input', { class: 'input', type: 'search', 'aria-label': t('Search words'), placeholder: t('Search words'), autocomplete: 'off', on: { input: () => { search = field.value.trim().toLowerCase(); draw(); } } });
  const list = h('ul', { class: 'kn-words' });
  const count = h('p', { class: 'small soft', role: 'status' });
  const draw = () => {
    /** A search looks through everything. @type {(import('./parts.js').Word | import('./parts.js').Phrase)[]} */
    const all = search ? [...new Map([...desk.content.words, ...desk.content.loanwords, ...desk.content.phrases].map(word => [word.kana, word])).values()] : desk.content[kind];
    const words = all.filter(word => (!only || desk.knows(word)) && (!search || `${word.kana} ${word.romaji} ${word.meaning.toLowerCase()}`.includes(search)));
    count.textContent = words.length ? many(words.length, '{n} word', '{n} words') : only && !search ? t('None yet. Practise a few rows first.') : t('No word matches.');
    fill(list, words.map(word => h('li', {}, sayButton(desk, word.kana.replaceAll(' ', ''), t`Say ${word.romaji}`, 'sound' in word ? word.sound : word.kana), h('span', { class: 'kn-word grow', lang: 'ja' }, word.kana),
      hidden ? button({ label: t('Show'), kind: 'quiet', onClick: event => { const item = /** @type {HTMLElement} */ (event.currentTarget); item.replaceWith(meaning(word)); } }) : meaning(word))));
  };
  /** @param {{ romaji: string, meaning: string }} word */
  const meaning = word => h('span', { class: 'kn-meaning' }, h('span', {}, word.romaji), h('span', { class: 'soft small' }, word.meaning));
  const element = h('div', { class: 'stack fill' }, h('div', { class: 'search' }, host.icon('search'), field),
    host.choiceField({ label: t('What to show'), options: [['words', t('Words')], ['loanwords', t('Loanwords')], ['phrases', t('Sentences')]], value: kind, onChange: value => { kind = value; draw(); } }),
    host.switchField({ label: t('Only what I can read'), checked: only, onChange: value => { only = value; draw(); } }).element,
    host.switchField({ label: t('Hide the answers'), help: t('Read a word first, and then look.'), checked: hidden, onChange: value => { hidden = value; draw(); } }).element, count, list);
  return { element, show: wanted => {
    if (wanted) { search = field.value = wanted; only = false; }
    draw();
  }, changed: () => { if (only) draw(); }, hide: desk.voice.stop };
}
