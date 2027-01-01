/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page for the time when Veil cannot be reached. It is all that the browser has then, so it needs nothing else.

const button = document.getElementById('again');
document.documentElement.dataset.theme = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
button?.addEventListener('click', () => location.reload());
// If the browser does not accept the certificate of Veil any more, this page would hide its question forever: for a helper, that looks
// like a computer that is switched off. So the helper goes away, and the browser asks for itself. Veil brings the helper back later.
document.getElementById('pass')?.addEventListener('click', async () => {
  const helpers = await navigator.serviceWorker?.getRegistrations().catch(() => []) || [];
  await Promise.all(helpers.map(helper => helper.scope === `${location.origin}/` && helper.unregister()));
  location.reload();
});
// The computer may just have woken up, or Veil begins again. Look for it, less and less often, and only while somebody sees this page.
let pause = 2000;
let timer = 0;
const look = async () => {
  clearTimeout(timer);
  if (document.hidden) return;
  const there = await fetch('/api/health', { cache: 'no-store', credentials: 'omit', signal: AbortSignal.timeout(5000) }).then(reply => reply.ok, () => false);
  if (there) { location.reload(); return; }
  clearTimeout(timer);
  timer = setTimeout(look, pause);
  pause = Math.min(60_000, pause * 1.5);
};
const now = () => { pause = 2000; void look(); };
addEventListener('online', now);
document.addEventListener('visibilitychange', now);
timer = setTimeout(look, pause);
button?.focus();
