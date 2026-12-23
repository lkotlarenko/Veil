/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later
   The interface of Aidoku extensions, just large enough for the made-up extensions of the tests. */
#pragma clang diagnostic ignored "-Wunused-function"
typedef unsigned char u8;
typedef unsigned int u32;
typedef int i32;
typedef long long i64;
typedef double f64;
typedef float f32;

#define FROM(module, name) __attribute__((import_module(module), import_name(name)))
#define EXPORT(name) __attribute__((export_name(#name))) name
#define TEXT(value) (value), size_of(value)

FROM("env", "print") void print(const char *, u32);
FROM("env", "sleep") void nap(i32);
FROM("env", "send_partial_result") void send_partial(const u8 *);
FROM("std", "destroy") void destroy(i32);
FROM("std", "buffer_len") i32 buffer_len(i32);
FROM("std", "read_buffer") i32 read_buffer(i32, u8 *, u32);
FROM("std", "current_date") f64 current_date(void);
FROM("std", "utc_offset") i64 utc_offset(void);
FROM("std", "parse_date") f64 parse_date(const char *, u32, const char *, u32, const char *, u32, const char *, u32);
FROM("defaults", "get") i32 defaults_get(const char *, u32);
FROM("defaults", "set") i32 defaults_set(const char *, u32, i32, const u8 *);
FROM("net", "init") i32 net_init(i32);
FROM("net", "send") i32 net_send(i32);
FROM("net", "send_all") i32 net_send_all(i32 *, u32);
FROM("net", "set_url") i32 net_set_url(i32, const char *, u32);
FROM("net", "set_header") i32 net_set_header(i32, const char *, u32, const char *, u32);
FROM("net", "set_body") i32 net_set_body(i32, const char *, u32);
FROM("net", "data_len") i32 net_data_len(i32);
FROM("net", "read_data") i32 net_read_data(i32, u8 *, u32);
FROM("net", "get_status_code") i32 net_status(i32);
FROM("net", "get_header") i32 net_get_header(i32, const char *, u32);
FROM("net", "get_url") i32 net_get_url(i32);
FROM("net", "get_image") i32 net_get_image(i32);
FROM("net", "html") i32 net_html(i32);
FROM("net", "set_rate_limit") void net_rate_limit(i32, i32, i32);
FROM("html", "parse_fragment") i32 html_parse(const char *, u32, const char *, u32);
FROM("html", "select") i32 html_select(i32, const char *, u32);
FROM("html", "select_first") i32 html_first(i32, const char *, u32);
FROM("html", "attr") i32 html_attr(i32, const char *, u32);
FROM("html", "text") i32 html_text(i32);
FROM("html", "outer_html") i32 html_outer(i32);
FROM("html", "size") i32 html_size(i32);
FROM("html", "get") i32 html_get(i32, i32);
FROM("js", "context_create") i32 js_create(void);
FROM("js", "context_eval") i32 js_eval(i32, const char *, u32);
FROM("js", "context_eval_async") i32 js_eval_async(i32, const char *, u32);
FROM("js", "context_get") i32 js_get(i32, const char *, u32);
FROM("canvas", "new_context") i32 canvas_new(f32, f32);
FROM("canvas", "set_transform") i32 canvas_transform(i32, f32, f32, f32, f32, f32);
FROM("canvas", "copy_image") i32 canvas_copy(i32, i32, f32, f32, f32, f32, f32, f32, f32, f32);
FROM("canvas", "fill") i32 canvas_fill(i32, const u8 *, f32, f32, f32, f32);
FROM("canvas", "draw_text") i32 canvas_text(i32, const char *, u32, f32, f32, f32, i32, f32, f32, f32, f32);
FROM("canvas", "system_font") i32 canvas_font(i32);
FROM("canvas", "get_image") i32 canvas_image(i32);
FROM("canvas", "get_image_data") i32 canvas_data(i32);
FROM("canvas", "get_image_width") f32 canvas_width(i32);
FROM("canvas", "get_image_height") f32 canvas_height(i32);

extern u8 __heap_base;
static u8 *top;

static void *room(u32 size) {
  if (!top) top = &__heap_base;
  u8 *at = top;
  top += (size + 15) & ~15u;
  while ((u32)top > __builtin_wasm_memory_size(0) * 65536u)
    if (__builtin_wasm_memory_grow(0, 16) == (unsigned long)-1) __builtin_trap();
  return at;
}
void *memcpy(void *to, const void *from, unsigned long size) {
  for (u32 at = 0; at < size; at++) ((u8 *)to)[at] = ((const u8 *)from)[at];
  return to;
}
void *memset(void *to, int value, unsigned long size) {
  for (u32 at = 0; at < size; at++) ((u8 *)to)[at] = (u8)value;
  return to;
}
static u32 size_of(const char *text) { u32 size = 0; while (text[size]) size++; return size; }
static int same(const char *one, const char *two) {
  while (*one && *one == *two) one++, two++;
  return *one == *two;
}
/* What comes after a beginning, or nothing. */
static const char *after(const char *text, const char *start) {
  while (*start) if (*text++ != *start++) return 0;
  return text;
}

/* A text behind a number. The number is given back. */
static char *taken(i32 number) {
  if (number < 0) return 0;
  i32 size = buffer_len(number);
  char *text = room((u32)size + 1);
  read_buffer(number, (u8 *)text, (u32)size);
  text[size] = 0;
  destroy(number);
  return text;
}
static char *joined(const char *one, const char *two) {
  u32 a = size_of(one), b = size_of(two);
  char *text = room(a + b + 1);
  memcpy(text, one, a);
  memcpy(text + a, two, b);
  text[a + b] = 0;
  return text;
}
static char *digits(i32 value) {
  char *text = room(16), *at = text + 15;
  u32 rest = value < 0 ? -(u32)value : (u32)value;
  *at = 0;
  do *--at = (char)('0' + rest % 10); while (rest /= 10);
  if (value < 0) *--at = '-';
  return at;
}
static f32 number_of(const char *text) { f32 value = 0; while (*text >= '0' && *text <= '9') value = value * 10 + (f32)(*text++ - '0'); return value; }

/* --- Values that go out: eight bytes for the length, then the value. --- */

typedef struct { u8 *start, *at; } Out;
static Out begin(void) { Out out; out.start = room(1 << 20); out.at = out.start + 8; return out; }
static void put(Out *out, u8 value) { *out->at++ = value; }
static void put_count(Out *out, u32 value) { while (value > 127) put(out, (u8)(value | 128)), value >>= 7; put(out, (u8)value); }
static void put_big(Out *out, i64 value) {
  unsigned long long rest = ((unsigned long long)value << 1) ^ (unsigned long long)(value >> 63);
  while (rest > 127) put(out, (u8)(rest | 128)), rest >>= 7;
  put(out, (u8)rest);
}
static void put_float(Out *out, f32 value) { memcpy(out->at, &value, 4); out->at += 4; }
static void put_text(Out *out, const char *text) { u32 size = size_of(text); put_count(out, size); memcpy(out->at, text, size); out->at += size; }
static void maybe_text(Out *out, const char *text) { put(out, text != 0); if (text) put_text(out, text); }
static u8 *finish(Out *out) { u32 size = (u32)(out->at - out->start); memcpy(out->start, &size, 4); return out->start; }
static u8 *message(const char *text) {
  u32 size = size_of(text), total = size + 12, mark = 0xffffffff;
  u8 *start = room(total);
  memcpy(start, &mark, 4);
  memcpy(start + 8, &total, 4);
  memcpy(start + 12, text, size);
  return start;
}

/* --- Values that come in. --- */

typedef struct { u8 *at; } In;
static In opened(i32 number) { In in; in.at = (u8 *)taken(number); return in; }
static u32 get_count(In *in) { u32 value = 0, shift = 0; for (;; shift += 7) { u8 part = *in->at++; value |= (u32)(part & 127) << shift; if (part < 128) return value; } }
static i32 get_whole(In *in) { u32 value = get_count(in); return (i32)(value >> 1) ^ -(i32)(value & 1); }
static char *get_text(In *in) { u32 size = get_count(in); char *text = room(size + 1); memcpy(text, in->at, size); text[size] = 0; in->at += size; return text; }
static char *get_maybe(In *in) { return *in->at++ ? get_text(in) : 0; }
static f32 get_float(In *in) { f32 value; memcpy(&value, in->at, 4); in->at += 4; return value; }
static const char *get_table(In *in, const char *name) {
  const char *found = 0;
  for (u32 left = get_count(in); left; left--) { char *key = get_text(in), *value = get_text(in); if (same(key, name)) found = value; }
  return found;
}

static i32 loaded(const char *url) {
  i32 request = net_init(0);
  net_set_url(request, TEXT(url));
  return net_send(request) < 0 ? -1 : request;
}
