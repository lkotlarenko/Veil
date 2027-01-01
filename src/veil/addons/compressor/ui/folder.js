/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Makes a whole folder smaller. First it is chosen, and afterwards the results are shown until somebody decides about them.

import { many, number, t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 * @typedef {'waiting' | 'done' | 'kept' | 'failed' | 'replaced'} State
 * @typedef {{ number: number, name: string, kind: string, inside: string, thumb: string, state: State, before: number, after: number, note: string, fix: string }} Row
 * @typedef {{ id: string, name: string, owner: string, created: number, until: number, job: string, busy: boolean, change: boolean, total: number, counts: Record<State, number>, before: number, after: number, ready_before: number, ready_after: number,
 *   all_before: number, fixes: Record<string, number>, stronger: number, halted: string, halted_fix: string }} Run
 * @typedef {{ id: string, name: string, change: boolean, trail: { id: string, name: string }[], folders: { id: string, name: string, count: number }[] }} Folder
 */

/** The buttons for what can help. @type {Record<string, string>} */
export const FIXES = {
  again: t('Try again'), stronger: t('Compress more strongly'), format: t('Use H.264 instead'), sound: t('Convert the sound to AAC'), size: t('Choose by quality instead of size'),
};
/** @type {[string, string][]} */
const MEDIA = [['all', t('All')], ['video', t('Videos')], ['photo', t('Photos')], ['moving', t('Moving pictures')]];
/** @type {Record<State, [string, string]>} the words and the icon of each state */
const STATES = {
  done: [t('Saves space'), 'circle-check'], replaced: [t('Replaced'), 'circle-check'], kept: [t('Skipped'), 'info'], failed: [t('Failed'), 'triangle-exclamation-point'], waiting: [t('Not tried'), 'clock'],
};
const PAGE = 50;
const KINDS = ['folder', 'replace', 'copies'];

/** @param {number} before @param {number} after */
const percent = (before, after) => (before ? Math.round((1 - after / before) * 100) : 0);

/**
 * @param {Host} host
 * @param {{ changed: () => void, cover: (element: HTMLElement | null) => void }} tool
 */
export function createFolder(host, { changed, cover }) {
  const { h, fill, button, icon, sizeText, choiceField, switchField, attempt } = host;
  const memory = host.memory;
  const LAST = 'veil.compressor.folder';
  /** @type {{ id: string, name: string } | null} */
  let folder = null;
  let media = 'all';
  let deep = true;
  /** @type {{ count: number, size: number, more: number, films: boolean, videos: InputFile[] } | null} */
  let found = null;
  let asked = 0;

  const which = h('div', { class: 'row' });
  const amount = h('p', { class: 'soft', role: 'status' });
  const earlier = h('div', { class: 'stack fill' });
  const element = h('div', { class: 'stack fill' }, which,
    choiceField({ label: t('Which files'), options: MEDIA, value: media, onChange: value => { media = value; void count(); } }),
    switchField({ label: t('Include subfolders'), checked: true, onChange: value => { deep = value; void count(); } }).element, amount, earlier);

  const drawFolder = () => {
    fill(which, icon('folder'), h('strong', { class: 'any-name grow' }, folder?.name || t('No folder chosen yet')),
      button({ label: folder ? t('Change') : t('Choose folder'), icon: 'folder', about: folder?.name, onClick: () => { void pick(); } }));
  };

  async function count() {
    const mine = asked += 1;
    found = null;
    fill(amount, folder ? t('Counting the files…') : '');
    changed();
    if (!folder) return;
    try {
      const reply = await host.api(`inside?${new URLSearchParams({ folder: folder.id, media, deep: deep ? '1' : '0' })}`);
      if (mine !== asked) return;
      found = reply;
      fill(amount, reply.count ? `${many(reply.count, '{n} file', '{n} files')}, ${sizeText(reply.size)}` : t('There are no fitting files in this folder.'),
        reply.more > 0 && ` ${t`Veil takes ${number(reply.count)} files at once. Choose a folder inside this one for the others.`}`);
    } catch (error) { if (mine === asked) { folder = null; drawFolder(); fill(amount, host.explain(error)); } }
    changed();
  }

  /** Look around in the folders, and take one. */
  async function pick() {
    /** @type {{ id: string, name: string } | null} */
    let taken = null;
    /** @type {Folder | null} */
    let here = null;
    const way = h('p', { class: 'soft small any-name' });
    const list = h('div', { class: 'folder-list' });
    const use = button({ label: t('Use this folder'), kind: 'primary', disabled: true, onClick: () => { taken = here; dialog.close(); } });
    /** @param {{ id: string, name: string, count?: number }} one @param {string} [sign] @param {string} [label] */
    const row = (one, sign = 'folder', label = one.name) => h('button', { type: 'button', class: 'folder', on: { click: () => { void open(one.id); } } }, icon(sign), h('span', { class: 'grow any-name' }, label), one.count !== undefined && h('span', { class: 'soft small' }, number(one.count)));
    const open = async (/** @type {string} */ id) => {
      try {
        /** @type {Folder} */
        const reply = await host.api(id ? `folders?${new URLSearchParams({ folder: id })}` : 'folders');
        here = id ? reply : null;
        use.disabled = !here;
        fill(way, here ? [...here.trail.map(({ name }) => name), here.name].join(' / ') : t('Choose where to begin.'));
        const back = here && (here.trail.at(-1) || { id: '', name: t('All folders') });
        fill(list, back && row(back, 'arrow-left', t`Back to ${back.name}`), reply.folders.map(one => row(one)),
          !reply.folders.length && h('p', { class: 'soft' }, here ? t('There are no folders inside this one.') : t('Add a folder in the settings first.')));
        /** @type {HTMLElement | null} */ (here && !reply.folders.length ? use : list.querySelector('button'))?.focus();
      } catch (error) { fill(list, h('p', { class: 'problem' }, host.explain(error))); }
    };
    const dialog = host.openDialog({ title: t('Choose a folder'), top: [way], content: [list], foot: [use] });
    await open(folder?.id || '');
    if (!list.querySelector('button') && use.disabled) await open('');
    await dialog.closed;
    if (!taken) return;
    folder = /** @type {{ id: string, name: string }} */ (taken);
    memory.setItem(LAST, JSON.stringify({ id: folder.id, name: folder.name }));
    drawFolder();
    /** @type {HTMLElement | null} */ (which.querySelector('button'))?.focus();
    await count();
  }

  // --- Afterwards ---

  /** @param {Job} job @param {string} run */
  function follow(job, run) {
    const card = host.jobCard(job, done => {
      if (done.state === 'failed') host.toast(done.error, { problem: true });
      else if (done.kind === 'replace' && done.state === 'succeeded') host.toast(t`${many(Number(done.result.replaced), '{n} original was replaced.', '{n} originals were replaced.')} ${sizeText(Number(done.result.saved))} saved.`);
      else if (done.result.saved_in) host.toast(t`Saved in “${done.result.saved_in} / ${done.result.inside}”.`);
      if (done.file) host.downloadJob(done);
      void show(run);
      return [h('p', { class: 'soft' }, t('One moment…'))];
    });
    cover(card.element);
    host.focusElement(/** @type {HTMLElement} */ (card.element.querySelector('button')));
  }

  const leave = () => { cover(null); void loadEarlier(); host.focusElement(/** @type {HTMLElement} */ (which.querySelector('button'))); };

  /** @param {string} path @param {Record<string, unknown>} question */
  const work = (path, question) => attempt(async () => { const { job, run } = await host.api(path, question); follow(job, run); });

  /** @param {string} id */
  async function show(id) {
    /** @type {State | ''} */
    let state = '';
    const cards = h('dl', { class: 'run-cards' });
    const help = h('div', { class: 'stack fill' });
    const actions = h('div', { class: 'row' });
    const promise = h('p', { class: 'soft small' });
    const chips = h('div', { class: 'chips', role: 'group', 'aria-label': t('Show') });
    const list = h('ul', { class: 'list run-files' });
    /** @type {Run} */
    let run;
    const rows = host.growingList({
      list, draw: rowOf, empty: () => h('p', { class: 'soft' }, t('There are no files here.')),
      load: async from => { const reply = await host.api(`rows?${new URLSearchParams({ run: id, state, from: String(from), limit: String(PAGE) })}`); run = reply.run; return reply; },
    });
    if (!await attempt(rows.start)) { leave(); return; }
    // @ts-expect-error It was set while the first files were loaded.
    const known = run;

    const card = (/** @type {string} */ name, /** @type {string} */ value, /** @type {string} */ note, /** @type {string} */ tone) => h('div', { class: 'run-card', data: { tone } }, h('dt', { class: 'soft small' }, name), h('dd', {}, h('strong', {}, value), note && h('span', { class: 'soft small' }, note)));
    const { counts, before, after } = known;
    const good = counts.done + counts.replaced;
    fill(cards,
      card(counts.done ? t('Space you can save') : t('Space saved'), sizeText(before - after), known.all_before ? t`${percent(known.all_before, known.all_before - before + after)} % of everything` : '', good ? 'good' : ''),
      card(t('Smaller files'), number(good), counts.replaced ? t`${number(counts.replaced)} replaced` : '', good ? 'good' : ''),
      card(t('Skipped'), number(counts.kept), t('small already'), ''),
      card(t('Failed'), number(counts.failed), counts.waiting ? t`${number(counts.waiting)} not tried` : '', counts.failed ? 'poor' : ''));

    const again = (/** @type {State} */ which, /** @type {string} */ fix) => work('retry', { run: id, state: which, fix });
    const line = (/** @type {string} */ text, /** @type {string} */ label, /** @type {() => void} */ press, sign = 'wrench') => h('div', { class: 'row row-apart' }, h('p', { class: 'grow' }, text), button({ label, icon: sign, onClick: press }));
    const failures = Object.entries(known.fixes);
    fill(help,
      known.halted && h('p', {}, h('strong', {}, t('Veil stopped early.')), ` ${known.halted}`),
      known.halted && FIXES[known.halted_fix] && known.halted_fix !== 'again' && line(t('This changes the setting for all files that were not tried.'), FIXES[known.halted_fix], () => { void again('waiting', known.halted_fix); }),
      counts.waiting > 0 && line(many(counts.waiting, '{n} file was not tried yet.', '{n} files were not tried yet.'), known.halted ? t('Go on anyway') : t('Go on'), () => { void again('waiting', ''); }, 'play'),
      failures.map(([fix, some]) => FIXES[fix] && line(many(some, '{n} file failed.', '{n} files failed.'), FIXES[fix], () => { void again('failed', fix); }, fix === 'again' ? 'rotate-cw' : 'wrench')),
      known.stronger > 0 && line(many(known.stronger, '{n} file did not get smaller.', '{n} files did not get smaller.'), FIXES.stronger, () => { void again('kept', 'stronger'); }));
    help.hidden = !help.firstChild;

    fill(actions,
      counts.done > 0 && known.change && button({ label: t('Replace originals…'), icon: 'arrow-left-right', kind: 'primary', onClick: () => { void replace(known); } }),
      counts.done > 0 && button({ label: t('Save copies…'), icon: 'download', kind: known.change ? '' : 'primary', onClick: () => { void copies(known); } }),
      button({ label: t('Back'), icon: 'arrow-left', onClick: leave }),
      button({ label: counts.done ? t('Discard results') : t('Remove from the list'), icon: 'trash', kind: 'quiet', onClick: async () => {
        if (counts.done && !await host.ask({ title: t('Discard these results?'), text: t('The smaller files are deleted. Your original files stay as they are.'), confirm: t('Discard results') })) return;
        if (await attempt(() => host.api('discard', { run: id }))) leave();
      } }));
    fill(promise, !counts.done ? '' : known.change ? t`Nothing was changed yet. The results wait here until ${new Date(known.until * 1000).toLocaleDateString(document.documentElement.lang, { day: 'numeric', month: 'long' })}.` : t('You may look at this folder, but not change it. So you can only save copies.'));

    /** @type {[State | '', string, number][]} */
    const filters = [['', t('All'), known.total], .../** @type {State[]} */ (Object.keys(STATES)).filter(key => counts[key]).map(key => /** @type {[State, string, number]} */ ([key, STATES[key][0], counts[key]]))];
    fill(chips, filters.map(([key, label, some]) => h('button', { type: 'button', class: `chip ${key === state ? 'chosen' : ''}`, 'aria-pressed': key === state, on: { click: (/** @type {Event} */ event) => {
      state = key;
      for (const chip of chips.children) { const on = chip === event.currentTarget; chip.classList.toggle('chosen', on); chip.setAttribute('aria-pressed', String(on)); }
      void attempt(rows.start);
    } } }, `${label} (${number(some)})`)));
    const title = h('h2', { class: 'any-name', tabIndex: -1 }, t`Results for “${known.name}”`);
    cover(h('section', { class: 'card stack fill' }, title, cards, help, actions, promise, h('h3', {}, t('Files')), chips, rows.element));
    host.focusElement(/** @type {HTMLElement} */ (actions.querySelector('button')));
    title.scrollIntoView({ block: 'nearest' });
  }

  /** @param {{ name: string, kind: string, thumb: string }} file */
  function pictureOf({ kind, thumb }) {
    const area = h('span', { class: 'thumb' }, icon(kind === 'video' ? 'film' : kind === 'audio' ? 'file-music' : 'image'));
    if (thumb) { const picture = h('img', { class: 'private', src: thumb, alt: '', loading: 'lazy', on: { error: () => picture.remove() } }); area.append(picture); }
    return area;
  }

  /** @param {Row} row */
  function rowOf(row) {
    const { name, inside, state, before, after, note } = row;
    const smaller = state === 'done' || state === 'replaced';
    const [words, sign] = STATES[state];
    const bar = smaller && h('span', { class: 'run-bar', 'aria-hidden': 'true' }, h('span', {}));
    if (bar) /** @type {HTMLElement} */ (bar.firstElementChild).style.inlineSize = `${(after / before) * 100}%`;
    return h('li', {}, pictureOf(row), h('div', { class: 'grow stack stack-none' }, h('p', { class: 'cut private' }, name), inside && h('p', { class: 'soft small cut private' }, inside),
      h('p', { class: 'small' }, smaller ? `${sizeText(before)} → ${sizeText(after)}` : sizeText(before)), bar,
      smaller && h('p', { class: 'small run-saved' }, t`−${percent(before, after)} % · ${sizeText(before - after)} saved`), note && h('p', { class: `small ${state === 'failed' ? 'problem' : 'soft'}` }, note)),
    h('span', { class: 'run-state small', data: { state } }, icon(sign), words));
  }

  /** Ask once more, with everything that will happen. @param {Run} run */
  async function replace(run) {
    /** @type {Set<number>} */
    const without = new Set();
    /** What was taken out, so that the numbers stay right. */
    let left = 0;
    let agreed = false;
    const text = h('p', { role: 'status' });
    const yes = button({ label: '', kind: 'primary', onClick: () => { agreed = true; dialog.close(); } });
    const draw = () => {
      const some = run.counts.done - without.size;
      fill(text, h('strong', {}, many(some, '{n} original is replaced with its smaller file.', '{n} originals are replaced with their smaller files.')), ` ${t`That is ${sizeText(run.ready_before - run.ready_after - left)} less.`}`);
      yes.textContent = many(some, 'Replace {n} original', 'Replace {n} originals');
      yes.disabled = !some;
    };
    const others = run.counts.kept + run.counts.failed + run.counts.waiting;
    const list = h('div', { class: 'stack fill' });
    const rows = host.growingList({
      list, empty: () => h('p', {}),
      load: from => host.api(`rows?${new URLSearchParams({ run: run.id, state: 'done', from: String(from), limit: String(PAGE) })}`),
      draw: (/** @type {Row} */ row) => switchField({ label: row.name, help: [row.inside, `${sizeText(row.before)} → ${sizeText(row.after)}`].filter(Boolean).join(' · '), checked: !without.has(row.number), onChange: (/** @type {boolean} */ on) => {
        if (on) without.delete(row.number); else without.add(row.number);
        left += (on ? -1 : 1) * (row.before - row.after);
        draw();
      } }).element,
    });
    const choose = button({ label: t('Leave some files out'), icon: 'list-checks', onClick: async () => { await attempt(rows.start); choose.replaceWith(rows.element); /** @type {HTMLElement | null} */ (list.querySelector('input'))?.focus(); } });
    const dialog = host.openDialog({ title: t('Replace the originals?'), content: [text,
      h('ul', { class: 'stack stack-tight run-facts' },
        h('li', {}, t`Every original goes to “Recently deleted” in ${run.owner}. You can bring it back from there for 30 days.`),
        h('li', {}, t('The space on your drive becomes free when it is removed from there.')),
        others > 0 && h('li', {}, many(others, '{n} file that was skipped or failed is not touched.', '{n} files that were skipped or failed are not touched.')),
        h('li', {}, t('A file that changed since then stays as it is.'))), choose], foot: [button({ label: t('Cancel'), onClick: () => dialog.close() }), yes] });
    draw();
    await dialog.closed;
    if (agreed) await work('replace', { run: run.id, count: run.counts.done - without.size, without: [...without] });
  }

  /** @param {Run} run */
  async function copies(run) {
    let agreed = false;
    const place = host.folderField({ inside: t('Compressed') });
    const dialog = host.openDialog({ title: t('Save copies'), content: [h('p', {}, many(run.counts.done, '{n} smaller file is saved. The original stays as it is.', '{n} smaller files are saved. The originals stay as they are.')), place.element],
      foot: [button({ label: t('Save copies'), kind: 'primary', onClick: () => { agreed = true; dialog.close(); } })] });
    await attempt(place.load);
    await dialog.closed;
    if (agreed) await work('copies', { run: run.id, folder: place.value()?.id || '' });
  }

  async function loadEarlier() {
    /** @type {{ runs: Run[] }} */
    const { runs } = await host.api('runs');
    fill(earlier, runs.length > 0 && h('h3', {}, t('Results that wait for you')), runs.length > 0 && h('ul', { class: 'list' }, runs.map(run => h('li', {}, icon('folder'),
      h('div', { class: 'grow' }, h('p', { class: 'cut' }, run.name), h('p', { class: 'soft small' }, run.busy ? t('Working') : t`${many(run.counts.done, '{n} smaller file', '{n} smaller files')}, ${sizeText(run.ready_before - run.ready_after)} less`)),
      button({ label: t('Show results'), about: run.name, onClick: () => { void show(run.id); } })))));
    return runs;
  }

  return {
    element,
    ready: () => !!found?.count,
    note: () => t('Veil keeps a smaller file only if it really is smaller and complete. Then you decide what happens with it.'),
    videos: () => found?.videos || [],
    /** @param {Record<string, unknown>} values */
    start: async values => { const { job, run } = await host.api('folder', { ...values, folder: folder?.id, media, deep }); follow(job, run); },
    show: async () => {
      const job = KINDS.map(kind => host.runningJob(kind)).find(Boolean);
      const runs = await loadEarlier().catch(() => []);
      const run = job && runs.find(one => one.job === job.id);
      if (job && run) { follow(job, run.id); return; }
      if (folder) return;
      try { const { id, name } = JSON.parse(memory.getItem(LAST) || '{}'); if (id) folder = { id: String(id), name: String(name) }; } catch { /* Then somebody chooses one. */ }
      drawFolder();
      if (folder) await count();
    },
  };
}
