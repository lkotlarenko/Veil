/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows what is different between two texts, one below the other or side by side.

/** @typedef {import('./diff.js').Row} Row */

const WIDE = 900;

/** @param {import('../../../web/static/shell/host.js').Host} host */
export function createDifference(host) {
  const { h, fill } = host;
  const summary = h('p', { role: 'status' });
  const title = h('h2', { tabIndex: -1 }, 'What is different');
  const list = h('div', { class: 'tx-diff' });
  /** @type {Row[]} */
  let rows = [];
  let beside = innerWidth >= WIDE;

  /** @param {Row | null} row @param {boolean} left */
  const line = (row, left) => {
    if (!row) return h('div', { class: 'tx-line none' });
    const sign = { less: '−', more: '+', same: '', gap: '' }[row.kind];
    return h('div', { class: `tx-line ${row.kind}` }, h('span', { class: 'tx-number', 'aria-hidden': 'true' }, String((left ? row.left : row.right) || '')),
      h('span', { class: 'tx-sign', 'aria-hidden': 'true' }, sign), sign && h('span', { class: 'hidden-label' }, row.kind === 'less' ? 'Only in the other text: ' : 'Only in your text: '),
      h('span', { class: 'tx-words' }, row.pieces.map(({ text, changed }) => (changed ? h('mark', {}, text) : text))));
  };
  const draw = () => {
    list.classList.toggle('beside', beside);
    /** @type {HTMLElement[]} */
    const parts = [];
    for (let at = 0; at < rows.length; at += 1) {
      const row = rows[at];
      if (row.kind === 'gap') parts.push(h('p', { class: 'tx-gap' }, `${row.left.toLocaleString()} equal lines`));
      else if (!beside) parts.push(line(row, row.kind === 'less'));
      else if (row.kind === 'same') parts.push(line(row, true), line(row, false));
      else {
        const start = at;
        while (rows[at + 1]?.kind === 'less' || rows[at + 1]?.kind === 'more') at += 1;
        const change = rows.slice(start, at + 1);
        const [less, more] = [change.filter(({ kind }) => kind === 'less'), change.filter(({ kind }) => kind === 'more')];
        for (let index = 0; index < Math.max(less.length, more.length); index += 1) parts.push(line(less[index] || null, true), line(more[index] || null, false));
      }
    }
    fill(list, parts);
  };
  const view = host.choiceField({ label: 'View', options: [['beside', 'Side by side'], ['below', 'One below the other']], value: beside ? 'beside' : 'below', onChange: value => { beside = value === 'beside'; draw(); } });
  const element = h('section', { class: 'card stack fill', hidden: true }, h('div', { class: 'row row-apart' }, title, host.button({ label: 'Close the comparison', icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { element.hidden = true; fill(list); } })), summary, view, list);
  return {
    element,
    /** @param {ReturnType<typeof import('./diff.js').compare>} result */
    show: result => {
      rows = result.rows;
      const { less, more, rough, cut } = result;
      fill(summary, less + more ? `${less.toLocaleString()} ${less === 1 ? 'line is' : 'lines are'} only in the other text (−), and ${more.toLocaleString()} only in yours (+).` : 'Both texts are the same.',
        rough && ' They are very different, so everything between their equal beginning and end is listed.', cut && ' The first 2,000 lines are shown.');
      view.hidden = list.hidden = !(less + more);
      element.hidden = false;
      draw();
      host.focusElement(title);
    },
  };
}
