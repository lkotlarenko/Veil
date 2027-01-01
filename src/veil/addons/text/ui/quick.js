/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */

import { t } from '../../kit/i18n.js';

/** Patterns for what people look for most. Each has a limit for every part, so none of them can take long. @type {{ id: string, name: string, find: string }[]} */
export const QUICK = [
  { id: 'links', name: t('Web addresses'), find: String.raw`https?:\/\/[^\s<>"'\u201c\u201d]{1,2000}[^\s<>"'\u201c\u201d.,;:!?)\]]` },
  { id: 'emails', name: t('E-mail addresses'), find: String.raw`[\p{L}\p{N}._%+\-]{1,64}@(?:[\p{L}\p{N}\-]{1,63}\.){1,8}\p{L}{2,24}` },
  { id: 'ips', name: t('IP addresses'), find: String.raw`(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])|(?<![\p{L}\p{N}:])(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4}(?![\p{L}\p{N}:])|(?<![\p{L}\p{N}:])(?:[0-9a-f]{1,4}:){1,6}(?::[0-9a-f]{1,4}){1,6}(?![\p{L}\p{N}:])` },
  { id: 'dates', name: t('Dates'), find: String.raw`(?<!\d)(?:\d{4}-(?:0?[1-9]|1[0-2])-(?:3[01]|[12]\d|0?[1-9])|(?:3[01]|[12]\d|0?[1-9])[.\/](?:3[01]|[12]\d|0?[1-9])[.\/](?:\d{4}|\d{2}))(?!\d)` },
  { id: 'numbers', name: t('Numbers'), find: String.raw`(?<![\p{L}\p{N}_.,])[+\-\u2212]?(?:\d{1,3}(?:[ ,.\u00a0\u202f]\d{3}){1,8}(?:[.,]\d{1,15})?|\d{1,30}(?:[.,]\d{1,15})?)(?![\p{L}\p{N}_])` },
  { id: 'times', name: t('Times of day'), find: String.raw`(?<![\d:])(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?(?![\d:])` },
  { id: 'phones', name: t('Phone numbers'), find: String.raw`(?<![\p{L}\p{N}])(?!\d{4}-\d\d-\d\d)(?=\+?(?:[ ().\-\/]{0,3}\d){7})(?:\+\d{1,3}[ .\-]?)?(?:\(\d{1,4}\)[ .\-]?)?\d{2,5}(?:[ .\-\/]?\d{2,5}){1,4}(?![\p{L}\p{N}])` },
  { id: 'hex', name: t('Hex numbers'), find: String.raw`(?<![\p{L}\p{N}_])(?:0x[0-9a-fA-F]{1,64}|#[0-9a-fA-F]{3,8})(?![\p{L}\p{N}_])` },
];
