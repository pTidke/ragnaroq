# Changelog

## 0.4.2 — 4 December 2026

No two chunks of a document share an id, a definition ends at the end of its own sentence, the folder's `metadata.json` gives one `[confirm]` entry for each file, and a ruled box on a PDF page is a table only when it sets text in columns. More contract lines are read as text, so more parties reach the chunks, and two narrow guards keep two shapes of role definition that this exposed from putting a wrong party on them. The PDF reading and the chunking rules are both version 2, so the first run of 0.4.2 on a 0.4.1 index reads every PDF again, once, and cuts every file again; no other file is read again. With `--semantic`, that run asks the names model again for every PDF and names every other file again from the answer it keeps, without the model. Only a definition chunk whose cut changed gets a new id, and a chunk of a PDF whose ruled boxes are now read as text when the lines it holds changed.

### Fixed

- **No two chunks of a document share an id** (a known limit of 0.4.0 and 0.4.1). In a paragraph of numbered definitions (`... later developed. 2.4 “Newegg Marks” means ...`) the definition finder ran each definition on to the paragraph's end, so a long one was cut into pieces, and its last piece could be the next definition's chunk exactly: the same lines and so the same id, with only `terms` and `part_of` differing. A definition chunk now stops before the sentence in which the paragraph's next definition begins, as the chunker reads sentences. Definitions that begin in one sentence are one chunk, or one set of pieces, from that sentence to the furthest of their ends, and each piece lists all their terms; before, two terms defined in one sentence made one chunk only when the finder ended both in one place, and otherwise could also share an id. In `cuad-sponsorship-11.pdf` of the names tuning set, "Intellectual Property Rights" is now one chunk, 2.3 alone, not two pieces from 2.3 to 2.5.
- **A definition's text stops at the end of its own sentence.** The definition finder ended a sentence only at a full stop followed by a space and a capital, a quote or a bracket. It now also ends one at a full stop followed by a space and a figure, a clause number (`developed. 2.4`, `homes. 1.2.`), unless the stop follows an abbreviation or an initial (`No. 3`, `Rs. 500`, `sec. 80`, `Jan. 5`, `Inc. 700 Main Street`), as the chunker's sentences do; and a full stop may be followed by a closing quote or bracket (`“without limitation.” 2.3`). A semicolon still does not end a definition, though it ends a chunker's sentence, so `(i) …; (ii) …` stays one definition. A definition's `text` and `line_ids` in a document's `metadata.json`, and the `line_ids` of its entry in the folder's `glossary`, now hold its own sentence and no more, and so does its chunk. In `cuad-sponsorship-11.pdf`, "Commercial Rights" (2.1) no longer holds 2.2 and "Venue" no longer ends with the "3." of the next clause. 2.2, `“Including,” “Includes” and similar words means “including but not limited to”`, is still not read as a definition, by choice: it says how to read a common word and defines no term of the document, and as a term "Including" would be listed in the `terms` of nearly every chunk, since `terms` matches whole words in any case.
- **Finding definitions is linear in a paragraph's length.** Each definition's end was searched for from its start, so a paragraph of many definitions and no sentence end cost the square of its length (20,000 such definitions took 10 seconds). A paragraph's sentence ends are now found once.
- **A file with two proposals is confirmed with one entry** (a known limit of 0.4.1). Each proposal's line for `[confirm]` is a whole entry keyed by its file's path, so pasting the lines of a file with two proposals (both parties of a contract, or an issuer and a party) repeated the path, and the run stopped with TOML's "Cannot overwrite a value". The folder's `.ragnaroq/metadata.json` gains `confirm`: one entry for each file with a proposal, with its `path` and its whole `[confirm]` entry (`confirm`), which holds every name proposed for the file, each once; for a file with one proposal it is that proposal's line. A path that `[confirm]` or `[reject]` holds twice now stops the run with a message that names both lines and says to merge them, when it is written under a `[confirm]` or `[reject]` header or in a `[confirm."path"]` table (an inline table, dotted keys, a value over several lines). Other ways of writing it (a quoted table name such as `["confirm"]`, or `confirm."path"` keys before any table header), and other TOML errors, keep TOML's message, with its line. A path with a dot that is not quoted (`notes.md = ...`) and is written twice gets the hint to quote it. The groups, proposals, group names and chunk labels are unchanged, and so is `NAMES_VERSION`: this fix changes no reply, backing or proposal.
- **A page of prose in a PDF is no longer read as a table.** pdfplumber reads the page background that SEC EDGAR's conversion from HTML to PDF draws on every page (a filled box taller than the page), and each rule, as ruling lines, so a page of contract prose came back as a one-column table: every line on it was flagged `table.member`, none could be accepted by rule, and the document could be cut as a spreadsheet. A ruled region is now a table only when it sets text in columns. One of one column is a box, not a table, and so is one where no row holds text in two cells and at least half of the text is in cells of 12 words or more (prose set in a grid): their lines are read as text. A grid with text side by side, a signature block or a form whose entries stand one to a row but are short, and an empty grid stay tables. Kept tables are numbered without gaps (`p1-t1`, `p1-t2`). `cuad-supply-11.pdf` of the names tuning set had 95 of its 132 lines in seven one-column tables and was described as a `spreadsheet` and cut `table-rows`; it now has no table, is `prose` and is cut `sentences`.
- **A role definition whose term names a document backs no party.** With its prose now read as text, a remarketing agreement of the development set says "an agreement dated December 18, 2001 between the Company and Lehman Brothers Inc. (the “Original Remarketing Agreement”)": the bracket defines an earlier agreement made with Lehman Brothers, not a role Lehman Brothers holds in this one, but `party.definition` backed it as a party, a wrong value. A role definition, of either kind (the exact name before its bracket, or a name, a short "a …" descriptor and the bracket), no longer backs a name when the first bracket after the name holds a quoted term whose last word, a final "s" allowed, is a contract word (agreement, contract, licence, license, lease, deed, amendment, addendum, schedule, exhibit, annex, appendix, terms, conditions, statement) or one of indenture, plan, note, certificate and prospectus. A document word that only qualifies a role ("Contract Manufacturer") does not count, nor does a document word that is no contract word ('notice to HOC (the "Rights Notice")', where HOC is a party), nor a bracket after "hereinafter". The guard only takes the backing of `party.definition` away: the name becomes a proposal, as any unbacked name does, unless a between span, a cover block, a party label or a signature block backs it.
- **The buyers in an earlier deal back no party.** The same agreement opens: "Reinsurance Group of America, Incorporated … (the “Company”), and RGA Capital Trust I … (the “Trust”), issued and sold to Lehman Brothers Inc. and Banc of America Securities LLC (the “Underwriters”) pursuant to the Underwriting Agreement, dated December 12, 2001". The underwriters bought in that earlier deal and are no parties of this agreement, but `party.definition` backed Banc of America Securities LLC, a wrong value. A role definition no longer backs a name when all of these hold: the bracket is followed directly, a comma allowed, by "pursuant to", then "the", "a" or "an" and a word that starts with a capital or a figure; the bracket's term ends in a plural in "s" ("Underwriters", "Initial Purchasers"); the name is the last of a list of at least two names right after "to", joined by "and" or by a comma, with that "to" in the 200 characters before the name; and the clause before that "to", back to the last semicolon or sentence end however far back, holds no "hereby". A single name after "to" is never refused, so a statement of work, an assignment, a grant, a warrant or a pledge made "pursuant to" an earlier agreement keeps its party. A preamble's names follow "between", "among" or "by", so "This Agreement, dated as of March 1, 2020, is made between Acme Inc. (the “Seller”) and Beta LLC (the “Buyer”)" and an amendment made "pursuant to" an earlier agreement between its own parties are not touched. As with the guard above, a refused name becomes a proposal unless another rule backs it.

### Changed

- **`CHUNKING_VERSION` is `2`.** It is part of every file's chunking key, so the first run of 0.4.2 on an index cuts every file again from its stored `document.json`, and makes its `metadata.json` and the plan again.
- **The PDF reading is version 2** (`READING_VERSIONS["pdf"]`). It is part of every PDF's reading key, so the first run of 0.4.2 on an index reads every PDF again, once, whether or not its ruled boxes change. With OCR engines installed, that run cross-checks every text-layer PDF page again, so it takes longer. No other format is read again.
- **Format versions are `0.4.2`:** the `document.json` schema, the chunk format, the metadata format and the manifest. A document and a chunk gain nothing, and the folder's `metadata.json` gains `confirm`. A 0.1 to 0.4.1 `document.json` still loads and is restamped `0.4.2`. A 0.4.1 or 0.4.0 index is upgraded in place. README has an "Upgrading from 0.4.1" section.
- **The upgrade's `changes.json` lists every chunk once, and every file is in `changed`.** A definition chunk whose cut changed has a new id, and so has a chunk of a PDF whose ruled boxes are now read as text when the lines it holds changed (every chunk, for a PDF read wholly as tables): the old one is in `chunks_removed` and the new one in `chunks_added`. Every other chunk keeps its id and is in `chunks_changed`, stamped `0.4.2` (a definition that is now one piece also has `part_of` `""`). A chunk in `chunks_changed` keeps its `text` and `embedding_text` too, unless its file is a PDF that the new reading reads otherwise. A store sets the payload of `chunks_changed` and keeps its vectors, embeds `chunks_added` and deletes `chunks_removed`; `docs/vector-databases.md` gives the line for this upgrade.
- **On the upgrade, the names model is asked again for every PDF,** when the names stage is on. A file's names key holds its reading key, which changes for every PDF, so the answer kept in its `names.json` is not used, even when the places the model reads are the same text. Every other file keeps its answer (the same key and the same input), so the model is not asked for it, and its names are made again from that answer under the 0.4.2 rules, since the backing rules changed (below). A run without `--semantic` asks nothing; the first later run with it asks for the PDFs and names the other files again from their kept answers.
- **The rules that back a name have a stamp of their own, `BACKING_VERSION`, now `2`.** It is part of what a file's names were made from (its result key), and not of the key of `names.json`, which holds `NAMES_VERSION`, still `1`, with the file's content, its reading and the model. So a change to how a kept answer is grounded and backed, such as the two guards above, names every file again from its kept answer, with no model call and no file read, while a change to what the model reads or answers bumps `NAMES_VERSION` and asks the model again. On the upgrade from 0.4.1, every ok or review file is named again: a PDF by asking the model, every other file from its kept answer.
- **`docs/vector-databases.md` no longer keeps one chunk for each id** before loading. On a 0.4.1 index that line is still needed.
- **After the upgrade every document's `metadata.json` is stamped `0.4.2`,** since every file is cut again; the 0.4.1 limit that an upgraded document kept the stamp `0.4.0` ends here.
- **The abbreviations and the opening and closing marks of a sentence end** are in one place, `chunking/marks.py`, for the chunker's sentences and the definition finder. The chunker cuts sentences as before.

### Measured

- **What moved.** Every document of the reference sets but the held-out ones (the demo folder, the generated chunking set, the gates fixtures and the names tuning set, 71 documents) was read, described and cut by 0.4.1 and by 0.4.2, with the default settings and no OCR. Every line of every document keeps its id, text and status. 67 documents give the same metadata and the same chunks (ids, `text` and `embedding_text`). Four of the names tuning set change:
  - In `cuad-sponsorship-11.pdf` 6 of 8 definitions are shorter. 0.4.1 made 59 chunks under 58 ids, and 0.4.2 makes 57 under 57: seven definition chunks under six ids go and five come. "Intellectual Property Rights" keeps its id, `text` and `embedding_text`, and its `part_of` goes from `1/2` to `""`.
  - In `cuad-reseller-11.pdf` 7 of 9 definitions lose the number of the next clause (`1.2.`), and so do their 7 chunks, which get new ids.
  - In `cuad-ip-11.pdf` "Patents" loses a `2`: 1 definition of 21 and 1 chunk.
  - `cuad-supply-11.pdf` is read otherwise: its seven tables are text. Every line keeps its id and text, and its 22 chunks (7 table chunks, 7 table summaries and 8 text chunks) are now 14 text chunks, all with new ids.

  No other value of `metadata.json` changes, and every other chunk keeps its id, `text` and `embedding_text`. `tests/golden/chunks-0.4.1.json` records what 0.4.1 read, described and cut from these documents, and `tests/test_chunking_v2.py` holds 0.4.2 to it.
- **The upgrade.** A folder of six files (`cuad-sponsorship-11.pdf`, `cuad-ip-11.pdf`, `cuad-reseller-11.pdf` and `cuad-supply-11.pdf` of the names tuning set, `contract.docx` and `essay.md` of the generated set) indexed by 0.4.1 and then by 0.4.2, with no OCR and the names stage off, reads the four PDFs again and neither other file. It lists 6 files in `changed`, 27 chunks in `chunks_added` and 36 in `chunks_removed` (the definition chunks that moved and every chunk of `cuad-supply-11.pdf`), and 208 in `chunks_changed`. All 208 keep their `text` and `embedding_text`; their metadata differs in `schema_version`, and one in `part_of`. Three of the PDFs read again give the same `document.json` but for its stamps (`schema_version`, the engine's `version` and `created_at`), and `cuad-supply-11.pdf` loses its seven tables. In `metadata.json`, 14 definitions have a shorter `text` and new `line_ids`, and so do the `line_ids` of their 14 `glossary` entries.
- **PDF tables.** 471 CUAD contracts from outside the held-out sets and five irs.gov PDFs were read with no OCR before and after the change (`references/results/2026-12-03-pdf-tables.md`). On the contracts, table lines fell from 49,532 of 299,223 (16.6%) to 4,969 (1.7%), contracts with more than half their lines in tables from 73 to 0, tables from 2,909 to 1,068 and contracts that need review from 186 to 131: 55 went from review to ok and none the other way. Every table with text side by side in twelve contracts chosen for their real tables is kept. Of CUAD's party names that occur on a line, 110 in 50 contracts stood only on table lines, where no rule could back them; none do now. Form W-4 is unchanged; Form 1040 keeps its table lines (66.9%) but its 17 tables become 12, as five one-column boxes that hold none of its lines go; and three IRS publications lose one-column boxes and two blank worksheets.
- **Retrieval.** The generated chunking set scores as before (`references/results/2026-11-27-chunking-generated.md`): for the 0.4 chunker 44 (72%) in the top 1, 57 (93%) in the top 3, 60 (98%) in the top 10, MRR 0.830, 86 chunks, and `evaluate --chunking` writes the same `chunking.md` and `chunking.json` as 0.4.1, byte for byte. The held-out public set was not scored again.
- **Names.** The tuning set and the development set of the 0.4.1 entry were named again by 0.4.2, with the pinned model and the limit of 31 seconds. 0.4.2 reads the one-column PDF tables of 0.4.1 as text, so more lines of contract prose are accepted and a rule can back the names on them. The tuning set was scored by `evaluate --names`, which asks the model for every document. On the development set every PDF was read again, the model was asked again only for a document whose input changed, and every other document's kept answer went through the 0.4.2 rules. Each count is right / wrong / labelled, with the coverage.
  - The tuning set (commit bcf54bf; `references/results/2026-12-04-names-tuning.md`): issuer 7 / 0 / 23 (30.4%), proposals 1 right and 24 wrong; parties 30 / 0 / 45 (66.7%), proposals 2 right and 9 wrong; 5 names dropped as not in the text; seconds, for 46 documents: median 4.05, 95th percentile 8.40, maximum 14.12. All as at 0.4.1 but one party proposal: `cuad-supply-11.pdf`, now read as text, gets a new answer that no longer proposes a party it proposed before. The seconds are wall-clock time and vary from run to run; 45 of the 46 documents asked read the same input as at 0.4.1, where the median was 5.30 seconds (95th percentile 10.42, maximum 19.29).
  - The whole development set, 0.4.2: parties 244 / 0 / 475 (51.4%), issuer 1 / 0 / 1,172 (0.1%). At 0.4.1: parties 206 / 0 / 475 (43.4%), issuer 1 / 0 / 1,172 (0.1%). On its fitting half, each party gained stands in a contract that 0.4.1 read mostly as PDF table lines, and no party is lost.
  - Wrong values: none on either set. Before the guards, the 0.4.2 reading gave the whole development set parties 244 / 2 / 475: the two wrong values of the remarketing agreement under Fixed, 'Lehman Brothers Inc.' and 'Banc of America Securities LLC'. Its own parties, Reinsurance Group of America, RGA Capital Trust I and Barclays, are still missed: the model's new answer gives only those two names. The guards remove both wrong values, add none and cost no right value, on the tuning set and on the development set, and they change no model input. A guard was to be adopted only if it removed the wrong value it was made for and added none, and the two together could cost at most 2 right values over the tuning set and the development set. They were made on the tuning set and the fitting half; the checking half was only scored.
  - The held-out sets were not scored again.

### Known limits

- **A definition still runs on where the finder reads no sentence end:** after an abbreviation before a figure (`... from Acme Inc. 2.4 “Marks” means`, where an address, `Newegg Inc. 17560 Rowland Street`, is why the stop is not an end), before a lower-case word, or over a semicolon (`... the logos; 2.4 “Marks” means`). Its chunk still stops before the sentence in which the paragraph's next definition begins, as the chunker reads sentences.
- **A full stop after an abbreviation before a capital still ends a definition,** as before: `“Landlord” means Mr. John Smith.` is `“Landlord” means Mr.`. Only a stop before a figure is checked for an abbreviation.
- **A plain `Term means …` after a clause number inside a paragraph is not found** (`... the sum. 2.4 Tax means a levy.`). A quoted term is: `2.4 “Tax” means a levy.`.
- **Definitions that begin in one sentence share every piece,** each piece listing all their terms, even a piece that holds the run-on of one of them alone.
- **A file's `confirm` entry holds every proposal of the file, and nothing else.** Take out any name you do not want confirmed before you paste it. A name an entry in `ragnaroq.toml` already confirms is no longer a proposal, so it is not in the folder's entry: a file that already has an entry takes the new names into that entry, because pasting the folder's entry beside it repeats the path and stops the run, with a message that names both lines.
- **What counts as a PDF table.** A real one-column ruled list, a real table that pdfplumber finds only as one column, and a blank worksheet whose rows hold one instruction sentence each are read as text, not as tables. A numbered clause set as two cells side by side (the number, then its text) stays a table, and so does prose in a grid in a script written without spaces between words (Chinese, Japanese). The change only drops tables: a table that pdfplumber does not find is still not found.
- **The upgrade reads every PDF again,** even one whose ruled boxes are read as before: with OCR engines installed it cross-checks every text-layer page again, and with the names stage on it asks the model again for each PDF. Carrying a stored reading over with the new rule would save that; it is not done.
- **An interrupted upgrade reads the PDFs again.** Until a run ends the manifest keeps each PDF's old reading key, so a PDF read again before the stop is read once more by the next run, which also lists every chunk again.
- **A role definition that names a document is caught only in the shape above.** These still back the name as a party when the model's answer gives it as one: a term in single quotes ("Gamma plc (the 'Original Agreement')"), a bracket that goes on after the term ('(the "Original Agreement", as amended)'), a term given by "hereinafter" with no bracket ('Gamma plc, hereinafter the "Original Agreement"') and a document word outside the two lists ('(the "Original Policy")'). The other way, a party whose own role term ends in one of the words loses its definition: 'Gamma Health Plan (the "Plan")' stays a proposal unless another rule backs it.
- **The buyers in an earlier deal are caught only as a list in that shape.** These are still backed as parties when the answer gives them: a single buyer ('sold the shares to Gamma plc (the "Purchaser") pursuant to the Share Purchase Agreement'), by choice, since a document made under an earlier agreement names its own party in the same words; a list defined by a term that is no plural in "s" ('(the "Underwriter")'); "pursuant to that certain …"; a descriptor between the last name and its bracket ('… and Gamma plc, a Delaware corporation (the "Underwriters") pursuant to the …') or after an earlier name of the list ('to Delta Inc, a Delaware corporation, and Gamma plc (the "Underwriters") pursuant to the …'); a role given by "hereinafter" with no bracket ('hereinafter the "Underwriters", pursuant to the …'); a deal under another document in other words ('under the Underwriting Agreement'); and a list whose "to" stands more than 200 characters before its last name, as only those 200 characters are read for the list. In a paragraph set all in capitals every word starts with a capital, so a descriptor there does not end the list: 'TO DELTA INC, A DELAWARE CORPORATION, AND GAMMA PLC (THE "UNDERWRITERS") PURSUANT TO THE …' is caught.
- **A list that a document itself names in that shape loses its last name.** Unless the clause before "to" holds "hereby", 'This Warrant is issued to Delta Inc and Gamma plc (the "Holders") pursuant to the Purchase Agreement' leaves Gamma plc a proposal unless another rule backs it. A single name that holds "and" counts as a list: 'sold to Blue Cross and Blue Shield Association (the "Plans") pursuant to the …' loses it the same way.
- **`BACKING_VERSION` is bumped by hand.** A test fails on any edit of `places.py`, `names.py`, `namer.py` or `stage.py`, or of a constant of the places and backing rules, so whoever edits them pins them again beside both stamps and decides whether to bump one. It does not cover the modules those files use: `describe.py` and `paragraphs.py`, which `names.py` and `places.py` use to ground and back names and to find places, and `chunking/sentences.py` with `chunking/marks.py`, which `places.py` uses to cut the sentences the model reads. An edit there that changes what a rule backs or what the model reads gives no such reminder, and an index would keep names made under the old rules.
- From 0.4.1: every other limit of the 0.4.1 entry below still holds, but two that this release fixes: two chunks can no longer share an id, and a file's names are pasted under `[confirm]` as one entry. A third is narrower: a page of prose is no longer read as a one-column PDF table, so a rule can back the names on it, though a name on a line still read as a table is still never backed.

## 0.4.1 — 3 December 2026

Issuer and parties, read by a local model and backed by rules. An optional stage reads the few places where a document names who issued it and who its parties are, with a small pinned model on a CPU. Rules check every name the model gives. Only names that a rule backs, on accepted lines, reach two new filter keys on every chunk. Nothing is read again: a 0.4.0 index is upgraded in place, and no chunk needs a new embedding. Reading, chunking and the PDF numbers are unchanged.

### Added

- **Two chunk keys, `issuer` and `parties`.** Every chunk has both. They are lists of strings, the same on every chunk of a document: the names of the bodies that issued it and of the parties it is made between, each under the name of its group in the folder. A list holds at most 50 values, and an empty one is `[""]`, as for the other list keys. Without the stage both are `[""]`.
- **The names stage, `--semantic`,** for `ragnaroq index` and `ragnaroq convert`. It is off by default. It reads the stored `document.json`, never the original file, and never runs OCR or cuts chunks again.
  - **Places.** Rules pick up to five kinds of place, each a run of whole lines or sentences: `opening` (12 lines, 1,000 characters), `issued-by` sentences (3), `between` sentences on the first three pages or in the first fifth (3), bracketed role definitions such as `Acme Ltd (the "Contractor")` (10, a new rule) and `signature` (15 lines, 1,000 characters). The lines each place took are recorded.
  - **The model.** It reads the places in document order, each under a marker, at most 4,000 characters a document; a document with no place gets no call. It has a fixed prompt and three fixed examples about invented organisations, and answers with JSON of exactly the shape `{"issuer": [...], "parties": [...]}`, which may stand in one fenced `json` block. Anything else, or more than 10 names in a list, gives no names and the flag `names.unreadable`. Decoding is greedy, with at most 200 new tokens.
  - **Exact quotes.** A name counts only where it stands as written, case and punctuation included, in a passage the model read; only runs of whitespace are forgiven. A party is also found in the text's own spelling when that differs only in letter case or in how a quote mark or apostrophe is written; an issuer is not. A reply name is first cleaned, and must look like a name: a role word, a document's title or type, a name with a trade-name marker or a word of punctuation alone ("Acme Ltd / Beta Inc."), a cue at its start and a description after a comma are dropped. A role term ("the Contractor") becomes its defined name only when the model also gives that name; otherwise the defined name is a proposal.
  - **The party test.** A document makes parties only when its parties executed it: it shows an execution block (a line that starts with a cue such as "By:", "Name:", "/s/", "IN WITNESS WHEREOF" or "Accepted and agreed", or ends in a mark such as "(Seal)"), and a formation sentence ("This Agreement is made between …", "SUPPLY AGREEMENT dated … by and between …") or a contract title on an opening line ("AGENCY AGREEMENT", "Exhibit 10.65") names them. A sentence about an agreement between others forms nothing ("Under the Settlement Agreement between …", "Approval of the … Compact Amendment Between …"). A notice, a guidance document and an unsigned contract make no parties. One document has one role by rule: no rule backs an issuer in a document that makes parties, or a party in one that does not.
  - **A backing rule for each role.** The rule that backed a value is in its `backed_by`.
    - `issuer.letterhead`: a name at the start of an opening line, or after "From:", with at most a short address or contact part after it. The name ends like an organisation's name. The rule works only in a document with no formation sentence and no contract title.
    - `issuer.issued-by`: a name right after "Issued by", "Published by", "Prepared by", "By order of" or "On behalf of" at the start of its sentence.
    - `issuer.signature`: a name that ends like an organisation's, on a line of its own in the signature, or after "For" or "On behalf of".
    - The last two work only in a document with no between place, no role definition, no formation sentence and no contract title.
    - `party.between`: one of the things a formation sentence joins after "between", "among" or "amongst"; a whole line of a cover block; or a name after "Party A:".
    - `party.definition`: a role definition's name, or a whole name followed by its own role definition after a short "a …" descriptor. Not in a recital, and not right after "of".
    - `party.signature`: a name after "For and on behalf of", or alone on the line above "By:" or "Name:".
  - **People.** A person who signs for a party (a name after "By:" or "Name:" in a signature) is a proposal, never a party. No party rule backs a person who acts for a party either: a name after "represented by", "by its" or a like cue in its part of the clause, or one followed by ", acting on behalf of" or a listed title and "of" ("Mr. R. Kumar, Managing Director of Kumar Textiles Ltd"). A person the document makes a party, such as an employee, can still be one.
  - **Proposals.** A name the text gives whose role no rule backs, or that stands on a flagged or blocked line, is a proposal with a plain reason (`no rule backs issuer: the name follows "under the authority of"`, `signs for a party`, `a party of this contract`, `named only by its role term`, `line flagged`). It never reaches a chunk.
  - **Flags.** `names.unquoted`, `names.unreadable`, `names.timeout`, `names.failed` and `names.budget` say what happened. They only inform and never change a file's status.
  - **Four more flags.** `--semantic-models DIR` and `--semantic-download` find and fetch the model's files, `--semantic-seconds` limits one document (default 31 seconds) and `--semantic-budget` limits the whole run. The one-time load of the model is not counted in a document's seconds.
- **`ragnaroq[semantic]`,** an extra with PyTorch and transformers in the ranges of `ragnaroq[vlm]`. The core install does not change. The model is Qwen3-1.7B (`Qwen/Qwen3-1.7B` at revision `70d244cc86cc`, Apache-2.0, loaded in bfloat16, recipe `names-1`), about 4.1 GB of files, pinned to one revision and checked against SHA-256 sums before loading; safetensors only, no code from its repository run, offline once fetched. Only `--semantic-download` uses the network.
- **`names.json`,** in each file's folder (beside `document.json` for `convert`): the model's raw reply, the model, the SHA-256 of what it read, the time limit and the seconds it took. It is keyed by the file's content, its reading, the model and `NAMES_VERSION`, so the same key never asks the model again. Turning the stage off keeps it. A timeout is kept with its limit and asked again only under a longer one; a failure and a document the budget skipped are asked again on the next run.
- **Names in `metadata.json`.** A document's entry gains `issuers`, `parties` (each grounded, with `backed_by` and the model), `proposed` (with role and reason), `aliases` (acronyms the document spells out beside its names) and `places`. The folder's file gains `names` (every group once, with its name, roles, variants and documents) and `proposals` (every proposal, with its group, reason, citation and a line to paste under `[confirm]` for it). The line works only when the name stands on an accepted line, so not for a `line flagged` or `line blocked` proposal whose name stands on no accepted line. A name's `value` is `""` in the document's own `metadata.json`; in the folder's `documents` it is the name of its group, the value its chunks carry.
- **Grouping across the folder.** Names that differ only in case and punctuation, or in a legal suffix and its abbreviation (Ltd and Limited, Inc and Incorporated, Co and Company, Corp and Corporation, Pvt and Private), are one group. So are an acronym and a full name that a document of the folder spells out together, when the acronym's letters are the full name's initials and both are already confirmed values. A group's name is its `[names]` key, else its longest variant that is not an acronym. Groups and their names come from confirmed values and `[names]` only; a proposal never renames or merges one.
- **Three `ragnaroq.toml` tables.** `[names]` gives a group's name and its variants, and is applied first. Its spellings are compared as grouping compares them, with case, punctuation and the short form of a legal suffix set aside (Ltd and Limited fold together, Ltd and Inc do not), so it can join groups but cannot split names that fold together; two entries whose spellings fold together are an error that names both lines. `[confirm]` puts a quoted name on one file's chunks (`backed_by` `ragnaroq.toml`); a value with no quote on an accepted line is reported with its line and ignored. A file takes one entry, with all its names. `[reject]` takes a name off one file, written as the document writes it. Both take exact paths, not patterns: a path that holds brackets, `*` or `?` is written as it is, and a key that names no file of the run is reported with its line and not applied. A mistake names its line, and editing a table only relabels chunks. With the stage off the three tables are not applied, and a run says so once.
- **`ragnaroq evaluate --names`** (`ragnaroq evaluate FOLDER --names LABELS --out DIR`) names a private copy of the folder and scores the values on its chunks against hand-written labels, one JSON line a document, each entity with an id and every spelling. A value is right only in a spelling the labels list for an entity of that document and role; a wrong merge is wrong; proposals are scored apart and never count towards the values on chunks or coverage. It reports right and wrong values, coverage, proposals, names dropped as unquoted and the model's seconds (median, 95th percentile and maximum), in `names.md` and `names.json`, scored with `--trust-native`. It exits 1 when any value on a chunk is wrong or a labelled file was not read.
- **Reference sets for names,** in `references/names/`: a tuning set of 20 generated documents and 28 real ones (CUAD contracts, irs.gov documents and Federal Register notices), and two held-out sets, A and B, labelled by hand before any rule existed. CUAD files keep their CC BY 4.0 attribution. `references/names/README.md` records how the labels were written, every tuning round and every known limit, and the reports are in `references/results/`.

### Changed

- **Format versions are `0.4.1`:** the `document.json` schema, the chunk format, the metadata format and the manifest. `document.json` itself gains nothing; a 0.1 to 0.4.0 one still loads and is restamped `0.4.1`. A 0.4.0 index is upgraded in place: no file is read again, no OCR runs and no chunk is cut again. README has an "Upgrading from 0.4.0" section.
- **Chunks have 33 metadata keys,** two more than in 0.4.0: `issuer` and `parties`, after `terms`. A chunk's id, `text` and `embedding_text` never change because of names, so a store updates the payload and embeds nothing again. `docs/vector-databases.md` shows a payload-only update for each store.
- **`changes.json` lists relabelled chunks.** A chunk whose `issuer` or `parties` changed is in `chunks_changed`, though its file did not change: after a new file renames a group, an edit of `[names]`, `[confirm]` or `[reject]`, or the stage turned on or off. Only those two keys are rewritten. The upgrade from 0.4.0 lists every chunk once, because every chunk gains the two keys. If that run is interrupted, the next run lists every chunk again, since the manifest stays `0.4.0` until a run ends.
- **`ragnaroq.toml` holds four tables:** `[chunking]`, `[names]`, `[confirm]` and `[reject]`. Any other table or top-level key is still an error that names its line.

### Measured

**The gate.** Zero wrong values on chunks, for issuer and parties alike, and at least half the labelled parties covered, on a held-out set scored once with the frozen code. Issuer coverage is reported, with no floor. The design asked for half of each. The gate was set on 30 November 2026, after the tuning set showed that most issuers are named only where these rules do not look, such as a Federal Register notice's `AGENCY:` field or the subject of "the IRS published". The model was chosen on the tuning set alone, among the candidates with a peak of at most 6 GiB of resident memory, zero wrong values and at least half the parties: the highest parties coverage, then the higher issuer coverage, then the lower median seconds.

Each count below is right / wrong / labelled, with the coverage. Seconds are for each document the model was asked, on the build machine.

- **Held-out set A failed.** Scored once at the rules frozen after tuning round 5 (commit 33bc869; `references/results/2026-11-30-names-heldout-a.md`):
  - issuer 0 / 0 / 26 (0%), proposals 1 right and 27 wrong;
  - parties 14 / 2 / 40 (35%), proposals 17 right and 2 wrong;
  - 8 names the model gave were not in the text it read, and were dropped;
  - seconds, for 31 documents: median 6.65, 95th percentile 10.25, maximum 14.61. Set A was scored before the one-time load of the model was taken out of the clock, so the seconds of the first document asked include the load.

  Two wrong parties and 35% coverage fail the gate. The two wrong values were people named in a party clause as directors of the companies that are the parties. The model was not the main limit: it gave 17 of the 26 missed parties right, and no rule backed them, so they stayed proposals. The party test refused real preambles (15 of the 26 missed): "by and among", a preamble glued after other text, a letter agreement, and parties in a list or a cover block. Smaller causes lost 9: a quote that differs from the text in an apostrophe or a space, flagged lines, a role word or both sides given as issuers, and a trade-name marker. No issuer was backed: 11 notices had no place to read, their agency standing only in the `AGENCY:` field, and on the irs.gov documents the model gave the prompt's example issuer, which the text does not hold, so it was dropped.
- **Why set B was needed.** A fix tuned on set A would make A's score an estimate of nothing. Set B was drawn from the same sources and labelled before any rule existed, and kept unread for this one case. The causes were fixed without tuning on set A's text: on the tuning set and on the fitting half of a development set of real documents from outside every reference set (tuning round 6). The rules were frozen, checked once on the development set's other half, and set B was scored once.
- **Held-out set B passed.** Scored once at the rules frozen after round 6 and its one guard (commit 4f6ffe6; `references/results/2026-12-03-names-heldout-b.md`):
  - issuer 0 / 0 / 27 (0%), proposals 2 right and 24 wrong;
  - parties 23 / 0 / 40 (57.5%), proposals 10 right and 4 wrong;
  - 7 names dropped as not in the text;
  - seconds, for 33 documents: median 7.01, 95th percentile 11.78, maximum 12.01.

  No wrong value and 57.5% of the parties: the gate passes.
- **The tuning set, at the same rules** (commit 3010de7; `references/results/2026-12-03-names-tuning.md`; `2026-11-30-names-tuning.md` is the tuning set at the rules of round 5, kept as history):
  - issuer 7 / 0 / 23 (30.4%), proposals 1 right and 24 wrong;
  - parties 30 / 0 / 45 (66.7%), proposals 3 right and 9 wrong;
  - 5 names dropped as not in the text;
  - seconds, for 46 documents: median 5.30, 95th percentile 10.42, maximum 19.29.
- **Set A under the final rules,** re-backed from the model's kept replies without asking it again: parties 22 / 0 / 40 (55%), issuer 0 / 0 / 26. This only checks that the fix holds on the documents that showed the causes. It is not an independent estimate, since set A's diagnosis shaped the fix.
- **The development set:** 1,202 real documents from outside every reference set (160 CUAD contracts, 921 Federal Register notices and 121 irs.gov documents), labelled by people who designed no rule, and split, before the fix was designed, into a fitting half (787 documents) and a checking half (415). The model read each document once; every score below replays its kept replies through the rules.
  - Fitting half, at the rules of round 5: parties 45 / 27 / 346 (13.0%), issuer 1 / 18 / 755 (0.1%).
  - Fitting half, at the final rules: parties 138 / 0 / 346 (39.9%), issuer 1 / 0 / 755 (0.1%).
  - Checking half, scored once at the frozen rules: parties 68 / 1 / 129 (52.7%), issuer 0 / 0 / 417. Its one wrong party, a group named in a person's descriptor ('as a member of the Y Group (the "Y Designee")'), led to one narrow guard: a role definition backs no name right after "of", or "of" and an article. After the guard: parties 68 / 0 / 129 (52.7%), issuer 0 / 0 / 417, and the fitting half and the tuning set score as before. The checking half is no longer an untouched estimate, since its one wrong value shaped the guard.
  - The whole development set, after the guard: parties 206 / 0 / 475 (43.4%), issuer 1 / 0 / 1,172.

  The documents and their labels are kept outside this repository; `references/names/README.md` gives their sources.
- **The model.** Qwen3-1.7B (`Qwen/Qwen3-1.7B` at revision `70d244cc86cc`, bfloat16, recipe `names-1`), chosen over Qwen3-0.6B by the bake-off on the tuning set: at the rules of round 5 both had zero wrong values, and Qwen3-1.7B covered more (issuer 30.4% against 21.7%, parties 57.8% against 46.7%). On the build machine (4 CPUs, 15.7 GiB of RAM, no GPU) its peak resident memory was 4.50 GiB in that bake-off (4.50 to 4.78 GiB over the six bake-off runs). The per-document limit of 31 seconds is three times its 95th percentile there (10.33 seconds), rounded up.

### Known limits

The rules prefer losing a right name to letting a wrong one through. `references/names/README.md`, "Known limits", has each limit with its examples and, where it was measured, its rate. "The fitting half" is the fitting half of the development set above: 111 real CUAD contracts, 600 Federal Register notices and 76 irs.gov documents. A name the model gives that the text holds, in a name's shape, but that no rule backs or that stands on a flagged or blocked line, stays a proposal in `metadata.json`. Other lost names leave no proposal, such as a name the model does not give, or gives in a spelling the text does not hold or in a shape the rules drop. `[confirm]` can give any of them when it stands on an accepted line in a place the stage read.

Names that are missed:

- **Names given only outside the places are missed.** The stage reads the opening, the issued-by sentences, the between sentences, the role definitions and the signature, and nothing else.
- **Issuers named only where no rule reads:** a Federal Register notice's `AGENCY:` field, or the subject of a sentence ("the IRS published"). On the fitting half, the model's reply held no usable issuer for 716 of the 754 issuers missed. Issuer coverage has no floor for this reason.
- **An unsigned contract makes no parties:** a draft, a form or an exhibit filed unsigned. Every real contract of the fitting half and of the tuning set is signed.
- **A signed contract that nothing names makes no parties.** It needs a formation sentence or a contract title on an opening line. An untitled preamble that says "made by X and Y", or "among" with no issuing cue, the UK form "PARTIES (1) … (2) …" under no title line, and a guaranty (its title is no contract word) make none.
- **A preamble that forms nothing** backs its names only through their own role definitions, a cover block, a party label or a signature block. This happens when the contract makes parties through its title line alone, when the preamble is glued after a legend or a subtitle, split in two sentences or cut across passages, or when the title test refuses it. The test refuses a title that starts with "The" or a word such as "Section", has "of" before its document word, has a field label before "between", or has a comma, a semicolon or a lower-case word before its document word. A sentence with "among" and no "between" forms nothing unless it holds an issuing cue, so "This Agreement is made by and among Acme Ltd, Beta Corp and Gamma plc" backs none of them, and a party with no definition of its own stays a proposal. On 400 real CUAD contracts at the rules of round 5, the field-label, comma and first-word refusals removed 7 of 339 formation sentences, left 3 contracts with no parties and lost 2 right parties.
- **A sentence that names the parties without forming the document** ("Reference is hereby made to that certain … Agreement … between …"), and a letter whose only sentence naming both sides is its "Re:" line.
- **A party defined right after "of"** ('in favour of Delta Bank plc (the "Lender")', 'on behalf of the Acme Growth Fund (the "Fund")'), whose definition backs nothing, by the guard above. No name the model gave on the fitting half or the tuning set is lost this way, but two labelled parties there would be if the model gave them in their definition's spelling.
- **Names the rules cannot place.** On the fitting half, 32 right names in the reply have no backing rule: names at the head of a letter, address or signature-heading line, or after other words. So is a name wrapped at a line break just before a dotted legal suffix ("HMM Co.,\nLtd."), a line above two signature blocks side by side that is not exactly two of the reply's names, a definition with a long or odd descriptor ("organized under the laws of …", or a bracket inside it), and a cover block or party label in another layout ("Party One:", a name with its address on the same line).
- **A name on a flagged line.** No flagged line backs a value. Native text the reader takes for a table, mostly page-border boxes around prose, holds 33 right party names of the fitting half. An exception for such lines gained up to 33 parties there and put 8 wrong values on invented documents with tables, so it was not adopted. Names from a text-layer PDF reach chunks only when its lines are accepted: cross-checked by OCR, or under `--trust-native`. Lines read as a PDF table are never accepted, even under `--trust-native`, so neither a rule nor `[confirm]` can give these names.
- **A party the model gives only as the issuer** (14 on the fitting half), since the reply's issuer is not tried as a party. Its line for `[confirm]` says `issuer`; write the name under `parties` to confirm it as a party.
- **An issuer in a document with a between sentence, a role definition, a formation sentence or a contract title.** No issuing cue and no signature line backs it there, so "Issued by Ashworth District Council." is lost in a notice that also says "closed between 6 January and 28 February". A contract has an issuer only through `[confirm]`, even one a party issued on its own letterhead.
- **An issuing cue after other words of its sentence** ("This notice is issued by X", "guidance issued by the Department of the Treasury") backs nothing. On the fitting half that shape stands in 15 documents and backed no right issuer.
- **A letterhead or signature issuer that does not end like an organisation's name** stays a proposal ("ACME HOLDINGS", "HM Revenue & Customs", "Department of the Treasury", "Kessler Maschinenbau GmbH & Co. KG"). The list of organisation words is English. A letterhead line that goes on in lower-case prose or ends in "of", "and", "the" or "&" backs nothing either.
- **Real names of shapes the rules drop:** a name that starts or ends with a document word ("Agreement", "Notice"), holds a trade-name marker ("Acme Ltd d/b/a Acme Foods", "Formerly Yours Bakery"; 4 right parties of the fitting half), starts with an all lower-case word ("bebe stores, inc."), holds a mark other than "&" or a dash ("Smith + Jones LLP"), or is made only of role words. So is a name whose first word is a cue ("From", "To", "By", "Name", "Title" or "Signed") or that starts with an issuing cue ("Issued by", "On behalf of" and the like): "From You Flowers, LLC", "Title Resources Guaranty Company" and "To Go Brands Inc." are dropped before the text is searched, with no value, no proposal and no count in `names.unquoted`, unless the model gives only the role term a definition gives such a name: then the defined name is still a proposal (`named only by its role term`). `[confirm]` can still give such a name when it stands on an accepted line in a place the stage read.
- **An issuer quoted in another letter case or quote mark** than the text is dropped; only a party is found in the text's own spelling.

Wrong values that can still reach chunks:

- **A letterhead as the issuer of a document that names no parties.** A company name alone on an opening line is backed as the issuer when the reply gives it so, in a document with neither a formation sentence nor a contract title: a "Re:" letter agreement or amendment with no title line, a bank's consent, a signed guaranty. An invented guaranty put its guarantor on every chunk as the issuer, and lost its lender, a party. None of the 111 real CUAD contracts of the fitting half has such a shape.
- **A signed notice or guidance document that holds or reprints an agreement.** With an execution line and a formation sentence or a contract title, its quoted agreement makes parties: a notice signed "By: Clerk of the Board" that holds "This Settlement Agreement between Riverton County … and Lakeside Water District …", a revenue procedure that prints a model closing agreement over a blank "By:" line, guidance with a sample agreement's names. No Federal Register notice or irs.gov document of the fitting half has an execution line.
- **A definition that describes another agreement** ("“Agency Agreement” means that certain … by and between X and Y"), when the reply gives those names as parties. About 16 of 400 real CUAD contracts hold one; the model named only each contract's own parties on 14 of them, with no wrong value.
- **A person with a title the rules do not list** ("Wang Lei, General Manager of Delta Trading Co., Ltd.", "Jane Roe, Managing Member of Delta LLC", "John Smith (Director)") is backed as a party when the reply gives the person as one.
- **A role definition of a company that is not a party:** an insurer, an agent or a firm of solicitors defined in the contract, a guarantor outside the party clause, or a company tied to a party in other words than "of" ('whose parent company is Gamma plc ("Gamma")'). Only invented documents show these.
- **Two columns read as one line.** A between span can run on into the next column, and back its first words when the reply gives them.
- **A first line that sets two bodies side by side** ("Department of the Treasury Internal Revenue Service") is backed whole as one issuer. The model gave it on an invented notice; none of the 76 irs.gov documents of the fitting half opens this way.
- **Letterhead shapes seen with the smaller candidate model only:** a department and its company in one "From:" field ("Group Legal, Halden Group plc"), or a letter's addressee ("Cascade Labs LLC"), is backed as the issuer when a reply gives it.
- **Shapes left from before tuning.** Each of these is backed when the reply gives it:
  - two names that a reply runs together with clean edges ("Acme Ltd and Beta Corp"), backed whole;
  - a name mentioned inside a between span that is not one of the things it joins;
  - place words of an address in a between span ("England" in "between Acme Ltd, of London, England, and Beta Corp");
  - the rest of a name that starts with "The" ("Hartford" of "The Hartford");
  - the first line of a letterhead or signature name that wraps onto a second line;
  - a heading given as the issuer that ends in an organisation word ("Taxpayer Services");
  - a role definition's name as the scan cut or glued it ("Agreed Gamma Ltd").

Confirming, rejecting and loading:

- **`[confirm]` cannot give a name that stands only on flagged or blocked lines.** A value needs an occurrence on an accepted line in a place the stage read. So the line that the folder's `proposals` gives for a `line flagged` or `line blocked` proposal is refused, with a note, unless the name also stands on an accepted line.
- **Each proposal's line for `[confirm]` is a whole entry for its file.** Two of them for one file repeat its path, a TOML error that stops the run before any file is read. Merge the names into one entry: `"contracts/acme.docx" = { parties = ["Acme Ltd", "Beta Corp"] }`.
- **`[reject]` matches a name only as the document writes it:** the `text` of the value or proposal in `metadata.json`, case included, with only runs of whitespace forgiven. The group name on the chunks can be spelt otherwise (another document's longer variant, a `[names]` key, a legal suffix written out). A name that matches nothing is ignored without a note, unlike a `[confirm]` value.
- **A name's `value` in a document's own `metadata.json` is always `""`.** The name of its group, the value its chunks carry, is its `value` in the folder's `documents` and is in the folder's `names`.
- **Two chunks can share an id,** as in 0.4.0. A long definition cut in pieces whose last piece holds exactly the next definition's sentence gets that definition's id. The two chunks hold the same `text` and `embedding_text`; only their `terms` and `part_of` differ. One document of the names tuning set has such a pair, and `changes.json` lists its id once. A store that refuses a repeated id in one batch, such as Chroma, needs one chunk for each id: `docs/vector-databases.md` loads them that way.

The model and the run:

- **Gemma 4 E2B and Qwen3-4B were not compared.** They fit 8 GB of RAM only when quantised, and loading either with PyTorch alone needs 8 to 10 GB before it can be quantised; llama.cpp, the one CPU route around that, had no wheel for the build platform. SmolLM3-3B was left out because its chat template writes today's date into the prompt, so its answers would not repeat.
- **The model's choice, and its RAM and time on the build machine.** Qwen3-1.7B was chosen on the tuning set. On 4 CPUs, 15.7 GiB of RAM and no GPU it peaked at 4.50 GiB of resident memory, so an 8 GB laptop holds it with little room to spare, and a document took a median of 5.30 seconds (95th percentile 10.42, maximum 19.29) on the tuning set. A slower machine takes longer.
- **English only is measured.** Other languages are best-effort.
- **The cache is per machine.** `names.json` is keyed by the model's identity, which includes the PyTorch and transformers versions, and the same output for the same input holds on one machine with the same model files. Another machine may give another reply.
- **The time limit and the budget are wall-clock limits,** so on a slow or busy machine they can change which documents get names.
- **A document whose places hold no passage that fits the model's input is still sent.** The model is asked with an empty input, so no name it gives can be grounded, and the call takes its seconds. It takes every line over 1,000 characters, so there is no opening and no signature, and every issued-by, between or definition sentence over about 4,000.
- **An upgraded document keeps its metadata stamp.** After the upgrade of a 0.4.0 index, each document's own `metadata.json`, and its entry in the folder's `documents`, still says `0.4.0` until its file is read or cut into chunks again, even when the stage has added its names. The folder's `metadata.json`, the manifest and every chunk say `0.4.1`.
- **An interrupted first index run reads every file again.** A first run interrupted during the names pass reads every file again on the next run, as an interrupted first run did before: the manifest is written at the end. A later run, or the upgrade of a 0.4.0 index, does not.
- **`evaluate --names` is POSIX-only,** because it runs `index`. `ragnaroq index` stays POSIX-only; `ragnaroq convert` works anywhere.
- **`convert --semantic` reads no `ragnaroq.toml`,** so `[names]`, `[confirm]` and `[reject]` apply to `index` only, and its grouping is the one document's own.
- **The document's own type, its topics, its main date, other entities and the model's second opinion on the chunking plan** are not in 0.4.1. They come later.
- From 0.4.0: the limits of reading, metadata and chunking in the 0.4.0 entry below still hold.

## 0.4.0 — 29 November 2026

Metadata and chunking strategies, by rule. Every document is described in `metadata.json`, and that description chooses how the document is cut into chunks. No language model is involved: the rules are plain Python, offline and deterministic. The PDF engine and its numbers are unchanged.

### Added

- **`metadata.json`.** One for each document and one for a folder. A document's entry holds its title, `kind`, `dates`, `periods`, `amounts`, `references`, `files` (other files of the folder it names), `structure` (counts of headings, numbered paragraphs, provisos, explanations, question-answer pairs, definitions, tables, figures, slides and records), `length`, `scripts`, `trust` and the chunking choice. Every value is grounded: it carries the words as they stand in the line (`text`), a normalised `value`, the `line_ids` and citation it came from, and the lowest `status` of those lines. A value that cannot be normalised without guessing has `value` `""` (`05/01/2026` is one). Lines that are excluded never give a value. A list field holds at most 1,000 values; past that it is cut and the entry carries the flag `metadata.list-limit` naming the field.
  - **The folder's file**, `.ragnaroq/metadata.json`, holds a `catalogue` (every file with its title, kind and status), the `documents` (each entry), `links` (from a file to the file it names, and from a reference to a numbered instrument to the document whose title holds the same reference) and a `glossary` (every defined term, sorted by term, then path). Each file's own entry is also in `files/<file-id>/metadata.json`, with an empty `files` list (the names a document names are found at the end of the run, so they are in the folder's file only); a file that failed has no `metadata.json` of its own, and a stale one is removed. `ragnaroq convert` writes `metadata.json` beside `document.json`.
  - **`mentions.json`**, in each file's folder, lists the file names a document names. The folder's links are made from them at the end of every run, so a file that did not change is not read again for them.
  - `ragnaroq schema --metadata` prints the schema of one document's entry (`schemas/metadata.schema.json`): a per-file `metadata.json`, and each element of the folder file's `documents`. The folder's file as a whole has no schema.
- **Seven kinds and eight strategies, chosen by fixed rules.** A document's `kind` is `spreadsheet`, `slides`, `data`, `faq`, `numbered`, `sectioned` or `prose`. Its strategy is `single` (under 1,500 characters), `question-answer` (a `faq`), `numbered-paragraphs` (a `numbered` document), `sections` (a `sectioned` one), `table-rows` (a `spreadsheet`), `slides`, `records` (`data`) or `sentences` (the rest). A table in a document of any strategy is cut as `table-rows` cuts it. The rules and their thresholds are in the README and in `docs/chunking.md`.
- **`chunking-plan.json` and `chunking-plan.md`**, in `.ragnaroq/`: for every document, its strategy, its parameters, whether the rules or an override chose it, and the reasons, each naming the metadata value behind it. `convert` puts the plan in the document's `metadata.json`.
- **`ragnaroq.toml` overrides.** A file at the folder's root may name a strategy for a file or a pattern (`fnmatch` on the path from the root; the first match wins), and may set `max_chars` (200 to 4,000; default `chunk_chars`) and `min_chars` (0 to half of `max_chars`; default 200, or half of `max_chars` when that is less). Nothing else can be set. An unknown strategy or key, a value outside its limits, or any table or top-level key other than `[chunking]` (a misspelt `[chunkin]` is caught, with a hint) stops the run before any file is read, with a message that names the line; an unquoted pattern with a dot or a slash is told to be quoted. An empty file, or one of comments, has no overrides. Changing an override re-chunks the files it matches and no others.
- **`ragnaroq convert --strategy NAME`** cuts one file with the named strategy; the plan's reason reads `override: --strategy NAME`.
- **`ragnaroq evaluate --chunking`** (`ragnaroq evaluate FOLDER --chunking QUESTIONS --out DIR`) ranks the chunks of the folder with a built-in BM25 keyword search (k1 1.2, b 0.75) for each question of a JSON Lines file, and reports where the passage that answers it lands, for 0.4's chunks and for 0.3's on the same documents (0.3's chunker is kept inside the evaluation as the baseline): hits in the top 1, 3 and 10, the mean reciprocal rank, the mean chunk length and the number of chunks. It exits 1 when an answer is held whole by no 0.4 chunk, or when a file could not be read: a missing reader library or a corrupt file is named on stderr (with the `pip install 'ragnaroq[formats]'` hint where that helps), its questions count as missing, the printed JSON and `chunking.json` have an `unread` list and `chunking.md` a "Files not read" section. A folder that does not exist prints `{"error": "<path> is not a folder."}` and exits 1 without scoring, and a question with an empty question, path or answer is refused naming its line. The reference sets are in `references/chunking/`: ten generated documents with 61 questions (the set the rules were tuned on) and five public documents with 64 questions (held out).
- **New chunk keys.** Every chunk has 12 more metadata keys, the same on every chunk: `strategy`, `parent_id`, `parent_cite`, `heading_path`, `dates`, `date_first`, `date_last`, `periods`, `references`, `terms`, `scripts` and `part_of`. `dates`, `periods`, `references` and `terms` are lists of strings, the one change to the rule that every metadata value is a scalar, so a store can filter on them. A list holds at most 50 values, and an empty one is `[""]`, because Chroma refuses an empty list. Two new chunk kinds: `definition` (a defined term and its definition, whole sentences) and `summary` (a short description of a table: its sheet or caption, columns, rows and range). Every chunk has a parent (a section, numbered paragraph, question, table, slide or record) for small-to-big retrieval.
- **Chunks that do not cut a word or a sentence.** A paragraph is split between sentences, with the last sentence of the piece before repeated at the start of the next; a split numbered paragraph, answer or section repeats its number, question or heading instead. A sentence that holds a reference is not split. A piece under `min_chars` joins its neighbour. A heading with nothing under it is never a chunk alone, unless the document holds nothing else. A single sentence longer than the limit is cut at the last whitespace of any kind (a space, a no-break space, a tab, an ideographic space) and flagged `chunk.long-sentence`. A chunk that holds part of a line records `from_char` and `to_char` in its anchors.
- **The chunk text of a table labels each cell** with its header in `embedding_text` (`Sheet › Column: value`), while `text` stays the Markdown grid.

### Changed

- **Schema, chunk format, metadata format and manifest are `0.4.0`.** `document.json` gains `Line.level`, the heading level (1 the highest, 0 for a line that is not a heading). The readers of Word, HTML, Markdown, PowerPoint, JSON and XML set it. For a PDF it is worked out when the document is chunked, from the `font_size` of the lines marked as headings, so a PDF read by 0.3 gains levels without being read again. A 0.1 to 0.3 `document.json` still loads and is restamped `0.4.0`.
- **`CHUNKING_VERSION` is `1`.** A file's metadata, plan entry and chunks are a function of its `document.json`, `chunk_chars`, the override that applies to it and `CHUNKING_VERSION`; that is its chunking key in the manifest. Same folder and settings give byte-identical `metadata.json`, plan files and chunks.
- **The reading key no longer holds the package version or `chunk_chars`.** In 0.3 both did, so an upgrade, or a change of chunk size, read every file again, OCR included. Now it holds a reading version for each format, raised only when that format's reading changes. A change of `chunk_chars` or of an override re-chunks a file from its stored `document.json` without reading again.
- **Upgrading a 0.3 index reads no PDF, xlsx or csv again** when the settings are the same. The other formats are read again once, because their readers now set `Line.level`; they need no OCR unless they hold pictures with no alt text or caption, which are read by OCR again when engines are installed. Every chunk changes (new format, new keys, new strategies), so the first run's `changes.json` lists nearly every chunk and a vector store must embed the whole folder again; README has an "Upgrading from 0.3" section.
- **`changes.json`** also lists re-chunked chunks: a chunk that keeps its id in a file whose chunking changed is in `chunks_changed`; one whose cut changed has a new id, so the old id is in `chunks_removed` and the new one in `chunks_added`.
- **Chunks are cut by strategy.** A paragraph is no longer left whole however long it is, and a document's `kind` and `strategy` are in each chunk's metadata. A PDF table is still one chunk.
- **`ragnaroq.toml` errors name their line**, for a TOML syntax error as well as for a wrong key or value, and any table or top-level key other than `[chunking]` is an error: a file that also holds another tool's settings is refused.
- **`--chunk-chars` must be a whole number from 200 to 4,000**, the range of `max_chars` in `ragnaroq.toml`, and is refused before any file is read. A 0.3 command that passes a value outside it must change it. The library refuses `max_chars` and `chunk_chars` below 1.
- **Sentence ends** now include the Chinese, Japanese, Arabic and Urdu full stops and question marks (`。！？｡؟۔`), which need no space after them, also after a closing quote or bracket (`」』）`), and a `.` followed by a space and a letter without case (Hindi, Tamil, Hebrew, Thai) ends a sentence; a lower-case follower still does not. A sentence longer than the limit is cut at the last whitespace of any kind, not only an ordinary space, so a word is no longer cut at a no-break space, a tab or an ideographic space.
- **`convert --out PATH`** where `PATH` is an existing file prints the error JSON and exits 1, not a traceback. The message for a file of an unsupported format lists every accepted extension (`pdf`, `docx`, `xlsx`, `pptx`, `html`, `htm`, `xhtml`, `md`, `markdown`, `json`, `xml`, `csv`, `tsv`).
- **The sdist carries the tests**, their data (`tests/golden`, `tests/fixtures`), `docs/`, `references/`, `schemas/` and `CHANGELOG.md` (`MANIFEST.in`, about 1.3 MB), and its tests run from the unpacked archive. The test job and the release build job of CI time out at 30 minutes.
- **A table, PDF or not, is never cut by script.** Its chunks, and its summary chunk, list every script of its cells (`scripts` is `Deva+Latn` for a table in Hindi and English). Text is cut into runs by each line's dominant script, and a heading belongs to the run that follows it, so a heading-led chunk may name two scripts. A heading that trails the last run, because nothing follows it, joins that run, and that chunk may name two as well. A chunk cut from a line that holds two scripts names both, because a line is one run (see Known limits).
- **No strategy loses a heading-only section** (a heading with nothing under it before the next heading of the same or a higher level, a slide with only a title). It leads the next piece, or trails the last one when nothing follows.
- **Doubtful lines stay in chunks, as in 0.3**; blocked and excluded lines do not. Each chunk's `status` and `rules` say what it holds.

### Fixed

- **Amounts.** A word that ends in `rs` or another currency word no longer starts an amount: `years 5` and `users 100` are not rupees. The scale words `thousand`, `lakh`, `crore`, `million`, `billion` and `trillion`, the suffixes `k`, `m`, `mn`, `bn` and `cr`, and `lakh crore` are valued (`$3 M/yr` is 3,000,000, `$5 bn-plus` is 5,000,000,000). A letter scale set apart from the figure is not a scale before `&` or `_` and a letter or figure (`USD 20 M&A` is 20), a single `K` or `M` is not one before a hyphen and a figure or a capital (`$50 K-12` is 50, `$5 M-Pesa` is 5), and `mn`, `bn` and `cr` are not before a hyphen and a figure; `$10 M-led` keeps its scale, and so does `$50 K-pop`, which reads as 50,000. A currency word after a figure that already has one starts the next amount: `Rs 5 cr. Rs 6 cr.` is two amounts. A number of over 30 digits is not read as an amount or a percentage, so one odd file no longer stops an index run (the entry could not be read back).
- **References.** Dotted and hyphenated numbers stay whole: `section 3.2`, `section 80-IA`, `80IA(1)` and `Circular No. 3/2026-27` are one reference each, not their first digit. The `references` of chunks of documents with such references change.
- **Dates and periods.** A month, a day and a year with nothing between them (`May 15000`) is not a date. Only `H1` and `H2` are half-years (`H3`, `H4` are not periods). A calendar year (`2026`) has the value `2026-01-01/2026-12-31`; the `periods` values of chunks change.
- **No cut word beside a long anchor.** A question, heading or number is repeated on a later piece only when the room it leaves holds the widest word of the text and at least 12 characters; before, a long question or heading with a few characters of room was repeated on every piece and cut words in the answer under it, making hundreds of chunks from a few hundred bytes.
- **A failed file has no `metadata.json`**, and a stale one from an earlier run is removed when a file goes from `ok` to `failed`. The file worker no longer prints a traceback before the error JSON when a file is too big for `--page-memory-mb`.
- **Tests.** The tests that compare a large input with a small one take the fastest of three or more runs of each, with bounds that a linear implementation stays well under on a loaded machine. The word gate fails a cut inside any word, number or address (`1,200`, `e-mail`, `12.5`), a gate fails when any text of a document is in no chunk, and the two-runs gate runs in two interpreters with different hash seeds. The PDF reading golden compares numbers to two decimals.

### Measured

Questions were written by hand; a question counts as answered when a chunk of the right file holds the passage that answers it, whitespace aside. The same test is used for 0.3's chunks and 0.4's.

On the 61 questions of the generated documents, the set the rules were tuned on (`references/results/2026-11-27-chunking-generated.md`):

| Chunker | Top 1 | Top 3 | Top 10 | MRR | Mean chars | Chunks |
| --- | --- | --- | --- | --- | --- | --- |
| 0.3 | 40 (66%) | 51 (84%) | 58 (95%) | 0.764 | 429 | 117 |
| 0.4 | 44 (72%) | 57 (93%) | 60 (98%) | 0.830 | 614 | 86 |

On the 64 questions of the held-out public documents, scored once, after the rules were frozen (`references/results/2026-11-27-chunking-public.md`):

| Chunker | Top 1 | Top 3 | Top 10 | MRR | Mean chars | Chunks |
| --- | --- | --- | --- | --- | --- | --- |
| 0.3 | 38 (59%) | 51 (80%) | 58 (91%) | 0.701 | 609 | 484 |
| 0.4 | 43 (67%) | 53 (83%) | 60 (94%) | 0.760 | 580 | 541 |

The gate was that, on the held-out documents, 0.4's mean reciprocal rank and top-3 hits are at least 0.3's. It holds: MRR 0.760 against 0.701, and 53 questions in the top 3 against 51. The held-out score was taken once, and the questions were committed before the strategies were written. The PDF reading numbers do not move, because reading did not change.

### Known limits

- **PDF tables are one piece, not cut into rows.** A PDF's lines are not matched to its table's cells, so a PDF table is one chunk (with a summary chunk) however long it is. Tables of other files are cut into groups of rows.
- **No LangExtract fields and no second opinion yet.** Issuer, parties, entities, topics and the document's own type need a language model, and so does the model's second opinion on the plan. Both are the next release. `metadata.json` holds what rules can find and ground.
- **The held-out documents are committed, not fetched**, so no command downloads them. Two things differ from the design: Publication 501 (`p501`) is the HTML edition (the PDF's two columns are read interleaved), and Revenue Procedure 2024-40 stands in for a section of the US Code, which could not be reached. See `references/chunking/README.md`.
- **Two held-out questions are answered by neither chunker.** Their answers are table rows written as running text in a PDF (`Heads of Households (§ 1(j)(2)(B)) $22,500`), while a table chunk's text is a Markdown grid, so no chunk holds the passage whole. Both chunkers hold the row. `evaluate --chunking` exits 1 on that set for this reason.
- **Two windows in packing.** An anchor (a number, question or heading) is repeated on a later piece only when the room it leaves beside the text holds that text's widest word and at least 12 characters; otherwise it is not repeated, the first piece is packed to `max_chars` after it, and later pieces lack the anchor. A sentence that holds a reference may be stretched up to 1.5 times the room that is left, and may take the sentences after it up to that stretch. No text is lost or cut in either.
- **An anchor with little room makes small pieces.** When an anchor leaves a room near the 12-character floor, each piece of the text under it holds one word or two and repeats the anchor, so the count of chunks grows with the text under the anchor, without a bound. A 286-character question at `max_chars` 300 (room 12) gives 75 chunks for an answer of 80 words, 495 for 500 words and 1,995 for 2,000 words, which is 590,000 characters of chunk text from a 17,000-character file; a 285-character heading under `sections` gives 40, 250 and 1,500. A long answer or section under a very long question or heading gives hundreds or thousands of chunks. Give that file a larger `max_chars` in `ragnaroq.toml`, or shorten the heading or question.
- **A split numbered paragraph or answer may leave out its repeated number or question** on a piece whose first sentence fits alone but not beside it.
- **Some chunks run over `max_chars` by their lead.** A piece that holds its lead (carried headings, or the number, question or heading a split piece repeats) with its first sentence, when that sentence does not fit beside it; headings carried onto a table piece; and headings that trail the last piece when nothing follows them. Each is over by its own length and no text is lost.
- **`single` may exceed `max_chars`.** It takes a document under 1,500 characters whole, so with `max_chars` of 1,200 a document of 1,300 characters is one chunk.
- **A chunk's `scripts` is the scripts of the whole lines it touches.** It is the union over the whole lines the chunk is cut from, not of the chunk's own characters, so an English paragraph with one Hindi word is `Deva+Latn` on every piece of it, and a repeated anchor in another script (a question or heading) is not counted. A line holding three scripts gives a chunk that names three.
- **Sentence ends.** A single capital letter before the full stop is read as an initial (`plan B. Next` is one sentence), `etc.` never ends a sentence, and dotted acronyms (`U.S. Government`) can give a false break. Nothing is lost or cut.
- **Markdown table summaries** cite a single-line range as `lines 5–5–lines 8–8` (as in 0.3).
- **Ordered-list numbers of Markdown and HTML are not kept**: the readers drop the `1.` of a Markdown list and the number of an HTML `<ol>`, so such a document is not detected as `numbered`, and its clauses are chunked as prose or sections without their numbers, which a citation needs. A `(1)` or `1.` typed in the text is kept. Planned for 0.5, because a reader change would alter chunk text.
- **A plain `X means …` sentence is read as a definition** (`Silence means consent.` gives the term `Silence`), so it becomes a `definition` chunk and a glossary entry.
- **The finders have gaps.** `5th of January 2026` is not a date; a date written with a hyphen, slash or dot between day, month and year in words (`5-May-2026`) is not read; an Act name after a capitalised sentence-initial word takes that word (`Under Income-tax Act, 1961`); an `A$` or `C$` amount and a number of over 30 digits get no value. A range written with a hyphen or en dash, spaced or not, before a figure or a second currency (`Rs 5-10 lakh`, `Rs 5 - 10 lakh`, `$5-$10 million`, `Rs 5 - Rs 10 lakh`) gives its first figure no value; the second keeps its own (`$10 million` is 10,000,000). A range written with `to` is not guarded: `Rs 5 to 10 lakh` reads as Rs 5, without the scale. A dash that does not start a range does not change the value (`$5-off` is $5), and a dash, spaced or not, before a figure that is not a range (`Rs 500 - 2 items`, `Rs 500-2 items`) gives no value. A dot-grouped number is read as a decimal when exactly three digits follow the dot and nothing follows them (`Rs 5.000` reads as 5, `Rs 1.234` as 1.234); with more groups or a comma after it (`1.000.000`, `1.000,50`) it gets no value.
- **`ragnaroq convert` saves the pictures of a file that is not a PDF but does not OCR or describe them**, as `ragnaroq index` does when engines are on.
- **Only the HTML reader records table captions**, so only an HTML table's summary names its caption.
- **`ragnaroq index` stays POSIX-only** (Linux and macOS); it does not run on Windows. `ragnaroq convert` works anywhere.
- From 0.3: charts, PDF images, and the old `.doc`, `.xls` and `.ppt` are not read; see the 0.3.0 entry below.

## 0.3.0 — 27 November 2026

Folders and formats. `ragnaroq index ./folder` reads a folder of mixed files and writes `.ragnaroq/`, ready for a vector database. The PDF engine and its numbers are unchanged.

### Added

- **`ragnaroq index`.** It reads every supported file and writes `.ragnaroq/` inside the folder: `manifest.json`, `changes.json`, `chunks.jsonl` for the whole folder, and for each file `document.json`, `document.md`, `chunks.jsonl` and `images/`. The originals are never changed. A second run reads only files whose content, reader or settings changed, and deletes the output of removed files. Exit code `1` when any file failed, `2` when anything needs a person, else `0`. One file's failure never stops a run.
  - **Status per file:** `ok`, `review`, `failed` or `skipped`. A file is `review` when a line, table or image is not accepted, or a flag on the file or a part says something was not read or not read with certainty; `image.tiny-skipped`, `docx.headers-footers` and `pptx.footers` only inform. A table whose cells are all accepted needs no person. PDFs count as before.
  - **POSIX only in 0.3** (Linux and macOS). On Windows it exits `1`.
  - **Skipped, and listed with the reason:** hidden files and folders, symbolic links that lead outside the folder, empty files, files over 100 MiB, and files of a type it does not read.
  - **Private:** `.ragnaroq/` folders are `0700` and files `0600`. A run that is killed may leave one private `ragnaroq-*` folder in `TMPDIR`.
  - **Options:** the options of `convert` (`--ocr`, `--lang`, `--dpi`, `--exclude-script`, `--chunk-chars`, `--trust-native`, `--same-letters`, `--page-timeout`, `--page-memory-mb`, `--third-reader` and its model options, `--easyocr-models`), `--fresh`, `--file-timeout`, and `--max-cells` (the most cells or lines read from a file that is not a PDF, 200,000 by default). Every option that changes a file's output makes it be read again.
- **Readers for Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV.** Each writes the same `document.json`, with a location suited to its file: paragraph or table cell, sheet and cell, slide and shape, element path, line range, JSON pointer, XML path, row and column. Every anchor has a short citation (`Rates!C7`, `¶18`, `slide 4, Title 1`, `lines 40–42`). Detection is by content first. JSON, CSV and XML are in the core install; the others need the new extra `ragnaroq[formats]`.
  - Excel shows cells as Excel does (`5%`, `₹1,50,000`, a time rounded to the second or to the fraction shown, so `0:59:59.9999` is `1:00:00`), and keeps the stored value, formula and format in `Line.value`. Hidden sheets, rows and columns are left out, with a flag. A formula with no stored value is flagged `xlsx.no-cached-value`; a number format it does not know is flagged `xlsx.format-unknown`. Cell comments are left out, flagged `xlsx.comments`. Shapes and text boxes on a sheet are flagged `xlsx.shapes-not-read`, and a chart sheet `chart.not-read`. A picture's alt text is its description.
  - Word tracked changes are read as accepted, flagged `docx.tracked-changes`. Comments are left out, flagged `docx.comments`. Footnotes, endnotes and PowerPoint speaker notes are kept, each at its own anchor. A table nested in a Word cell is read into that cell, so its text is in the table's chunk and in `document.md`.
  - CSV is read as UTF-16 with a byte-order mark, else UTF-8, else Windows-1252 (flagged `encoding.guessed`). A duplicate JSON key is flagged `json.duplicate-key`; the last wins.
- **Images.** Every image in those files is saved under `images/`, in its own format when a browser can show it, and appears in `document.md` where it sits and as a chunk of its own (`kind` `image`). Its description comes from the file's caption or alt text, otherwise from the text OCR finds in it, read by the same two-reader rules as a scanned page. An alt text that only says a picture is there ("Picture", which openpyxl writes on every image, "Image 3", "Figure 2") or is a file name or path ("chart.png", which python-pptx writes) is not a description, so the image is read by OCR; in Word, PowerPoint and Excel the picture's title is used when its alt text is generic. Images under 32 by 32 pixels are not saved, and a flag counts them. An image with no description is flagged `image.no-description`. Word VML pictures and the preview of an embedded object are figures too (the object is flagged `docx.object-not-read`), and a linked picture in Word or PowerPoint is a figure with no file, flagged `image.linked-not-fetched`. Each picture in a Word group or drawing canvas is a figure of its own, with its own alt text or, without one, the group's; Word SmartArt is flagged `docx.smartart`, and a chart inside a group is flagged without losing the group's pictures.
- **Model-written descriptions, optional.** The new extra `ragnaroq[describe]` with `--describe-images`, `--describe-models` and `--describe-download` asks SmolVLM-500M-Instruct (Apache-2.0, a pinned revision, checksummed, no remote code) for one sentence per image. It is off by default. The download is about 1 GB, and a description takes about 7 seconds an image on 4 CPUs. The sentence is a label marked "(model)", never in `text`, and never changes a status. It is kept only if it is a whole sentence of three or more words and every number, currency, percent, date, negation, month and scale word in it appears in the image's OCR text. Claims about structure ("a table with 31 rows") are not checked.
- **`changes.json`**, for keeping a vector database in step: `chunks_added`, `chunks_changed`, `chunks_removed`, and `reset`. A store upserts added and changed, and deletes removed. On `reset` (no usable last run), it drops every chunk not in `chunks.jsonl`. [docs/vector-databases.md](docs/vector-databases.md) shows Qdrant, Chroma, Pinecone and pgvector.
- **A demo folder**, `references/demo/`, of awkward files with hand-written answer keys, and a scoring mode in `ragnaroq evaluate` for them: a folder with `*.expected.jsonl` files is scored by anchor. Every exact-format file scores `ok`.
- **Safety for files you did not choose.**
  - Each file is read in an isolated worker, with a time limit (`--file-timeout`, 120 seconds by default) and a memory limit (`--page-memory-mb`, 2,048 MB). A failed file is read again when its limit is raised.
  - Zip-based files are checked for unpacked size and entry count before anything opens them.
  - XML is read with defusedxml, so a file with entities or a DTD is refused (`xml.entities`).
  - Cutting a table into chunks takes time and memory in step with its cells, not the area it spans. A 5 KB sheet with a long `A1` and one value in `XFD1048576` took two minutes to cut, and one note in `XFD1` above 2,000 values made 2,000 chunks of 190 KB each; both now take milliseconds.
  - A file over the cell limit (`--max-cells`, 200,000) is read up to it and flagged (`csv.line-limit`, `json.line-limit`, `xml.line-limit`, `xlsx.cell-limit`, …). JSON or XML nested more than 200 levels deep is refused.
  - Image paths cannot leave the file's folder, and Pillow opens only PNG, JPEG, GIF, WebP, BMP, TIFF, ICO and PPM, so Ghostscript never runs.
  - Nothing reaches the network. A remote image is kept with its URL and flagged `image.remote-not-fetched`.

### Changed

- **Schema 0.3.0.** Every line has an `anchor` (new, one type per file kind). `Page.kind` gains `sheet`, `slide` and `body`, and `Page.name` is new. `Line.box` and the page size are optional outside PDF. `Line.source` names the format. `Figure` is new: an image's id, anchor, saved path, size, description and where the description came from. A 0.1 or 0.2 `document.json` still loads, and is restamped `0.3.0`.
- **Chunks have a new shape** that loads into any vector database: a UUID `id`, `text`, `embedding_text`, `anchors` and flat `metadata` (no nulls, no nesting, the same 19 keys on every chunk, `anchors_json` capped at 20,000 bytes). Tables and images are chunks of their own. A table of a file that is not a PDF is cut into groups of rows that fit `chunk_chars`, each with the header row above it and its own id, anchors and citation; a row longer than that is a chunk alone. A table's Markdown, in chunks and in `document.md`, shows only the rows and columns that hold a cell: an empty row or column inside a sheet is left out, and the header row stays. A PDF table is one chunk, as before. `metadata.cite` is a short citation. The ids are made from the file's path, its content hash and the chunk's line ids, so they are stable for the same path, content and lines.
- **Policy 0.6.** Text from a file's own content (any source other than `native` and `ocr:*`) is accepted unless a validator flags it, because it was not read from a picture. Cells of Word, Excel, HTML, CSV and JSON tables are accepted the same way. Text read from an image follows the scanned-page rules. A model's sentence is never accepted: it is a label.
- **`document.md` escapes `\ [ ] < > &`** in text from the file, so file text cannot make an image, link, raw HTML or a comment. This is the one change to PDF output. `document.json`, chunks and evaluation are unchanged. `document.md` is for viewing, not a sanitiser: block structure (`#` headings, lists) can still render, and bare URLs become links where a viewer links them. A chunk's `text` is the file's own text, raw: escape it before you render it.

### Measured

The PDF numbers did not move. The four sets were scored again from their stored readings under the 0.3.0 code, with nothing read again, and match the 0.2.2 table: IRS 0 wrong on a number, date or negation and 1,255 lines to a person; code table 0 and 322; held-out IRS with the third reader 1 and 686 (1,126 with two readers); CBDT with the third reader 1 and 74 (134 with two readers). See [references/](references/README.md#checked-again-for-030). `evaluate`'s cache keys hold the reading format (`0.2.0`), not the schema version, so readings stored by 0.2 are still found. On the demo folder, every exact-format file scores `ok`.

### Known limits

- Charts in Word, Excel and PowerPoint, and Excel chart sheets, are not read. Each is flagged `chart.not-read`.
- Excel cell comments, shapes and text boxes are not read, and flagged.
- PDF embedded images are not extracted in 0.3.
- `.doc`, `.xls` and `.ppt` are not read.
- Remote images are not fetched: they are kept with their URL and flagged.
- Word headers and footers, and PowerPoint footer, date and slide-number placeholders, are left out, with a flag on the document.
- Hidden HTML text is read and flagged `html.hidden`.
- Equations are read as plain symbols and flagged. SmartArt, OLE objects and image fills are flagged, not read.
- Hidden Excel sheets, rows and columns are left out, with a flag.
- Two shapes on one slide with the same name share an anchor.
- `ragnaroq index` does not run on Windows.
- From 0.2: a number both readers leave out is not seen.

## 0.2.2 — 26 November 2026

Measured on Indian tax documents for the first time: two CBDT documents, Circular 7/2026 and Notification 1/2026. See [references/](references/README.md#cbdt-set-022).

### Fixed

- **"Sth January" is no longer accepted.** Both readers read "5th January" as "Sth January" and agreed, losing the date. A day holding a letter readers take for a digit ("Sth", "lst", "3Oth") before a month name is now flagged (`date.confusable-day`, policy 0.5). On all four reference sets it flags no line that was right.
- **The answer key splits words at a visible gap.** Some PDFs place the next word a space apart without drawing a space ("2." then "Violation"); the answer key joined them, and scored correct readings as wrong. A gap of a fifth of the type size now separates words. 20 of 21,909 words change across the four sets.
- **Scans with a hidden text layer are not an answer key.** Many published circulars are scanned pages with the publisher's OCR laid invisibly over them ("Government of lndia"). `reference make` now leaves such pages out.

### Measured

Every set made again under one answer key (the scans are byte-identical) and scored with the 0.2.2 rules:

| Set | Wrong number, date or negation accepted | Lines sent to a person |
| --- | --- | --- |
| IRS (0.1 set) | 0 | 1,255 |
| Code table | 0 | 322 |
| Held-out IRS, with the third reader | 1 | 686 (1,126 with two readers) |
| CBDT, with the third reader | 1 | 74 (134 with two readers) |

The third reader settled 60 CBDT lines and 440 held-out lines, none wrong on a number, date or negation. The two remaining errors are numbers both readers left out.

### Known limits

- A number both readers leave out (a list number, small print in a title) is not seen.

## 0.2.1 — 26 November 2026

### Fixed

- **A "1" read as "|" is no longer accepted.** In text read from an image, a "|" standing alone (with a space or the line's edge on both sides) is now flagged for a person (`glyph.lone-bar`, policy 0.4). It is a printed "1", "I" or "l" that both readers mistook ("January |", "| declare that"), or a box or table border read as text. Two readers often make the same mistake, so their agreement did not catch it. The text layer is not affected: a "|" there is real text.
- The third reader can still settle such a line when the two readers disagree on it ("page |" against "page 1"). Its existing checks refuse any agreed reading that keeps a lone "|", and a "|" both readers agree on goes to a person.

### Known limits

- The third reader only sees lines the two readers disagree on, and never overrules two readers that agree. A "|" both readers agree on (most often a printed "1" both misread) therefore always goes to a person, even though the model could likely read it. Letting the model settle that one ambiguous character is a possible next step, to be measured first.

### Measured

On the stored readings, with nothing read again:

| Set | Accepted with a wrong number, date or negation | Lines sent to a person | Right lines newly sent to a person |
| --- | --- | --- | --- |
| Held-out, two readers | 6 → 1 | 1,072 → 1,126 | 0 |
| Held-out, with the third reader | 6 → 1 | 632 → 686 | 0 |
| IRS (0.1 set) | 0 → 0 | 1,237 → 1,255 | 0 |
| Code table | 0 → 0 | unchanged | 0 |

Every line newly sent to a person was already wrong. On the reference sets, a lone "|" never matched the answer key. The accepted-but-wrong rate on the held-out set falls from 12.5% to 10.7% with two readers, and from 11.4% to 9.8% with the third reader. The one remaining accepted error is the Schedule C title, where both readers missed the small "(Form 1040)". The held-out set had been used once for the 0.2.0 gate; this check only adds refusals, so it cannot make that result worse.

## 0.2.0 — 24 November 2026

A third reader for the scanned lines the two OCR readers still dispute.

### Added

- **A third reader.** A local model, PaddleOCR-VL-1.6, reads the crop of each scanned line that Tesseract and EasyOCR disagree on. A fixed rule then settles the line, or keeps it for a person. The line is accepted only when:
  - the model's reading matches one of the two OCR readings exactly (in the form `evaluate` scores with);
  - the validators pass;
  - no reading saw something the pair that agree missed: clearly more letters, a negation, or a number where the model wrote a layout mark such as a checkbox or `|` (omission);
  - no reading has an underscore inside a word or number (underscore);
  - the agreeing text does not share four words with the line above or below it in the same column, or the line before or after it in reading order (neighbour).

  A line that fails any check stays flagged, with `crosscheck.third-reader` and the check that held it back. Text is still never repaired: a settled line carries the agreeing OCR reader's text, and `resolution` records which readings agreed.
- **How to switch it on.** It is off by default. Install the extra, `pip install "ragnaroq[vlm]"` (install CPU-only `torch` and `torchvision` first; about 1.9 GB of model files, checked against pinned SHA-256 sums). Then add `--third-reader` to `ragnaroq convert` or `ragnaroq evaluate`.
  - `--vlm-models DIR` says where the model files live.
  - `--vlm-download` lets missing files be fetched. Without it a missing model stops the run at the start.
  - `--third-reader-budget SECONDS` limits the time it may spend on each document; lines not read stay flagged.
- **Its cost in time.** About 2.5 seconds for each disputed line on a 4-core CPU with native bfloat16 and no GPU (3.5 seconds on the 0.1 IRS set, 8.7 on the code table), and nothing for lines the two readers agree on; float32 CPUs are about 2.5 times slower. Each line is limited to 160 new tokens, which stops a model that repeats itself, and to 120 seconds, a safety net only. Readings are cached, so `evaluate` decides them again in seconds.
- **Third reader section in the evaluation report:** lines settled, how many were wrong, how many wrong on a number, date or negation, and how many each check held back.

### Changed

- **Policy 0.3**, with the third-reader rule.
- **Schema 0.2.0.** `Line.resolution` is new: the rule, the readings that agreed, and the reading whose text the line carries. `text` is the NFC-normalised `raw`, unless `resolution` names another reading. A stored 0.1.0 `document.json` still loads, and is restamped `0.2.0`.
- The comparison used to score and to match readings now lives in `crosscheck.py`, so the policy and `evaluate` use the same one.

### Fixed

- **The answer key joined words printed with no visible gap.** A label such as "20b" has its space overprinted in some PDFs, so the answer key said "20 b" while every reader read what is printed. Such words are now one word in the truth file (`reference make`). This affects scoring only, not reading.

### Measured

On a held-out set of 5 IRS documents the rule had never seen (20 references, 3,712 lines), read by Tesseract 5.3.4, EasyOCR 1.7.2 and PaddleOCR-VL-1.6, without and with the third reader:

| Measure | Without third reader | With third reader |
| --- | --- | --- |
| Lines sent to a person | 1,072 | 625 (41.7% fewer) |
| Sent to a person although right | 467 | 84 |
| Accepted by rule | 2,640 | 3,087 |
| Accepted but wrong | 330 (12.5%) | 350 (11.3%) |
| Accepted with a wrong number, date or negation | 6 | 6 |

- The third reader settled 447 lines. 20 were not exactly the answer key (spacing, punctuation, or a line box that also covers a neighbouring field's words). None was wrong on a number, date or negation.
- After the gate the neighbour check was tightened, which only holds lines back: the shipped rule, re-scored on the same readings, settles 440 lines (none wrong on a number, date or negation), sends 632 to a person (41.0% fewer than 1,072; 91 of them right), accepts 350 lines wrong (11.4%, against 12.5% without the third reader) and holds back 23 at the neighbour check.
- The first run used the 0.1 answer key and reported 6 settled lines wrong on a critical token. All were Schedule C labels printed "20b", "16b" and "16c" with no visible gap. The owner chose to fix the answer key and score again; the scans were byte-identical and nothing was read again. No rule or threshold was changed after seeing the held-out set.
- On the 0.1 IRS and code-table sets, before the build, the same rule was simulated on stored readings: lines sent to a person fell from 1,242 to about 650 (48% fewer) and from 322 to 178 (45% fewer), with no line settled wrong on a number, date or negation. The 0.1 numbers above were measured with the 0.1 answer key.

Sources, checksums and commands: [references/](references/README.md).

### Known limits

- **A "1" read as "|".** The 6 accepted lines wrong on a number, in both held-out runs, come from the two-reader rule, not the third reader. In 5, Tesseract and EasyOCR both read a "1" as "|" ("January |", "page |") and agree, so the line is accepted before the third reader is consulted. In the sixth, both missed the small "(Form 1040)" in the Schedule C title. The 0.1 result of none on the IRS set does not hold on these documents. Fixed in 0.2.1.
- The third reader covers scanned lines only, and only lines disputed by two readers. Text-layer pages and machines without EasyOCR are unchanged.
- A digit that one reader saw and the other two missed is outvoted.
- Where EasyOCR read nothing, Tesseract and the model settle the line between them.
- Negations such as "cannot", and contractions such as "don't", are not recognised as negations (this predates 0.2.0).
- Superscript digits are folded into plain digits in the two-reader comparison, so "80¹" agrees with "801" there (this predates 0.2.0).
- Pages over 16 million pixels at 300 dpi (A3 and larger; A4, Letter and Legal fit) are not read by the third reader; their disputed lines stay with a person.
- The per-line time limit and the budget are wall-clock limits, so on a slow or busy machine they can change which lines are read.
- The set is synthetic scans of IRS documents, a best case, as in 0.1.

## 0.1.1 — 23 November 2026

### Fixed

- **`convert()` failed from a script on stdin or a script with no main guard.** The page worker was started by multiprocessing's `spawn` method, which runs the caller's main script again in the worker. A script read from stdin (`python - < script.py`) has no file to run again, so the worker died. A script without `if __name__ == "__main__":` started a second conversion inside the worker, which Python refuses. Either way `convert()` raised `ConversionError`, wrongly blaming memory. The worker is now a new Python interpreter that imports ragnaroq and nothing of the caller's, so it no longer matters how the calling code is run. It is as fast as before.
- **A worker that stops now says how.** It reports its exit code or signal, and the last line it wrote, such as an import error. It suggests memory only when the worker was killed by a signal.
- Anything a library prints inside the worker goes to stderr and can no longer garble the pages sent back.

## 0.1.0 — 23 November 2026

Trustworthy PDFs: a measured number behind *accepted*, and limits for PDFs you did not choose.

### Added

- **Measuring.**
  - `ragnaroq reference make` turns born-digital PDFs into scan-like, image-only PDFs, each with a truth file of every word and its box. There are four profiles (`clean`, `low-res`, `blurred`, `tilted`) and `--pages`. The output is byte-identical for the same input.
  - `ragnaroq evaluate` reports:
    - accepted lines that are wrong, and those wrong on a number, a date or a negation;
    - right lines sent to a person;
    - character error rate, missed and invented lines;
    - a threshold sweep.

    It caches readings, re-decides them under the current rules, and `--max-critical-false-accepts` exits with code 3 for CI. See [docs/evaluating.md](docs/evaluating.md).
- **The first measurement**, on public-domain IRS forms and publications and a code-table stress test. [references/](references/README.md) holds the sources and checksums, the commands to rebuild them, and the results.
- **The code rule (policy 0.2).** In text read from an image, a code that mixes letters and digits is flagged when it holds a letter readers take for a digit (`R28CO`, `11320B`), or when it has a bracket the line never pairs (`4a)` read for `4(a)`).
- **Low-resolution scans** under 150 dpi are read at 300 instead of 200.
- **Strict mode**, `--same-letters`: two readings agree only with the same letters and digits. This is an option, not the default; see the measured trade-off in [references/](references/README.md).
- **Safety limits per page.** Pages are read in a worker process with a time limit (`--page-timeout`, 60 s), a memory limit (`--page-memory-mb`, 2,048 MB) and a character limit (200,000). A page that breaks one fails alone, flagged with the limit. `--no-isolation` reads in-process.

### Measured

These are synthetic scans of IRS documents, read by Tesseract 5.3.4 and EasyOCR 1.7.2:

| Measure | Value |
| --- | --- |
| Lines accepted without a person | 72.3% |
| Accepted with any mistake | 6.2% |
| Accepted with a wrong number, date or negation | none (5 before the code rule and low-resolution reading) |

### Known limits

- Synthetic scans are a best case: no real paper, stamps or handwriting yet.
- When readers differ by a letter, the first reader's letters are kept (`Hf you` for *If you*). Strict mode catches this at a cost; a third reader is the planned fix.
- 58% of the lines sent to a person are right.
- Tables are always flagged.
- Hindi has one reader.

## 0.0.4 — 23 November 2026

- Renamed from `pdfanchor` to `ragnaroq`: the package, the import path, the command and the engine name.
- PyPI release workflow (trusted publishing).

## 0.0.3

- EasyOCR as a second reader on scanned pages.

## 0.0.2

- Pages measured in their visible area (crop box), as PDF viewers show them.

## 0.0.1

- First working skeleton: text layer with boxes, Tesseract, cross-check, rule validators, decision policy, Markdown and chunk exports.
