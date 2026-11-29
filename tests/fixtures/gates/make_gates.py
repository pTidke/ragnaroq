"""Make tests/fixtures/gates: the fourth corpus set of the release gates (R31).

Run with:  python tests/fixtures/gates/make_gates.py

Small hand-made documents read by the real readers. Their provisos ("Provided that ...") and explanations
("Explanation.— ...") are paragraphs of their own after numbered paragraphs, some long enough to be split
at the default chunk size and more of them at max_chars 300; the FAQ has answers long enough to be split.
The output is byte-identical run to run: a fixed date, zip entries with a fixed date, PDFs built with
reportlab's `invariant=1`, nothing random.
"""

import datetime as dt
import zipfile
from pathlib import Path

from docx import Document as Docx
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

HERE = Path(__file__).parent
FIXED = dt.datetime(2026, 11, 26, 9, 0, 0)
ZIP_DATE = (2026, 11, 26, 9, 0, 0)

TITLE = "Notice of Street Trading Rules"

# Each paragraph of the body. Numbered paragraphs, then provisos and explanations as paragraphs of their own.
NOTICE = [
    "1. The Borough Council gives notice that a person who wishes to trade from a stall on any street named "
    "in the schedule must hold a street trading permit for that street. A permit is given for one street "
    "and one trading period. The holder must show the permit to the market officer on request.",
    "2. A permit is given only to a person who has paid the fee, has shown the certificate of insurance and "
    "has given the name and address of one other person who may run the stall when the holder is away. "
    "The fee for a full-day pitch is twenty-two pounds and the fee for a half-day pitch is fourteen "
    "pounds. The market officer will send a receipt within five working days of the payment.",
    "Provided that a charity registered in the Borough shall pay half of the fee for a full-day pitch on "
    "not more than six days in a trading period, and shall not be asked to pay the fee in advance. A "
    "charity that wishes to use this arrangement must give the market officer its registration number "
    "in writing at least seven days before the first day on which it wishes to trade, and must say on "
    "which days it will be present. The market officer will answer in writing within five working days. "
    "A charity that sells goods bought only to be sold again, and not made or given by its own members "
    "or friends, does not qualify for the lower fee, and the officer may ask for the receipts that show "
    "where the goods came from. A charity that does not qualify keeps the right to trade at the full "
    "fee, and the officer will say in the same letter which of the conditions was not met.",
    "3. A stall holder who sells food must register the stall with the environmental health team, keep the "
    "stall clean throughout the day and display the hygiene rating given at the last inspection. The "
    "market officer may inspect any stall at any time during opening hours without giving notice. Where "
    "a stall is found to be unclean the officer will first ask the holder to clean it at once and will "
    "record the request in the stall register. A second finding of the same fault within a month is "
    "recorded as a warning, and the holder receives the warning in writing before the next market day.",
    "Provided that the market officer may allow a holder who has had a warning to go on trading for up to "
    "fourteen days while the fault is put right, if the fault does not put the health of customers at "
    "risk. The holder must ask for this in writing, must say what will be done and by what date, and "
    "must show the officer the work when it is finished. If the work is not finished by the date given, "
    "the permission ends on that date and the holder may not trade again until the officer has "
    "inspected the stall and found the fault put right.",
    "Explanation.—A warning is a finding recorded in the stall register and sent to the holder in "
    "writing, and a fault is put right when the market officer has inspected the stall and has written "
    "the date of the inspection in the register. A request to clean the stall at once is not a warning.",
    "4. A holder who wishes to give up a permit before the end of the trading period must tell the market "
    "officer in writing. The officer will give back the part of the fee that covers the whole weeks "
    "which remain, less an administration charge of five pounds. No part of the fee is given back to a "
    "holder whose permit has been withdrawn under paragraph 3.",
    "Explanation.—A whole week is a period of seven days that begins on a Monday, and a week that "
    "begins before the holder's notice is received is not counted as one which remains. The "
    "administration charge is taken once for each permit, whatever the number of weeks.",
    "5. Applications and enquiries should be sent to the Market Office, Town Hall Annexe, or by email to "
    "the address on the Council website, and every applicant will receive a written answer within ten "
    "working days.",
]

FAQ_TITLE = "Questions about the swimming pool"

FAQ = [
    (
        "How do I book a lane?",
        "Lanes can be booked online, by phone or at the desk. Each booking is for forty-five minutes, and "
        "you may hold up to three bookings at a time. Bookings open seven days before the day and close "
        "one hour before the start of the session. If you cannot come, cancel at least two hours before "
        "the start so that another swimmer can use the lane. Three bookings that are not used and not "
        "cancelled in one month stop your online booking for the rest of that month. The desk staff can "
        "still book a lane for you in that time, and they will tell you how many bookings you have "
        "missed. Members of the swimming club book through the club secretary, who holds a block of "
        "lanes on Tuesday and Thursday evenings and on Saturday mornings. A swimmer who is not a member "
        "may join a club session once as a guest, if the club has room and the secretary agrees. The pool "
        "is closed for cleaning on the first Monday of each month, and bookings for that day are moved to "
        "the next day with the same hours. If the day you are moved to does not suit you, ask the desk "
        "staff to move the booking again, and they will do so without a charge as long as you ask at "
        "least one day before the first booking. Moved bookings do not count as missed ones.",
    ),
    (
        "What should I bring?",
        "A towel, a swimming costume and a coin or token for the locker. Goggles are allowed.",
    ),
    (
        "Can children swim alone?",
        "Children under eight must be with an adult who is in the water within reach of them. Children "
        "from eight to fourteen may swim alone in the shallow pool if they have passed the water safety "
        "test, which is held on the first Saturday of every month, and the lifeguard may ask to see the "
        "certificate. Children from fourteen may use the main pool alone. Every child who swims alone "
        "must be signed in at the desk by an adult, and the adult must be in the building until the "
        "child is signed out again. A lifeguard who thinks that a child cannot swim well enough for the "
        "pool they are in will ask the child to move to a safer place, and will tell the adult at the "
        "desk. Swimming aids are allowed in the shallow pool only.",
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


def make_markdown(out: Path) -> None:
    # A backslash after the number keeps Markdown from turning "1." into a list.
    body = [text.replace(". ", r"\. ", 1) if text[:1].isdigit() else text for text in NOTICE]
    (out / "notice.md").write_text(f"# {TITLE}\n\n" + "\n\n".join(body) + "\n", encoding="utf8")


def make_docx(out: Path) -> None:
    doc = Docx()
    doc.core_properties.created = FIXED
    doc.core_properties.modified = FIXED
    doc.core_properties.title = TITLE
    doc.add_heading(TITLE, level=1)
    for text in NOTICE:
        doc.add_paragraph(text)
    path = out / "notice.docx"
    doc.save(path)
    rezip(path)


def make_pdf(out: Path) -> None:
    styles = getSampleStyleSheet()
    document = SimpleDocTemplate(
        str(out / "notice.pdf"), pagesize=A4, invariant=1, title=TITLE, author="Borough Council"
    )
    story = [Paragraph(TITLE, styles["Title"]), Spacer(1, 12)]
    for text in NOTICE:
        story.append(Paragraph(text, styles["BodyText"]))
        story.append(Spacer(1, 6))
    document.build(story)


def make_faq(out: Path) -> None:
    lines = [f"# {FAQ_TITLE}", ""]
    for question, answer in FAQ:
        lines += [f"Q. {question}", "", f"A. {answer}", ""]
    (out / "faq.md").write_text("\n".join(lines), encoding="utf8")


def make_gates(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    make_markdown(out)
    make_docx(out)
    make_pdf(out)
    make_faq(out)


if __name__ == "__main__":
    make_gates(HERE)
