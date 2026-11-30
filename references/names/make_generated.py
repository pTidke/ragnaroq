"""Make references/names/tuning/generated: the generated half of the names tuning set.

Run with:  python references/names/make_generated.py

Every organisation and person in these files is invented. Each document exercises a case the
issuer and parties stage has to get right: an authority named next to the issuer, a non-party in the
between-clause, acronyms with and without their spelled-out form, bracketed definitions, an issuer
given only in the signature, a document with no issuer, a person as a party, and a person who only
signs. The output is byte-identical run to run: dates are fixed, zip entries carry a fixed date, PDFs
are built with reportlab's `invariant=1`, and nothing is random. The labels, in
`references/names/tuning.labels.jsonl`, were written by hand from the text as `ragnaroq convert`
reads it, following the rules in README.md.
"""

import datetime as dt
import html
import zipfile
from pathlib import Path

from docx import Document as Docx
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

HERE = Path(__file__).parent
FIXED = dt.datetime(2026, 11, 29, 9, 0, 0)
ZIP_DATE = (2026, 11, 29, 9, 0, 0)

# Each document is (file name, title, blocks); a block is (kind, text) with kind "h1", "h2" or "p".
# Kinds: "h1" a letterhead or title line, "h2" a heading, "p" a paragraph.
DOCUMENTS = [
    (
        "notice-water.docx",
        "Notice of Planned Water Supply Interruption",
        [
            ("h1", "HARBOUR VALLEY WATER AUTHORITY"),
            ("p", "14 Quayside Road, Harbour Valley"),
            ("h2", "Notice of Planned Water Supply Interruption"),
            (
                "p",
                "This notice is issued by Harbour Valley Water Authority under the authority of the "
                "Regional Infrastructure Board.",
            ),
            (
                "p",
                "1. The water supply to the streets east of the railway will be interrupted on the 9th "
                "December between nine in the morning and three in the afternoon, so that a worn main can be "
                "replaced.",
            ),
            (
                "p",
                "2. Households that depend on medical equipment should tell the Authority's helpline by the "
                "5th December, and a bottled supply will be delivered to them.",
            ),
            (
                "p",
                "3. Tankers will stand at the end of Mill Lane and at the library car park throughout the "
                "interruption.",
            ),
        ],
    ),
    (
        "notice-roadworks.pdf",
        "Notice of Temporary Road Closure",
        [
            ("h1", "Pennine Borough Council"),
            ("h2", "Notice of Temporary Road Closure"),
            (
                "p",
                "Pennine Borough Council (PBC) gives notice that Whitcliffe Road will be closed to all "
                "traffic from the 12th January for three weeks. The notice is issued by PBC under the "
                "authority of the Northern Transport Commission.",
            ),
            (
                "p",
                "1. The closure allows the surface to be relaid between the bridge and the market square. "
                "Pedestrians will be able to pass at all times.",
            ),
            (
                "p",
                "2. A signed diversion will run by way of Ferry Lane and Tanner Street. Buses on routes 4 "
                "and 9 will use the diversion and will not stop on Whitcliffe Road.",
            ),
            ("p", "3. Questions should be sent to the PBC highways team at the Civic Centre."),
        ],
    ),
    (
        "circular-schools.html",
        "Circular 14 of 2026: Autumn Term Dates",
        [
            ("h1", "Circular 14 of 2026"),
            ("h2", "Autumn Term Dates and Inset Days"),
            (
                "p",
                "Calder Vale Education Trust (CVET) issues this circular to the head teacher of every school "
                "in the Trust, under the authority of the Eastern Schools Commission.",
            ),
            (
                "p",
                "1. Schools must publish their term dates for the next year by the end of January. CVET "
                "will check the dates against the Trust calendar.",
            ),
            (
                "p",
                "2. Two of the five inset days must be taken in the first week of September, and the "
                "others may be chosen by the school after consulting its governors.",
            ),
            (
                "p",
                "3. A school that wishes to change a date after publication must ask the Trust office in "
                "writing at least six weeks beforehand.",
            ),
        ],
    ),
    (
        "circular-clinics.md",
        "Circular 7: Clinic Opening Hours",
        [
            ("h1", "NVRA Circular 7"),
            ("h2", "Clinic Opening Hours over the Winter Holidays"),
            ("p", "Issued by NVRA under the authority of the Lower Fenland Health Ministry."),
            (
                "p",
                "1. Every NVRA clinic will open from nine to one on the 24th and 31st December and will "
                "close on the 25th and 26th.",
            ),
            (
                "p",
                "2. Clinics must keep one nurse on call on each closed day, and the on-call list must "
                "reach the NVRA duty office by the 15th December.",
            ),
            (
                "p",
                "3. Patients who need care on a closed day should be told to ring the number printed on "
                "the clinic door.",
            ),
        ],
    ),
    (
        "letter-supplier.docx",
        "Letter about Invoice 4471",
        [
            ("h1", "Fenwick and Marsh Ltd"),
            ("p", "Unit 6, Corn Exchange Yard"),
            ("p", "3 November 2026"),
            ("p", "Orchard Lane Surgery, 2 Orchard Lane"),
            ("p", "Dear Dr Hale,"),
            (
                "p",
                "Invoice 4471 for the autumn delivery of dressings was sent on the 20th October and has "
                "not yet been paid. Fenwick and Marsh would be grateful if the surgery could pay it by the "
                "end of the month, or tell us if there is a query on it.",
            ),
            ("p", "Yours sincerely,"),
            ("p", "Anna Kowal, Accounts Manager"),
        ],
    ),
    (
        "letter-credit.pdf",
        "Letter about Your Savings Account",
        [
            ("h1", "KESTREL CREDIT UNION"),
            ("p", "Kestrel Credit Union (KCU), Station Parade"),
            ("p", "Dear member,"),
            (
                "p",
                "From the 1st January KCU will pay interest on savings accounts every month and not every "
                "quarter. The rate does not change. You do not need to do anything, and your next "
                "statement will show the new dates.",
            ),
            ("p", "If you would like to talk to us, please call the KCU member line or visit any branch."),
            ("p", "Yours faithfully,"),
            ("p", "Rhys Penrose, Member Services Manager"),
        ],
    ),
    (
        "notice-opening-hours.md",
        "Notice of Change of Opening Hours",
        [
            ("h1", "Notice of Change of Opening Hours"),
            (
                "p",
                "From the 4th January the reading room will open at ten and close at four on weekdays. "
                "On Saturdays it will stay open until one. The archive store will open by appointment "
                "only.",
            ),
            (
                "p",
                "Visitors who have booked a desk for a morning before ten will be told of the new time "
                "by email.",
            ),
            ("p", "Signed for and on behalf of Alder Brook Foundation"),
            ("p", "By: Jane Roe, Director"),
        ],
    ),
    (
        "memo-river.docx",
        "Memorandum on Boat Licences",
        [
            ("h1", "Memorandum"),
            ("h2", "Boat Licences for the Coming Season"),
            (
                "p",
                "All boat owners who keep a vessel on the upper river must renew their licence before the "
                "1st March. A licence that has not been renewed by that date lapses, and the vessel may "
                "not be moored on the river until it is renewed.",
            ),
            ("p", "The fee is unchanged. Owners who pay by direct debit need do nothing."),
            ("p", "Marlow Rivers Authority"),
            ("p", "Priya Nair, Chief Executive"),
        ],
    ),
    (
        "mou-council.docx",
        "Memorandum of Understanding on Student Placements",
        [
            ("h1", "Memorandum of Understanding"),
            (
                "p",
                "This Memorandum of Understanding is made between Oakfield District Council (the "
                '"Contractor") and Brightwater University (hereinafter "the University"), which replaces '
                "its memorandum with Ravenscar Holdings plc.",
            ),
            ("h2", "1. Purpose"),
            (
                "p",
                "The Contractor and the University will place up to twenty students a year in the "
                "Contractor's planning and housing teams.",
            ),
            ("h2", "2. Supervision"),
            (
                "p",
                "Each student will have a named supervisor in the Contractor's office and a tutor at the "
                "University.",
            ),
            ("h2", "3. Signatures"),
            ("p", "By: Helen Okafor, Chief Executive, for Oakfield District Council"),
            ("p", "By: Prof. Dara Lindqvist, Vice-Chancellor, for Brightwater University"),
        ],
    ),
    (
        "mou-port.md",
        "Memorandum of Understanding on Quay Access",
        [
            ("h1", "Memorandum of Understanding"),
            (
                "p",
                "This Memorandum of Understanding is made between Tidewater Port Authority (TPA) and "
                'Lowfield Logistics Ltd (hereinafter "the Supplier"), which replaces its agreement with '
                "Gamma plc.",
            ),
            ("h2", "1. Access"),
            (
                "p",
                "TPA will give the Supplier's vehicles access to the east quay from six in the morning "
                "until eight in the evening.",
            ),
            ("h2", "2. Review"),
            ("p", "TPA and the Supplier will meet each quarter to review the access arrangements."),
            ("p", "By: Ines Calloway, Harbour Master, for Tidewater Port Authority"),
            ("p", "By: Owen Beck, Director, for Lowfield Logistics Ltd"),
        ],
    ),
    (
        "services-agreement.docx",
        "Cleaning Services Agreement",
        [
            ("h1", "CLEANING SERVICES AGREEMENT"),
            (
                "p",
                "This Agreement is made on the 2nd November 2026 between Ardent Cleaning Services Ltd "
                '(the "Contractor") and Pemberton Housing Association (the "Client"), which replaces its '
                "agreement with Delta Facilities Ltd.",
            ),
            ("h2", "1. Services"),
            (
                "p",
                "The Contractor will clean the communal areas of the Client's blocks on Mondays, "
                "Wednesdays and Fridays.",
            ),
            ("h2", "2. Payment"),
            ("p", "The Client will pay the Contractor each month within thirty days of an invoice."),
            ("h2", "3. Signatures"),
            ("p", "By: Colm Ashdown, Director, for Ardent Cleaning Services Ltd"),
            ("p", "By: Mei Tanaka, Chief Executive, for Pemberton Housing Association"),
        ],
    ),
    (
        "supply-agreement.pdf",
        "Supply Agreement",
        [
            ("h1", "SUPPLY AGREEMENT"),
            (
                "p",
                'This Agreement is made between Northgate Foods plc (hereinafter "the Supplier") and '
                'Dunmore Catering Ltd ("Buyer"), which replaces its agreement with Gamma plc.',
            ),
            ("h2", "1. Supply"),
            (
                "p",
                "The Supplier will deliver fresh bread and dairy goods to the Buyer's kitchens each "
                "weekday before seven in the morning.",
            ),
            ("h2", "2. Price"),
            (
                "p",
                "The Buyer will pay the price in the price list agreed by both sides, and the Supplier "
                "may change it on three months' notice.",
            ),
            ("p", "By: Gareth Lund, Sales Director, for NORTHGATE FOODS PLC"),
            ("p", "By: Sofia Reyes, Managing Director, for Dunmore Catering Ltd"),
        ],
    ),
    (
        "maintenance-agreement.html",
        "Maintenance Agreement",
        [
            ("h1", "Maintenance Agreement"),
            (
                "p",
                'This Agreement is made between GNS (hereinafter "the Supplier") and Whitlow Hospital '
                'Trust (the "Contractor"), which replaces its agreement with Delta Systems Ltd.',
            ),
            ("h2", "1. Scope"),
            (
                "p",
                "GNS will look after the Trust's network switches and will answer a call about a fault "
                "within four hours.",
            ),
            ("h2", "2. Charges"),
            ("p", "The Trust will pay GNS a fixed sum each quarter."),
            ("p", "By: Daniel Frost, Director, for GNS"),
            ("p", "By: Alice Mbeki, Chief Operating Officer, for Whitlow Hospital Trust"),
        ],
    ),
    (
        "licence-brandt.md",
        "Software Licence",
        [
            ("h1", "Software Licence"),
            (
                "p",
                'This Licence is made between Quillon Software Ltd ("Licensor") and Tessa Brandt '
                '("Licensee").',
            ),
            ("h2", "1. Grant"),
            (
                "p",
                "Quillon Software Ltd grants Tessa Brandt the right to use the Quillon Notes program on "
                "two computers for personal use.",
            ),
            ("h2", "2. Term"),
            ("p", "The Licence lasts one year and renews each year unless the Licensee cancels it."),
            ("p", "By: Hugo Vance, Director, for Quillon Software Ltd"),
            ("p", "Tessa Brandt"),
        ],
    ),
    (
        "licence-oyelaran.html",
        "Game Licence",
        [
            ("h1", "Game Licence"),
            (
                "p",
                'This Licence is made between Halden Games Ltd ("Licensor") and Marcus Oyelaran '
                '("Licensee"), which replaces his licence with Pixel Barn Ltd.',
            ),
            ("h2", "1. Grant"),
            (
                "p",
                "The Licensor grants the Licensee the right to stream the game Frostline Run for "
                "non-commercial use.",
            ),
            ("h2", "2. Credit"),
            ("p", "The Licensee must say that the game belongs to the Licensor in each stream."),
            ("p", "By: Jane Roe, Director, for Halden Games Ltd"),
            ("p", "Marcus Oyelaran"),
        ],
    ),
    (
        "employment-pryce.docx",
        "Contract of Employment",
        [
            ("h1", "Contract of Employment"),
            (
                "p",
                'This Contract is made between Rowan Hill Dental Ltd (the "Employer") and Imogen Pryce '
                '(the "Employee").',
            ),
            ("h2", "1. Post"),
            (
                "p",
                "The Employee will work as a dental nurse at the Employer's surgery in Rowan Hill, for "
                "thirty-seven hours a week.",
            ),
            ("h2", "2. Notice"),
            ("p", "Either side may end this Contract by giving the other one month's notice in writing."),
            ("p", "By: Jane Roe, Director, for Rowan Hill Dental Ltd"),
            ("p", "Imogen Pryce"),
        ],
    ),
    (
        "consultancy-rao.pdf",
        "Consultancy Agreement",
        [
            ("h1", "Consultancy Agreement"),
            (
                "p",
                'This Agreement is made between Dr Nikhil Rao (the "Contractor") and Wexcombe Estates Ltd '
                '(the "Client").',
            ),
            ("h2", "1. Work"),
            (
                "p",
                "The Contractor will survey the Client's three office blocks and report on their "
                "heating systems within ten weeks.",
            ),
            ("h2", "2. Fee"),
            (
                "p",
                "The Client will pay the Contractor a day rate for each day worked, on the report of the "
                "days by the Contractor.",
            ),
            ("p", "By: Samuel Doe, Managing Director, for Wexcombe Estates Ltd"),
            ("p", "Dr Nikhil Rao"),
        ],
    ),
    (
        "guidance-filing.md",
        "How to Keep Your Records",
        [
            ("h1", "How to Keep Your Records"),
            (
                "p",
                "Keep every receipt for a purchase that you want to claim back, and write the date and "
                "the reason on the back of it.",
            ),
            (
                "p",
                "File the receipts by month. At the end of the year, add up each month and check the "
                "total against your bank statements.",
            ),
            ("p", "Keep the records for six years. After that you may destroy them."),
        ],
    ),
    (
        "leaflet-recycling.pdf",
        "Recycling at Home",
        [
            ("h1", "Recycling at Home"),
            (
                "p",
                "Rinse bottles, cans and tubs before they go in the blue bin. Flatten boxes so that more "
                "will fit.",
            ),
            (
                "p",
                "Food waste goes in the green caddy. Garden waste goes in the brown bin, and it will be "
                "collected every second week from March to November.",
            ),
            (
                "p",
                "Batteries and small electrical items should never go in the bins; take them to the "
                "recycling centre.",
            ),
        ],
    ),
    (
        "template-letter.docx",
        "Template for a Letter of Complaint",
        [
            ("h1", "Template for a Letter of Complaint"),
            ("p", "Write your own address at the top right of the page, then the date."),
            ("p", "Say in the first paragraph what you bought, when you bought it and what is wrong."),
            ("p", "Say in the second paragraph what you would like done, and by when."),
            ("p", "Finish with your name and sign above it."),
        ],
    ),
]


def rezip(path: Path) -> None:
    """Rewrite a zip with a fixed date on every entry."""
    with zipfile.ZipFile(path) as source:
        parts = [(info.filename, source.read(info.filename)) for info in source.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as target:
        for name, data in parts:
            info = zipfile.ZipInfo(name, ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            target.writestr(info, data)


def make_docx(path: Path, title: str, blocks: list) -> None:
    doc = Docx()
    doc.core_properties.created = FIXED
    doc.core_properties.modified = FIXED
    doc.core_properties.title = title
    for kind, text in blocks:
        if kind == "h1":
            doc.add_heading(text, level=1)
        elif kind == "h2":
            doc.add_heading(text, level=2)
        else:
            doc.add_paragraph(text)
    doc.save(path)
    rezip(path)


def make_pdf(path: Path, title: str, blocks: list) -> None:
    styles = getSampleStyleSheet()
    document = SimpleDocTemplate(str(path), pagesize=A4, invariant=1, title=title, author="Generated")
    story = []
    for kind, text in blocks:
        style = {"h1": "Title", "h2": "Heading2"}.get(kind, "BodyText")
        story.append(Paragraph(html.escape(text, quote=False), styles[style]))
        story.append(Spacer(1, 6))
    document.build(story)


def make_markdown(path: Path, title: str, blocks: list) -> None:
    lines = []
    for kind, text in blocks:
        lines.append({"h1": "# ", "h2": "## "}.get(kind, "") + text)
    path.write_text("\n\n".join(lines) + "\n", encoding="utf8")


def make_html(path: Path, title: str, blocks: list) -> None:
    body = []
    for kind, text in blocks:
        tag = {"h1": "h1", "h2": "h2"}.get(kind, "p")
        body.append(f"<{tag}>{html.escape(text, quote=False)}</{tag}>")
    page = (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        f"<title>{html.escape(title, quote=False)}</title>\n</head>\n<body>\n"
        + "\n".join(body)
        + "\n</body>\n</html>\n"
    )
    path.write_text(page, encoding="utf8")


MAKERS = {".docx": make_docx, ".pdf": make_pdf, ".md": make_markdown, ".html": make_html}


def make_generated(out: Path) -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for name, title, blocks in DOCUMENTS:
        MAKERS[Path(name).suffix](out / name, title, blocks)


def main() -> None:
    make_generated(HERE / "tuning" / "generated")


if __name__ == "__main__":
    main()
