/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */

/** Whether this page came through the private way from outside. Its address and its certificate belong to Tailscale. */
export const isRemote = () => location.hostname.endsWith('.ts.net');
