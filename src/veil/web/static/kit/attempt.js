/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Doing something that may fail, and loading a part of Veil that is not needed at first.

import { toast } from './dialog.js';
import { explain } from './dom.js';

/** Run something and show what went wrong. @param {() => Promise<unknown>} action */
export async function attempt(action) {
  try { await action(); } catch (error) { toast(explain(error), { problem: true }); }
}
