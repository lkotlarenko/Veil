# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Chat. The messages of a chat are a tree: whoever changes a question or asks again gets another branch."""

from __future__ import annotations

from veil.core.database import Migration

MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE chat_folders (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL)",
        # leaf: the last message of the branch that is shown. prompt: what the model is told before everything else.
        "CREATE TABLE chats (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, folder INTEGER REFERENCES chat_folders (id)"
        " ON DELETE SET NULL, pinned INTEGER NOT NULL DEFAULT 0, model TEXT NOT NULL DEFAULT '', prompt TEXT NOT NULL DEFAULT '',"
        " options TEXT NOT NULL DEFAULT '{}', agent TEXT NOT NULL DEFAULT '{}', leaf INTEGER, created REAL NOT NULL, changed REAL NOT NULL)",
        "CREATE INDEX chats_by_time ON chats (changed)",
        "CREATE TABLE chat_messages (id INTEGER PRIMARY KEY AUTOINCREMENT, chat INTEGER NOT NULL REFERENCES chats (id) ON DELETE CASCADE,"
        " parent INTEGER REFERENCES chat_messages (id) ON DELETE CASCADE, role TEXT NOT NULL, text TEXT NOT NULL,"
        " thought TEXT NOT NULL DEFAULT '', state TEXT NOT NULL, error TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '',"
        " facts TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL)",
        "CREATE INDEX chat_messages_of ON chat_messages (chat, parent)",
        "CREATE INDEX chat_messages_by_time ON chat_messages (created)",
        # What an agent did for an answer, one wish after the other. round: how often the model was asked before. asked: what the model
        # wrote with it, which only belongs to the first wish of a round. extra: what its service wants to see again.
        "CREATE TABLE chat_steps (id INTEGER PRIMARY KEY AUTOINCREMENT, message INTEGER NOT NULL REFERENCES chat_messages (id) ON DELETE CASCADE,"
        " round INTEGER NOT NULL, place INTEGER NOT NULL, call TEXT NOT NULL, tool TEXT NOT NULL, about TEXT NOT NULL, given TEXT NOT NULL, readable INTEGER NOT NULL,"
        " state TEXT NOT NULL, by_person INTEGER NOT NULL DEFAULT 0, answer TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '',"
        " path TEXT NOT NULL DEFAULT '', took REAL NOT NULL DEFAULT 0, text TEXT NOT NULL DEFAULT '', thought TEXT NOT NULL DEFAULT '',"
        " extra TEXT NOT NULL DEFAULT '{}', UNIQUE (message, round, place))",
        # Websites that somebody allowed in a chat.
        "CREATE TABLE chat_sites (chat INTEGER NOT NULL REFERENCES chats (id) ON DELETE CASCADE, site TEXT NOT NULL, PRIMARY KEY (chat, site)) WITHOUT ROWID",
        # Models that cannot use tools by themselves, so that nobody has to find out again.
        "CREATE TABLE chat_ways (model TEXT PRIMARY KEY, way TEXT NOT NULL) WITHOUT ROWID",
        "CREATE TABLE chat_files (id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, size INTEGER NOT NULL,"
        " text TEXT NOT NULL, whole INTEGER NOT NULL, created REAL NOT NULL) WITHOUT ROWID",
        "CREATE TABLE chat_attached (message INTEGER NOT NULL REFERENCES chat_messages (id) ON DELETE CASCADE, file TEXT NOT NULL,"
        " place INTEGER NOT NULL, PRIMARY KEY (message, file)) WITHOUT ROWID",
        "CREATE INDEX chat_attached_by_file ON chat_attached (file)",
        "CREATE TABLE chat_prompts (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, text TEXT NOT NULL)",
        # Which panels this person wants to see next to a chat.
        "CREATE TABLE chat_view (name TEXT PRIMARY KEY, shown INTEGER NOT NULL) WITHOUT ROWID",
        # To which services this person agreed to send what they write.
        "CREATE TABLE chat_allowed (service TEXT PRIMARY KEY, at REAL NOT NULL) WITHOUT ROWID",
    ),
    (
        # Somebody one can talk to. greetings, tags: lists. extra: what Veil does not know in a card, for the next export. picture: the name of a file.
        "CREATE TABLE chat_characters (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, tagline TEXT NOT NULL, personality TEXT NOT NULL,"
        " scenario TEXT NOT NULL, greetings TEXT NOT NULL, examples TEXT NOT NULL, notes TEXT NOT NULL, tags TEXT NOT NULL, prompt TEXT NOT NULL,"
        " reminder TEXT NOT NULL, extra TEXT NOT NULL, model TEXT NOT NULL DEFAULT '', temperature REAL, pinned INTEGER NOT NULL DEFAULT 0,"
        " picture TEXT NOT NULL DEFAULT '', created REAL NOT NULL, changed REAL NOT NULL)",
        # Who this person is in their stories.
        "CREATE TABLE chat_personas (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, about TEXT NOT NULL, chosen INTEGER NOT NULL DEFAULT 0)",
        "ALTER TABLE chats ADD COLUMN character INTEGER REFERENCES chat_characters (id) ON DELETE SET NULL",
        "CREATE INDEX chats_by_character ON chats (character)",
        # Where the instructions of a chat come from, as long as nobody changes them.
        "ALTER TABLE chats ADD COLUMN preset TEXT NOT NULL DEFAULT ''",
        # What every new chat begins with.
        "CREATE TABLE chat_beginning (one INTEGER PRIMARY KEY CHECK (one = 1), prompt TEXT NOT NULL, preset TEXT NOT NULL) WITHOUT ROWID",
    ),
    (
        # How a character sounds, see core/tts.py. An empty voice is the one of this person, and so is a speed of 0.
        "ALTER TABLE chat_characters ADD COLUMN voice TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE chat_characters ADD COLUMN voice_speed INTEGER NOT NULL DEFAULT 0",
    ),
)  # fmt: skip
