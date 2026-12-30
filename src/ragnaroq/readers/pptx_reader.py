"""PowerPoint (.pptx). One page per slide, numbered from 1. Shapes are read in the order of the
slide's shape tree, groups and `mc:AlternateContent` choices included; each text paragraph is a
line. Notes are read, and footers, comments, layouts and masters are left out. Charts, SmartArt and
other embedded objects are not read, and each is flagged. A raised number right after a word or a
number is written in superscript digits, and a lowered number beside a digit in subscript digits. Text that a run sets in a font with codes of its own is read as
the sign that it shows where that is known, by the table of the font Symbol (`symbols.py`), and else
written as U+FFFD and flagged."""

import io
import math
import zipfile

from .. import footnotes, symbols
from ..anchors import PptxAnchor, cite
from ..config import Config
from ..model import Cell, Figure, Flag, Page, Table
from . import READER_VERSIONS, ReaderRefused, ReaderUnavailable, ReadResult, _build, _zip

_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_GRAPHIC_DATA = _A + "graphicData"
_TITLES = ("title", "ctrTitle")
_FOOTERS = ("ftr", "dt", "sldNum")
_EMU_PER_PIXEL = 9525
_LABELS = {"chart": "chart", "diagram": "SmartArt graphic"}
_NOT_READ = {
    "chart": ("chart.not-read", "its numbers are not in the text"),
    "diagram": ("pptx.smartart", "its text is not read"),
}


class _Text(str):
    """A paragraph's text; `equation` says whether some of it came from an equation, and `unread` names its
    signs that are written as U+FFFD, each as its font and its code."""

    equation = False
    unread: tuple[str, ...] = ()


def _own_codes(font) -> str | None:
    """The name of the font that a run names, where its codes are its own: a well-known such font, or one that
    the run says has the character set of symbols (`charset` 2). A font of the theme is named by a mark
    (`+mn-lt`) and not by its name, and is read as an ordinary font."""
    name = (font.get("typeface") or "") if font is not None else ""
    if name.startswith("+"):
        return None
    declared = (font.get("charset") or "").strip().lstrip("0") == "2" if font is not None else False
    return name if name and (declared or symbols.own_codes(name)) else None


def _fonts(properties) -> tuple[tuple, str | None]:
    """The fonts that the properties of a run or of a field name for its text: those that may show a character
    up to FF, each as its name and whether its codes are its own, and the font with codes of its own for the
    codes of private use, F020 to F0FF, where PowerPoint keeps a symbol that is put in by its code.

    A run names a font for its Latin text (`a:latin`), one for its symbols (`a:sym`), or both. One that names
    only a font for its symbols is a run of symbols, whatever its characters are: PowerPoint keeps its own
    arrow as `à` in a run that names Wingdings so. One that names only a font for its Latin text takes its
    symbols from that. Where a run names two fonts that are not the same, which of them shows a character is
    not known, so both may.

    Only what the run says of itself is read. The font that it has from its shape, the layout, the master or
    the theme is not, so a letter that is in Symbol by one of those is read as the letter."""
    if properties is None:
        return (), None
    nodes = properties.find(_A + "sym"), properties.find(_A + "latin")
    named = [((node.get("typeface") or ""), _own_codes(node)) for node in nodes if node is not None]
    named = [(name, bool(own)) for name, own in named if name]
    if len(named) == 2 and named[0][0].lower() == named[1][0].lower():
        named = [(named[0][0], named[0][1] or named[1][1])]
    if not any(own for _, own in named):
        return (), None
    name, own = named[0]  # the font for symbols, where the run names one
    return tuple(named), name if own else None


def _signs(text: str, fonts: tuple, symbol: str | None) -> tuple[str, list[str]]:
    """What the text of a run is read as, and its signs that are read as U+FFFD, each as its font and its
    code. `fonts` and `symbol` are as `_fonts` gives them. A character is itself unless a font that may show it
    has codes of its own. Where two fonts may show it and they do not show the same, it is not read, and the
    flag names both."""
    if not fonts:
        return text, []
    signs, unread = [], []
    for char in text:
        may = ((symbol, True),) if 0xF000 <= ord(char) <= 0xF0FF else fonts
        readings = {symbols.shown(name, char) if own and name else char for name, own in may}
        sign = readings.pop() if len(readings) == 1 else symbols.UNREAD
        if sign == symbols.UNREAD != char:
            names = " or ".join("".join(c for c in name if c.isprintable())[:40] for name, _ in may)
            unread.append(f"{names} {ord(char):04X}")
        signs.append(sign)
    return "".join(signs), unread


def _set(properties) -> bool | int:
    """How the properties of a run or of a field set its text, for `footnotes.written`: raised (True) by a
    `baseline` above the line, in thousandths of a percent ("30000") or as a percentage ("30%"), lowered
    (`footnotes.LOWERED`) by one below it, and else on the line (False)."""
    baseline = (properties.get("baseline") or "") if properties is not None else ""
    try:
        height = float(baseline.rstrip("%"))
    except ValueError:  # nothing, or no number
        return False
    if 0 < height < math.inf:
        return True
    return footnotes.LOWERED if -math.inf < height < 0 else False


def _paragraph_text(paragraph) -> _Text:
    """The paragraph's text; a line break or a tab element is a space. An equation is read in
    place from the `m:t` symbols of the first `mc:Choice`, never the fallback copy. A raised or lowered number
    is written as `footnotes.written` writes it, and text in a font with codes of its own as `_signs` reads it."""
    parts, equation, unread = [], False, []
    for child in paragraph:
        if child.tag in (_A + "r", _A + "fld"):
            properties = child.find(_A + "rPr")
            how = _set(properties)
            fonts, symbol = _fonts(properties)
            for held in child.findall(_A + "t"):
                text = held.text or ""
                if fonts:
                    text, names = _signs(text, fonts, symbol)
                    unread += names
                parts.append((text, how))
        elif child.tag in (_A + "br", _A + "tab"):
            parts.append((" ", False))
        elif child.tag == _MC + "AlternateContent":
            choice = child.find(_MC + "Choice")
            symbols = (
                [t.text.strip() for t in choice.iter(_M + "t") if (t.text or "").strip()]
                if (choice is not None)
                else []
            )
            if symbols:
                parts.append((" ".join(symbols), False))
                equation = True
    text = _Text(footnotes.written(parts).strip())
    text.equation = equation
    text.unread = tuple(unread)
    return text


def _paragraphs(body) -> list[_Text]:
    """Every paragraph of a text body, empty ones included, so an index is the paragraph's number."""
    return [_paragraph_text(p) for p in body.findall(_A + "p")] if body is not None else []


def _number(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _props(element):
    """The shape's `p:cNvPr` and `p:nvPr`, in whichever `p:nv…Pr` block its kind has."""
    for child in element:
        if child.tag.startswith(_P + "nv") and child.tag.endswith("Pr"):
            return child.find(_P + "cNvPr"), child.find(_P + "nvPr")
    return None, None


def _name(element) -> str:
    props, _ = _props(element)
    return (props.get("name") or "") if props is not None else ""


def _placeholder(element) -> str | None:
    """The placeholder's type; one with no type is an ordinary body placeholder."""
    _, nv = _props(element)
    holder = nv.find(_P + "ph") if nv is not None else None
    return None if holder is None else (holder.get("type") or "obj")


class _Reader:
    def __init__(self, config: Config, document):
        self.config = config
        self.document = document
        self.images: dict[str, bytes] = {}
        self.count = 0  # lines over the whole deck
        self.limited = False
        self.footers = False

    # -- the cap ----------------------------------------------------------------------------------

    def full(self) -> bool:
        if self.count < self.config.max_cells:
            return False
        if not self.limited:
            self.limited = True
            self.page.flags.append(
                Flag(
                    rule="pptx.line-limit",
                    severity="review",
                    message=f"More than {self.config.max_cells} lines; the rest is not read.",
                )
            )
        return True

    def line(self, text, anchor, role="body", table_id=None, equation=False, level=0, unread=()):
        """A line of `text`; `unread` names its signs that are written as U+FFFD."""
        if text and not self.full():
            self.count += 1
            line = _build.add_line(self.page, text, "pptx", anchor, role=role, table_id=table_id, level=level)
            if unread:
                line.flags.append(
                    Flag(
                        rule="pptx.symbol",
                        severity="review",
                        message=(
                            f"{len(unread)} sign(s) of a font with codes of its own "
                            f"({symbols.listed(list(unread))}) are each written as {symbols.UNREAD}; compare "
                            "with the slide."
                        ),
                    )
                )
            if equation:
                line.flags.append(
                    Flag(
                        rule="pptx.equation",
                        severity="review",
                        message=(
                            "An equation is read as its plain symbols; fractions, powers and layout "
                            "are lost; compare with the slide."
                        ),
                    )
                )

    def flag(self, rule, message):
        self.page.flags.append(Flag(rule=rule, severity="review", message=message))

    # -- shapes -----------------------------------------------------------------------------------

    def shapes(self, parent):
        """Each shape under `parent` in tree order. A group is entered; of an AlternateContent
        only the first `mc:Choice` is, and the fallback copy never is."""
        for child in parent:
            tag = child.tag
            if tag == _P + "grpSp":
                self.image_fill(child)
                self.shapes(child)
            elif tag == _MC + "AlternateContent":
                choice = child.find(_MC + "Choice")
                if choice is not None:
                    self.shapes(choice)
                else:
                    self.flag(
                        "pptx.object-not-read",
                        f"Content at slide {self.number} has no usable choice; it is not read.",
                    )
            elif tag == _P + "sp":
                self.image_fill(child)
                self.text_shape(child)
            elif tag == _P + "pic":
                self.image_fill(child)
                self.picture(child)
            elif tag == _P + "cxnSp":
                self.image_fill(child)
            elif tag == _P + "graphicFrame":
                self.graphic_frame(child)
            elif tag == _P + "contentPart":
                self.flag("pptx.object-not-read", f"An object at slide {self.number} is not read.")

    def image_fill(self, element):
        """A picture used as a shape's fill is not a figure; say that it is not read."""
        properties = element.find(_P + "spPr")
        if properties is None:
            properties = element.find(_P + "grpSpPr")
        if properties is not None and properties.find(_A + "blipFill") is not None:
            self.flag("pptx.image-fill", "An image fill is not read.")

    def text_shape(self, element):
        kind = _placeholder(element)
        paragraphs = _paragraphs(element.find(_P + "txBody"))
        if kind in _FOOTERS:
            self.footers = self.footers or any(paragraphs)
            return
        name = _name(element)
        title = kind in _TITLES
        for index, text in enumerate(paragraphs):
            self.line(
                text,
                PptxAnchor(slide=self.number, shape=name, paragraph=index),
                "heading" if title else "body",
                equation=text.equation,
                level=1 if title else 0,
                unread=text.unread,
            )
        if title and self.title is None and any(paragraphs):
            self.title = " ".join(text for text in paragraphs if text)

    def picture(self, element):
        anchor = PptxAnchor(slide=self.number, shape=_name(element))
        props, _ = _props(element)
        alt = _build.alt_text(props.get("descr"), props.get("title")) if props is not None else ""
        blip = element.find(f"{_P}blipFill/{_A}blip")
        embed = blip.get(_R + "embed") if blip is not None else None
        link = blip.get(_R + "link") if blip is not None else None
        relationship = self.slide_part.rels.get(embed) if embed else None
        stored = relationship is not None and not relationship.is_external
        if self.limited:
            return
        extent = element.find(f"{_P}spPr/{_A}xfrm/{_A}ext")
        figure = Figure(
            id=f"p{self.number}-f{len(self.page.figures) + 1}",
            page=self.number,
            order=len(self.page.lines),
            anchor=anchor,
            width=_number(extent.get("cx")) // _EMU_PER_PIXEL if extent is not None else 0,
            height=_number(extent.get("cy")) // _EMU_PER_PIXEL if extent is not None else 0,
            description=alt,
            description_source="alt" if alt else "none",
        )
        if stored:
            self.images[figure.id] = relationship.target_part.blob
        else:  # as in Word: a linked picture, or an id that names no image, is a figure with no image
            linked = link is not None or relationship is not None
            why = "is linked, not stored in the file; it was not fetched"
            message = f"The picture at {cite(anchor)} {why if linked else 'has no image stored in the file'}."
            figure.flags.append(Flag(rule="image.linked-not-fetched", severity="review", message=message))
        self.page.figures.append(figure)

    def graphic_frame(self, element):
        data = element.find(f"{_A}graphic/{_GRAPHIC_DATA}")
        uri = (data.get("uri") or "") if data is not None else ""
        kind = uri.rsplit("/", 1)[-1]
        anchor = PptxAnchor(slide=self.number, shape=_name(element))
        if kind == "table" and data.find(_A + "tbl") is not None:
            self.table(data.find(_A + "tbl"), anchor)
        elif kind in _NOT_READ:
            rule, why = _NOT_READ[kind]
            self.flag(
                rule,
                f"A {_LABELS[kind]} at {cite(anchor)} is not read; {why}.",
            )
        else:
            self.flag("pptx.object-not-read", f"An embedded object at {cite(anchor)} is not read.")

    def table(self, element, anchor):
        number = len(self.page.tables) + 1
        table_id = f"p{self.number}-t{number}"
        cells, columns, rows = [], 0, 0
        for r, row in enumerate(element.findall(_A + "tr"), 1):
            rows = r
            columns = max(columns, len(row.findall(_A + "tc")))
            for c, cell in enumerate(row.findall(_A + "tc"), 1):
                if cell.get("hMerge") in ("1", "true") or cell.get("vMerge") in ("1", "true"):
                    continue  # merged away; the cell it merges into holds the text
                if self.full():
                    continue
                own = [t for t in _paragraphs(cell.find(_A + "txBody")) if t]
                text = "\n".join(own)
                if text:
                    where = anchor.model_copy(update={"cell": (r, c)})
                    equation = any(t.equation for t in own)
                    unread = [name for t in own for name in t.unread]
                    self.line(text, where, "table", table_id, equation=equation, unread=unread)
                    cells.append(Cell(row=r - 1, column=c - 1, text=text, anchor=where))
        if cells:
            self.page.tables.append(
                Table(id=table_id, page=self.number, rows=rows, columns=columns, cells=cells)
            )

    # -- slides -----------------------------------------------------------------------------------

    def slide(self, number: int, slide):
        self.number = number
        self.slide_part = slide.part
        self.title = None
        self.page = Page(number=number, kind="slide", name="")
        self.document.pages.append(self.page)
        if slide.element.get("show") in ("0", "false"):
            self.flag(
                "pptx.hidden-slide", f"Slide {number} is hidden in the slideshow; it is read all the same."
            )
        if slide.element.cSld.find(f"{_P}bg//{_A}blip") is not None:
            self.flag("pptx.image-fill", "An image fill is not read.")
        self.shapes(slide.element.cSld.spTree)
        if slide.has_notes_slide:
            frame = slide.notes_slide.notes_text_frame
            for index, text in enumerate(_paragraphs(frame._txBody) if frame is not None else []):
                anchor = PptxAnchor(slide=number, shape="Notes", paragraph=index, notes=True)
                self.line(text, anchor, equation=text.equation, unread=text.unread)
        self.page.name = self.title or ""


def _document_flags(reader: _Reader, names: list[str]) -> list[Flag]:
    found = []
    if reader.footers:
        found.append(
            Flag(
                rule="pptx.footers",
                severity="review",
                message="The file has footers, dates or slide numbers on its slides; they are not read.",
            )
        )
    if any(name.startswith("ppt/comments/") for name in names):
        found.append(
            Flag(rule="pptx.comments", severity="review", message="The file has comments; they are not read.")
        )
    return found


def _refusal(name: str, error: Exception) -> ReaderRefused:
    _build.unless_no_memory(error)  # of the moment and not of the file, though lxml calls it a syntax error
    return ReaderRefused("pptx.invalid", f"{name} could not be read as a presentation: {error}")


def read(data: bytes, name: str, config: Config) -> ReadResult:
    try:
        _zip.check(data, config)
    except ReaderRefused as refusal:
        if refusal.rule != "file.zip-invalid":
            raise
        raise ReaderRefused(
            "pptx.invalid", f"{name} could not be opened as a presentation: {refusal.message}"
        ) from None
    try:
        import pptx
    except ModuleNotFoundError as error:
        raise ReaderUnavailable(
            "The pptx reader needs python-pptx: pip install 'ragnaroq[formats]'"
        ) from error
    document = _build.start(data, name, "pptx", config, {"reader:pptx": READER_VERSIONS["pptx"]})
    document.pages = []
    reader = _Reader(config, document)
    try:
        deck = pptx.Presentation(io.BytesIO(data))
        slides = list(deck.slides)
        for slide in slides:  # python-pptx takes any XML for a slide
            _ = slide.element.cSld.spTree
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
    except Exception as error:  # python-pptx raises many kinds, and none of our own code runs here
        raise _refusal(name, error) from error
    for number, slide in enumerate(slides, 1):
        try:
            reader.slide(number, slide)
        except Exception as error:
            if _build.raised_in("pptx", error):  # it reads the notes, and some values of a shape, only here
                raise _refusal(name, error) from error
            raise
    document.source.pages = len(document.pages)
    document.flags.extend(_document_flags(reader, names))
    return ReadResult(document, reader.images)
