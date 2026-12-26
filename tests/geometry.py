# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Measures where things are on a page. It finds what an eye finds: crooked rows, uneven heights and parts on top of each other."""

from __future__ import annotations

# What is wrong in the open dialog, or on the page if there is none. An empty list means that everything is straight.
CHECK_ALIGNMENT = r"""() => {
  const problems = [];
  const scope = [...document.querySelectorAll('dialog[open]')].at(-1) || document.body;
  const visible = e => e.checkVisibility({ visibilityProperty: true, opacityProperty: true }) && e.getBoundingClientRect().width > 1;
  const box = e => e.getBoundingClientRect();
  // Of options in several lines, the first line counts.
  const middle = e => { if (e.matches('.choice') && e.firstElementChild) return middle(e.firstElementChild); const { top, height } = box(e); return top + height / 2; };
  const name = e => (e.getAttribute('aria-label') || e.textContent || e.value || e.type || e.className || '').trim().replace(/\s+/g, ' ').slice(0, 30);
  const lines = e => { const range = document.createRange(); range.selectNodeContents(e); const tops = [...range.getClientRects()].filter(r => r.width > 1).map(r => r.top + r.height / 2); return tops.length ? Math.max(...tops) - Math.min(...tops) > 8 ? 2 : 1 : 0; };

  // The navigation: every name has one line, and all icons stand in one row or one column.
  const rail = scope === document.body && document.querySelector('.rail');
  if (rail && visible(rail)) {
    const items = [...rail.querySelectorAll('.nav-item')].filter(visible);
    const across = getComputedStyle(rail).flexDirection === 'row';
    const places = items.map(item => { const icon = box(item.querySelector('svg')); return across ? icon.top + icon.height / 2 : icon.left + icon.width / 2; });
    if (Math.max(...places) - Math.min(...places) > 0.6) problems.push(`the icons of the navigation are not in line: ${places.map(Math.round).join(' ')}`);
    const heights = items.map(item => box(item).height);
    if (Math.max(...heights) - Math.min(...heights) > 0.6) problems.push(`the places of the navigation have different heights: ${heights.map(Math.round).join(' ')}`);
    for (const item of items) if (lines(item.querySelector('span')) > 1) problems.push(`a name in the navigation has two lines: ${name(item)}`);
  }

  // Controls next to each other have the same middle, and the same height if they are of the same kind.
  const FLAT = 'button:not([role=switch]), a.button, select, input:not([type=checkbox], [type=radio], [type=range], [type=hidden], [type=color])';
  const EVEN = '.button, select, .input:not(textarea)';
  const CONTROL = `${FLAT}, input, textarea, .choice, .stepper, .switch, .search`;
  /** What an eye takes for the control of this part, if there is exactly one. */
  const control = e => (e.matches(CONTROL) ? e : e.matches('.field, label, div, span, li') ? (all => (all.length === 1 ? all[0] : null))([...e.querySelectorAll(CONTROL)].filter(c => visible(c) && !c.parentElement.closest('.choice, .stepper, .switch, .search'))) : null);
  const parents = new Set([...scope.querySelectorAll(CONTROL)].filter(visible).flatMap(e => [e.parentElement, e.parentElement?.parentElement]).filter(e => e && scope.contains(e)));
  const fixed = e => ['absolute', 'fixed', 'sticky'].includes(getComputedStyle(e).position);
  for (const parent of parents) {
    if (parent.closest('.choice, .stepper, .search, .grid, .keys, [role=listbox], [data-free-layout]')) continue;
    const parts = [...parent.children].filter(e => visible(e) && !fixed(e)).map(e => [e, control(e)]).filter(([, c]) => c && visible(c) && !c.matches('textarea'));
    for (let i = 1; i < parts.length; i += 1) {
      const [[a, first], [b, second]] = [parts[i - 1], parts[i]];
      const one = box(first), two = box(second);
      const together = Math.min(box(a).bottom, box(b).bottom) - Math.max(box(a).top, box(b).top);
      if (together < Math.min(box(a).height, box(b).height) / 2 || box(b).left < box(a).right - 1) continue;
      if (Math.abs(middle(first) - middle(second)) > 1) problems.push(`not in line by ${Math.round(Math.abs(middle(first) - middle(second)))}: ${name(first)} | ${name(second)}`);
      if (first.matches(EVEN) && second.matches(EVEN) && Math.abs(one.height - two.height) > 1) problems.push(`different heights ${Math.round(one.height)} and ${Math.round(two.height)}: ${name(first)} | ${name(second)}`);
    }
  }

  // A box to tick stands next to the middle or the first line of its text.
  for (const input of scope.querySelectorAll('input:is([type=checkbox], [type=radio])')) {
    const label = input.closest('label');
    if (!label || !visible(input) || input.closest('.tile, .pick')) continue;
    const range = document.createRange(); range.selectNodeContents(label);
    const texts = [...range.getClientRects()].filter(r => r.width > 1 && r.height < 60 && !(r.left >= box(input).left - 1 && r.right <= box(input).right + 1));
    if (!texts.length) continue;
    const top = Math.min(...texts.map(r => r.top)), bottom = Math.max(...texts.map(r => r.bottom)), line = texts.find(r => r.top === top);
    const own = box(input);
    if (texts.some(r => Math.min(r.right, own.right) - Math.max(r.left, own.left) > 1 && Math.min(r.bottom, own.bottom) - Math.max(r.top, own.top) > 1)) problems.push(`a box covers its text: ${name(label)}`);
    // A switch goes below its text only if the longest word does not fit beside it.
    const words = label.matches('.switch') && label.querySelector(':scope > .text');
    if (words && box(input).top >= bottom - 1 && box(input).top - bottom < 48 && Math.abs(box(input).right - box(label).right) <= 1) {
      const before = words.style.cssText;
      words.style.cssText = 'flex: none; width: min-content';
      const needs = box(words).width;
      words.style.cssText = before;
      if (needs + parseFloat(getComputedStyle(label).columnGap) + box(input).width > box(label).width - 1) continue;
    }
    if (Math.min(Math.abs(middle(input) - (top + bottom) / 2), Math.abs(middle(input) - (line.top + line.height / 2))) > 3) problems.push(`a box is not next to its text: ${name(label)}`);
  }

  // The sign of a file whose picture is not there yet is in the middle of its place.
  for (const sign of scope.querySelectorAll('.tile .kind svg')) {
    if (!visible(sign)) continue;
    const place = box(sign.parentElement), own = box(sign);
    if (Math.abs(place.left + place.width / 2 - own.left - own.width / 2) > 1 || Math.abs(middle(sign.parentElement) - middle(sign)) > 1) problems.push(`the sign of a file is not in the middle: ${name(sign.closest('.tile'))}`);
  }

  // Nothing that can be pressed lies on top of something else that can be pressed.
  const shown = e => {
    let { left, top, right, bottom } = box(e);
    for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) {
      if (getComputedStyle(p).overflow === 'visible') continue;
      const edge = box(p); left = Math.max(left, edge.left); right = Math.min(right, edge.right); top = Math.max(top, edge.top); bottom = Math.min(bottom, edge.bottom);
    }
    return right - left > 1 && bottom - top > 1 ? { left, top, right, bottom } : null;
  };
  const floats = (e, end) => { for (let p = e; p && p !== end; p = p.parentElement) if (fixed(p)) return true; return false; };
  const common = (a, b) => { let p = a.parentElement; while (p && !p.contains(b)) p = p.parentElement; return p; };
  // A link in a text may go over two lines. Then its parts count, and not the box around them.
  const parts = e => (getComputedStyle(e).display === 'inline' ? [...e.getClientRects()] : []);
  const meet = (one, two) => Math.min(one.right, two.right) - Math.max(one.left, two.left) > 1.5 && Math.min(one.bottom, two.bottom) - Math.max(one.top, two.top) > 1.5;
  const press = [...scope.querySelectorAll('button, a[href], input:not([type=hidden]), select, textarea, summary, [role=slider]')].filter(e => visible(e) && !e.closest('.skip, .grid')).map(e => [e, shown(e)]).filter(([, b]) => b);
  for (let i = 0; i < press.length; i += 1) for (let j = i + 1; j < press.length; j += 1) {
    const [a, one] = press[i], [b, two] = press[j];
    if (!meet(one, two) || a.contains(b) || b.contains(a)) continue;
    const [split, other] = [parts(a), parts(b)];
    if ((split.length > 1 || other.length > 1) && !(split.length ? split : [one]).some(x => (other.length ? other : [two]).some(y => meet(x, y)))) continue;
    const end = common(a, b);
    if (!floats(a, end) && !floats(b, end)) problems.push(`on top of each other: ${name(a)} | ${name(b)}`);
  }
  return [...new Set(problems)];
}"""
