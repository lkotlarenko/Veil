# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How Japanese sentences are made: particles, endings, survival phrases and short texts to read, from N5 to N1.

Everything here was written for Veil. "_" stands between two pieces of a sentence. The piece with ``*`` is the one that a question
leaves out. Behind "/" are the answers that do not fit there.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import cache
from typing import Any

from veil.addons.kana.content import romaji
from veil.addons.kana.material import PARTICLES
from veil.addons.kana.vocabulary import LEVELS, reading, written
from veil.core.i18n import N, glossary

# Level, id, name, what it means, and sentences with it.
_POINTS = (
    ("N5", "wa", N("は: what it is about"), N("は stands behind what the sentence is about. It is written は, but you say “wa”."), glossary("""
私[わたし]_*は/を/に/で_学生[がくせい]_です I am a student.|今日[きょう]_*は/を/へ/の_暑[あつ]い_です It is hot today.
""")),
    ("N5", "ka", N("か: a question"), N("です makes a sentence polite. A か behind it turns the sentence into a question. Nothing else changes its place."), glossary("""
田中[たなか]さん_は_先生[せんせい]_です_*か/を/は/に Is Tanaka a teacher?|これ_は_何[なん]_です_*か/が/も/へ What is this?
""")),
    ("N5", "o", N("を: what somebody does something with"), N("を marks the thing that is read, eaten, bought or seen. It is written を, but you say “o”. The verb always comes last."), glossary("""
本[ほん]_*を/に/で/へ_読[よ]みます I read a book.|コーヒー_*を/に/へ/か_飲[の]みます I drink coffee.
""")),
    ("N5", "ni", N("に: when, and whom"), N("に marks a point in time, a goal, or the person whom you meet or give something to."), glossary("""
七時[しちじ]_*に/を/へ/の_起[お]きます I get up at seven.|友[とも]だち_*に/を/で/か_会[あ]います I meet a friend.
""")),
    ("N5", "e", N("へ: where to"), N("へ shows the direction of a journey. It is written へ, but you say “e”. に would be right here, too."), glossary("""
日本[にほん]_*へ/を/か/で_行[い]きます I am going to Japan.|家[いえ]_*へ/を/が/で_帰[かえ]ります I go home.
""")),
    ("N5", "de", N("で: where and with what"), N("で marks the place where somebody does something, or the means, such as a bus or a pen."), glossary("""
図書館[としょかん]_*で/を/へ/か_勉強[べんきょう]_します I study at the library.|バス_*で/を/が/の_行[い]きます I go by bus.
""")),
    ("N5", "ga", N("が: who or what"), N("が marks who or what is there, and what somebody likes, wants or can do. います is for people and animals, and あります for things."), glossary("""
猫[ねこ]_*が/を/で/へ_います There is a cat.|音楽[おんがく]_*が/に/で/へ_好[す]き_です I like music.
""")),
    ("N5", "no", N("の: what belongs together"), N("の connects two nouns. The first one says more about the second one: whose it is, or what kind of."), glossary("""
これ_は_私[わたし]_*の/を/に/で_本[ほん]_です This is my book.|日本語[にほんご]_*の/を/に/へ_先生[せんせい]_です I am a teacher of Japanese.
""")),
    ("N5", "mo", N("も: too"), N("も takes the place of は, が or を and means “too”."), glossary("""
私[わたし]_*も/を/に/で_行[い]きます I am going, too.|弟[おとうと]_*も/は/を/へ_学生[がくせい]_です My younger brother is a student, too.
""")),
    ("N5", "masen", N("ません: not"), N("For “not”, the polite ending ます becomes ません."), glossary("""
肉[にく]_は_*食[た]べません/食[た]べます/食[た]べました/食[た]べましょう I do not eat meat.|明日[あした]_は_*行[い]きません/行[い]きます/行[い]きました/行[い]きましょう I am not going tomorrow.
""")),
    ("N5", "mashita", N("ました: what is over"), N("For the past, the polite ending ます becomes ました."), glossary("""
昨日[きのう]_映画[えいが]_を_*見[み]ました/見[み]ます/見[み]ません/見[み]ましょう I watched a film yesterday.|先週[せんしゅう]_京都[きょうと]_へ_*行[い]きました/行[い]きます/行[い]きません/行[い]きましょう I went to Kyoto last week.
""")),
    ("N5", "tai", N("たい: I want to"), N("Take ます away and put たい there to say what you want to do. What you want is often marked with が."), glossary("""
水[みず]_が_*飲[の]みたい/飲[の]んだ/飲[の]まない/飲[の]める_です I want to drink water.|日本[にほん]_へ_*行[い]きたい/行[い]った/行[い]かない/行[い]ける_です I want to go to Japan.
""")),
    ("N4", "teiru", N("ている: something goes on"), N("The て form with いる tells what is going on right now, or what somebody does all the time, such as a job."), glossary("""
今[いま]_雨[あめ]_が_*降[ふ]って/降[ふ]り/降[ふ]る/降[ふ]った_います It is raining now.|兄[あに]_は_銀行[ぎんこう]_で_*働[はたら]いて/働[はたら]く/働[はたら]き/働[はたら]いた_います My older brother works at a bank.
""")),
    ("N4", "tekudasai", N("てください: please do"), N("The て form with ください is a polite request."), glossary("""
ここ_に_名前[なまえ]_を_*書[か]いて/書[か]く/書[か]き/書[か]いた_ください Please write your name here.|少[すこ]し_*待[ま]って/待[ま]つ/待[ま]ち/待[ま]った_ください Please wait a little.
""")),
    ("N4", "koto", N("ことができる: to be able to"), N("The plain form of the verb with ことができる says what somebody can do."), glossary("""
漢字[かんじ]_を_*読[よ]む/読[よ]み/読[よ]んだ/読[よ]んで_こと_が_できます I can read kanji.|ピアノ_を_*弾[ひ]く/弾[ひ]き/弾[ひ]いた/弾[ひ]いて_こと_が_できます I can play the piano.
""")),
    ("N4", "nakereba", N("なければなりません: must"), N("Take the form for “not”, and make ない into なければなりません. Word by word: if not, it will not do."), glossary("""
薬[くすり]_を_*飲[の]まなければ/飲[の]めば/飲[の]んで/飲[の]む_なりません I must take medicine.|もう_*帰[かえ]らなければ/帰[かえ]れば/帰[かえ]って/帰[かえ]る_なりません I have to go home now.
""")),
    ("N4", "to-omou", N("と思います: I think that"), N("と marks what somebody thinks or says. In front of it stands the plain form."), glossary("""
明日[あした]_は_晴[は]れる_*と/を/が/に_思[おも]います I think it will be sunny tomorrow.|この_映画[えいが]_は_面白[おもしろ]い_*と/を/で/の_思[おも]います I think this film is interesting.
""")),
    ("N4", "tara", N("たら: if, when"), N("The past form with ら says under which condition, or after what, something happens."), glossary("""
駅[えき]_に_*着[つ]いたら/着[つ]いても/着[つ]かないで/着[つ]いた_電話[でんわ]_して_ください Please call me when you arrive at the station.|*安[やす]かったら/安[やす]くても/安[やす]くて/安[やす]かった_買[か]います If it is cheap, I will buy it.
""")),
    ("N4", "node", N("ので: because"), N("The reason stands first, with ので behind it. It sounds softer than から."), glossary("""
頭[あたま]_が_痛[いた]い_*ので/のに/まで/でも_休[やす]みます I will rest because I have a headache.|道[みち]_が_混[こ]んで_いる_*ので/のに/まで/だけ_遅[おく]れます I will be late because the roads are busy.
""")),
    ("N4", "yori", N("より: more than"), N("より stands behind what you compare with. The adjective itself does not change."), glossary("""
電車[でんしゃ]_は_バス_*より/から/まで/だけ_速[はや]い_です The train is faster than the bus.|今年[ことし]_は_去年[きょねん]_*より/から/まで/しか_寒[さむ]い_です This year is colder than last year.
""")),
    ("N3", "youni", N("ようになる: it has come to this"), N("ようになる tells of a change: something that was not so before is possible or usual now."), glossary("""
日本語[にほんご]_が_話[はな]せる_*ように/ために/そうに/ままに_なりました I have become able to speak Japanese.|毎朝[まいあさ]_走[はし]る_*ように/ために/ばかりに/ほどに_なりました I have started to run every morning.
""")),
    ("N3", "hazu", N("はず: it should be so"), N("はず says what you expect for a good reason. It is no duty."), glossary("""
荷物[にもつ]_は_もう_届[とど]いた_*はず/つもり/ため/まま_です The parcel should have arrived already.|店[みせ]_は_開[あ]いて_いる_*はず/つもり/ため/ほど_です The shop should be open.
""")),
    ("N3", "wake", N("わけではない: not quite so"), N("わけではない takes back a conclusion that somebody may have drawn."), glossary("""
嫌[きら]い_な_*わけ/つもり/ため/まま_で_は_ありません It is not that I dislike it.|いつも_暇[ひま]_な_*わけ/つもり/ため/ほど_で_は_ありません I do not always have time.
""")),
    ("N3", "tsuite", N("について: about"), N("について names the topic that somebody speaks, thinks or reads about."), glossary("""
日本[にほん]_の_歴史[れきし]_に_*ついて/よって/とって/つれて_調[しら]べました I looked into the history of Japan.|この_問題[もんだい]_に_*ついて/よって/とって/つれて_話[はな]しましょう Let us talk about this problem.
""")),
    ("N3", "yotte", N("によって: depending on"), N("によって says what something depends on. It can also name the cause."), glossary("""
国[くに]_に_*よって/ついて/とって/つれて_習慣[しゅうかん]_が_違[ちが]います Customs differ from country to country.|天気[てんき]_に_*よって/ついて/とって/わたって_予定[よてい]_を_変[か]えます We change the plan depending on the weather.
""")),
    ("N3", "bakari", N("たばかり: only just"), N("The past form with ばかり says that something happened a moment ago, or feels like it."), glossary("""
日本[にほん]_に_来[き]た_*ばかり/だけ/まま/ほど_です I have only just come to Japan.|さっき_食[た]べた_*ばかり/まま/ほど/しか_です I have just eaten.
""")),
    ("N3", "passive", N("られる: something is done"), N("In the passive, られる or れる shows that something is done to somebody. Japanese also uses it for bad luck, such as rain."), glossary("""
雨[あめ]_に_*降[ふ]られました/降[ふ]りました/降[ふ]らせました/降[ふ]れました I got caught in the rain.|この_寺[てら]_は_百年[ひゃくねん]_前[まえ]_に_*建[た]てられました/建[た]てました/建[た]てさせました/建[た]てません This temple was built a hundred years ago.
""")),
    ("N3", "tame", N("ために: in order to"), N("ために names the purpose. Behind a noun it needs の."), glossary("""
健康[けんこう]_の_*ために/ままに/ほどに/うちに_歩[ある]いて_います I walk for my health.|家[いえ]_を_買[か]う_*ために/ままに/ほどに/とたんに_貯金[ちょきん]_して_います I am saving money to buy a house.
""")),
    ("N2", "chigainai", N("に違いない: there is no doubt"), N("に違いない says that you are sure, although you have not seen it."), glossary("""
鍵[かぎ]_を_家[いえ]_に_忘[わす]れた_に_*違[ちが]いない/足[た]りない/限[かぎ]らない/堪[た]えない I must have left the key at home.|あの_店[みせ]_は_高[たか]い_に_*違[ちが]いない/足[た]りない/限[かぎ]らない/堪[た]えない That shop must be expensive.
""")),
    ("N2", "taishite", N("に対して: towards"), N("に対して shows whom or what an action or a feeling is directed at. It can also set two things against each other."), glossary("""
お客様[きゃくさま]_に_*対[たい]して/よって/つれて/わたって_失礼[しつれい]_です That is rude towards the customers.|質問[しつもん]_に_*対[たい]して/よって/つれて/わたって_丁寧[ていねい]_に_答[こた]えた They answered the question politely.
""")),
    ("N2", "kakawarazu", N("にもかかわらず: in spite of"), N("にもかかわらず says that something happened although one would expect the opposite. It belongs to written language."), glossary("""
雨[あめ]_に_*もかかわらず/よると/したがって/比[くら]べて_大勢[おおぜい]_の_人[ひと]_が_来[き]た Many people came in spite of the rain.|努力[どりょく]_した_に_*もかかわらず/よると/したがって/比[くら]べて_失敗[しっぱい]_した It failed in spite of all the effort.
""")),
    ("N2", "wakeniwa", N("わけにはいかない: I cannot do that"), N("わけにはいかない says that something is not possible for you, because it would not be right."), glossary("""
今日[きょう]_は_休[やす]む_*わけ/もの/つもり/ところ_に_は_いかない I cannot simply take today off.|約束[やくそく]_を_破[やぶ]る_*わけ/もの/つもり/ところ_に_は_いかない I cannot break my promise.
""")),
    ("N2", "ippou", N("一方で: on the other hand"), N("一方で sets two sides of the same thing next to each other."), glossary("""
便利[べんり]_な_*一方[いっぽう]で/とたんに/からには/あげくに_危険[きけん]_も_ある It is convenient, but there are dangers, too.|人口[じんこう]_が_減[へ]る_*一方[いっぽう]で/とたんに/からには/あげくに_高齢者[こうれいしゃ]_は_増[ふ]えて_いる The population shrinks, while the number of old people grows.
""")),
    ("N2", "shidai", N("次第: as soon as"), N("The form in front of ます with 次第 says that something will be done at once after it. It sounds like business."), glossary("""
決[き]まり_*次第[しだい]/以来[いらい]/最中[さいちゅう]/一方[いっぽう]_連絡[れんらく]_します I will let you know as soon as it is decided.|雨[あめ]_が_止[や]み_*次第[しだい]/以来[いらい]/最中[さいちゅう]/一方[いっぽう]_出発[しゅっぱつ]_します We leave as soon as the rain stops.
""")),
    ("N2", "zaru", N("ざるを得ない: there is no other way"), N("ざるを得ない says that you have to do something although you do not want to. It takes the place of ない. From する it becomes せざるを得ない."), glossary("""
計画[けいかく]_を_変[か]え_*ざる/ずに/ない/まい_を_得[え]ない We have no choice but to change the plan.|間違[まちが]い_を_認[みと]め_*ざる/ずに/ない/まい_を_得[え]ない I have to admit the mistake.
""")),
    ("N2", "tsutsu", N("つつある: on the way"), N("つつある shows a change that is just happening. It belongs to written language."), glossary("""
町[まち]_は_変[か]わり_*つつ/ながら/がち/かけ_ある The town is changing.|地球[ちきゅう]_の_気温[きおん]_は_上[あ]がり_*つつ/ながら/がち/かけ_ある The temperature of the earth is rising.
""")),
    ("N1", "yogi", N("を余儀なくされる: to be forced to"), N("を余儀なくされる says that circumstances left no choice. It is used in news and reports."), glossary("""
大会[たいかい]_は_中止[ちゅうし]_を_*余儀[よぎ]なく/遠慮[えんりょ]なく/間違[まちが]いなく/限[かぎ]りなく_された The tournament had to be cancelled.|工場[こうじょう]_は_閉鎖[へいさ]_を_*余儀[よぎ]なく/遠慮[えんりょ]なく/間違[まちが]いなく/限[かぎ]りなく_された The factory was forced to close.
""")),
    ("N1", "monotomo", N("をものともせず: undaunted by"), N("をものともせず praises somebody who does not let a difficulty stop them. Nobody says it of themselves."), glossary("""
嵐[あらし]_を_*ものともせず/皮切[かわき]りに/踏[ふ]まえて/めぐって_出発[しゅっぱつ]_した They set out in defiance of the storm.|困難[こんなん]_を_*ものともせず/皮切[かわき]りに/踏[ふ]まえて/めぐって_成[な]し遂[と]げた They achieved it, undaunted by the difficulties.
""")),
    ("N1", "kinjienai", N("を禁じ得ない: cannot help feeling"), N("を禁じ得ない stands behind a feeling that is too strong to be held back."), glossary("""
驚[おどろ]き_を_*禁[きん]じ得[え]ない/踏[ふ]まえない/問[と]わない/惜[お]しまない I cannot help being surprised.|涙[なみだ]_を_*禁[きん]じ得[え]なかった/踏[ふ]まえなかった/問[と]わなかった/惜[お]しまなかった I could not hold back my tears.
""")),
    ("N1", "nari", N("なり: no sooner than"), N("The plain form with なり says that somebody else did something surprising at the very same moment."), glossary("""
妹[いもうと]_は_帰[かえ]る_*なり/まで/ほど/だけ_寝[ね]て_しまった My younger sister fell asleep as soon as she got home.|一口[ひとくち]_飲[の]む_*なり/まで/ほど/だけ_吐[は]き出[だ]した They spat it out as soon as they had taken a sip.
""")),
    ("N1", "majiki", N("まじき: must never be"), N("まじき says that something does not befit a role or must not happen. It stands in front of a noun."), glossary("""
医者[いしゃ]_と_して_ある_*まじき/べき/らしき/ごとき_行為[こうい]_だ A doctor must never behave like that.|許[ゆる]す_*まじき/べき/らしき/ごとき_犯罪[はんざい]_だ It is a crime that must not be forgiven.
""")),
    ("N1", "nagarani", N("ながらに: just as it is"), N("ながらに describes a state that stays the whole time. It only goes with a few words, such as 生まれ, 涙 and 昔."), glossary("""
生[う]まれ_*ながらに/がてらに/ばかりに/とたんに_才能[さいのう]_が_ある They have been gifted since birth.|涙[なみだ]_*ながらに/がてらに/ばかりに/とたんに_語[かた]った They told it in tears.
""")),
    ("N1", "kiwamarinai", N("極まりない: extremely"), N("極まりない makes a judgement as strong as it can be. Mostly it is a bad one."), glossary("""
失礼[しつれい]_*極[きわ]まりない/余儀[よぎ]ない/差[さ]し支[つか]えない/相違[そうい]ない_態度[たいど]_だ That is an extremely rude attitude.|危険[きけん]_*極[きわ]まりない/余儀[よぎ]ない/差[さ]し支[つか]えない/相違[そうい]ない_道[みち]_だ It is an extremely dangerous road.
""")),
    ("N1", "taru", N("に足る: worthy of"), N("に足る says that somebody or something is good enough for it."), glossary("""
信頼[しんらい]_する_に_*足[た]る/過[す]ぎる/堪[た]えない/及[およ]ばない_人物[じんぶつ]_だ This is a person worthy of trust.|満足[まんぞく]_する_に_*足[た]る/過[す]ぎる/堪[た]えない/及[およ]ばない_結果[けっか]_だ The result is good enough to be satisfied with.
""")),
)  # fmt: skip

_SURVIVAL = glossary("""
水[みず]_を_ください Water, please.|これ_を_ください This one, please.|駅[えき]_は_どこ_です_か Where is the station?|英語[えいご]_が_わかります_か Do you understand English?
日本語[にほんご]_が_わかりません I do not understand Japanese.|もう_一度[いちど]_お願[ねが]い_します Once more, please.|カード_で_いい_です_か Is a card all right?|どうか_助[たす]けて_ください Please help me.
お会計[かいけい]_を_お願[ねが]い_します The bill, please.|予約[よやく]_が_あります I have a reservation.|道[みち]_に_迷[まよ]いました I am lost.|写真[しゃしん]_を_撮[と]って_も_いい_です_か May I take a photo?
お名前[なまえ]_は_何[なん]_です_か What is your name?|日本語[にほんご]_を_勉強[べんきょう]_して_います I am learning Japanese.|気分[きぶん]_が_悪[わる]い_です I feel ill.|全部[ぜんぶ]_で_いくら_です_か How much is it altogether?
""")  # fmt: skip

_TEXTS = (
    ("N5", "morning", N("My morning"), glossary("""
私[わたし]_は_毎朝[まいあさ]_六時[ろくじ]_に_起[お]きます I get up at six every morning.|水[みず]_を_飲[の]んで_顔[かお]_を_洗[あら]います I drink water and wash my face.
七時[しちじ]_に_朝[あさ]ご飯[はん]_を_食[た]べます I have breakfast at seven.|それから_電車[でんしゃ]_で_学校[がっこう]_へ_行[い]きます Then I go to school by train.
""")),
    ("N5", "weekend", N("A day in the mountains"), glossary("""
土曜日[どようび]_に_友[とも]だち_と_山[やま]_へ_行[い]きました On Saturday I went to the mountains with a friend.|天気[てんき]_は_とても_よかった_です The weather was very good.
山[やま]_の_上[うえ]_で_おにぎり_を_食[た]べました We ate rice balls at the top of the mountain.|少[すこ]し_疲[つか]れました_が_楽[たの]しかった_です I was a little tired, but it was fun.
""")),
    ("N4", "umbrella", N("The lost umbrella"), glossary("""
昨日[きのう]_電車[でんしゃ]_に_傘[かさ]_を_忘[わす]れて_しまいました Yesterday I left my umbrella on the train.|駅員[えきいん]さん_に_聞[き]いたら_すぐ_調[しら]べて_くれました When I asked at the station, somebody looked into it at once.
傘[かさ]_は_次[つぎ]_の_駅[えき]_に_届[とど]いて_いました The umbrella had been handed in at the next station.|とても_親切[しんせつ]_だ_と_思[おも]いました I thought that was very kind.
""")),
    ("N4", "curry", N("Curry tonight"), glossary("""
今晩[こんばん]_カレー_を_作[つく]ろう_と_思[おも]って_います I am thinking of making curry tonight.|野菜[やさい]_を_小[ちい]さく_切[き]って_よく_炒[いた]めます I cut the vegetables small and fry them well.
水[みず]_を_入[い]れて_二十分[にじゅっぷん]_煮[に]ます I add water and let it cook for twenty minutes.|最後[さいご]_に_味[あじ]_を_見[み]なければ_なりません At the end I have to taste it.
""")),
    ("N3", "town", N("From the city to a small town"), glossary("""
三年[さんねん]_前[まえ]_に_都会[とかい]_から_小[ちい]さな_町[まち]_へ_引[ひ]っ越[こ]しました Three years ago I moved from the city to a small town.|最初[さいしょ]_は_不便[ふべん]_だ_と_感[かん]じました At first I found it inconvenient.
しかし_近所[きんじょ]_の_人[ひと]_と_話[はな]す_ように_なって_気持[きも]ち_が_変[か]わりました But my feelings changed once I began to talk with the neighbours.|今[いま]_は_静[しず]か_な_生活[せいかつ]_に_満足[まんぞく]_して_います Now I am happy with my quiet life.
""")),
    ("N3", "library", N("Reading to children"), glossary("""
週末[しゅうまつ]_は_図書館[としょかん]_で_子[こ]ども_に_本[ほん]_を_読[よ]んで_います At weekends I read books to children at the library.|子[こ]どもたち_の_反応[はんのう]_に_よって_読[よ]み方[かた]_を_変[か]えます I change the way I read depending on how the children react.
難[むずか]しい_言葉[ことば]_は_絵[え]_を_使[つか]って_説明[せつめい]_します I explain difficult words with pictures.|笑顔[えがお]_を_見[み]る_と_続[つづ]けて_よかった_と_思[おも]います When I see them smile, I am glad that I kept going.
""")),
    ("N2", "remote", N("Working from home"), glossary("""
在宅[ざいたく]_勤務[きんむ]_を_導入[どうにゅう]_する_企業[きぎょう]_が_増[ふ]え_つつ_ある More and more companies are introducing work from home.|通勤[つうきん]_の_時間[じかん]_が_なくなる_一方[いっぽう]で_仕事[しごと]_と_生活[せいかつ]_の_区別[くべつ]_が_難[むずか]しく_なる There is no more commuting, but it becomes harder to separate work from life.
同僚[どうりょう]_と_気軽[きがる]_に_相談[そうだん]_できない_と_いう_声[こえ]_も_多[おお]い Many also say that they cannot easily ask a colleague for advice.|環境[かんきょう]_に_応[おう]じて_働[はたら]き方[かた]_を_選[えら]べる_こと_が_重要[じゅうよう]_だ What matters is that people can choose a way of working that suits their situation.
""")),
    ("N2", "village", N("New life for a village"), glossary("""
この_村[むら]_で_は_人口[じんこう]_の_減少[げんしょう]_が_深刻[しんこく]_な_問題[もんだい]_と_なって_いる In this village, the shrinking population has become a serious problem.|そこで_住民[じゅうみん]_は_空[あ]き家[や]_を_宿[やど]_と_して_再利用[さいりよう]_する_こと_に_した So the residents decided to use empty houses as inns.
予想[よそう]_に_反[はん]して_海外[かいがい]_から_の_客[きゃく]_も_訪[おとず]れる_ように_なった Against all expectations, guests from abroad began to come, too.|村[むら]_は_少[すこ]しずつ_活気[かっき]_を_取[と]り戻[もど]して_いる Little by little, the village is coming back to life.
""")),
    ("N1", "craft", N("Who will carry it on?"), glossary("""
伝統[でんとう]_工芸[こうげい]_の_多[おお]く_は_後継者[こうけいしゃ]_の_不足[ふそく]_に_直面[ちょくめん]_して_いる Many traditional crafts face a lack of successors.|匠[たくみ]_の_技[わざ]_は_一朝一夕[いっちょういっせき]_に_身[み]_に_付[つ]く_もの_で_は_ない The skill of a master is not acquired overnight.
効率[こうりつ]_ばかり_を_追[お]えば_失[うしな]われる_もの_も_少[すく]なくない If we only chase efficiency, quite a few things will be lost.|受[う]け継[つ]ぐ_価値[かち]_を_問[と]い直[なお]す_時期[じき]_に_来[き]て_いる The time has come to ask anew what is worth passing on.
""")),
    ("N1", "silence", N("What silence says"), glossary("""
沈黙[ちんもく]_は_必[かなら]ずしも_無関心[むかんしん]_を_意味[いみ]_する_わけ_で_は_ない Silence does not necessarily mean indifference.|言葉[ことば]_に_する_まで_の_間[ま]_に_こそ_相手[あいて]_へ_の_配慮[はいりょ]_が_潜[ひそ]んで_いる Consideration for the other person is hidden in the very pause before the words.
性急[せいきゅう]_な_結論[けつろん]_は_往々[おうおう]_に_して_誤解[ごかい]_を_招[まね]く Hasty conclusions often lead to misunderstandings.|耳[みみ]_を_傾[かたむ]ける_姿勢[しせい]_が_対話[たいわ]_の_礎[いしずえ]_と_なる The willingness to listen becomes the foundation of a dialogue.
""")),
)  # fmt: skip


@dataclass(frozen=True)
class Sentence:
    id: str
    pieces: tuple[str, ...]  # With ``[…]`` behind each kanji.
    gap: int  # Which piece a question leaves out, or -1.
    wrong: tuple[str, ...]  # What does not fit into the gap.
    text: str
    sound: str
    romaji: str
    meaning: str
    level: str


@dataclass(frozen=True)
class Point:
    id: str
    name: str
    text: str
    level: str
    sentences: tuple[str, ...]


@dataclass(frozen=True)
class Passage:
    id: str
    name: str
    level: str
    sentences: tuple[str, ...]


def _sentence(key: str, meaning: str, level: str) -> Sentence:
    pieces: list[str] = []
    gap, wrong = -1, tuple[str, ...]()
    for at, piece in enumerate(key.split("_")):
        if piece.startswith("*"):
            piece, *others = piece[1:].split("/")
            gap, wrong = at, tuple(others)
        pieces.append(piece)
    said = [PARTICLES.get(piece, reading(piece)) if at else reading(piece) for at, piece in enumerate(pieces)]
    text = "".join(map(written, pieces))
    return Sentence(f"s:{text}", tuple(pieces), gap, wrong, text, "".join(said), " ".join(map(romaji, said)), meaning, level)  # fmt: skip


@cache
def _all() -> tuple[tuple[Sentence, ...], tuple[Point, ...], tuple[Passage, ...]]:
    sentences: list[Sentence] = []

    def take(found: dict[str, Any], level: str) -> tuple[str, ...]:
        mine = [_sentence(key, meaning, level) for key, meaning in found.items()]
        sentences.extend(mine)
        return tuple(sentence.id for sentence in mine)

    take(_SURVIVAL, "N5")
    points = tuple(Point(f"g:{key}", name, text, level, take(found, level)) for level, key, name, text, found in _POINTS)  # fmt: skip
    texts = tuple(Passage(f"t:{key}", name, level, take(found, level)) for level, key, name, found in _TEXTS)
    return tuple(sentences), points, texts


@cache
def sentences() -> dict[str, Sentence]:
    return {sentence.id: sentence for sentence in _all()[0]}


def survival() -> tuple[Sentence, ...]:
    return _all()[0][: len(_SURVIVAL)]


def points(level: str = "") -> tuple[Point, ...]:
    return tuple(point for point in _all()[1] if level in {"", point.level})


def texts(level: str = "") -> tuple[Passage, ...]:
    return tuple(text for text in _all()[2] if level in {"", text.level})


def public() -> dict[str, Any]:
    return {
        "levels": LEVELS, "sentences": [asdict(sentence) for sentence in sentences().values()],
        "points": [asdict(point) for point in points()], "texts": [asdict(text) for text in texts()],
    }  # fmt: skip
