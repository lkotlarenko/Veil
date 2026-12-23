// The few parts of Deno that Veil uses. SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
// SPDX-License-Identifier: AGPL-3.0-or-later
declare namespace Deno {
  const stdin: { readSync(data: Uint8Array): number | null };
  const stdout: { writeSync(data: Uint8Array): number };
  function exit(code: number): never;
}
