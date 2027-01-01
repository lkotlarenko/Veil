/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One chat: what was said, and the field for the next question.

import { many, t } from '../../kit/i18n.js';
import { agree, chooseModel, firstModel, modelOf } from './choice.js';
import { isOn } from './agent-settings.js';
import { createReady } from './power.js';
import { createMessage, fileChip, stageText } from './message.js';
import { portrait } from './character.js';
import { openInstructions } from './instructions.js';
import { createSettings } from './settings.js';
import { chooseWeb } from './sources.js';
import { createAloud } from './aloud.js';
import { openLive } from './live.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').Chat} Chat @typedef {import('./types.js').News} News @typedef {import('./types.js').Attached} Attached @typedef {import('./types.js').Overview} Overview @typedef {import('./types.js').Message} Message */
/** @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile */

const KINDS = ['image', 'text', 'code', 'document', 'table', 'subtitle', 'book'];
const NEAR = 160; // Pixels. Whoever reads the end of a chat follows it, and nobody else is moved.

/**
 * @param {Host} host
 * @param {{ about: () => Overview, refresh: () => Promise<unknown>, opened: (id: number) => void, person: (who: import('./types.js').Person) => void, people: () => void }} place ``refresh`` loads the overview again, ``person`` shows what can be done with a character, and ``people`` shows all of them
 */
export function createTalk(host, { about, refresh, opened, person, people }) {
  const { h, fill, icon, button } = host;
  /** @type {Chat | null} */
  let chat = null;
  /** What a new chat begins with. */
  const fresh = { model: '', prompt: '', preset: '', options: /** @type {import('./types.js').Options} */ ({}), agent: /** @type {import('./types.js').AgentChoice} */ ({}), folder: /** @type {number | null} */ (null) };
  /** @type {Attached[]} */
  let files = [];
  /** Whether somebody is preparing a new chat. */
  let preparing = false;
  let reading = 0;
  let sending = false;
  let asking = false;
  let run = 0;
  /** @type {ReturnType<typeof createMessage>[]} */
  let messages = [];
  /** News of answers that are not shown yet: a quick model is done before Veil has told this page that it began. @type {Map<number, string>} */
  const early = new Map();
  /** Answers that are complete. The reply to a question can arrive later than that, and would show its answer as unfinished for ever. @type {Set<number>} */
  const ended = new Set();
  const aloud = createAloud(host);
  /** Who wants to know what an answer says so far, such as Live Mode. @type {Set<(one: { message: Message, text: string }) => void>} */
  const listeners = new Set();

  /** Buttons of the workspace around this chat. */
  const before = h('div', { class: 'row chat-tools' });
  const after = h('div', { class: 'row chat-tools' });
  const title = h('h1', { class: 'any-name', tabIndex: -1 });
  const model = button({ label: '', kind: 'quiet', onClick: () => { void pickModel(); } });
  model.classList.add('chat-model');
  const more = button({ label: t('More for this chat'), icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void menu(); } });
  const rules = button({ label: t('Instructions'), kind: 'quiet', onClick: () => { void instruct(); } });
  rules.classList.add('chat-rules');
  const who = h('button', { type: 'button', class: 'button quiet icon-only chat-with', hidden: true, on: { click: () => { if (chat?.character) person(chat.character); } } });
  const list = h('ol', { class: 'chat-messages' });
  const empty = h('div', {});
  const status = h('p', { class: 'soft small chat-status', role: 'status' });
  const chips = h('ul', { class: 'chat-files', hidden: true });
  const field = h('textarea', { class: 'input chat-field', rows: 1, maxLength: 400000, placeholder: t('Ask something'), 'aria-label': t('Your question'), autocomplete: 'off', dir: 'auto', data: { first: '' }, on: {
    input: () => grow(),
    keydown: (/** @type {KeyboardEvent} */ event) => {
      // On a phone, the key makes a new line, because there is a button for sending right above it.
      if (event.key !== 'Enter' || event.shiftKey || event.isComposing || !matchMedia('(pointer: fine)').matches) return;
      event.preventDefault();
      void send();
    },
  } });
  const agent = button({ label: t('Agent'), icon: 'bot', kind: 'quiet', pressed: false, onClick: () => { void settings.switchAgent(); } });
  agent.classList.add('chat-agent');
  const web = button({ label: t('Web'), icon: 'globe', kind: 'quiet', pressed: false, onClick: () => { void switchWeb(); } });
  web.hidden = true;
  web.classList.add('chat-web');
  fill(web, icon('globe'), h('span', {}, t('Web')));
  /** Who offers tools. Veil only tells it when an agent works here. @type {import('./types.js').Source[]} */
  let sources = [];
  const attach = button({ label: t('Attach files'), icon: 'paperclip', iconOnly: true, kind: 'quiet', onClick: () => { void chooseFiles(); } });
  const go = button({ label: t('Send'), icon: 'arrow-up', iconOnly: true, kind: 'primary', type: 'submit' });
  const stop = button({ label: t('Stop'), icon: 'square', iconOnly: true, kind: 'primary', onClick: () => { const now = writing(); if (now) void host.attempt(() => host.api('stop', { id: now.message.id })); } });
  const live = button({ label: t('Talk live'), icon: 'audio-lines', iconOnly: true, kind: 'quiet', onClick: () => {
    aloud.stop();
    if (!modelOf(choice().model, about().models)) { void pickModel(); return; }
    const { name } = chat?.character || modelOf(choice().model, about().models) || { name: '' };
    void openLive(host, {
      name, who: chat?.character || null,
      ask: text => ask(chat ? { chat: chat.id, text, files: [], live: true } : { ...fresh, text, files: [], live: true }),
      stop: async () => { const now = writing(); if (now) await host.api('stop', { id: now.message.id }); },
      follow: listen => { listeners.add(listen); return () => listeners.delete(listen); },
      tell: spoken,
    });
  } });
  const ready = createReady(host, refresh);
  const form = h('form', { class: 'chat-form', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void send(); } } }, chips, field, h('div', { class: 'chat-line' }, attach, host.speakButton(field), agent, web, model, h('span', { class: 'grow' }), live, go, stop));
  const element = h('div', { class: 'chat-talk' },
    h('div', { class: 'chat-head' }, before, who, title, rules, more, after),
    h('div', { class: 'chat-body' }, empty, list), h('div', { class: 'chat-foot' }, status, form, ready.element));

  /** Ways to begin, for somebody who does not know yet what this is good for. The last one needs an agent. @returns {[string, string, string, boolean?][]} */
  const starts = () => [
    [t('Explain something'), 'lightbulb', `${t('Explain in simple words:')} `], [t('Improve a text'), 'pencil', `${t('Improve this text, and keep its meaning:')}\n\n`],
    [t('Make a plan'), 'list-checks', `${t('Make a simple plan for:')} `], [t('Learn with cards'), 'layers', `${t('Make a table with ten questions and answers about:')} `],
    [t('Help with Veil'), 'compass', `${t('In Veil, how do I')} `, true],
  ];
  const scroller = () => document.scrollingElement || document.documentElement;
  const atEnd = () => { const box = scroller(); return box.scrollHeight - box.scrollTop - box.clientHeight < NEAR; };
  const toEnd = () => { const box = scroller(); box.scrollTop = box.scrollHeight; };
  const grow = () => { field.style.height = 'auto'; field.style.height = `${Math.min(field.scrollHeight + 2, innerHeight * 0.4)}px`; };
  const writing = () => messages.find(one => one.message.state === 'writing');
  const choice = () => chat || fresh;

  const head = () => {
    const now = choice();
    const found = modelOf(now.model, about().models);
    title.textContent = chat ? chat.title : t('New chat');
    model.hidden = false;
    fill(model, icon(found?.icon || 'brain'), h('span', { class: 'cut' }, found ? found.name : t('Choose a model')), icon('chevron-down'));
    model.setAttribute('aria-label', found ? t`Model: ${found.name}` : t('Choose a model'));
    more.hidden = !chat;
    rules.hidden = false;
    fill(rules, icon('scroll-text'), h('span', {}, t('Instructions')));
    rules.setAttribute('aria-label', now.preset ? t`Instructions: ${now.preset}` : now.prompt ? t('Instructions of this chat') : t('Instructions'));
    rules.toggleAttribute('data-some', !!now.prompt);
    who.hidden = !chat?.character;
    if (chat?.character) { fill(who, portrait(host, chat.character)); who.setAttribute('aria-label', t`What you can do with ${chat.character.name}`); who.title = chat.character.name; }
    const count = sources.filter(source => isOn(source, now.agent)).reduce((sum, source) => sum + source.tools.length, 0);
    agent.setAttribute('aria-pressed', String(!!now.agent.on));
    agent.setAttribute('aria-label', now.agent.on && count > 0 ? many(count, 'Agent, {n} tool', 'Agent, {n} tools') : t('Agent'));
    fill(agent, icon('bot'), h('span', {}, t('Agent')), now.agent.on && count > 0 && h('span', { class: 'agent-badge small' }, many(count, '{n} tool', '{n} tools')));
    if (now.agent.on && !sources.length && !asking) { asking = true; void host.api('tools').then(found => { ({ sources } = found); head(); }).catch(() => {}).finally(() => { asking = false; }); }
    const places = host.pageOf('seek', 'engines');
    const searches = now.agent.on ? !!now.agent.tools?.['~web'] : !!now.options.web;
    web.hidden = !about().web && !places;
    web.setAttribute('aria-pressed', String(about().web && searches));
    web.setAttribute('aria-label', !about().web || !searches ? t('Search the web') : now.options.web === 'auto' && !now.agent.on ? t('Search the web if it helps') : t('Search the web: on'));
    settings.show(now, !!chat);
    const loaded = about().ready;
    ready.show(loaded && loaded.id === now.model ? loaded : null, messages.findLast(one => one.message.facts.speed && one.message.facts.helped)?.message.facts.speed || 0);
  };
  const buttons = () => {
    const busy = !!writing();
    go.hidden = busy;
    stop.hidden = !busy;
    live.disabled = busy || sending;
    go.disabled = sending || reading > 0;
  };
  const drawFiles = () => {
    fill(chips, files.map(file => fileChip(host, file, () => { files = files.filter(one => one !== file); drawFiles(); attach.focus(); })), reading > 0 && h('li', { class: 'chat-file' }, h('span', { class: 'spinner' }), t('Reading the files…')));
    chips.hidden = !files.length && !reading;
    buttons();
  };
  const drawEmpty = () => {
    const { models } = about();
    empty.hidden = messages.length > 0;
    element.dataset.empty = String(!empty.hidden);
    if (empty.hidden) { form.hidden = false; return; }
    fill(empty, models.length
      ? h('div', { class: 'chat-hello' }, h('h2', {}, t('What would you like to know?')), h('div', { class: 'chat-starts' }, starts().map(([name, sign, begin, helper]) => h('button', { type: 'button', class: 'button', on: { click: () => { if (helper) { fresh.agent = { ...fresh.agent, on: true }; head(); } field.value = begin; grow(); field.focus(); field.setSelectionRange(begin.length, begin.length); } } }, icon(sign), name)), button({ label: t('Talk to a character'), icon: 'drama', onClick: people })))
      : host.emptyState({ icon: 'brain', title: t('Chat needs a model first'), text: host.isOwner ? t('A model is a file with everything that it learned. It runs on this computer, and nothing that you write leaves it.') : t('The owner of this Veil can set one up.'), action: host.isOwner ? { label: t('Show models'), icon: 'brain', run: () => host.go('models') } : undefined }));
    form.hidden = !models.length;
  };

  /** Draw everything again, but keep the place where somebody reads. @param {Chat | null} next @param {boolean} [end] go to the end */
  const draw = (next, end = false) => {
    const follow = end || atEnd();
    const focused = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const inside = focused?.closest('[data-message]');
    const at = inside ? [.../** @type {NodeListOf<HTMLElement>} */ (inside.querySelectorAll('button, a, summary'))].indexOf(/** @type {HTMLElement} */ (focused)) : -1;
    const open = new Set(messages.filter(one => /** @type {HTMLDetailsElement | null} */ (one.element.querySelector(':scope > details'))?.open).map(one => one.message.id));
    messages.forEach(one => one.end());
    chat = next;
    messages = (next?.messages || []).map((message, index, all) => createMessage(host, message, {
      again: () => { void ask({ again: message.id }); },
      edit: () => edit(message, all[index - 1]?.id || null),
      send: () => { void host.shareFile({ name: `${next?.title || t('Answer')}.md`, kind: 'text', content: new Blob([message.text], { type: 'text/markdown' }) }); },
      cards: about().keepers.length ? () => { void makeCards(message); } : null,
      // A quick model may be done before the answer to this arrives, so the newest state is asked for.
      decide: async steps => { const found = await host.api('decide', { id: message.id, steps }); if (chat?.id === found.chat.id) await load(found.chat.id, true); },
      turn: to => { void change({ leaf: to }); },
      aloud,
      settle: ['key', 'credit', 'model', 'no_model', 'no_service', 'blind'].includes(message.facts.code || '') ? () => { void pickModel(); } : null,
    }, next?.character || null));
    fill(list, messages.map(one => one.element));
    aloud.only(messages.map(one => one.message.id));
    spoken();
    for (const one of messages) if (open.has(one.message.id)) { const details = /** @type {HTMLDetailsElement | null} */ (one.element.querySelector(':scope > details')); if (details) details.open = true; }
    head();
    drawEmpty();
    buttons();
    const now = writing();
    fill(status, now ? stageText(now.message.stage || '', now.message.share) : '');
    if (inside) { const again = list.querySelector(`[data-message="${/** @type {HTMLElement} */ (inside).dataset.message}"]`); /** @type {HTMLElement | undefined} */ ([...again?.querySelectorAll('button, a, summary') || []][at] || again?.querySelector('button'))?.focus({ preventScroll: true }); }
    if (follow && messages.length) toEnd();
    if (now && early.has(now.message.id)) { const ended = early.get(now.message.id) === 'end'; early.clear(); if (ended && next) void load(next.id).catch(() => {}); else catchUp(now); }
  };
  /** Tell whoever listens what the newest answer says now. */
  const spoken = () => {
    const one = messages.at(-1);
    if (!one || one.message.role === 'user') return;
    const ended = !['writing', 'waiting'].includes(one.message.state);
    if (aloud.reading === one.message.id) aloud.grow(one.message.id, one.text, ended);
    listeners.forEach(listen => listen({ message: one.message, text: one.text }));
  };
  /** Get all of an answer that is being written. @param {ReturnType<typeof createMessage>} one */
  const catchUp = one => {
    void host.api(`writing?${new URLSearchParams({ id: String(one.message.id) })}`).then(found => { if (found.now) { one.set(found.now); spoken(); } else if (chat) void load(chat.id).catch(() => {}); }).catch(() => {});
  };

  /** @param {number} id @param {boolean} [end] */
  const load = async (id, end = false) => {
    run += 1;
    const mine = run;
    const found = await host.api(`one?${new URLSearchParams({ id: String(id) })}`);
    if (mine === run) draw(found.chat, end);
  };

  /** Ask, and agree to a cloud first if that is needed. @param {Record<string, unknown>} data @returns {Promise<number>} the new answer, or 0 */
  const ask = async data => {
    if (sending) return 0;
    sending = true;
    buttons();
    try {
      for (let tries = 0; ; tries += 1) {
        try {
          const found = await host.api('ask', data);
          run += 1;
          const begun = !chat;
          draw(found.chat, true);
          if (ended.has(found.message)) void load(found.chat.id).catch(() => {});
          if (host.addon.values.read_aloud && !data.live) { await aloud.follow(found.message, found.chat.character); spoken(); }
          if (begun) { preparing = false; opened(found.chat.id); }
          return found.message;
        } catch (error) {
          const { code } = /** @type {{ code?: string }} */ (error);
          if (code === 'agree' && !tries) { if (await agree(host, choice().model, about().models)) continue; return 0; }
          if (code === 'no_model') { host.toast(host.explain(error), { problem: true }); void pickModel(); return 0; }
          throw error;
        }
      }
    } catch (error) { host.toast(host.explain(error), { problem: true }); return 0; } finally { sending = false; buttons(); }
  };
  const send = async () => {
    const text = field.value.trim();
    if (writing() || reading || (!text && !files.length)) { field.focus(); return; }
    const data = { text, files: files.map(({ id }) => id) };
    if (await ask(chat ? { ...data, chat: chat.id } : { ...data, ...fresh })) { field.value = ''; files = []; grow(); drawFiles(); toEnd(); }
    if (matchMedia('(pointer: fine)').matches) field.focus();
  };

  /** Change a question, which makes a new branch, or the words of an answer. @param {Message} message @param {number | null} before */
  const edit = (message, before) => {
    const shown = messages.find(one => one.message.id === message.id);
    if (!shown || !chat) return;
    const mine = message.role === 'user';
    const text = host.textField({ label: mine ? t('Change the question') : t('Change the answer'), help: mine ? t('The old question stays with its answer. You switch between both with the arrows.') : '', multiline: true, rows: Math.min(16, message.text.split('\n').length + 1), maxLength: 400000, value: message.text, spellcheck: true, autocapitalize: 'sentences' });
    const back = () => { shown.replace(null); /** @type {HTMLElement | null} */ (shown.element.querySelector('.chat-does button'))?.focus(); };
    const { id } = chat;
    shown.replace(h('form', { class: 'stack fill', on: { submit: async (/** @type {Event} */ event) => {
      event.preventDefault();
      if (mine) await ask({ chat: id, after: before, text: text.input.value, files: message.files.map(file => file.id) });
      else await host.attempt(async () => { draw((await host.api('edit', { id: message.id, text: text.input.value })).chat); });
    }, keydown: (/** @type {KeyboardEvent} */ event) => { if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); back(); } } } },
    text.element, h('div', { class: 'row' }, button({ label: mine ? t('Ask again') : t('Save'), type: 'submit', kind: 'primary' }), button({ label: t('Cancel'), onClick: back }))));
    text.input.focus();
  };

  /** @param {Message} message */
  const makeCards = async message => {
    const { keepers } = about();
    await host.attempt(async () => {
      const { count, first } = await host.api('cards', { id: message.id });
      const keeper = keepers.length === 1 ? keepers[0].id : await host.choose(t('Where should the cards go?'), keepers.map(one => ({ value: one.id, label: one.name })));
      if (!keeper) return;
      await host.askText({ title: many(count, 'Make {n} card', 'Make {n} cards'), label: t('Name of the deck'), value: (chat?.title || '').slice(0, 60), confirm: t('Make cards'), maxLength: 60, help: t`The first card asks: ${first}` }, async deck => {
        const { added, changed } = await host.api('cards', { id: message.id, keeper, deck });
        host.toast(added || changed ? many(added + changed, '{n} card is ready.', '{n} cards are ready.') : t('These cards are already there.'));
      });
    });
  };

  // --- What belongs to the whole chat ---

  /** @param {Record<string, unknown>} values */
  const change = async values => {
    const id = chat?.id;
    if (!id) return;
    await host.attempt(async () => { const found = await host.api('change', { id, ...values }); if (chat?.id === id) { run += 1; draw(found.chat); } });
  };
  const pickModel = async () => {
    const chosen = await chooseModel(host, about().models, choice().model);
    if (!chosen) return;
    if (modelOf(chosen, about().models)?.where === 'cloud' && !(await allowed(chosen))) return;
    if (chat) await change({ model: chosen }); else { fresh.model = chosen; head(); }
  };
  /** @param {string} id */
  const allowed = async id => {
    const { services } = await host.api('models');
    const mine = services.find((/** @type {{ id: string, allowed: boolean }} */ one) => `service:${one.id}` === id.split('/')[0]);
    return mine?.allowed || agree(host, id, about().models);
  };
  /** What belongs to this chat only, also before its first question. @param {Record<string, unknown>} values */
  const keep = async values => {
    if (!chat) { Object.assign(fresh, values); head(); return; }
    const { id } = chat;
    const found = await host.api('change', { id, ...values });
    if (chat?.id === id) draw(found.chat);
  };
  const settings = createSettings(host, { about, refresh, pickModel: () => { void pickModel(); }, sources: () => sources, forgetSites: () => (chat ? host.api('sites', { id: chat.id }) : undefined), save: keep });
  /** An agent has a tool for it. For everybody else, Veil searches before the model answers. */
  const switchWeb = async () => {
    const page = host.pageOf('seek', 'engines');
    if (!about().web) {
      if (page && await host.ask({ title: t('Whom should Veil ask?'), text: t('Choose the search engines first. Then chats can use them.'), confirm: page.title })) location.hash = page.href;
      return;
    }
    const now = choice();
    if (now.agent.on) { await host.attempt(() => keep({ agent: { ...now.agent, tools: { ...now.agent.tools, '~web': !now.agent.tools?.['~web'] } } })); return; }
    const chosen = await chooseWeb(host, now.options.web || '');
    if (chosen === undefined) return;
    const options = { ...now.options };
    if (chosen === 'auto' || chosen === 'always') options.web = chosen; else delete options.web;
    await host.attempt(() => keep({ options }));
  };
  const instruct = () => { const { prompt, preset } = choice(); return openInstructions(host, { about, refresh, current: { prompt, preset }, character: chat?.character?.name, save: keep }); };
  /** The whole branch as a text. */
  const written = () => [`# ${chat?.title}`, ...(chat?.messages || []).map(one => `## ${one.role === 'user' ? t('You') : chat?.character?.name || one.model || t('Answer')}\n\n${[...one.files.map(file => `*${file.name}*`), one.text].join('\n\n')}`)].join('\n\n') + '\n';
  const menu = async () => {
    if (!chat) return;
    const { id, pinned, folder } = chat;
    const chosen = await host.choose(chat.title, [
      { value: 'rules', label: t('Instructions for this chat'), icon: 'scroll-text' },
      { value: 'name', label: t('Rename'), icon: 'pencil' },
      { value: 'pin', label: pinned ? t('Do not keep on top') : t('Keep on top'), icon: 'pin' },
      { value: 'folder', label: t('Put into a folder'), icon: 'folder' },
      { value: 'export', label: t('Save or send the whole chat'), icon: 'download' },
      { value: 'delete', label: t('Delete'), icon: 'trash', danger: true },
    ]);
    if (chosen === 'rules') await instruct();
    if (chosen === 'name') await host.askText({ title: t('Rename the chat'), label: t('Name'), value: chat.title, confirm: t('Save'), maxLength: 120 }, async name => { draw((await host.api('change', { id, title: name })).chat); });
    if (chosen === 'pin') await change({ pinned: !pinned });
    if (chosen === 'folder') await putAway(id, folder);
    if (chosen === 'export') await host.shareFile({ name: `${chat.title}.md`, kind: 'text', content: new Blob([written()], { type: 'text/markdown' }) });
    if (chosen === 'delete' && await host.ask({ title: t`Delete “${chat.title}”?`, text: t('All questions and answers in it are gone for good.'), confirm: t('Delete') }) && await host.attempt(() => host.api('remove', { ids: [id] }))) host.go('');
  };
  /** @param {number} id @param {number | null} folder */
  const putAway = async (id, folder) => {
    const chosen = await host.choose(t('Put into a folder'), [
      { value: 0, label: t('No folder'), icon: 'message-circle' }, ...about().folders.map(one => ({ value: one.id, label: one.name, icon: 'folder' })),
      { value: -1, label: t('New folder'), icon: 'folder-plus' },
    ], folder || 0);
    if (chosen === -1) await host.askText({ title: t('New folder'), label: t('Name'), confirm: t('Create'), maxLength: 60 }, async name => { const made = await host.api('folder', { name }); await host.api('change', { id, folder: made.id }); await refresh(); });
    else if (chosen !== undefined) await change({ folder: chosen || null });
  };

  // --- Files ---

  const chooseFiles = async () => {
    /** @type {InputFile[]} */
    let chosen = [];
    const take = button({ label: t('Attach'), kind: 'primary', disabled: true, onClick: () => { dialog.close(); void read(chosen); } });
    const picker = host.fileField({ kinds: KINDS, endings: ['.pdf'], most: about().most_files, changed: next => { chosen = next; take.disabled = !next.length || picker.busy(); } });
    const dialog = host.openDialog({ title: t('Attach files'), content: [h('p', { class: 'soft' }, t('Pictures, PDFs, documents, tables, subtitles, texts and code. Veil reads the words, and only keeps those.')), picker.element], foot: [take] });
    dialog.body.classList.add('fill');
    await dialog.closed;
    field.focus();
  };
  /** @param {InputFile[]} chosen */
  const read = async chosen => {
    if (!chosen.length) return;
    reading += 1;
    drawFiles();
    const done = () => { reading -= 1; drawFiles(); };
    const good = await host.attempt(async () => {
      const { job } = await host.api('attach', { files: chosen.map(({ ref }) => ref) });
      const end = host.watchJob(job, now => {
        if (!['succeeded', 'failed', 'cancelled'].includes(now.state)) return;
        end();
        if (now.state === 'succeeded') files = [...files, .../** @type {{ files: Attached[] }} */ (/** @type {unknown} */ (now.result)).files].slice(0, about().most_files);
        else host.toast(now.error || t('The files could not be read.'), { problem: true });
        done();
      });
    });
    if (!good) done();
  };

  stop.hidden = rules.hidden = more.hidden = model.hidden = form.hidden = before.hidden = after.hidden = true; // Until Veil has answered.
  grow();
  return {
    element, settings: settings.element, before, after,
    /** Show a chat, or begin a new one. @param {number | null} id @param {number | null} [folder] */
    open: async (id, folder = null) => {
      if (id && chat?.id === id) { await load(id); return; }
      messages.forEach(one => one.end());
      messages = [];
      chat = null;
      fill(list);
      if (!id) {
        run += 1;
        // Every new chat begins with the same, whatever somebody chose for the one before.
        if (!preparing) Object.assign(fresh, { ...about().beginning, options: {}, agent: {} });
        preparing = true;
        Object.assign(fresh, { model: modelOf(fresh.model, about().models) ? fresh.model : firstModel(about().usual, about().models), folder });
        draw(null);
        return;
      }
      preparing = false;
      title.textContent = '';
      empty.hidden = true;
      await load(id, true);
    },
    /** What the server tells while it writes, or after a change somewhere else. @param {News & { chats?: boolean } | undefined} news */
    hear: news => {
      if (news?.message && news.stage === 'end') { if (ended.size > 50) ended.clear(); ended.add(news.message); }
      if (news?.message && !messages.some(one => one.message.id === news.message)) { early.set(news.message, news.stage); if (early.size > 50) early.clear(); }
      if (!chat) { if (!news || news.chats) { head(); } return; }
      const { id } = chat;
      const reload = () => { if (!element.querySelector('.chat-words form') && !messages.some(one => one.steps?.busy())) void load(id).catch(() => {}); };
      if (!news || news.chats || news.stage === 'end') { if (!news || !news.stage || messages.some(one => one.message.id === news.message)) reload(); return; }
      const now = messages.find(one => one.message.id === news.message);
      if (!now) return;
      const follow = atEnd();
      if (news.stage === 'step') {
        void host.api(`steps?${new URLSearchParams({ id: String(now.message.id) })}`).then(found => { now.steps?.set(found.steps); if (found.now) { now.set(found.now); spoken(); } if (follow) requestAnimationFrame(() => setTimeout(toEnd, 70)); }).catch(() => {});
        fill(status, stageText('step'));
        return;
      }
      fill(status, stageText(news.stage, news.share));
      const { reached } = now;
      const missing = (/** @type {'text' | 'thought'} */ kind) => (news[kind]?.[0] ?? 0) > reached[kind];
      if (missing('text') || missing('thought')) {
        catchUp(now);
        return;
      }
      const rest = (/** @type {'text' | 'thought'} */ kind) => (news[kind] ? news[kind][1].slice(reached[kind] - news[kind][0]) : '');
      now.grow({ text: rest('text'), thought: rest('thought') });
      spoken();
      if (follow) requestAnimationFrame(() => setTimeout(toEnd, 70)); // After the words were drawn.
    },
    /** The overview has changed. */
    settle: () => {
      before.hidden = after.hidden = false;
      if (!chat && !modelOf(fresh.model, about().models)) fresh.model = firstModel(about().usual, about().models); head(); drawEmpty(); },
    read,
    focus: () => field.focus(),
    get id() { return chat?.id || null; },
    /** The model that somebody uses at the moment. */
    get model() { return choice().model; },
    /** Whether something would be lost. */
    busy: () => !!field.value.trim() || files.length > 0 || reading > 0 || !!element.querySelector('.chat-words form') || messages.some(one => one.steps?.busy()),
  };
}
