/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All calendars: their colours, dates of other tools, files, and calendars elsewhere.

import { describeEvery, forms } from './connect.js';
import { some } from './parts.js';

/**
 * @typedef {import('./parts.js').Host} Host
 * @typedef {import('./parts.js').Calendar} Calendar
 * @typedef {{ id: number, kind: 'ics' | 'dav', name: string, host: string, user: string, home: boolean, every: number, problem: string, stopped: boolean, synced: number, waiting: number, job: string }} Connection
 * @typedef {{ source: string, feed: string, name: string, icon: string, label: string, help: string, colour: string }} Overlay
 * @typedef {{ today: string, calendars: Calendar[], connections: Connection[], overlays: Overlay[], colours: string[] }} State
 */

/** @param {Host} host */
export function createCalendars(host) {
  const { h, fill, button, icon } = host;
  const element = h('div', { class: 'stack fill' });

  /** The first colour that nothing has yet. @param {State} state */
  const freeColour = state => state.colours.find(colour => ![...state.calendars, ...state.overlays].some(item => item.colour === colour)) || 'blue';

  /** @param {{ title: string, name?: string, colour: string, remind?: boolean, own?: boolean }} options @param {(data: Record<string, unknown>) => Promise<unknown>} save @param {...import('../../../web/static/kit/dom.js').Child} more */
  const askLook = async ({ title, name, colour, remind, own = true }, save, ...more) => {
    const field = name === undefined ? null : host.textField({ label: 'Name', value: name, maxLength: 100, first: true, autocapitalize: 'sentences' });
    const tint = host.colourField({ label: 'Colour', value: colour });
    const bell = remind === undefined ? null : host.switchField({ label: 'Remind me of its events', help: own ? '' : 'Only of events that have a reminder where they come from.', checked: remind });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const dialog = host.openDialog({ title, content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {SubmitEvent} */ event) => {
      event.preventDefault();
      try { await save({ ...(field ? { name: field.input.value } : {}), colour: tint.read(), ...(bell ? { remind: bell.input.checked } : {}) }); dialog.close(); await live.reload(); } catch (error) { fill(problem, host.explain(error)); }
    } } }, field?.element, tint.element, bell?.element, problem, h('div', { class: 'dialog-actions' }, ...more, button({ label: 'Save', type: 'submit', kind: 'primary' })))] });
    dialog.body.classList.add('fill');
    await dialog.closed;
  };
  /** @param {Calendar} calendar */
  const change = calendar => askLook({ title: calendar.name, name: calendar.name, colour: calendar.colour, remind: calendar.remind, own: calendar.kind === 'local' }, data => host.api('calendar', { id: calendar.id, ...data }));
  /** @param {Calendar} calendar */
  const more = async calendar => {
    const chosen = await host.choose(calendar.name, [{ value: 'change', label: 'Name, colour and reminders', icon: 'pencil' }, { value: 'file', label: 'Save as file', icon: 'download', note: 'An .ics file that every calendar can read' },
      ...(calendar.kind === 'local' ? [{ value: 'remove', label: 'Delete', icon: 'trash', danger: true }] : [])]);
    if (chosen === 'change') await change(calendar);
    if (chosen === 'file') await host.attempt(async () => {
      const file = await host.api(`export?calendar=${calendar.id}`);
      await host.shareFile({ name: file.name, kind: 'calendar', content: new Blob([file.text], { type: 'text/calendar' }) });
    });
    if (chosen === 'remove' && await host.ask({ title: `Delete “${calendar.name}”?`, text: `${calendar.count ? `Its ${some(calendar.count, 'event')} will be deleted, too. ` : ''}This cannot be undone.`, confirm: 'Delete' })) {
      if (await host.attempt(() => host.api('calendar/remove', { id: calendar.id }))) await live.reload();
    }
  };
  /** A switch with a dot in the colour, and a button for more. @param {string} label @param {string} note @param {string} colour @param {boolean} on @param {(on: boolean) => Promise<unknown>} change @param {import('../../../web/static/kit/dom.js').Child} act */
  const row = (label, note, colour, on, change, act) => {
    const field = host.switchField({ label, help: note, checked: on, onChange: async next => { if (!await host.attempt(() => change(next))) field.input.checked = !next; else await live.reload(); } });
    return h('li', { class: colour ? `tag-${colour}` : '' }, h('span', { class: 'dot' }), field.element, act);
  };

  // --- Files ---
  /** @param {import('../../../web/static/components/send-to.js').InputFile[]} [files] */
  const importFile = async files => {
    const { calendars } = /** @type {State} */ (live.value() || await host.api('state'));
    let into = 0;
    const problem = h('p', { class: 'problem', role: 'alert' });
    const name = h('span', { class: 'any-name' }, 'A new calendar');
    const pick = h('button', { type: 'button', class: 'button when-field', 'aria-label': 'Where the events go', on: { click: async () => {
      const chosen = await host.choose('Where the events go', [{ value: 0, label: 'A new calendar', icon: 'plus' }, ...calendars.filter(item => item.kind === 'local').map(item => ({ value: item.id, label: item.name, sign: h('span', { class: `dot tag-${item.colour}` }) }))], into);
      if (chosen === undefined) return;
      into = chosen;
      fill(name, calendars.find(item => item.id === into)?.name || 'A new calendar');
    } } }, icon('calendar-days'), name);
    const go = button({ label: 'Add', icon: 'upload', kind: 'primary', disabled: true, onClick: async () => {
      go.disabled = true;
      fill(problem);
      try {
        const card = host.jobCard((await host.api('import', { files: field.files().map(file => file.ref), calendar: into })).job, job => {
          if (job.state !== 'succeeded') return host.jobProblem(job, { label: 'Close', run: () => dialog.close() });
          const result = /** @type {any} */ (job.result);
          return [h('h2', { class: 'row' }, icon('circle-check'), `${some(result.events, 'event')} added`), h('p', { class: 'any-name' }, `They are in “${result.name}”.`), result.left > 0 && h('p', { class: 'soft' }, `${some(result.left, 'entry was', 'entries were')} left out, because Veil only knows events.`),
            h('div', { class: 'dialog-actions' }, button({ label: 'Done', kind: 'primary', onClick: () => dialog.close() }))];
        });
        card.element.classList.remove('card');
        fill(dialog.body, card.element);
        stop = card.stop;
      } catch (error) { fill(problem, host.explain(error)); go.disabled = false; }
    } });
    const field = host.fileField({ kinds: ['calendar'], most: 1, changed: chosen => { go.disabled = !chosen.length; } });
    let stop = () => {};
    const dialog = host.openDialog({ title: 'Add a calendar file', content: [h('p', { class: 'soft' }, 'Choose a file whose name ends with .ics. Every calendar program can save one.'), field.element, h('div', { class: 'field' }, h('span', { class: 'label' }, 'Where the events go'), pick), problem, h('div', { class: 'dialog-actions' }, go)] });
    dialog.body.classList.add('fill');
    void field.load();
    if (files) field.set(files.slice(0, 1));
    await dialog.closed;
    stop();
    await live.reload();
  };

  // --- Elsewhere ---
  /** @param {Connection} connection */
  const update = connection => host.attempt(async () => { await host.api('update', { id: connection.id }); await live.reload(); });
  const { askEvery, askPassword } = forms(host);
  /** @param {Connection} connection */
  const connectionMore = async connection => {
    const chosen = await host.choose(connection.name || connection.host, [{ value: 'every', label: 'When to update', icon: 'clock', note: describeEvery(connection.every) }, ...(connection.kind === 'dav' ? [{ value: 'password', label: 'New password', icon: 'lock' }] : []),
      { value: 'remove', label: 'Remove', icon: 'trash', danger: true, note: 'Everything stays at the service' }]);
    if (chosen === 'every') { const every = await askEvery(connection.every); if (every !== undefined) await host.attempt(() => host.api('connection', { id: connection.id, every })); }
    if (chosen === 'password') await askPassword(password => host.api('connection', { id: connection.id, password }));
    if (chosen === 'remove') {
      const lost = connection.waiting ? ` ${some(connection.waiting, 'change was', 'changes were')} not sent yet and will be lost.` : '';
      if (await host.ask({ title: 'Remove this connection?', text: `Its calendars disappear from Veil. At ${connection.host}, nothing changes.${lost}`, confirm: 'Remove' })) await host.attempt(() => host.api('connection/remove', { id: connection.id }));
    }
    if (chosen) await live.reload();
  };
  /** @param {Connection} connection */
  const connectionRow = connection => h('li', { class: 'ca-connection' }, icon(connection.kind === 'dav' ? 'server' : 'link'), h('div', { class: 'grow stack stack-none' }, h('strong', { class: 'any-name' }, connection.name || connection.host),
    h('span', { class: 'soft small any-name' }, [connection.name && connection.host, connection.user, describeEvery(connection.every)].filter(Boolean).join(' · ')),
    h('span', { class: 'soft small', role: 'status' }, connection.job ? 'Updating…' : connection.synced ? `Up to date since ${new Date(connection.synced * 1000).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}` : 'Not updated yet'),
    connection.waiting > 0 && !connection.job && h('span', { class: 'small' }, `${some(connection.waiting, 'change waits', 'changes wait')} to be sent.`), connection.problem && h('span', { class: 'problem small' }, connection.problem)),
  h('span', { class: 'row ca-act' }, button({ label: 'Update now', icon: 'refresh-cw', about: connection.name || connection.host, disabled: !!connection.job, onClick: () => { void update(connection); } }), button({ label: 'More', icon: 'ellipsis', iconOnly: true, about: connection.name || connection.host, onClick: () => { void connectionMore(connection); } })));

  /** @param {string} title @param {string} text @param {...import('../../../web/static/kit/dom.js').Child} parts */
  const part = (title, text, ...parts) => h('section', { class: 'card stack fill' }, h('h2', {}, title), text && h('p', { class: 'soft' }, text), ...parts);
  const live = host.live(async () => /** @type {State} */ (await host.api('state')), state => {
    const focused = document.activeElement instanceof HTMLElement && element.contains(document.activeElement) ? document.activeElement.getAttribute('aria-label') || '' : '';
    fill(element,
      part('Calendars', 'Switch off what you do not want to see at the moment.',
        h('ul', { class: 'list ca-calendars' }, state.calendars.map(calendar => row(calendar.name, [some(calendar.count || 0, 'event'), calendar.writable ? '' : 'only to read', state.connections.find(item => item.id === calendar.source)?.host].filter(Boolean).join(' · '), calendar.colour, calendar.shown,
          shown => host.api('calendar', { id: calendar.id, shown }), button({ label: 'More', icon: 'ellipsis', iconOnly: true, kind: 'quiet', about: calendar.name, onClick: () => { void more(calendar); } })))),
        h('div', { class: 'row' }, button({ label: 'New calendar', icon: 'plus', onClick: () => askLook({ title: 'New calendar', name: '', colour: freeColour(state) }, data => host.api('calendar', data)) }), button({ label: 'Add a file', icon: 'upload', onClick: () => { void importFile(); } }))),
      state.overlays.length > 0 && part('Dates of your tools', 'Veil can show these in the calendar. They stay where they are.', h('ul', { class: 'list ca-calendars' }, state.overlays.map(overlay => row(`${overlay.name}: ${overlay.label}`, overlay.help, overlay.colour, !!overlay.colour,
        on => host.api('overlay', { source: overlay.source, feed: overlay.feed, colour: on ? freeColour(state) : '' }), !!overlay.colour && button({ label: 'Colour', icon: 'palette', iconOnly: true, kind: 'quiet', about: `${overlay.name}: ${overlay.label}`, onClick: () => askLook({ title: overlay.label, colour: overlay.colour }, data => host.api('overlay', { source: overlay.source, feed: overlay.feed, ...data })) }))))),
      part('Calendars elsewhere', 'Connect a calendar of a service or of your own server. Passwords are kept encrypted and are never shown again.', state.connections.length > 0 && h('ul', { class: 'list' }, state.connections.map(connectionRow)),
        h('div', { class: 'row' }, button({ label: 'Connect an account', icon: 'server', onClick: () => host.go('connect/dav') }), button({ label: 'Follow an address', icon: 'link', onClick: () => host.go('connect/ics') }))));
    const place = focused && element.querySelector(`[aria-label="${CSS.escape(focused)}"]`);
    if (place instanceof HTMLElement && !document.querySelector('dialog[open]')) host.focusElement(place);
  });
  return { element, importFile, show: () => { if (!live.value()) host.showLoading(element); return live.reload(); } };
}
