# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What comes after the characters: words from other languages, short sentences, and words that differ in one beat.

Everything here was written for Veil. In the sentences, "_" stands between two words.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import cache
from typing import Any

from veil.addons.kana.content import BY_SIGN, KATAKANA, romaji, split, words
from veil.core.i18n import glossary

# How these three are said when they stand alone behind a word.
PARTICLES = {"は": "わ", "へ": "え", "を": "お"}

# More words that Japanese took from other languages. The first list in content.py has some, too.
_LOANWORDS = glossary("""
アイロン iron for clothes|アパート flat|アルバイト part-time job|アンケート survey|エスカレーター escalator|エレベーター lift|オートバイ motorcycle|カーテン curtain
カレー curry|カレンダー calendar|キーボード keyboard|ケーブル cable|コンサート concert|コンビニ convenience store|コンセント power socket|サイズ size
サービス service|サイン signature|サンドイッチ sandwich|シャンプー shampoo|スーツ suit|スカート skirt|スプーン spoon|スポーツ sports
スマホ smartphone|ソファー sofa|タオル towel|ダイエット diet|デザート dessert|デザイン design|トイレ toilet|トンネル tunnel
ドライブ drive|ハンバーガー hamburger|バター butter|バイク motorbike|パスポート passport|ビデオ video|ファイル file|プレゼント gift
ホッチキス stapler|ボタン button|マンション block of flats|メール e-mail|ヨーグルト yoghurt|ラジオ radio|リズム rhythm|レシート receipt
レモン lemon|ワイシャツ dress shirt|アンテナ antenna|エネルギー energy|オリンピック Olympic Games|キロ kilo|クラス class|サングラス sunglasses
シャープペンシル mechanical pencil|ジーンズ jeans|スケジュール schedule|スリッパ slippers|チーム team|ドレス dress|ニックネーム nickname|ハンカチ handkerchief
パンフレット brochure|フライパン frying pan|ベルト belt|ポケット pocket|マナー manners|ミシン sewing machine|メートル metre|ランドセル school bag
""")

# Two words that only differ in the length of a sound, or in a short stop. The words of a pair follow each other.
_CONTRASTS = glossary("""
おばさん aunt|おばあさん grandmother|おじさん uncle|おじいさん grandfather|ゆき snow|ゆうき courage|くつ shoes|くつう pain
いえ house|いいえ no|とり bird|とおり street|せかい world|せいかい correct answer|へや room|へいや plain, flat land
め eye|めい niece|くろ black|くろう trouble, effort|しゅじん husband|しゅうじん prisoner|そこ there|そうこ warehouse
きて come here|きって stamp|かた shoulder|かった bought; won|おと sound|おっと husband, of one's own|さか slope|さっか author
まち town|マッチ match for a fire|もと origin|もっと more|いた board|いった went; said|さき tip; ahead|さっき a moment ago
ぶか somebody who works for you|ぶっか prices|かこ past|かっこ brackets|ちず map|チーズ cheese|ビル tall building|ビール beer
すき liking something|スキー ski|かど corner|カード card|くき stem|くうき air|ねこ cat|ねっこ root
おや parent|おおや landlord|はか grave|はっか mint|きた north|きった cut|せんしゅ athlete|せんしゅう last week
""")

# Short sentences and phrases. The first ones only need a few rows.
_PHRASES = glossary("""
あおい_いえ a blue house|いい_え a good picture|おおきい_いけ a big pond|あかい_かお a red face|あおい_かき a green persimmon
おいしい_すし tasty sushi|あかい_いす a red chair|あさ_の_えき the station in the morning|おかし_と_おちゃ sweets and tea|あたたかい_うち a warm home|ちいさい_くつ small shoes
うえ_と_した above and below|いち_に_さん one, two, three|これ_は_なに? What is this?|それ_は_ねこ_です That is a cat|この_いぬ_は_ちいさい This dog is small|はな_が_きれい The flowers are pretty
なつ_は_あつい Summer is hot|ふゆ_は_さむい Winter is cold|うみ_へ_いく I go to the sea|やま_へ_いきます I go to the mountains|にく_を_かう I buy meat|ほん_を_よむ I read a book
みず_を_のむ I drink water|さかな_を_たべる I eat fish|ゆき_が_ふる It is snowing|あめ_が_ふります It is raining|くるま_で_いきます I go by car|とり_が_いる There is a bird
ねこ_が_すき_です I like cats|わたし_は_せんせい_です I am a teacher|ここ_は_どこ_です_か? Where am I?|いくら_です_か? How much is it?|なんじ_です_か? What time is it?|おなか_が_すいた I am hungry
のど_が_かわいた I am thirsty|まど_を_あけて Open the window, please|ドア_を_しめて Close the door, please|ちょっと_まって Wait a moment|もう_いちど One more time|ゆっくり_はなして Please speak slowly
はじめまして Nice to meet you|どうぞ_よろしく Pleased to meet you|おげんき_です_か? How are you?|はい_げんき_です Yes, I am well|また_あした See you tomorrow|いってきます I am going out, and I will be back
ただいま I am home|おかえりなさい Welcome home|いただきます Said before a meal|ごちそうさま Said after a meal|きょう_は_いい_てんき Nice weather today|あした_は_やすみ_です Tomorrow is a day off
でんしゃ_が_きました The train has come|えき_は_ちかい_です The station is near|にほんご_を_べんきょう_します I study Japanese|ともだち_に_あいます I meet a friend|しゃしん_を_とります I take a photo|まいにち_さんぽ_します I go for a walk every day
パン_を_たべます I eat bread|コーヒー_を_のみます I drink coffee|テレビ_を_みます I watch television|ホテル_は_どこ_です_か? Where is the hotel?|タクシー_で_いきます I go by taxi|バス_が_きます The bus is coming
カメラ_を_かいました I bought a camera|トイレ_は_どこ_です_か? Where is the toilet?|メニュー_を_ください The menu, please|アイス_が_すき_です I like ice cream|レストラン_で_たべます I eat at a restaurant|ピアノ_を_ひきます I play the piano
ホット_コーヒー hot coffee|アイス_ココア iced cocoa|テニス_コート tennis court|サッカー_チーム football team|トマト_ソース tomato sauce|チーズ_ケーキ cheesecake
""")


@dataclass(frozen=True)
class Phrase:
    kana: str  # With a space between the words.
    sound: str  # As it is said, for a voice that knows no grammar.
    romaji: str
    meaning: str
    parts: tuple[str, ...]


def _parts(text: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(BY_SIGN[part].id for part in split(text) if part in BY_SIGN))


def _phrase(text: str, meaning: str) -> Phrase:
    pieces = text.split("_")
    said = [PARTICLES.get(piece, piece) if at else piece for at, piece in enumerate(pieces)]
    letters = [romaji(piece.rstrip("?")) + "?" * piece.endswith("?") for piece in said]
    return Phrase(" ".join(pieces), "".join(said).replace("?", ""), " ".join(letters), meaning, _parts(text))


@cache
def phrases() -> tuple[Phrase, ...]:
    return tuple(_phrase(text, meaning) for text, meaning in _PHRASES.items())


@cache
def loanwords() -> tuple[Phrase, ...]:
    """All words in katakana, with those of the first list."""
    found = {
        word.kana: word.meaning for word in words() if all(part.startswith(KATAKANA) for part in word.parts)
    }
    return tuple(_phrase(text, meaning) for text, meaning in (found | _LOANWORDS).items())


@cache
def contrasts() -> tuple[tuple[Phrase, Phrase], ...]:
    found = [_phrase(text, meaning) for text, meaning in _CONTRASTS.items()]
    return tuple(zip(found[::2], found[1::2], strict=True))


def public() -> dict[str, Any]:
    return {
        "phrases": [asdict(item) for item in phrases()], "loanwords": [asdict(item) for item in loanwords()],
        "contrasts": [[asdict(item) for item in pair] for pair in contrasts()],
    }  # fmt: skip
