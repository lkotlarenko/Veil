# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small decks that come with Veil, so that somebody can begin without any file and without the internet.

Everything in them was written for Veil. A deck speaks the language of whoever adds it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from veil.core.i18n import N, language, t
from veil.core.learning import StudyCard

LANGUAGES = ("en", "es", "pt")
_NAMES = {"en": N("English"), "es": N("Spanish"), "pt": N("Portuguese")}

# English, Spanish, Portuguese.
_WORDS = """
hello|hola|olá
goodbye|adiós|tchau
please|por favor|por favor
thank you|gracias|obrigado, obrigada
yes|sí|sim
no|no|não
excuse me|disculpe|com licença
I|yo|eu
you|tú|você
he|él|ele
she|ella|ela
we|nosotros, nosotras|nós
the friend|el amigo, la amiga|o amigo, a amiga
the family|la familia|a família
the mother|la madre|a mãe
the father|el padre|o pai
the child|el niño, la niña|a criança
the house|la casa|a casa
the door|la puerta|a porta
the window|la ventana|a janela
the table|la mesa|a mesa
the chair|la silla|a cadeira
the bed|la cama|a cama
the street|la calle|a rua
the city|la ciudad|a cidade
the water|el agua|a água
the bread|el pan|o pão
the milk|la leche|o leite
the coffee|el café|o café
the apple|la manzana|a maçã
the egg|el huevo|o ovo
the fish|el pescado|o peixe
the dog|el perro|o cachorro
the cat|el gato|o gato
the bird|el pájaro|o pássaro
the tree|el árbol|a árvore
the flower|la flor|a flor
the sun|el sol|o sol
the moon|la luna|a lua
the rain|la lluvia|a chuva
the day|el día|o dia
the night|la noche|a noite
today|hoy|hoje
tomorrow|mañana|amanhã
yesterday|ayer|ontem
now|ahora|agora
the book|el libro|o livro
the school|la escuela|a escola
the work|el trabajo|o trabalho
the money|el dinero|o dinheiro
the time|el tiempo|o tempo
big|grande|grande
small|pequeño|pequeno
good|bueno|bom
bad|malo|ruim
new|nuevo|novo
old|viejo|velho
hot|caliente|quente
cold|frío|frio
to eat|comer|comer
to drink|beber|beber
to sleep|dormir|dormir
to speak|hablar|falar
to read|leer|ler
to write|escribir|escrever
to go|ir|ir
to come|venir|vir
to see|ver|ver
to buy|comprar|comprar
to help|ayudar|ajudar
"""

# The country and its capital, in each language.
_CAPITALS = """
Argentina|Buenos Aires|Argentina|Buenos Aires|Argentina|Buenos Aires
Australia|Canberra|Australia|Canberra|Austrália|Camberra
Austria|Vienna|Austria|Viena|Áustria|Viena
Belgium|Brussels|Bélgica|Bruselas|Bélgica|Bruxelas
Brazil|Brasília|Brasil|Brasilia|Brasil|Brasília
Bulgaria|Sofia|Bulgaria|Sofía|Bulgária|Sófia
Canada|Ottawa|Canadá|Ottawa|Canadá|Ottawa
Chile|Santiago|Chile|Santiago|Chile|Santiago
China|Beijing|China|Pekín|China|Pequim
Colombia|Bogotá|Colombia|Bogotá|Colômbia|Bogotá
Croatia|Zagreb|Croacia|Zagreb|Croácia|Zagreb
Cuba|Havana|Cuba|La Habana|Cuba|Havana
Denmark|Copenhagen|Dinamarca|Copenhague|Dinamarca|Copenhague
Ecuador|Quito|Ecuador|Quito|Equador|Quito
Egypt|Cairo|Egipto|El Cairo|Egito|Cairo
Estonia|Tallinn|Estonia|Tallin|Estônia|Tallinn
Ethiopia|Addis Ababa|Etiopía|Adís Abeba|Etiópia|Adis Abeba
Finland|Helsinki|Finlandia|Helsinki|Finlândia|Helsinque
France|Paris|Francia|París|França|Paris
Germany|Berlin|Alemania|Berlín|Alemanha|Berlim
Ghana|Accra|Ghana|Acra|Gana|Acra
Greece|Athens|Grecia|Atenas|Grécia|Atenas
Hungary|Budapest|Hungría|Budapest|Hungria|Budapeste
Iceland|Reykjavik|Islandia|Reikiavik|Islândia|Reykjavik
India|New Delhi|India|Nueva Delhi|Índia|Nova Déli
Ireland|Dublin|Irlanda|Dublín|Irlanda|Dublin
Italy|Rome|Italia|Roma|Itália|Roma
Japan|Tokyo|Japón|Tokio|Japão|Tóquio
Kenya|Nairobi|Kenia|Nairobi|Quênia|Nairóbi
Latvia|Riga|Letonia|Riga|Letônia|Riga
Lithuania|Vilnius|Lituania|Vilna|Lituânia|Vilnius
Mexico|Mexico City|México|Ciudad de México|México|Cidade do México
Morocco|Rabat|Marruecos|Rabat|Marrocos|Rabat
Netherlands|Amsterdam|Países Bajos|Ámsterdam|Países Baixos|Amsterdã
New Zealand|Wellington|Nueva Zelanda|Wellington|Nova Zelândia|Wellington
Nigeria|Abuja|Nigeria|Abuya|Nigéria|Abuja
Norway|Oslo|Noruega|Oslo|Noruega|Oslo
Paraguay|Asunción|Paraguay|Asunción|Paraguai|Assunção
Peru|Lima|Perú|Lima|Peru|Lima
Philippines|Manila|Filipinas|Manila|Filipinas|Manila
Poland|Warsaw|Polonia|Varsovia|Polônia|Varsóvia
Portugal|Lisbon|Portugal|Lisboa|Portugal|Lisboa
Romania|Bucharest|Rumanía|Bucarest|Romênia|Bucareste
Senegal|Dakar|Senegal|Dakar|Senegal|Dacar
Serbia|Belgrade|Serbia|Belgrado|Sérvia|Belgrado
Slovakia|Bratislava|Eslovaquia|Bratislava|Eslováquia|Bratislava
Slovenia|Ljubljana|Eslovenia|Liubliana|Eslovênia|Liubliana
South Korea|Seoul|Corea del Sur|Seúl|Coreia do Sul|Seul
Spain|Madrid|España|Madrid|Espanha|Madri
Sweden|Stockholm|Suecia|Estocolmo|Suécia|Estocolmo
Switzerland|Bern|Suiza|Berna|Suíça|Berna
Thailand|Bangkok|Tailandia|Bangkok|Tailândia|Bangkok
Turkey|Ankara|Turquía|Ankara|Turquia|Ancara
Ukraine|Kyiv|Ucrania|Kiev|Ucrânia|Kiev
United Kingdom|London|Reino Unido|Londres|Reino Unido|Londres
United States|Washington, D.C.|Estados Unidos|Washington D. C.|Estados Unidos|Washington, D.C.
Uruguay|Montevideo|Uruguay|Montevideo|Uruguai|Montevidéu
Venezuela|Caracas|Venezuela|Caracas|Venezuela|Caracas
Vietnam|Hanoi|Vietnam|Hanói|Vietnã|Hanói
"""

# The symbol, and the name in each language. In the order of their numbers.
_ELEMENTS = """
H|Hydrogen|Hidrógeno|Hidrogênio
He|Helium|Helio|Hélio
Li|Lithium|Litio|Lítio
Be|Beryllium|Berilio|Berílio
B|Boron|Boro|Boro
C|Carbon|Carbono|Carbono
N|Nitrogen|Nitrógeno|Nitrogênio
O|Oxygen|Oxígeno|Oxigênio
F|Fluorine|Flúor|Flúor
Ne|Neon|Neón|Neônio
Na|Sodium|Sodio|Sódio
Mg|Magnesium|Magnesio|Magnésio
Al|Aluminium|Aluminio|Alumínio
Si|Silicon|Silicio|Silício
P|Phosphorus|Fósforo|Fósforo
S|Sulfur|Azufre|Enxofre
Cl|Chlorine|Cloro|Cloro
Ar|Argon|Argón|Argônio
K|Potassium|Potasio|Potássio
Ca|Calcium|Calcio|Cálcio
Sc|Scandium|Escandio|Escândio
Ti|Titanium|Titanio|Titânio
V|Vanadium|Vanadio|Vanádio
Cr|Chromium|Cromo|Cromo
Mn|Manganese|Manganeso|Manganês
Fe|Iron|Hierro|Ferro
Co|Cobalt|Cobalto|Cobalto
Ni|Nickel|Níquel|Níquel
Cu|Copper|Cobre|Cobre
Zn|Zinc|Zinc|Zinco
Ga|Gallium|Galio|Gálio
Ge|Germanium|Germanio|Germânio
As|Arsenic|Arsénico|Arsênio
Se|Selenium|Selenio|Selênio
Br|Bromine|Bromo|Bromo
Kr|Krypton|Kriptón|Criptônio
Rb|Rubidium|Rubidio|Rubídio
Sr|Strontium|Estroncio|Estrôncio
Y|Yttrium|Itrio|Ítrio
Zr|Zirconium|Circonio|Zircônio
Nb|Niobium|Niobio|Nióbio
Mo|Molybdenum|Molibdeno|Molibdênio
Tc|Technetium|Tecnecio|Tecnécio
Ru|Ruthenium|Rutenio|Rutênio
Rh|Rhodium|Rodio|Ródio
Pd|Palladium|Paladio|Paládio
Ag|Silver|Plata|Prata
Cd|Cadmium|Cadmio|Cádmio
In|Indium|Indio|Índio
Sn|Tin|Estaño|Estanho
Sb|Antimony|Antimonio|Antimônio
Te|Tellurium|Telurio|Telúrio
I|Iodine|Yodo|Iodo
Xe|Xenon|Xenón|Xenônio
Cs|Caesium|Cesio|Césio
Ba|Barium|Bario|Bário
La|Lanthanum|Lantano|Lantânio
Ce|Cerium|Cerio|Cério
Pr|Praseodymium|Praseodimio|Praseodímio
Nd|Neodymium|Neodimio|Neodímio
Pm|Promethium|Prometio|Promécio
Sm|Samarium|Samario|Samário
Eu|Europium|Europio|Európio
Gd|Gadolinium|Gadolinio|Gadolínio
Tb|Terbium|Terbio|Térbio
Dy|Dysprosium|Disprosio|Disprósio
Ho|Holmium|Holmio|Hólmio
Er|Erbium|Erbio|Érbio
Tm|Thulium|Tulio|Túlio
Yb|Ytterbium|Iterbio|Itérbio
Lu|Lutetium|Lutecio|Lutécio
Hf|Hafnium|Hafnio|Háfnio
Ta|Tantalum|Tántalo|Tântalo
W|Tungsten|Wolframio|Tungstênio
Re|Rhenium|Renio|Rênio
Os|Osmium|Osmio|Ósmio
Ir|Iridium|Iridio|Irídio
Pt|Platinum|Platino|Platina
Au|Gold|Oro|Ouro
Hg|Mercury|Mercurio|Mercúrio
Tl|Thallium|Talio|Tálio
Pb|Lead|Plomo|Chumbo
Bi|Bismuth|Bismuto|Bismuto
Po|Polonium|Polonio|Polônio
At|Astatine|Astato|Astato
Rn|Radon|Radón|Radônio
Fr|Francium|Francio|Frâncio
Ra|Radium|Radio|Rádio
Ac|Actinium|Actinio|Actínio
Th|Thorium|Torio|Tório
Pa|Protactinium|Protactinio|Protactínio
U|Uranium|Uranio|Urânio
Np|Neptunium|Neptunio|Netúnio
Pu|Plutonium|Plutonio|Plutônio
Am|Americium|Americio|Amerício
Cm|Curium|Curio|Cúrio
Bk|Berkelium|Berkelio|Berquélio
Cf|Californium|Californio|Califórnio
Es|Einsteinium|Einstenio|Einstênio
Fm|Fermium|Fermio|Férmio
Md|Mendelevium|Mendelevio|Mendelévio
No|Nobelium|Nobelio|Nobélio
Lr|Lawrencium|Lawrencio|Laurêncio
Rf|Rutherfordium|Rutherfordio|Rutherfórdio
Db|Dubnium|Dubnio|Dúbnio
Sg|Seaborgium|Seaborgio|Seabórgio
Bh|Bohrium|Bohrio|Bóhrio
Hs|Hassium|Hasio|Hássio
Mt|Meitnerium|Meitnerio|Meitnério
Ds|Darmstadtium|Darmstatio|Darmstádtio
Rg|Roentgenium|Roentgenio|Roentgênio
Cn|Copernicium|Copernicio|Copernício
Nh|Nihonium|Nihonio|Nihônio
Fl|Flerovium|Flerovio|Fleróvio
Mc|Moscovium|Moscovio|Moscóvio
Lv|Livermorium|Livermorio|Livermório
Ts|Tennessine|Teneso|Tenessino
Og|Oganesson|Oganesón|Oganessônio
"""

_SPELLING = "Alfa Bravo Charlie Delta Echo Foxtrot Golf Hotel India Juliett Kilo Lima Mike November Oscar Papa Quebec Romeo Sierra Tango Uniform Victor Whiskey X-ray Yankee Zulu"


@dataclass(frozen=True)
class Starter:
    id: str
    name: str
    text: str
    icon: str
    cards: Callable[[], list[StudyCard]]


def _rows(table: str) -> list[list[str]]:
    return [line.split("|") for line in table.strip().splitlines()]


def _at() -> int:
    """The place of the present language in the tables above."""
    spoken = language().split("-")[0]
    return LANGUAGES.index(spoken) if spoken in LANGUAGES else 0


def _words(own: int, other: int) -> list[StudyCard]:
    return [StudyCard(f"word-{number}", row[own], row[other]) for number, row in enumerate(_rows(_WORDS), 1)]


def _capitals() -> list[StudyCard]:
    at = _at()
    return [
        StudyCard(f"capital-{number}", row[2 * at], row[2 * at + 1])
        for number, row in enumerate(_rows(_CAPITALS), 1)
    ]


def _elements() -> list[StudyCard]:
    at = _at()
    return [
        StudyCard(f"element-{number}", row[0], f"{row[1 + at]}\n\n{t('Number {number}', number=number)}")
        for number, row in enumerate(_rows(_ELEMENTS), 1)
    ]


def _letters() -> list[StudyCard]:
    return [StudyCard(f"letter-{word[0].lower()}", word[0], word) for word in _SPELLING.split()]


def starters() -> list[Starter]:
    own = _at()
    return [
        *(
            Starter(
                f"words-{LANGUAGES[own]}-{code}",
                t("First words: {language}", language=t(_NAMES[code])),
                t("Greetings, family, home, food and the most useful verbs."),
                "languages",
                lambda other=number: _words(own, other),  # type: ignore[misc]
            )
            for number, code in enumerate(LANGUAGES)
            if number != own
        ),
        Starter(f"capitals-{LANGUAGES[own]}", t("Capitals of the world"), t("A country, and its capital."), "globe", _capitals),
        Starter(f"elements-{LANGUAGES[own]}", t("Chemical elements"), t("A symbol, and the name and number of its element."), "shapes", _elements),
        Starter("spelling", t("Spelling alphabet"), t("The words with which radio operators and pilots spell."), "radio", _letters),
    ]  # fmt: skip
