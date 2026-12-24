-- SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
-- SPDX-License-Identifier: AGPL-3.0-or-later
-- Shows how a later version changes tables that people have filled already.

ALTER TABLE texts ADD COLUMN counted TEXT NOT NULL DEFAULT '';
CREATE INDEX texts_by_name ON texts (name);
