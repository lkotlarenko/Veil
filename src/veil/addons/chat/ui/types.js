/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the server of Chat answers with.

/**
 * @typedef {{ id: string, name: string, note: string, where: 'here' | 'home' | 'cloud', sees: boolean, service?: string, size?: number }} Model
 * @typedef {{ id: number, name: string, count: number }} Folder
 * @typedef {{ id: number, name: string, text: string }} Prompt
 * @typedef {{ folders: Folder[], prompts: Prompt[], models: Model[], usual: string, most_files: number, keepers: { id: string, name: string }[], view: View, ready: Ready | null, web: boolean, beginning: Beginning }} Overview
 * @typedef {{ prompt: string, preset: string }} Beginning ``preset`` is the name of the instructions in the library, as long as nobody changed them
 * @typedef {{ id: number, name: string, tagline: string, tags: string[], pinned: boolean, picture: string, voice: string, voice_speed: number, chats?: number }} Person
 * @typedef {Person & { personality: string, scenario: string, greetings: string[], examples: string, notes: string, prompt: string, reminder: string, model: string, temperature: number | null }} Character
 * @typedef {{ id: number, name: string, about: string, chosen: boolean }} Persona ``id`` is 0 for the name in Veil
 * @typedef {{ title: string, url: string, site: string }} Cited
 * @typedef {{ kind: string, card: string, layers: number, of: number, fell: boolean }} Helped
 * @typedef {{ id: string, helped: Helped, rests: number }} Ready ``rests`` is in seconds
 * @typedef {{ mode: 'auto' | 'full' | 'part' | 'off', share: number, card: string }} Power
 * @typedef {{ side: boolean, panel: boolean, focus: boolean }} View
 * @typedef {{ id: string, name: string, kind: string, size: number, cut: boolean, letters: number, picture: string }} Attached
 * @typedef {{ id: number, role: 'user' | 'assistant', text: string, thought: string, state: 'done' | 'writing' | 'waiting' | 'stopped' | 'failed', steps: Step[], error: string, model: string,
 *   facts: { read?: number, written?: number, speed?: number, end?: string, left_out?: number, code?: string, way?: 'native' | 'written', helped?: Helped, searched?: string, sources?: Cited[], not_searched?: string }, created: number, files: Attached[], place: number, others: number[], stage?: string, share?: number }} Message
 * @typedef {{ temperature?: number, top_p?: number, longest?: number, length?: number, layers?: number, seed?: number, think?: string, web?: 'auto' | 'always' }} Options
 * @typedef {{ id: number, title: string, folder: number | null, pinned: boolean, model: string, prompt: string, preset: string, character: Person | null, options: Options, agent: AgentChoice, messages: Message[] }} Chat
 * @typedef {{ on?: boolean, ask_reads?: boolean, steps?: number, way?: 'native' | 'written', tools?: Record<string, boolean> }} AgentChoice
 * @typedef {{ id: string, name: string, icon: string, note: string, private: boolean, on: boolean, outside: boolean, tools: { name: string, title: string, changes: boolean }[] }} Source
 * @typedef {{ type?: string | string[], properties?: Record<string, Schema>, required?: string[], items?: Schema, maxLength?: number, description?: string }} Schema
 * @typedef {{ id: number, round: number, tool: string, about: { title?: string, source?: string, icon?: string, changes?: boolean, site?: string, private?: boolean, fields?: Schema }, given: Record<string, unknown>, readable: boolean,
 *   state: 'asked' | 'allowed' | 'running' | 'succeeded' | 'failed' | 'denied', answer: string, cut: boolean, title: string, path: string, took: number, text: string, thought: string }} Step
 * @typedef {{ message: number, stage: string, share?: number, text?: [number, string], characters?: boolean, thought?: [number, string] }} News
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 */

export {};
