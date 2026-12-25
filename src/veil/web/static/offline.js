/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page for the time when Veil cannot be reached. It is all that the browser has then, so it needs nothing else.

const button = document.querySelector('button');
document.documentElement.dataset.theme = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
button?.addEventListener('click', () => location.reload());
// The computer may just have woken up.
addEventListener('online', () => location.reload());
button?.focus();
