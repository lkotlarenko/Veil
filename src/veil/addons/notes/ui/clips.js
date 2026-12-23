/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Texts, links and code that every device sees at once.

/**
 * @typedef {{ id: number, text: string, pinned: boolean, created: number, expires: number | null }} Clip
 * @typedef {{ clips: Clip[], keep: string }} State
 */

const FEW = 4;
const LONG = 400; // Characters after which a text is folded.
const KEEP = /** @type {[string, string][]} */ ([['Until I delete them', 'Keep'], ['1 hour', '1 hour'], ['24 hours', '24 hours']]);

/** Whether a text looks like a program, a command or data. @param {string} text */
export function looksLikeCode(text) {
  const lines = text.split('\n').slice(0, 200);
  const signs = lines.filter(line => /[;{}]\s*$|^\s*(?:<\/?\w|[}\])]|import |from \w+ import|def |function |const |let |var |class |return\b|if ?\(|for ?\(|#include|\$ |[\w.-]+\s*[:=]\s*["'[{\d])/.test(line)).length;
  return signs > 0 && signs >= lines.filter(line => line.trim()).length / 3;
}

/** @param {number} seconds */
function span(seconds) {
  for (const [length, name] of /** @type {[number, string][]} */ ([[86400, 'day'], [3600, 'hour'], [60, 'minute']])) {
    const count = Math.round(seconds / length);
    if (count >= 1) return `${count} ${name}${count === 1 ? '' : 's'}`;
  }
  return '';
}

/** @param {import('../../../web/static/shell/host.js').Host} host */
export function createClips(host) {
  const { h, fill, button } = host;
  let everything = false;
  /** Texts that are shown whole. @type {Set<number>} */
  const whole = new Set();
  const area = host.textField({ label: 'A text, a link or some code', multiline: true, rows: 3, maxLength: 100_000, on: {
    keydown: (/** @type {KeyboardEvent} */ event) => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); void share(area.input.value); } },
  } });
  /** @param {string} text */
  const share = async text => {
    if (!text.trim()) { host.toast('There is no text yet.'); host.focusElement(area.input); return; }
    if (await host.attempt(async () => live.set(await host.api('share', { text })))) { area.input.value = ''; host.focusElement(area.input); }
  };
  const paste = async () => {
    let text = '';
    try { text = await navigator.clipboard.readText(); } catch {
      host.toast('This browser does not let a page read what you copied. Touch the text field and paste there.', { problem: true });
      host.focusElement(area.input);
      return;
    }
    await share(text);
  };
  const keep = h('div');
  const list = h('ul', { class: 'list notes-clips' });
  const status = h('p', { class: 'soft', role: 'status' });
  const rest = button({ label: '', onClick: () => { everything = !everything; const state = live.value(); if (state) draw(state); } });
  const clear = button({ label: 'Delete all that are not pinned', icon: 'trash', kind: 'quiet', onClick: async () => {
    if (await host.ask({ title: 'Delete all shared texts?', text: 'Pinned texts stay.', confirm: 'Delete' })) await change('unshare', { all: true });
  } });
  /** @param {string} path @param {Record<string, unknown>} data */
  const change = (path, data) => host.attempt(async () => live.set(await host.api(path, data)));

  /** @param {Clip} clip */
  const row = clip => {
    const long = clip.text.length > LONG || clip.text.split('\n').length > 8;
    const open = whole.has(clip.id);
    const link = host.webAddress(clip.text) && !/\s/.test(clip.text.trim());
    const about = clip.text.trim().replace(/\s+/g, ' ').slice(0, 40);
    const about2 = [link ? 'Link' : looksLikeCode(clip.text) ? 'Code' : 'Text', new Date(clip.created * 1000).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }),
      clip.expires && `deleted in ${span(clip.expires - Date.now() / 1000) || 'less than a minute'}`].filter(Boolean).join(' · ');
    return h('li', { data: { clip: clip.id }, class: 'notes-clip' },
      h('p', { class: `notes-text ${looksLikeCode(clip.text) && !link ? 'code' : ''} ${long && !open ? 'folded' : ''}` }, host.linked(clip.text)),
      long && button({ label: open ? 'Show less' : 'Show all', about, kind: 'quiet', onClick: () => { if (!whole.delete(clip.id)) whole.add(clip.id); const state = live.value(); if (state) draw(state); } }),
      h('div', { class: 'row row-apart' }, h('p', { class: 'soft small' }, about2), h('div', { class: 'row' },
        button({ label: 'Copy', about, icon: 'copy', onClick: () => { void host.copyText(clip.text); } }),
        button({ label: 'Keep as a note', about, icon: 'notebook-pen', iconOnly: true, kind: 'quiet', onClick: () => host.attempt(async () => { await host.api('save', { body: clip.text }); host.toast('Kept as a note.'); }) }),
        button({ label: clip.pinned ? 'Unpin' : 'Pin', about, icon: 'pin', iconOnly: true, kind: 'quiet', pressed: clip.pinned, onClick: () => change('pin', { id: clip.id, pinned: !clip.pinned }) }),
        button({ label: 'Delete', about, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => change('unshare', { id: clip.id }) }))));
  };

  /** @param {State} state */
  const draw = ({ clips, keep: now }) => {
    // The list is made again, so remember which button of which text had the focus.
    const active = document.activeElement instanceof HTMLElement && list.contains(document.activeElement) ? document.activeElement : null;
    const old = active?.closest('li');
    const at = old ? [...list.children].indexOf(old) : -1;
    const which = old && active ? [...old.querySelectorAll('button, a')].indexOf(active) : -1;
    const shown = everything ? clips : clips.slice(0, Math.max(FEW, clips.filter(clip => clip.pinned).length));
    fill(list, shown.map(row));
    if (old) {
      const same = list.querySelector(`[data-clip="${old.dataset.clip}"]`);
      const next = same || list.children[Math.min(at, list.children.length - 1)];
      host.focusElement(/** @type {HTMLElement} */ ((same && same.querySelectorAll('button, a')[which]) || next?.querySelector('button') || area.input));
    }
    fill(status, clips.length ? '' : 'Share a text here. It appears at once on every device that is logged in.');
    rest.hidden = clips.length <= FEW || (!everything && shown.length === clips.length);
    fill(rest, everything ? 'Show fewer' : `Show all ${clips.length}`);
    clear.hidden = !clips.some(clip => !clip.pinned);
    if (!keep.contains(document.activeElement)) fill(keep, host.choiceField({ label: 'Delete shared texts after', options: KEEP.map(([value, name]) => [value, name === 'Keep' ? 'Never' : name]), value: now, onChange: value => { void host.attempt(async () => { await host.saveSettings({ keep: value }); await live.reload(); }); } }));
  };
  const live = host.live(() => host.api('clips'), draw);

  return {
    load: live.reload,
    element: h('section', { class: 'card stack fill' }, h('h2', {}, 'On all your devices'), area.element,
      h('div', { class: 'row' }, button({ label: 'Share', icon: 'send', kind: 'primary', onClick: () => share(area.input.value) }), button({ label: 'Paste and share', icon: 'clipboard-paste', onClick: paste })),
      status, list, h('div', { class: 'row' }, rest, clear), h('details', {}, h('summary', {}, 'Delete by itself'), keep)),
  };
}
