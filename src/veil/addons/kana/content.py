# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Everything there is to learn: the characters, how to remember them, and words made of them.

The memory aids and the list of words were written for Veil.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import cache
from typing import Any

from veil.core.i18n import N, glossary

HIRAGANA, KATAKANA = "h", "k"
SCRIPTS = {HIRAGANA: N("Hiragana"), KATAKANA: N("Katakana")}
_SHIFT = ord("ア") - ord("あ")

# Group, row, the hiragana of the row, and how each is written in Latin letters. "-" is a gap in the table.
_ROWS: tuple[tuple[str, str, str, str], ...] = (
    ("basic", "a", "あ い う え お", "a i u e o"),
    ("basic", "ka", "か き く け こ", "ka ki ku ke ko"),
    ("basic", "sa", "さ し す せ そ", "sa shi su se so"),
    ("basic", "ta", "た ち つ て と", "ta chi tsu te to"),
    ("basic", "na", "な に ぬ ね の", "na ni nu ne no"),
    ("basic", "ha", "は ひ ふ へ ほ", "ha hi fu he ho"),
    ("basic", "ma", "ま み む め も", "ma mi mu me mo"),
    ("basic", "ya", "や - ゆ - よ", "ya - yu - yo"),
    ("basic", "ra", "ら り る れ ろ", "ra ri ru re ro"),
    ("basic", "wa", "わ - ん - を", "wa - n - wo"),
    ("voiced", "ga", "が ぎ ぐ げ ご", "ga gi gu ge go"),
    ("voiced", "za", "ざ じ ず ぜ ぞ", "za ji zu ze zo"),
    ("voiced", "da", "だ ぢ づ で ど", "da di du de do"),
    ("voiced", "ba", "ば び ぶ べ ぼ", "ba bi bu be bo"),
    ("voiced", "pa", "ぱ ぴ ぷ ぺ ぽ", "pa pi pu pe po"),
    ("joined", "kya", "きゃ - きゅ - きょ", "kya - kyu - kyo"),
    ("joined", "sha", "しゃ - しゅ - しょ", "sha - shu - sho"),
    ("joined", "cha", "ちゃ - ちゅ - ちょ", "cha - chu - cho"),
    ("joined", "nya", "にゃ - にゅ - にょ", "nya - nyu - nyo"),
    ("joined", "hya", "ひゃ - ひゅ - ひょ", "hya - hyu - hyo"),
    ("joined", "mya", "みゃ - みゅ - みょ", "mya - myu - myo"),
    ("joined", "rya", "りゃ - りゅ - りょ", "rya - ryu - ryo"),
    ("joined", "gya", "ぎゃ - ぎゅ - ぎょ", "gya - gyu - gyo"),
    ("joined", "ja", "じゃ - じゅ - じょ", "ja - ju - jo"),
    ("joined", "bya", "びゃ - びゅ - びょ", "bya - byu - byo"),
    ("joined", "pya", "ぴゃ - ぴゅ - ぴょ", "pya - pyu - pyo"),
)
# Sounds from other languages. They only exist in katakana.
_NEW_ROWS: tuple[tuple[str, str, str, str], ...] = (
    ("new", "fa", "ファ フィ - フェ フォ", "fa fi - fe fo"),
    ("new", "ti", "- ティ - ディ デュ", "- ti - dhi dhu"),
    ("new", "wi", "- ウィ - ウェ ウォ", "- wi - we who"),
    ("new", "she", "シェ ジェ チェ ヴァ ヴ", "she je che va vu"),
)
GROUPS = {
    "basic": (N("Basic characters"), N("All others are made from these 46.")),
    "voiced": (N("With marks"), N("Two small strokes or a small circle change the sound: か ka becomes が ga, and は ha becomes ぱ pa.")),
    "joined": (N("Joined"), N("A small や, ゆ or よ melts into the character in front of it: き ki and ゃ ya become きゃ kya.")),
    "new": (N("For words from other languages"), N("Small vowels make sounds that Japanese did not have before.")),
}  # fmt: skip
# How a syllable is really written in Latin letters, where the name above is only there to tell two apart.
_SHOWN = {"di": "ji", "du": "zu", "wo": "o", "dhi": "di", "dhu": "du", "who": "wo"}
# What else counts as right. People learn different ways to write Japanese in Latin letters.
_ALSO = {
    "shi": "si", "chi": "ti", "tsu": "tu", "fu": "hu", "ji": "zi", "di": "di dji", "du": "du dzu", "wo": "wo", "n": "nn",
    "sha": "sya", "shu": "syu", "sho": "syo", "cha": "tya", "chu": "tyu", "cho": "tyo", "ja": "jya zya", "ju": "jyu zyu", "jo": "jyo zyo",
    "ti": "thi", "dhi": "dhi", "dhu": "dhu dyu", "who": "who", "she": "sye", "je": "jye zye", "che": "tye",
}  # fmt: skip

_VOWELS = {
    "a": N("like the a in “father”"), "i": N("like the ee in “see”, but short"), "u": N("like the oo in “food”, with flat lips"),
    "e": N("like the e in “bed”"), "o": N("like the o in “more”, but short"),
}  # fmt: skip
_SOUNDS = {
    "shi": N("like “she”, but short"), "chi": N("like the chee in “cheese”, but short"),
    "tsu": N("like the ts in “cats”, followed by a short u"),
    "fu": N("between “who” and “foo”: blow softly through both lips"),
    "n": N("like the n in “sing”. It is a beat of its own"),
    "wo": N("today just like お. It only marks the object of a sentence"),
    "di": N("just like じ. It is rare"), "du": N("just like ず. It is rare"),
}  # fmt: skip
_STARTS = {
    "r": N("a quick tap of the tongue, between r, l and d"), "sh": N("sh as in “ship”"), "ch": N("ch as in “cheese”"), "j": N("j as in “jeep”"),
    "g": N("g as in “go”"), "h": N("h as in “home”"), "y": N("y as in “yes”"), "ts": N("ts as in “cats”"), "f": N("a soft f with both lips"),
    "w": N("w as in “we”"), "v": N("v as in “very”"), "k": N("k as in “key”"), "s": N("s as in “sun”"), "t": N("t as in “ten”"), "n": N("n as in “no”"),
    "m": N("m as in “me”"), "z": N("z as in “zoo”"), "d": N("d as in “day”"), "b": N("b as in “bed”"), "p": N("p as in “pen”"),
}  # fmt: skip

_AIDS_H = {
    "a": N("An antenna on a curly apple: a is for apple."),
    "i": N("Two eels swimming side by side."),
    "u": N("Somebody bends forward and says “ooh”, with a hat floating above."),
    "e": N("An elegant bird with a feather on its head stands on one leg."),
    "o": N("A golf ball flies over the green next to the flag: “oh!”"),
    "ka": N("A kite with its tail, and a small bird that gets out of the way."),
    "ki": N("A key with two teeth and a round handle."),
    "ku": N("The open beak of a cuckoo."),
    "ke": N("A keg seen from the side, with a tap at the top."),
    "ko": N("Two short cords that belong together."),
    "sa": N("A sad smile under a cross. It has one line less than き."),
    "shi": N("A fishing hook. She caught a fish with it."),
    "su": N("A swing with a loop in its rope."),
    "se": N("Somebody sits with a child on the lap and says something."),
    "so": N("One long zigzag, like a thread when you sew."),
    "ta": N("A t on the left, and a small “a” made of two lines next to it."),
    "chi": N("A cheerful face seen from the side, with a cheeky chin. It looks to the right."),
    "tsu": N("One big wave: a tsunami."),
    "te": N("The hand of a waiter with a tray: “Tea?”"),
    "to": N("A toe with a splinter in it."),
    "na": N("Somebody kneels in front of a cross and ties a knot."),
    "ni": N("A knee next to a needle and thread."),
    "nu": N("Noodles that end in a loop. め has no loop."),
    "ne": N("A cat next to a post. Its tail ends in a neat curl."),
    "no": N("A no-entry sign."),
    "ha": N("A harp on the left, and somebody who plays it: “ha!”"),
    "hi": N("A wide grin: “hee hee!”"),
    "fu": N("Mount Fuji with a small cloud above."),
    "he": N("A hill. Head up on one side, and down on the other."),
    "ho": N("は with a hat on: “ho ho ho!”"),
    "ma": N("A mast with two sails and a rope with a loop: “Ma, look!”"),
    "mi": N("The number 21. Who is 21? Me!"),
    "mu": N("A cow with a curly tail and a horn: “moo!”"),
    "me": N("An eye with make-up on a messy morning. It has no loop, unlike ぬ."),
    "mo": N("A hook with two worms. That way you catch more."),
    "ya": N("A yak with its horns."),
    "yu": N("A unique fish that swims to the left."),
    "yo": N("A thumb that points up, with a yo-yo on its string."),
    "ra": N("A rabbit that sits up, with one ear bent."),
    "ri": N("Two reeds in the river."),
    "ru": N("A road with a loop at its end. ろ has none."),
    "re": N("Somebody leans on a post and stretches one leg out to relax."),
    "ro": N("A road without a loop."),
    "wa": N("A wasp next to a post, with a round body. Nothing curls at its end."),
    "n": N("Just like a handwritten n."),
    "wo": N("Somebody with bent knees steps into cold water: “Oh!”"),
}
_AIDS_K = {
    "a": N("An axe that cuts from above."),
    "i": N("An easel from the side."),
    "u": N("う with straight corners, like a hood."),
    "e": N("The steel beam of an elevator, seen from the front."),
    "o": N("A dancer on one leg who opens the arms: “olé!”"),
    "ka": N("か without the small bird, and with sharp corners."),
    "ki": N("The upper part of き: a key without its handle."),
    "ku": N("The long hat of a cook."),
    "ke": N("A K that fell a little to the side."),
    "ko": N("Two corners of a box: a corner store."),
    "sa": N("Three sardines on two sticks and a rack."),
    "shi": N("A face that looks up. Its eyes lie flat, and the smile rises to the right: she smiles."),
    "su": N("A hanger for your suit."),
    "se": N("せ without the inner line. Somebody who sells something."),
    "so": N("One needle and a long thread that comes down. Sewing goes from top to bottom."),
    "ta": N("ク with a line inside: a tag on the hat."),
    "chi": N("A cheerleader with both arms up."),
    "tsu": N("Two eyes stand upright, and the long line falls down like a wave: tsunami."),
    "te": N("A telephone pole with its wires."),
    "to": N("A totem pole with one arm."),
    "na": N("A knife, held upright."),
    "ni": N("Two lines. In Japanese, ni means two."),
    "nu": N("A crossing with a new road through the middle."),
    "ne": N("A necktie on a hanger, with a dot."),
    "no": N("One long nose."),
    "ha": N("Two halves that lean away from each other."),
    "hi": N("A heel that rests on the floor."),
    "fu": N("A flag without its pole, blowing in the wind."),
    "he": N("The same hill as in hiragana."),
    "ho": N("A holy cross with rays of light."),
    "ma": N("A mama's arm around a small child."),
    "mi": N("Do, re, mi: three notes that ring out."),
    "mu": N("The nose and mouth of a cow: “moo!”"),
    "me": N("An X that marks where the treasure is. Meet me there."),
    "mo": N("も with straight lines. More worms on a bent hook."),
    "ya": N("や without the small line: a yak with one horn."),
    "yu": N("A U-boat with its tower."),
    "yo": N("The letter E, seen in a mirror: “Yo, wrong way!”"),
    "ra": N("A rack with a rounded shelf."),
    "ri": N("り again, with straighter reeds."),
    "ru": N("Two roots of a tree. One turns up."),
    "re": N("A ray of light that bounces off the floor."),
    "ro": N("A square robot mouth."),
    "wa": N("A wine glass without its stem."),
    "n": N("One eye lies flat, and the line rises to the right. It looks up and ends high."),
    "wo": N("A flag フ with one more line: “Oh, two of them!”"),
}
AIDS = {HIRAGANA: _AIDS_H, KATAKANA: _AIDS_K}

# Characters that people mix up, and what tells them apart.
PAIRS: tuple[tuple[str, str], ...] = (
    ("シ ツ", N("The short lines of シ lie flat, and its long line goes up. In ツ they stand, and the long line comes down.")),
    ("ソ ン", N("ソ comes down from the top. ン goes up from the bottom.")),
    ("ぬ め", N("ぬ ends in a loop. め stays open.")),
    ("わ れ ね", N("The end of わ turns in, that of れ turns out, and ね makes a loop.")),
    ("さ き ち", N("き has two lines at the top and さ has one. ち looks to the other side.")),
    ("ろ る", N("る ends in a loop. ろ stays open.")),
    ("ク ケ タ ヌ", N("ク is open, タ has a line inside, ヌ is crossed, and the line of ケ sticks out to the right.")),
    ("は ほ", N("ほ has one line more at the top, and nothing sticks out above it.")),
    ("い り", N("The left line of い is the longer one. In り, it is the right one.")),
    ("ア マ", N("The second line of ア bends to the left. That of マ is only a short stroke.")),
    ("ウ ワ フ", N("ウ has a line on its top, ワ has a short left side, and フ has none.")),
    ("コ ユ ヨ", N("コ has two sides, ユ has a longer floor, and ヨ has a line in the middle.")),
    ("ナ メ", N("ナ has a level line. メ is crossed from the side.")),
    ("ラ テ", N("The long line of ラ starts at the end of the line above, that of テ in its middle.")),
    ("す む", N("The loop of す hangs in the middle. む has a tail and a dot at the side.")),
    ("ま ほ", N("ま has no line at its left.")),
)  # fmt: skip

# Words of beginners. Every basic character is in at least one of them.
_WORDS = glossary("""
あい love|いえ house|うえ above|あお blue|え picture|かお face|かき persimmon|きく chrysanthemum; to listen|いけ pond|こえ voice
あき autumn|えき station|くうき air|おおきい big|かさ umbrella|しお salt|すし sushi|せき seat; cough|そこ there|あさ morning|いす chair
うそ lie|さけ salmon; rice wine|すき liking something|おいしい tasty|くさ grass|せかい world|たこ octopus; kite|ちち father|つき moon
て hand|とし year; age|くち mouth|くつ shoes|たかい high; expensive|ちかい near|うち home|そと outside|とけい clock|なつ summer|にく meat
いぬ dog|ねこ cat|この this|なに what|さかな fish|ぬの cloth|あなた you|おかね money|にし west|はな flower; nose|ひと person
ふね ship|へそ navel|ほし star|はし chopsticks; bridge|ひこうき aeroplane|ほそい thin|へた unskilled|まち town|みみ ear|むし insect|め eye
もも peach|うみ sea|のみもの drink|たべもの food|むすめ daughter|まめ bean|あめ rain; sweets|くも cloud; spider|やま mountain|ゆき snow|よる night
やすい cheap|ゆめ dream|へや room|おゆ hot water|さくら cherry blossom|とり bird|くるま car|これ this one|いろ colour|そら sky|もり forest
はれ clear sky|しろい white|くろい black|れきし history|わたし I|かわ river|ほん book|みかん mandarin|にほん Japan|せんせい teacher
わに crocodile|でんわ telephone|かぎ key|みず water|ごはん rice; meal|かぜ wind; a cold|ひざ knee|ぞう elephant|だれ who|でんき electricity
こども child|かばん bag|てがみ letter|ともだち friend|たまご egg|うさぎ rabbit|めがね glasses|かぞく family|ひだり left|みぎ right
ぶた pig|べんとう packed lunch|ぼうし hat|えんぴつ pencil|さんぽ walk|てんぷら tempura|ぱくぱく eating with appetite|ぺこぺこ very hungry|はなぢ nosebleed|つづく to continue
おちゃ tea|きょう today|しゃしん photo|りょこう journey|ひゃく hundred|ぎゅうにゅう cow's milk|じしょ dictionary|ちゅうごく China|びょういん hospital|きゅう nine
しゅくだい homework|みょうじ family name|にんぎょう doll|じゃがいも potato|りゅう dragon|さんみゃく mountain range|はっぴょう presentation|ろっぴゃく six hundred|じゅう ten|こんにゃく konjac
がっこう school|きって stamp|ざっし magazine|まって wait|ちょっと a little|きっぷ ticket|にっき diary|もっと more
おかあさん mother|おとうさん father|おにいさん older brother|おねえさん older sister|とうきょう Tokyo|ありがとう thank you|おはよう good morning|さようなら goodbye|おやすみ good night|すみません excuse me
アイス ice cream|ココア cocoa|ケーキ cake|キウイ kiwi|カヌー canoe|スキー ski|アジア Asia|タクシー taxi|テスト test|トマト tomato
ナイフ knife|ネクタイ tie|ノート notebook|カメラ camera|ミルク milk|メモ note|ハム ham|ヒーター heater|フランス France|ホテル hotel
ヘア hair|マスク mask|ムース mousse|モーター motor|タイヤ tyre|ユニフォーム uniform|ヨーロッパ Europe|ラーメン ramen|リモコン remote control|ルール rule
レストラン restaurant|ロシア Russia|ワイン wine|パン bread|サラダ salad|セーター sweater|ソース sauce|チーズ cheese|ツアー tour|エアコン air conditioner
オレンジ orange|ウール wool|コーヒー coffee|テレビ television|ドア door|バナナ banana|ピアノ piano|プール swimming pool|ペン pen|ポスト letter box
ゲーム game|ゴルフ golf|ガラス glass|ギター guitar|グラス drinking glass|ズボン trousers|ゼロ zero|ビール beer|ブラジル Brazil|ベッド bed
ボール ball|ダンス dance|デパート department store|パソコン computer|ピザ pizza|ジュース juice|シャツ shirt|チョコレート chocolate|ニュース news|キャベツ cabbage
シャワー shower|ジョギング jogging|メニュー menu|コンピューター computer|キャンプ camping|チャンネル channel|ショー show|ギャラリー gallery|ジャム jam|ヒューズ fuse
サッカー football|コップ cup|バッグ bag|カップ mug|ロボット robot|ネット net|チケット ticket|クッキー biscuit|インターネット internet|スーパー supermarket
ファン fan|フィルム film|カフェ café|フォーク fork|パーティー party|ウィーン Vienna|ウェブ web|シェフ chef|ジェット jet|チェス chess
ディスク disk|デュエット duet|ウォッカ vodka|ヴァイオリン violin|ヌードル noodles|マヨネーズ mayonnaise|ヤング young|ヒョウ leopard|リュック backpack|サンタ Santa Claus
てをあらう to wash one's hands|みずをのむ to drink water|かぐ furniture|げんき healthy; lively|へび snake|くび neck|きゃく guest|ぎゃく opposite|じょうず skilled|ひょう hail
さんびゃく three hundred|りゃくご abbreviation|ひゅうひゅう whistling, like the wind|りんご apple|げつようび Monday|バーベキュー barbecue|ティッシュ tissue|チューリップ tulip|ミュージック music|インタビュー interview
ゾーン zone|レギュラー regular|ダイビング diving|ビタミン vitamin|ペット pet|ガソリン petrol|グループ group|ゴール goal|ズーム zoom|ゼリー jelly
""")


@dataclass(frozen=True)
class Kana:
    id: str
    sign: str
    romaji: str
    answers: tuple[str, ...]
    script: str
    group: str
    row: str
    column: int
    sound: str
    aid: str
    twin: str  # The same sound in the other script.


@dataclass(frozen=True)
class Word:
    kana: str
    romaji: str
    meaning: str
    parts: tuple[str, ...]  # The ids that somebody must know to read it.


def _katakana(text: str) -> str:
    return "".join(chr(ord(sign) + _SHIFT) if "ぁ" <= sign <= "ゖ" else sign for sign in text)


def _plain(sign: str) -> str:
    """Return the character without its marks, such as か for が."""
    for step in (1, 2):
        if chr(ord(sign) - step) in "かきくけこさしすせそたちつてとはひふへほ":
            return chr(ord(sign) - step)
    return sign


def _sound(name: str) -> str:
    if name in _SOUNDS:
        return _SOUNDS[name]
    shown = _SHOWN.get(name, name)
    start = shown.rstrip("aiueo")
    if len(start) > 1 and start.endswith("y"):
        return N("{start} and y in one breath, then {vowel}", start=start[:-1], vowel=_VOWELS[shown[-1]])
    vowel = _VOWELS[shown[-1]]
    return N("{start}, then {vowel}", start=_STARTS[start], vowel=vowel) if start in _STARTS else vowel


def _aid(script: str, group: str, name: str, sign: str, names: dict[str, str]) -> str:
    if group == "basic":
        return AIDS[script][name]
    if group == "voiced":
        base = _plain(sign if script == HIRAGANA else chr(ord(sign) - _SHIFT))
        shown = _katakana(base) if script == KATAKANA else base
        values = {"base": f"{shown} {names[base]}", "made": f"{sign} {_SHOWN.get(name, name)}"}
        if name.startswith("p"):
            return N("{base} with a small circle becomes {made}.", **values)
        return N("{base} with two small strokes becomes {made}.", **values)
    if len(sign) == 1:
        return N("ウ with two small strokes becomes {sign}.", sign=sign)
    if group == "new":
        return N(
            "{first} and a small vowel are said as one: {sound}.", first=sign[0], sound=_SHOWN.get(name, name)
        )
    return N(
        "{first} and a small {small} are said as one: {sound}.",
        first=sign[0],
        small=sign[1],
        sound=_SHOWN.get(name, name),
    )


def _make() -> dict[str, Kana]:
    found: dict[str, Kana] = {}
    names = {
        sign: name
        for _group, _row, signs, romaji in _ROWS
        for sign, name in zip(signs.split(), romaji.split(), strict=True)
    }
    for script in SCRIPTS:
        for group, row, signs, romaji in (*_ROWS, *(_NEW_ROWS if script == KATAKANA else ())):
            for column, (sign, name) in enumerate(zip(signs.split(), romaji.split(), strict=True)):
                if sign == "-":
                    continue
                sign = _katakana(sign) if script == KATAKANA else sign
                shown = _SHOWN.get(name, name)
                other = KATAKANA if script == HIRAGANA else HIRAGANA
                found[f"{script}-{name}"] = Kana(
                    f"{script}-{name}", sign, shown, tuple(dict.fromkeys((shown, *_ALSO.get(name, "").split()))),
                    script, group, row, column, _sound(name), _aid(script, group, name, sign, names),
                    "" if group == "new" else f"{other}-{name}",
                )  # fmt: skip
    return found


KANA = _make()
_BY_SIGN = {kana.sign: kana for kana in KANA.values()}


def split(text: str) -> list[str]:
    """Cut a word into characters as they are learned. っ and ー stay for themselves."""
    parts: list[str] = []
    for sign in text:
        if parts and parts[-1] + sign in _BY_SIGN:
            parts[-1] += sign
        else:
            parts.append(sign)
    return parts


def romaji(text: str) -> str:
    """Write a word in Latin letters."""
    out = ""
    double = False
    for part in split(text):
        if part in "っッ":
            double = True
        elif part == "ー":
            out += out[-1:]
        else:
            piece = _BY_SIGN[part].romaji
            out += ("t" if piece.startswith("ch") else piece[0]) * double + piece
            double = False
    return out


@cache
def words() -> tuple[Word, ...]:
    found = []
    for text, meaning in _WORDS.items():
        parts = dict.fromkeys(_BY_SIGN[part].id for part in split(text) if part in _BY_SIGN)
        found.append(Word(text, romaji(text), meaning, tuple(parts)))
    return tuple(found)


def public() -> dict[str, Any]:
    """Everything for the page."""
    return {
        "groups": [{"id": key, "name": name, "text": text} for key, (name, text) in GROUPS.items()],
        "kana": [asdict(kana) for kana in KANA.values()],
        "words": [asdict(word) for word in words()],
        "pairs": [{"ids": [_BY_SIGN[sign].id for sign in signs.split()], "text": text} for signs, text in PAIRS],
    }  # fmt: skip
