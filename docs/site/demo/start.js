/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Starts the real pages of Veil with answers from this browser.

import { askThrough } from '../kit/api.js';
import { answer } from './api.js';

askThrough(answer);
await import('../shell/main.js');
