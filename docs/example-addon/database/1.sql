-- SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
-- SPDX-License-Identifier: AGPL-3.0-or-later
-- The first version of the tables. A file that was published never changes again: later versions add a new one.

CREATE TABLE texts (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  words INTEGER NOT NULL,
  letters INTEGER NOT NULL
);
