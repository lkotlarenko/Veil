/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later
   A harmless extension for the made-up site in tests/extensions.py. It uses all of the interface that ordinary
   extensions use. Rebuild it with: python -m tests.extensions */
#include "aidoku.h"

#define SITE "https://comics.example"

typedef struct { const char *key, *title, *cover, *about, *author, *status; i32 page; } Work;

static void put_work(Out *out, const Work *work, const u8 *chapters, u32 size) {
  put_text(out, work->key);
  put_text(out, work->title);
  maybe_text(out, work->cover);
  put(out, 0);
  put(out, work->author != 0);
  if (work->author) put_count(out, 1), put_text(out, work->author);
  maybe_text(out, work->about);
  maybe_text(out, joined(SITE, work->key));
  put(out, 1), put_count(out, 2), put_text(out, "Adventure"), put_text(out, "Moon");
  put_count(out, work->status && same(work->status, "Completed") ? 2 : 1);
  put_count(out, 1);  /* Safe for everyone. */
  put_count(out, 2);  /* From right to left. */
  put_count(out, 0);
  put(out, 0);
  put(out, chapters != 0);
  if (chapters) memcpy(out->at, chapters, size), out->at += size;
}

static void put_card(Out *out, i32 card) {
  i32 link = html_first(card, TEXT("a.title"));
  Work work = {taken(html_attr(link, TEXT("href"))), taken(html_text(link)), taken(html_attr(html_first(card, TEXT("img")), TEXT("abs:data-src")))};
  put_work(out, &work, 0, 0);
}

static u8 *cards_of(const char *path) {
  i32 request = loaded(joined(SITE, path));
  if (request < 0) return (u8 *)-3;
  i32 page = net_html(request), cards = html_select(page, TEXT(".card:has(a.title):not(.advert)"));
  i32 count = html_size(cards);
  Out out = begin();
  put_count(&out, (u32)count);
  for (i32 at = 0; at < count; at++) put_card(&out, html_get(cards, at));
  put(&out, html_first(page, TEXT("nav a:contains(Next)")) > 0);
  return finish(&out);
}

void EXPORT(start)(void) { net_rate_limit(50, 1, 0); }
void EXPORT(free_result)(u8 *at) { (void)at; }

u8 *EXPORT(get_search_manga_list)(i32 query, i32 page, i32 filters) {
  char *path = joined(joined(joined("/search?q=", taken(query)), "&page="), digits(page));
  In in = opened(filters);
  for (u32 left = get_count(&in); left; left--) {
    u32 kind = get_count(&in);
    path = joined(joined(joined(path, "&"), get_text(&in)), "=");
    if (kind == 0 || kind == 3) path = joined(path, get_text(&in));
    else if (kind == 1) path = joined(path, digits(get_whole(&in))), path = joined(path, *in.at++ ? "up" : "down");
    else if (kind == 2) path = joined(path, digits(get_whole(&in)));
    else if (kind == 4) {
      for (i32 side = 0; side < 2; side++) for (u32 some = get_count(&in); some; some--) path = joined(joined(path, side ? "-" : "."), get_text(&in));
    } else for (i32 side = 0; side < 2; side++) if (*in.at++) path = joined(joined(path, "."), digits((i32)get_float(&in)));
  }
  char *language = 0;
  i32 languages = defaults_get(TEXT("languages"));
  if (languages > 0) { In list = opened(languages); if (get_count(&list)) language = get_text(&list); }
  return cards_of(language ? joined(joined(path, "&language="), language) : path);
}

u8 *EXPORT(get_manga_list)(i32 listing, i32 page) {
  In in = opened(listing);
  return cards_of(joined(joined(joined("/list/", get_text(&in)), "?page="), digits(page)));
}

u8 *EXPORT(get_home)(void) {
  i32 request = loaded(SITE "/list/new?page=1");
  if (request < 0) return (u8 *)-3;
  i32 cards = html_select(net_html(request), TEXT(".card:not(.advert)"));
  Out out = begin();
  put_count(&out, 2);
  put(&out, 1), put_text(&out, "Fresh today"), put(&out, 0), put_count(&out, 1);
  put_count(&out, 2), put_card(&out, html_get(cards, 0)), put_card(&out, html_get(cards, 1)), put(&out, 0);
  put(&out, 1), put_text(&out, "More of it"), put(&out, 0), put_count(&out, 6);
  put_count(&out, 1), put_text(&out, "Everything popular"), put(&out, 0), put(&out, 0), put(&out, 1), put_count(&out, 1);
  put_text(&out, "popular"), put_text(&out, "Popular"), put_count(&out, 0);
  return finish(&out);
}

u8 *EXPORT(get_filters)(void) {
  Out out = begin();
  put_count(&out, 1);
  maybe_text(&out, "year"), maybe_text(&out, "Year"), put(&out, 0), put_text(&out, "select");
  put(&out, 0), put(&out, 0), put_count(&out, 2), put_text(&out, "Any"), put_text(&out, "2024"), put(&out, 0), put(&out, 0);
  return finish(&out);
}

u8 *EXPORT(get_settings)(void) {
  Out out = begin();
  put_count(&out, 1);
  put_text(&out, "switch"), put_text(&out, "small"), put_text(&out, "Small pictures");
  for (i32 at = 0; at < 4; at++) put(&out, 0);
  put_count(&out, 3), maybe_text(&out, "Loads faster"), put(&out, 0), put(&out, 0);
  return finish(&out);
}

u8 *EXPORT(get_manga_update)(i32 manga, i32 details, i32 chapters) {
  In in = opened(manga);
  Work work = {get_text(&in), get_text(&in)};
  work.cover = get_maybe(&in);
  i32 request = loaded(joined(SITE, work.key));
  if (request < 0) return (u8 *)-3;
  if (net_status(request) == 404) return message("This title is gone.");
  i32 page = net_html(request);
  if (details) {
    work.title = taken(html_text(html_first(page, TEXT("h1"))));
    work.about = taken(html_text(html_first(page, TEXT("#about"))));
    work.author = taken(html_text(html_first(page, TEXT("dt:contains(Author) + dd"))));
    work.status = taken(html_text(html_first(page, TEXT("dt:matchesOwn(^Status$) + dd"))));
    work.cover = taken(html_attr(html_first(page, TEXT("img.cover")), TEXT("abs:src")));
    Out part = begin();
    put_work(&part, &work, 0, 0);
    send_partial(finish(&part));
  }
  Out list = begin();
  if (chapters) {
    i32 rows = html_select(page, TEXT("#chapters li:has(> a)")), count = html_size(rows);
    put_count(&list, (u32)count);
    for (i32 at = 0; at < count; at++) {
      i32 row = html_get(rows, at), link = html_first(row, TEXT("a"));
      char *date = taken(html_text(html_first(row, TEXT("time"))));
      put_text(&list, taken(html_attr(link, TEXT("href"))));
      maybe_text(&list, taken(html_attr(link, TEXT("title"))));
      put(&list, 1), put_float(&list, number_of(taken(html_attr(row, TEXT("data-number")))));
      put(&list, 0);
      put(&list, 1), put_big(&list, (i64)parse_date(TEXT(date), TEXT("MMMM d, yyyy"), TEXT("en_US_POSIX"), TEXT("UTC")));
      put(&list, 1), put_count(&list, 1), put_text(&list, "Night Shift");
      maybe_text(&list, taken(html_attr(link, TEXT("abs:href"))));
      maybe_text(&list, "en"), put(&list, 0), put(&list, 0);
    }
  }
  Out out = begin();
  put_work(&out, &work, chapters ? list.start + 8 : 0, (u32)(list.at - list.start - 8));
  return finish(&out);
}

u8 *EXPORT(get_page_list)(i32 manga, i32 chapter) {
  destroy(manga);
  In in = opened(chapter);
  char *key = get_text(&in);
  i32 request = loaded(joined(SITE, key));
  if (request < 0) return (u8 *)-3;
  i32 page = net_html(request);
  if (html_first(page, TEXT("#login")) > 0) return message("Log in to read this.");
  i32 pictures = html_select(page, TEXT("#pages img")), count = html_size(pictures), note = html_first(page, TEXT("#note"));
  /* The site keeps the key of its pictures in a script. */
  i32 context = js_create();
  char *code = taken(html_attr(html_first(page, TEXT("#pages")), TEXT("data-code")));
  char *secret = code ? taken(js_eval(context, TEXT(code))) : 0;
  Out out = begin();
  put_count(&out, (u32)count + (note > 0));
  for (i32 at = 0; at < count; at++) {
    i32 picture = html_get(pictures, at);
    char *mixed = taken(html_attr(picture, TEXT("data-mixed")));
    put_count(&out, 0), put_text(&out, taken(html_attr(picture, TEXT("abs:data-src"))));
    put(&out, 1), put_count(&out, 2), put_text(&out, "mixed"), put_text(&out, mixed ? mixed : "0");
    put_text(&out, "secret"), put_text(&out, secret ? secret : "none");
    put(&out, 0), put(&out, 0), put(&out, 0);
  }
  if (note > 0) put_count(&out, 1), put_text(&out, taken(html_text(note))), put(&out, 0), put(&out, 0), put(&out, 0);
  return finish(&out);
}

u8 *EXPORT(get_image_request)(i32 url, i32 context) {
  i32 request = net_init(0);
  In in = opened(url);
  char *address = get_text(&in);
  net_set_url(request, TEXT(address));
  net_set_header(request, TEXT("Referer"), TEXT(SITE "/"));
  if (context >= 0) {
    In more = opened(context);
    const char *secret = get_table(&more, "secret");
    if (secret) net_set_header(request, TEXT("X-Key"), TEXT(secret));
  }
  Out out = begin();
  put_big(&out, request);
  return finish(&out);
}

/* The site cuts some pictures in two and puts the lower half first. */
u8 *EXPORT(process_page_image)(i32 response, i32 context) {
  In in = opened(response);
  get_count(&in), get_table(&in, ""), get_maybe(&in), get_table(&in, "");
  i32 image = get_whole(&in), result = image;
  const char *mixed = 0;
  if (context >= 0) { In more = opened(context); mixed = get_table(&more, "mixed"); }
  if (mixed && same(mixed, "1")) {
    f32 width = canvas_width(image), height = canvas_height(image), half = height / 2;
    i32 canvas = canvas_new(width, height);
    canvas_copy(canvas, image, 0, half, width, half, 0, 0, width, half);
    canvas_copy(canvas, image, 0, 0, width, half, 0, half, width, half);
    result = canvas_image(canvas);
  }
  Out out = begin();
  put_big(&out, result);
  return finish(&out);
}

u8 *EXPORT(handle_basic_login)(i32 key, i32 user, i32 word) {
  In a = opened(user), b = opened(word);
  destroy(key);
  i32 request = net_init(1);
  char *body = joined(joined(joined("user=", get_text(&a)), "&word="), get_text(&b));
  net_set_url(request, TEXT(SITE "/login"));
  net_set_header(request, TEXT("Content-Type"), TEXT("application/x-www-form-urlencoded"));
  net_set_body(request, TEXT(body));
  if (net_send(request) < 0) return (u8 *)-3;
  Out out = begin();
  put(&out, net_status(request) == 200);
  return finish(&out);
}

i32 EXPORT(handle_notification)(i32 name) {
  In in = opened(name);
  Out out = begin();
  put_text(&out, get_text(&in));
  return defaults_set(TEXT("heard"), 4, finish(&out));
}

u8 *EXPORT(handle_key_migration)(i32 kind, i32 manga, i32 chapter) {
  In in = opened(kind ? chapter : manga);
  char *key = get_text(&in);
  const char *old = after(key, "/old");
  Out out = begin();
  put_text(&out, old ? old : key);
  return finish(&out);
}
