/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The building blocks that every page gets from its host, also those of addons by other people. This is a
// promise: docs/ADDON_SDK.md describes each of them, and they only change together with the version of the SDK.

import { isTextField, onAction } from '../input/actions.js';
import { focusElement } from '../input/focus.js';
import { askText, attempt, choose } from '../kit/choose.js';
import { ask, emptyState, openDialog, showLoading, showModal, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon, svg } from '../kit/dom.js';
import { copyPicture, copyText, picturesIn, saveFile } from '../kit/clipboard.js';
import { createFeed } from '../kit/feed.js';
import { choiceField, switchField, textField } from '../kit/form.js';
import { createGrid } from '../kit/grid.js';
import { clock } from '../kit/clock.js';
import { linked, markdown, plainText, setCheck, webAddress } from '../kit/markdown.js';
import { searchField } from '../kit/long-list.js';
import { openFiles } from '../kit/open-files.js';
import { createOrder, moveItem } from '../kit/order.js';
import { searchBox, speakButton } from '../kit/speak.js';
import { tagInput } from '../kit/tags.js';
import { openViewer } from '../kit/viewer.js';
import { createWindow } from '../kit/window.js';
import { createZoom } from '../kit/zoom.js';
import { jobCard, jobProblem, sizeText } from './job-card.js';
import { presetCards } from './preset-cards.js';
import { sliderField } from './slider-field.js';
import { createSplit } from './split.js';
import { dayField, timeField } from './when-fields.js';

export const hostKit = {
  h, svg, icon, button, fill, explain, ask, askText, attempt, choose, toast, openDialog, showModal, emptyState, showLoading,
  searchField, searchBox, speakButton, textField, switchField, choiceField, sliderField, dayField, timeField, presetCards, tagInput, createFeed, createWindow, createGrid, createOrder, moveItem, createZoom, createSplit, openViewer,
  markdown, setCheck, plainText, linked, webAddress, copyText, copyPicture, picturesIn, saveFile, openFiles,
  jobCard, jobProblem, sizeText, clockText: clock, focusElement, onAction, isTextField,
};
