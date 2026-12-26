/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What a document consists of, and every change to it. Nothing here knows the page: a change takes the blocks and the
// place of the cursor, and returns new ones. The blocks before stay as they were, so undoing is only going back.
//
// A leaf is a block without others inside: a paragraph, a heading, code, a picture or a line. Places are the number of
// a leaf and of a letter in it. A picture or line counts as one letter.

/**
 * @typedef {string | { x?: string, b?: 1, i?: 1, u?: 1, s?: 1, sup?: 1, sub?: 1, code?: 1, sc?: 1, c?: string, m?: string, href?: string, br?: 1 }} Run
 * @typedef {{ b: Block[], on?: number, h?: number, cs?: number, rs?: number }} Holder
 * @typedef {{ t: string, r?: Run[], n?: number, k?: string, start?: number, items?: Holder[], b?: Block[], rows?: Holder[][], x?: string, src?: string, alt?: string, p?: number, w?: number, h?: number, al?: string }} Block
 * @typedef {{ leaf: number, at: number }} Place
 * @typedef {{ a: Place, b: Place }} Marked  From the first to the last place.
 * @typedef {{ blocks: Block[], marked: Marked }} State
 * ``block`` has the leaf inside, and lies at ``at`` in ``list``. ``holder`` is the item or cell, at ``index`` in ``holders``.
 * @typedef {{ block: Block, list: Block[], at: number, holder?: Holder, holders?: Holder[], index: number }} Step
 * @typedef {{ block: Block, list: Block[], at: number, top: number, way: Step[] }} Leaf
 */

export const LOOKS = /** @type {const} */ (['b', 'i', 'u', 's', 'sup', 'sub', 'code', 'sc', 'c', 'm', 'href']);
/** @param {Block} block */
export const isText = block => block.t === 'p' || block.t === 'h';
/** @param {Run} run */
const lengthOf = run => (typeof run === 'string' ? run.length : run.br ? 1 : (run.x || '').length);
/** @param {Block} block */
export const size = block => (isText(block) ? (block.r || []).reduce((sum, run) => sum + lengthOf(run), 0) : block.t === 'pre' ? (block.x || '').length : 1);
/** The text of a leaf. A line that ends counts as one letter. @param {Block} block */
export const textOf = block => (isText(block) ? (block.r || []).map(run => (typeof run === 'string' ? run : run.br ? '\n' : run.x || '')).join('') : block.t === 'pre' ? block.x || '' : '');
/** @param {number} leaf @param {number} at @returns {Marked} */
export const caret = (leaf, at) => ({ a: { leaf, at }, b: { leaf, at } });
/** @param {Marked} marked */
export const isCaret = ({ a, b }) => a.leaf === b.leaf && a.at === b.at;
/** @returns {Block} */
const empty = () => ({ t: 'p', r: [] });

/** Every leaf in the order in which it is read. @param {Block[]} blocks @returns {Leaf[]} */
export function leavesOf(blocks) {
  /** @type {Leaf[]} */
  const found = [];
  /** @param {Block[]} list @param {number} top @param {Step[]} way */
  const walk = (list, top, way) => list.forEach((block, at) => {
    const first = top < 0 ? at : top;
    const step = { block, list, at, index: 0 };
    if (block.b) walk(block.b, first, [...way, step]);
    else if (block.items) block.items.forEach((holder, index) => walk(holder.b, first, [...way, { ...step, holder, holders: block.items, index }]));
    else if (block.rows) block.rows.forEach(row => row.forEach((holder, index) => walk(holder.b, first, [...way, { ...step, holder, holders: row, index }])));
    else found.push({ block, list, at, top: first, way });
  });
  walk(blocks, -1, []);
  return found;
}

/** Put texts next to each other together if they look the same. @param {Run[]} runs @returns {Run[]} */
export function joined(runs) {
  /** @type {Run[]} */
  const found = [];
  /** @param {Run} run */
  const look = run => (typeof run === 'string' ? '' : JSON.stringify(LOOKS.map(name => run[name] || 0)));
  const none = look({});
  for (const run of runs) {
    if (!lengthOf(run)) continue;
    const plain = typeof run !== 'string' && !run.br && look(run) === none ? run.x || '' : run;
    const last = found.at(-1);
    if (last !== undefined && typeof last === 'string' && typeof plain === 'string') found[found.length - 1] = last + plain;
    else if (last !== undefined && typeof last !== 'string' && typeof plain !== 'string' && !last.br && !plain.br && look(last) === look(plain)) found[found.length - 1] = { ...last, x: `${last.x}${plain.x}` };
    else found.push(plain);
  }
  return found;
}

/** @param {Run[]} runs @param {number} from @param {number} to @returns {Run[]} */
function part(runs, from, to) {
  /** @type {Run[]} */
  const found = [];
  let at = 0;
  for (const run of runs) {
    const long = lengthOf(run);
    const [a, b] = [Math.max(0, from - at), Math.min(long, to - at)];
    if (a < b) found.push(typeof run === 'string' ? run.slice(a, b) : run.br ? run : { ...run, x: (run.x || '').slice(a, b) });
    at += long;
  }
  return found;
}

/** Copy only what lies between two places, so that everything else stays the same thing. @param {Block[]} blocks @param {Marked} marked */
function opened(blocks, marked) {
  const known = leavesOf(blocks);
  const next = [...blocks];
  for (let top = known[marked.a.leaf].top; top <= known[marked.b.leaf].top; top += 1) next[top] = structuredClone(next[top]);
  return { next, leaves: leavesOf(next) };
}

/** Give every item and cell at least one paragraph, and take away what is empty. @param {Block[]} blocks @param {Set<Block>} [gone] @returns {Block[]} */
function pruned(blocks, gone = new Set()) {
  return blocks.flatMap(block => {
    if (gone.has(block)) return [];
    if (block.b) { block.b = pruned(block.b, gone); return block.b.length ? [block] : []; }
    if (block.items) {
      block.items = block.items.filter(item => { const had = item.b.length; item.b = pruned(item.b, gone); if (!had) item.b = [empty()]; return item.b.length; });
      return block.items.length ? [block] : [];
    }
    if (block.rows) {
      const cells = block.rows.flat();
      const had = cells.some(cell => cell.b.length);
      cells.forEach(cell => { cell.b = pruned(cell.b, gone); });
      if (had && !cells.some(cell => cell.b.length)) return [];
      cells.forEach(cell => { if (!cell.b.length) cell.b = [empty()]; });
      return cells.length ? [block] : [];
    }
    return [block];
  });
}

/** Whether a block has everything that the cursor needs. @param {Block} block @returns {boolean} */
const whole = block => (block.b ? block.b.length > 0 && block.b.every(whole)
  : block.items ? block.items.length > 0 && block.items.every(item => item.b.length > 0 && item.b.every(whole))
    : block.rows ? block.rows.length > 0 && block.rows.every(row => row.every(cell => cell.b.length > 0 && cell.b.every(whole))) : true);

/** @param {Block[]} blocks @returns {Block[]} */
export function normal(blocks) {
  const next = blocks.flatMap(block => (whole(block) ? [block] : pruned([structuredClone(block)])));
  return next.length ? next : [empty()];
}

/** @param {Leaf} leaf */
const cellOf = ({ way }) => way.findLast(step => step.block.t === 'table')?.holder;
/** @param {Leaf} leaf */
const inside = ({ way }) => way.at(-1);
/** @param {Block[]} blocks @param {Block} block @param {number} at @returns {Marked} */
const caretIn = (blocks, block, at) => caret(Math.max(0, leavesOf(blocks).findIndex(leaf => leaf.block === block)), at);
/** Take letters out of a leaf. @param {Block} block @param {number} from @param {number} to */
function cut(block, from, to) {
  if (isText(block)) block.r = joined([...part(block.r || [], 0, from), ...part(block.r || [], to, Infinity)]);
  else if (block.t === 'pre') block.x = (block.x || '').slice(0, from) + (block.x || '').slice(to);
}

/** Delete what is marked. What was left and right of it grows together. @param {Block[]} blocks @param {Marked} marked @returns {State} */
export function remove(blocks, marked) {
  const { a, b } = marked;
  if (isCaret(marked)) return { blocks, marked };
  const { next, leaves } = opened(blocks, marked);
  const first = leaves[a.leaf];
  const last = leaves[b.leaf];
  /** @type {Set<Block>} */
  const gone = new Set();
  /** @param {Block} block */
  const single = block => !isText(block) && block.t !== 'pre';
  /** A cell stays when only a part of its table is marked. @param {Leaf} leaf */
  const drop = leaf => {
    const table = leaf.way.find(step => step.block.t === 'table')?.block;
    const stays = table && [first, last].some(end => end.way.some(step => step.block === table));
    if (stays && leaf.list.length === 1 && isText(leaf.block)) { leaf.block.r = []; return; }
    gone.add(leaf.block);
  };
  if (first === last) {
    if (single(first.block)) drop(first); else cut(first.block, a.at, b.at);
  } else {
    leaves.slice(a.leaf + 1, b.leaf).forEach(drop);
    const together = isText(first.block) && isText(last.block) && cellOf(first) === cellOf(last);
    const rest = isText(last.block) ? part(last.block.r || [], b.at, Infinity) : [];
    if (single(first.block)) { if (a.at === 0) drop(first); } else cut(first.block, a.at, Infinity);
    if (together) { first.block.r = joined([...(first.block.r || []), ...rest]); gone.add(last.block); } else if (single(last.block)) { if (b.at > 0) drop(last); } else cut(last.block, 0, b.at);
  }
  const lost = gone.has(first.block);
  const result = normal(pruned(next, gone));
  const count = leavesOf(result).length;
  return { blocks: result, marked: lost ? caret(Math.min(a.leaf, count - 1), 0) : caretIn(result, first.block, a.at) };
}

/** How the letter before a place looks. What is written there looks the same. @param {Block} block @param {number} at @returns {Record<string, any>} */
export function lookAt(block, at) {
  const run = part(block.r || [], Math.max(0, at - 1), Math.max(1, at))[0];
  if (!run || typeof run === 'string' || run.br) return {};
  const { x, ...look } = run;
  if (look.href && !part(block.r || [], at, at + 1).some(next => typeof next !== 'string' && next.href === look.href)) delete look.href; // A link ends where it ends.
  return look;
}

/** How everything looks that is marked: only what all of it has. @param {Block[]} blocks @param {Marked} marked @returns {Record<string, any>} */
export function lookOf(blocks, marked) {
  const leaves = leavesOf(blocks);
  if (isCaret(marked)) return lookAt(leaves[marked.a.leaf]?.block || empty(), marked.a.at);
  const runs = between(leaves, marked).flatMap(({ block, from, to }) => (isText(block) ? part(block.r || [], from, to) : [])).filter(run => typeof run === 'string' || !run.br);
  if (!runs.length) return {};
  return Object.fromEntries(LOOKS.flatMap(name => {
    const [value, ...others] = runs.map(run => (typeof run === 'string' ? undefined : run[name]));
    return value && others.every(other => other === value) ? [[name, value]] : [];
  }));
}

/** The leaves that are marked, and which letters of them. @param {Leaf[]} leaves @param {Marked} marked */
function between(leaves, { a, b }) {
  return leaves.slice(a.leaf, b.leaf + 1).map((leaf, at) => ({ ...leaf, from: at ? 0 : a.at, to: a.leaf + at === b.leaf ? b.at : size(leaf.block) }));
}

/** The text of what is marked. @param {Block[]} blocks @param {Marked} marked */
export const markedText = (blocks, marked) => between(leavesOf(blocks), marked).map(({ block, from, to }) => textOf(block).slice(from, to)).join('\n');

/** The marked part as blocks of their own, for the clipboard. @param {Block[]} blocks @param {Marked} marked @returns {Block[]} */
export function copied(blocks, marked) {
  const { a, b } = marked;
  const leaves = leavesOf(blocks);
  if (a.leaf === b.leaf && isText(leaves[a.leaf].block)) return [{ t: 'p', r: part(leaves[a.leaf].block.r || [], a.at, b.at) }];
  const end = size(leaves[leaves.length - 1].block);
  const after = b.leaf < leaves.length - 1 || b.at < end ? remove(blocks, { a: b, b: { leaf: leaves.length - 1, at: end } }).blocks : blocks;
  return a.leaf || a.at ? remove(after, { a: { leaf: 0, at: 0 }, b: a }).blocks : after;
}

/** Give the marked letters a look, or take it away with an empty value. Without a value, it goes on and off. @param {Block[]} blocks @param {Marked} marked @param {string} name @param {string | number} [value] @returns {State} */
export function format(blocks, marked, name, value) {
  const set = value === undefined ? (lookOf(blocks, marked)[name] ? 0 : 1) : value;
  const { next, leaves } = opened(blocks, marked);
  for (const { block, from, to } of between(leaves, marked)) {
    if (!isText(block)) continue;
    const runs = block.r || [];
    block.r = joined([...part(runs, 0, from), ...part(runs, from, to).map(run => {
      if (typeof run !== 'string' && run.br) return run;
      const { x = '', ...look } = typeof run === 'string' ? { x: run } : run;
      if (name === 'all') return { x, ...('href' in look && { href: look.href }) };
      const now = /** @type {Record<string, any>} */ ({ ...look, [name]: set });
      if (set && name === 'sup') delete now.sub;
      if (set && name === 'sub') delete now.sup;
      if (!set) delete now[name];
      return { x, ...now };
    }), ...part(runs, to, Infinity)]);
  }
  return { blocks: next, marked };
}

/** Write something. A new line makes a new line, not a new paragraph. @param {Block[]} blocks @param {Marked} marked @param {string} text @param {Record<string, any>} [look] @returns {State} */
export function write(blocks, marked, text, look) {
  const state = remove(blocks, marked);
  const { next, leaves } = opened(state.blocks, state.marked);
  const { leaf, at } = state.marked.a;
  const { block } = leaves[leaf];
  if (block.t === 'pre') block.x = `${(block.x || '').slice(0, at)}${text}${(block.x || '').slice(at)}`;
  else if (isText(block)) {
    const looks = look || lookAt(block, at);
    const runs = text.split('\n').flatMap((line, index) => /** @type {Run[]} */ ([...(index ? [{ br: 1 }] : []), { ...looks, x: line }]));
    block.r = joined([...part(block.r || [], 0, at), ...runs, ...part(block.r || [], at, Infinity)]);
  } else return state;
  return { blocks: next, marked: caret(leaf, at + text.length) };
}

/** Begin a new paragraph or item. @param {Block[]} blocks @param {Marked} marked @returns {State} */
export function split(blocks, marked) {
  const state = isCaret(marked) || (marked.a.leaf === marked.b.leaf && size(leavesOf(blocks)[marked.a.leaf].block) === 1 && !isText(leavesOf(blocks)[marked.a.leaf].block)) ? { blocks, marked: caret(marked.a.leaf, marked.a.at) } : remove(blocks, marked);
  const { next, leaves } = opened(state.blocks, state.marked);
  const { leaf, at } = state.marked.a;
  const found = leaves[leaf];
  const { block, list } = found;
  const step = inside(found);
  if (block.t === 'pre') {
    const text = block.x || '';
    if (at < text.length || !text.endsWith('\n')) return write(state.blocks, state.marked, '\n');
    block.x = text.slice(0, -1); // A second empty line ends the code.
  }
  if (!isText(block)) {
    const after = empty();
    list.splice(found.at + 1, 0, after);
    return { blocks: next, marked: caretIn(next, after, 0) };
  }
  if (step && step.block.t !== 'table' && !size(block) && found.at === list.length - 1) {
    if (step.block.t === 'list' && list.length === 1) return outdent(state.blocks, state.marked);
    if (step.block.b && list.length > 1) { // An empty line at the end of a quote ends it.
      list.pop();
      step.list.splice(step.at + 1, 0, block);
      return { blocks: next, marked: caretIn(next, block, 0) };
    }
  }
  const rest = joined(part(block.r || [], at, Infinity));
  const { al } = block;
  /** @type {Block} */
  const made = { ...(block.t === 'h' && rest.length ? { t: 'h', n: block.n } : { t: 'p' }), r: rest, ...(al && { al }) };
  if (at === 0 && rest.length && block.t === 'h') Object.assign(block, { t: 'p' });
  block.r = joined(part(block.r || [], 0, at));
  if (step?.block.t === 'list' && step.holders && step.holder) {
    step.holders.splice(step.index + 1, 0, { b: [made, ...list.splice(found.at + 1)] });
  } else list.splice(found.at + 1, 0, made);
  return { blocks: next, marked: caretIn(next, made, 0) };
}

/** Delete backwards from the beginning of a leaf. @param {Block[]} blocks @param {Marked} marked @returns {State | null} */
export function backward(blocks, marked) {
  const leaves = leavesOf(blocks);
  const { leaf } = marked.a;
  const here = leaves[leaf];
  const before = leaves[leaf - 1];
  const step = inside(here);
  if (step?.block.t === 'list' && here.at === 0) return outdent(blocks, marked);
  if (step?.block.b && here.at === 0) return quote(blocks, marked, false);
  if (here.block.t === 'h' && !size(here.block)) return kind(blocks, marked, 'p');
  if (!before) return null;
  if (cellOf(here) !== cellOf(before)) return !cellOf(here) && !size(here.block) && leaves.length > leaf + 1 ? remove(blocks, { a: { leaf: leaf - 1, at: size(before.block) }, b: { leaf, at: 0 } }) : null;
  const end = size(before.block);
  if (!isText(before.block) && before.block.t !== 'pre') return remove(blocks, { a: { leaf: leaf - 1, at: 0 }, b: { leaf: leaf - 1, at: 1 } });
  if (isText(before.block) && !end && here.at > 0 && here.list === before.list) { // An empty line goes, and what is below keeps its form.
    const { next, leaves: now } = opened(blocks, { a: { leaf: leaf - 1, at: 0 }, b: { leaf, at: 0 } });
    const { block, list, at } = now[leaf];
    list.splice(at - 1, 1);
    return { blocks: next, marked: caretIn(next, block, 0) };
  }
  if (!isText(here.block) || !isText(before.block)) return size(here.block) ? { blocks, marked: caret(leaf - 1, end) } : dropped(blocks, leaf, leaf - 1, end);
  return remove(blocks, { a: { leaf: leaf - 1, at: end }, b: { leaf, at: 0 } });
}

/** @param {Block[]} blocks @param {number} leaf @param {number} to @param {number} at @returns {State} */
function dropped(blocks, leaf, to, at) {
  const { next, leaves } = opened(blocks, caret(leaf, 0));
  return { blocks: normal(pruned(next, new Set([leaves[leaf].block]))), marked: caret(to, at) };
}

/** Delete forwards from the end of a leaf. @param {Block[]} blocks @param {Marked} marked @returns {State | null} */
export function forward(blocks, marked) {
  const leaves = leavesOf(blocks);
  const { leaf } = marked.a;
  const after = leaves[leaf + 1];
  if (!after || cellOf(leaves[leaf]) !== cellOf(after)) return null;
  if (!isText(after.block) && after.block.t !== 'pre') return { ...remove(blocks, { a: { leaf: leaf + 1, at: 0 }, b: { leaf: leaf + 1, at: 1 } }), marked };
  if (!isText(leaves[leaf].block) || !isText(after.block)) return null;
  return remove(blocks, { a: marked.a, b: { leaf: leaf + 1, at: 0 } });
}

/** Neighbours that are marked and lie in the same place. @param {Leaf[]} leaves @param {(leaf: Leaf) => boolean} meant @returns {{ list: Block[], blocks: Block[] }[]} */
function groups(leaves, meant) {
  /** @type {{ list: Block[], blocks: Block[], end: number }[]} */
  const found = [];
  for (const leaf of leaves) {
    if (!meant(leaf)) continue;
    const last = found.at(-1);
    if (last && last.list === leaf.list && last.end === leaf.at - 1) { last.blocks.push(leaf.block); last.end = leaf.at; } else found.push({ list: leaf.list, blocks: [leaf.block], end: leaf.at });
  }
  return found;
}

/** Make headings, paragraphs or code of what is marked: ``p``, ``pre`` or ``h1`` to ``h6``. @param {Block[]} blocks @param {Marked} marked @param {string} to @returns {State} */
export function kind(blocks, marked, to) {
  const { next, leaves } = opened(blocks, marked);
  const chosen = leaves.slice(marked.a.leaf, marked.b.leaf + 1);
  if (to === 'pre') {
    const made = groups(chosen, ({ block }) => isText(block)).map(({ list, blocks: some }) => {
      const block = { t: 'pre', x: some.map(textOf).join('\n') };
      list.splice(list.indexOf(some[0]), some.length, block);
      return block;
    });
    return made.length ? { blocks: next, marked: caretIn(next, made[0], size(made[0])) } : { blocks, marked };
  }
  let moved = marked;
  for (const { block, list } of chosen) {
    if (isText(block)) {
      block.t = to[0];
      if (to === 'p') delete block.n; else block.n = Number(to[1]);
    } else if (block.t === 'pre') {
      const lines = (block.x || '').split('\n').map(line => /** @type {Block} */ ({ ...(to === 'p' ? { t: 'p' } : { t: 'h', n: Number(to[1]) }), r: line ? [line] : [] }));
      list.splice(list.indexOf(block), 1, ...lines);
      moved = caretIn(next, lines[0], 0);
    }
  }
  return { blocks: next, marked: moved };
}

/** @param {Block[]} blocks @param {Marked} marked @param {string} to @returns {State} */
export function align(blocks, marked, to) {
  const { next, leaves } = opened(blocks, marked);
  for (const { block } of leaves.slice(marked.a.leaf, marked.b.leaf + 1)) {
    if (!isText(block) && block.t !== 'img') continue;
    if (to === 'left') delete block.al; else block.al = to;
  }
  return { blocks: next, marked };
}

/** Put a bar next to what is marked, or take it away. @param {Block[]} blocks @param {Marked} marked @param {boolean} on @returns {State} */
export function quote(blocks, marked, on) {
  const { next, leaves } = opened(blocks, marked);
  const chosen = leaves.slice(marked.a.leaf, marked.b.leaf + 1);
  if (on) {
    for (const { list, blocks: some } of groups(chosen, leaf => !leaf.way.some(step => step.block.t === 'quote'))) list.splice(list.indexOf(some[0]), some.length, { t: 'quote', b: some });
    return { blocks: next, marked };
  }
  for (const { block, way } of chosen.reverse()) {
    const step = way.findLast(one => !!one.block.b);
    if (!step?.block.b) continue;
    const now = step.list.indexOf(step.block);
    // The part of the quote in which the leaf lies.
    const at = step.block.b.findIndex(part => part === block || leavesOf([part]).some(leaf => leaf.block === block));
    if (now < 0 || at < 0) continue;
    const parts = step.block.b;
    /** @param {Block[]} some @returns {Block[]} */
    const again = some => (some.length ? [{ ...step.block, b: some }] : []);
    const upper = parts.slice(0, at);
    // The rest above stays the same quote, because more of it may be meant.
    step.block.b = upper;
    step.list.splice(now, 1, ...(upper.length ? [step.block] : []), parts[at], ...again(parts.slice(at + 1)));
  }
  return { blocks: next, marked };
}

/** Lists of the same kind next to each other become one. @param {Block[]} list */
function melt(list) {
  for (let at = list.length - 1; at > 0; at -= 1) {
    const [one, two] = [list[at - 1], list[at]];
    if (one.t === 'list' && two.t === 'list' && one.k === two.k && one.items && two.items) { one.items.push(...two.items); list.splice(at, 1); }
  }
}

/** Make a list of what is marked, change its kind, or make paragraphs again. @param {Block[]} blocks @param {Marked} marked @param {'ul' | 'ol' | 'check'} to @returns {State} */
export function toggleList(blocks, marked, to) {
  const { next, leaves } = opened(blocks, marked);
  const chosen = leaves.slice(marked.a.leaf, marked.b.leaf + 1);
  const listed = chosen.map(leaf => (inside(leaf)?.block.t === 'list' ? inside(leaf)?.block : undefined));
  if (listed.every(list => list?.k === to)) {
    let state = { blocks, marked };
    for (let deep = Math.max(...chosen.map(({ way }) => way.length)); deep > 0; deep -= 1) state = outdent(state.blocks, state.marked, true);
    return state;
  }
  listed.forEach(list => { if (list && list.k !== to) { list.k = to; delete list.start; if (to !== 'check') list.items?.forEach(item => { delete item.on; }); } });
  for (const { list, blocks: some } of groups(chosen, leaf => inside(leaf)?.block.t !== 'list' && leaf.block.t !== 'page')) {
    some.forEach(block => { if (block.t === 'h') { block.t = 'p'; delete block.n; } });
    list.splice(list.indexOf(some[0]), some.length, { t: 'list', k: to, items: some.map(block => ({ b: [block] })) });
    melt(list);
  }
  return { blocks: next, marked };
}

/** The items in which something is marked. @param {Leaf[]} leaves @param {Marked} marked */
function itemsOf(leaves, marked) {
  /** @type {Map<Holder, { step: Step, outer: Step | undefined, deep: number }>} */
  const found = new Map();
  for (const { way } of leaves.slice(marked.a.leaf, marked.b.leaf + 1)) {
    const at = way.findLastIndex(step => step.block.t === 'list');
    if (at >= 0 && at === way.length - 1) found.set(/** @type {Holder} */ (way[at].holder), { step: way[at], outer: way[at - 1], deep: at });
  }
  return [...found.entries()];
}

/** Items go one step to the left. On the outermost step, they become paragraphs. @param {Block[]} blocks @param {Marked} marked @param {boolean} [end] @returns {State} */
export function outdent(blocks, marked, end = false) {
  const { next, leaves } = opened(blocks, marked);
  // From the inside to the outside, because an item takes along what is in it.
  for (const [item, { step, outer }] of itemsOf(leaves, marked).reverse().sort(([, a], [, b]) => b.deep - a.deep)) {
    const { block, list } = step;
    const items = block.items || [];
    const at = items.indexOf(item);
    const place = list.indexOf(block);
    if (at < 0 || place < 0) continue;
    const later = items.splice(at).slice(1);
    const kept = items.length ? [block] : [];
    if (outer?.block.t === 'list' && outer.holders && outer.holder && !end) {
      if (later.length) item.b.push({ t: 'list', k: block.k, items: later });
      list.splice(place, 1, ...kept);
      const behind = list.splice(place + kept.length); // What stood below the inner list goes along.
      item.b.push(...behind);
      if (outer.block.k !== 'check') delete item.on;
      outer.holders.splice(outer.holders.indexOf(outer.holder) + 1, 0, item);
    } else list.splice(place, 1, ...kept, ...item.b, ...(later.length ? [{ ...block, items: later, ...(block.k === 'ol' && { start: (block.start || 1) + at }) }] : []));
  }
  return { blocks: normal(next), marked };
}

/** Items go one step to the right, below the one before. @param {Block[]} blocks @param {Marked} marked @returns {State} */
export function indent(blocks, marked) {
  const { next, leaves } = opened(blocks, marked);
  for (const [item, { step }] of itemsOf(leaves, marked)) {
    const items = step.block.items || [];
    const at = items.indexOf(item);
    if (at < 1 || leaves.some(leaf => leaf.way.length > 10)) continue; // Deeper than the server takes.
    items.splice(at, 1);
    const before = items[at - 1].b;
    const last = before.at(-1);
    if (last?.t === 'list' && last.k === step.block.k) last.items?.push(item); else before.push({ t: 'list', k: step.block.k, items: [item] });
  }
  return { blocks: next, marked };
}

/** Put blocks where the cursor is. The first and the last one grow together with what stands there. @param {Block[]} blocks @param {Marked} marked @param {Block[]} added @returns {State} */
export function insert(blocks, marked, added) {
  if (!added.length) return { blocks, marked };
  const state = remove(blocks, marked);
  const { next, leaves } = opened(state.blocks, state.marked);
  const { leaf, at } = state.marked.a;
  const { block, list, at: place } = leaves[leaf];
  const more = structuredClone(normal(added));
  if (block.t === 'pre') return write(state.blocks, state.marked, leavesOf(more).map(one => textOf(one.block)).join('\n'));
  if (!isText(block)) {
    list.splice(place + 1, 0, ...more);
    const last = leavesOf(more).at(-1);
    return { blocks: next, marked: last ? caretIn(next, last.block, size(last.block)) : state.marked };
  }
  const head = part(block.r || [], 0, at);
  const tail = part(block.r || [], at, Infinity);
  /** @type {Block[]} */
  const before = [];
  if (head.length) {
    block.r = joined(head);
    before.push(block);
    if (isText(more[0])) block.r = joined([...head, .../** @type {Block} */ (more.shift()).r || []]);
  }
  const last = more.at(-1) || block;
  let end = size(last);
  /** @type {Block[]} */
  const after = [];
  if (isText(last)) last.r = joined([...(last.r || []), ...tail]);
  else if (tail.length) after.push({ ...block, r: joined(tail) });
  else if (place === list.length - 1) after.push(empty()); // So that somebody can go on below a picture or a table.
  list.splice(place, 1, ...before, ...more, ...after);
  let target = leavesOf([last]).at(-1)?.block || last;
  if (target !== last) end = size(target);
  if (!isText(last) && after.length) [target, end] = [after[0], 0];
  return { blocks: normal(next), marked: caretIn(next, target, end) };
}

/** Change the values of a picture. @param {Block[]} blocks @param {Marked} marked @param {Partial<Block>} values @returns {State} */
export function adjust(blocks, marked, values) {
  const { next, leaves } = opened(blocks, marked);
  const { block } = leaves[marked.a.leaf];
  Object.assign(block, values);
  return { blocks: next, marked };
}

/** Words, letters and pictures of a text. @param {Block[]} blocks */
export function count(blocks) {
  let letters = 0;
  let words = 0;
  for (const { block } of leavesOf(blocks)) {
    const text = textOf(block);
    letters += text.replaceAll('\n', '').length;
    words += wordsIn(text);
  }
  return { letters, words };
}

// Languages without spaces need somebody who knows where a word ends.
const segments = 'Segmenter' in Intl ? new Intl.Segmenter(undefined, { granularity: 'word' }) : null;
/** @param {string} text */
const wordsIn = text => (/[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff]/.test(text) && segments ? [...segments.segment(text)].filter(part => part.isWordLike).length : text.match(/[^\s\u2013\u2014]*[\p{L}\p{N}][^\s\u2013\u2014]*/gu)?.length || 0);
