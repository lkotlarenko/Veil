/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later
   An extension that does what the test types into the search, good or bad: the first line says what, and the
   others say with what. The answer is the title of the only result. */
#include "aidoku.h"

static char *lines[8];
static char *space[4];

static void split(char *text, char mark, char **parts, i32 most) {
  i32 count = 0;
  parts[count++] = text;
  for (; *text && count < most; text++) if (*text == mark) *text = 0, parts[count++] = text + 1;
  while (count < most) parts[count++] = 0;
}
static char *coded(i32 code) { return joined("code ", digits(code)); }
static char *text_or_code(i32 number) { return number < 0 ? coded(number) : taken(number); }

static char *fetched(i32 method, const char *url) {
  i32 request = net_init(method);
  if (request < 0) return coded(request);
  i32 code = net_set_url(request, TEXT(url));
  if (code < 0) return coded(code);
  for (i32 at = 2; at < 8 && lines[at]; at++) {
    split(lines[at], '=', space, 2);
    if (same(space[0], "body")) net_set_body(request, TEXT(space[1])); else net_set_header(request, TEXT(space[0]), TEXT(space[1]));
  }
  code = net_send(request);
  if (code < 0) return coded(code);
  i32 size = net_data_len(request);
  char *body = room((u32)size + 1);
  net_read_data(request, (u8 *)body, (u32)size);
  body[size > 200 ? 200 : size] = 0;
  return joined(joined(joined(joined(digits(net_status(request)), " "), taken(net_get_url(request))), " "), body);
}

static char *drawn(i32 image) {
  i32 canvas = canvas_new(60, 40);
  canvas_transform(canvas, 0, 0, 1, 1, 0);
  canvas_copy(canvas, image, 0, 0, canvas_width(image), canvas_height(image), 0, 0, 60, 40);
  Out path = begin();
  put_count(&path, 5);
  static const f32 corners[4][2] = {{5, 5}, {25, 5}, {25, 25}, {5, 25}};
  for (i32 at = 0; at < 4; at++) put_count(&path, at ? 1 : 0), put_float(&path, corners[at][0]), put_float(&path, corners[at][1]);
  put_count(&path, 5);
  canvas_fill(canvas, finish(&path), 255, 0, 0, 1);
  canvas_text(canvas, TEXT("A"), 12, 40, 4, canvas_font(4), 0, 0, 0, 1);
  i32 data = canvas_data(canvas_image(canvas));
  return data < 0 ? coded(data) : joined("drawn ", digits(buffer_len(data)));
}

static char *done(void) {
  const char *what = lines[0];
  if (same(what, "echo")) return lines[1];
  if (same(what, "loop")) for (;;) __asm__ volatile("");
  if (same(what, "trap")) __builtin_trap();
  if (same(what, "grow")) {
    u32 pages = 0;
    while (__builtin_wasm_memory_grow(0, 256) != (unsigned long)-1) for (u32 at = 0; at < 256; at++) pages++, ((volatile u8 *)0)[(__builtin_wasm_memory_size(0) - at) * 65536 - 1] = 1;
    return joined("grown ", digits((i32)pages));
  }
  if (same(what, "keep")) for (;;) html_parse(TEXT("<p>x"), "", 0);
  if (same(what, "talk")) for (;;) { nap(0); }
  if (same(what, "sleep")) { nap(100000); return "awake"; }
  if (same(what, "fetch")) return fetched(0, lines[1]);
  if (same(what, "post")) return fetched(1, lines[1]);
  if (same(what, "method")) return fetched((i32)number_of(lines[1]), "https://comics.example/");
  if (same(what, "many")) {
    static i32 requests[400];
    i32 count = (i32)number_of(lines[1]), good = 0;
    for (i32 at = 0; at < count; at++) requests[at] = net_init(0), net_set_url(requests[at], TEXT(lines[2]));
    i32 copy[400];
    memcpy(copy, requests, sizeof copy);
    net_send_all(requests, (u32)count);
    for (i32 at = 0; at < count; at++) good += requests[at] == 0 && net_status(copy[at]) == 200;
    return joined("good ", digits(good));
  }
  if (same(what, "eval")) return text_or_code(js_eval(js_create(), TEXT(lines[1])));
  if (same(what, "wait")) return text_or_code(js_eval_async(js_create(), TEXT(lines[1])));
  if (same(what, "get")) { i32 context = js_create(); js_eval(context, TEXT(lines[1])); return text_or_code(js_get(context, TEXT(lines[2]))); }
  if (same(what, "apart")) { js_eval(js_create(), TEXT(lines[1])); return text_or_code(js_eval(js_create(), TEXT(lines[2]))); }
  if (same(what, "select") || same(what, "outer") || same(what, "attr")) {
    i32 found = html_select(html_parse(TEXT(lines[1]), TEXT("https://comics.example/a/b")), TEXT(lines[2]));
    if (found < 0) return coded(found);
    if (same(what, "attr")) return text_or_code(html_attr(found, TEXT(lines[3])));
    char *all = joined(digits(html_size(found)), "");
    for (i32 at = 0; at < html_size(found); at++) all = joined(joined(all, "|"), taken(same(what, "outer") ? html_outer(html_get(found, at)) : html_text(html_get(found, at))));
    return all;
  }
  if (same(what, "date")) {
    f64 found = parse_date(TEXT(lines[1]), TEXT(lines[2]), TEXT(lines[3] ? lines[3] : ""), TEXT(lines[4] ? lines[4] : ""));
    return digits((i32)found);
  }
  if (same(what, "remember")) { Out out = begin(); put_text(&out, lines[2]); return coded(defaults_set(TEXT(lines[1]), 4, finish(&out))); }
  if (same(what, "recall")) { i32 found = defaults_get(TEXT(lines[1])); if (found < 0) return coded(found); In in = opened(found); return get_text(&in); }
  if (same(what, "fill")) { for (i32 at = 0; at < 100000; at++) { Out out = begin(); put_text(&out, lines[1]); defaults_set(TEXT(digits(at)), 4, finish(&out)); top = out.start; } return "full"; }
  if (same(what, "draw")) { i32 request = loaded(lines[1]); i32 image = net_get_image(request); return image < 0 ? coded(image) : drawn(image); }
  if (same(what, "canvas")) return coded(canvas_new(number_of(lines[1]), number_of(lines[1])));
  if (same(what, "bounds")) return coded(read_buffer(js_create(), (u8 *)0xfffffff0, 100));
  if (same(what, "partial")) { Out out = begin(); put_text(&out, "x"); u8 *at = finish(&out); for (i32 count = 0; count < 5000; count++) send_partial(at); return "sent"; }
  return "?";
}

void EXPORT(start)(void) {}
void EXPORT(free_result)(u8 *at) { (void)at; }
u8 *EXPORT(get_page_list)(i32 manga, i32 chapter) { (void)manga, (void)chapter; return (u8 *)-2; }

u8 *EXPORT(get_search_manga_list)(i32 query, i32 page, i32 filters) {
  (void)page, (void)filters;
  split(taken(query), '\n', lines, 8);
  if (same(lines[0], "wild")) return (u8 *)0x7ffffff0;
  if (same(lines[0], "refuse")) return (u8 *)(i32)-(i32)number_of(lines[1]);
  if (same(lines[0], "say")) return message(lines[1]);
  if (same(lines[0], "long")) { u8 *at = room(16); u32 size = 0x7fffffff; memcpy(at, &size, 4); return at; }
  char *answer = done();
  Out out = begin();
  put_count(&out, 1), put_text(&out, "1"), put_text(&out, answer);
  for (i32 at = 0; at < 6; at++) put(&out, 0);
  for (i32 at = 0; at < 4; at++) put(&out, 0);
  put(&out, 0), put(&out, 0), put(&out, 0);
  return finish(&out);
}
