# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Words and kanji of the learning path, from the first greeting to the level N1.

All of it was chosen and written for Veil. There is no official list of what belongs to which level of the exam, so the levels are
an estimate. ``[…]`` holds how the kanji in front of it are read, and "=" how something is said that is written differently.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from functools import cache
from typing import Any

from veil.addons.kana.content import romaji
from veil.core.i18n import N, glossary

LEVELS = ("N5", "N4", "N3", "N2", "N1")
AT_ONCE = 8  # New words or kanji in one lesson.
_READ = re.compile(r"([一-龯々]+)\[([ぁ-ゖ]+)\]")

# The first words, by what they are about.
THEMES = (
    (N("Greetings"), glossary("""
おはようございます good morning|こんにちは=こんにちわ hello|こんばんは=こんばんわ good evening|おやすみなさい good night
ありがとうございます thank you very much|すみません excuse me|はい yes|いいえ no
""")),
    (N("Numbers"), glossary("""
一[いち] one|二[に] two|三[さん] three|四[よん] four|五[ご] five|六[ろく] six|七[なな] seven|八[はち] eight
""")),
    (N("Numbers and the clock"), glossary("""
九[きゅう] nine|十[じゅう] ten|百[ひゃく] hundred|千[せん] thousand|今[いま] now|何時[なんじ] what time|半[はん] half|分[ふん] minute
""")),
    (N("People"), glossary("""
私[わたし] I|友[とも]だち friend|家族[かぞく] family|母[はは] my mother|父[ちち] my father|子[こ]ども child|先生[せんせい] teacher|学生[がくせい] student
""")),
    (N("Food and drink"), glossary("""
水[みず] water|お茶[ちゃ] tea|ご飯[はん] cooked rice; meal|パン bread|魚[さかな] fish|肉[にく] meat|野菜[やさい] vegetables|果物[くだもの] fruit
""")),
    (N("On the way"), glossary("""
駅[えき] station|店[みせ] shop|病院[びょういん] hospital|銀行[ぎんこう] bank|電車[でんしゃ] train|車[くるま] car|右[みぎ] right, not left|左[ひだり] left
""")),
    (N("Days"), glossary("""
今日[きょう] today|明日[あした] tomorrow|昨日[きのう] yesterday|毎日[まいにち] every day|朝[あさ] morning|昼[ひる] noon; daytime|夜[よる] night|週末[しゅうまつ] weekend
""")),
    (N("What people do"), glossary("""
行[い]く to go|来[く]る to come|食[た]べる to eat|飲[の]む to drink|見[み]る to see|聞[き]く to hear; to ask|話[はな]す to speak|買[か]う to buy
""")),
    (N("How things are"), glossary("""
大[おお]きい big|小[ちい]さい small|高[たか]い high; expensive|安[やす]い cheap|新[あたら]しい new|古[ふる]い old, of things|いい good|悪[わる]い bad
""")),
)  # fmt: skip

# For each level: kanji with their readings from China and from Japan and their radical, and a word with each of them, in the same order.
_KANJI = {
    "N5": glossary("""
一:イチ/イツ:ひと:一 one|二:ニ:ふた:二 two|三:サン:み:一 three|四:シ:よん/よ:囗 four|五:ゴ:いつ:二 five|六:ロク:む:八 six|七:シチ:なな:一 seven|八:ハチ:や:八 eight
九:キュウ/ク:ここの:乙 nine|十:ジュウ:とお:十 ten|百:ヒャク::白 hundred|千:セン:ち:十 thousand|日:ニチ/ジツ:ひ/か:日 day; sun|月:ゲツ/ガツ:つき:月 month; moon|火:カ:ひ:火 fire|水:スイ:みず:水 water
木:モク/ボク:き:木 tree|金:キン:かね:金 gold; money|土:ド/ト:つち:土 earth|年:ネン:とし:干 year|人:ジン/ニン:ひと:人 person|大:ダイ/タイ:おお:大 big|小:ショウ:ちい/こ:小 small|中:チュウ:なか:丨 middle; inside
山:サン:やま:山 mountain|川:セン:かわ:川 river|本:ホン:もと:木 book; origin|学:ガク:まな:子 to learn|校:コウ::木 school|生:セイ/ショウ:い/う/なま:生 life; to be born|先:セン:さき:儿 ahead; before|上:ジョウ:うえ/あ:一 above
下:カ/ゲ:した/さ:一 below|前:ゼン:まえ:刀 in front; before|後:ゴ/コウ:あと/うし:彳 behind; after|食:ショク:た:食 to eat|飲:イン:の:食 to drink|見:ケン:み:見 to see|行:コウ/ギョウ:い/おこな:行 to go|来:ライ:く:木 to come
"""),
    "N4": glossary("""
会:カイ:あ:人 to meet|同:ドウ:おな:口 same|事:ジ:こと:亅 thing; matter|自:ジ/シ:みずか:自 oneself|社:シャ:やしろ:示 company; shrine|発:ハツ::癶 to depart|者:シャ:もの:老 someone who does something|地:チ/ジ::土 ground
業:ギョウ:わざ:木 business|方:ホウ:かた:方 direction; way|新:シン:あたら:斤 new|場:ジョウ:ば:土 place|員:イン::口 member|立:リツ:た:立 to stand|開:カイ:あ/ひら:門 to open|手:シュ:て:手 hand
力:リョク/リキ:ちから:力 strength|問:モン:と:口 question|代:ダイ/タイ:か:人 to replace; era|明:メイ:あか/あ:日 bright|動:ドウ:うご:力 to move|京:キョウ::亠 capital city|目:モク:め:目 eye|通:ツウ:とお/かよ:辶 to pass
言:ゲン/ゴン:い/こと:言 to say|理:リ::玉 reason|体:タイ:からだ:人 body|田:デン:た:田 rice field|主:シュ:ぬし/おも:丶 master; main|題:ダイ::頁 topic|意:イ::心 mind; meaning|不:フ/ブ::一 not
作:サク/サ:つく:人 to make|用:ヨウ:もち:用 to use|度:ド:たび:广 degree; occasion|強:キョウ:つよ:弓 strong|公:コウ:おおやけ:八 public|持:ジ:も:手 to hold|野:ヤ:の:里 field|以:イ::人 from … on
"""),
    "N3": glossary("""
政:セイ:まつりごと:攴 government|議:ギ::言 to discuss|民:ミン:たみ:氏 people|連:レン:つら/つ:辶 to connect|対:タイ::寸 opposite; against|部:ブ::邑 part; department|合:ゴウ:あ:口 to fit|市:シ:いち:巾 city; market
内:ナイ:うち:入 inside|相:ソウ/ショウ:あい:目 each other|定:テイ:さだ:宀 to fix|回:カイ:まわ:囗 to turn; times|選:セン:えら:辶 to choose|米:ベイ/マイ:こめ:米 rice; America|実:ジツ:み/みの:宀 truth; fruit|関:カン:せき/かか:門 to concern
決:ケツ:き:水 to decide|全:ゼン:すべ/まった:入 whole|表:ヒョウ:おもて/あらわ:衣 surface; table|戦:セン:たたか:戈 war|経:ケイ:へ:糸 to pass through|最:サイ:もっと:曰 most|現:ゲン:あらわ:玉 to appear; present|調:チョウ:しら/ととの:言 to examine
化:カ:ば:匕 to change|当:トウ:あ:小 to hit; right|約:ヤク::糸 to promise; about|首:シュ:くび:首 neck; head|法:ホウ::水 law; method|性:セイ/ショウ::心 nature; gender|的:テキ:まと:白 target|要:ヨウ:い/かなめ:襾 necessary
制:セイ::刀 to control|治:ジ/チ:なお/おさ:水 to heal; to govern|成:セイ:な:戈 to become|期:キ::月 period|取:シュ:と:又 to take|都:ト/ツ:みやこ:邑 capital; everything|和:ワ:やわ/なご:口 harmony; Japan|機:キ:はた:木 machine; chance
"""),
    "N2": glossary("""
党:トウ::儿 political party|協:キョウ::十 to cooperate|総:ソウ::糸 total|区:ク::匸 district|領:リョウ::頁 territory|県:ケン::目 prefecture|設:セツ:もう:言 to set up|保:ホ:たも:人 to keep
改:カイ:あらた:攴 to renew|第:ダイ::竹 number in an order|結:ケツ:むす/ゆ:糸 to tie|派:ハ::水 faction|府:フ::广 government office|査:サ::木 to inspect|委:イ:ゆだ:女 to entrust|軍:グン::車 army
案:アン::木 plan; idea|策:サク::竹 measure against something|団:ダン::囗 group|各:カク:おのおの:口 each|島:トウ:しま:山 island|革:カク:かわ:革 leather; reform|村:ソン:むら:木 village|勢:セイ:いきお:力 force
減:ゲン:へ:水 to decrease|再:サイ:ふたた:冂 again|税:ゼイ::禾 tax|営:エイ:いとな:⺍ to run a business|比:ヒ:くら:比 to compare|防:ボウ:ふせ:阜 to prevent|補:ホ:おぎな:衣 to supplement|境:キョウ:さかい:土 border
導:ドウ:みちび:寸 to guide|副:フク::刀 secondary|算:サン::竹 to calculate|輸:ユ::車 to transport|述:ジュツ:の:辶 to state|線:セン::糸 line|農:ノウ::辰 farming|州:シュウ:す:川 state; sandbank
"""),
    "N1": glossary("""
氏:シ:うじ:氏 family name|統:トウ:す:糸 to unite|挙:キョ:あ:手 to raise|裁:サイ:さば/た:衣 to judge; to cut|憲:ケン::心 constitution|施:シ/セ:ほどこ:方 to carry out|掲:ケイ:かか:手 to put up|衛:エイ::行 to guard
核:カク::木 core|摘:テキ:つ:手 to pick|添:テン:そ:水 to add to something|傾:ケイ:かたむ:人 to lean|抱:ホウ:だ/いだ/かか:手 to embrace|携:ケイ:たずさ:手 to carry along|撤:テツ::手 to withdraw|拠:キョ/コ::手 to be based on
覆:フク:おお/くつがえ:襾 to cover; to overturn|契:ケイ:ちぎ:大 pledge|抑:ヨク:おさ:手 to hold down|維:イ::糸 to keep up|捉:ソク:とら:手 to catch|顧:コ:かえり:頁 to look back|譲:ジョウ:ゆず:言 to give way|慎:シン:つつし:心 to be careful
柔:ジュウ/ニュウ:やわ:木 soft|克:コク::儿 to overcome|悟:ゴ:さと:心 to realise|潜:セン:ひそ/もぐ:水 to dive; to hide|徹:テツ::彳 to go all the way|浸:シン:ひた:水 to soak|漂:ヒョウ:ただよ:水 to drift|貫:カン:つらぬ:貝 to pierce
遂:スイ:と:辶 to accomplish|誇:コ:ほこ:言 to be proud|儀:ギ::人 ceremony|慈:ジ:いつく:心 mercy|匠:ショウ:たくみ:匚 craftsman|粋:スイ:いき:米 pure; stylish|雅:ガ:みやび:隹 elegance|趣:シュ:おもむき:走 charm; intent
"""),
}  # fmt: skip
_WORDS = {
    "N5": glossary("""
一人[ひとり] one person; alone|二月[にがつ] February|三日[みっか] three days|四季[しき] the four seasons|五円[ごえん] five yen|六時[ろくじ] six o'clock|七人[しちにん] seven people|八百屋[やおや] greengrocer
九州[きゅうしゅう] Kyushu, an island of Japan|十分[じゅうぶん] enough|三百[さんびゃく] three hundred|千円[せんえん] a thousand yen|日本[にほん] Japan|月曜日[げつようび] Monday|火曜日[かようび] Tuesday|水曜日[すいようび] Wednesday
木曜日[もくようび] Thursday|お金[かね] money|土曜日[どようび] Saturday|今年[ことし] this year|日本人[にほんじん] Japanese person|大学[だいがく] university|小学校[しょうがっこう] primary school|中国[ちゅうごく] China
富士山[ふじさん] Mount Fuji|小川[おがわ] brook|本屋[ほんや] bookshop|留学生[りゅうがくせい] exchange student|高校[こうこう] high school|生[う]まれる to be born|先週[せんしゅう] last week|上[うえ] above
地下鉄[ちかてつ] underground train|名前[なまえ] name|午後[ごご] afternoon|食堂[しょくどう] canteen|飲[の]み物[もの] drink|見[み]せる to show|旅行[りょこう] journey|来年[らいねん] next year
"""),
    "N4": glossary("""
会社[かいしゃ] company|同[おな]じ same|仕事[しごと] work|自転車[じてんしゃ] bicycle|社長[しゃちょう] head of a company|出発[しゅっぱつ] departure|医者[いしゃ] doctor|地図[ちず] map
授業[じゅぎょう] lesson at school|夕方[ゆうがた] early evening|新聞[しんぶん] newspaper|場所[ばしょ] place|店員[てんいん] shop assistant|立[た]つ to stand|開[あ]ける to open|手紙[てがみ] letter
力[ちから] strength|質問[しつもん] question|時代[じだい] era|明[あか]るい bright|動物[どうぶつ] animal|東京[とうきょう] Tokyo|目[め] eye|通[とお]る to pass through
言葉[ことば] word; language|料理[りょうり] cooking; dish|体[からだ] body|田舎[いなか] countryside|ご主人[しゅじん] husband of somebody else|宿題[しゅくだい] homework|意味[いみ] meaning|不便[ふべん] inconvenient
作[つく]る to make|用事[ようじ] errand|今度[こんど] next time|強[つよ]い strong|公園[こうえん] park|持[も]つ to hold; to have|野球[やきゅう] baseball|以上[いじょう] or more
"""),
    "N3": glossary("""
政治[せいじ] politics|会議[かいぎ] meeting|国民[こくみん] people of a country|連絡[れんらく] contact|反対[はんたい] opposite; objection|部分[ぶぶん] part|場合[ばあい] case|市民[しみん] citizen
案内[あんない] showing the way|相談[そうだん] asking for advice|予定[よてい] plan; schedule|回[まわ]る to go round|選[えら]ぶ to choose|米[こめ] uncooked rice|実際[じっさい] in fact|関係[かんけい] relationship
決[き]める to decide|安全[あんぜん] safety|表[あらわ]す to express|戦争[せんそう] war|経験[けいけん] experience|最近[さいきん] recently|現在[げんざい] at present|調[しら]べる to look up
文化[ぶんか] culture|本当[ほんとう] truth|約束[やくそく] promise|首[くび] neck|方法[ほうほう] method|性格[せいかく] personality|目的[もくてき] purpose|重要[じゅうよう] important
制度[せいど] system of rules|治[なお]る to get well|成功[せいこう] success|期待[きたい] expectation|取[と]る to take|都合[つごう] what suits somebody|平和[へいわ] peace|機会[きかい] opportunity
"""),
    "N2": glossary("""
政党[せいとう] political party|協力[きょうりょく] cooperation|総額[そうがく] total amount|区別[くべつ] distinction|領収書[りょうしゅうしょ] receipt|県[けん] prefecture|設備[せつび] equipment|保存[ほぞん] keeping; saving
改善[かいぜん] improvement|次第[しだい]に little by little|結論[けつろん] conclusion|派手[はで] flashy|政府[せいふ] government|検査[けんさ] examination; check|委員[いいん] member of a committee|軍隊[ぐんたい] armed forces
提案[ていあん] proposal|対策[たいさく] measure against something|団体[だんたい] organisation; group|各地[かくち] many places|島[しま] island|革新[かくしん] innovation|村[むら] village|姿勢[しせい] posture; attitude
減[へ]る to decrease|再[ふたた]び again|税金[ぜいきん] tax|営業[えいぎょう] doing business|比較[ひかく] comparison|予防[よぼう] prevention|補助[ほじょ] support|環境[かんきょう] environment
指導[しどう] instruction|副作用[ふくさよう] side effect|計算[けいさん] calculation|輸入[ゆにゅう] import|述[の]べる to state|路線[ろせん] route of a bus or train|農家[のうか] farmer|州[しゅう] state of a country
"""),
    "N1": glossary("""
氏名[しめい] full name|伝統[でんとう] tradition|選挙[せんきょ] election|裁判[さいばん] trial in court|憲法[けんぽう] constitution|実施[じっし] putting into practice|掲示[けいじ] notice on a wall|衛生[えいせい] hygiene
核心[かくしん] heart of a matter|指摘[してき] pointing something out|添[そ]える to add; to enclose|傾向[けいこう] tendency|抱[かか]える to carry in one's arms|携[たずさ]わる to be involved|撤回[てっかい] taking something back|根拠[こんきょ] grounds; basis
覆[くつがえ]す to overturn|契約[けいやく] contract|抑制[よくせい] restraint|維持[いじ] upkeep|捉[とら]える to grasp|顧[かえり]みる to look back on|譲歩[じょうほ] concession|慎重[しんちょう] cautious
柔軟[じゅうなん] flexible|克服[こくふく] overcoming something|覚悟[かくご] being prepared for anything|潜[ひそ]む to lurk|徹底[てってい] thoroughness|浸透[しんとう] soaking in; spreading|漂[ただよ]う to drift|一貫[いっかん] consistency
遂行[すいこう] carrying out a task|誇[ほこ]り pride|礼儀[れいぎ] good manners|慈善[じぜん] charity|巨匠[きょしょう] great master|純粋[じゅんすい] pure|優雅[ゆうが] elegant|趣[おもむき] charm of a place
"""),
}  # fmt: skip

# What the parts are called under which dictionaries sort kanji.
_RADICALS = glossary("""
一 one|二 two|囗 enclosure|八 eight|乙 bent line|白 white|十 ten|日 sun|月 moon|火 fire|水 water|木 tree|金 metal|土 earth|干 dry|人 person|大 big|小 small|丨 upright line|山 mountain
川 river|子 child|生 life|儿 legs|刀 sword|彳 step|食 food|見 to see|行 to go|口 mouth|亅 hook|自 oneself|示 altar|癶 two feet|老 old person|方 direction|斤 axe|立 to stand|門 gate|手 hand
力 strength|亠 lid|目 eye|辶 road|言 speech|玉 jewel|田 rice field|丶 dot|頁 head|心 heart|用 to use|广 roof with one wall|弓 bow|里 village|攴 to strike|氏 family name|寸 small measure|邑 town|巾 cloth|入 to enter
宀 roof|米 rice|衣 clothes|戈 spear|糸 thread|曰 to say|匕 spoon|首 neck|襾 cover|又 right hand|匸 hiding place|竹 bamboo|女 woman|車 vehicle|革 leather|冂 frame|禾 grain|⺍ three short strokes|比 to compare|阜 hill
辰 morning|匚 box|貝 shell|隹 small bird|走 to run
""")  # fmt: skip


@dataclass(frozen=True)
class Entry:
    """A word of the path. ``ruby`` is how it is written, with ``[…]`` behind each kanji."""

    id: str
    ruby: str
    text: str
    reading: str
    sound: str
    romaji: str
    meaning: str
    level: str


@dataclass(frozen=True)
class Kanji:
    id: str
    sign: str
    on: tuple[str, ...]
    kun: tuple[str, ...]
    radical: str
    radical_name: str
    meaning: str
    level: str


def written(ruby: str) -> str:
    return _READ.sub(r"\1", ruby)


def reading(ruby: str) -> str:
    return _READ.sub(r"\2", ruby)


def _entry(key: str, meaning: str, level: str) -> Entry:
    ruby, _, said = key.partition("=")
    sound = said or reading(ruby)
    return Entry(f"w:{written(ruby)}", ruby, written(ruby), reading(ruby), sound, romaji(sound), meaning, level)  # fmt: skip


@cache
def themes() -> tuple[tuple[str, tuple[Entry, ...]], ...]:
    return tuple(
        (name, tuple(_entry(key, meaning, "N5") for key, meaning in found.items())) for name, found in THEMES
    )


@cache
def words_of(level: str) -> tuple[Entry, ...]:
    return tuple(_entry(key, meaning, level) for key, meaning in _WORDS[level].items())


@cache
def kanji_of(level: str) -> tuple[Kanji, ...]:
    found = []
    for key, meaning in _KANJI[level].items():
        sign, on, kun, radical = key.split(":")
        found.append(Kanji(f"j:{sign}", sign, tuple(filter(None, on.split("/"))), tuple(filter(None, kun.split("/"))), radical, _RADICALS[radical], meaning, level))  # fmt: skip
    return tuple(found)


@cache
def entries() -> dict[str, Entry]:
    found = [*(word for _name, words in themes() for word in words), *(word for level in LEVELS for word in words_of(level))]  # fmt: skip
    return {word.id: word for word in found}


@cache
def all_kanji() -> dict[str, Kanji]:
    return {kanji.id: kanji for level in LEVELS for kanji in kanji_of(level)}


def public() -> dict[str, Any]:
    return {
        "entries": [asdict(word) for word in entries().values()],
        "kanji": [asdict(kanji) for kanji in all_kanji().values()],
    }
