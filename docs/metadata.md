# Metadata: `metadata.json`

Every document gets a description made by rules, in `files/<file-id>/metadata.json` (`metadata.json` beside `document.json` for `ragnaroq convert`). A folder also gets a master file, `.ragnaroq/metadata.json`. `ragnaroq schema --metadata` prints the schema of one document's entry (also in `schemas/metadata.schema.json`): a per-file `metadata.json`, and each element of the `documents` list of the folder's file. The folder's file as a whole has no schema of its own. A file that failed has no `metadata.json` in its folder (a stale one from an earlier run is removed), and the entry in `files/<file-id>/` always has an empty `files` list: the names a document names are found at the end of the run, and are in the folder's file only.

The chunking strategy of each document is chosen from this file ([chunking.md](chunking.md)), and its dates, periods, references and defined terms become filter keys on every chunk ([output.md](output.md#the-files-of-a-document)).

## Grounded values

Every value is grounded: it says where it came from.

```json
{ "value": "2026-01-05", "text": "5th January, 2026", "line_ids": ["p1-l7"], "cite": "p. 1, ¶2", "status": "accepted" }
```

`text` is the words as they stand in the line. `value` is the normalised form, or `""` when it cannot be normalised without guessing (`05/01/2026` is a day first in some places and a month first in others). `status` is the lowest status of the lines the value came from, so you can use only what passed the rules. Lines left out with `--exclude-script` give no values.

## A document's entry

A document's entry holds:

| Field | What it holds |
| --- | --- |
| `path`, `format`, `sha256` | The file |
| `title` | The first heading, else the first line, else the file name |
| `kind` | One of seven (below), with `because`: the counts that decided it |
| `dates`, `periods` | Dates (`5th January, 2026`, `2026-01-05`, `05/01/2026`) and year spans or parts of years (`2026-27`, `FY 2025-26`, `Q3 2026`) |
| `amounts` | Amounts with a currency symbol or code, and percentages; `lakh`, `crore`, `million` and `billion` are understood |
| `references` | `section 10(46)`, `Article 21`, `Schedule II`, `Notification No. 1/2026`, web addresses |
| `files` | Names of other files of the folder that the document names (folder runs only) |
| `structure` | Counts: headings and their depth, numbered paragraphs, provisos, explanations, question-answer pairs, definitions (each with its term), tables, the share of the text in tables, figures, slides, records |
| `length`, `scripts`, `trust` | Characters and parts; the scripts and their shares; the shares of lines accepted, flagged and blocked |
| `chunking` | The strategy, its parameters, who chose it and why |

The seven kinds are `spreadsheet`, `slides`, `data`, `faq`, `numbered`, `sectioned` and `prose`; [chunking.md](chunking.md#chunking-strategies) gives the rule for each.

A list field holds at most 1,000 values. Past that it is cut and the entry carries the flag `metadata.list-limit`, naming the field. Every pattern is linear in the text, so a hostile file cannot stall a run.

## The folder's file

The folder's file has seven parts: a `catalogue` (every file, with its title, kind and status; a file that failed or was skipped has no entry of its own), the `documents`, the `links` between them (a file that names another file by its name or path, and a reference to a numbered instrument such as `Notification No. 1/2026` to the document whose title holds the same reference), a `glossary` of every defined term, sorted by term, then path, and the `names`, `proposals` and `confirm` of the names stage (empty when it is off). It is made again at the end of every run from the files' entries, which is cheap.

The issuer and the parties are read by an optional local model in 0.4.1 ([Names](names.md)). With it on, a document's entry also holds `issuers`, `parties`, `proposed`, `aliases` and `places`, and the folder's file fills `names`, `proposals` and `confirm`. What needs more understanding, such as other entities, the topics and the document's own type ("circular", "invoice"), comes in a later release.
