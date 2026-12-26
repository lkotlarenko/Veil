/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A small Japanese voice that is calculated, for devices without one of their own. It needs no recordings and no internet.
//
// It works like a mouth: a buzz (the vocal cords) or a hiss (air) goes through a few resonances (the shape of the mouth).
// Every sound is a list of moments that say where the resonances are, and everything between two moments is a smooth way.

export const RATE = 24000;
/** Longer texts are cut off, so that nothing can take long. */
export const MOST = 80;
const MORA = 0.165;

/** The resonances of the vowels in Hz. @type {Record<string, [number, number, number]>} */
const VOWELS = { a: [780, 1280, 2650], i: [300, 2350, 3100], u: [340, 1350, 2350], e: [500, 2000, 2700], o: [490, 880, 2650] };

/** All characters by their consonant and vowel. @type {Map<string, [string, string]>} */
const SOUNDS = new Map();
for (const [consonant, signs] of /** @type {[string, string][]} */ ([
  ['', 'あいうえお'], ['k', 'かきくけこ'], ['s', 'さ-すせそ'], ['t', 'た--てと'], ['n', 'なにぬねの'], ['h', 'は--へほ'], ['m', 'まみむめも'], ['y', 'や-ゆ-よ'], ['r', 'らりるれろ'], ['w', 'わ----'],
  ['g', 'がぎぐげご'], ['z', 'ざ-ずぜぞ'], ['d', 'だ--でど'], ['b', 'ばびぶべぼ'], ['p', 'ぱぴぷぺぽ'], ['sh', '-し---'], ['ch', '-ち---'], ['ts', '--つ--'], ['hy', '-ひ---'], ['f', '--ふ--'], ['j', '-じ---'],
  ['j', '-ぢ---'], ['z', '--づ--'], ['', '----を'], ['b', '--ゔ--'],
])) [...signs].forEach((sign, at) => { if (sign !== '-') SOUNDS.set(sign, [consonant, 'aiueo'[at]]); });
const SMALL = { ゃ: 'a', ゅ: 'u', ょ: 'o', ぁ: 'a', ぃ: 'i', ぅ: 'u', ぇ: 'e', ぉ: 'o' };

/**
 * Cut a text into the beats of Japanese. ``Q`` is the short stop, ``N`` the sound of ん, and ``-`` makes the vowel longer.
 * @param {string} text @returns {[string, string][]} a consonant and a vowel for each
 */
export function beats(text) {
  /** @type {[string, string][]} */
  const found = [];
  for (const raw of [...text].slice(0, MOST)) {
    const code = raw.charCodeAt(0);
    const sign = code >= 0x30a1 && code <= 0x30f6 ? String.fromCharCode(code - 0x60) : raw;
    const last = found.at(-1);
    const small = SMALL[/** @type {keyof typeof SMALL} */ (sign)];
    if (small && last) {
      const [consonant, vowel] = last;
      // きゃ keeps a y, しゃ has one already, and ファ or ティ only change the vowel.
      const soft = 'ゃゅょ'.includes(sign) && !['sh', 'ch', 'j'].includes(consonant);
      last[0] = soft ? `${consonant.replace('hy', 'h')}Y` : consonant === '' && vowel === 'u' ? 'w' : consonant;
      last[1] = small;
    } else if (sign === 'っ') found.push(['Q', '']);
    else if (sign === 'ん') found.push(['N', '']);
    else if (sign === 'ー') { if (last && last[1]) found.push(['-', last[1]]); }
    else if (SOUNDS.has(sign)) {
      const [consonant, vowel] = /** @type {[string, string]} */ (SOUNDS.get(sign));
      // おう and えい are said as long vowels.
      if (consonant === '' && last && (last[1] === vowel || (last[1] === 'o' && sign === 'う') || (last[1] === 'e' && sign === 'い'))) found.push(['-', last[1]]);
      else found.push([consonant, vowel]);
    } else if (/[\s、。！？!?,.・]/.test(sign) && last && last[0] !== ' ') found.push([' ', '']);
  }
  return found;
}

/**
 * One moment. ``f`` are resonances, ``voice``, ``breath`` and ``hiss`` say how loud each source is, ``at`` and ``wide`` where the hiss lies, and ``nose`` whether the air leaves through the nose.
 * @typedef {{ t: number, f1: number, f2: number, f3: number, voice: number, breath: number, hiss: number, at: number, wide: number, nose: number }} Moment
 */

/** Those that hardly move. Without them, everything would sound as if it came through a wall. */
const HIGH = [3700, 4600, 5600, 6700, 7800, 9000, 10300];

/** Hisses: where, how wide, how loud. @type {Record<string, [number, number, number]>} */
const HISS = { s: [6800, 2600, 0.5], sh: [3300, 1300, 0.62], hy: [3300, 700, 0.7], f: [1700, 3000, 0.25] };

/** @param {[string, string][]} all @returns {{ moments: Moment[], length: number }} */
function plan(all) {
  let now = 0.03;
  /** @type {Moment} */
  let state = { t: 0, f1: 500, f2: 1500, f3: 2600, voice: 0, breath: 0, hiss: 0, at: 5000, wide: 2000, nose: 0 };
  /** @type {Moment[]} */
  const moments = [{ ...state }];
  /** Reach something after a while. @param {number} wait @param {Partial<Moment>} change */
  const to = (wait, change) => { now += wait; state = { ...state, ...change, t: now }; moments.push({ ...state }); };
  /** @param {[number, number, number]} f */
  const mouth = ([f1, f2, f3]) => ({ f1, f2, f3 });

  all.forEach(([consonant, vowel], index) => {
    const begin = now;
    const start = consonant.replace('Y', '');
    const soft = consonant.includes('Y');
    const target = VOWELS[vowel] || VOWELS.a;
    const [, v2, v3] = soft ? VOWELS.i : target;
    const after = all[index + 1]?.[0].replace('Y', '') || '';
    const last = index === all.length - 1 || after === ' ';
    /** The mouth just after a consonant that is made at a certain place. @param {number} f1 @param {number} place @param {number} pull @param {number} third @returns {[number, number, number]} */
    const near = (f1, place, pull, third = v3) => [f1, place + (v2 - place) * pull, third];
    /** Into the vowel. @param {number} time */
    const open = time => {
      if (soft) to(0.05, { ...mouth([300, 2300, 3000]), voice: 0.9, breath: 0, hiss: 0, nose: 0 });
      to(soft ? 0.075 : time, { ...mouth(target), voice: 1, breath: 0.015, hiss: 0, nose: 0 });
    };
    /** Nothing is heard while the mouth is shut. @param {number} time @param {number} hum */
    const shut = (time, hum = 0) => {
      to(0.018, { voice: hum, breath: 0, hiss: 0, f1: 260 });
      to(Math.max(0.005, time - 0.018), {});
    };
    /** The mouth opens with a small bang. @param {number} at @param {number} wide @param {number} loud @param {number} time @param {number} [breath] the air that follows it at once */
    const burst = (at, wide, loud, time, breath = 0) => {
      to(0.001, { at, wide, hiss: 0 });
      to(0.002, { hiss: loud, breath: breath * 0.6 });
      to(time, { hiss: loud * 0.6, breath });
      to(0.012, { hiss: 0 });
    };

    if (consonant === ' ') { to(0.05, { voice: 0, breath: 0, hiss: 0 }); to(0.2, {}); return; }
    if (consonant === 'Q') {
      if (['s', 'sh', 'f', 'hy'].includes(after)) { const [at, wide, loud] = HISS[after]; to(0.03, { voice: 0, breath: 0 }); to(0.001, { at, wide }); to(0.04, { hiss: loud * 0.7 }); to(MORA - 0.05, {}); } else { shut(0.03); to(MORA - 0.02, {}); }
      return;
    }
    if (consonant === 'N') {
      const lips = ['m', 'b', 'p'].includes(after);
      const back = ['k', 'g', ''].includes(after);
      to(0.05, { f1: 270, f2: lips ? 1000 : back ? 1250 : 1500, f3: 2300, voice: 0.62, nose: 1, breath: 0, hiss: 0 });
      to(MORA - (last ? 0 : 0.05), {});
      if (last) to(0.09, { voice: 0 });
      return;
    }
    if (consonant === '-') {
      to(MORA * 0.95, { ...mouth(target) });
      if (last) to(0.1, { voice: 0, breath: 0 });
      return;
    }

    if (start === '') {
      if (state.voice < 0.1) { to(0.001, mouth(target)); to(0.03, { voice: 1, breath: 0.015 }); } else to(0.07, { ...mouth(target), voice: 1, nose: 0 });
    } else if (start === 'k' || start === 'g') {
      const place = v2 > 1900 ? v2 + 200 : v2 > 1200 ? v2 + 250 : v2 + 150;
      shut(start === 'k' ? 0.065 : 0.045, start === 'g' ? 0.22 : 0);
      to(0.001, mouth(near(280, place, 0.1, Math.min(v3, place + 550))));
      burst(place * 0.92, 260, start === 'k' ? 1.3 : 0.6, start === 'k' ? 0.016 : 0.008, start === 'k' ? 0.8 : 0);
      if (start === 'k') to(0.018, { breath: 0.6, f1: 400 });
      to(0.012, { voice: 0.8 });
      open(0.045);
    } else if (start === 't' || start === 'd') {
      shut(start === 't' ? 0.07 : 0.05, start === 'd' ? 0.24 : 0);
      to(0.001, mouth(near(280, 1800, 0.25, 2850)));
      burst(4300, 2200, start === 't' ? 0.6 : 0.35, start === 't' ? 0.01 : 0.006, start === 't' ? 0.4 : 0);
      to(0.01, { voice: 0.85 });
      open(0.045);
    } else if (start === 'p' || start === 'b') {
      shut(start === 'p' ? 0.075 : 0.05, start === 'b' ? 0.24 : 0);
      to(0.001, mouth(near(260, 850, 0.45, 2250)));
      burst(1000, 1500, start === 'p' ? 0.35 : 0.16, 0.006, start === 'p' ? 0.3 : 0);
      to(0.01, { voice: 0.85 });
      open(0.04);
    } else if (['s', 'sh', 'ts', 'ch', 'z', 'j'].includes(start)) {
      const kind = ['s', 'ts', 'z'].includes(start) ? 's' : 'sh';
      const [at, wide, loud] = HISS[kind];
      const buzz = start === 'z' || start === 'j';
      const hard = start === 'ts' || start === 'ch' || (buzz && state.voice < 0.1) || start === 'j';
      const time = buzz ? 0.05 : hard ? 0.055 : 0.135;
      if (hard) shut(buzz ? 0.035 : 0.06, buzz ? 0.22 : 0); else to(0.02, { voice: buzz ? 0.25 : 0, breath: 0 });
      to(0.001, { ...mouth(near(290, kind === 's' ? 1700 : 2100, 0.3, 2750)), at, wide });
      to(hard ? 0.004 : 0.03, { hiss: loud * (buzz ? 0.6 : 1) });
      to(time, { voice: buzz ? 0.3 : 0 });
      to(0.018, { hiss: loud * 0.15, voice: 0.6 });
      open(0.045);
    } else if (start === 'h' || start === 'hy' || start === 'f') {
      const kind = start === 'f' ? 'f' : start === 'hy' || soft || vowel === 'i' ? 'hy' : '';
      to(0.02, { voice: 0 });
      to(0.012, { ...mouth(start === 'f' ? near(320, 1000, 0.6, 2300) : soft ? VOWELS.i : target), at: kind ? HISS[kind][0] : 2000, wide: kind ? HISS[kind][1] : 1500 });
      to(0.02, { breath: start === 'f' ? 0.2 : kind ? 0.3 : 0.9, hiss: kind ? HISS[kind][2] : 0 });
      to(0.055, {});
      to(0.022, { voice: 0.7, hiss: 0, breath: 0.12 });
      open(0.03);
    } else if (start === 'n' || start === 'm') {
      const place = start === 'n' ? 1750 : 950;
      to(0.02, { f1: 260, f2: start === 'n' ? 1550 : 1000, f3: 2350, voice: 0.7, nose: 1, breath: 0, hiss: 0 });
      to(0.065, {});
      to(0.012, { ...mouth(near(soft || vowel === 'i' ? 290 : 380, place, start === 'n' ? 0.3 : 0.5)), nose: 0.5, voice: 0.85 });
      open(0.045);
    } else if (start === 'r') {
      // The tongue only touches the roof of the mouth for a moment.
      if (state.voice < 0.1) { to(0.001, mouth([330, 1500, 2350])); to(0.05, { voice: 0.55 }); } else to(0.022, { ...mouth(near(330, 1800, 0.5, 2600)), voice: 0.3 });
      to(0.016, {});
      to(0.01, { voice: 0.8, f1: 400 });
      open(0.035);
    } else {
      const glide = start === 'y' ? /** @type {[number, number, number]} */ ([290, 2350, 3050]) : /** @type {[number, number, number]} */ ([310, 720, 2250]);
      if (state.voice < 0.1) { to(0.001, mouth(glide)); to(0.03, { voice: 0.75 }); } else to(0.04, { ...mouth(glide), voice: 0.75, nose: 0 });
      to(0.035, {});
      to(0.07, { ...mouth(target), voice: 1 });
    }
    to(Math.max(0.05, MORA - (now - begin) + (all.length === 1 ? 0.13 : last ? 0.05 : 0)), {});
    if (last) to(0.09, { voice: 0, breath: 0 });
  });
  to(0.05, { voice: 0, breath: 0, hiss: 0 });
  return { moments, length: now };
}

/** A resonance: what is near its frequency gets louder. */
class Resonance {
  constructor() { this.a = 1; this.b = 0; this.c = 0; this.one = 0; this.two = 0; }

  /** @param {number} frequency @param {number} width */
  tune(frequency, width) {
    const radius = Math.exp(-Math.PI * width / RATE);
    this.c = -radius * radius;
    this.b = 2 * radius * Math.cos(2 * Math.PI * frequency / RATE);
    this.a = 1 - this.b - this.c;
  }

  /** @param {number} value */
  run(value) {
    const out = this.a * value + this.b * this.one + this.c * this.two;
    this.two = this.one;
    this.one = out;
    return out;
  }
}

/** Say a text written in kana. The same text always gives the same sound. @param {string} text @returns {Float32Array<ArrayBuffer>} */
export function speak(text) {
  const all = beats(text);
  const { moments, length } = plan(all);
  const count = all.length ? Math.ceil(length * RATE) : 0;
  const out = new Float32Array(count);
  const tract = Array.from({ length: 3 + HIGH.length }, () => new Resonance());
  HIGH.forEach((frequency, index) => tract[3 + index].tune(frequency, 160 + frequency / 25));
  const nose = new Resonance();
  nose.tune(270, 90);
  const hiss = [new Resonance(), new Resonance()];
  let seed = 20260;
  const noise = () => { seed = (Math.imul(seed, 1103515245) + 12345) & 0x7fffffff; return seed / 0x3fffffff - 1; };
  let place = 0;
  let phase = 0;
  let tilt = 0;
  let before = 0;
  let loudest = 0;
  /** @type {Moment} */
  const now = { ...moments[0] };
  const names = /** @type {(keyof Moment)[]} */ (Object.keys(now));
  for (let index = 0; index < count; index += 1) {
    const t = index / RATE;
    if (index % 48 === 0) {
      while (place < moments.length - 2 && moments[place + 1].t <= t) place += 1;
      const [from, next] = [moments[place], moments[place + 1]];
      const part = Math.min(1, Math.max(0, (t - from.t) / Math.max(1e-6, next.t - from.t)));
      for (const name of names) now[name] = from[name] + (next[name] - from[name]) * part;
      tract[0].tune(now.f1, 60 + 60 * now.nose + 60 * now.breath);
      tract[1].tune(now.f2, 80 + 120 * now.nose);
      tract[2].tune(now.f3, 130 + 120 * now.nose);
      hiss[0].tune(now.at, now.wide);
      hiss[1].tune(now.at * 1.25, now.wide * 1.4);
    }
    // The first beat is lower than the others, and the voice sinks slowly to the end.
    const rise = Math.min(1, t / (MORA * 1.3));
    const pitch = all.length === 1 ? 152 - 26 * t / length : 126 + 26 * rise - 30 * t / length;
    phase += (pitch * (1 + 0.006 * Math.sin(t * 31))) / RATE;
    if (phase >= 1) phase -= 1;
    const wave = phase < 0.6 ? 2 * (phase / 0.6) - 3 * (phase / 0.6) ** 2 : 0;
    // The upper resonances carry most of what tells the sounds apart, so they are made stronger.
    const buzz = (wave - 0.75 * tilt) * 2.2;
    tilt = wave;
    const air = noise();
    const source = buzz * now.voice + air * now.breath * 0.5 + air * now.voice * 0.02;
    let sound = source;
    for (const part of tract) sound = part.run(sound);
    const through = nose.run(source * now.nose);
    sound = sound * (1 - 0.2 * now.nose) + through * 0.35;
    const rough = noise() * now.hiss;
    const sharp = rough - before;
    before = rough;
    const value = sound + (hiss[0].run(sharp) + hiss[1].run(sharp) * Math.min(0.5, now.wide / 5000)) * 0.9;
    out[index] = value;
    loudest = Math.max(loudest, Math.abs(value));
  }
  if (loudest) for (let index = 0; index < count; index += 1) out[index] *= 0.8 / loudest;
  return out;
}

/** The sound as a file that every browser can play. @param {string} text @returns {Uint8Array<ArrayBuffer>} */
export function wave(text) {
  const sound = speak(text);
  const data = new DataView(new ArrayBuffer(44 + sound.length * 2));
  /** @param {number} at @param {string} word */
  const put = (at, word) => [...word].forEach((letter, index) => data.setUint8(at + index, letter.charCodeAt(0)));
  put(0, 'RIFF'); data.setUint32(4, 36 + sound.length * 2, true); put(8, 'WAVEfmt '); data.setUint32(16, 16, true); data.setUint16(20, 1, true); data.setUint16(22, 1, true);
  data.setUint32(24, RATE, true); data.setUint32(28, RATE * 2, true); data.setUint16(32, 2, true); data.setUint16(34, 16, true); put(36, 'data'); data.setUint32(40, sound.length * 2, true);
  sound.forEach((value, index) => data.setInt16(44 + index * 2, Math.round(value * 32767), true));
  return new Uint8Array(data.buffer);
}
