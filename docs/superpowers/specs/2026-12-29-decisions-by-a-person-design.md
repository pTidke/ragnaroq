# Decisions by a person (D10): design

Approved by the owner on 29 December 2026, with option 2 for a whole file ("seen"). It is the package D10 of the [review of 24 December](../plans/2026-12-24-review-and-next-steps.md).

## Why

Exit code `2` is the normal state of any folder with scans or PDF tables, and nothing can ever close a flag. So `2` tells nobody that something new needs a look. Over 54 of the project's own files (the demo folder and the names tuning set), 24 need a person: 538 lines are flagged, 405 of them in four contracts, and 215 of 915 chunks are marked as flagged in search. Where the two readings differ, the text layer is mostly right and OCR has misread it.

**Goals.** A person compares a flagged line with the page, records what stands there, and that line never asks again. What was checked is `accepted` in search. A run that ends with `2` then means that something is new.

**Not goals.** The review screen (0.5), which will write the same file. Correcting a cell of a table. Decisions for `ragnaroq convert`, which has no folder. Who decided, and when: a version control system knows.

**What must not happen.** An `accepted` line that nobody checked. A decision that is applied to another text than the one it was made for. A decision that is lost when the index is made again.

## Approaches

| | What | Why, or why not |
| --- | --- | --- |
| A | A table `[review]` in `ragnaroq.toml` | One file. But it is for settings, and hundreds of entries would bury them |
| B | `review.json` inside `.ragnaroq/`, as the roadmap has it | The index is made to be thrown away and made again, and the decisions would go with it |
| **C** | **`ragnaroq-review.toml` beside the files** | **Chosen.** It can be edited by hand, kept in version control, and written by the review screen later |

For a whole file the owner chose between no such entry, "seen" (the file stops asking, and its unchecked lines stay flagged) and "all correct". **"Seen"** was chosen: with "all correct", `accepted` would no longer mean that somebody checked the line.

## The file

```toml
[["contracts/hosting.pdf"]]
sha256 = "ab12…"
seen = true                                            # the file stops asking; what is not checked stays flagged
p1-l23 = { read = "OX2 0EL", page = "OX2 0EL" }        # right as it was read
p3-l41 = { read = "EXHIBIT AS", page = "EXHIBIT A5" }  # corrected
p9-l2 = { read = "~|l", page = false }                 # not readable, or not there: left out
p4-t1 = { read = "4 rows, 3 columns, 1f2e3d4c", page = true }
"docx.comments" = { read = "The document has 2 comments.", page = true }
```

- **The header** is the file's path, for the person who reads it. `[["…"]]` may be repeated, so more can be added at the end. A later entry for the same item replaces an earlier one, and so does a later `seen`.
- **`sha256`** is what counts. An entry is for the files with this content, wherever they are: it follows a renamed file, and holds for its copies.
- **`read`** is what was read. The entry is applied only while the item still reads so: one of the readings of the line is that text, the table has the same cells, the picture has the same description, the notes say the same.
- **`page`** is what stands on the page: the text of the line, `true` for "as `read` has it", `false` for "not readable, or not there". A table and a picture take `true` or `false`, a note only `true`.
- **A mistake** (text that is not TOML, an unknown key, a missing `sha256`, `read` or `page`) stops the run before anything is written, and names the line, as for `ragnaroq.toml`.
- **With `--state-dir`**, the file is read from that place when the folder holds none: a folder that cannot be written to cannot be given one.

## What a decision does

Only `policy.decide` sets a verdict. It clears earlier decisions first, applies the rules as today, and then the decisions it is given.

| Item | `true`, or the text as read | Another text | `false` |
| --- | --- | --- | --- |
| Line | `accepted` | `accepted`, with that text | `excluded` with the reason `person.unreadable`: kept in `document.json`, in no chunk |
| Table | It and all its lines are `accepted` | Refused | It and its lines are `blocked` by `person.unreadable`: in no chunk |
| Picture | `accepted` | Refused | `blocked` by `person.unreadable` |
| Note (a flag of the file or of a page) | It no longer asks. Refused for a note that something was not read (a blocking flag): only `seen` closes that | Refused | Refused |

- **Nothing is silent.** A line keeps `raw` and its other readings, gains a reading whose source is `person`, and a `resolution` with the rule `person.read`. A table, a picture or a note that a person closed is named in a flag of the document, `person.checked:p4-t1`. A file marked as seen has the flag `person.seen`. No field is new, so the schema of `document.json` does not change.
- **A flag that a reader set** stays on an accepted item: no rule could make it again when the entry is taken out.
- **A line of a table** is settled with its table, and an entry for one is refused: the cells hold the text apart, and would keep the wrong one. An entry for a line that is in no chunk anyway (a page number) is refused too.
- **What needs a person** (`review_reasons`) leaves out what is `accepted`, what a person could not read, the notes that a person closed, and every reason of a file that was seen.

## When it is applied

The judging key of a file with decisions holds them too (`RULES+DECISIONS`), so a new or changed entry makes the next run judge that file again from its stored `document.json`: no OCR, and seconds. A file without decisions keeps the key it has, so an upgrade does nothing.

A run says, with the line of the file: which entries are for content that no file has now, and which were not applied to a file that it judged because the item reads otherwise now.

## `ragnaroq review FOLDER [PATTERN …]`

It prints what is open as text for `ragnaroq-review.toml`: for each item its place, the reasons with the other readings, and an entry. **Every entry is commented out:** appended as it is, it does nothing, and the person takes the `#` off once the item was compared with the page. So no line can be accepted by accident. An item that the file settles already, and that the next run will close, is left out. `--json` gives the same as data. Like `ragnaroq status`, it only reads, and exits `0`.

`ragnaroq status` gains a line with the number of decisions and of files marked as seen, and names `ragnaroq review` when a file needs a person.

## Changed while it was built

- The design allowed the header `["…"]` beside `[["…"]]`. Only the second is taken, and the first is refused with a message that shows the right form: TOML refuses a file that holds both for one path, so adding to a file that began with the first would have broken it.
- A note that something was not read cannot be closed by an entry of its own, only by `seen`. All notes of a PDF that need a person are of this kind.
- What the lines, tables and pictures of a file read is in `decisions.py`, the verdicts are in `policy.py`, and where the file is read from is in `folder/decided.py`.

## Limits

- A wrong cell cannot be corrected: `false` leaves the whole table out of search.
- A new version of a reader can number lines otherwise. An entry whose line then reads otherwise is reported and not applied.
- "Seen" holds while the content of the file stays the same, also when a later version finds more in it.
- A version before this one knows no decisions. It judges such a file again and ignores the file, but not what is left of the decisions in `document.json`: going back needs `--fresh`, or one run of this version without the file first.
