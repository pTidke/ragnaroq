"""Word (.docx). One body page. Every body paragraph takes the next number, empty ones and
paragraphs holding only a picture included, so a number never moves when text is added elsewhere.
Tracked changes are read as accepted, comments, headers and footers are left out, and each is flagged.
A raised number right after a word or a number is written in superscript digits, as on the page of a PDF, and a
lowered number beside a digit in subscript digits.
A symbol (`w:sym`), and text that is set in a font with codes of its own, is read as the sign that it shows where
that is known: in an ordinary font by Unicode, and in the font Symbol by its table (`symbols.py`). Any other is
written as U+FFFD and flagged."""

import io
import re
import unicodedata

from .. import footnotes, symbols
from ..anchors import DocxAnchor, cite
from ..config import Config
from ..model import Cell, Figure, Flag, Table
from . import READER_VERSIONS, ReaderRefused, ReaderUnavailable, ReadResult, _build, _zip

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
_V = "{urn:schemas-microsoft-com:vml}"
_O = "{urn:schemas-microsoft-com:office:office}"
# What a run holds besides its text, and how each is read: a tab and a break part the words as a blank does, and
# a hyphen that never breaks is a hyphen. It is written as the plain one, which every finder of dates, periods
# and codes knows. An optional hyphen (`w:softHyphen`) shows only where a line breaks at it, and is left out.
_READ_AS = {
    _W + "tab": " ",
    _W + "ptab": " ",
    _W + "br": " ",
    _W + "cr": " ",
    _W + "noBreakHyphen": "-",
}
_RUN_PARTS = (_W + "t", _W + "sym", *_READ_AS)
_UNREAD = symbols.UNREAD  # where a sign stands that is not read
# A run has a font for its plain letters, to U+007F, and one for its other characters that are not of an East
# Asian or a right-to-left script. These are the two that hold the codes of a font such as Symbol.
_SLOTS = ("ascii", "hAnsi")
_SET = {"superscript": True, "subscript": footnotes.LOWERED}  # `w:vertAlign`, for `footnotes.written`
_BY_NAME = tuple(_W + slot for slot in _SLOTS)
_BY_THEME = tuple(f"{_W}{slot}Theme" for slot in _SLOTS)
_NO_FONTS = (None, None)
# Text under these is not the paragraph's own: deleted or moved away, a text box, or a fallback copy.
_NOT_OWN = (_W + "del", _W + "moveFrom", _W + "txbxContent", _MC + "Fallback")
_CHANGES = (_W + "ins", _W + "del", _W + "moveFrom", _W + "moveTo")
_EMU_PER_PIXEL = 9525
# Pictures: DrawingML, VML, and an embedded object (whose own picture is its preview).
_PICTURES = (_W + "drawing", _W + "pict", _W + "object")
# Pictures under these are read elsewhere: with a text box's paragraphs, never as a fallback copy.
_ELSEWHERE = (_W + "txbxContent", _MC + "Fallback")
# Drawings whose content is in another part, by the last word of `a:graphicData/@uri`.
_NOT_READ = {
    "chart": ("chart.not-read", "chart", "its numbers are not in the text"),
    "chartex": ("chart.not-read", "chart", "its numbers are not in the text"),
    "diagram": ("docx.smartart", "SmartArt graphic", "its text is not in the text"),
}
_LENGTH = re.compile(r"(width|height)\s*:\s*([\d.]+)\s*(pt|px|in|cm|mm)?", re.I)
_PIXELS = {"pt": 96 / 72, "px": 1, "in": 96, "cm": 96 / 2.54, "mm": 96 / 25.4}


def _vml_size(style: str) -> tuple[int, int]:
    """A VML shape's width and height in pixels, from its style; 0 when not given."""
    size = {"width": 0, "height": 0}
    for name, number, unit in _LENGTH.findall(style or ""):
        try:
            size[name.lower()] = int(float(number) * _PIXELS[(unit or "px").lower()])
        except ValueError:
            pass
    return size["width"], size["height"]


def _inside(node, root, tags) -> bool:
    """Whether `node` sits under one of `tags` between it and `root`."""
    for ancestor in node.iterancestors():
        if ancestor is root:
            return False
        if ancestor.tag in tags:
            return True
    return False


def _owner(blip, drawing):
    """The picture or shape a blip fills, as its nearest ancestor with its own `cNvPr`
    (`pic:nvPicPr/pic:cNvPr`, `wps:cNvPr`), and that alt text's candidates (@descr, @title)."""
    for ancestor in blip.iterancestors():
        if ancestor is drawing:
            break
        props = ancestor.find("{*}cNvPr")
        if props is None:
            props = ancestor.find("{*}*/{*}cNvPr")
        if props is not None:
            return ancestor, (props.get("descr"), props.get("title"))
    return None, ()


def _math(paragraph):
    """The paragraph's own equation symbols, `m:t` in document order."""
    return [
        node
        for node in paragraph.iter(_M + "t")
        if node.getparent().tag == _M + "r"
        and (node.text or "").strip()
        and not _inside(node, paragraph, _NOT_OWN)
    ]


def _says_set(properties) -> bool | int | None:
    """What the properties of a run or of a style say of where the text stands: raised (True, a superscript),
    lowered (`footnotes.LOWERED`, a subscript), on the line (False), or nothing (None)."""
    setting = properties.find(_W + "vertAlign") if properties is not None else None
    return None if setting is None else _SET.get(setting.get(_W + "val"), False)


def _set_styles(document) -> dict[str | None, bool | int]:
    """The styles that raise or lower their text, by themselves or by the style that they are based on, each
    with which it does. Each style is looked at once, and a chain that comes back to itself says nothing. A
    style without an id is one that nothing can name."""
    styles = _by_id(document.styles.element)
    known: dict[str | None, bool | int] = {}
    for name in styles:
        chain, style = [], name
        while style in styles and style not in known:
            known[style] = False  # until it is found out
            chain.append(style)
            says = _says_set(styles[style].find(_W + "rPr"))
            if says is not None:
                known[style] = says
                break
            based = styles[style].find(_W + "basedOn")
            style = based.get(_W + "val") if based is not None else None
        for link in chain:
            known[link] = known.get(style, False)
    return {name: how for name, how in known.items() if how}


def _by_id(root) -> dict[str, object]:
    """The styles of the file by their ids. One without an id is left out: no text and no style can name it,
    and it is not the base of a style that names none."""
    found = ((style.get(_W + "styleId"), style) for style in root.findall(_W + "style"))
    return {name: style for name, style in found if name is not None}


def _on(properties, name: str) -> bool:
    """Whether the properties of a run switch `name` on: it is there, and does not say that it is off."""
    node = properties.find(_W + name)
    return node is not None and node.get(_W + "val") not in ("0", "false", "off")


def _set(properties, styles: dict) -> bool | int:
    """How the file sets a run, for `footnotes.written`: raised, lowered or on the line. Its own properties say
    it, else its character style, one of `styles`."""
    says = _says_set(properties)
    if says is None and properties is not None:
        style = properties.find(_W + "rStyle")
        says = styles.get(style.get(_W + "val"), False) if style is not None else False
    return says or False


def _declared(document) -> frozenset[str]:
    """The fonts that the file's table of fonts says have the character set of symbols (`w:charset` 02), by
    their names in small letters: their codes are their own, as those of the well-known such fonts are. A table
    that cannot be read names none."""
    from lxml import etree

    names = set()
    for rel in document.part.rels.values():
        if rel.reltype.endswith("/fontTable") and not rel.is_external:
            try:
                fonts = etree.fromstring(rel.target_part.blob).iter(_W + "font")
            except etree.XMLSyntaxError as error:
                _build.unless_no_memory(error)
                continue
            for font in fonts:
                charset = font.find(_W + "charset")
                if charset is not None and (charset.get(_W + "val") or "").strip().lstrip("0") == "2":
                    names.add((font.get(_W + "name") or "").lower())
    return frozenset(names)


def _theme(document) -> dict[str, str]:
    """The fonts of the file's theme, each under the names that a run or a style calls it by: the major font
    and the minor one, for Latin text (`minorAscii`, `minorHAnsi`), East Asian text and other scripts. A theme
    that cannot be read names none."""
    from lxml import etree

    fonts = {}
    for rel in document.part.rels.values():
        if rel.reltype.endswith("/theme") and not rel.is_external:
            try:
                scheme = etree.fromstring(rel.target_part.blob).find(f"{_A}themeElements/{_A}fontScheme")
            except etree.XMLSyntaxError as error:
                _build.unless_no_memory(error)
                continue
            for size in ("major", "minor") if scheme is not None else ():
                for script, names in (
                    ("latin", ("Ascii", "HAnsi")),
                    ("ea", ("EastAsia",)),
                    ("cs", ("Bidi",)),
                ):
                    font = scheme.find(f"{_A}{size}Font/{_A}{script}")
                    if font is not None:
                        fonts.update((size + name, font.get("typeface") or "") for name in names)
    return fonts


def _first(nearer, further):
    """For each of `_SLOTS` the font that the nearer setting names, else the one that the further names."""
    return tuple(further[slot] if font is None else font for slot, font in enumerate(nearer))


class _Fonts:
    """Which font the file sets a run in, to tell a font whose codes are its own. A run names its fonts itself,
    or its style does, or the style of its paragraph, or the defaults of the file, and the nearest that names
    one goes first. A style also says what the style that it is based on says. Each names a font by its name
    or as a font of the theme.

    A run can send characters to a third font: all of them when it runs from right to left or is of a complex
    script (`w:rtl`, `w:cs`), and those beyond ASCII by a hint (`w:hint`). Which font shows a sign is not known
    then, so a sign that the font found here would read otherwise is marked as unread.

    Not read: the fonts of a table's style, and a `w:rtl` or `w:cs` that a style switches on."""

    def __init__(self, document):
        self.declared = _declared(document)
        self.theme = _theme(document)
        self.known: dict[str | None, bool] = {None: False}  # whether the codes of a font are its own
        root = document.styles.element
        styles = _by_id(root)
        # Each style is looked at once, and a chain that comes back to itself says what it said until then.
        self.styles: dict[str | None, tuple] = {}
        for name in styles:
            chain, style = [], name
            while style in styles and style not in self.styles:
                self.styles[style] = _NO_FONTS  # until it is found out
                chain.append(style)
                based = styles[style].find(_W + "basedOn")
                style = based.get(_W + "val") if based is not None else None
            fonts = self.styles.get(style, _NO_FONTS)
            for link in reversed(chain):
                fonts = self.styles[link] = _first(self.named(styles[link].find(_W + "rPr")), fonts)
        defaults = self.named(root.find(f"{_W}docDefaults/{_W}rPrDefault/{_W}rPr"))
        # A paragraph that names no style, or one that the file has not, has the default style of paragraphs.
        default = next(
            (
                name
                for name, style in styles.items()
                if style.get(_W + "type") == "paragraph" and style.get(_W + "default") in ("1", "true", "on")
            ),
            None,
        )
        self.paragraphs = {
            name: _first(fonts, defaults)
            for name, fonts in self.styles.items()
            if styles[name].get(_W + "type") in (None, "paragraph")
        }
        self.plain = self.paragraphs.get(default, defaults)
        # In most files no style, default or theme names such a font. There only a run can, by a name of its own.
        named = [*self.theme.values(), *defaults, *(font for fonts in self.styles.values() for font in fonts)]
        self.only_runs = not any(map(self.own_codes, named))

    def own_codes(self, font: str | None) -> bool:
        """Whether the codes of the font are its own: a well-known such font, or one that the file says is."""
        try:
            return self.known[font]
        except KeyError:
            self.known[font] = symbols.own_codes(font, self.declared)
            return self.known[font]

    def named(self, properties) -> tuple:
        """The fonts that the properties of a run or of a style name, one for each of `_SLOTS`, and None where
        they name none. A font of the theme goes before a name, and one that the theme has not is no font
        that is known (an empty name)."""
        fonts = properties.find(_W + "rFonts") if properties is not None else None
        if fonts is None:
            return _NO_FONTS
        get = fonts.get
        plain, other = get(_BY_THEME[0]), get(_BY_THEME[1])
        return (
            get(_BY_NAME[0]) if plain is None else self.theme.get(plain, ""),
            get(_BY_NAME[1]) if other is None else self.theme.get(other, ""),
        )

    def of(self, properties, paragraph) -> tuple:
        """The fonts of a run with these properties, one for each of `_SLOTS`: None or an empty name where none
        is known."""
        fonts = self.named(properties)
        if self.only_runs:
            return fonts
        if None in fonts and properties is not None:
            style = properties.find(_W + "rStyle")
            if style is not None:
                fonts = _first(fonts, self.styles.get(style.get(_W + "val"), _NO_FONTS))
        if None in fonts:
            style = paragraph.find(f"{_W}pPr/{_W}pStyle")
            name = style.get(_W + "val") if style is not None else None
            fonts = _first(fonts, self.paragraphs.get(name, self.plain))
        return fonts

    def shown(self, text: str, properties, paragraph) -> tuple[str, list[str]]:
        """What the text of a run with these properties is read as, and the signs in it that are read as
        U+FFFD, each as its font and its code. A character is itself unless the font that the run sets it in
        has codes of its own."""
        if properties is None and self.only_runs:
            return text, []
        plain, other = self.of(properties, paragraph)
        plain, other = plain if self.own_codes(plain) else None, other if self.own_codes(other) else None
        if not (plain or other):
            return text, []
        every = properties is not None and (_on(properties, "rtl") or _on(properties, "cs"))
        named = properties.find(_W + "rFonts") if properties is not None else None
        beyond = named is not None and named.get(_W + "hint") not in (None, "default")
        signs, unread = [], []
        for char in text:
            font = plain if ord(char) < 0x80 else other
            sign = symbols.shown(font, char) if font else char
            if sign != char and (every or (beyond and ord(char) >= 0x80)):
                sign = _UNREAD  # sent to a third font, which may show the character as it is
            if sign == _UNREAD != char:
                unread.append(f"{_printable(font, 40)} {ord(char):04X}")
            signs.append(sign)
        return "".join(signs), unread


def _printable(value: str | None, limit: int) -> str:
    return "".join(char for char in value or "" if char.isprintable())[:limit]


def _symbol(node, declared: frozenset[str] = frozenset()) -> str:
    """What a `w:sym` is read as. In a font whose codes are its own (a well-known one, or one of `declared`)
    it is the sign that the font's table gives, and U+FFFD where no table here does: only Symbol has one. In
    any other font it is the character of its code where that code is Unicode's, and U+FFFD where Unicode has
    no character and never will: a control, half of a pair, private use (where Word keeps the codes of a font
    with codes of its own) and the codes that Unicode sets aside."""
    font = node.get(_W + "font") or ""
    try:
        code = int(node.get(_W + "char") or "", 16)
        char = chr(code)
    except (ValueError, OverflowError):  # no number, or one beyond Unicode
        return _UNREAD
    if symbols.own_codes(font, declared):
        return symbols.coded(font, code)
    set_aside = code & 0xFFFE == 0xFFFE or 0xFDD0 <= code <= 0xFDEF
    if set_aside or unicodedata.category(char) in ("Cc", "Cs", "Co"):
        return _UNREAD
    return char


def _parts(paragraph, styles: dict, fonts: _Fonts):
    """The paragraph's own text in parts, in the order of the file: what each is read as, whether the file
    raises or lowers it, and its signs that are read as U+FFFD, each as its font and its code. `w:delText` is
    not `w:t`, and moved-away text and text boxes are not read here. `styles` are the styles that raise or
    lower their text."""
    for node in paragraph.iter(*_RUN_PARTS, _M + "t"):
        run = node.getparent()
        if node.tag == _M + "t":
            if run.tag == _M + "r" and not _inside(node, paragraph, _NOT_OWN):
                yield (node.text or "").strip() + " ", False, ()
        elif run.tag == _W + "r" and not _inside(node, paragraph, _NOT_OWN):
            properties = run.find(_W + "rPr")
            if node.tag == _W + "t":
                text, unread = fonts.shown(node.text or "", properties, paragraph)
            elif node.tag == _W + "sym":
                text, unread = _symbol(node, fonts.declared), ()
                if text == _UNREAD:
                    name = f"{_printable(node.get(_W + 'font'), 40)} {_printable(node.get(_W + 'char'), 8)}"
                    unread = (name.strip(),)
            else:
                text, unread = _READ_AS[node.tag], ()
            yield text, _set(properties, styles), unread


def _unread(paragraphs, fonts: _Fonts) -> list[str]:
    """The signs of the paragraphs' own text that are read as U+FFFD, each as its font and its code."""
    return [
        name for paragraph in paragraphs for _, _, names in _parts(paragraph, {}, fonts) for name in names
    ]


def _text(paragraph, styles: dict, fonts: _Fonts) -> str:
    """The paragraph's own text, as if each tracked change were accepted. An equation's symbols are read in
    place, each followed by a space. A raised or lowered number is written as `footnotes.written` writes it."""
    return footnotes.written([(text, how) for text, how, _ in _parts(paragraph, styles, fonts)]).strip()


def _boxes(paragraph):
    """The paragraph's text boxes, outermost only; a fallback copy is never one."""
    for box in paragraph.iter(_W + "txbxContent"):
        if not _inside(box, paragraph, (_W + "txbxContent", _MC + "Fallback")):
            yield box


def _unwrap(parent):
    """Children in order, with content controls and custom XML replaced by what they hold."""
    for child in parent:
        if child.tag == _W + "sdt":
            content = child.find(_W + "sdtContent")
            if content is not None:
                yield from _unwrap(content)
        elif child.tag == _W + "customXml":
            yield from _unwrap(child)
        else:
            yield child


def _children(parent, tag):
    return (child for child in _unwrap(parent) if child.tag == _W + tag)


def _blocks(parent):
    return (child for child in _unwrap(parent) if child.tag in (_W + "p", _W + "tbl"))


def _style_names(document) -> dict[str, str]:
    names = {}
    for style in document.styles.element.findall(_W + "style"):
        name = style.find(_W + "name")
        if name is not None:
            names[style.get(_W + "styleId")] = name.get(_W + "val") or ""
    return names


def _heading_level(style: str) -> int:
    """1 for a title or a heading style with no number; else its number, from 1 to 6."""
    found = re.search(r"\d+", style)
    return min(max(int(found.group()), 1), 6) if found and style.lower() != "title" else 1


def _is_heading(style: str) -> bool:
    lowered = style.lower()
    return lowered == "title" or lowered.startswith("heading")


class _Reader:
    def __init__(self, document, config: Config, page):
        self.document = document
        self.config = config
        self.page = page
        self.names = _style_names(document)
        self.set = _set_styles(document)
        self.fonts = _Fonts(document)
        self.images: dict[str, bytes] = {}
        self.limited = False
        self.part = document.part  # whose relationships name the pictures being read
        self.roots = [document.element.body]  # where tracked changes can be

    def style_of(self, paragraph) -> str:
        style = paragraph.find(f"{_W}pPr/{_W}pStyle")
        return self.names.get(style.get(_W + "val"), "") if style is not None else ""

    def full(self) -> bool:
        if len(self.page.lines) < self.config.max_cells:
            return False
        if not self.limited:
            self.limited = True
            self.page.flags.append(
                Flag(
                    rule="docx.line-limit",
                    severity="review",
                    message=f"More than {self.config.max_cells} lines; the rest is not read.",
                )
            )
        return True

    def flag(self, rule: str, message: str) -> None:
        self.page.flags.append(Flag(rule=rule, severity="review", message=message))

    def pictures(self, paragraph, anchor, caption: str | None):
        """One figure per picture in the paragraph, in order: DrawingML, VML, and the preview of
        an embedded object, which is also flagged. Charts are flagged and not read."""
        for node in paragraph.iter(*_PICTURES):
            if _inside(node, paragraph, (*_ELSEWHERE, _W + "object")):
                continue  # a text box's pictures come with its paragraphs, an object's with it
            if node.tag == _W + "object":
                self.flag(
                    "docx.object-not-read",
                    f"An embedded object at {cite(anchor)} is not read; only its preview picture is kept.",
                )
                for inner in node.iter(_W + "drawing", _V + "imagedata"):
                    if _inside(inner, node, _ELSEWHERE):
                        continue
                    if inner.tag == _W + "drawing":
                        self.drawing(inner, anchor, caption)
                    else:
                        self.vml(inner, anchor, caption)
            elif node.tag == _W + "drawing":
                self.drawing(node, anchor, caption)
            else:
                for data in node.iter(_V + "imagedata"):
                    if not _inside(data, node, _ELSEWHERE):
                        self.vml(data, anchor, caption)

    def drawing(self, drawing, anchor, caption):
        """Every picture in a drawing is a figure: one picture, or each picture of a group or a
        canvas. Charts and SmartArt are flagged and not read, wherever they sit. A shape's text,
        if any, is read from its text box."""
        for data in drawing.iter(_A + "graphicData"):
            if _inside(data, drawing, _ELSEWHERE):
                continue  # read with the text box's paragraphs
            kind = (
                "chart" if data.find(_C + "chart") is not None else (data.get("uri") or "").rsplit("/", 1)[-1]
            )
            if kind in _NOT_READ:
                rule, label, lost = _NOT_READ[kind]
                self.flag(rule, f"A {label} at {cite(anchor)} is not read; {lost}.")
        blips = [blip for blip in drawing.iter(_A + "blip") if not _inside(blip, drawing, _ELSEWHERE)]
        props = drawing.find(f"*/{_WP}docPr")
        whole = (props.get("descr"), props.get("title")) if props is not None else ()
        for blip in blips:
            owner, names = _owner(blip, drawing)
            if len(blips) == 1:  # the drawing's alt text and size are the picture's own
                alt, size = _build.alt_text(*whole, *names), drawing.find(f"*/{_WP}extent")
            else:  # a picture in a group: its own, else the group's alt text, as a caption is
                alt = _build.alt_text(*names, *whole)
                size = owner.find(f"*/{_A}xfrm/{_A}ext") if owner is not None else None
            width = int(size.get("cx", 0)) // _EMU_PER_PIXEL if size is not None else 0
            height = int(size.get("cy", 0)) // _EMU_PER_PIXEL if size is not None else 0
            self.figure(anchor, caption, alt, blip.get(_R + "embed"), blip.get(_R + "link"), (width, height))

    def vml(self, data, anchor, caption):
        """A VML picture: `v:imagedata` names the image; the shape around it has the alt text."""
        shape = data.getparent()
        alt = _build.alt_text(shape.get("alt"), shape.get(_O + "title"), data.get(_O + "title"))
        embed = data.get(_R + "id") or data.get(_O + "relid")
        self.figure(anchor, caption, alt, embed, None, _vml_size(shape.get("style")))

    def figure(self, anchor, caption, alt, embed, link, size):
        """A figure, with its image when the file holds it; a linked picture, or one whose id names
        no image in the file, is a figure with no image, flagged."""
        relationship = self.part.rels.get(embed) if embed else None
        stored = relationship is not None and not relationship.is_external
        figure = Figure(
            id=f"p1-f{len(self.page.figures) + 1}",
            page=1,
            order=len(self.page.lines),
            anchor=anchor,
            width=size[0],
            height=size[1],
            description=caption or alt,
            description_source="caption" if caption else ("alt" if alt else "none"),
        )
        if stored:
            self.images[figure.id] = relationship.target_part.blob
        else:
            linked = link is not None or relationship is not None
            why = "is linked, not stored in the file; it was not fetched"
            message = f"The picture at {cite(anchor)} {why if linked else 'has no image stored in the file'}."
            figure.flags.append(Flag(rule="image.linked-not-fetched", severity="review", message=message))
        self.page.figures.append(figure)

    def text(self, paragraph) -> str:
        return _text(paragraph, self.set, self.fonts)

    def line(self, text, anchor, role="body", table_id=None, equation=False, level=0, held=()):
        """A line of `text`; `held` are the paragraphs that it is the text of."""
        if text and not self.full():
            line = _build.add_line(self.page, text, "docx", anchor, role=role, table_id=table_id, level=level)
            unread = _unread(held, self.fonts) if _UNREAD in text else []
            if unread:
                line.flags.append(
                    Flag(
                        rule="docx.symbol",
                        severity="review",
                        message=(
                            f"{len(unread)} symbol(s) of a font with codes of its own, or with a code that is "
                            f"no character ({symbols.listed(unread)}), are each written as {_UNREAD}; compare "
                            "with the file."
                        ),
                    )
                )
            if equation:
                line.flags.append(
                    Flag(
                        rule="docx.equation",
                        severity="review",
                        message=(
                            "An equation is read as its plain symbols; fractions, powers and layout "
                            "are lost; compare with the page."
                        ),
                    )
                )

    def paragraph(self, element, anchor, role="body", table_id=None, caption=None, own_line=True, level=0):
        """The paragraph's pictures and text, then each text box's paragraphs as lines of their own."""
        self.pictures(element, anchor, caption)
        if own_line:
            text = self.text(element)
            self.line(
                text, anchor, role, table_id, equation=bool(_math(element)), level=level, held=[element]
            )
        for box in _boxes(element):
            self.blocks(_blocks(box), anchor, "table" if table_id else "body", table_id)

    def blocks(self, items, anchor, role="body", table_id=None):
        """Paragraphs and nested tables, all as lines of one anchor."""
        for item in items:
            if item.tag == _W + "tbl":
                for row in _children(item, "tr"):
                    for cell in _children(row, "tc"):
                        self.blocks(_blocks(cell), anchor, role, table_id)
            else:
                self.paragraph(item, anchor, role, table_id)

    def table(self, element, number: int):
        table_id = f"p1-t{number}"
        cells, columns, rows = [], 0, 0
        for r, row in enumerate(_children(element, "tr"), 1):
            rows = r
            column = 0
            for cell in _children(row, "tc"):
                span = cell.find(f"{_W}tcPr/{_W}gridSpan")
                start = column + 1
                column += min(max(int(span.get(_W + "val", 1)), 1), 1000) if span is not None else 1
                columns = max(columns, column)
                if self.full():
                    continue
                items = list(_blocks(cell))
                own = [item for item in items if item.tag == _W + "p"]
                text = "\n".join(t for t in map(self.text, own) if t)
                anchor = DocxAnchor(table=number, cell=(r, start))
                first = len(self.page.lines)
                if text:
                    equation = any(_math(para) for para in own)
                    self.line(text, anchor, "table", table_id, equation=equation, held=own)
                for item in items:
                    if item.tag == _W + "tbl":
                        self.blocks([item], anchor, "table", table_id)
                    else:
                        self.paragraph(item, anchor, "table", table_id, own_line=False)
                # The cell holds every line anchored to it, in order: its own paragraphs, then its
                # nested tables and text boxes. A cell with only a nested table has a cell too.
                held = [line.text for line in self.page.lines[first:]]
                if held:
                    cells.append(Cell(row=r - 1, column=start - 1, text="\n".join(held), anchor=anchor))
        if cells:
            self.page.tables.append(Table(id=table_id, page=1, rows=rows, columns=columns, cells=cells))

    def body(self):
        paragraph_number = table_number = 0
        items = list(_blocks(self.document.element.body))
        for index, item in enumerate(items):
            if item.tag == _W + "tbl":
                table_number += 1
                self.table(item, table_number)
                continue
            paragraph_number += 1
            caption = None
            following = items[index + 1] if index + 1 < len(items) else None
            if following is not None and following.tag == _W + "p":
                if self.style_of(following).lower().startswith("caption"):
                    caption = self.text(following) or None
            style = self.style_of(item)
            role = "heading" if _is_heading(style) else "body"
            level = _heading_level(style) if role == "heading" else 0
            self.paragraph(item, DocxAnchor(paragraph=paragraph_number), role, caption=caption, level=level)

    def notes(self, kind: str):
        """Footnotes or endnotes, numbered from 1 by where the body refers to them."""
        part = next(
            (
                rel.target_part
                for rel in self.document.part.rels.values()
                if rel.reltype.endswith(f"/{kind}s")
            ),
            None,
        )
        if part is None:
            return
        from lxml import etree

        root = etree.fromstring(part.blob)
        self.roots.append(root)
        self.part = part  # a note's pictures are named by the notes part
        notes = {
            note.get(_W + "id"): note
            for note in root.findall(_W + kind)
            if note.get(_W + "type") in (None, "normal")
        }
        # A note nothing refers to follows the rest.
        order, seen = [], set()
        for reference in self.document.element.body.iter(_W + kind + "Reference"):
            note_id = reference.get(_W + "id")
            if note_id in notes and note_id not in seen:
                seen.add(note_id)
                order.append(note_id)
        order += [note_id for note_id in notes if note_id not in seen]
        for number, note_id in enumerate(order, 1):
            anchor = DocxAnchor(note=f"{kind} {number}")
            items = list(_blocks(notes[note_id]))
            own = [item for item in items if item.tag == _W + "p"]
            text = " ".join(t for t in map(self.text, own) if t)
            self.line(text, anchor, equation=any(_math(para) for para in own), held=own)
            for item in items:
                if item.tag == _W + "tbl":
                    self.blocks([item], anchor)
                else:
                    self.paragraph(item, anchor, own_line=False)

    def has_header_or_footer_text(self) -> bool:
        from lxml import etree

        for rel in self.document.part.rels.values():
            if rel.reltype.endswith(("/header", "/footer")):
                root = etree.fromstring(rel.target_part.blob)
                if any((t.text or "").strip() for t in root.iter(_W + "t")):
                    return True
        return False


def _flags(reader: _Reader) -> list[Flag]:
    document = reader.document
    found = []
    if any(next(root.iter(*_CHANGES), None) is not None for root in reader.roots):
        found.append(
            Flag(
                rule="docx.tracked-changes",
                severity="review",
                message="The file has tracked changes; they are read as accepted.",
            )
        )
    has_part = any(rel.reltype.endswith("/comments") for rel in document.part.rels.values())
    if has_part or document.element.body.find(f".//{_W}commentReference") is not None:
        found.append(
            Flag(rule="docx.comments", severity="review", message="The file has comments; they are not read.")
        )
    if reader.has_header_or_footer_text():
        found.append(
            Flag(
                rule="docx.headers-footers",
                severity="review",
                message="The file has headers or footers; they are not read.",
            )
        )
    return found


def read(data: bytes, name: str, config: Config) -> ReadResult:
    try:
        _zip.check(data, config)
    except ReaderRefused as refusal:
        if refusal.rule != "file.zip-invalid":
            raise
        raise ReaderRefused(
            "docx.invalid", f"{name} could not be opened as a document: {refusal.message}"
        ) from None
    try:
        import docx
    except ModuleNotFoundError as error:
        raise ReaderUnavailable(
            "The docx reader needs python-docx: pip install 'ragnaroq[formats]'"
        ) from error
    document = _build.start(data, name, "docx", config, {"reader:docx": READER_VERSIONS["docx"]})
    try:
        source = docx.Document(io.BytesIO(data))
        reader = _Reader(source, config, document.pages[0])
        reader.body()
        reader.notes("footnote")
        reader.notes("endnote")
        document.flags.extend(_flags(reader))
    except MemoryError:  # of the moment and not of the file: the run says so, and a higher limit reads it
        raise
    except Exception as error:  # python-docx and lxml raise many kinds for a broken file
        _build.unless_no_memory(error)  # which lxml can call a syntax error
        raise ReaderRefused("docx.invalid", f"{name} could not be read as a document: {error}") from error
    return ReadResult(document, reader.images)
