/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The three pages around the questions: what to practise, all characters, and all words.

import { many, t } from '../../kit/i18n.js';
import { detailOf, openDetail, sayButton } from './detail.js';
import { MODES } from './drill.js';
import { characters, LEVELS, SCRIPTS } from './parts.js';
import { openSend } from './send.js';
import { voice } from './voice.js';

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
    const closed = { listen: voice.ready() ? '' : t('Needs a Japanese voice.'), words: words >= 5 ? '' : t('Opens when you know enough characters for five words.'), match: twins ? '' : t('These sounds only exist in katakana.') };
    fill(element,
      prefs.path === 'guided' ? path() : free(),
      h('div', { class: 'row kn-options' },
        host.choiceField({ label: t('Script'), options: [['h', t('Hiragana')], ['k', t('Katakana')], ['hk', t('Both')]], value: prefs.script, onChange: script => prefer({ script }) }),
        host.choiceField({ label: t('Way'), options: [['guided', t('Row by row')], ['free', t('My choice')]], value: prefs.path, onChange: way => prefer({ path: way }) }),
        host.choiceField({ label: t('Questions'), options: [['10', '10'], ['20', '20'], ['40', '40']], value: String(prefs.length), onChange: value => prefer({ length: Number(value) }) })),
      h('section', { class: 'stack fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, t('Practise')), h('span', { class: 'small soft' }, characters(count))),
        h('div', { class: 'presets' }, Object.entries(MODES).map(([mode, { name, note, icon: sign }]) => h('button', { type: 'button', class: 'preset kn-mode', data: { mode }, on: { click: () => {
          if (mode === 'listen' && !voice.ready()) { host.toast(voice.why()); return; }
          if (closed[mode]) { host.toast(closed[mode]); return; }
          host.go(`practise/${mode}`);
        } } }, icon(sign), h('span', { class: 'stack stack-tight' }, h('strong', {}, name), h('span', { class: 'small soft' }, closed[mode] || note)))))),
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
  voice.onChange(() => { if (element.isConnected) draw(); });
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
    voice.say(kana.sign);
    next.focus({ preventScroll: true });
    scrollTo(0, 0);
  };
  return { element, show: id => { row = desk.row(id) || desk.rows[0]; at = 0; draw(); }, hide: () => { detail?.stop(); voice.stop(); } };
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
  const extras = () => h('section', { class: 'card stack' }, h('h2', {}, t('Two signs without a sound of their own')),
    h('p', {}, h('span', { lang: 'ja', class: 'kn-word' }, 'っ ッ '), t('The small tsu is a short stop. It doubles the letter that follows: '), h('span', { lang: 'ja' }, 'きって'), t(' kitte, stamp.')),
    h('p', {}, h('span', { lang: 'ja', class: 'kn-word' }, 'ー '), t('In katakana, this line makes a vowel long: '), h('span', { lang: 'ja' }, 'ケーキ'), t(' keeki, cake.')),
    h('p', {}, t('Hiragana adds a vowel instead: '), h('span', { lang: 'ja' }, 'おかあさん'), t(' okaasan, mother. A long o is mostly written with '), h('span', { lang: 'ja' }, 'う'), ': ', h('span', { lang: 'ja' }, 'がっこう'), t(' gakkou, school.')),
    h('p', {}, t('As small words, '), h('span', { lang: 'ja' }, 'は'), t(' is read wa, '), h('span', { lang: 'ja' }, 'へ'), t(' is read e, and '), h('span', { lang: 'ja' }, 'を'), t(' is read o.')),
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
  let search = '';
  let hidden = false;
  const field = h('input', { class: 'input', type: 'search', 'aria-label': t('Search words'), placeholder: t('Search words'), autocomplete: 'off', on: { input: () => { search = field.value.trim().toLowerCase(); draw(); } } });
  const list = h('ul', { class: 'kn-words' });
  const count = h('p', { class: 'small soft', role: 'status' });
  const draw = () => {
    const known = new Set(desk.readable());
    const words = desk.content.words.filter(word => (!only || known.has(word)) && (!search || `${word.kana} ${word.romaji} ${word.meaning.toLowerCase()}`.includes(search)));
    count.textContent = words.length ? many(words.length, '{n} word', '{n} words') : only && !search ? t('None yet. Practise a few rows first.') : t('No word matches.');
    fill(list, words.map(word => h('li', {}, sayButton(host, word.kana, t`Say ${word.romaji}`), h('span', { class: 'kn-word grow', lang: 'ja' }, word.kana),
      hidden ? button({ label: t('Show'), kind: 'quiet', onClick: event => { const item = /** @type {HTMLElement} */ (event.currentTarget); item.replaceWith(meaning(word)); } }) : meaning(word))));
  };
  /** @param {import('./parts.js').Word} word */
  const meaning = word => h('span', { class: 'kn-meaning' }, h('span', {}, word.romaji), h('span', { class: 'soft small' }, word.meaning));
  const element = h('div', { class: 'stack fill' }, h('div', { class: 'search' }, host.icon('search'), field),
    host.switchField({ label: t('Only words I can read'), checked: only, onChange: value => { only = value; draw(); } }).element,
    host.switchField({ label: t('Hide the answers'), help: t('Read a word first, and then look.'), checked: hidden, onChange: value => { hidden = value; draw(); } }).element, count, list);
  return { element, show: wanted => {
    if (wanted) { search = field.value = wanted; only = false; }
    draw();
  }, changed: () => { if (only) draw(); }, hide: voice.stop };
}
