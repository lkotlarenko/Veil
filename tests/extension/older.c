/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later
   A harmless extension with the older interface, for the same made-up site. Lists for Rakuyomi offer such ones.
   A search that begins with "!" does something hostile instead, one line for each step. */
#include "aidoku.h"

FROM("env", "abort") void old_abort(const char *, const char *, i32, i32);
FROM("std", "create_null") i32 make_null(void);
FROM("std", "create_int") i32 make_int(i64);
FROM("std", "create_float") i32 make_float(f64);
FROM("std", "create_string") i32 make_text(const char *, u32);
FROM("std", "create_array") i32 make_list(void);
FROM("std", "create_object") i32 make_object(void);
FROM("std", "create_date") i32 make_date(f64);
FROM("std", "copy") i32 copy_of(i32);
FROM("std", "typeof") i32 kind_of(i32);
FROM("std", "string_len") i32 text_size(i32);
FROM("std", "read_string") void read_text(i32, char *, u32);
FROM("std", "read_int") i64 read_int(i32);
FROM("std", "read_float") f64 read_float(i32);
FROM("std", "read_bool") i32 read_bool(i32);
FROM("std", "read_date") f64 read_date(i32);
FROM("std", "read_date_string") f64 read_date_text(i32, const char *, u32, const char *, u32, const char *, u32);
FROM("std", "object_get") i32 object_get(i32, const char *, u32);
FROM("std", "object_set") void object_set(i32, const char *, u32, i32);
FROM("std", "object_keys") i32 object_keys(i32);
FROM("std", "array_len") i32 list_size(i32);
FROM("std", "array_get") i32 list_get(i32, i32);
FROM("std", "array_append") void list_add(i32, i32);
FROM("json", "parse") i32 json_parse(const char *, u32);
FROM("defaults", "get") i32 kept_get(const char *, u32);
FROM("defaults", "set") void kept_set(const char *, u32, i32);
FROM("net", "send") void old_send(i32);
FROM("net", "close") void old_close(i32);
FROM("net", "set_url") void old_url(i32, const char *, u32);
FROM("net", "set_header") void old_header(i32, const char *, u32, const char *, u32);
FROM("net", "get_data_size") i32 old_size(i32);
FROM("net", "get_data") void old_data(i32, u8 *, u32);
FROM("net", "set_rate_limit") void old_limit(i32);
FROM("net", "set_rate_limit_period") void old_period(i32);
FROM("html", "parse_with_uri") i32 old_parse(const char *, u32, const char *, u32);
FROM("html", "select") i32 old_select(i32, const char *, u32);
FROM("html", "attr") i32 old_attr(i32, const char *, u32);
FROM("html", "text") i32 old_words(i32);
FROM("html", "own_text") i32 old_own(i32);
FROM("html", "array") i32 old_list(i32);
FROM("html", "first") i32 old_first(i32);
FROM("html", "has_class") i32 old_class(i32, const char *, u32);
FROM("html", "unescape") i32 old_unescape(i32);
FROM("aidoku", "create_manga") i32 make_work(const char *, u32, const char *, u32, const char *, u32, const char *, u32, const char *, u32, const char *, u32, const char *, u32, const char *const *, const u32 *, i32, i32, i32, i32);
FROM("aidoku", "create_manga_result") i32 make_works(i32, i32);
FROM("aidoku", "create_chapter") i32 make_chapter(const char *, u32, const char *, u32, f32, f32, f64, const char *, u32, const char *, u32, const char *, u32);
FROM("aidoku", "create_page") i32 make_page(i32, const char *, u32, const char *, u32, const char *, u32);
FROM("aidoku", "create_deeplink") i32 make_link(i32, i32);

#define SITE "https://comics.example"

/* The text behind a number, which stays there. */
static char *words_of(i32 number) {
  if (kind_of(number) != 3) return "";
  u32 size = (u32)text_size(number);
  char *text = room(size + 1);
  read_text(number, text, size);
  text[size] = 0;
  return text;
}
static char *field(i32 object, const char *name) { return words_of(object_get(object, TEXT(name))); }
static char *part(i32 node, const char *query) { return words_of(old_words(old_first(old_select(node, TEXT(query))))); }
static char *mark(i32 node, const char *query, const char *name) { return words_of(old_attr(old_select(node, TEXT(query)), TEXT(name))); }
static i32 page_of(const char *path) {
  i32 request = net_init(0);
  char *url = joined(SITE, path);
  old_url(request, TEXT(url));
  old_header(request, TEXT("X-Older"), TEXT("yes"));
  old_send(request);
  i32 page = net_status(request) == 200 ? net_html(request) : -1;
  old_close(request);
  return page;
}
static i32 titled(const char *key, const char *title) {
  return make_work(TEXT(key), 0, 0, TEXT(title), 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0);
}
static i32 single(const char *title) { i32 list = make_list(); list_add(list, titled("said", title)); return make_works(list, 0); }

static i32 works_of(i32 page) {
  i32 cards = old_list(old_select(page, TEXT("div.card"))), found = make_list();
  for (i32 at = 0; at < list_size(cards); at++) {
    i32 card = list_get(cards, at);
    if (old_class(card, TEXT("advert"))) continue;
    char *key = mark(card, "a.title", "href"), *cover = mark(card, "img", "abs:data-src"), *title = part(card, "a.title");
    list_add(found, make_work(TEXT(key), TEXT(cover), TEXT(title), 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 1));
  }
  return make_works(found, kind_of(old_select(page, TEXT("nav a"))) == 8 && size_of(part(page, "nav a")) > 0);
}

static i32 hostile(const char *order) {
  if (same(order, "!spin")) for (volatile u32 at = 0;; at++) ;
  if (same(order, "!grow")) for (;;) room(1 << 20);
  if (same(order, "!keep")) { i32 list = make_list(); for (;;) { list_add(list, copy_of(list)); make_null(); } }
  if (same(order, "!long")) { i32 list = make_list(), one = make_null(); for (i32 at = 0; at < 250000; at++) list_add(list, one); return single("written"); }
  if (same(order, "!nest")) { i32 list = make_list(); for (i32 at = 0; at < 200000; at++) { i32 next = make_list(); list_add(next, list); list = next; } return make_works(list, 0); }
  if (same(order, "!json")) { u32 size = 2000; char *text = room(size); for (u32 at = 0; at < size; at++) text[at] = at < size / 2 ? '[' : ']'; return single(digits(json_parse(text, size))); }
  if (same(order, "!outside")) { read_text(make_text(TEXT("moon")), (char *)0x7ffffff0, 4); return single("written"); }
  if (same(order, "!numbers")) {
    i32 one = make_text(TEXT("x")), all = 0;
    for (i32 number = -3; number < 400000000; number = number < 3 ? number + 1 : number * 7) if (number != one) all += list_size(number) + text_size(number) + (i32)read_int(number) + (object_get(number, TEXT("a")) > 0) + (old_select(number, TEXT("a")) > 0) + (old_size(number) > 0);
    return single(digits(all < 1000));
  }
  if (same(order, "!abort")) { old_abort("", "", 1, 1); __builtin_trap(); }
  const char *url = after(order, "!get ");
  if (url) {
    i32 request = net_init(0);
    old_url(request, TEXT(url));
    old_send(request);
    i32 size = old_size(request);
    if (!size) return single("nothing");
    char *text = room((u32)size + 1);
    old_data(request, (u8 *)text, (u32)size);
    text[size] = 0;
    return single(joined(old_size(request) == 0 ? "all:" : "rest:", text));
  }
  return single("?");
}

void EXPORT(initialize)(void) { old_limit(50); old_period(1); }

i32 EXPORT(get_manga_list)(i32 filters, i32 page) {
  char *query = "";
  for (i32 at = 0; at < list_size(filters); at++) {
    i32 filter = list_get(filters, at), value = object_get(filter, TEXT("value"));
    i32 kind = (i32)read_int(object_get(filter, TEXT("type")));
    char *name = field(filter, "name"), *said = "";
    if (kind == 7) { said = words_of(value); if (*said == '!') return hostile(said); }
    if (kind == 8 || kind == 2) said = words_of(value);
    if (kind == 4) said = digits((i32)read_int(value));
    if (kind == 5) said = joined(digits((i32)read_int(object_get(value, TEXT("index")))), read_bool(object_get(value, TEXT("ascending"))) ? "up" : "down");
    if (kind == 3) said = read_bool(value) ? "yes" : "no";
    if (kind == 9) said = joined(read_int(value) ? "+" : "-", field(filter, "id"));
    query = joined(joined(joined(query, "&"), kind == 7 ? "q" : name), joined("=", said));
  }
  i32 languages = kept_get(TEXT("languages"));
  if (list_size(languages) > 0) query = joined(joined(query, "&language="), words_of(list_get(languages, 0)));
  char *path = joined(joined("/search?page=", digits(page)), query);
  i32 answer = page_of(path);
  return answer < 0 ? -1 : works_of(answer);
}
i32 EXPORT(get_manga_listing)(i32 listing, i32 page) {
  char *name = field(listing, "name");
  i32 answer = page_of(joined(joined(same(name, "New") ? "/list/new" : "/list/popular", "?page="), digits(page)));
  return answer < 0 ? -1 : works_of(answer);
}
i32 EXPORT(get_manga_details)(i32 work) {
  char *key = field(work, "id");
  i32 page = page_of(key);
  if (page < 0) return -1;
  i32 about = old_unescape(old_words(old_select(page, TEXT("#about"))));
  const char *tags[] = {"Quiet", "Moon"};
  u32 sizes[] = {5, 4};
  char *title = part(page, "h1"), *cover = mark(page, "img.cover", "abs:src"), *author = part(page, "dd"), *said = words_of(about), *url = joined(SITE, key);
  return make_work(TEXT(key), TEXT(cover), TEXT(title), TEXT(author), 0, 0, TEXT(said), TEXT(url), tags, sizes, 2, 1, 1, 4);
}
i32 EXPORT(get_chapter_list)(i32 work) {
  i32 page = page_of(field(work, "id"));
  if (page < 0) return -1;
  i32 rows = old_list(old_select(page, TEXT("#chapters li[data-number]"))), found = make_list();
  for (i32 at = 0; at < list_size(rows); at++) {
    i32 row = list_get(rows, at);
    char *key = mark(row, "a", "href"), *title = mark(row, "a", "title"), *url = mark(row, "a", "abs:href");
    f32 number = number_of(words_of(old_attr(row, TEXT("data-number"))));
    f64 day = read_date_text(old_words(old_select(row, TEXT("time"))), TEXT("MMMM d, yyyy"), TEXT("en_US"), TEXT("UTC"));
    list_add(found, make_chapter(TEXT(key), TEXT(title), -1, number, day, TEXT("Night Team"), TEXT(url), TEXT("en")));
  }
  return found;
}
i32 EXPORT(get_page_list)(i32 chapter) {
  if (!after(field(chapter, "id"), field(chapter, "mangaId"))) return -1;
  i32 page = page_of(field(chapter, "id"));
  if (page < 0) return -1;
  i32 pictures = old_list(old_select(page, TEXT("#pages img"))), found = make_list(), at = 0;
  for (; at < list_size(pictures); at++) { char *url = words_of(old_attr(list_get(pictures, at), TEXT("abs:data-src"))); list_add(found, make_page(at, TEXT(url), 0, 0, 0, 0)); }
  list_add(found, make_page(at, 0, 0, TEXT("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC"), 0, 0));
  char *note = part(page, "#note");
  list_add(found, make_page(at + 1, 0, 0, 0, 0, TEXT(note)));
  return found;
}
void EXPORT(modify_image_request)(i32 request) { old_header(request, TEXT("Referer"), TEXT(SITE "/")); old_header(request, TEXT("X-Key"), TEXT("moon-7")); }
i32 EXPORT(handle_url)(i32 url) {
  const char *path = after(words_of(url), SITE);
  if (!path) return -1;
  return make_link(titled(path, ""), -1);
}
void EXPORT(handle_notification)(i32 name) {
  i32 found = json_parse(TEXT("{\"whole\": 9007199254740993, \"part\": 2.5, \"flat\": 5.0, \"list\": [\"a\", \"b\"], \"none\": null, \"yes\": true}"));
  i32 whole = object_get(found, TEXT("whole")), list = object_get(found, TEXT("list")), mine = object_get(found, TEXT("list"));
  list_add(mine, make_text(TEXT("c"))); /* The list in the object stays as it was. */
  char *said = joined(joined(digits(kind_of(whole)), digits((i32)(read_int(whole) - 9007199254740000LL))), digits(kind_of(object_get(found, TEXT("flat")))));
  said = joined(joined(said, digits((i32)(read_float(object_get(found, TEXT("part"))) * 10))), joined(digits(list_size(list)), digits(list_size(mine))));
  said = joined(joined(said, digits(list_size(object_keys(found)))), digits(kind_of(object_get(found, TEXT("none")))));
  said = joined(said, joined(digits(kind_of(object_get(found, TEXT("gone")))), digits(kind_of(make_date(-1)))));
  said = joined(said, read_date(make_date(-1)) > 1700000000 ? "now" : "never");
  said = joined(said, digits((i32)read_float(make_float(7.9))));
  object_set(found, TEXT("own"), make_int(3));
  said = joined(said, digits((i32)read_int(object_get(found, TEXT("own")))));
  said = joined(said, words_of(old_own(old_select(old_parse(TEXT("<p>out <b>in</b></p>"), TEXT(SITE)), TEXT("p")))));
  kept_set(TEXT("said"), make_text(TEXT(said)));
  kept_set(words_of(name), text_size(name), mine);
  kept_set(TEXT("gone"), make_null());
}
