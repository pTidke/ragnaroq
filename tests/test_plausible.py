"""Does a page's text read like words? Real text of many kinds against the same text under wrong character maps."""

import io
import json
import random
import re
import string
from pathlib import Path

import pdf_cases as cases
import pdfplumber
import pytest

from ragnaroq import native, policy
from ragnaroq.config import Config, Policy
from ragnaroq.model import Document, Engine, Flag, Line, Page, Reading, Source
from ragnaroq.plausible import implausible

REFERENCES = Path(__file__).parents[1] / "references"

# The first two articles of the Universal Declaration of Human Rights.
TEXTS = {
    "English": """All human beings are born free and equal in dignity and rights. They are endowed with reason and
        conscience and should act towards one another in a spirit of brotherhood. Everyone is entitled to all the
        rights and freedoms set forth in this Declaration, without distinction of any kind, such as race, colour,
        sex, language, religion, political or other opinion, national or social origin, property, birth or other
        status.""",
    "German": """Alle Menschen sind frei und gleich an Würde und Rechten geboren. Sie sind mit Vernunft und Gewissen
        begabt und sollen einander im Geist der Brüderlichkeit begegnen. Jeder hat Anspruch auf die in dieser
        Erklärung verkündeten Rechte und Freiheiten ohne irgendeinen Unterschied, etwa nach Rasse, Hautfarbe,
        Geschlecht, Sprache, Religion, politischer oder sonstiger Überzeugung.""",
    "French": """Tous les êtres humains naissent libres et égaux en dignité et en droits. Ils sont doués de raison et
        de conscience et doivent agir les uns envers les autres dans un esprit de fraternité. Chacun peut se
        prévaloir de tous les droits et de toutes les libertés proclamés dans la présente Déclaration, sans
        distinction aucune, notamment de race, de couleur, de sexe, de langue, de religion.""",
    "Spanish": """Todos los seres humanos nacen libres e iguales en dignidad y derechos y, dotados como están de razón
        y conciencia, deben comportarse fraternalmente los unos con los otros. Toda persona tiene los derechos y
        libertades proclamados en esta Declaración, sin distinción alguna de raza, color, sexo, idioma.""",
    "Polish": """Wszyscy ludzie rodzą się wolni i równi pod względem swej godności i swych praw. Są oni obdarzeni
        rozumem i sumieniem i powinni postępować wobec innych w duchu braterstwa. Każdy człowiek posiada wszystkie
        prawa i wolności zawarte w niniejszej Deklaracji bez względu na jakiekolwiek różnice rasy, koloru, płci,
        języka, wyznania, poglądów politycznych i innych, narodowości, pochodzenia społecznego.""",
    "Vietnamese": """Tất cả mọi người sinh ra đều được tự do và bình đẳng về nhân phẩm và quyền lợi. Mọi con người đều
        được tạo hoá ban cho lý trí và lương tâm và cần phải đối xử với nhau trong tình anh em. Mọi người đều được
        hưởng những quyền tự do ghi trong bản Tuyên ngôn này không phân biệt chủng tộc, màu da, giới tính, ngôn
        ngữ, tôn giáo, chính kiến, nguồn gốc dân tộc hay xã hội, tài sản, thành phần xuất thân.""",
}
HINDI = """सभी मनुष्यों को गौरव और अधिकारों के मामले में जन्मजात स्वतन्त्रता और समानता प्राप्त है। उन्हें बुद्धि और अन्तरात्मा की देन
    प्राप्त है और परस्पर उन्हें भाईचारे के भाव से बर्ताव करना चाहिए।"""
RUSSIAN = """Все люди рождаются свободными и равными в своем достоинстве и правах. Они наделены разумом и совестью и
    должны поступать в отношении друг друга в духе братства."""


def _letters(change):
    """A map that changes the 26 letters, small and capital alike."""
    small = "".join(change(i) for i in range(26))
    return str.maketrans(string.ascii_letters, small + small.upper())


def _exchanged(letters: str, seed: int = 1):
    mixed = list(letters)
    random.Random(seed).shuffle(mixed)
    return str.maketrans(letters, "".join(mixed))


def by_first_use(text: str) -> str:
    """Each character gets the next code from "!" on, as in a font that holds only the glyphs a file uses."""
    codes: dict[str, str] = {}
    return "".join(c if c.isspace() else codes.setdefault(c, chr(33 + len(codes))) for c in text)


# What a page says when its font has a wrong character map: each is one that PDFs in use have, or worse.
MAPS = {
    "the next letter": _letters(lambda i: chr(97 + (i + 1) % 26)),
    "the third letter on": _letters(lambda i: chr(97 + (i + 3) % 26)),
    "letters exchanged": _exchanged(string.ascii_lowercase) | _exchanged(string.ascii_uppercase),
    "letters and digits exchanged": _exchanged(string.ascii_letters + string.digits),
    "glyph numbers": {code: code - 29 for code in range(32, 127)},
}


@pytest.mark.parametrize("language", TEXTS)
def test_real_text_reads_like_words(language):
    text = TEXTS[language]
    assert not implausible(text.splitlines())
    assert not implausible([text.upper()])


@pytest.mark.parametrize("name", MAPS)
@pytest.mark.parametrize("language", TEXTS)
def test_text_under_a_wrong_map_does_not(language, name):
    assert implausible(TEXTS[language].translate(MAPS[name]).splitlines())


def test_a_map_that_makes_marks_of_letters_is_seen():
    text = by_first_use(TEXTS["English"])
    assert text.startswith('!"" #$%')  # hardly a word is left that a list of letters could judge
    assert implausible([text])


def test_words_that_a_wrong_map_breaks_with_digits_are_judged_when_they_recur():
    # Eight of the letters became digits. A word comes back on a page, a code does not.
    broken = str.maketrans("etaoinsh", "01234567")
    text = TEXTS["English"].translate(_exchanged(string.ascii_lowercase)).translate(broken)
    assert implausible([text, text]) and not implausible([text])


def test_text_in_another_script_is_not_judged_by_latin_words():
    assert not implausible([HINDI]) and not implausible([RUSSIAN])


def test_cyrillic_or_greek_read_as_western_letters_is_seen():
    assert implausible([RUSSIAN.encode("cp1251").decode("latin-1")])
    greek = "Όλοι οι άνθρωποι γεννιούνται ελεύθεροι και ίσοι στην αξιοπρέπεια και τα δικαιώματα. Είναι προικισμένοι"
    assert implausible([greek.encode("cp1253").decode("latin-1")])


def test_hindi_in_a_font_that_draws_it_from_latin_letters_is_seen():
    # The same first article as an old Hindi font (Kruti Dev) holds it: the page shows Hindi, the text says this.
    assert implausible(
        [
            'lHkh euq";ksa dks xkSjo vkSj vf/kdkjksa ds ekeys esa tUetkr LorU=rk vkSj lekurk izkIr gSA mUgsa cqf)',
            "vkSj vUrjkRek dh nsu izkIr gS vkSj ijLij mUgsa HkkbZpkjs ds Hkko ls crkZo djuk pkfg,A lHkh dks bl",
            '?kks"k.kk esa lfUufgr lHkh vf/kdkjksa vkSj vkt+kfn;ksa dks izkIr djus dk gd+ gS vkSj bl ekeys esa tkfr',
        ]
    )


def test_a_few_words_are_not_enough_to_judge():
    wrong = TEXTS["English"].translate(MAPS["the next letter"])
    assert not implausible(wrong.split()[:8]) and not implausible([]) and not implausible(["", " "])


def test_codes_and_numbers_are_not_words():
    made = random.Random(3)
    assert not implausible(
        ["AFG ALB DZA ASM AND AGO AIA ATA ATG ARG ARM ABW AUS AUT AZE BHS BHR BGD BRB BLR BEL"] * 3
    )
    assert not implausible([f"{made.getrandbits(256):064x}" for _ in range(60)])
    assert not implausible(
        [f"KX-{made.randrange(10**4)}-RTB/{made.randrange(99)}  $1,204.50  (12.5%)" for _ in range(60)]
    )
    assert not implausible(
        ["".join(made.choices(string.ascii_uppercase + string.digits, k=16)) for _ in range(60)]
    )
    assert not implausible(["Total " + ". " * 60 + "12", "=" * 90, "_" * 90, "a" * 90] * 20)


def test_codes_among_words_are_not_taken_for_a_wrong_map():
    made = random.Random(5)
    codes = ["".join(made.choices("BCDFGHJKLMNPQRSTVWXZ", k=4)) for _ in range(60)]
    items = "Hose clamp", "Brass elbow", "Rubber seal"
    joined = [f"{code}{'-/.'[n % 3]}{4100 + n} {items[n % 3]} {n} mm {n}.95" for n, code in enumerate(codes)]
    alone = [f"{code} {items[n % 3]} {n} mm {n}.95" for n, code in enumerate(codes)]
    assert not implausible(joined) and not implausible(alone)
    # In a text all in capitals, a word is a word.
    assert implausible(
        [line.translate(MAPS["the next letter"]) for line in TEXTS["English"].upper().splitlines()]
    )


def test_a_table_of_figures_is_not_taken_for_marks():
    made = random.Random(5)

    def figures(shapes: tuple[str, ...]) -> list[str]:
        rows = ([made.choice(shapes).format(made.random() * 9) for _ in range(12)] for _ in range(25))
        return ["Monthly return of the fund", *(f"{1995 + n} {' '.join(row)}" for n, row in enumerate(rows))]

    assert not implausible(figures(("{:.1f}%", "({:.1f})%", "({:.1f}%)")))
    assert not implausible(figures(("${:.2f}", "$({:.2f})", "($ {:.2f})")))
    assert not implausible(figures(("{:.2f}***", "{:.2f}**", "({:.2f})")))


@pytest.mark.parametrize("one", ["?", "•", "□", "a", "*", "\ufffd"])
def test_a_map_that_makes_one_character_of_all_letters_is_seen(one):
    text = TEXTS["English"].splitlines()
    assert implausible([re.sub(r"[^\W\d_]", one, line) for line in text])
    # A rule, a row of stars or a hidden number does not make a page of it.
    assert not implausible([*text, one * 60, one * 8, f"{one * 4} {one * 4} {one * 4} 4410"])


def test_program_text_and_data_are_not_taken_for_a_wrong_map():
    schema = json.loads((REFERENCES.parent / "schemas" / "document.schema.json").read_text(encoding="utf-8"))
    assert not implausible(json.dumps(schema, indent=1).splitlines()[:60])
    assert not implausible([json.dumps(schema, separators=(",", ":"))[:4000]])
    assert not implausible(Path(native.__file__).read_text(encoding="utf-8").splitlines()[:60])


def _open_pdfs():
    """The PDFs of the repository that are open data, all but the damaged ones."""
    for folder in ("names/tuning/real", "names/tuning/generated"):
        yield from sorted((REFERENCES / folder).glob("*.pdf"))
    yield REFERENCES / "chunking" / "public" / "rp-24-40.pdf"
    yield REFERENCES / "chunking" / "generated" / "notice.pdf"


def test_no_page_of_the_reference_pdfs_is_taken_for_a_wrong_map_and_each_wrong_map_of_it_is_seen():
    pages = {}
    for path in _open_pdfs():
        with pdfplumber.open(io.BytesIO(path.read_bytes())) as pdf:
            for number, page in enumerate(pdf.pages[:3], start=1):
                lines = native.read_page(page, number, Config()).lines
                pages[path.name, number] = [line.text for line in lines]
    assert len(pages) > 60
    assert [key for key, texts in pages.items() if implausible(texts)] == []
    long = {key: "\n".join(texts) for key, texts in pages.items() if len("".join(texts)) > 1200}
    assert len(long) > 40
    missed = [
        (key, name)
        for key, text in long.items()
        for name in MAPS
        if not implausible([text.translate(MAPS[name])])
    ]
    assert missed == []


# ---- the verdict on a line


RULE = "native.text-implausible"
WRONG = [text.translate(MAPS["the next letter"]) for text in cases.LEFT]


def judged(lines, *, trust=True, page_flags=()):
    """The rules on each line of a page, after the policy decided it twice: a stored document is judged again."""
    page = Page(number=1, width=612, height=792, kind="native", lines=lines, flags=list(page_flags))
    document = Document(
        source=Source(sha256="0", bytes=0, filename="t.pdf", pages=1),
        engine=Engine(name="t", version="0", policy_version="0", config_sha256="0", components={}),
        created_at="2026-01-01T00:00:00Z",
        pages=[page],
    )
    for _ in range(2):
        policy.decide(document, Policy(accept_native_without_crosscheck=trust))
    return [[flag.rule for flag in line.flags] for line in document.lines()]


def text_layer(texts, **more):
    return [
        Line(id=f"p1-l{i}", page=1, order=i, raw=text, text=text, source="native", **more)
        for i, text in enumerate(texts, start=1)
    ]


def test_each_line_of_a_wrong_text_layer_is_flagged_when_no_ocr_read_it():
    assert judged(text_layer(WRONG)) == [[RULE]] * len(WRONG)
    assert judged(text_layer(cases.LEFT)) == [[]] * len(cases.LEFT)
    # Also where the line is flagged for want of a second reading: that says less than this.
    assert judged(text_layer(WRONG), trust=False) == [["crosscheck.not-run", RULE]] * len(WRONG)
    over_a_scan = Flag(rule="native.image-backed", severity="review", message="")
    assert judged(text_layer(WRONG), page_flags=[over_a_scan]) == [["crosscheck.not-run", RULE]] * len(WRONG)


def test_a_line_that_an_ocr_engine_read_is_judged_by_that_reading():
    lines = text_layer(WRONG)
    for line, right in zip(lines[1:], cases.LEFT[1:], strict=True):
        line.readings = [Reading(source="ocr:one", text=right)]
    assert judged(lines) == [[RULE], *[["crosscheck.disagreement"]] * (len(WRONG) - 1)]
    # A third reading, by a model, checks nothing: only a second one does.
    assert judged(text_layer(WRONG, readings=[Reading(source="vlm:one", text="x")])) == [[RULE]] * len(WRONG)


def test_only_a_text_layer_is_judged_this_way():
    ocr = [line.model_copy(update={"source": "ocr:one"}) for line in text_layer(WRONG)]
    assert judged(ocr) == [["ocr.single-reading"]] * len(WRONG)
    exact = [line.model_copy(update={"source": "docx"}) for line in text_layer(WRONG)]
    assert judged(exact) == [[]] * len(WRONG)
