"""Draw the generated pages of the tuning half, and write their labels.

Run from the repository root with:  python references/layout/make_generated.py [FOLDER]

Fifteen pages in nine PDFs, each drawn by a function of its own from texts invented for it. `drawing.py` has
the tools, and says where the labels come from. README.md beside this file says what each page is for.
"""

import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4, LETTER

sys.path.insert(0, str(Path(__file__).resolve().parent))

import labels  # noqa: E402
from drawing import Column, Face, Flow, Sheet, drawn, width_of, words_of  # noqa: E402

TUNING = Path(__file__).resolve().parent / "tuning"

# --- a handbook: A4, Helvetica, two columns with a running header and a page number --------------------------

HANDBOOK = Face("Helvetica", 11.5, 15)
LEFT, RIGHT = (56, 286), (310, 540)


def _handbook(sheet: Sheet, number: int) -> None:
    """The header and the page number that every page of the handbook has."""
    small = Face("Helvetica", 8.5, 11)
    sheet.put(48, small, (56, "Harbour handbook, 2026 edition"), role="furniture")
    sheet.rule(56, 540, 54)
    sheet.centre(806, small, 298, str(number), role="furniture")


def columns_level(sheet: Sheet) -> None:
    """Every line of the right column stands level with one of the left. The bold sentence is no heading."""
    _handbook(sheet, 12)
    flow = Flow(sheet, HANDBOOK, Column(*LEFT, 84, 504), Column(*RIGHT, 84, 504))
    big = Face("Helvetica", 15, 15)
    flow.heading("*Berths*", face=big)
    flow.text(
        "The harbour has sixty berths for small boats and four for ships. A berth is given for one year at a "
        "time, from the first of April. The clerk keeps a list of those who wait, and offers a free berth to "
        "the first name on it."
    )
    flow.heading("*Who may apply*", 2)
    flow.text(
        "Anyone who owns a boat of less than twelve metres may apply. A person who shares a boat applies in "
        "the name of all its owners, and each of them signs the form. A club may hold no more than five "
        "berths."
    )
    flow.text(
        "Applications are read in the order in which they arrive. The clerk answers within ten days, and "
        "gives a reason when the answer is no.",
        above=15,
    )
    flow.text("*A berth may not be passed on to another person.*", above=15)
    flow.text(
        "An owner who sells the boat tells the clerk within a week, and the berth goes back to the list. The "
        "new owner of the boat may apply like anyone else.",
        above=15,
    )
    flow.heading("*How a berth is given*", 2)
    flow.text(
        "The clerk looks first at the length and the depth of the boat, because the inner basin is shallow "
        "at low water. A boat that needs more than two metres of water lies on the north wall."
    )
    flow.text(
        "The offer is sent by post. It names the berth, the fee and the day by which the owner must answer. "
        "When no answer comes in fourteen days, the berth is offered to the next name.",
        above=15,
    )
    flow.heading("*Moving to another berth*", 2)
    flow.text(
        "An owner may ask to move once a year. The harbour master may also move a boat at any time, for "
        "repairs to the quay or in a storm, and pays for the work when it does."
    )
    flow.text(
        "Boats on the outer pontoon are moved ashore each winter, in the last week of October. The crane "
        "comes for three days, and each owner is told the hour.",
        above=15,
    )


def columns_unequal(sheet: Sheet) -> None:
    """The right column ends far above the left one, which has footnotes at its foot. A name stands in bold on
    a line of its own."""
    _handbook(sheet, 13)
    flow = Flow(sheet, HANDBOOK, Column(*LEFT, 84, 660))
    flow.heading("*Fees*", face=Face("Helvetica", 15, 20))
    flow.text(
        "The fee for a berth depends on the length of the boat and on the months it stays.^1^ It is paid in "
        "four parts, on the first day of each quarter. A bill is sent two weeks before."
    )
    flow.text(
        "Owners who pay for the whole year at once pay five in the hundred less. The office takes no cash. A "
        "payment by card or by bank transfer is entered on the same day.",
        above=7,
    )
    flow.heading("*Late payment*", 2, above=13)
    flow.text(
        "When a bill is not paid in thirty days, the clerk writes once more. After sixty days the berth is "
        "taken back, and the boat is moved to the visitors' pontoon at the owner's cost.^2^"
    )
    flow.text(
        "*Reminders.* The first reminder is free. The second costs eight crowns, which are added to the bill.",
        above=7,
    )
    flow.heading("*Money back*", 2, above=13)
    flow.text(
        "An owner who leaves before the year is over gets back what was paid for the full months that are "
        "left.^3^ Nothing is paid back for a part of a month, or for a berth that was taken back."
    )
    sheet.rule(56, 116, 700)
    small = Face("Helvetica", 8.5, 10.5)
    notes = Flow(sheet, small, Column(*LEFT, 703, 790))
    notes.text(
        "^1^ Lengths are measured over everything, with the bowsprit and the rudder.", role="note", above=2
    )
    notes.text("^2^ The board sets the cost of moving a boat each year.", role="note", above=2)
    notes.text("^3^ Section 9 of the harbour rules says how the months are counted.", role="note", above=2)
    flow = Flow(sheet, HANDBOOK, Column(*RIGHT, 84, 660))
    flow.heading("*Visitors*", 2)
    flow.text(
        "A visiting boat pays by the night. The first two hours are free. The price includes water and the "
        "use of the washrooms, but not electricity."
    )
    flow.text("Groups of more than six boats should write at least a week before they come, to:", above=7)
    flow.text("*Nora Quayle*", above=7)
    flow.text("Harbour office, ground floor")


def table_across(sheet: Sheet) -> None:
    """A table without lines runs over both columns, with two columns of text above it and two below."""
    _handbook(sheet, 14)
    flow = Flow(sheet, HANDBOOK, Column(*LEFT, 84, 200), Column(*RIGHT, 84, 200))
    flow.heading("*Depth of the water*", 2)
    flow.text(
        "The depth is measured every spring, when the silt of the winter has settled. The figures in the "
        "table are for the lowest water of the year. The wind can take another thirty centimetres away, so a "
        "careful owner leaves half a metre under the keel."
    )
    flow.text(
        "The north wall is the deepest part of the harbour. Two ships can lie there at the same time when "
        "neither is longer than fifty metres. The pilot decides which of them comes in first, and tells the "
        "harbour master by radio.",
        above=8,
    )
    sheet.put(258, HANDBOOK, (56, "*Table 3. Depth, length and fee for each group of berths*"), heading=None)
    ends = (2, 3, 4)
    at = (56, 150, 330, 440, 540)
    head = ("*Berths*", "*Side of the harbour*", "*Depth*", "*Longest boat*", "*Fee a month*")
    rows = (
        ("A1 to A12", "South pontoon", "1.8 m", "8 m", "42.00"),
        ("B1 to B16", "Inner basin", "1.4 m", "7 m", "36.50"),
        ("C1 to C20", "Outer pontoon", "2.6 m", "12 m", "58.00"),
        ("D1 to D12", "West quay", "2.2 m", "10 m", "49.50"),
        ("N1 to N4", "North wall", "6.4 m", "50 m", "310.00"),
    )
    for n, row in enumerate((head, *rows)):
        sheet.row(280 + 18 * n, HANDBOOK, list(zip(at, row, strict=True)), ends)
    flow = Flow(sheet, HANDBOOK, Column(*LEFT, 410, 523), Column(*RIGHT, 410, 523))
    flow.heading("*When the table changes*", 2)
    flow.text(
        "New figures are printed in May. Until then the harbour master may close a berth that has become too "
        "shallow, and moves its boat to a deeper one at no cost to the owner."
    )
    flow.text(
        "The old figures stay in the office, where anyone may look at them. The clerk has those of every year "
        "since 1974, and can make a copy while you wait. A copy costs one crown a sheet, or nothing when it is "
        "sent by e-mail.",
        above=8,
    )


# --- a paper: Letter, Times, justified columns with 12 points between them ----------------------------------

PAPER = Face("Times", 11, 13)
FIRST, SECOND = (54, 300), (312, 558)


def _paper(sheet: Sheet, number: int) -> None:
    sheet.put(
        46, Face("Times", 9, 11), (54, "_Silt in a small harbour_"), (549, str(number)), role="furniture"
    )


def title_and_abstract(sheet: Sheet) -> None:
    """The title, the authors and the abstract run over both columns. The authors' names are bold."""
    title = Face("Times", 17, 21)
    sheet.centre(92, title, 306, "*How fast a harbour fills with silt:*", heading=True, level=1)
    sheet.centre(113, title, 306, "*ten years of soundings at Port Elm*", heading=True, level=1)
    sheet.centre(138, Face("Times", 11, 13), 306, "*Ada Finch and Ravi Menon*")
    sheet.centre(152, PAPER, 306, "_Institute for Coastal Works, Port Elm_")
    sheet.centre(180, PAPER, 306, "*Abstract*", heading=True, level=1)
    flow = Flow(sheet, Face("Times", 10, 12), Column(96, 516, 184, 260), justify=True)
    flow.text(
        "We measured the depth of a small harbour every month for ten years. The basin lost eleven "
        "centimetres a year, twice as much as had been thought. Most of the silt came in during four storms, "
        "and little of it left again. We compare three ways to dredge. To dredge every third year keeps all "
        "berths open at the lowest cost, and the cost can be known a year before."
    )
    flow = Flow(sheet, PAPER, Column(*FIRST, 256, 500), Column(*SECOND, 256, 500), justify=True)
    flow.heading("*1. Introduction*", face=Face("Times", 12, 15))
    flow.text(
        "Small harbours are seldom measured. Their owners know that the water grows shallow, because boats "
        "begin to touch the ground, but they do not know how fast, or why. A harbour that is dredged too late "
        "loses its boats. One that is dredged too often spends money that it does not have."
    )
    flow.text(
        "This paper follows one harbour for ten years. We chose it because its clerk has kept a good book of "
        "the work since 1974, and because no river runs into it, so that all of the silt must come from the "
        "sea.",
        indent=12,
    )
    flow.heading("*1.1 Earlier work*", 2, above=8)
    flow.text(
        "Two studies have looked at harbours of this size. The first counted the loads that the dredger took "
        "away, and the second weighed the silt in the water at the entrance. Neither measured the depth "
        "itself. We compare our figures with theirs in the last part of this paper."
    )
    flow.text(
        "The figures, and the program that made the tables from them, can be had from the authors. The strips "
        "of paper from the gauges are kept at the harbour office.",
        indent=12,
    )
    flow.heading("*1.2 The harbour*", 2, above=8)
    flow.text(
        "The harbour lies on a flat coast. Two walls of stone, built in 1902, leave an entrance of thirty "
        "metres to the south-east. Behind them are an outer and an inner basin, with four hectares of water "
        "between them. The tide rises and falls by two metres."
    )
    sheet.centre(760, Face("Times", 9, 11), 306, "1", role="furniture")


def columns_justified(sheet: Sheet) -> None:
    """Only 12 points of white part two justified columns. Headings are numbered, some of them neither bold
    nor larger."""
    _paper(sheet, 2)
    flow = Flow(sheet, PAPER, Column(*FIRST, 72, 368), Column(*SECOND, 72, 368), justify=True)
    flow.heading("*2. The gauges*", face=Face("Times", 12, 15))
    flow.text(
        "Three gauges were fixed to the walls of the harbour in March. Each one is a steel pipe, open at the "
        "foot, with a float inside. A wire leads from the float to a drum, and a pen draws the height of the "
        "water on a strip of paper that is changed once a week."
    )
    flow.heading("2.1 Where they stand", 2, above=8)
    flow.text(
        "The first gauge stands at the entrance, the second on the north wall and the third at the back of "
        "the inner basin, where the water is still. The main\u00adte\u00adnance of the pipes was done by the "
        "har\u00adbour staff, who cleaned them each month and wrote down what they found."
    )
    flow.heading("2.2 What went wrong", 2, above=8)
    flow.text(
        "The second gauge stopped twice. A rope had caught the float in the first winter, and in the sixth "
        "year a boat struck the pipe. For those eleven weeks the table uses the mean of the other two, which "
        "had never been more than three centi\u00admetres apart from it."
    )
    flow.heading("*3. What was measured*", face=Face("Times", 12, 15), above=10)
    flow.text(
        "On the first calm day of every month two men rowed across the basin with a pole. They took the depth "
        "at forty places, always the same, and always within an hour of low water. The pole was read to the "
        "nearest centi\u00admetre. A place that held a boat was left out that month."
    )
    flow.text(
        "The height of the water at that hour was taken from the gauges, and sub\u00adtracted. What is left "
        "is the height of the ground, which does not change with the tide. The sum for all forty places is the "
        "amount of silt in the basin.",
        indent=12,
    )
    flow.heading("3.1 How sure the figures are", 2, above=8)
    flow.text(
        "Two men read the pole one after the other on twelve days. Their read\u00adings dif\u00adfered by "
        "less than two centi\u00admetres at nine places of ten. The sum for the basin, which evens such "
        "dif\u00adferences out, is good to about forty cubic metres."
    )


def figure_in_column(sheet: Sheet) -> None:
    """A figure with a caption inside the left column, and a footnote under each column."""
    _paper(sheet, 3)
    flow = Flow(sheet, PAPER, Column(*FIRST, 72, 520), justify=True)
    flow.heading("*4. What was found*", face=Face("Times", 12, 15))
    flow.text(
        "The ground rose in every one of the ten years. In a quiet year it rose by four centimetres, and in "
        "the year of the two storms by twenty-six.^1^ The inner basin filled first. The silt was finest there, "
        "and so soft that the pole sank into it under its own weight."
    )
    x0, x1, top = flow.place(150)
    sheet.frame(x0 + 10, top + 10, x1 - 10, top + 140)
    for year, height in enumerate((22, 18, 96, 25, 30, 74, 20, 28, 61, 24)):
        x = x0 + 24 + 20 * year
        sheet.frame(x, top + 134 - height, x + 13, top + 134, 0.35 if height > 50 else 0.75)
    flow.text(
        "*Figure 2.* Height of the ground in the inner basin, by year. The dark bars are years with a storm.",
        face=Face("Times", 9, 10.5),
    )
    flow.text(
        "The storms explain most of the difference. In the days after each of them the depth at the entrance "
        "was the same as before, while the inner basin had lost as much as in a whole quiet year.",
        above=10,
        indent=12,
    )
    small = Face("Times", 8, 9.5)
    sheet.rule(54, 120, 500)
    note = Flow(sheet, small, Column(*FIRST, 503, 540))
    note.text("^1^ These were the storms of 9 January and 2 December.", role="note")
    flow = Flow(sheet, PAPER, Column(*SECOND, 72, 495), justify=True)
    flow.heading("*5. What it means for dredging*", face=Face("Times", 12, 15))
    flow.text(
        "A dredger costs the same to hire for one day or for three.^2^ If it comes every year, the harbour "
        "pays for days on which there is little to do. If it comes every fifth year, the shallow berths stand "
        "empty for two summers. The table of costs shows that every third year is best."
    )
    flow.text(
        "The sum changes when two harbours share one dredger. The way between them costs half a day, which is "
        "less than the price of a second hire. We asked the three nearest harbours, and two of them would "
        "take part.",
        indent=12,
    )
    flow.heading("*Acknowledgements*", face=Face("Times", 12, 15), above=10)
    flow.text("We thank the harbour staff, who rowed in all weathers.")
    flow.heading("*References*", face=Face("Times", 12, 15), above=10)
    flow.text(
        "I. Holm, _Counting the loads of a dredger_, Port Elm, 1988.",
        number="[1]",
        indent=18,
        hang=18,
    )
    flow.text(
        "S. Pereira and T. Lind, _Silt at the mouth of a harbour_, in: Works on the Coast 12, 2009, pages 40 "
        "to 58.",
        number="[2]",
        indent=18,
        hang=18,
    )
    sheet.rule(312, 378, 500)
    note = Flow(sheet, small, Column(*SECOND, 503, 540))
    note.text("^2^ Prices of three firms, asked in the spring of the last year.", role="note")


# --- a bulletin: Letter, Times, with a header over the page and columns 14 points apart ----------------------


def _bulletin(sheet: Sheet, number: int) -> None:
    small = Face("Times", 8.5, 10)
    sheet.put(
        44,
        small,
        (45, "*Water Board Bulletin* / Number 14 / 3 March 2026"),
        (554.25, f"*{number}*"),
        role="furniture",
    )
    sheet.rule(45, 567, 50, 1)


def columns_three(sheet: Sheet) -> None:
    """Three narrow columns, with headings in capitals, in bold and in italics, and labels in bold that begin
    a line of text."""
    _bulletin(sheet, 211)
    face = Face("Times", 10, 12)
    width = (522 - 2 * 14) / 3
    columns = [Column(45 + n * (width + 14), 45 + n * (width + 14) + width, 66, 384) for n in range(3)]
    flow = Flow(sheet, face, *columns)
    flow.heading("NOTICES OF WORKS", centre=True)
    flow.heading("*Repairs to the Upper Main, and Days Without Water*", centre=True, above=8)
    flow.text("*AGENCY:* Water Board of the Valley.", above=8)
    flow.text("*ACTION:* Notice.", above=4)
    flow.text(
        "*SUMMARY:* The board will replace four kilometres of pipe between the spring and the town. The work "
        "begins in May and ends in September. Streets on the east side will be without water for one day each, "
        "and the board will say which day at least a week before.",
        above=4,
    )
    flow.text("*DATES:* Send what you wish to say about the plan by 17 April 2026.", above=4)
    flow.heading("*Background*", centre=True, above=8)
    flow.text(
        "The upper main was laid in 1931. It is made of cast iron, and has broken eleven times in the last "
        "five years. Each break costs the board about nine thousand crowns, and the water that runs away could "
        "serve the town for two days.",
        above=4,
        indent=9,
    )
    flow.heading("_The Pipe_", 2, above=8)
    flow.text(
        "The new pipe is made of steel with a lining of cement. It is wider than the old one, so that the "
        "pressure stays the same when the mill and the school draw water at the same time. It is laid one "
        "metre deep, below the frost.",
        above=4,
        indent=9,
    )
    flow.heading("_The Road_", 2, above=8)
    flow.text(
        "The pipe follows the road for most of its way. One half of the road stays open while the other is "
        "dug up, and a man with a flag stands at each end. Lorries of more than ten tonnes must go round by "
        "the lower bridge.",
        above=4,
        indent=9,
    )
    flow.heading("*What the Work Costs*", centre=True, above=8)
    flow.text(
        "The board has put aside four hundred thousand crowns. Three firms have made an offer, and the lowest "
        "is a little under that sum. No rate goes up because of this work.",
        above=4,
        indent=9,
    )
    flow.text("*The offers may be read at the office until the end of March.*", indent=9)
    flow.heading("*Houses Without Water*", centre=True, above=8)
    flow.text(
        "A tank stands at the school on each of the days without water. Bring a clean can with a lid. Anyone "
        "who cannot carry water may ring the office, and it is brought to the door.",
        above=4,
        indent=9,
    )
    flow.text(
        "The board has asked the hospital, the mill and the two schools for the hours in which they need the "
        "most water. Their streets come last, in the weeks when the schools are closed.",
        indent=9,
    )
    flow.text("Dated: 26 February 2026.", above=8, indent=9)
    flow.text("*Olga Brandt,*")
    flow.text("_Secretary to the Board._")


def table_in_column(sheet: Sheet) -> None:
    """A table with ruled lines inside the left of two columns, with text beside it."""
    _bulletin(sheet, 212)
    face = Face("Times", 10, 12.5)
    left, right = Column(45, 299, 70, 520), Column(313, 567, 70, 520)
    flow = Flow(sheet, face, left)
    flow.heading("*Days and Streets*")
    flow.text(
        "The table gives the day for each street. The water is off between the two hours shown, and may be "
        "brown for a short time after. Let the cold tap run until it is clear, and do not use the washing "
        "machine before that.",
        above=4,
    )
    flow.text("TABLE 1. DAYS WITHOUT WATER", centre=True, above=10, heading=None)
    rows = (
        ("*Street*", "*Day*", "*From*", "*To*"),
        ("Mill Lane", "4 May", "08:00", "17:00"),
        ("Upper Street", "11 May", "08:00", "17:00"),
        ("School Road", "18 May", "08:00", "13:00"),
        ("Bridge Street", "25 May", "08:00", "17:00"),
        ("Chapel Hill", "1 June", "09:00", "15:00"),
        ("Foundry Road", "8 June", "08:00", "17:00"),
    )
    flow.skip(5)
    x0, x1, top = flow.place(16 * len(rows))
    edges = (x0, x0 + 92, x0 + 154, x0 + 204, x1)
    for n, row in enumerate(rows):
        sheet.row(top + 16 * n + 11.5, face, [(x + 5, cell) for x, cell in zip(edges, row, strict=False)])
    for n in range(len(rows) + 1):
        sheet.rule(x0, x1, top + 16 * n)
    for x in edges:
        sheet.canvas.line(x, sheet.height - top, x, sheet.height - top - 16 * len(rows))
    flow.text(
        "The day moves to the next week when it rains hard, because the trench fills with water. A notice on "
        "the door says so the evening before.",
        above=10,
    )
    flow.heading("*Water for Gardens*", above=10)
    flow.text(
        "Gardens may not be watered from the mains between May and September. Rain water from a tank is "
        "always allowed, and the board lends out forty tanks at no cost.",
        above=4,
    )
    flow = Flow(sheet, face, right)
    flow.heading("*Who Pays for Damage*")
    flow.text(
        "The board pays for what the work breaks, when it is told within thirty days. A wall, a drain or a "
        "garden is put back as it was. What was already broken is not repaired.",
        above=4,
    )
    flow.heading("_What to send_", 2, above=8)
    flow.text(
        "A letter with your name, the street and the day is enough. A photograph helps. The board sends "
        "someone to look within a week, and tells you on the same day what it will do.",
        above=4,
    )
    flow.heading("_What is not paid_", 2, above=8)
    flow.text("The board does not pay for:", above=4)
    flow.text("water that was bought in the shop;", number="(1)", indent=20, hang=20)
    flow.text(
        "a machine that was used while the water was brown, against the advice above;",
        number="(2)",
        indent=20,
        hang=20,
    )
    flow.text("a day on which a shop was closed.", number="(3)", indent=20, hang=20)
    flow.heading("*A Word of Thanks*", above=10)
    flow.text(
        "Two hundred households answered our letter about the plan. Most of them asked for the work to be done "
        "outside the school year, and the order of the streets was changed for that reason.",
        above=4,
    )


# --- a circular: A4, Helvetica, headings in capitals at the size of the text ---------------------------------


def columns_offset(sheet: Sheet) -> None:
    """The lines of the right column stand between those of the left one. Headings are in capitals or in
    italics, at the size of the text."""
    face = Face("Helvetica", 10.5, 14)
    flow = Flow(sheet, face, Column(62, 284, 80, 360), Column(312, 534, 87, 437))
    flow.heading("BOOKS ON LOAN")
    flow.text(
        "A reader may have eight books at home at one time. The loan runs for three weeks, and the date is "
        "stamped inside the cover. Maps, newspapers and the books on the red shelf are read in the library "
        "only."
    )
    flow.heading("_Children under twelve_", 2)
    flow.text(
        "A child gets a card of its own when a parent signs for it. The card is green and lets the child take "
        "four books. No charge is made when a child brings a book back late."
    )
    flow.heading("RENEWING A LOAN")
    flow.text(
        "A loan can be made longer twice, for two weeks each time, unless another reader waits for the book. "
        "Ring the desk, write, or bring the card. The books themselves can stay at home."
    )
    flow.heading("_Books from other towns_", 2)
    flow.text(
        "We can ask other libraries for a book that we do not have. It takes about ten days. The reader pays "
        "the postage, which is two crowns for each book, when the book is fetched."
    )
    flow.heading("CHARGES")
    flow.text(
        "A book that is late costs ten cents a day, and never more than five crowns. A reader who owes more "
        "than ten crowns cannot borrow until it is paid."
    )
    flow.text("*Please bring small coins.*")
    flow.heading("LOST AND DAMAGED BOOKS")
    flow.text(
        "Tell us soon. A lost book is paid for at the price of a new one, and the money is given back when the "
        "book is found within a year. We mend small damage ourselves, so please do not use tape."
    )


# --- two leaflets, with a sidebar on the left and on the right ------------------------------------------------


def sidebar_left(sheet: Sheet) -> None:
    """Short lines stand to the left of the text, level with some of its lines and between others."""
    sheet.put(84, Face("Helvetica", 22, 26), (48, "*A garden of your own*"), heading=True, level=1)
    side = Flow(sheet, Face("Helvetica", 8.5, 12), Column(48, 168, 118, 700))
    small = {"face": Face("Helvetica", 9.5, 13)}
    side.heading("*Opening hours*", 2, **small)
    for line in ("Monday to Friday", "8 am to 6 pm", "Saturday", "9 am to 1 pm", "Closed on Sunday"):
        side.text(line)
    side.heading("*Where to find us*", 2, above=14, **small)
    for line in ("Garden office", "12 Mill Lane", "Bus 4 and bus 9", "The gate is on the left"):
        side.text(line)
    side.heading("*Who to ask*", 2, above=14, **small)
    for line in ("Iris Holm, plots", "Tariq Aziz, tools", "Telephone 010 212"):
        side.text(line)
    flow = Flow(sheet, Face("Helvetica", 11, 15), Column(196, 547, 118, 700))
    flow.text(
        "The town has ninety small gardens behind the old mill. A garden is given for five years to anyone "
        "who lives in the town and has none at home. You grow what you like, and you eat what you grow."
    )
    flow.heading("*What you get*", 2, face=Face("Helvetica", 13, 17), above=12)
    flow.text("ten metres by twelve of good soil, with a path on two sides;", number="–", indent=14, hang=14)
    flow.text("water from the well, from April to October;", number="–", indent=14, hang=14)
    flow.text(
        "a key to the shed, where there are spades, forks and two barrows for everyone.",
        number="–",
        indent=14,
        hang=14,
    )
    flow.heading("*What it costs*", 2, face=Face("Helvetica", 13, 17), above=12)
    flow.text(
        "A garden costs forty crowns a year. New gardeners pay twenty crowns once for the key and get them "
        "back when they return it. Those who help on two of the four work days pay half."
    )
    flow.heading("*What we ask of you*", 2, face=Face("Helvetica", 13, 17), above=12)
    flow.text(
        "Keep the paths clear, and leave the garden as you would like to find it. Do not burn anything. Dogs "
        "stay on a lead. A garden that nobody has worked in for a whole summer goes to the next name on the "
        "list."
    )


def sidebar_right(sheet: Sheet) -> None:
    """Short lines stand in a box to the right of the text. A pull quote is larger than the text, and is no
    heading."""
    sheet.put(80, Face("Times", 24, 28), (54, "*Moving house by boat*"), heading=True, level=1)
    flow = Flow(sheet, Face("Times", 11, 14.5), Column(54, 390, 96, 700))
    flow.text(
        "Thirty families on the islands move house every year, and most of them have no road to do it on. The "
        "harbour lends them a flat boat and a skipper for one day. All you need is a dry morning and some "
        "friends."
    )
    flow.heading("*Before the day*", 2, above=10)
    flow.text(
        "Ring the office two weeks before. Say how many rooms you have, and whether there is a piano. The "
        "skipper comes to look at the way from the house to the water, and tells you how many hands you need."
    )
    quote = Face("Times", 15, 19)
    flow.skip(16)
    x0, x1, top = flow.place(2 * quote.leading)
    sheet.rule(x0 + 30, x1 - 30, top - 4)
    sheet.put(top + 14, quote, (x0 + 40, "_“We had no idea how much_"))
    sheet.put(top + 33, quote, (x0 + 40, "_one small boat can carry.”_"))
    sheet.rule(x0 + 30, x1 - 30, top + 42)
    flow.heading("*On the day*", 2, above=26)
    flow.text(
        "Heavy things go in first, along the middle. Beds and tables stand on their sides. Boxes of books are "
        "small and heavy, so spread them out. Nothing may stand higher than the rail, because the skipper has "
        "to see over it."
    )
    flow.text(
        "The boat waits for an hour at the other end. If you need more time, say so in the morning.", above=6
    )
    flow.heading("*What can go wrong*", 2, above=10)
    flow.text(
        "Rain is no trouble, but wind is. When the flag on the harbour office is red, no boat leaves, and the "
        "office finds you another day in the same week."
    )
    sheet.frame(410, 100, 558, 306, 0.92)
    side = Flow(sheet, Face("Helvetica", 9, 12.5), Column(420, 550, 108, 300))
    side.heading("*Bring with you*", 2, face=Face("Helvetica", 11, 15))
    for line in ("four long ropes", "old blankets", "gloves for everyone", "something to eat"):
        side.text(line)
    side.heading("*The price*", 2, face=Face("Helvetica", 11, 15), above=10)
    for line in ("60 crowns a day", "free under two hours", "pay on the boat"):
        side.text(line)
    side.heading("*Call us*", 2, face=Face("Helvetica", 11, 15), above=10)
    for line in ("Harbour office", "0555 010 140", "8 am to 4 pm"):
        side.text(line)


# --- a manual: Letter, Times, one column --------------------------------------------------------------------


def _manual(sheet: Sheet, number: str) -> None:
    small = Face("Times", 9, 11)
    sheet.right(48, small, 540, "Ferry manual, seventh edition", role="furniture")
    sheet.centre(752, small, 306, number, role="furniture")


def contents(sheet: Sheet) -> None:
    """A table of contents. Its page numbers stand at the right margin, some after a row of dots."""
    _manual(sheet, "iii")
    sheet.centre(96, Face("Times", 15, 18), 306, "*CONTENTS*", heading=True, level=1)
    face = Face("Times", 11, 16)
    entries = (
        ("*1*", "*Before you sail*", 3),
        ("1.1", "Papers you need on board", 3),
        ("1.2", "Checking the ramp and the lights", 5),
        ("1.3", "When a member of the crew is missing", 6),
        ("*2*", "*Loading the deck*", 8),
        ("2.1", "Cars and lorries", 8),
        ("2.2", "Animals", 11),
        ("2.3", "Goods that may burn", 12),
        ("*3*", "*Under way*", 15),
        ("3.1", "Fog", 15),
        ("3.2", "Meeting a larger ship in the narrows", 17),
        ("3.3", "A passenger who falls ill", 19),
        ("*4*", "*Coming alongside*", 22),
        ("4.1", "Wind on the beam", 22),
        ("4.2", "Low water at the east quay", 24),
        ("*5*", "*Forms and lists*", 27),
    )
    y = 128
    for number, name, at in entries:
        main = number.startswith("*")
        y += 6 if main else 0
        x = 72 if main else 96
        pages = f"*{at}*" if main else str(at)
        if not main:
            left = 510 - (x + 30) - width_of(words_of(f"{name} ."), face)
            name = f"{name} {'.' * (1 + int(left / width_of(words_of('.'), face)))}"
        sheet.row(y, face, [(x, number), (x + 30, name), (540, pages)], (2,), role="body")
        y += face.leading


def numbered_items(sheet: Sheet) -> None:
    """Numbers stand far to the left of their text, whose lines hang under the first."""
    _manual(sheet, "8")
    face, big = Face("Times", 11, 14), Face("Times", 13, 17)
    flow = Flow(sheet, face, Column(72, 540, 76, 730))
    far, below = {"indent": 54, "hang": 54}, {"margin": 54, "indent": 26, "hang": 26}

    flow.heading("*2 Loading the deck*", face=big)
    flow.text(
        "The mate is in charge of the deck from the moment the ramp goes down until it is up again. Nobody "
        "else gives signs to the drivers.",
        above=4,
    )
    flow.heading("*2.1 Cars and lorries*", 2, above=12)
    flow.text(
        "The heaviest lorry goes on first and stands in the middle, with its nose to the bow. Its driver "
        "leaves it in gear and pulls the hand brake.",
        number="2.1.1",
        above=6,
        **far,
    )
    flow.text(
        "Cars are placed on both sides of the lorries, so that the deck stays level. The mate looks at the "
        "marks on the hull after every tenth car.",
        number="2.1.2",
        above=6,
        **far,
    )
    flow.text("No car may stand:", number="2.1.3", above=6, **far)
    flow.text("on the yellow lines before the doors;", number="(a)", **below)
    flow.text(
        "nearer than sixty centimetres to the next car, because the passengers must be able to open their "
        "doors and get out in a hurry;",
        number="(b)",
        **below,
    )
    flow.text("in front of the pump.", number="(c)", **below)
    flow.text("Engines are off before the ramp goes up.", number="2.1.4", above=6, **far)
    flow.heading("*2.2 Animals*", 2, above=12)
    flow.text(
        "Horses and cattle travel in their own trailers, and someone who knows them stays with them. A dog "
        "may walk on the upper deck on a lead.",
        number="2.2.1",
        above=6,
        **far,
    )
    flow.text(
        "A trailer with animals is loaded last and leaves first. When the wind is over force six it stays on "
        "the quay, and the owner is told when the next ferry sails.",
        number="2.2.2",
        above=6,
        **far,
    )
    flow.heading("*2.3 Goods that may burn*", 2, above=12)
    flow.text(
        "Fuel in cans, gas bottles and paint are carried only on the first ferry of the day, which takes no "
        "passengers. The list of these goods hangs on the bridge.",
        number="2.3.1",
        above=6,
        **far,
    )
    flow.text(
        "The driver gives the mate a sheet that says what the goods are and how much of them there is. "
        "*Without the sheet the lorry stays on the quay.*",
        number="2.3.2",
        above=6,
        **far,
    )


# --- a letter and a notice: one column ----------------------------------------------------------------------


def letter(sheet: Sheet) -> None:
    """Two addresses stand side by side above a letter in one column."""
    face = Face("Times", 11.5, 15)
    left = ("Mr Tobias Lind", "Lind and Daughters, Crane Hire", "4 Foundry Road", "Port Elm")
    right = ("Harbour Office", "12 Quay Street", "Port Elm", "Telephone 0555 010 140", "9 April 2026")
    for x, block in ((70, left), (380, right)):
        for n, line in enumerate(block):
            sheet.put(92 + 15 * n, face, (x, line))
    flow = Flow(sheet, face, Column(70, 525, 200, 780))
    flow.text("Dear Mr Lind,")
    flow.text("*Hire of the floating crane in June*", above=8, heading=None)
    flow.text(
        "Thank you for your offer of 2 April. The board has read it, and would like to hire the crane for "
        "eight days, from Monday 8 June to Monday 15 June, at the price that you name.",
        above=8,
    )
    flow.text(
        "We need the crane to lift the old gates of the lock out of the water and to set the new ones in "
        "their place. Each of the gates weighs about eleven tonnes. The new gates will lie ready on the west "
        "quay, where a lorry can reach them from the road.",
        above=8,
    )
    flow.text(
        "The lock is closed during these days, so nobody will be in your way. Our own men will drive the "
        "boats and handle the ropes. Please send two of yours who know the crane, and tell us by the end of "
        "April how much water it needs under it.",
        above=8,
    )
    flow.text(
        "If the wind is too strong for the work, we will pay for the first day of waiting and you for the "
        "second. I hope that this seems fair to you.",
        above=8,
    )
    flow.text("Yours sincerely,", above=8)
    flow.text("*Nora Quayle*", above=34)
    flow.text("Harbour clerk")
    flow.text("Enclosed: plan of the lock, two sheets", above=22)


def labels_and_values(sheet: Sheet) -> None:
    """Values stand far to the right of their labels, and a table without lines stands between paragraphs."""
    face = Face("Helvetica", 10, 13.5)
    sheet.put(
        84, Face("Helvetica", 16, 20), (72, "*Sale of a boat by the harbour office*"), heading=True, level=1
    )
    flow = Flow(sheet, face, Column(72, 540, 100, 740))
    flow.text(
        "The boat described below was found adrift in October, and nobody has asked for it since. The "
        "harbour office sells it to the person who offers the most, as section 31 of the harbour rules allows."
    )
    flow.heading("*The boat*", 2, face=Face("Helvetica", 12, 16), above=12)
    pairs = (
        ("Name on the stern:", "Morning Star"),
        ("Kind of boat:", "open fishing boat, built of larch on oak"),
        ("Length and width:", "6.20 m by 2.10 m"),
        ("Engine:", "one cylinder, diesel, runs"),
        ("Place of the find:", "two miles south of the lighthouse"),
        ("Where it lies now:", "shed 3, west quay"),
        ("Lowest offer:", "400 crowns"),
    )
    flow.skip(4)
    for label, value in pairs:
        x0, _, top = flow.place(15)
        sheet.put(top + 11, face, (x0, label), (x0 + 150, value))
    flow.text(
        "The boat can be seen on any working day between nine and four. Ask for the key at the office. Offers "
        "are made in writing, in a closed envelope, and are opened on 30 April at noon.",
        above=8,
    )
    flow.heading("*What the buyer pays*", 2, face=Face("Helvetica", 12, 16), above=12)
    flow.text(
        "The buyer pays the price of the offer, and the costs that the office has had since the boat was "
        "found. They are:",
        above=4,
    )
    rows = (
        ("Item", "Reckoned by", "Number", "Crowns"),
        ("Towing to the harbour", "hour", "3", "135.00"),
        ("Place in the shed", "week", "24", "192.00"),
        ("Notice in the newspaper", "line", "10", "40.00"),
        ("Pumping and drying", "day", "2", "70.00"),
    )
    flow.skip(6)
    for row in rows:
        x0, _, top = flow.place(16)
        cells = zip((x0, x0 + 170, x0 + 330, x0 + 430), row, strict=True)
        sheet.row(top + 11, face, list(cells), (2, 3))
    flow.text(
        "The boat must be taken away within two weeks of the sale. After that the shed costs eight crowns a "
        "week, and the buyer pays that too.",
        above=8,
    )
    flow.text(
        "*No engine or part of the boat is sold on its own.* Whoever has a right to the boat can still ask "
        "for it until the day of the sale, and then pays only the costs in the table.",
        above=6,
    )


PDFS = {
    "handbook.pdf": (
        A4,
        {
            "two columns, level": columns_level,
            "two columns, unequal": columns_unequal,
            "two columns, table across": table_across,
        },
    ),
    "paper.pdf": (
        LETTER,
        {
            "title over two columns": title_and_abstract,
            "two columns, justified": columns_justified,
            "two columns, figure": figure_in_column,
        },
    ),
    "bulletin.pdf": (
        LETTER,
        {"three columns": columns_three, "two columns, table in one": table_in_column},
    ),
    "circular.pdf": (A4, {"two columns, offset": columns_offset}),
    "leaflet-left.pdf": (A4, {"sidebar left": sidebar_left}),
    "leaflet-right.pdf": (LETTER, {"sidebar right": sidebar_right}),
    "manual.pdf": (
        LETTER,
        {"one column, contents": contents, "one column, numbered items": numbered_items},
    ),
    "letter.pdf": (A4, {"one column, letter": letter}),
    "notice.pdf": (LETTER, {"one column, labels and values": labels_and_values}),
}


def make(folder: Path) -> list[dict]:
    """Write the PDFs into the folder and their labels into its `labels.jsonl`."""
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, (size, pages) in PDFS.items():
        data, truth = drawn(name, size, pages)
        (folder / name).write_bytes(data)
        rows += truth
    labels.save(folder, "generated", rows)
    return rows


if __name__ == "__main__":
    made = make(Path(sys.argv[1]) if len(sys.argv) > 1 else TUNING)
    print(f"{len(made)} pages, {sum(len(row['lines']) for row in made)} lines")
