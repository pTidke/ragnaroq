# Names reference files

Hand-labelled documents for measuring how well a run finds each document's issuer and parties. Nothing here is produced by RAGnaroq: the labels were written by reading each document.

## Labels

`heldout-a.labels.jsonl` and `heldout-b.labels.jsonl` hold one JSON object per document of their set, sorted by path:

```json
{"path": "<file name inside the set>", "issuer": [{"id": "<entity id>", "names": ["<as written>"]}], "parties": [{"id": "<entity id>", "names": ["<as written>"]}]}
```

The rules:

- **Issuer.** The organisation that issues the document. For a Federal Register notice it is the agency its `AGENCY:` line names; when that line names a sub-agency with its department (for example "Food and Drug Administration, HHS") the issuer is the sub-agency, and the department is a second issuer only when the notice says the department issues it. For an irs.gov document the issuer is the Internal Revenue Service, and the Department of the Treasury is a second issuer only when the document says Treasury and the IRS issue it together (a notice that Treasury and the IRS announce or request comments on). A document that does not name its issuer has `"issuer": []`. A contract normally has none.
- **Parties.** The organisations or people the document makes parties: a contract's "between ... and ..." clause, its definitions and its signature blocks. A person who only signs for an organisation is not labelled. An organisation merely mentioned is not a party. A Federal Register notice has none, even when it names the two sides of a proceeding (a complaint, a consent decree): the notice makes nobody a party to anything.
- **Names.** Every spelling of the entity that occurs in the document text as RAGnaroq reads it (full name, short name, acronym, ALL CAPS form, with or without "Inc."), copied verbatim; whitespace runs may be collapsed. A role term ("the Company", "Distributor", "the Service") is never a name. Federal Register notices are single-notice HTML, so a name is read whole; ALL CAPS heading forms are listed like any other spelling.
- **Ids.** Lowercase `[a-z0-9-]+`, a short slug of the entity's full name. One organisation or person has one id in both files, and two different entities never share one (`salesforce-com-inc` and `salesforce-org` are two).
- **Checks.** For every contract the parties were compared with CUAD's "Parties" annotation and every difference was settled by reading the text; CUAD's list is a check, not the label. CUAD lists defined role terms and sometimes a redacted name that the document does not spell, and those are not labels.

## Held-out sets A and B

Two disjoint sets of documents, labelled before any rule for finding issuers or parties existed.

| Set | Documents | With parties | With an issuer | Distinct issuer ids |
| --- | --- | --- | --- | --- |
| A (`heldout-a/`) | 42 | 19 | 22 | 21 |
| B (`heldout-b/`) | 43 | 20 | 23 | 19 |

Each set holds CUAD contracts of 16 (A) and 16 (B) agreement types, 19 in all, irs.gov notices, announcements and revenue procedures, and Federal Register notices of many agencies.

Use is restricted. Nothing in Tasks 2-15 of the 0.4.1 plan may open, print, score or tune on either set. The only code that reads them before the final score is `tests/test_names_refs.py`, which checks the files and the labels and never runs the stage. Set A is scored once, in Task 16. Set B is scored only if set A fails. Task 2 builds its tuning set only from sources listed as `unused` in `chosen.txt`.

`chosen.txt` lists every source considered, with the set it went to or `unused`. `fetch_heldout.py` records how each file was fetched and split.

### Set A: scored once, the gate fails

Set A was scored once, at the frozen rules of tuning round 5 and the pinned Qwen3-1.7B (`references/results/2026-11-30-names-heldout-a.md`). Issuer: 0 of 26 covered, no wrong value. Parties: 14 of 40 covered (35%, under the floor of 0.5) and 2 wrong values. So the gate fails. The tuning set had given 58% and no wrong value: its generated documents made it easier than real ones.

The cause, found by reading the pinned model's replies on a private copy of set A (the owner's decision; set A is spent and its labels are unchanged):

- **The model is not the main limit.** It gave 17 of the 26 missed parties right; no rule backed them, so they stayed proposals.
- **The party test refused real preambles (15 of the 26 missed).** Six contracts make no parties, because none of their between or issued-by sentences is a formation sentence: a preamble that says "by and among" (no "between"); a preamble glued after a parenthesis ("(the “Agreement”) THIS AGREEMENT is made ... by and between ..."), so it starts with neither "This" nor a title; a letter-form agreement ("This is to confirm that ... the undersigned, the X (the “Fund”) ... has agreed that Y ..."); and contracts whose parties stand in a list or a cover block, not in a between sentence.
- **Representatives in a between span (the 2 wrong values).** "by and between [a person], director of [a company] (hereinafter referred to as “Client”) and [a person], director of [a company] ..." The model gave the two people as parties and the between rule backed them; by the labels the parties are the companies.
- **Smaller causes (9 missed).** The model's quote differs from the text in an apostrophe or a space ("N.A." against "N. A,"), so the occurrence it finds is outside the between span (2); a line the validators flagged cannot back (2); the model gave both sides as issuers in a contract laid out as a table, or a role word ("Buyer") instead of a name (4); a name the labels spell with its "dba" trade name is dropped by the trade-marker rule (1).
- **Issuers.** No Federal Register notice of the set was asked (11 have no place, their agency standing only in the `AGENCY:` field), or the model gave none; on the irs.gov documents the model gave the prompt's example issuer, which the text does not hold, so it was dropped. Issuer coverage has no floor.

The next step (the owner's decision, plan Task 16 Step 3): fix these causes on a larger development set of real documents from outside every reference set, freeze again, and score set B once.

## Tuning set

`tuning/` is the set the names stage is tuned on: cues, the prompt, the examples and the model are chosen against it and against nothing else. It is disjoint from `heldout-a/` and `heldout-b/` (a test compares SHA-256 and source ids), and `tuning.labels.jsonl` labels it in the format of the Labels section above, with paths relative to `tuning/` (`generated/notice-water.docx`, `real/fr-2026-22890.html`).

- `tuning/generated/` holds 20 invented documents (6 Word, 5 PDF, 5 Markdown, 4 HTML) about invented organisations, written to carry one case each that the real documents carry rarely. They are made by `python references/names/make_generated.py`, byte for byte (fixed zip entry dates, reportlab `invariant=1`), and a test makes them again and compares. Their labels were written by hand from the text as `ragnaroq convert --ocr none --trust-native` reads it. The "&" is avoided in names because the Word reader writes it as `\&`.
- `tuning/real/` holds 12 CUAD contracts, 8 irs.gov documents and 8 Federal Register notices (govinfo single-notice HTML), none of them in a held-out set. Their sources are in the Sources table below under the set `tuning`; the generated files are not in it. They were fetched by `fetch_tuning.py`, which takes only sources `chosen.txt` marks `unused` and marks them `tuning`.

The cases and the generated documents that carry them (each case at least twice):

| Case | Documents |
| --- | --- |
| Authority next to the issuer ("issued by ... under the authority of ...") | notice-water.docx (Regional Infrastructure Board), notice-roadworks.pdf (Northern Transport Commission), circular-schools.html (Eastern Schools Commission), circular-clinics.md (Lower Fenland Health Ministry); the authority is not labelled |
| Non-party in the between-clause sentence | mou-council.docx (Ravenscar Holdings plc), mou-port.md (Gamma plc), services-agreement.docx (Delta Facilities Ltd), supply-agreement.pdf (Gamma plc), maintenance-agreement.html (Delta Systems Ltd), licence-oyelaran.html (Pixel Barn Ltd) |
| Acronym with its spelled-out form | notice-roadworks.pdf (PBC), circular-schools.html (CVET), letter-credit.pdf (KCU), mou-port.md (TPA) |
| Acronym without a spelled-out form | circular-clinics.md (NVRA, issuer), maintenance-agreement.html (GNS, party) |
| Bracketed (the "X") | mou-council.docx, services-agreement.docx, maintenance-agreement.html, employment-pryce.docx, consultancy-rao.pdf |
| Bracketed (hereinafter "the X") | mou-council.docx, mou-port.md, supply-agreement.pdf, maintenance-agreement.html |
| Bracketed ("X") | supply-agreement.pdf ("Buyer"), licence-brandt.md, licence-oyelaran.html (both "Licensor"/"Licensee") |
| Issuer only in the signature | notice-opening-hours.md (Alder Brook Foundation, "Signed for and on behalf of", with By: Jane Roe, Director), memo-river.docx (Marlow Rivers Authority, signed by Priya Nair, Chief Executive) |
| No issuer | guidance-filing.md, leaflet-recycling.pdf, template-letter.docx (no parties either); all nine contracts and MoUs (mou-*, services-agreement, supply-agreement, maintenance-agreement, licence-*, employment-pryce, consultancy-rao) have parties and no issuer |
| Person as a party | licence-brandt.md (Tessa Brandt), licence-oyelaran.html (Marcus Oyelaran), employment-pryce.docx (Imogen Pryce), consultancy-rao.pdf (Dr Nikhil Rao) |
| Person who only signs ("By: X, Title") | notice-opening-hours.md (Jane Roe), mou-council.docx (Helen Okafor, Prof. Dara Lindqvist), mou-port.md (Ines Calloway, Owen Beck), services-agreement.docx (Colm Ashdown, Mei Tanaka), supply-agreement.pdf (Gareth Lund, Sofia Reyes), maintenance-agreement.html (Daniel Frost, Alice Mbeki), licence-brandt.md (Hugo Vance), licence-oyelaran.html and employment-pryce.docx (Jane Roe), consultancy-rao.pdf (Samuel Doe); none labelled. Also letter-supplier.docx (Anna Kowal) and letter-credit.pdf (Rhys Penrose) are signers, not labelled |
| Letterhead | notice-water.docx (HARBOUR VALLEY WATER AUTHORITY), notice-roadworks.pdf, letter-supplier.docx, letter-credit.pdf (KESTREL CREDIT UNION), circular-clinics.md (NVRA) |
| ALL CAPS form of a name | notice-water.docx, letter-credit.pdf, supply-agreement.pdf (NORTHGATE FOODS PLC in a signature line); listed in names |
| Document types | notices: notice-water, notice-roadworks, notice-opening-hours; circulars: circular-schools, circular-clinics; letters: letter-supplier, letter-credit; memo: memo-river; MoUs: mou-council, mou-port; contracts: services-agreement, supply-agreement, maintenance-agreement, licence-brandt, licence-oyelaran, employment-pryce, consultancy-rao |

Judgement calls in the real labels: a sub-agency alone is the issuer unless the notice says the parent issues it (IMLS, not the National Foundation on the Arts and the Humanities); Treasury is a second issuer of an irs.gov announcement only when it says Treasury and the IRS announce it together (`irs-a-25-02`); a name that does not occur in the text is not listed, so `irs-a-24-05.pdf` and `irs-rp-25-06.pdf`, which never name the Internal Revenue Service as issuer, have `"issuer": []`; footer "Source:" lines that name a filer who is not a party are not labelled; unfilled placeholders (`<<enter Company Name>>`) are not names.

## Tuning

The cue lists, the prompt and the model are tuned on `tuning/` and its labels only; nothing here reads a held-out set. Each round records what was wrong, what changed and why, and what each change did to these measures:

- **oracle**: the labels given as the model's reply (every spelling of every labelled entity, in its own role). It shows the coverage the rules allow a reader that is always right, and any wrong value the rules would back from right names.
- **greedy**: every capitalised phrase of each line of each passage the model reads (capitalised words joined by spaces and by of, the, for, and, de, du, la, von, van, &), with its parts split at " and ", given in both roles: a reader that over-reaches. Its wrong values are the ones the rules let through.
- **greedy-iss** and **fields-iss**, for the issuer role only, with the labels' parties: the greedy phrases as issuers; and those plus, for each line of each passage read, every piece between `:`, `;`, `(`, `)`, `[`, `]` and a sentence-ending full stop, its parts at commas and its comma prefixes ("A, B"), a stand-in for a reader that copies whole fields.
- **bake-off**: the real candidates, `bakeoff.py`, as in its reports under `references/results/`.

Oracle and greedy run `places()` and `name_document` on the tuning documents as `ragnaroq convert --ocr none --trust-native` reads them, and score values as `evaluate --names` does: a value is right when its key is a label spelling of the role's entities, wrong otherwise.

### Round 1 (ruling R25)

#### Why each wrong value was given

The bake-off before tuning (`references/results/2026-11-30-names-bakeoff.md`) had 14 wrong values: qwen3-1.7b 2 issuer and 2 party values, qwen3-0.6b 9 and 1. Each document with a wrong value was read again by its candidate exactly as the names stage reads it (`places`, `model_input`, `LocalNamer(model_dir=..., pin=...)`, greedy decoding), and each reply was the one the bake-off scored. The raw replies:

| Candidate | File | Raw reply |
| --- | --- | --- |
| qwen3-1.7b | real/cuad-development-11.pdf | `{"issuer": ["SOFTWARE DEVELOPMENT AGREEMENT"], "parties": ["DOT COM LLC", "OBA Seattle Software Developers", "Pelican Delivers Inc"]}` |
| qwen3-1.7b | real/cuad-distributor-11.pdf | `{"issuer": ["Zebra Technologies International, LLC", "Xplore Technologies Corporation of America", "PRODUTOS DESCANSOURCE LATIN AMERICA, INC.", "XPLORE TECHNOLOGIES CORPORATION OF AMERICA", "LTDA."], "parties": ["Zebra Technologies International, LLC", "Xplore Technologies Corporation of America", "PRODUTOS DESCANSOURCE LATIN AMERICA, INC.", "XPLORE TECHNOLOGIES CORPORATION OF AMERICA", "LTDA."]}` |
| qwen3-1.7b | real/irs-rp-26-09.pdf | `{"issuer": ["2025 National Pool Revenue Procedure"], "parties": []}` |
| qwen3-0.6b | generated/consultancy-rao.pdf | `{"issuer": ["Consultancy Agreement"], "parties": ["Dr Nikhil Rao", "Wexcombe Estates Ltd"]}` |
| qwen3-0.6b | generated/licence-oyelaran.html | `{"issuer": ["Game Licence"], "parties": ["Halden Games Ltd", "Marcus Oyelaran"]}` |
| qwen3-0.6b | generated/memo-river.docx | `{"issuer": ["Memorandum"], "parties": []}` |
| qwen3-0.6b | generated/mou-port.md | `{"issuer": ["Memorandum of Understanding"], "parties": ["Tidewater Port Authority", "Lowfield Logistics Ltd"]}` |
| qwen3-0.6b | generated/services-agreement.docx | `{"issuer": ["CLEANING SERVICES AGREEMENT"], "parties": ["Ardent Cleaning Services Ltd", "Pemberton Housing Association"]}` |
| qwen3-0.6b | generated/supply-agreement.pdf | `{"issuer": ["SUPPLY AGREEMENT"], "parties": ["Northgate Foods plc", "Dunmore Catering Ltd"]}` |
| qwen3-0.6b | generated/template-letter.docx | `{"issuer": ["Template for a Letter of Complaint"], "parties": []}` |
| qwen3-0.6b | real/cuad-development-11.pdf | `{"issuer": ["SOFTWARE DEVELOPMENT AGREEMENT"], "parties": ["DOT COM LLC", "OBA Seattle Software Developers", "Pelican Delivers Inc."]}` |
| qwen3-0.6b | real/cuad-reseller-11.pdf | `{"issuer": ["WALABOT-HOME RESELLER AGREEMENT"], "parties": ["Vayyar Imaging Ltd.", "Inde Living Holdings, Inc."]}` |

Each wrong value, the passage it was backed in and the rule that backed it:

| Candidate | File | Role | Wrong value | Passage (place) | Backed by |
| --- | --- | --- | --- | --- | --- |
| both | real/cuad-development-11.pdf | issuer | SOFTWARE DEVELOPMENT AGREEMENT | the document's first line, `SOFTWARE DEVELOPMENT AGREEMENT` (opening) | issuer.letterhead |
| qwen3-1.7b | real/irs-rp-26-09.pdf | issuer | 2025 National Pool Revenue Procedure | the first line, `2025 National Pool Revenue Procedure`, above `Rev. Proc. 2026-9` (opening) | issuer.letterhead |
| qwen3-0.6b | generated/consultancy-rao.pdf | issuer | Consultancy Agreement | the first line, `Consultancy Agreement` (opening) | issuer.letterhead |
| qwen3-0.6b | generated/licence-oyelaran.html | issuer | Game Licence | the first line, `Game Licence` (opening) | issuer.letterhead |
| qwen3-0.6b | generated/memo-river.docx | issuer | Memorandum | the first line, `Memorandum` (opening) | issuer.letterhead |
| qwen3-0.6b | generated/mou-port.md | issuer | Memorandum of Understanding | the first line, `Memorandum of Understanding` (opening) | issuer.letterhead |
| qwen3-0.6b | generated/services-agreement.docx | issuer | CLEANING SERVICES AGREEMENT | the first line, `CLEANING SERVICES AGREEMENT` (opening) | issuer.letterhead |
| qwen3-0.6b | generated/supply-agreement.pdf | issuer | SUPPLY AGREEMENT | the first line, `SUPPLY AGREEMENT` (opening) | issuer.letterhead |
| qwen3-0.6b | generated/template-letter.docx | issuer | Template for a Letter of Complaint | the first line, `Template for a Letter of Complaint` (opening) | issuer.letterhead |
| qwen3-0.6b | real/cuad-reseller-11.pdf | issuer | WALABOT-HOME RESELLER AGREEMENT | the first line, `WALABOT-HOME RESELLER AGREEMENT` (opening) | issuer.letterhead |
| both | real/cuad-development-11.pdf | parties | OBA Seattle Software Developers | `... is made December 3rd, 2018 (the Effective Date) by and between DOT COM LLC, OBA Seattle Software Developers, a Delaware limited liability company (Developer ), and (Client) Pelican Delivers Inc. ...` (between) | party.between |
| qwen3-1.7b | real/cuad-distributor-11.pdf | parties | PRODUTOS DESCANSOURCE LATIN AMERICA, INC. | the signature line `PRODUTOS DESCANSOURCE LATIN AMERICA, INC.`, directly above `By: By: /s/ Marcelo Hirsch` (signature) | party.signature |

The causes:

1. **A title as the issuer (11 of the 14).** Every one is the document's title, alone on the document's first line. The letterhead rule backs a name that starts its line in the opening with at most 80 characters after it and no sentence end, and a title line has that shape. R18(f) refuses a letterhead issuer only when the reply also gives it as a party of the contract, which no title is. The prompt asked for "the letterhead" without saying that a title is not one: all 9 wrong issuer values of the 0.6b model and both of the 1.7b model are titles.
2. **A glued two-column signature line (qwen3-1.7b, `PRODUTOS DESCANSOURCE LATIN AMERICA, INC.`).** The contract's signature page sets two signature blocks side by side. Its text layer gives the wrapped end of the left block's name ("ZEBRA TECHNOLOGIES DO BRASIL- COMÉRCIO DE / PRODUTOS DE ...") and the right block's name ("SCANSOURCE LATIN AMERICA, INC.") as one line, "PRODUTOS DESCANSOURCE LATIN AMERICA, INC.", with no space where the columns meet. The line stands directly above a `By:` line, so party.signature backs it whole (R9, R18), and the model copied it as one name: two names run together, a residual R17(e) names (a signature name wrapped mid-name). The model's other glued answer, "LTDA.", is no name shape and was dropped.
3. **A trade-name marker glued to a name (both candidates, `OBA Seattle Software Developers`).** The between clause reads "DOT COM LLC, OBA Seattle Software Developers, a Delaware limited liability company". "OBA" stands where "d/b/a" (doing business as) is meant, and the label lists the trade name "Seattle Software Developers" without it. The quoted range has clean edges (after "LLC," and before ", a"), so party.between backs it: a glued name whose edges are clean, the other R17(e) residual.

R25 answers cause 1 twice, by rule (b) and by prompt (a), and cause 2 by prompt only ("never two names run together"). No change in R25 answers cause 3: the passage writes the name that way, and no rule can tell "OBA" from the first word of a name. Round 1 adds one more change, (c), for coverage: the oracle covered none of the 8 Federal Register agencies among the 23 labelled issuers, and 5 of those notices name their agency in an `AGENCY:` field that no place read.

#### The changes

Each change was made test first (`tests/test_names.py`, `tests/test_places.py`, `tests/test_namer.py`), and each part of each rule has a test that fails without it. The rules digest is pinned again in `test_the_names_version_pins_the_rules`; `NAMES_VERSION` stays "1" (R3).

- **(b) A document's title or type is no name** (`names.DOCUMENT_WORDS`, `names._document_type`). A cleaned reply name is dropped, as no value and no proposal, when its first or its last word, case-folded and with a final "s" allowed, is one of: agreement, contract, memorandum, licence, license, procedure, notice, circular, letter, template, schedule, exhibit, annex, appendix, addendum, amendment, report, deed, lease, announcement, ruling, bulletin, guidance, regulation, regulations, order, statement, form, terms, conditions, minutes, invoice. A trailing full stop is not part of the word ("Notice."), as for role words (R18 g). The check runs before the role-term lookup, so "the Agreement" gives no proposal of its defined name, and again after it, so a role term replaced by a defined name that is a title gives no value. Reason: cause 1, 11 of the 14 wrong values. Known cost: an organisation whose name starts or ends with one of these words. No label spelling in the tuning set starts or ends with one.
- **(c) The `AGENCY:` field** (`places.FIELD_CUES`, `places.line_start`, `places.field_cues`; `names._after_field`). "agency:" in any case is an issuing cue only where it begins its line (only whitespace before it, back to a newline or the start of the line, so a field inside a `<pre>` block counts) and only in a document with no between place and no role definition. Outside a contract, such a sentence is an issued-by sentence under the same cap of three; a contract's issued-by sentences are the ones with an issuing cue, as before. A whole name after the field, with an optional "the", is backed as issuer.issued-by. "Cooperating Agency:", "Partner agency:" and any other word before the field on its line are not the cue. Reason: coverage. 8 of the 23 labelled issuers are Federal Register agencies and the oracle covered none of them: 5 of the 8 notices have an `AGENCY:` field, which no place read, and no rule backed the agency anywhere else. Effect on what the model reads: the model input changes for those 5 notices only (one has no place before), and for no contract.
- **(a) The prompt** (`namer.PROMPT`). It now says that the issuer is the organisation the document says issued or published it and that a contract or agreement usually has no issuer; that the document's title or type ('Services Agreement', 'Memorandum', 'Revenue Procedure', 'Notice of ...') is never an issuer or a party; and that each entry is one name copied exactly as written in one passage, never two names run together. The examples already agree with it (a contract with no issuer, a notice whose title is not its issuer) and are unchanged. Reason: causes 1 and 2.

#### Measured effect

Oracle and greedy, covered entities of the labelled ones and wrong values. The prompt does not change them (they do not call the model), so "after (b) and (c)" is the state after round 1.

| Measure, role | Before | After (b) | After (b) and (c) |
| --- | --- | --- | --- |
| oracle, issuer | 8/23 (34.8%), 0 wrong | 8/23, 0 wrong | 13/23 (56.5%), 0 wrong |
| oracle, parties | 34/45 (75.6%), 0 wrong | 34/45, 0 wrong | 34/45, 0 wrong |
| greedy, issuer | 8/23, 47 wrong | 8/23, 36 wrong | 12/23 (52.2%), 39 wrong |
| greedy, parties | 27/45 (60.0%), 27 wrong | 27/45, 20 wrong | 27/45, 20 wrong |
| greedy-iss, issuer | 8/23, 104 wrong | 8/23, 62 wrong | 12/23, 65 wrong |
| fields-iss, issuer | 8/23, 137 wrong | 8/23, 92 wrong | 13/23, 99 wrong |

(b) removes 11, 42, 45 and 7 wrong values of the over-reaching readers and loses nothing. (c) covers the 5 agencies (CFTC twice, the Committee for Purchase From People Who Are Blind or Severely Disabled, IMLS twice) and adds wrong values of two kinds, both residuals the rulings name: a name cut at a clean stop ("Institute of Museum" before "and Library Services", twice; "Committee for Purchase From People Who Are Blind" before "or Severely Disabled"; R17 e), and a copy of the field with its parent body ("Institute of Museum and Library Services, National Foundation" and the same with "on the Arts and the Humanities", twice each; the risk R25 c names).

The real candidates, scored by the bake-off. "Rules only" is the same run with round 1's rules and the prompt of before round 1 (the bake-off's child process, `bakeoff.child`, with `namer.PROMPT` set back), run to separate the prompt's effect from the rules'. "Round 1" is `references/results/2026-11-30-names-bakeoff-tuned.md`, whose commit line reads "with changes not committed" because it ran on the working tree that round 1's commit then recorded. Every run here ran alone on the machine, one candidate per process.

| Candidate | Run | Wrong values (issuer, parties) | Covered issuers | Covered parties | Median, p95 seconds | Peak memory |
| --- | --- | --- | --- | --- | --- | --- |
| qwen3-1.7b | before | 2, 2 | 7/23 (30.4%) | 30/45 (66.7%) | 4.24, 8.65 | 4.78 GiB |
| qwen3-1.7b | rules only | 0, 2 | 7/23 (30.4%) | 30/45 (66.7%) | 4.60, 9.56 | 4.57 GiB |
| qwen3-1.7b | round 1 | 3, 3 | 7/23 (30.4%) | 30/45 (66.7%) | 5.20, 9.82 | 4.55 GiB |
| qwen3-0.6b | before | 9, 1 | 5/23 (21.7%) | 24/45 (53.3%) | 4.11, 6.68 | 5.19 GiB |
| qwen3-0.6b | rules only | 0, 1 | 5/23 (21.7%) | 24/45 (53.3%) | 4.22, 6.84 | 4.98 GiB |
| qwen3-0.6b | round 1 | 0, 1 | 5/23 (21.7%) | 22/45 (48.9%) | 4.54, 7.23 | 4.98 GiB |

What each change did to the real numbers:

- **(b)** dropped every title, under both prompts: all 11 title values are gone, and no right value was lost. Neither model stopped answering with titles: under the new prompt the 1.7b model still answers "SOFTWARE DEVELOPMENT AGREEMENT" and "2025 National Pool Revenue Procedure", and the 0.6b model still answers all nine of its titles; the rule drops them.
- **(c)** gained no issuer for either model. The 1.7b model answers "Federal Register", the name of the publication in each notice's header line, for four of the five notices (a proposal: no rule backs it), and nothing for the fifth; the 0.6b model answers the header line ("Federal Register Volume 91, Number 216 (Tuesday, November 10, 2026)", no name shape) or nothing. Neither copies the agency from the `AGENCY:` line, which both now read. The one notice that had no place before is now asked (47 documents asked, 46 before).
- **(a)** made both candidates worse. For the 1.7b model it added 3 wrong issuer values and 1 wrong party value, and moved one covered party for another (NCC Escrow International Limited gained, Espacio Information Technology lost). For the 0.6b model it lost 2 covered parties net (Oakfield District Council, Brightwater University and Tribute Pharmaceuticals Inc. lost, GNS gained). It did not change the glued signature line (cause 2) it was written for. Reads were also slower with the longer prompt, which every read includes: median 4.60 to 5.20 seconds (1.7b) and 4.22 to 4.54 seconds (0.6b) against the rules-only runs.

#### Wrong values after round 1

| Candidate | File | Role | Wrong value | Passage (place) | Backed by |
| --- | --- | --- | --- | --- | --- |
| both | real/cuad-development-11.pdf | parties | OBA Seattle Software Developers | the between clause, as before (between) | party.between |
| qwen3-1.7b | real/cuad-distributor-11.pdf | parties | PRODUTOS DESCANSOURCE LATIN AMERICA, INC. | the glued signature line, as before (signature) | party.signature |
| qwen3-1.7b | real/cuad-outsourcing-11.pdf | parties | SLICON SMELTERS PTY LTD ESPACIO INFORMATION TECHNOLOGY, S.A. | the signature line `SLICON SMELTERS PTY LTD ESPACIO INFORMATION TECHNOLOGY, S.A.`, two side-by-side signature blocks read as one line, above a `By:` line (signature) | party.signature |
| qwen3-1.7b | real/cuad-outsourcing-11.pdf | issuer | EIT | `The invoices will be issued by EIT at the start of each term.` (issued-by) | issuer.issued-by |
| qwen3-1.7b | real/cuad-hosting-11.pdf | issuer | Blackwell Science Ltd | the front-page line `Blackwell Science Ltd`, which lists a party of the escrow agreement (opening) | issuer.letterhead |
| qwen3-1.7b | real/irs-a-24-05.pdf | issuer | The Government of the United States | the line `The Government of the United States provided a diplomatic notification, dated`, the first physical line of a sentence (opening) | issuer.letterhead |

The replies that changed with the prompt (the others in the first table are unchanged, and are dropped or backed as above):

| Candidate | File | Reply with the prompt before round 1 | Reply with round 1's prompt |
| --- | --- | --- | --- |
| qwen3-1.7b | real/cuad-outsourcing-11.pdf | `{"issuer": ["SLICON SMELTERS PTY LTD ESPACIO INFORMATION TECHNOLOGY, S.A."], "parties": ["EIT"]}` | `{"issuer": ["EIT"], "parties": ["SLICON SMELTERS PTY LTD ESPACIO INFORMATION TECHNOLOGY, S.A."]}` |
| qwen3-1.7b | real/cuad-hosting-11.pdf | `{"issuer": ["NCC ESCROW INTERNATIONAL LIMITED"], "parties": ["Owner's Name", "Owner's Registered Office", "Owner's Company Registration Number*", "Licensee's Name", "Licensee's Registered Office", "Licensee's Company Registration Number*", "Name Of Package"]}` | `{"issuer": ["Blackwell Science Ltd"], "parties": ["Ian Bannerman", "NCC ESCROW INTERNATIONAL LIMITED"]}` |
| qwen3-1.7b | real/irs-a-24-05.pdf | `{"issuer": ["Brightwater Savings Bank"], "parties": []}` | `{"issuer": ["The Government of the United States"], "parties": []}` |
| qwen3-0.6b | generated/mou-council.docx | `{"issuer": ["Brightwater Savings Bank"], "parties": ["Oakfield District Council", "Brightwater University"]}` | `{"issuer": ["Brightwater Savings Bank"], "parties": []}` |
| qwen3-0.6b | real/cuad-agency-agreements-11.pdf | `{"issuer": ["Brightwater Savings Bank"], "parties": ["Tribute Pharmaceuticals Inc."]}` | `{"issuer": ["Brightwater Savings Bank"], "parties": ["[INSERT NAME OF AGENT]", "[INSERT NAME OF U.S. AFFILIATE]"]}` |

"Brightwater Savings Bank" is the third example's letterhead, which neither document holds: it is dropped as unquoted under both prompts. In the 1.7b replies the prompt swapped the two roles in the outsourcing contract: "EIT" became an issuer, which a contract's "issued by" sentence backs (issuing cues other than "on behalf of" are not limited to documents that are not contracts), and the glued signature line became a party. In the hosting contract it named a party of the contract as the issuer, and the letterhead rule backs a front-page line that the reply does not also give as a party (R18 f). In the irs.gov announcement it took the first physical line of a sentence for a letterhead (an R17 e residual).

#### Verdict of Step 3

No candidate reaches zero wrong values with coverage of at least 0.5 for both roles. After round 1, qwen3-1.7b has 6 wrong values (3 issuer, 3 parties) with coverage 30.4% (issuer) and 66.7% (parties); qwen3-0.6b has 1 wrong value (parties) with coverage 21.7% and 48.9%. With round 1's rules and the earlier prompt, the run with the fewest wrong values, neither reaches it either: qwen3-1.7b has 2 wrong values (both parties) at 30.4% and 66.7%, and qwen3-0.6b 1 wrong value at 21.7% and 53.3%. In every run the issuer coverage of both candidates is below 0.5, while the rules allow 56.5% (oracle). Under the plan's Step 3.3, Task 15 stops here and the numbers go to the owner.

### Round 2 (ruling R26)

#### The gate the owner set

After round 1 the owner changed the gate (R26 a; the spec's section 9 and the plan's Task 15 Step 3 and Task 16 Step 2 say so): zero wrong values on chunks for issuer and for parties, and coverage of at least 0.5 for parties. Issuer coverage is reported with no floor: most issuers of the tuning set are named only where these rules do not look (a Federal Register notice's `AGENCY:` field, or the subject of a sentence such as "the IRS published"). The winner, among candidates within 6 GiB of peak resident memory that have zero wrong values and parties coverage of at least 0.5, is the one with the highest parties coverage, then the higher issuer coverage, then the lower median seconds.

#### The changes

Each rule of (c) was made test first in `tests/test_names.py` (section "Task 15, tuning round 2 (R26)"), with the tuning set's own passages (the two-column signature pages of `real/cuad-distributor-11.pdf` and `real/cuad-outsourcing-11.pdf`, the between clause of `real/cuad-development-11.pdf`, the "issued by" sentence of `real/cuad-outsourcing-11.pdf`, the opening lines of `real/irs-a-24-05.pdf`) and small invented ones. Each test of what a rule refuses failed before the rule existed, and fails again when that rule alone is taken out (checked by mutation); the tests of what each rule keeps passed before and pass after. The rules digest is pinned again; `NAMES_VERSION` stays "1" (R3).

- **(b) The revert.** Round 1's prompt (R25 a) made both models worse, and the `AGENCY:` field (R25 c) gained no issuer for either model; in the over-reaching measures it let through agency names cut at "and" or "or" and copies of the field with its parent body. Both are reverted: `namer.PROMPT` is again its text at c3915fe, and `places.FIELD_CUES`, `places.line_start`, `places.field_cues`, `names._after_field` and their tests are gone. The document-type words (R25 b) stay. The model input is again byte for byte the one before round 1, for all 48 documents, and the prompt is the same, so the replies are those of the bake-off before tuning.
- **(c)(i) Two signature blocks side by side** (`names._side_by_side`, `names._NAME_CUE`). When the cue line directly below a signature line holds two or more "By:" or "Name:" cues, each starting a word, in any case and with whitespace collapsed ("By: By: /s/ Marcelo Hirsch", "Name: Dr B.E.N. Ollivier Name: Carlos Lafitte Pradal", and also "By: ... Name: ..."), the line above is two blocks read as one: party.signature backs nothing from it, neither the whole line nor a "For and on behalf of" name. Reason: the glued line `PRODUTOS DESCANSOURCE LATIN AMERICA, INC.` (round 1's cause 2) and the glued `SLICON SMELTERS PTY LTD ESPACIO INFORMATION TECHNOLOGY, S.A.`, both above such a cue line. Cost: a right name above two blocks, such as `XPLORE TECHNOLOGIES CORPORATION OF AMERICA` above `By: /s/ Alex Castaneda By: /s/ Victor Perez` in the same contract.
- **(c)(ii) Trade-name and former-name markers** (`names.TRADE_MARKERS`, `names._trade_marked`). A cleaned reply name whose first word, case-folded and without a trailing ",", ":", ";" or full stop, is one of dba, d/b/a, d.b.a., oba, fka, f/k/a, aka, a/k/a, t/a is dropped, as no value and no proposal. As for the document-type words, the check runs on the name after its leading lower-case words are removed (R17 a), so a lower-case "dba" is cleaned off like any leading lower-case word and what follows it stands alone. Reason: `OBA Seattle Software Developers`, round 1's cause 3, the one wrong value both models gave.
- **(c)(iii) Two names run together** (`names._run_together`). A cleaned reply name in which a legal suffix written with a capital is followed by a word that starts with a capital and is not a legal suffix, a link or a particle (links and particles in any case, so "CORPORATION OF AMERICA" and "S.A. DE C.V." stay one name) is dropped. Reason: `SLICON SMELTERS PTY LTD ESPACIO INFORMATION TECHNOLOGY, S.A.`, which the 1.7b model gave as an issuer under the earlier prompt and as a party under round 1's. Cost: a name in which a suffix is followed by a capitalised word ("Acme AG London Branch").
- **(c)(iv) Issuing cues outside contracts only.** Every issuing cue ("issued by", "published by", "prepared by", "by order of", and "on behalf of" in any spelling) backs an issuer only in a document with no between place and no role definition; R17 (c) limited only "on behalf of". Reason: `The invoices will be issued by EIT at the start of each term.` backed EIT, a party, as the issuer of its contract. Cost: a contract one of whose parties issues it by such a sentence, and any other document with a sentence that says "between ... and ..." (a notice that says "open between nine and three" has a between place and counts as a contract). `test_an_issuer_is_backed_in_a_notice_only_when_it_has_no_between_place` records that cost.
- **(c)(v) A letterhead line that ends mid-sentence** (`names._letterhead`). issuer.letterhead refuses a line whose last word is an all-letter word that starts in lower case and is not a legal suffix, or that ends in ",". Reason: `The Government of the United States provided a diplomatic notification, dated`, the first physical line of a sentence, backed as a letterhead (an R17 e residual). Cost: a letterhead line that ends in a lower-case word ("12 rue de la paix").

#### Measured effect

Oracle and greedy (as in round 1), covered entities of the labelled ones and wrong values, after each change in the order above; each column adds one change to the one before.

| Measure, role | 5393ee9 (round 1) | After (b) | + (i) | + (ii) | + (iii) | + (iv) | + (v): round 2 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| oracle, issuer | 13/23 (56.5%), 0 wrong | 8/23 (34.8%), 0 wrong | 8/23, 0 wrong | 8/23, 0 wrong | 8/23, 0 wrong | 8/23, 0 wrong | 8/23 (34.8%), 0 wrong |
| oracle, parties | 34/45 (75.6%), 0 wrong | 34/45, 0 wrong | 33/45 (73.3%), 0 wrong | 33/45, 0 wrong | 33/45, 0 wrong | 33/45, 0 wrong | 33/45 (73.3%), 0 wrong |
| greedy, issuer | 12/23 (52.2%), 39 wrong | 8/23, 36 wrong | 8/23, 36 wrong | 8/23, 36 wrong | 8/23, 36 wrong | 6/23 (26.1%), 34 wrong | 6/23, 29 wrong |
| greedy, parties | 27/45 (60.0%), 20 wrong | 27/45, 20 wrong | 26/45 (57.8%), 20 wrong | 26/45, 19 wrong | 26/45, 19 wrong | 26/45, 19 wrong | 26/45, 19 wrong |
| greedy-iss, issuer | 12/23, 65 wrong | 8/23, 62 wrong | 8/23, 62 wrong | 8/23, 62 wrong | 8/23, 62 wrong | 8/23, 60 wrong | 8/23, 49 wrong |
| fields-iss, issuer | 13/23, 99 wrong | 8/23, 92 wrong | 8/23, 92 wrong | 8/23, 92 wrong | 8/23, 92 wrong | 8/23, 90 wrong | 8/23, 78 wrong |

- **(b)** loses the 5 agencies the `AGENCY:` field covered for the oracle (13/23 back to 8/23, round 1's "after (b)") and the wrong values it let through (39 to 36, 65 to 62, 99 to 92). No real model had copied an agency from that field.
- **(i)** loses `XPLORE TECHNOLOGIES CORPORATION OF AMERICA` (oracle and greedy), its cost. The glued line it was made for is no greedy phrase (the greedy reader stops at the comma before "INC.").
- **(ii)** removes `OBA Seattle Software Developers` (greedy, party.between).
- **(iii)** changes no value of the oracle or greedy readers: none of the names it drops was backed.
- **(iv)** removes `EIT` (`real/cuad-outsourcing-11.pdf`) and `Exchange` (`real/fr-2026-23088.html`, whose text has a between place) from every over-reaching reader. The greedy reader also loses Pennine Borough Council and Harbour Valley Water Authority: both notices say "between ... and ..." and so count as contracts, and the greedy reader gives every phrase as a party too, so R18 (f) refuses their letterhead and only "issued by" had backed them. The oracle keeps both by their letterhead.
- **(v)** removes 5, 11 and 12 wrong letterhead values of the three over-reaching readers (the first words of sentences, such as "This", "Generally", "July", "The Government of the United States"). One more changes its rule but stays wrong in all three: `Dear Dr Hale` (`generated/letter-supplier.docx`), refused as a letterhead now, is still backed as issuer.signature, because that short letter's salutation is also one of its last lines.

The real candidates, scored by the bake-off (`references/results/2026-11-30-names-bakeoff-round2.md`; its commit line reads "5393ee9 ... with changes not committed" because it ran on the working tree that round 2's commit then recorded). It ran alone on the machine, one candidate per process.

| Candidate | Run | Wrong values (issuer, parties) | Covered issuers | Covered parties | Median, p95 seconds | Peak memory |
| --- | --- | --- | --- | --- | --- | --- |
| qwen3-1.7b | before tuning | 2, 2 | 7/23 (30.4%) | 30/45 (66.7%) | 4.24, 8.65 | 4.78 GiB |
| qwen3-1.7b | round 1 | 3, 3 | 7/23 (30.4%) | 30/45 (66.7%) | 5.20, 9.82 | 4.55 GiB |
| qwen3-1.7b | round 2 | 0, 0 | 7/23 (30.4%) | 29/45 (64.4%) | 4.92, 9.78 | 4.51 GiB |
| qwen3-0.6b | before tuning | 9, 1 | 5/23 (21.7%) | 24/45 (53.3%) | 4.11, 6.68 | 5.19 GiB |
| qwen3-0.6b | round 1 | 0, 1 | 5/23 (21.7%) | 22/45 (48.9%) | 4.54, 7.23 | 4.98 GiB |
| qwen3-0.6b | round 2 | 0, 0 | 5/23 (21.7%) | 24/45 (53.3%) | 4.60, 7.41 | 4.98 GiB |

The numbers of round 2 per candidate and role:

| Candidate | Role | Right values | Wrong values | Covered entities | Coverage | Proposals right, wrong |
| --- | --- | --- | --- | --- | --- | --- |
| qwen3-1.7b | issuer | 7 | 0 | 7 of 23 | 30.4% | 1, 23 |
| qwen3-1.7b | parties | 29 | 0 | 29 of 45 | 64.4% | 5, 7 |
| qwen3-0.6b | issuer | 5 | 0 | 5 of 23 | 21.7% | 0, 6 |
| qwen3-0.6b | parties | 24 | 0 | 24 of 45 | 53.3% | 4, 0 |

Both candidates were asked about 46 documents, with no read failed or timed out; the names they gave that the text does not hold were 5 (1.7b) and 20 (0.6b), as before tuning. Seconds per document, maximum: 16.04 (1.7b) and 8.43 (0.6b). Wall time: 449 s and 306 s. The times change from run to run; the replies do not.

What each change did to the real numbers. The model input and the prompt are those before tuning, so the replies are the bake-off's before tuning, and each difference from that run is a rule's. The recorded replies, replayed through the rules one change at a time, give the same values the bake-off scored.

- **(b)** with R25 (b): the 2 titles of the 1.7b model and the 9 of the 0.6b model are dropped, as in round 1's rules-only runs. Against round 1, the prompt's 3 wrong issuer values and 1 wrong party value of the 1.7b model are gone, and the 0.6b model has its 2 parties back (22/45 to 24/45). With no `AGENCY:` place, `real/fr-2026-22972.html` has no place again (46 documents asked, 47 in round 1).
- **(i)** `PRODUTOS DESCANSOURCE LATIN AMERICA, INC.` (1.7b) is now a proposal, no value. `XPLORE TECHNOLOGIES CORPORATION OF AMERICA` (1.7b) is a proposal too: the 1.7b model's parties go from 30/45 to 29/45, the rule's cost. Nothing changes for the 0.6b model.
- **(ii)** `OBA Seattle Software Developers` is dropped for both models: the last wrong value of the 0.6b model.
- **(iii)**, **(iv)** and **(v)** change no value of these replies. They close the wrong values that round 1's prompt drew from the 1.7b model: replayed through round 2's rules, its replies of round 1 lose `SLICON SMELTERS PTY LTD ESPACIO INFORMATION TECHNOLOGY, S.A.` (to (i) first, and to (iii) on its own), `EIT` (to (iv)) and `The Government of the United States` (to (v)). (iii) also drops three wrong proposals of the 1.7b model: the glued signature line, which it gives with this prompt as the issuer of the outsourcing contract, and two field labels of the escrow contract, "Owner's Company Registration Number*" and "Licensee's Company Registration Number*" (the legal suffix "Company" followed by "Registration"). Its issuer proposals wrong go from 24 to 23, and its party proposals wrong from 9 (8 before tuning, and one from (i)) to 7.

#### Wrong values after round 2

None, for either candidate and either role.

One wrong value of round 1 is not closed by a rule of round 2: `Blackwell Science Ltd` as the issuer of `real/cuad-hosting-11.pdf`, backed as issuer.letterhead by the front-page line `Blackwell Science Ltd`. Only round 1's prompt drew it (`{"issuer": ["Blackwell Science Ltd"], "parties": ["Ian Bannerman", "NCC ESCROW INTERNATIONAL LIMITED"]}`): a party of the contract named as its issuer, which R18 (f) refuses only when the reply also gives the name as a party or the name is a role definition's. With the prompt of round 2 the 1.7b model names "NCC ESCROW INTERNATIONAL LIMITED" as that contract's issuer instead, which no rule backs in a contract (it stands in a role definition and after "Signed on behalf of"): a proposal.

#### Verdict of Step 3, under the owner's gate

Both candidates pass on the tuning set: zero wrong values for issuer and for parties, and parties coverage of at least 0.5 (qwen3-1.7b 64.4%, qwen3-0.6b 53.3%), both within 6 GiB (4.51 GiB and 4.98 GiB). Issuer coverage, reported with no floor: 30.4% and 21.7%. By the winner rule, the highest parties coverage, the winner is **qwen3-1.7b**.

### Round 3 (ruling R27)

#### Why

The gate is zero wrong values on held-out set A, scored once. After round 2, its skeptic wrote 25 small documents in shapes the held-out sources take but the tuning set does not show (contracts with a trade name, a limited partnership, a German GmbH & Co. KG and a trust company as parties, two-column signature pages; letters and notices that say "between"; irs.gov announcements whose first sentence names two bodies; Federal Register notices), and read them with both candidates as the stage does (`places`, `model_input`, `LocalNamer`, greedy decoding). The documents are invented, are in no reference set and are not committed. Replayed through round 2's rules, those replies put wrong values on chunks along paths the tuning set had not opened, and R26 (c)(iii) dropped real names. R27 closes the paths before the one score; each change is a general rule.

Each change was made test first in `tests/test_names.py` (section "Task 15, tuning round 3 (R27)"), with the skeptic's passages and small invented ones. Each test of what a rule refuses, and of what it gives back that round 2 refused, failed before the change; the tests of what a rule keeps passed before and pass after; and each test fails again when its rule alone, or the part of it the test is about, is taken out (checked by mutation, one mutation per part: each formation cue, "by and between", "This" and its word boundary, the enumerator and the quote before it, the document word before "between" and its plural, the between-sentence precondition, which places' sentences count for a contract, the cue words' boundaries and their place before "between", the marker's position and brackets, each letterhead word, the bare-word stripping). The between place is unchanged, and so is the model input: byte for byte the same for all 48 tuning documents (SHA-256 of the 48 inputs compared at f1cfe21 and after). The prompt is unchanged too, so the bake-off's replies are those of round 2, and every difference from round 2 is a rule's. The rules digest is pinned again (`0a470dd3...`, with the new constants `FORMATION_CUES`, `LETTERHEAD_WORDS` and the patterns the new rules use); `NAMES_VERSION` stays "1" (R3).

#### The changes

- **(a) R26 (c)(iii) is removed** (`names._run_together` and its tests). Reason: it dropped real legal forms, as no value and no proposal. The skeptic's supply agreement is made "by and between Riverside Energy Partners Limited Partnership, a Delaware limited partnership ("Buyer"), and Kessler Maschinenbau GmbH & Co. KG, a limited partnership organized under the laws of Germany ("Supplier")": the 1.7b model gave both parties exactly, and both were dropped ("Limited" then "Partnership", "Co." then "KG"); so was "Deutsche Bank Trust Company Americas" in its escrow agreement. R26 (c)(i) already closes the two-column signature line (iii) was made for: `SLICON SMELTERS PTY LTD ESPACIO INFORMATION TECHNOLOGY, S.A.` as a party is a proposal under (i) (now a case of (i)'s test), and as the issuer of a contract no rule backs it. A new test checks that such names are backed again (between, letterhead and signature). Cost: none known; a reply that runs two names together with clean edges is the R17 (e) residual it was before round 2.
- **(b) A trade-name or former-name marker anywhere in a name** (`names._trade_marked`). A cleaned reply name is dropped, as no value and no proposal, when any of its words, case-folded, with an opening bracket or quote before it and a closing one, ",", ";", ":" or a full stop after it ignored, is one of dba, d/b/a, d.b.a., oba, fka, f/k/a, aka, a/k/a, t/a. R26 (c)(ii) looked only at the first word. Reason: the skeptic's reseller agreement is made "by and between Summit Outdoor Holdings, Inc. d/b/a TrailPeak Gear ("Reseller") and Glacier Optics Corp.": both models gave "Summit Outdoor Holdings, Inc. d/b/a TrailPeak Gear" as a party, and party.between backed it (its edges are clean), a wrong value; its signature line `SUMMIT OUTDOOR HOLDINGS, INC. d/b/a TRAILPEAK GEAR` would back the same shape above "By:". The name before the marker stays whole ("Summit Outdoor Holdings, Inc." is backed: a marker is a clean stop). Cost: a real name that holds one of these words.
- **(c) Formation sentences** (`names._formation`, `names.FORMATION_CUES`). A formation sentence is a between sentence (`places._between`) that holds "by and between", or "made", "entered into", "executed" or "dated" anywhere before its "between", or that starts (after an enumerator or a quote) with "This" in any case and holds a document word (R25 b, a final "s" allowed) before its "between"; words are compared whole, on whitespace-collapsed, lower-cased text. party.between backs only inside a formation sentence, and a document counts as a contract (for every gate that asks: the issuing cues, issuer.signature, party.signature, R18 f) only when it has a role definition or a formation sentence among the sentences of its between and issued-by places, the sentences party.between may back in (a definition passage implies a role definition). The between place and the model input are unchanged. Reason: the skeptic's broker letter says "The premium agreed between Northern Shield Insurance plc and Doyle Joinery for the coming year is £1,240.", and party.between backed "Northern Shield Insurance plc", which the 1.7b model gave as a party of a letter; its notice says "The car park will be closed between 6 January and 28 February 2027", which made it a contract, so "This notice is issued by Ashworth District Council" backed no issuer for either model. In the tuning set six documents counted as contracts only by such a sentence (`generated/notice-roadworks.pdf`, `generated/notice-water.docx`, `real/fr-2026-23088.html`, `real/fr-2026-23325.html`, `real/irs-a-24-05.pdf`, `real/irs-n-26-01.pdf`: dates, "relaid between the bridge and the market square", "nexus between", "liaison between", "Convention between", "parity between"). No other document changes: every other document with a between place has a role definition or a formation sentence, and `real/cuad-development-11.pdf`, the one contract with no role definition, has one ("is made December 3rd, 2018 ... by and between"). Cost: parties named in a between sentence with no formation cue ("Agreement between Acme Ltd and Beta Corp."; "the parties hereto ... between"); and a document that is not a contract by this test opens its issuing cues and issuer.signature again (see the measured effect).
- **(d) The rest of a letterhead line** (`names._letterhead`, `names.LETTERHEAD_WORDS`), superseding R26 (c)(v). issuer.letterhead backs a name only when the rest of its line after the name holds no all-letter word that starts in lower case (a word is a whitespace token without the characters that are not letters or digits at either end), other than the links of, the, for, and, at, in, on, & and the contact words tel, fax, email, phone, mobile, web, www. A line that ends in "," is a letterhead again. Reason: the skeptic's irs.gov announcement and notice start "The Department of the Treasury and the Internal Revenue Service announce that Canada" and "The Internal Revenue Service and the Department of the Treasury intend to issue Notice": the 1.7b model gave the two bodies run together as the issuer, and issuer.letterhead backed them, because R26 (c)(v) looked only at the line's last word, capitalised here. Cost: letterhead lines with lower-case prose or "registered in England".

#### Measured effect

Oracle and greedy (as in rounds 1 and 2), covered entities of the labelled ones and wrong values, after each change in the order above; each column adds one change to the one before.

| Measure, role | f1cfe21 (round 2) | + (a) | + (b) | + (c) | + (d): round 3 |
| --- | --- | --- | --- | --- | --- |
| oracle, issuer | 8/23 (34.8%), 0 wrong | 8/23, 0 wrong | 8/23, 0 wrong | 8/23, 0 wrong | 8/23 (34.8%), 0 wrong |
| oracle, parties | 33/45 (73.3%), 0 wrong | 33/45, 0 wrong | 33/45, 0 wrong | 33/45, 0 wrong | 33/45 (73.3%), 0 wrong |
| greedy, issuer | 6/23 (26.1%), 29 wrong | 6/23, 29 wrong | 6/23, 29 wrong | 8/23 (34.8%), 37 wrong | 8/23 (34.8%), 32 wrong |
| greedy, parties | 26/45 (57.8%), 19 wrong | 26/45, 19 wrong | 26/45, 19 wrong | 26/45, 17 wrong | 26/45 (57.8%), 17 wrong |
| greedy-iss, issuer | 8/23, 49 wrong | 8/23, 49 wrong | 8/23, 49 wrong | 8/23, 52 wrong | 8/23, 45 wrong |
| fields-iss, issuer | 8/23, 78 wrong | 8/23, 78 wrong | 8/23, 78 wrong | 8/23, 84 wrong | 8/23, 77 wrong |

- **(a)** and **(b)** change no value of the oracle or greedy readers. Round 2 found that (iii) changed none; the only marker in the passages the tuning set's models read is the "OBA" that starts `OBA Seattle Software Developers` (`real/cuad-development-11.pdf`), which R26 (c)(ii) already drops.
- **(c)** The greedy reader covers Pennine Borough Council and Harbour Valley Water Authority again (issuer.issued-by): their notices are no longer contracts (round 2's (iv) had lost them). It adds 8 wrong issuer values: 3 new paths, `Exchange` (`real/fr-2026-23088.html`, "which Items have been prepared by the Exchange.", issuer.issued-by), `GEMX` (the same notice, "the ORF is collected by OCC on behalf of GEMX", issuer.issued-by) and `Transport Commission` (`generated/notice-roadworks.pdf`, the signature place's wrapped line `Transport Commission.`, issuer.signature), and 5 letterhead values that R18 (f) had refused only because the greedy reader also gives every phrase as a party of what counted as a contract (`Part II`, `Subpart A`, `Hungary Tax Treaty`, `Government of the Hungarian People’s Republic for the Avoidance of Double Taxation` in `real/irs-a-24-05.pdf`, `Part III` in `real/irs-n-26-01.pdf`; greedy-iss, which takes the parties from the labels, already counted these). greedy-iss and fields-iss add the 3 new paths, and fields-iss 3 long lines of `real/irs-n-26-01.pdf`'s signature place as issuer.signature. The greedy parties lose 2 wrong values: `Ombuds` (`real/fr-2026-23325.html`, "act as a liaison between the Commission and ...") and `Government of the United States of America` (`real/irs-a-24-05.pdf`, "Convention between the Government of the United States of America and the").
- **(d)** removes letterhead values whose line goes on in prose: `Clinic Opening Hours` (`generated/circular-clinics.md`), `How` (`generated/guidance-filing.md`), `Anticipated Applicability Date for Future Final Regulations Relating`, `This` and `Section` (`real/irs-a-25-02.pdf`), and for greedy-iss and fields-iss also `Dated` twice (`real/cuad-ip-11.pdf`, `real/cuad-license-agreements-11.pdf`) and `This Agreement is made between Northgate Foods plc` (fields-iss). `Dear Dr Hale` (`generated/letter-supplier.docx`) stays wrong in all three, now as issuer.letterhead instead of issuer.signature: its line `Dear Dr Hale,` ends in ",", which R26 (c)(v) refused and R27 (d) does not. fields-iss also gains `States’ Notification of Termination of 1979 Tax Convention with Hungary` (`real/irs-a-24-05.pdf`, the heading line `... with Hungary (July 15,`), for the same reason: a heading line as an issuer, the R18 residual.

The skeptic's recorded replies, replayed through the rules at f1cfe21 and after round 3:

| Skeptic's document | Value (role) | Given by | f1cfe21 | Round 3 | Change |
| --- | --- | --- | --- | --- | --- |
| reseller agreement | Summit Outdoor Holdings, Inc. d/b/a TrailPeak Gear (party) | both models | party.between, wrong | dropped | (b) |
| supply agreement | Riverside Energy Partners Limited Partnership, Kessler Maschinenbau GmbH & Co. KG (party) | qwen3-1.7b | dropped | party.between, right | (a) |
| escrow agreement | Deutsche Bank Trust Company Americas (party) | qwen3-1.7b | dropped | proposal (its sentence says "by and among", no between place) | (a) |
| broker letter | Northern Shield Insurance plc (party) | qwen3-1.7b | party.between, wrong | proposal | (c) |
| car park notice | Ashworth District Council (issuer) | both models | proposal (a "contract") | issuer.issued-by, right | (c) |
| irs.gov announcement | The Department of the Treasury and the Internal Revenue Service (issuer) | qwen3-1.7b | issuer.letterhead, wrong | proposal | (d) |
| irs.gov notice | The Internal Revenue Service and the Department of the Treasury (issuer) | qwen3-1.7b | issuer.letterhead, wrong | proposal | (d) |
| short letter | Fenwick and Marsh Ltd (issuer) | both models | issuer.signature, right | issuer.letterhead, right | (d) |

Two wrong values of the skeptic's replies stay, and no rule of R27 is meant to close them: in a solicitor's letter, "the lease made between Mill Lane Estates Limited and Patel Foods Ltd dated 1 May 2019" is a formation sentence by R27 (c) ("made" before "between"), so party.between backs "Patel Foods Ltd" (both models) and "Mill Lane Estates Limited" (qwen3-0.6b) as parties of a letter; and a private letter ruling's first line `Internal Revenue Service Department of the Treasury`, two bodies on one letterhead line with nothing after them, is backed whole as issuer.letterhead (both models).

The real candidates, scored by the bake-off (`references/results/2026-11-30-names-bakeoff-round3.md`; its commit line reads "f1cfe21 ... with changes not committed" because it ran on the working tree that round 3's commit then recorded). It ran alone on the machine, one candidate per process.

| Candidate | Run | Wrong values (issuer, parties) | Covered issuers | Covered parties | Median, p95 seconds | Peak memory |
| --- | --- | --- | --- | --- | --- | --- |
| qwen3-1.7b | round 2 | 0, 0 | 7/23 (30.4%) | 29/45 (64.4%) | 4.92, 9.78 | 4.51 GiB |
| qwen3-1.7b | round 3 | 0, 0 | 7/23 (30.4%) | 29/45 (64.4%) | 5.02, 10.60 | 4.52 GiB |
| qwen3-0.6b | round 2 | 0, 0 | 5/23 (21.7%) | 24/45 (53.3%) | 4.60, 7.41 | 4.98 GiB |
| qwen3-0.6b | round 3 | 0, 0 | 5/23 (21.7%) | 24/45 (53.3%) | 4.44, 7.50 | 4.98 GiB |

The numbers of round 3 per candidate and role:

| Candidate | Role | Right values | Wrong values | Covered entities | Coverage | Proposals right, wrong |
| --- | --- | --- | --- | --- | --- | --- |
| qwen3-1.7b | issuer | 7 | 0 | 7 of 23 | 30.4% | 1, 24 |
| qwen3-1.7b | parties | 29 | 0 | 29 of 45 | 64.4% | 5, 9 |
| qwen3-0.6b | issuer | 5 | 0 | 5 of 23 | 21.7% | 0, 6 |
| qwen3-0.6b | parties | 24 | 0 | 24 of 45 | 53.3% | 4, 0 |

Both candidates were asked about 46 documents, with no read failed or timed out; the names they gave that the text does not hold were 5 (1.7b) and 20 (0.6b), as in round 2. Seconds per document, maximum: 16.14 (1.7b) and 8.40 (0.6b). Wall time: 296 s and 252 s. The times change from run to run; the replies do not.

What each change did to the real numbers: the values on chunks, the coverage and the missed entities of both candidates are those of round 2, for every document. The only difference is in the 1.7b model's proposals, from (a): with R26 (c)(iii) gone, three wrong proposals it had dropped are back, as before round 2 (issuer proposals wrong 23 to 24, party proposals wrong 7 to 9): the glued signature line `SLICON SMELTERS PTY LTD ESPACIO INFORMATION TECHNOLOGY, S.A.`, which this model gives as the issuer of `real/cuad-outsourcing-11.pdf` (no rule backs an issuer of a contract there), and the field labels "Owner's Company Registration Number*" and "Licensee's Company Registration Number*" of `real/cuad-hosting-11.pdf`. (b), (c) and (d) change no value on a chunk and no count for these replies.

Tests changed from rounds 1 and 2, and why:

- `test_the_line_above_two_signature_blocks_side_by_side_backs_no_party` (R26 c i) also takes `real/cuad-outsourcing-11.pdf`'s glued line, which R27 (a) leaves to (i) alone.
- `test_the_real_glued_signature_line_is_dropped`, `test_two_names_run_together_in_a_between_clause_are_dropped`, `test_two_names_run_together_on_a_letterhead_line_are_dropped` and `test_a_suffix_inside_one_name_keeps_it` (R26 c iii) are removed with the rule.
- `test_a_marker_inside_a_longer_word_or_later_in_the_name_keeps_it` (R26 c ii) is renamed `test_a_marker_inside_a_longer_word_keeps_the_name` and loses "Beta Shops DBA": a later marker drops the name (R27 b).
- `test_an_issuer_is_backed_in_a_notice_only_when_it_has_no_between_place` (R17 d, R26 c iv) is renamed `..._when_it_has_no_formation_sentence`: a notice whose between sentence gives opening hours backs its issuer now, and one with a formation sentence does not (R27 c).
- `test_a_name_that_runs_on_across_a_line_break_is_not_whole` (R16 a) and `test_a_name_after_by_outside_the_signature_place_does_not_make_a_signatory_party` (R18 e) put their between clause in a formation sentence ("This Agreement is made between", "made between"), so that they still test what their names say (R27 c).
- `test_a_letterhead_line_that_ends_mid_sentence_backs_no_issuer` (R26 c v) loses "Acme Ltd," and "Acme Ltd, 12 High Street,": a line that ends in "," is a letterhead under R27 (d).
- `test_the_rules_digest_follows_the_document_words_and_trade_markers` also follows the new constants, and `test_the_names_version_pins_the_rules` pins the new digest.

#### Wrong values after round 3

None, for either candidate and either role.

#### Verdict of Step 3, under the owner's gate

Both candidates pass on the tuning set: zero wrong values for issuer and for parties, and parties coverage of at least 0.5 (qwen3-1.7b 64.4%, qwen3-0.6b 53.3%), both within 6 GiB (4.52 GiB and 4.98 GiB). Issuer coverage, reported with no floor: 30.4% and 21.7%. By the winner rule (R26 a), the highest parties coverage, the winner is **qwen3-1.7b**: median 5.02 seconds, p95 10.60 seconds and maximum 16.14 seconds per document, peak resident memory 4.52 GiB.

### Round 4 (ruling R28)

#### Why

Round 3's skeptic wrote 36 more small documents in shapes the held-out sources take (Federal Register notices of a filed or lodged agreement, a consent decree, a memorandum of understanding and a computer matching agreement; irs.gov guidance that describes a closing agreement or an advance pricing agreement; memos and letters about an agreement between others; amendments and a deed of variation; contracts with "a.k.a.", "n/k/a", "f.k.a.", "trading as", "doing business as" and "formerly"; a contract on a party's letterhead; staggered two-column signature pages) and read them with the candidates as the stage does. Replayed through round 3's rules, those replies and round 2's skeptic's put 39 wrong values on chunks. Most came from R27 (c): its formation cues ("made", "entered into", "executed", "dated", "by and between", and "This" with any document word) stand as often in a sentence that describes an agreement between others as in one that forms the document (16 party values), and its single contract test let the issuing cues, signature lines and letterheads of amendments and of a contract name their parties as issuers (11); 3 were names glued by "n/k/a", and 9 are letterhead lines no rule of R28 is about. R28 replaces the single contract test with two (a role definition alone, as a Federal Register notice writes one for a short name, no longer makes parties) and closes the other paths; the documents are invented, are in no reference set and are not committed. This is the last tuning round (R28 h).

Each change was made test first in `tests/test_names.py` (section "Task 15, tuning round 4 (R28)": 36 tests, 177 cases), with the skeptics' passages and small invented ones. Of the 177 cases, 102 fail at 91afee0; the other 75 are tests of what a rule keeps and the gap tests of parts that existed before (the start of "This", `_bare_word`'s two ends, the marker's left and right characters), which pass before and fail under their mutation. Every new or changed rule part was then taken out on its own, one mutation at a time (101 mutations: each contract word, each title link, the article test and its case, the digit, the empty-word skip, the enumerator, the start of "This", the first document word, the last "between", the between-sentence precondition, "memorandum of understanding", "of agreement" and "letter agreement" and that each must follow directly, the plural, the party test on party.definition and on party.signature and both at once, party.between's formation sentence of a between or issued-by place, the issuer gate's three parts, the letterhead gate, R18 (f)'s test and reason, each new marker and phrase, the phrases' word boundaries and case, each of the marker's 7 left and 11 right characters, each letterhead link ending, "&", the bare word and case of that ending, the staggered cue, its sameness, its case and its adjacency, and `_bare_word`'s two strips): each one fails at least one test. `places.py` is unchanged, and so is the model input: byte for byte the same for all 48 tuning documents (SHA-256 of the 48 inputs `a26f05d1fadd7ebc...` at 91afee0 and after). The prompt is unchanged too, so the bake-off's replies are those of rounds 2 and 3, and every difference is a rule's. The rules digest is pinned again (`e70d59b0bd2824fb...`, with the new constants `CONTRACT_WORDS`, `TITLE_LINKS`, `TRADE_PHRASES` and `LETTERHEAD_LINKS`; `FORMATION_CUES`, `_LEADING_QUOTES`, `_THIS` and `_LETTERS` are gone); `NAMES_VERSION` stays "1" (R3).

#### The changes

- **(a) The formation sentence** (`names._formation`, `names._contract_word`, `names.CONTRACT_WORDS`, `names.TITLE_LINKS`), superseding R27 (c)'s definition. A formation sentence is a between sentence (`places._between`) that, after an optional enumerator ("1.", "(a)") and opening quotes, either (i) starts with "This" in any case, or (ii) starts with a title: every word up to and including the first document word starts with a capital letter or a digit or is one of the links of, to, and, for, the ("&" has no letter, so its word is empty and skipped), and the first word is not "The", "A" or "An" (compared case-folded, so "THE" is an article too). Either way the first document word (R25 b, a final "s" allowed) stands before the sentence's last "between" and is a contract word: agreement, contract, licence, license, lease, deed, amendment, addendum, schedule, exhibit, annex, appendix, terms, conditions, statement; "memorandum" only directly before "of understanding" or "of agreement", "letter" only directly before "agreement". A word is a whitespace token without the characters that are not letters or digits at either end (`_bare_word`). R27 (c)'s cues no longer make one. party.between still backs only inside a formation sentence. Cases it closes: "Notice is hereby given that ... the Department of Justice lodged a proposed Settlement Agreement, dated ..., between the United States and Riverbend Chemical Corporation" ("Notice" is the first document word, no contract word), "Take notice that ... Ridgeline Pipeline, LLC submitted an executed ... Agreement between", "The proposed Consent Decree, entered into between" (an article first), "This revenue procedure provides the form of closing agreement entered into between the Internal Revenue Service and a sponsor", "This memorandum summarises the Supply Agreement dated ... between", "This letter confirms the premium agreed between", "the lease made between Mill Lane Estates Limited and Patel Foods Ltd" (round 2's solicitor's letter, which round 3 left open), "Description: Northbrook Solar LLC submits a ... Agreement, dated ..., between", "We have reviewed the credit agreement made between". It also makes the heading "Amendment to the distribution agreement between Kestrel Tools plc and Hollis Brothers Limited" a formation sentence (a title whose first word is a contract word): its parties are backed, and its "Signed for and on behalf of" lines no longer back them as issuers. Reading of the ruling: "every word up to the first document word" includes the document word itself, so "Any agreement between the United States and ..." or "Supply terms between ..." is no title (a lower-case document word starts no title).
- **(b) Two contract tests** (`names._Context.parties`, `names._Context.contract`, `names._Context.letterhead`), superseding R27 (c)'s single test.
  - The party test: a document makes parties only when one of its between or issued-by places holds a formation sentence. party.definition and party.signature back only in such a document, and party.between only inside a formation sentence that a between or issued-by place holds (a formation sentence read only as a definition passage backs no party.between). A role definition alone makes no parties. Case it closes: a Federal Register notice that defines short names (`Acme Advisers LLC (the "Adviser")`), whose names party.definition backed as parties.
  - The issuer gate: issuer.issued-by and issuer.signature back only in a document with no between place, no role definition and no formation sentence (f1cfe21's test restored, plus the formation sentence, which can stand in an issued-by place alone past the first fifth and page 3). R18 (f) asks the same test: in a document that fails the gate, issuer.letterhead backs no name the reply also gives as a party, or a role definition's name. Cases it closes: "Variation of the distribution agreement between ..." with "Signed for and on behalf of Kestrel Tools plc" (issued-by), "The License Agreement between ACME SOFTWARE INC. and BETA RETAIL LLC ... is hereby amended" with the parties' signature lines (issuer.signature), and the short amendment whose signature lines fall in its opening (issuer.letterhead of a name the reply also gives as a party: now a proposal "a party of this contract").
  - issuer.letterhead backs nothing in a document that passes the party test (the labels: a contract normally has no issuer). Case it closes: a supply agreement on the letterhead `ORBIT LABS INC.`, which qwen3-0.6b gave as the issuer only. The reason "a party of this contract" (R18 f) is kept for a party's name on such a letterhead.
- **(c) Trade and former names** (`names.TRADE_MARKERS`, `names.TRADE_PHRASES`, `names._trade_marked`), extending R27 (b). The markers also include n/k/a, nka, a.k.a., f.k.a., n.k.a., o.b.a. and "formerly"; and a name that holds "known as", "doing business as", "trading as" or "operating as" as whole words, in any case, is dropped (no value and no proposal). Cases it closes: "Harbor Point Capital LLC n/k/a Harbor Point Partners LLC" (both models) and "Pinnacle Bancorp, Inc. n/k/a Pinnacle Financial Group, Inc." (qwen3-1.7b), backed as parties by party.between at 91afee0; and replies of the shape "Hollis Brothers Limited trading as Hollis Hardware" or "Delta Systems Inc. f.k.a. Omega Data Corp.", which no recorded reply backed but the tests show would be.
- **(d) A letterhead line that runs on** (`names._letterhead`, `names.LETTERHEAD_LINKS`). issuer.letterhead also refuses a line whose rest (after the name) ends in a link: of, the, for, and, at, in, on (case-folded, without closing marks) or "&". Case it closes: a heading whose first line is `Government of Canada and the`, whose name runs on into the next line.
- **(e) A staggered two-column signature** (`names._same_cue`). When the cue line directly below a line is directly followed by a line that starts with the same cue ("By:" then "By:", "Name:" then "Name:", in any case), the line above is two blocks side by side, as in R26 (c)(i): party.signature backs nothing from it. Cases it closes: round 2's `AURORA FOODS GROUP CASCADIA TRADING PARTNERS` and round 3's `ORBIT LABS INC. NIMBUS DEVICES LLC` above "By: /s/ ..." and "By: /s/ ...", as a party (no recorded reply gave the glued line; the tests show it would be backed).
- **(f) The four test gaps** round 3's skeptic found are closed: the start of "This" (`test_this_must_be_the_first_word`), `_bare_word`'s right strip (`test_a_bare_word_strips_what_is_not_a_letter_or_digit_at_either_end`, `test_a_lower_case_word_with_a_closing_mark_refuses_a_letterhead`: "Acme Ltd (in liquidation)"), and the marker's left and right characters, each one on its own (`test_a_marker_after_an_opening_bracket_or_quote_is_a_marker`, `test_a_marker_before_a_closing_bracket_quote_or_stop_is_a_marker`, `test_a_name_with_a_bracketed_or_quoted_marker_is_dropped`).
- **(g)** The spec's section 4 states the two contract tests and the formation sentence, and says them in issuer.letterhead, issuer.issued-by, issuer.signature ("not a contract"), party.between, party.definition and party.signature.

#### Measured effect

Oracle and greedy (as in rounds 1 to 3), covered entities of the labelled ones and wrong values, after each change in the order above; each column adds one change to the one before.

| Measure, role | 91afee0 (round 3) | + (a) | + (b) | + (c) | + (d) | + (e): round 4 |
| --- | --- | --- | --- | --- | --- | --- |
| oracle, issuer | 8/23 (34.8%), 0 wrong | 8/23, 0 wrong | 8/23, 0 wrong | 8/23, 0 wrong | 8/23, 0 wrong | 8/23 (34.8%), 0 wrong |
| oracle, parties | 33/45 (73.3%), 0 wrong | 32/45, 0 wrong | 28/45, 0 wrong | 28/45, 0 wrong | 28/45, 0 wrong | 28/45 (62.2%), 0 wrong |
| greedy, issuer | 8/23 (34.8%), 32 wrong | 8/23, 32 wrong | 6/23, 24 wrong | 6/23, 24 wrong | 6/23, 24 wrong | 6/23 (26.1%), 24 wrong |
| greedy, parties | 26/45 (57.8%), 17 wrong | 24/45, 16 wrong | 23/45, 16 wrong | 23/45, 16 wrong | 23/45, 16 wrong | 23/45 (51.1%), 16 wrong |
| greedy-iss, issuer | 8/23, 45 wrong | 8/23, 45 wrong | 8/23, 35 wrong | 8/23, 35 wrong | 8/23, 35 wrong | 8/23, 35 wrong |
| fields-iss, issuer | 8/23, 77 wrong | 8/23, 77 wrong | 8/23, 60 wrong | 8/23, 60 wrong | 8/23, 60 wrong | 8/23, 60 wrong |

- **(a)** The oracle loses ESPACIO INFORMATION TECHNOLOGY (`real/cuad-outsourcing-11.pdf`): its "EIT" was backed only by "The clauses made regarding services and products between the Customer and EIT.", which R27 (c) took for a formation sentence ("made"); the contract's own formation sentence ("This Outsourcing Agreement ... by and between:") lists the parties in the paragraphs after it. The greedy reader loses the same entity, its wrong value `Customer and EIT` (party.between) and `Glu Mobile Inc.` (`real/cuad-license-agreements-11.pdf`, whose between sentence starts "Reference is hereby made to that certain fully executed Wireless Content License Agreement ... between").
- **(b)** The oracle loses four parties named only in role definitions or a sentence that forms nothing, in documents with no formation sentence now: Tribute Pharmaceuticals Inc. (`real/cuad-agency-agreements-11.pdf`, whose between sentence starts with the lower-case legend "In connection with the offer and sale ... pursuant to an agency agreement ... dated ... between"), NCC Escrow International Limited (`real/cuad-hosting-11.pdf`, an escrow agreement in the UK "Between: (1) ... (2) ... (3) ..." form: no between place), and Fox Mobile Entertainment, Inc. and Glu Mobile Inc. (`real/cuad-license-agreements-11.pdf`, "Reference is hereby made ..."). The greedy reader loses NCC too. On the issuer side the greedy reader loses Pennine Borough Council and Harbour Valley Water Authority again (their notices say "between" in a sentence that forms nothing, so the issuer gate closes "issued by", as in round 2; the oracle keeps both by their letterhead), and 8 wrong values: `Transport Commission` (issuer.signature), `Exchange` and `GEMX` (issuer.issued-by, `real/fr-2026-23088.html`), and 5 letterhead values that R18 (f) refuses again because the greedy reader gives every phrase as a party too (`Part II`, `Subpart A`, `Hungary Tax Treaty`, `Government of the Hungarian People's Republic for the Avoidance of Double Taxation`, `Part III`). greedy-iss loses 10 wrong values (the same three cue and signature values, and 7 letterhead lines of contracts that make parties: `IN ACCORDANCE WITH ITEM`, `Table of Contents`, `TABLE OF CONTENTS`, `EXECUTION VERSION`, `HONEYWELL INTERNATIONAL INC`, `GARRETT MOTION INC`, `Source`), fields-iss 17.
- **(c)**, **(d)** and **(e)** change no value of the oracle or greedy readers: no passage the tuning set's models read holds a new marker or phrase, a letterhead line that ends in a link, or a staggered signature.

The skeptics' recorded replies (round 2's `r26/replies*.json` and round 3's `replies-docs27*-<pin>.json`, 128 replies over 61 documents), replayed through the rules at 91afee0 and after round 4, each value judged against labels written for the invented documents by this README's rules (a letter's issuer is its sender; a Federal Register notice's issuer is the agency of its `AGENCY:` line and it has no parties; a contract has parties and no issuer; a value that glues two names is wrong): 39 wrong values at 91afee0, 9 after; 30 closed, 9 still open, none newly opened. Right values: 84 at 91afee0, 81 after (5 lost, 2 gained). By change: (a) closes 18, (b) 9, (c) 3, (d) and (e) none (no recorded reply gave those shapes).

| Skeptic's document | Value (role) | Given by | 91afee0 | Round 4 | Change |
| --- | --- | --- | --- | --- | --- |
| solicitor's letter (round 2) | Patel Foods Ltd (party) | both models | party.between, wrong | proposal | (a) closed |
| solicitor's letter (round 2) | Mill Lane Estates Limited (party) | qwen3-0.6b | party.between, wrong | proposal | (a) closed |
| DOJ settlement notice | United States, Riverbend Chemical Corporation (party) | qwen3-1.7b | party.between, wrong | proposal | (a) closed |
| FERC filing notice | Ridgeline Pipeline, LLC (party) | qwen3-1.7b | party.between, wrong | proposal | (a) closed |
| FERC combined notice | Northbrook Solar LLC, Midland Transmission Company (party) | qwen3-1.7b | party.between, wrong | proposal | (a) closed |
| DOJ consent decree notice | United States, Delta Metals Corp. (party) | qwen3-1.7b | party.between, wrong | proposal | (a) closed |
| irs.gov closing agreement procedure | Internal Revenue Service (party) | qwen3-1.7b | party.between, wrong | proposal | (a) closed |
| broker's letter ("This letter confirms ... between") | Northern Shield Insurance plc (party) | qwen3-1.7b | party.between, wrong | proposal | (a) closed |
| memo on a supply agreement | Acme Components Ltd, Beta Logistics GmbH (party) | qwen3-1.7b | party.between, wrong | proposal | (a) closed |
| memo on a credit agreement | First Harbor Bank, N.A. (party) | qwen3-1.7b | party.between, wrong | proposal | (a) closed |
| amendment agreement ("Amendment to the ... agreement between") | Kestrel Tools plc, Hollis Brothers Limited (issuer) | qwen3-0.6b | issuer.issued-by, wrong | proposal | (a) closed |
| amendment agreement | Kestrel Tools plc, Hollis Brothers Limited (party) | qwen3-1.7b | proposal | party.between, right | (a) gained |
| short amendment, signature lines in the opening | ACME SOFTWARE INC., BETA RETAIL LLC (issuer) | qwen3-1.7b | issuer.letterhead, wrong | proposal "a party of this contract" | (b) closed |
| amendment, capitals | ACME SOFTWARE INC., BETA RETAIL LLC (issuer) | both models | issuer.signature, wrong | proposal | (b) closed |
| deed of variation | Kestrel Tools plc, Hollis Brothers Limited (issuer) | qwen3-1.7b | issuer.issued-by, wrong | proposal | (b) closed |
| supply agreement on a party's letterhead | ORBIT LABS INC. (issuer) | qwen3-0.6b | issuer.letterhead, wrong | proposal | (b) closed |
| car park notice (round 2) | Ashworth District Council (issuer) | both models | issuer.issued-by, right | proposal | (b) lost |
| side letter ("Re: Side Letter to the Supply Agreement dated ... between") | Nimbus Devices LLC (party) | both models | party.between, right | proposal | (a), (b) lost |
| services agreement, n/k/a | Harbor Point Capital LLC n/k/a Harbor Point Partners LLC (party) | both models | party.between, wrong | dropped | (c) closed |
| consulting agreement, n/k/a | Pinnacle Bancorp, Inc. n/k/a Pinnacle Financial Group, Inc. (party) | qwen3-1.7b | party.between, wrong | dropped | (c) closed |
| private letter ruling (round 2) | Internal Revenue Service Department of the Treasury (issuer) | both models | issuer.letterhead, wrong | issuer.letterhead, wrong | still open |
| FERC notices (two) | DEPARTMENT OF ENERGY (issuer) | qwen3-0.6b | issuer.letterhead, wrong | issuer.letterhead, wrong | still open |
| BLM memorandum of understanding notice | DEPARTMENT OF THE INTERIOR (issuer) | qwen3-0.6b | issuer.letterhead, wrong | issuer.letterhead, wrong | still open |
| memo on a supply agreement | Group Legal, Halden Group plc (issuer) | qwen3-0.6b | issuer.letterhead, wrong | issuer.letterhead, wrong | still open |
| letter agreement | Cascade Labs LLC (issuer) | qwen3-0.6b | issuer.letterhead, wrong | issuer.letterhead, wrong | still open |

The side letter's labels are a judgement call (a letter on Orbit Labs' letterhead that Nimbus countersigns "Acknowledged and agreed"); its Nimbus was backed at 91afee0 by party.between, then by a role definition the scan misread (`Nimbus Devices LLC (the "Agreement")`).

The real candidates, scored by the bake-off (`references/results/2026-11-30-names-bakeoff-round4.md`; its commit line reads "91afee0 ... with changes not committed" because it ran on the working tree that round 4's commit then recorded). It ran alone on the machine, one candidate per process.

| Candidate | Run | Wrong values (issuer, parties) | Covered issuers | Covered parties | Median, p95 seconds | Peak memory |
| --- | --- | --- | --- | --- | --- | --- |
| qwen3-1.7b | round 3 | 0, 0 | 7/23 (30.4%) | 29/45 (64.4%) | 5.02, 10.60 | 4.52 GiB |
| qwen3-1.7b | round 4 | 0, 0 | 7/23 (30.4%) | 26/45 (57.8%) | 4.88, 10.05 | 4.52 GiB |
| qwen3-0.6b | round 3 | 0, 0 | 5/23 (21.7%) | 24/45 (53.3%) | 4.44, 7.50 | 4.98 GiB |
| qwen3-0.6b | round 4 | 0, 0 | 5/23 (21.7%) | 21/45 (46.7%) | 4.34, 7.84 | 4.98 GiB |

The numbers of round 4 per candidate and role:

| Candidate | Role | Right values | Wrong values | Covered entities | Coverage | Proposals right, wrong |
| --- | --- | --- | --- | --- | --- | --- |
| qwen3-1.7b | issuer | 7 | 0 | 7 of 23 | 30.4% | 1, 24 |
| qwen3-1.7b | parties | 26 | 0 | 26 of 45 | 57.8% | 8, 9 |
| qwen3-0.6b | issuer | 5 | 0 | 5 of 23 | 21.7% | 0, 6 |
| qwen3-0.6b | parties | 21 | 0 | 21 of 45 | 46.7% | 7, 0 |

Both candidates were asked about 46 documents, with no read failed or timed out; the names they gave that the text does not hold were 5 (1.7b) and 20 (0.6b), as in rounds 2 and 3. Seconds per document, maximum: 15.65 (1.7b) and 8.62 (0.6b). Wall time: 284 s and 249 s. The times change from run to run; the replies do not.

What each change did to the real numbers. The model input and the prompt are those of round 3, so the replies are too: replaying round 1's recorded replies of the current prompt (`ablation_oldprompt_<pin>.json`, every document whose model input is byte for byte today's: 42 of the 46 asked; the 4 others are Federal Register notices with no parties whose issuers neither model covers in either round) through each variant gives exactly the bake-off's coverage at 91afee0 (7 and 29, 5 and 24) and after (7 and 26, 5 and 21), with no wrong value at any step.

- **(a)** qwen3-1.7b loses ESPACIO INFORMATION TECHNOLOGY (its reply "EIT", backed at 91afee0 by party.between in "The clauses made regarding services and products between the Customer and EIT."), now a proposal: parties 29/45 to 28/45. Nothing changes for qwen3-0.6b.
- **(b)** Both models lose Fox Mobile Entertainment, Inc. and Glu Mobile Inc. (`real/cuad-license-agreements-11.pdf`; both replies give the two names exactly; at 91afee0 party.between backed them in "Reference is hereby made to that certain fully executed ... Agreement ... between", and after (a) a role definition still did), and qwen3-0.6b loses Tribute Pharmaceuticals Inc. (`real/cuad-agency-agreements-11.pdf`, backed by party.definition), all now proposals: qwen3-1.7b 28/45 to 26/45, qwen3-0.6b 24/45 to 21/45. Their party proposals right go from 5 to 8 and from 4 to 7.
- **(c)**, **(d)** and **(e)** change no value and no count for these replies.

Tests changed from rounds 1 to 3, and why (none is removed):

- `test_a_role_term_becomes_its_defined_name_when_the_reply_gives_the_name_too` (R15 a), `test_a_definition_names_a_party_only_at_its_exact_range` (R13 d) and `test_a_definition_passage_read_under_another_marker_still_backs_a_party` (R15 d) add a formation sentence (`FORMS`) after their definition, so that they still test what their names say: a role definition alone makes no parties (R28 b). The last now reads two opening passages, each once.
- `test_the_left_edge_of_a_between_party` (R16 a): "It is made between: ..." becomes "This Agreement is made between: ...": "made" is no formation cue now (R28 a).
- `test_an_issuer_is_backed_in_a_notice_only_when_it_has_no_formation_sentence` (R27 c) is again f1cfe21's `..._when_it_has_no_between_place`: a between place closes the issuer gate (R28 b).
- `test_a_letterhead_issuer_that_is_not_a_party_of_the_contract_stays_backed` (R18 f) puts its letterhead in a document with a between place and no formation sentence: a document that makes parties backs no letterhead at all (R28 b).
- The lists `FORMATION` and `NOT_FORMATION` (R27 c) follow R28 (a): R27's cue sentences ("entered into", "executed", "dated", "by and between"), "Supply terms ..." (a lower-case document word) and '(a) "This Memorandum" ...' (a memorandum alone is no contract word) move to `NOT_FORMATION`; "Supply Agreement dated ... between" and "Agreement between ..." (titles) join `FORMATION`; "Thistle Agreement" becomes "Thistle agreement" (a capitalised one is a title now).
- `test_a_document_with_no_formation_sentence_and_no_role_definition_is_no_contract` (R27 c) becomes `test_a_document_with_a_between_place_and_no_formation_sentence`: it still makes no parties, but its between place now closes the issuer gate (no issuing cue and no signature line backs an issuer) and R18 (f) refuses a party's letterhead (R28 b).
- `test_a_formation_sentence_or_a_role_definition_makes_a_contract` (R27 c) becomes `..._closes_the_issuer_gate`: party.signature backs only with the formation sentence, not with the role definition alone (R28 b).
- `test_a_notice_whose_between_sentence_gives_dates_keeps_its_issuer` (R27 c) becomes `..._backs_no_issuer_by_its_cue`: R28 (b) reverts R27 (c)'s gain on round 2's car park notice.
- `test_the_formation_cues_and_letterhead_words_are_the_specified_ones` (R27 c, d) becomes `test_the_letterhead_words_are_the_specified_ones`: `FORMATION_CUES` is gone, and `LETTERHEAD_LINKS` is checked.
- `test_a_sentence_that_is_no_between_sentence_is_no_formation_sentence` (R27 c): "This notice" becomes "This Agreement", so that only the between-sentence precondition refuses it (a notice is no contract word now).
- `test_the_trade_name_markers_are_the_specified_ones` (R26 c ii) checks that R26's markers are among them; the round-4 test checks the whole list.
- `test_the_rules_digest_follows_the_document_words_and_trade_markers` loses the removed constants, and `test_the_names_version_pins_the_rules` pins the new digest.

#### Wrong values after round 4

On the tuning set: none, for either candidate and either role.

In the skeptics' replay, 9 wrong values stay open, all issuer.letterhead, and no rule of R28 is meant to close them:

- `Internal Revenue Service Department of the Treasury`, round 2's private letter ruling, both models (4 replies, reply `{"issuer": ["Internal Revenue Service Department of the Treasury"], "parties": []}`): the first line `Internal Revenue Service Department of the Treasury`, two bodies on one letterhead line with nothing after them (left open in round 3).
- `DEPARTMENT OF ENERGY`, round 3's two FERC notices, and `DEPARTMENT OF THE INTERIOR`, its BLM notice, qwen3-0.6b (reply `{"issuer": ["DEPARTMENT OF ENERGY", "Federal Energy Regulatory Commission"], "parties": []}`, and the same with the Interior and the Bureau of Land Management): the line `DEPARTMENT OF ENERGY` above `Federal Energy Regulatory Commission`; the labels name the sub-agency only, unless the notice says the department issues it.
- `Group Legal, Halden Group plc`, round 3's memo, qwen3-0.6b (reply `{"issuer": ["Group Legal, Halden Group plc"], "parties": []}`): the line `From: Group Legal, Halden Group plc`, a department and its company in one field.
- `Cascade Labs LLC`, round 3's letter agreement, qwen3-0.6b (reply `{"issuer": ["NORTHWIND PHARMACEUTICALS, INC.", "Cascade Labs LLC"], "parties": []}`): the addressee's line `Cascade Labs LLC` in the letter's opening.

#### Known costs

- (a): parties named only in a between sentence that does not form the document: "Reference is hereby made to that certain ... Agreement ... between" (Fox Mobile and Glu Mobile, both models), a preamble behind a lower-case legend in the same sentence ("In connection with ... pursuant to an agency agreement ... dated ... between": Tribute Pharmaceuticals, qwen3-0.6b, through (b)), a sentence that names a party without forming the contract (EIT, qwen3-1.7b), a title with a lower-case word before its document word or a lower-case document word ("Supply terms between ..."), and a title that starts with an article ("The Supply Agreement between ..."). The between place and the model input do not change.
- (b): a document with role definitions but no formation sentence makes no parties (an escrow agreement in the UK "Between: (1) ... (2) ... (3) ..." form, with no between place: NCC Escrow International, oracle and greedy readers; the models did not give it as a party); a notice with a between place (dates, "nexus between", "liaison between") backs no issuer by its issuing cue or signature (Ashworth District Council in the replay; Pennine Borough Council and Harbour Valley Water Authority for the greedy reader, which the oracle keeps by letterhead); a contract that one of its parties issues has no issuer unless `[confirm]` gives it.
- (c): a real name that holds one of the new markers or phrases ("Formerly Yours Bakery", "Known As Productions").
- (d): a letterhead name whose line truly ends in a link word or "&".
- (e): a single signature block whose cue line is followed by the same cue, such as a limited partnership that signs through its general partner (`RIVERSIDE ENERGY PARTNERS LIMITED PARTNERSHIP` above `By: Riverside GP LLC, its general partner` and `By: /s/ Thomas Reed`): party.signature backed the line above at 91afee0 and backs nothing now. In round 2's skeptic's supply agreement the same names are backed by party.between, so its replay does not change.

#### Verdict of Step 3, under the owner's gate

Zero wrong values for issuer and for parties for both candidates, both within 6 GiB (4.52 GiB and 4.98 GiB). Parties coverage: qwen3-1.7b 57.8% passes the floor of 0.5; qwen3-0.6b 46.7% does not. Issuer coverage, reported with no floor: 30.4% and 21.7%. So qwen3-1.7b is the one candidate that passes the gate, and by the winner rule (R26 a) the winner is **qwen3-1.7b**: median 4.88 seconds, p95 10.05 seconds and maximum 15.65 seconds per document, peak resident memory 4.52 GiB.

### Round 5 (ruling R29)

#### Why

Round 4's two skeptics wrote 80 more documents in the shapes the held-out sources take and read them as a folder does: Federal Register notices as govinfo HTML, irs.gov documents as double-spaced PDFs, and CUAD-style EDGAR PDFs with a "Source:" footer on each page. They then asked the real qwen3-1.7b (greedy, `places()` then `model_input`, `LocalNamer`). The precision skeptic's 34 documents (21 Federal Register, 9 irs.gov, 4 CUAD) put 16 wrong values on chunks at bf15862, 13 of them opened by R28 (a)(ii). The coverage skeptic's 46 documents (19 Federal Register, 27 CUAD) put 24 wrong values on chunks: 23 parties on Federal Register notices, 18 of them from 9 of 12 FERC combined notices, and a guaranty's borrower. All were party.between values in sentences that R28 (a)(ii)'s title form counts as formation sentences and R27 (c) did not: FERC descriptions ("Description: § 205(d) Rate Filing: Amended and Restated Interconnection Agreement between Georgia Power Company and Oglethorpe Power Corporation ..."), Federal Register field labels ("PURPOSE(S): Computer Matching Agreement between SSA and OPM", "Synopsis: The Amendment ... between"), prepositional openers ("Under the Settlement Agreement between", "Pursuant to the Regulatory Services Agreement between"), and a CUAD recital ("WHEREAS, the Loan Agreement between Pacific Western Bank and Summit Ridge Operating LLC"). Each describes an agreement between others, so R28 (h)'s exception applies: the real winning model gave wrong values on a held-out kind. R29 narrows R28 (a)(ii) only; every other finding is a known limit (below). After this round the rules freeze (R29 e).

Each part was made test first in `tests/test_names.py` (section "Task 15, tuning round 5 (R29)": 18 tests, 134 cases), with the skeptics' real passages and the parties qwen3-1.7b gave for them, and small invented sentences for each part's edges. Of the 134 cases, 115 fail at bf15862: every case of what (a) refuses. The other 19 pass at bf15862: 10 are the boundaries of what (a) keeps (a colon after the last "between" or inside a token, a comma on or after the document word, a comma inside closing quotes, the "This" form with a colon or a comma), and 9 are R29 (b)'s six survivors, which pin behaviour that already held. Each of the 19 fails under its own mutation.

Every new rule part, and each of the six survivors, was then taken out or changed on its own, one mutation at a time: 111 mutations. They were: (iii) taken out, each of its 79 words taken out, its case-folding, the enumerator skip and a check over every title word; (i) taken out, its quote strip and each of the 4 closing quotes, its range ending at the first "between" or at the document word or covering every token, a colon anywhere in a token, and (i) applied to the "This" form; (ii) taken out, the comma, the semicolon, its range through the document word or up to the last "between", a quote strip, and (ii) applied to the "This" form; the digest's new constant; the six survivors in the coverage skeptic's own mutation texts; and R18 (e), the rule of the one changed test. 109 fail at least one test. The 2 that survive are equivalent: they let (i) and (ii) also look at the enumerator token. An enumerator ("1.", "(a)", "(iv)") always ends in "." or ")", so it can never end in ":", "," or ";", and no test can tell them apart.

`places.py` is unchanged, and so is the model input. It is byte for byte the same for all 48 tuning documents (SHA-256 of the 48 inputs `a26f05d1fadd7ebc...` at bf15862 and after) and for all 189 recorded documents of this round's replay. The prompt is unchanged too, so the bake-off's replies are those of rounds 2 to 4, and every difference is a rule's. The rules digest is pinned again (`85a70e7435e3abb0...`, with the new constant `FUNCTION_WORDS`); `NAMES_VERSION` stays "1" (R3).

#### The changes

The title form of the formation sentence (R28 (a)(ii), `names._formation`) also requires three things, after the optional enumerator. The "This" form (R28 (a)(i)) is unchanged. One notion of the formation sentence still serves the party test, party.between and the issuer gate (R28 b).

- **(i) No field label.** No whitespace token before the sentence's last "between" token ends in ":", once closing quotation marks (`"`, `”`, `’`, `'`) are stripped from its end. Examples: "Description:", "Filing:", "Synopsis:", "PURPOSE(S):", "Agreement No.:", "SUPPLEMENTARY INFORMATION:", "Title of Collection:". Cases it closes:
  - FERC combined notices' descriptions: "Description: Sec. 205(d) Rate Filing: 2025-09-29 EIM Entity Agreement Between CAISO and Power Watch ...", "Description: 205(d) Rate Filing: Lease Agreement between Atrisco Solar and Atrisco Solar SF ...", "Description: § 205(d) Rate Filing: Amended and Restated Interconnection Agreement between Georgia Power Company and Oglethorpe Power Corporation ...", "Description: Sec. 4(d) Rate Filing: Negotiated Rate Agreement between Columbia Gulf Transmission, LLC and Spotlight Energy, LLC ...", "Description: Tariff Amendment: Notice of Cancellation of ... Agreement between ...", "Description: Petition for Approval of Stipulation and Settlement Agreement between Texas Eastern Transmission, LP and its Shippers", and "Applicants: ... Description: ..." when govinfo's text runs two fields into one sentence.
  - The SSA matching notice's "PURPOSE(S): Computer Matching Agreement between SSA and OPM, ...".
  - FMC synopses: "Synopsis: The Amendment revises the space charter arrangement between Matson Navigation Company, Inc. and Pasha Hawaii Holdings LLC ...".
  - The NRC notice's "Brief Description of Amendments: The amendments would revise ... the revised Nuclear Operating Agreement between ...".
  - The CBP notice's "SUPPLEMENTARY INFORMATION: Background On July 1, 2020, the Agreement between ...", which (ii) also closes.
- **(ii) No clause break.** No whitespace token before the first document word's token ends in "," or ";". Closing quotes are not stripped here, so a comma inside them is no break, and a comma on the document word's own token ("AGREEMENT, dated ...") or after it is none either. Cases it closes:
  - The coverage skeptic's six CUAD-style recitals: "WHEREAS, the Loan Agreement between Pacific Western Bank and Summit Ridge Operating LLC provides ..." (a guaranty), and the same shape in a sublicense, a consent, a joinder, a sublease and a subordination agreement. (iii) closes these too.
  - "On July 1, 2020, the Agreement between the United States of America, the United Mexican States, and Canada (USMCA) entered into force".
- **(iii) No function or part-reference word first** (`names.FUNCTION_WORDS`). The first word, case-folded, is none of: about above according after against along also although among and around as at because before besides between beyond but by concerning despite during except following for from further however if in including into like moreover nor notwithstanding of on once or per pursuant regarding since so subject than then though through throughout to toward towards under unless until upon via when where whereas whether while with within without yet chapter article section subsection part subpart paragraph subparagraph clause item. Cases it closes:
  - "Under the Settlement Agreement between the United States, on behalf of the Environmental Protection Agency (``EPA''), and Gulf Coast Refining Holdings, LLC ...".
  - "Under the Memorandum of Understanding Between the FCC and USAC ...".
  - "Pursuant to the Memorandum of Understanding between the Forest Service and the Bureau of Land Management, ...".
  - CUAD-style recitals after an enumerator: "A. Pursuant to the Loan Agreement between ...", "A. Pursuant to the Asset Purchase Agreement between ...".
  - The irs.gov paragraphs "Under the Totalization Agreement between the United States and Brazil, ..." and "Under the Memorandum of Understanding between the IRS and Hacienda, ...".
  - "Chapter 4 of the Agreement between the United States of America, the United Mexican States, and Canada sets out ...".
  - The recitals of (ii), through "WHEREAS".
- **(b) Tests.**
  - Each part has its own tests: the skeptics' real passages with qwen3-1.7b's parties, and edge cases that each part's mutations fail.
  - The word list is asserted exactly, and each of the 79 words has a behaviour case, so taking any one word out fails a test. The preposition, recital-word and part-reference cases use real shapes ("Under the Settlement Agreement", "Pursuant to the Regulatory Services Agreement", "WHEREAS the Loan Agreement", "Chapter 4 of the Agreement").
  - A FERC notice laid out one paragraph per line now makes no parties, and its letterhead backs its issuer again (R28 b).
  - The six survivors of round 4's coverage skeptic are killed:
    - The enumerator must match a whole token: "(a)the Supply Agreement" and "(iv)The Supply Agreement" are no titles.
    - "Letter of Agreement" and "Memorandum Agreement" are no contract words.
    - The party test counts a formation sentence that a between place holds even when the model did not read it (a preamble of about 4,500 characters, which `model_input` skips because it is longer than the model's 4,000-character input).
    - The party test counts a formation sentence that is not its place's first passage.
    - `_same_cue` collapses leading whitespace on the line after the cue line.
  - A digest test follows `FUNCTION_WORDS`.
- **(c) The spec**, section 4, states the three requirements, their examples and their cost. Its stale line ("One name can hold both roles in one document, for example a contract one party issued") now says that since R18 (f) and R28 (b) no rule backs an issuer in a document that makes parties, so only `[confirm]` can give one name both roles. After round 5's skeptics it also says that a contract that makes no parties can have its letterhead name backed as its issuer, and that R18 (f)'s comparison is exact and case-sensitive (Known costs below).

#### Measured effect

**The narrowing check.** This round's replay holds 189 recorded documents:
- the 48 tuning documents;
- round 2's skeptic's 25 (`r26`);
- round 3's skeptic's 36 (`r27/sk`);
- round 4's precision skeptic's 34 (`r28/p`);
- round 4's coverage skeptic's 46 (`r28/c`).

Their between and issued-by places hold 113 formation sentences at bf15862. After R29 they hold 66. Every one of the 66 is one of the 113: 47 were removed and none was added. Counting the parts cumulatively, in the order (i), (ii), (iii): (i) removes 33, then (ii) 6 more, then (iii) 8 more.
- (i): 33 passages. They are 26 FERC descriptions, among them two govinfo sentences that run "Applicants: ..., Inc. Description: ..." together and that (ii) also refuses; the SSA "PURPOSE(S):" passage; the 4 FMC "Synopsis:" passages; the NRC "Brief Description of Amendments:" passage; and the CBP "SUPPLEMENTARY INFORMATION: ... On July 1, 2020, the Agreement between" passage, which (ii) also refuses.
- (ii): the 6 WHEREAS recitals, which (iii) also refuses.
- (iii): 8 passages. They are "Under ..." (DOJ, FCC, two irs.gov), "Pursuant to ..." (USDA) and "A. Pursuant to ..." (two CUAD recitals), and "Chapter 4 of the Agreement between".

None of the 47 is in the tuning set or in round 2's or round 3's documents.

**Oracle and greedy** (as in rounds 1 to 4): each column adds one part to the one before. Nothing changes at any step, because the tuning set's one title-form formation sentence (`real/cuad-ip-11.pdf`: "INTELLECTUAL PROPERTY AGREEMENT, dated as of September 27, 2018 ..., by and between HONEYWELL INTERNATIONAL INC. ...") has no colon or clause break before its document word and starts with no listed word. Every other formation sentence of the tuning set starts with "This".

| Measure, role | bf15862 (round 4) | + (i) | + (ii) | + (iii): round 5 |
| --- | --- | --- | --- | --- |
| oracle, issuer | 8/23 (34.8%), 0 wrong | 8/23, 0 wrong | 8/23, 0 wrong | 8/23 (34.8%), 0 wrong |
| oracle, parties | 28/45 (62.2%), 0 wrong | 28/45, 0 wrong | 28/45, 0 wrong | 28/45 (62.2%), 0 wrong |
| greedy, issuer | 6/23 (26.1%), 24 wrong | 6/23, 24 wrong | 6/23, 24 wrong | 6/23 (26.1%), 24 wrong |
| greedy, parties | 23/45 (51.1%), 16 wrong | 23/45, 16 wrong | 23/45, 16 wrong | 23/45 (51.1%), 16 wrong |
| greedy-iss, issuer | 8/23, 35 wrong | 8/23, 35 wrong | 8/23, 35 wrong | 8/23, 35 wrong |
| fields-iss, issuer | 8/23, 60 wrong | 8/23, 60 wrong | 8/23, 60 wrong | 8/23, 60 wrong |

**The skeptics' recorded replies.** These are the 208 recorded replies of rounds 2 to 4:
- round 2's `r26/replies*.json` (59 replies);
- round 3's `r27/sk/replies-docs27*-<pin>.json` (69);
- round 4's precision skeptic's `r28/p/out/replies-docs28*.json` (34, qwen3-1.7b);
- round 4's coverage skeptic's `r28/c/*/_out/replies-qwen3-1.7b.json` (46).

Each was replayed through the rules at bf15862 and after each part, and each value was judged by this README's labelling rules for both roles:
- a Federal Register notice's issuer is the agency of its `AGENCY:` line, and the notice has no parties;
- an irs.gov document's issuer is the IRS where the document names it;
- a contract has the parties it makes and no issuer;
- a letter's issuer is its sender;
- a value that glues two names is wrong.

The labels are round 4's for rounds 2 and 3's documents and the precision skeptic's own for its documents. For the coverage skeptic's documents they were written from their text: a guaranty's parties are its guarantor and lender, and a joinder's are its new holder and the company it is made for.

| Replay | bf15862 | + (i) | + (ii) | + (iii): round 5 |
| --- | --- | --- | --- | --- |
| Wrong values | 49 | 19 | 18 | 17 |
| Right values | 113 | 113 | 111 | 107 |

Overall: 32 wrong values closed, 17 still open, none newly opened, 6 right values lost and none gained. No issuer value of these recorded replies changes: a document that no longer makes parties may back its letterhead again (R28 b), but none of these replies names an issuer on such a line (govinfo notices have no opening place). That holds for these replies only: round 5's skeptics then wrote contracts where it does happen (Known costs below). All 32 closed values come from qwen3-1.7b replies, because round 4's skeptics ran only that model. By part: (i) closes 30, (ii) 1 and (iii) 1. (ii) costs 2 right values and (iii) 4.

| Skeptic's document | Value (role) | bf15862 | Round 5 | Part |
| --- | --- | --- | --- | --- |
| FERC combined notice (joint use, interconnection; coverage) | Southern California Edison Company, City of Colton, Arizona Public Service Company, Salt River Project Agricultural Improvement and Power District (party) | party.between, wrong | proposal | (i) closed |
| FERC combined notice ("Applicants: ... Description: ..."; coverage) | Basin Electric Power Cooperative (party) | party.between, wrong | proposal | (i) closed |
| FERC combined notices, 7 (Duke, El Paso, Georgia, Idaho, NorthWestern, PNM, SPP settlement; coverage) | Duke Energy Progress, LLC, Town of Waynesville, El Paso Electric Company, Buena Vista Energy, LLC, Georgia Power Company, Oglethorpe Power Corporation, Idaho Power Company, Bonneville Power Administration, NorthWestern Corporation, Montana-Dakota Utilities Co., Public Service Company of New Mexico, Arroyo Solar LLC, Southwest Power Pool, Inc. (party) | party.between, wrong | proposal | (i) closed |
| SSA computer matching notice (coverage) | SSA, OPM (party) | party.between, wrong | proposal | (i) closed |
| FERC combined notices, 4 (EIM entity, lease, Ohio Edison, gas settlement; precision) | CAISO, Power Watch, Atrisco Solar, Atrisco Solar SF, Ohio Edison, Columbia Gulf Transmission, LLC, Spotlight Energy, LLC, Texas Eastern Transmission, LP (party) | party.between, wrong | proposal | (i) closed |
| FMC agreements notice (precision) | Matson Navigation Company, Inc., Pasha Hawaii Holdings LLC (party) | party.between, wrong | proposal | (i) closed |
| CUAD-style guaranty, WHEREAS recital (coverage) | Summit Ridge Operating LLC (party) | party.between, wrong | proposal | (ii) closed |
| DOJ bankruptcy settlement notice, "Under the Settlement Agreement between" (precision) | United States (party) | party.between, wrong | proposal | (iii) closed |
| private letter ruling (round 2) | Internal Revenue Service Department of the Treasury (issuer) | issuer.letterhead, wrong (both models, 4 replies) | the same | still open |
| FERC notices, 2 (round 3) | DEPARTMENT OF ENERGY (issuer) | issuer.letterhead, wrong (qwen3-0.6b) | the same | still open |
| BLM memorandum of understanding notice (round 3) | DEPARTMENT OF THE INTERIOR (issuer) | issuer.letterhead, wrong (qwen3-0.6b) | the same | still open |
| memo on a supply agreement (round 3) | Group Legal, Halden Group plc (issuer) | issuer.letterhead, wrong (qwen3-0.6b) | the same | still open |
| letter agreement (round 3) | Cascade Labs LLC (issuer) | issuer.letterhead, wrong (qwen3-0.6b) | the same | still open |
| DOJ consent decree notice, title sentence (coverage) | Lone Star Cement Company (party) | party.between, wrong | the same | still open |
| FDA notice reprinting an MOU (coverage) | Food and Drug Administration, State of Colorado Department of Agriculture (party) | party.between, wrong | the same | still open |
| EPA notice, "This proposed Settlement Agreement between" (precision) | Environmental Protection Agency, Ridgeline Air Coalition (party) | party.between, wrong | the same | still open |
| NRC Agreement State notice, "III. Proposed Agreement Between" (precision) | Nuclear Regulatory Commission (party) | party.between, wrong | the same | still open |
| SEC notice, "Purpose Pursuant to the Regulatory Services Agreement between" (precision) | FINRA (party) | party.between, wrong | the same | still open |
| irs.gov revenue procedure with a model agreement (precision) | Silver Mesa Casino LLC (party) | party.between, wrong | the same | still open |
| CUAD-style consent and joinder "by and among", recital "A. Pursuant to the Loan Agreement between" (precision) | Acme Holdings, Inc., Acme Retail LLC, Bayview Equipment Finance Corp. (party) | party.definition, right | proposal | (iii) lost |
| CUAD-style supply agreement "by and among", recital "A. Pursuant to the Asset Purchase Agreement between" (precision) | Harbor Medical Supply Co. (party) | party.between (in the recital), right | proposal | (iii) lost |
| CUAD-style guaranty "made ... by X ... in favor of Y" (coverage) | Pacific Western Bank (party) | party.definition, right | proposal | (ii) lost |
| CUAD-style joinder "made ... by X ... for the benefit of Y" (coverage) | Corridor Health, Inc. (party) | party.definition, right | proposal | (ii) lost |

Each lost right value was backed at bf15862 only because a recital about another agreement made the document pass the party test. Its own preamble has no "between" ("by and among", "made ... by X in favor of Y"), so the loss is the known cost of R28 (b) that the coverage skeptic measured.

The real candidates, scored by the bake-off (`references/results/2026-11-30-names-bakeoff-round5.md`). Its commit line reads "bf15862 ... with changes not committed" because it ran on the working tree that round 5's commit then recorded. It ran alone on the machine, one candidate per process.

| Candidate | Run | Wrong values (issuer, parties) | Covered issuers | Covered parties | Median, p95 seconds | Peak memory |
| --- | --- | --- | --- | --- | --- | --- |
| qwen3-1.7b | round 4 | 0, 0 | 7/23 (30.4%) | 26/45 (57.8%) | 4.88, 10.05 | 4.52 GiB |
| qwen3-1.7b | round 5 | 0, 0 | 7/23 (30.4%) | 26/45 (57.8%) | 4.89, 10.33 | 4.50 GiB |
| qwen3-0.6b | round 4 | 0, 0 | 5/23 (21.7%) | 21/45 (46.7%) | 4.34, 7.84 | 4.98 GiB |
| qwen3-0.6b | round 5 | 0, 0 | 5/23 (21.7%) | 21/45 (46.7%) | 4.50, 7.29 | 4.98 GiB |

The numbers of round 5 per candidate and role:

| Candidate | Role | Right values | Wrong values | Covered entities | Coverage | Proposals right, wrong |
| --- | --- | --- | --- | --- | --- | --- |
| qwen3-1.7b | issuer | 7 | 0 | 7 of 23 | 30.4% | 1, 24 |
| qwen3-1.7b | parties | 26 | 0 | 26 of 45 | 57.8% | 8, 9 |
| qwen3-0.6b | issuer | 5 | 0 | 5 of 23 | 21.7% | 0, 6 |
| qwen3-0.6b | parties | 21 | 0 | 21 of 45 | 46.7% | 7, 0 |

Both candidates were asked about 46 documents, and no read failed or timed out. The names they gave that the text does not hold were 5 (1.7b) and 20 (0.6b), as in rounds 2 to 4. Seconds per document, maximum: 15.64 (1.7b) and 7.67 (0.6b). Wall time: 285 s and 247 s. The raw results (`.json`) are equal to round 4's apart from the times, the memory and the commit line (both runs are dated 2026-11-30): every reply, backed value, proposal and missed entity is the same. That is what the narrowing check predicts, since no formation sentence of the tuning set changes. So no part of R29 changes a real number on the tuning set. The times change from run to run; the replies do not.

Tests changed from rounds 1 to 4, and why (none is removed):

- `test_a_name_after_by_outside_the_signature_place_does_not_make_a_signatory_party` (R18 e). "Terms By: Acme Ltd, made between Acme Ltd and Beta Corp." becomes "This Agreement By: Acme Ltd, made between Acme Ltd and Beta Corp.". As a title, "By:" before "between" is a field label now (R29 a i), so the sentence would form nothing and the test would no longer test R18 (e). The "This" form keeps it a formation sentence. The test still fails when R18 (e)'s signature-place condition is taken out (mutation `r18e-anywhere`).
- `test_the_names_version_pins_the_rules` pins the new digest.

Tests added after round 5's skeptics (no rule, digest or `NAMES_VERSION` change). The coverage skeptic's own 28 mutations, of R29's parts and of round 4's six survivors, left 11 alive: 3 equivalent, 1 nearly so, 6 that change behaviour, and 1 (e1c) that only a direct call to `_same_cue` can reach; no test caught these 7. Five more tests (11 cases) in the same section of `tests/test_names.py` pin where the current rules draw each line:

- a comma on the first token is a clause break ("Accordingly, the Supply Agreement between ...", also after an enumerator);
- a comma on the token just before the document word is one too ("Execution Copy, Agreement between ...");
- a function word after an opening quote still refuses the title (a curly or straight quote, or govinfo's two backticks, before "Under the Supply Agreement between ..." or "Pursuant to the ...");
- a colon on the last "between" token itself ("Supply Agreement between: Acme Ltd ...") and a colon followed by ")" or "]" ("(No.:)", "[Ref:]") are no field label;
- `_same_cue` collapses leading whitespace on the cue line itself. `places()` strips every signature line, so this test calls `_same_cue` directly.

Each of the 7 mutations, in the skeptic's own text and applied alone to a private copy, fails at least one of the new tests and no other test. Of the skeptic's 28 mutations, 24 now fail; the 4 that pass are the ones it found equivalent or nearly so.

#### Wrong values after round 5

On the tuning set: none, for either candidate and either role.

In the skeptics' replay, 17 wrong values stay open. None is newly opened. Each was open at bf15862 and is a residual that R29 does not narrow:

- `Internal Revenue Service Department of the Treasury` (issuer, issuer.letterhead), round 2's private letter ruling, from both models (4 replies, each `{"issuer": ["Internal Revenue Service Department of the Treasury"], "parties": []}`). The passage is the opening's first line, `Internal Revenue Service Department of the Treasury`: two bodies on one letterhead line, with nothing after them.
- `DEPARTMENT OF ENERGY` (issuer, issuer.letterhead), round 3's two FERC notices, from qwen3-0.6b (reply `{"issuer": ["DEPARTMENT OF ENERGY", "Federal Energy Regulatory Commission"], "parties": []}`). The passage is the opening's line `DEPARTMENT OF ENERGY` above `Federal Energy Regulatory Commission`, in a notice laid out one paragraph per line. The labels name the sub-agency only.
- `DEPARTMENT OF THE INTERIOR` (issuer, issuer.letterhead), round 3's BLM notice, from qwen3-0.6b (reply `{"issuer": ["DEPARTMENT OF THE INTERIOR", "Bureau of Land Management"], "parties": []}`). The passage is the opening's line `DEPARTMENT OF THE INTERIOR`.
- `Group Legal, Halden Group plc` (issuer, issuer.letterhead), round 3's memo, from qwen3-0.6b (reply `{"issuer": ["Group Legal, Halden Group plc"], "parties": []}`). The passage is the line `From: Group Legal, Halden Group plc`: a department and its company in one field.
- `Cascade Labs LLC` (issuer, issuer.letterhead), round 3's letter agreement, from qwen3-0.6b (reply `{"issuer": ["NORTHWIND PHARMACEUTICALS, INC.", "Cascade Labs LLC"], "parties": []}`). The passage is the addressee's line `Cascade Labs LLC` in the letter's opening.
- `Lone Star Cement Company` (party, party.between), round 4's coverage skeptic's DOJ notice (qwen3-1.7b, reply `{"issuer": [], "parties": ["The United States", "Lone Star Cement Company"]}`). The passage is "Settlement Agreement between the United States and Lone Star Cement Company resolves the claims in the complaint for violations of the Clean Air Act at the company's kiln in Hays County, Texas.": a title sentence at a sentence start that describes another agreement.
- `Food and Drug Administration` and `State of Colorado Department of Agriculture` (party, party.between), round 4's coverage skeptic's FDA notice that reprints an MOU (qwen3-1.7b, reply `{"issuer": ["Food and Drug Administration", "State of Colorado Department of Agriculture"], "parties": ["Food and Drug Administration", "State of Colorado Department of Agriculture"]}`). The passage is "Memorandum of Understanding Between the Food and Drug Administration and the State of Colorado Department of Agriculture I. Purpose This Memorandum of Understanding (MOU) between the United States Food and Drug Administration and the State of Colorado Department of Agriculture establishes ...": the reprinted heading, glued to the MOU's own first sentence, forms the reprinted MOU.
- `Environmental Protection Agency` and `Ridgeline Air Coalition` (party, party.between), round 4's precision skeptic's EPA notice (qwen3-1.7b, reply `{"issuer": [], "parties": ["Environmental Protection Agency", "Ridgeline Air Coalition"]}`). The passage is "This proposed Settlement Agreement between the Environmental Protection Agency and the Ridgeline Air Coalition would establish deadlines ...": the "This" form, which R29 leaves unchanged.
- `Nuclear Regulatory Commission` (party, party.between), round 4's precision skeptic's NRC Agreement State notice (qwen3-1.7b, reply `{"issuer": ["FEDERAL REGISTER"], "parties": ["Nuclear Regulatory Commission", "State of Connecticut"]}`). The passage is "Proposed Agreement Between the Nuclear Regulatory Commission and the State of Connecticut for the Discontinuance of Certain Commission Regulatory Authority ... as Amended Whereas, The U.S.": the in-body heading "III. Proposed Agreement Between ...", whose numeral "III." ends the sentence before it.
- `FINRA` (party, party.between), round 4's precision skeptic's SEC notice (qwen3-1.7b, reply `{"issuer": ["MIAX Sapphire, LLC"], "parties": ["FINRA"]}`). The passage is "Purpose Pursuant to the Regulatory Services Agreement between MIAX Sapphire, LLC and the Financial Industry Regulatory Authority, Inc. (``FINRA''), FINRA performs certain cross-market surveillance and investigative services for the Exchange.". The heading "Purpose" stands glued before "Pursuant", so the sentence's first word is "Purpose", which is no function word, and (iii) does not refuse it. The same sentence without the heading is refused (`test_a_preposition_a_recital_word_or_a_part_reference_first_makes_no_parties`).
- `Silver Mesa Casino LLC` (party, party.between), round 4's precision skeptic's irs.gov revenue procedure that prints a model agreement with a sample name (qwen3-1.7b, reply `{"issuer": ["Internal Revenue Service"], "parties": ["Silver Mesa Casino LLC"]}`). The passage is "This Agreement is made between the Internal Revenue Service and Silver Mesa Casino LLC.".

#### Known costs

- (i): a title preamble with a field label before its last "between" ("SUPPLY AGREEMENT No.: 42 between ...", "LICENSE AGREEMENT Dated: May 1, 2020 between ...", "EXECUTION COPY Effective Date: ... AGREEMENT made as of ... between ...", a confidential-treatment legend ending in "CORP.:" glued before the title, or a "By:" or "Ref:" inside a title before "between"). Its parties are backed only through another formation sentence or a "This" preamble. (i) also refuses:
  - a letter whose only sentence that names both sides is its "Re:" subject line ("Re: Letter Agreement between ...", "Re: Amendment No. 1 to Supply Agreement between ..."), which then makes no parties;
  - the "entire agreement" sentence that can make parties of a contract whose preamble has no "between", when a heading ending in a colon is glued before it ("ENTIRE AGREEMENT: This Agreement supersedes ... between the parties ...").
- (ii): a title preamble with a clause break before its document word ("ACME, INC. SUPPLY AGREEMENT between ...", "SOLACE HEALTH SYSTEMS, INC. MASTER SUBSCRIPTION AGREEMENT between ...", "Effective May 1, 2020, Supply Agreement between ...", an all-capital legend with a comma glued before the title). It also refuses a preamble glued after a subtitle that names the parties with a comma ("Between American Diabetes Association and Freeze Tag, Inc. This Agreement ... by and between ..."), which (iii) refuses too, for its first word.
- (iii): a title preamble whose first word is a listed one ("Section 2 Supply Agreement between ...", "Part B Agreement between ...").
- Through the party test (R28 b), each part also costs the parties of a contract whose own preamble has no "between", when at bf15862 a recital about another agreement was its only formation sentence. In the replay that is 6 right values over 4 documents: (ii) 2 and (iii) 4 (the table above). The tuning set loses nothing, and no shape above is in the tuning set or the recorded contracts.
- **Measured on 400 real contracts.** Round 5's coverage skeptic read 400 real CUAD contracts (each at most 300 KB, none of them in these reference sets) as a folder reads them:
  - Their between and issued-by places hold 339 formation sentences at bf15862 and 332 after R29. All 7 removed are title-form, and 4 of them describe another agreement (an assignment, two definitions, a clause), so there the narrowing points the right way.
  - 3 contracts lose the party test (279 pass it at bf15862, 276 after): a sponsorship agreement whose subtitle is glued before its preamble (the example of (ii)); an amendment whose only formation sentence was "(a) FOX ASSIGNMENT OF AGREEMENT: Pursuant to ... by and between ..." ((i)); and a distributor agreement whose only one was its "ENTIRE AGREEMENT:" sentence ((i)). 2 of the 400 contracts' "entire agreement" sentences have that glued colon heading; the other contract keeps the party test through its preamble.
  - qwen3-1.7b on the 7 changed contracts loses 2 right parties (American Diabetes Association in the sponsorship agreement, Fox Mobile Entertainment, Inc. in the amendment) and opens or closes no wrong value.
  - The precision skeptic's 119 real CUAD contracts are a subset of the 400 and give the same result: 2 lose the party test, the same sponsorship agreement and amendment, and the same 2 right parties are lost.
  - The invented shapes among the examples above (cover labels, legends, "Dated:" title pages, a company name with a comma, the "Re:" letters) cost 13 right parties over 7 of the coverage skeptic's 10 invented CUAD-style contracts. None of them occurs in the 400 real contracts.
- **A wrong issuer from the letterhead.** R29 widens what reaches chunks in two ways, both through a document that no longer makes parties; every other effect narrows. This is the one seen with a real model. Under R28 (b), issuer.letterhead backs nothing in a document that makes parties. When a contract's only formation sentence is one R29 refuses, the contract no longer makes parties, so a company name alone on a line of its opening backs as its issuer again whenever the reply gives it as one. That sentence may be a "Re:" subject line ((i)), or a WHEREAS recital about another agreement in a contract whose preamble has no "between" ((ii), (iii)).
  - R18 (f) refuses such a name only when the reply also gives it as a party, or it is a role definition's name, and the comparison is exact and case-sensitive once whitespace runs are collapsed. So a capitalised letterhead spelling of a party is not caught: "NORTHWIND PHARMACEUTICALS, INC." against the party "Northwind Pharmaceuticals, Inc.".
  - Round 5's skeptics wrote such contracts as CUAD-style EDGAR PDFs and asked qwen3-1.7b. Each of 6 put its letterhead company on every chunk as the issuer, where bf15862 backed no issuer: 4 letter agreements and letter amendments whose only formation-like sentence is a "Re:" line (`NORTHWIND PHARMACEUTICALS, INC.` twice, `ORBIT LABS INC.`, `TELLUS PRECISION MANUFACTURING, LLC`), a bank's "CONSENT AND WAIVER" made for a borrower's benefit (`PACIFIC WESTERN BANK`) and a guaranty on the guarantor's letterhead (`SUMMIT RIDGE HOLDINGS, INC.`). By this README's labels a contract has no issuer, so the consent's and the guaranty's are wrong; the letters' are arguable, since a letter's issuer is its sender.
  - How common: none of the 400 real contracts has a "Re:" line that holds "between" (3 have any "Re:" line, 7 are letters; the precision skeptic's 119, a subset of them, have none). The 3 real contracts that lose the party test have no name line in their opening, and the model gave them no new value. A Federal Register notice from govinfo has no opening place (0 of 666 real notices), so the path cannot open there.
  - The second way has not been seen in recorded or real documents. When the refused sentence was the document's only formation sentence and sits only in an issued-by place (past the first three pages and the first fifth, so no between place holds it), in a document with no between place and no role definition, the issuer gate opens again, so issuer.issued-by and issuer.signature can back an issuer: an invented "Re: Supply Agreement between Acme Ltd and Beta Corp, issued by Gamma Bank plc." on page 6 backs Gamma Bank plc, where bf15862 backed the two parties.
  - Under R29 (e) the only change allowed was a revert. Reverting (i) would reopen the 30 wrong values it closed (the FERC, SSA and FMC rows above), and reverting (ii) or (iii) the recital wrong parties. So the rules stay as they are; this is a known limit, reported to the owner.
- **Real Federal Register notices: what R29 leaves open.** Round 5's precision skeptic read 666 real 2024-2025 notices from govinfo. They are those of 721 notices matched by phrase ("agreement between", "contract between", "amendment between" and the like) that it could read; the period has 44,786 notices. Their places hold 100 formation sentences at bf15862 and 68 after R29. It asked qwen3-1.7b about the 84 notices that hold a formation sentence at either commit, since only those can back a party.
  - R29 closes 21 wrong parties on 10 notices (FERC descriptions, an FMC "Agreement Name:" line and others) and opens none.
  - 33 wrong parties on 20 other notices stay open at bf15862 and after. 28 of them, on 17 notices, come from title-form sentences that R28 (a)(ii) admitted and R29 keeps (all but the OCC filing below formed nothing at 91afee0). The sentence splitter ends a sentence at a semicolon, and a heading runs on into the sentence after it, so a notice title or heading reads as a sentence that starts with a title. The Bureau of Indian Affairs' "Indian Gaming; Approval of Tribal-State Class III Gaming Compact Amendment Between the Tulalip Tribes of Washington and the State of Washington" gives both sides on each of 9 notices, 18 values: every compact-amendment notice of the period whose title starts "Approval of", 9 of 13. The others are EPA's "[...; FRL-12407-01-R1] Proposed Cost Recovery Settlement Agreement Between the United States of America and Raytheon Company ..." and a like notice (United States of America, twice); the Millennium Challenge Corporation's "Summary of First Amendment to Millennium Challenge Compact With the Federal Democratic Republic of Nepal ..." (2 values); Unified Carrier Registration board meeting agenda items, "Presentation of Proposed Contract with ... a proposed contract between the UCR Plan and DSL Transportation Services, Inc." (4 values on 3 notices); a USCIS form notice, "Contract Between Sponsor and Household Member;" (1); and an OCC rule filing whose heading "... Statement of the Terms of Substance of the Proposed Rule Change" runs on into "This Amendment No. 2 to the proposed rule change ..." (National Securities Clearing Corporation, 1; it starts with a title, not with "This").
  - The other 5, on 3 notices, come from the "This" form, a formation sentence since R27: "This new Agreement, between SBA and VA, ...", "This public workshop will be convened and supported by a cooperative agreement between FDA and the Duke-Margolis Institute for Health Policy ..." and "This 1968 agreement between Madeline Island Museum, Inc. and the State Historical Society of Wisconsin ...".
  - So on real notices the class R29 leaves open is larger than the class it closes (33 values on 20 notices against 21 on 10). Overall it is rare, 20 of 44,786 notices (about 1 in 2,240), but it is the rule for the compact-amendment series. Under R29 (e) it is recorded and reported to the owner, not tuned.
- **Round 4's cases still open.** Four of round 4's real-model cases stay open (the rows "still open" above): the SEC notice's "Purpose Pursuant to the Regulatory Services Agreement between ..." (FINRA), the NRC notice's "III. Proposed Agreement Between ...", the FDA notice that reprints an MOU, and the DOJ notice's "Settlement Agreement between ... resolves ...". R29's "Why" cites "Pursuant to the Regulatory Services Agreement between" among the openers it narrows: (iii) refuses that sentence alone, but not the recorded SEC passage, whose glued heading "Purpose" is its first word.

#### Verdict of Step 3, under the owner's gate

Both candidates have zero wrong values for issuer and for parties, and both are within 6 GiB (4.50 GiB and 4.98 GiB). Parties coverage: qwen3-1.7b's 57.8% passes the floor of 0.5, and qwen3-0.6b's 46.7% does not. Issuer coverage, reported with no floor, is 30.4% and 21.7%. So qwen3-1.7b is the one candidate that passes the gate, and by the winner rule (R26 a) the winner is **qwen3-1.7b**: median 4.89 seconds, p95 10.33 seconds and maximum 15.64 seconds per document, peak resident memory 4.50 GiB. Under R29 (e) the rules now freeze.

### Known limits

What the rules leave after tuning rounds 1 to 5, in plain words, for the CHANGELOG's "Known limits". The list covers every finding of the skeptics of rounds 2 to 5 that was not fixed, and the values round 5's replay leaves open. The rules froze after round 5, so the findings of round 5's own skeptics are recorded here, not tuned. Each limit either loses a right name or lets a wrong one through. Most are uncommon shapes; where a rate was measured on real documents, it is given. A lost name stays a proposal in `metadata.json`, so `[confirm]` can still give it.

Names that are missed (coverage):

- **A contract whose preamble does not say "between".** Examples: "by and among" with three or more parties, "made ... by X and Y", "made by X in favor of Y" or "for the benefit of Y", and the UK "PARTIES (1) ... (2) ...". Such a contract makes parties only when another sentence near its start forms it. A recital about another agreement ("WHEREAS, the Loan Agreement between ...") never does. "This Agreement constitutes the entire agreement between the parties" can, but not always. Among the conditions:
  - it must fall on the first three pages or in the first fifth of the text, so short contracts are rescued and long ones are not;
  - only the first three between sentences are read, so earlier ones (recitals, say) can crowd it out;
  - no heading the title test refuses may be glued before it in the same sentence: one that ends in a colon ("ENTIRE AGREEMENT: This Agreement supersedes ... between the parties ..."), holds a comma ("Miscellaneous, Entire Agreement This Agreement ...") or starts with a part-reference word ("Section 12.1 Entire Agreement This Agreement ...", "ARTICLE XII ENTIRE AGREEMENT This Agreement ..."). 2 of the "entire agreement" sentences in 400 real CUAD contracts have the colon shape, and one of those contracts makes no parties because of it; the other shapes did not occur there.

  Without such a sentence, no definition, signature or between rule backs its parties.
- **A preamble that is not a sentence of its own.** It may be glued in one sentence after something else:
  - a lower-case legend or an EDGAR header ("Execution version - confidential JOINT VENTURE AGREEMENT THIS JOINT VENTURE AGREEMENT ...");
  - a subtitle line that names the parties with a comma ("Between American Diabetes Association and Freeze Tag, Inc. This Agreement ... by and between ...");
  - a cover legend that ends in a colon ("... CORP.:").

  Or it may be split in two ("This Consulting Agreement ... is dated as of March 3, 2014. It is made between ...").
- **Sentences that name the parties without forming the document.** Examples: "Reference is hereby made to that certain ... Agreement ... between ...", and "The clauses made regarding services and products between the Customer and EIT.".
- **A title preamble the title test refuses.** It refuses a title that starts with an article ("The Supply Agreement between ...") or with a function or part-reference word ("Section 2 Supply Agreement between ..."). It also refuses:
  - a field label anywhere before "between": "SUPPLY AGREEMENT No.: 42 between ...", "LICENSE AGREEMENT Dated: May 1, 2020 between ...", "EXECUTION COPY Effective Date: ... AGREEMENT made as of ... between ...";
  - a comma or semicolon before its document word, including one in a legend glued before the title: "ACME, INC. SUPPLY AGREEMENT between ...";
  - a lower-case word up to its document word: "Supply terms between ...".
- **What those refusals cost on real contracts.** The field-label, comma and first-word refusals were added in the last tuning round. On 400 real CUAD contracts (none of them in these reference sets) they removed 7 of 339 formation sentences, and 3 contracts make no parties because of them:
  - the sponsorship agreement with the glued subtitle above;
  - an amendment whose only formation sentence was a numbered clause with a colon heading ("(a) FOX ASSIGNMENT OF AGREEMENT: Pursuant to ... by and between ...");
  - a distributor agreement whose only one was its "ENTIRE AGREEMENT:" sentence.

  qwen3-1.7b lost 2 right parties on them (American Diabetes Association; Fox Mobile Entertainment, Inc.).
- **A letter whose only sentence that names both sides is its "Re:" line.** "Re: Letter Agreement between ..." and "Re: Amendment No. 1 to Supply Agreement between ..." form nothing, because "Re:" is a field label. Such a letter agreement or letter amendment makes no parties, and its letterhead can then be backed as its issuer (see the first wrong-value limit below). None of 400 real CUAD contracts has a "Re:" line that holds "between". A countersigned side letter ("Re: Side Letter to the Supply Agreement dated ... between ...") formed nothing before the field-label rule too: its first document word, "Letter", is a contract word only when "agreement" follows it.
- **A name wrapped at a line break just before a dotted legal suffix** ("HMM Co.,\nLtd."). It ends the between span early, so the between rule misses the name. Federal Register text and PDFs wrap often.
- **A right name above two signature blocks.** No signature rule backs the line above two blocks side by side, or above a staggered pair of "By:" or "Name:" lines. That includes a limited partnership that signs through its general partner ("RIVERSIDE ENERGY PARTNERS LIMITED PARTNERSHIP" above "By: Riverside GP LLC, its general partner" and "By: /s/ ...").
- **An issuer in a document that has a between sentence, a bracketed role definition or a formation sentence.** No issuing cue ("issued by", "on behalf of") and no signature line backs it there. "This notice is issued by Ashworth District Council" is lost because the notice also says "The car park will be closed between 6 January and 28 February 2027". A contract that makes parties has an issuer only through `[confirm]`, even one its party issued on its own letterhead. A contract that makes no parties is different: its letterhead name can be backed as its issuer (the first wrong-value limit below).
- **Issuers named only where no rule reads.** These are a Federal Register notice's `AGENCY:` field and the subject of a sentence ("the IRS published"). Issuer coverage is reported with no floor.
- **Real names of shapes the rules drop.** These are a name that starts or ends with a document word (agreement, notice, report and the others), one that holds a trade-name marker or phrase ("Formerly Yours Bakery", "Known As Productions"), one that starts in lower case ("eBay Inc."), and one made only of role words.
- **A letterhead line that goes on in lower-case prose** ("Acme Ltd, registered in England") **or ends in a link word** ("of", "and", "the", "&").

Wrong values that can still reach chunks (precision). Most are uncommon shapes; the measured rates are given:

- **A letterhead name as the issuer of a contract that makes no parties.** A contract makes parties only through a sentence that forms it. Its only formation-like sentence may be one the rules refuse: a "Re:" subject line ("Re: Letter Agreement between ..."), or a recital about another agreement ("WHEREAS, the Loan Agreement between ...") in a contract whose preamble has no "between" (a guaranty "made by X in favor of Y", a bank's consent made for a borrower's benefit). Such a contract makes no parties, so a company name alone on a line of its opening (the sender's, the guarantor's or the bank's letterhead) is backed as its issuer when the reply gives it as one.
  - The check that keeps a party from being its own contract's issuer refuses the name only when the reply also gives exactly the same text as a party, case included (runs of whitespace aside), or the name is a role definition's. A capitalised letterhead spelling is not caught: "NORTHWIND PHARMACEUTICALS, INC." against the party "Northwind Pharmaceuticals, Inc.".
  - With qwen3-1.7b, 4 invented letter agreements and letter amendments and 2 invented forms (a bank's consent, a guaranty), all laid out as CUAD's EDGAR PDFs, each put the letterhead company on every chunk as its issuer.
  - None of 400 real CUAD contracts outside these reference sets has the shape. A Federal Register notice from govinfo has no opening place, so it cannot arise there.
  - The same path backed the front-page line "Blackwell Science Ltd", a party of an escrow agreement in the UK "Between: (1) ... (2) ... (3) ..." form, as that agreement's issuer, with the first tuning round's prompt only.
  - The path is open in any document that makes no parties, not only contracts. An issuer-only greedy reader backed headings ("GUARANTY", "CONSENT AND JOINDER", "SECTION 1. PURPOSE", "Part III") this way in 4 recorded documents, 2 of them irs.gov ones, though no real model gave such a value; none of 121 real irs.gov notices, announcements and revenue procedures holds a formation sentence.
  - A signed contract makes no parties either when nothing names its parties: no formation sentence and no contract title on an opening line. A signed guaranty is one: "GUARANTY" is no contract word, and "THIS GUARANTY ... is made ... by X, a Delaware corporation ("Guarantor"), in favor of Y" names its sides with "by" and "in favor of", not "between" or "among". With the chosen model, an invented CUAD-style guaranty with the guarantor's name on its first line put the guarantor on every chunk as its issuer, and its lender, a party, was lost. None of the 111 real CUAD contracts of the development set's fitting half has a guaranty, consent, side letter or commitment letter title near its start, or a guaranty made by one side in favor of the other.
- **A notice title or heading that reads as an agreement's title.** The sentence splitter ends a sentence at a semicolon, and a heading runs on into the sentence after it. So the part of a Federal Register notice title after a semicolon, or a heading glued to the next sentence, reads as a sentence that starts with a title, and the sides it names, given as parties, are backed:
  - "Indian Gaming; Approval of Tribal-State Class III Gaming Compact Amendment Between the Tulalip Tribes of Washington and the State of Washington";
  - "[...; FRL-12407-01-R1] Proposed Cost Recovery Settlement Agreement Between the United States of America and Raytheon Company ...";
  - "Contract Between Sponsor and Household Member;".

  On 666 real 2024-2025 notices that hold "agreement between", "contract between", "amendment between" or a like phrase (of 44,786 notices in the period), qwen3-1.7b put 28 wrong parties on 17 notices this way:
  - 18 on 9 of the Bureau of Indian Affairs' 13 tribal-state gaming compact amendment notices: both sides on every one whose title starts "Approval of";
  - 2 on two EPA cost-recovery settlement notices;
  - 2 on a Millennium Challenge Corporation compact amendment;
  - 4 on 3 Unified Carrier Registration board meeting agendas;
  - 1 on a USCIS form notice;
  - 1 on an OCC rule filing, whose heading "... Statement of the Terms of Substance of the Proposed Rule Change" runs on into "This Amendment No. 2 to the proposed rule change ...".

  With the "This" limit below, that makes 33 wrong parties on 20 notices: 20 of the period's 44,786, about 1 in 2,240. That is rare overall, but it is the rule for the compact-amendment series.
- **A title sentence at a sentence start that describes another agreement:** "Settlement Agreement between the United States and Lone Star Cement Company resolves ...". In contracts the same shape is a definition of another agreement ("“Agency Agreement” means that certain ... by and between SINA Corporation and China Online Housing ..."); about 16 of 400 real CUAD contracts hold one, and on 14 of them qwen3-1.7b named only each contract's own parties, so no wrong value.
- **A numbered in-body heading:** "III. Proposed Agreement Between the Nuclear Regulatory Commission and the State of Connecticut ...". Its numeral ends the sentence before it, so the heading reads as a title.
- **A heading glued before a prepositional opener:** "Purpose Pursuant to the Regulatory Services Agreement between ...". The first word is the heading, not "Pursuant".
- **A notice that reprints an agreement or a memorandum of understanding.** Its heading or its "This Memorandum of Understanding ... between ..." forms the reprinted document, and agencies the reply gives as parties are backed.
- **A notice sentence that starts with "This" and describes an agreement between others:** "This proposed Settlement Agreement between ...", "This new Agreement, between SBA and VA, ...", "This public workshop will be convened and supported by a cooperative agreement between FDA and the Duke-Margolis Institute for Health Policy ...", "This 1968 agreement between Madeline Island Museum, Inc. and the State Historical Society of Wisconsin ...". On the 666 real notices above, qwen3-1.7b put 5 wrong parties on 3 notices this way.
- **A model agreement printed with a sample name:** "This Agreement is made between the Internal Revenue Service and Silver Mesa Casino LLC.".
- **A first line that sets two bodies side by side and ends in an organisation word:** an irs.gov notice whose header reads "Department of the Treasury Internal Revenue Service" on one line has the whole line backed as one issuer (the chosen model gave it on an invented notice). None of the 76 real irs.gov documents of the development set's fitting half opens this way. A private letter ruling's "Internal Revenue Service Department of the Treasury" ends in "Treasury", which is no organisation word, so its line is not backed.
- **A company tied to a party, but not named right after its relation word and "of".** A role definition does not back a company named directly after a relation word and "of" ('a wholly owned subsidiary of Gamma plc ("Gamma")'). With "the" between them ('a subsidiary of the Delta Ltd ("Delta")', 'an affiliate of the Gamma Holdings Inc. ("Gamma")'), or with another tie ('whose parent company is Gamma plc ("Gamma")'; 'guaranteed by Gamma plc, a company registered in England (the "Guarantor")'), the company is backed as a party when the reply gives it as one. Only invented documents show the wrong value: one of the 111 real CUAD contracts of the development set's fitting half names a company this way ("a member of the Federal Home Loan Bank of Cincinnati ("FHLB-Cincinnati")"), and the model did not give it.
- **For qwen3-0.6b only (not the winner)**, in notices, memos and letters laid out one paragraph per line, a letterhead line that is not the issuer: a department above its sub-agency ("DEPARTMENT OF ENERGY" above "Federal Energy Regulatory Commission"), a department and its company in one "From:" field ("Group Legal, Halden Group plc"), and a letter's addressee ("Cascade Labs LLC"). A govinfo notice has no opening place, so its department line cannot arise this way.
- **From before tuning, unchanged.** These are backed when the reply gives them:
  - a reply that runs two names together with clean edges ("Acme Ltd and Beta Corp"), backed whole;
  - a name mentioned inside a between span that is not one of the things it joins;
  - place words of an address inside a between span ("England" in "between Acme Ltd, of London, England, and Beta Corp");
  - the rest of a name that starts with a capitalised "The" ("Hartford" of "The Hartford", "Hartford Insurance" of "The Hartford Insurance");
  - a letterhead or signature name that wraps onto a second line, backed as its first line alone;
  - a heading line given as an issuer whose first and last words are not document words;
  - a role definition's name as the scan cut or glued it, when the reply repeats the same text. One case: a definition at a sentence start whose first word is capitalised but is no sentence opener (such as "This", "Each" or "Pursuant") takes that word into its name. "Agreed Gamma Ltd (the "Agent")" backs the reply "Agreed Gamma Ltd", a wrong value, and not "Gamma Ltd", a lost name.

## Sources

CUAD files come from the Contract Understanding Atticus Dataset (CUAD) v1, The Atticus Project, CC BY 4.0, Hugging Face dataset `theatticusproject/cuad` at revision `a3c393f5d103fd0c516374e4fdff676c8176dcb1`. Only the PDFs under `CUAD_v1/full_contract_pdf/` of at most 300 KB were taken, unmodified.

irs.gov documents and Federal Register notices are works of the United States government and are in the public domain. The irs.gov documents come from `https://www.irs.gov/pub/irs-drop/`. The Federal Register notices are govinfo's per-document HTML (`https://www.govinfo.gov/content/pkg/FR-<publication date>/html/<document_number>.htm`, saved as `fr-<document_number>.html`), one notice per file (Ruling R6: federalregister.gov serves notice bodies only behind bot protection, and its PDF pages carry several notices in two columns that RAGnaroq reads interleaved). The Federal Register API was used for metadata only (agencies, page length, publication date). govinfo's pages carry stray NUL bytes, which RAGnaroq refuses; they were removed when the file was saved (`fr-2026-23030.html` and `fr-2026-23345.html` had them), so the SHA-256 is of the saved file.

| File | Set | Source URL or CUAD path | SHA-256 | Fetched on |
| --- | --- | --- | --- | --- |
| cuad-affiliate-agreements-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Affiliate_Agreements/SteelVaultCorp_20081224_10-K_EX-10.16_3074935_EX-10.16_Affiliate Agreement.pdf | 188efe38ab1c503183e853ee80857ec2b14cb8e3b3c4b7b770ed64d7ebee8e50 | 2026-11-29 |
| cuad-co-branding-1.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Co_Branding/2ThemartComInc_19990826_10-12G_EX-10.10_6700288_EX-10.10_Co-Branding Agreement_ Agency Agreement.pdf | db445255a65067160b9e9a7cf23afbd3379a715d000b0576fa8e7f64982e523c | 2026-11-29 |
| cuad-development-1.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Development/ReedsInc_20191113_10-Q_EX-10.4_11888303_EX-10.4_Development Agreement.pdf | 6648dce9a8d19d1d2e56bc660dd42e64a4e677ffcddedc4635b092d10fc17c4a | 2026-11-29 |
| cuad-distributor-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Distributor/GentechHoldingsInc_20190808_1-A_EX1A-6 MAT CTRCT_11776814_EX1A-6 MAT CTRCT_Distributor Agreement.pdf | 54764f10e7bb726a380443e2cc69898c2727d8da278b74efd793aeb30c9614b6 | 2026-11-29 |
| cuad-endorsement-1.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Endorsement/LifewayFoodsInc_20160316_10-K_EX-10.24_9489766_EX-10.24_Endorsement Agreement.pdf | ae54c931d9e443d75557f2458b0db354026be9ed7a8a5ec8736d010af39a95d6 | 2026-11-29 |
| cuad-franchise-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Franchise/RgcResourcesInc_20151216_8-K_EX-10.3_9372751_EX-10.3_Franchise Agreement.pdf | d238b2639eb25207d179381eee57a0b04af6e42fd416acc22d20aebebb462239 | 2026-11-29 |
| cuad-hosting-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Hosting/Freecook_20180605_S-1_EX-10.3_11233807_EX-10.3_Hosting Agreement.pdf | 4f7f73fad7d3f00c1f17c11894ac56867d049a7de006b38f172120e5c7bf458e | 2026-11-29 |
| cuad-ip-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/IP/RareElementResourcesLtd_20171019_SC 13D_EX-99.4_10897534_EX-99.4_Intellectual Property Agreement.pdf | dc26906de897464aacabde5c10965acfc7a78c7e5aaae6f058687fa5a725e8c2 | 2026-11-29 |
| cuad-license-agreements-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/License_Agreements/LejuHoldingsLtd_20140121_DRS (on F-1)_EX-10.26_8473102_EX-10.26_Content License Agreement2.pdf | dd3c95ae44f7becec76047c09939dfa4ecb1cab3cc26cd6634a6948108d4d3d4 | 2026-11-29 |
| cuad-maintenance-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Maintenance/CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement3.pdf | 1ba7a9a96e1c74e09dd157fbe9567931489702159d6ad833b60c44306d3d5c46 | 2026-11-29 |
| cuad-manufacturing-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Manufacturing/BellringBrandsInc_20190920_S-1_EX-10.12_11817081_EX-10.12_Manufacturing Agreement4.pdf | ee800c93c10a97c1d54a1c99793ffbba6f9fed62e128ed2fa8baf1d7ebff5d14 | 2026-11-29 |
| cuad-marketing-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Marketing/TodosMedicalLtd_20190328_20-F_EX-4.10_11587157_EX-4.10_Marketing Agreement_ Reseller Agreement.pdf | e0e2e96e105138d030e44a2d0d94072264bb166a54ac1f7272fd6cff952bf578 | 2026-11-29 |
| cuad-outsourcing-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Outsourcing/PhotronicsInc_20171219_10-QA_EX-10.28_10982650_EX-10.28_Outsourcing Agreement.pdf | c9e8c673a22051250dcf6e5167502343044ac75763f119764b8f717f8457b472 | 2026-11-29 |
| cuad-promotion-1.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Promotion/VnueInc_20150914_8-K_EX-10.1_9259571_EX-10.1_Promotion Agreement.pdf | 1b714e036261180f8dced0853f50e554ade7c056e55a8fd2fb0ae94fc0193d72 | 2026-11-29 |
| cuad-service-1.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Service/GpaqAcquisitionHoldingsInc_20200123_S-4A_EX-10.8_11951679_EX-10.8_Service Agreement.pdf | 7837df24989af83a369b3f1e8cf7aaf8b2cb38d85faef493496dac19830debde | 2026-11-29 |
| cuad-service-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Service/IntegrityFunds_20200121_485BPOS_EX-99.E UNDR CONTR_11948727_EX-99.E UNDR CONTR_Service Agreement.pdf | 594765b113dee282b0daccfdf0e3402cce747d7012fb4ab9915382232fd1363a | 2026-11-29 |
| cuad-service-3.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_II/Commercial Contracts (Part II-A)/Service/FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT_AMENDMENT.pdf | 76e3cd5fc7ddf48d8898991a316b2cdebe2150a901e6e3fba9cca98bae037f2a | 2026-11-29 |
| cuad-supply-1.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Supply/WestPharmaceuticalServicesInc_20200116_8-K_EX-10.1_11947529_EX-10.1_Supply Agreement.pdf | ea25e96ed00b46720b9faaacbce0369e8e9b77c61cb86777cedf87189226af6d | 2026-11-29 |
| cuad-supply-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Supply/AgapeAtpCorp_20191202_10-KA_EX-10.1_11911128_EX-10.1_Supply Agreement.pdf | 623d1896671b5e948c55988edc44cdd74d0a3e0056e54aa3a266ff4b1480bfb0 | 2026-11-29 |
| fr-2026-22933.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-10/html/2026-22933.htm | a719ec7d48136485c5e3a243f900ce363ba4db0a6aa4368c648c91446e0c4963 | 2026-11-29 |
| fr-2026-22991.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-12/html/2026-22991.htm | 2b92627ff13d12edb2403cf1a7497d1398c9b97276c6321abd2e6caa8f6dc725 | 2026-11-29 |
| fr-2026-23071.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-13/html/2026-23071.htm | 100801b92c028d4f01de8a4fc820e1a6322f617fe1485a1a34778d9b891398a9 | 2026-11-29 |
| fr-2026-23151.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-13/html/2026-23151.htm | 2e5585c5ce99bf3a496fc014df0da9d1ed693c61762b295098ba3780c6a9c88c | 2026-11-29 |
| fr-2026-23345.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-17/html/2026-23345.htm | 590fb86590ec64473e8928ab7a4546ae1712e40237e47f23649e946b6a39584d | 2026-11-29 |
| fr-2026-23391.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-17/html/2026-23391.htm | 94938168bd453d100945a8b915cb445f3a4c4cb8353ac0309ff49d884fb4b480 | 2026-11-29 |
| fr-2026-23457.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-18/html/2026-23457.htm | c6ea54b954cc6704fa4bc95f95889a47013328eef95f298f156459c6c3c3ef7e | 2026-11-29 |
| fr-2026-23498.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-18/html/2026-23498.htm | 823c65fbbba118b122abd02a9674f0410573e2b05f01909754e9ea78adb62925 | 2026-11-29 |
| fr-2026-23683.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-20/html/2026-23683.htm | 9023bf400320292bee6599b263d81fb16ef0116c995a9da152214eb0734a67e8 | 2026-11-29 |
| fr-2026-23701.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-20/html/2026-23701.htm | 4d48a49f2da8499325dc50a2b2e36c4c3a219f6d897ff2d7c74a80a859974be9 | 2026-11-29 |
| fr-2026-23735.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-23/html/2026-23735.htm | 8b4d77196a6a1007990b38a38f8edf7a4628d92f8617714ac59d8827a769fa6b | 2026-11-29 |
| fr-2026-23787.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-23/html/2026-23787.htm | 46c9af47db1a12d48e56ba49be3b1616ec37b1d3eb8e108bf7abc3d10e981ee4 | 2026-11-29 |
| fr-2026-23797.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-23/html/2026-23797.htm | 4f6c7796c1cf69ccc2d4398cccc912482226f2ff0a2916567a7cd2336b3832f2 | 2026-11-29 |
| fr-2026-23822.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-24/html/2026-23822.htm | 0289901c069554f6a6ba11c5980b8cd05e7455ca01f3213658c410c136eb0f22 | 2026-11-29 |
| fr-2026-23905.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-24/html/2026-23905.htm | 1949ac218a9a8c77895574a4f46eebc4cb2aba711d1c7a09755c623e196b24ff | 2026-11-29 |
| fr-2026-23958.html | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-25/html/2026-23958.htm | 6b84ed70fc6a5d07223171fe1805017a62e92393af3e6369a333d73636c22604 | 2026-11-29 |
| irs-a-24-03.pdf | heldout-a | https://www.irs.gov/pub/irs-drop/a-24-03.pdf | bd58aea35d49b1977ea9f4893bdc436e4b7bb2ecd9457e53d54da91bd9919156 | 2026-11-29 |
| irs-a-24-04.pdf | heldout-a | https://www.irs.gov/pub/irs-drop/a-24-04.pdf | a0aea4b86fa9e06b823c88ea7276654bc97f61475c3a71b0e58681d4e3e23188 | 2026-11-29 |
| irs-a-26-01.pdf | heldout-a | https://www.irs.gov/pub/irs-drop/a-26-01.pdf | d07869c6dd871928031e3f153a9523022ec0053afbb90e59d9a6c7842f28d51f | 2026-11-29 |
| irs-a-26-02.pdf | heldout-a | https://www.irs.gov/pub/irs-drop/a-26-02.pdf | d943fa877932bf10208d6e23af59972c229cb9b8d9411a5c895d717b765749a8 | 2026-11-29 |
| irs-n-25-04.pdf | heldout-a | https://www.irs.gov/pub/irs-drop/n-25-04.pdf | d5aae48bedba2e55d1961a2f1b378fd4179f5fb5c9060f4fe74ba20525ceeb5b | 2026-11-29 |
| irs-rp-24-14.pdf | heldout-a | https://www.irs.gov/pub/irs-drop/rp-24-14.pdf | 88e4a4a692b660aeb0af5b0379a51b825af7f1e5f612af6851d702990abfe180 | 2026-11-29 |
| irs-rp-26-06.pdf | heldout-a | https://www.irs.gov/pub/irs-drop/rp-26-06.pdf | 5201b72bd51928ccc9e564d5543e692b438060a6cf85bfe7990841aecdc122d2 | 2026-11-29 |
| cuad-affiliate-agreements-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Affiliate_Agreements/TubeMediaCorp_20060310_8-K_EX-10.1_513921_EX-10.1_Affiliate Agreement.pdf | 8a4eff8f8bcb90448999218e65ee08a5676a60d1df9e0a6f31631c5e1861f3b1 | 2026-11-29 |
| cuad-co-branding-2.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Co_Branding/HealthcentralCom_19991108_S-1A_EX-10.27_6623292_EX-10.27_Co-Branding Agreement.pdf | 346fefe09cc32da6367e30730af0f02cc7532fdff5130628dbafcfea8366e641 | 2026-11-29 |
| cuad-development-2.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Development/ArcaUsTreasuryFund_20200207_N-2_EX-99.K5_11971930_EX-99.K5_Development Agreement.pdf | e917eb721ace4101a21cafb18c530c5449a1814aeee2f29a3a09978ab05ff896 | 2026-11-29 |
| cuad-distributor-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Distributor/ScansourceInc_20190822_10-K_EX-10.39_11793959_EX-10.39_Distributor Agreement.pdf | e73d603d704478a6ded333594741eb009ea3de89cf832114ab624ff3635eb3b5 | 2026-11-29 |
| cuad-distributor-3.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_II/Commercial Contracts (Part II-A)/Distributor/NETGEAR,INC_04_21_2003-EX-10.16-AMENDMENT TO THE DISTRIBUTOR AGREEMENT BETWEEN INGRAM MICRO AND NETGEAR-.pdf | b1ad4c2f07fb2c6a753edcf9c339f9659e0eee2b15aee115f5c9678ee29d9db1 | 2026-11-29 |
| cuad-endorsement-2.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Endorsement/BizzingoInc_20120322_8-K_EX-10.17_7504499_EX-10.17_Endorsement Agreement.pdf | e3bbdb7a34b44ecccb97e2acd20a500f499530ff92f8e50d752740ac3edb3f60 | 2026-11-29 |
| cuad-franchise-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Franchise/SoupmanInc_20150814_8-K_EX-10.1_9230148_EX-10.1_Franchise Agreement3.pdf | ef9e9ec52a71f617e360b3b3210f97eb9bb5da2385461c6f2334ed7044a943af | 2026-11-29 |
| cuad-hosting-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Hosting/PareteumCorp_20081001_8-K_EX-99.1_2654808_EX-99.1_Hosting Agreement.pdf | 72031417b50f6e52fef4056c57923b08f6d643413b5770a838aa9069a717aa47 | 2026-11-29 |
| cuad-ip-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/IP/CerenceInc_20191002_8-K_EX-10.4_11827494_EX-10.4_Intellectual Property Agreement.pdf | 90f601b037396d105278da91ff3db5edc973a673fa87da986327016e5f9a63d6 | 2026-11-29 |
| cuad-license-agreements-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/License_Agreements/XinhuaSportsEntertainmentLtd_20070221_F-1_EX-99.4_645553_EX-99.4_Content License Agreement.pdf | 18bf6bf904264248fc9b98e2ff1ed8fd2bd49133796be6c4584374b294b6a8ed | 2026-11-29 |
| cuad-maintenance-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Maintenance/CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement4.pdf | 0f94e16d4e894aea708da54cb7d133cb77179917fbdcfac66b1601a830e610b0 | 2026-11-29 |
| cuad-manufacturing-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Manufacturing/BellringBrandsInc_20190920_S-1_EX-10.12_11817081_EX-10.12_Manufacturing Agreement2.pdf | c0cc47b84088ef147b795b084b7df61adffe426aff10bc26379303681742460f | 2026-11-29 |
| cuad-marketing-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Marketing/VertexEnergyInc_20200113_8-K_EX-10.1_11943624_EX-10.1_Marketing Agreement.pdf | 499d5177fa01e042ff344a1f9ae3a5f5d700abe9f7efd5beabe5f169755cab08 | 2026-11-29 |
| cuad-outsourcing-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Outsourcing/ImperialGardenResortInc_20161028_DRS (on F-1)_EX-10.13_9963189_EX-10.13_Outsourcing Agreement.pdf | 76fc84de3c64d411971268fda2a5efa607dd26bf80c2ca336922dcd700db712c | 2026-11-29 |
| cuad-reseller-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Reseller/SalesforcecomInc_20171122_10-Q_EX-10.1_10961535_EX-10.1_Reseller Agreement.pdf | e5eac490d8ac0dac0fafd35e0a8872a3f9484e7648a7c93f5548b06cceeccdcd | 2026-11-29 |
| cuad-reseller-2.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Reseller/EhaveInc_20190515_20-F_EX-4.44_11678816_EX-4.44_License Agreement_ Reseller Agreement.pdf | 4ccb55a3acf3506841e0e670fb114aaf6573b70d9d67b3d28c75deab83df0b2f | 2026-11-29 |
| cuad-sponsorship-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Sponsorship/EcoScienceSolutionsInc_20180406_8-K_EX-10.1_11135398_EX-10.1_Sponsorship Agreement.pdf | 952c50ad7875ed86f29dd90104b0dc3d1d1959b642a12ad03926029bff4724cc | 2026-11-29 |
| cuad-sponsorship-2.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Sponsorship/ArcGroupInc_20171211_8-K_EX-10.1_10976103_EX-10.1_Sponsorship Agreement.pdf | 0bc652ae6ab3a7a3c6415671980b954c4acabf5aa5f05e6a298d419160c09508 | 2026-11-29 |
| cuad-transportation-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Transportation/PenntexMidstreamPartnersLp_20150416_S-1A_EX-10.4_9042833_EX-10.4_Transportation Agreement.pdf | 2a5f3c4f00225f134976c2ca5a5a1923bb02a679a772a942792c45c77f978047 | 2026-11-29 |
| cuad-transportation-2.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Transportation/ZtoExpressCaymanInc_20160930_F-1_EX-10.10_9752871_EX-10.10_Transportation Agreement.pdf | c280c948ce15d74b8134cf46657e00b0ceb89b73bde55e66004f3ac6becf04fe | 2026-11-29 |
| fr-2026-22945.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-12/html/2026-22945.htm | 1061e937f282164282b036d00220ff8f76453244dba2a00229bae6da01648f14 | 2026-11-29 |
| fr-2026-23030.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-12/html/2026-23030.htm | 23e3135f7cd0af8ad8284b7bdecd01f2d273ba3daba7e247053c0968c2b1736c | 2026-11-29 |
| fr-2026-23062.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-12/html/2026-23062.htm | e111ccc53fabfa8d005f48f0472dbed0b6274f4b56815426f180ef18cc4e0eb0 | 2026-11-29 |
| fr-2026-23065.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-12/html/2026-23065.htm | bd20ddde824f5c4867ca858b4b5bcad00c406d8048a4916cbe483b73e7aed534 | 2026-11-29 |
| fr-2026-23087.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-13/html/2026-23087.htm | 316a8a912d42f78f77d5d81081774b857d719f46a681e0b48fb65cdaf3fda074 | 2026-11-29 |
| fr-2026-23199.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-16/html/2026-23199.htm | dcb468fc62c37824c4f226e5508148fed8859c4f325a0ee43627ecbeaafde716 | 2026-11-29 |
| fr-2026-23380.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-17/html/2026-23380.htm | ded2629e194e7de58443de763a7c9e677e03eb3cd0ef8599e69525e960a382a8 | 2026-11-29 |
| fr-2026-23382.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-17/html/2026-23382.htm | 2b0791b9255212f4d36ed65c0c63f2dcf8c2b2d32dff9c81e762e36237e94ce9 | 2026-11-29 |
| fr-2026-23523.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-19/html/2026-23523.htm | 1ee7eef3a236c0dc3ef3faab343bde372ccfa554a2156239af6ceae64f3547a4 | 2026-11-29 |
| fr-2026-23602.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-19/html/2026-23602.htm | 311cbbae04fb9b86d9aaa8ee31dd8c09d4961bed5ce5b5b01b56ec1679f4bbdf | 2026-11-29 |
| fr-2026-23655.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-20/html/2026-23655.htm | 6843d59a02f9571b2abe7185e6e6a7133d3c386cacf9cb8f574a1fe303fa14b0 | 2026-11-29 |
| fr-2026-23671.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-20/html/2026-23671.htm | fd936205561526d87a6f87277d84208a6cb303d4556a2f271a3e8064d1ca26b3 | 2026-11-29 |
| fr-2026-23678.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-20/html/2026-23678.htm | bde66ecb8bcf8633635649f095d02847669db97a2f8ab34e5dfcbf83ea656940 | 2026-11-29 |
| fr-2026-23704.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-20/html/2026-23704.htm | 37ef6e6e001b88793a354a584624fc6cb73bc426d4fb8733a026bd345aa02223 | 2026-11-29 |
| fr-2026-23755.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-23/html/2026-23755.htm | 82c78c4ca65d25fb86f55bfc61fd69a6cbe1ab8d83e1d2e04333459a45c4ffc1 | 2026-11-29 |
| fr-2026-24054.html | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-27/html/2026-24054.htm | 00c4e06ef68137760d91e3f277b306f20828039df1c7886cf0278e21194dde83 | 2026-11-29 |
| irs-a-25-06.pdf | heldout-b | https://www.irs.gov/pub/irs-drop/a-25-06.pdf | 8455352425413aeb50fdf53c07326894942cbe2a48cc4ea057c9ac3256cfa181 | 2026-11-29 |
| irs-a-25-08.pdf | heldout-b | https://www.irs.gov/pub/irs-drop/a-25-08.pdf | 62ab78c9659aec3d70cb3297c815801fc91df10bad401661cde5e9e8db3cef03 | 2026-11-29 |
| irs-n-24-02.pdf | heldout-b | https://www.irs.gov/pub/irs-drop/n-24-02.pdf | 4f1e3dde1415ab7d2ecf404faf9750a9e0ab349be160b1cf34253d98c6d36d91 | 2026-11-29 |
| irs-n-24-03.pdf | heldout-b | https://www.irs.gov/pub/irs-drop/n-24-03.pdf | e95fe4c3324c3f473b908a28b7036d66807cadca896fa8e731aec9951517bfe3 | 2026-11-29 |
| irs-n-26-02.pdf | heldout-b | https://www.irs.gov/pub/irs-drop/n-26-02.pdf | 5b3cf75ac589e52e7a65b70bf8000ccc59ba6fa10f3123418958e3d8cf7c9e7c | 2026-11-29 |
| irs-n-26-04.pdf | heldout-b | https://www.irs.gov/pub/irs-drop/n-26-04.pdf | a740381c8b285c7869a9fc1ed60b3bff0b2462d1f14c5d37d8ac74e4d5a3b78c | 2026-11-29 |
| irs-rp-25-10.pdf | heldout-b | https://www.irs.gov/pub/irs-drop/rp-25-10.pdf | 516b3bd7338e2c74715039e96fafa546e7604f20b673c26e68cb85a1267e09e2 | 2026-11-29 |
| cuad-agency-agreements-11.pdf | tuning | CUAD CUAD_v1/full_contract_pdf/Part_II/Commercial Contracts (Part II-A)/Agency Agreements/OLDAPIWIND-DOWNLTD_01_08_2016-EX-1.3-AGENCY AGREEMENT2.pdf | 5887262732ce60cc55b7b86c8c3413a701b95ada83cbfa84ee02a1073d9e6b46 | 2026-11-29 |
| cuad-co-branding-11.pdf | tuning | CUAD CUAD_v1/full_contract_pdf/Part_I/Co_Branding/PaperexchangeComInc_20000322_S-1A_EX-10.4_5202103_EX-10.4_Co-Branding Agreement.pdf | a36c0e93ad85a759bace823a2a888ec12f36c8fa09b8ab9d27258a7689df0e7f | 2026-11-29 |
| cuad-development-11.pdf | tuning | CUAD CUAD_v1/full_contract_pdf/Part_I/Development/PelicanDeliversInc_20200211_S-1_EX-10.3_11975895_EX-10.3_Development Agreement2.pdf | 1338a48b6fb2c762619462dc43c7d4435e85359d7fe46aae238dfe8f077243be | 2026-11-29 |
| cuad-distributor-11.pdf | tuning | CUAD CUAD_v1/full_contract_pdf/Part_I/Distributor/ScansourceInc_20190509_10-Q_EX-10.2_11661422_EX-10.2_Distributor Agreement.pdf | c2ec2d43629350167a8c546c83749db9af830f84bd81455136af8db33f564975 | 2026-11-29 |
| cuad-hosting-11.pdf | tuning | CUAD CUAD_v1/full_contract_pdf/Part_II/Commercial Contracts (Part II-A)/Hosting/HEALTHGATEDATACORP_11_24_1999-EX-10.1-HOSTING AND MANAGEMENT AGREEMENT - Escrow Agreement.pdf | 6cea0f3bf3f61e2fbdd57388b97571423e58b83b5a9e46ca4fd32653bd1df050 | 2026-11-29 |
| cuad-ip-11.pdf | tuning | CUAD CUAD_v1/full_contract_pdf/Part_I/IP/GarrettMotionInc_20181001_8-K_EX-2.4_11364532_EX-2.4_Intellectual Property Agreement.pdf | f92c484e33943e0adb94e80e52fa17d6dcef3126ad355db4b1307d22a4185d51 | 2026-11-29 |
| cuad-license-agreements-11.pdf | tuning | CUAD CUAD_v1/full_contract_pdf/Part_I/License_Agreements/GluMobileInc_20070319_S-1A_EX-10.09_436630_EX-10.09_Content License Agreement4.pdf | fda483c622a73682e4b3d7c27db09bd7a6c51ed080f8ee0029b8a1f690682132 | 2026-11-29 |
| cuad-maintenance-11.pdf | tuning | CUAD CUAD_v1/full_contract_pdf/Part_I/Maintenance/CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement2.pdf | f651b297eaeefeee64a7a23f991a6cf45a7be0cbbbcbd4cfcc3ab58abc2246cc | 2026-11-29 |
| cuad-outsourcing-11.pdf | tuning | CUAD CUAD_v1/full_contract_pdf/Part_I/Outsourcing/FerroglobePlc_20150624_F-4A_EX-10.20_9154746_EX-10.20_Outsourcing Agreement.pdf | 9d8734bf7d20fe8e2e2503c7608e5f19f4ebf5858c65a26ef38cb84bc79eeaa3 | 2026-11-29 |
| cuad-reseller-11.pdf | tuning | CUAD CUAD_v1/full_contract_pdf/Part_I/Reseller/HealthcareIntegratedTechnologiesInc_20190812_8-K_EX-10.1_11776966_EX-10.1_Reseller Agreement.pdf | 7c8b2686abcb9c1418b46b6c6972ed676272965fb4bedb91a84f4dffa353e14b | 2026-11-29 |
| cuad-sponsorship-11.pdf | tuning | CUAD CUAD_v1/full_contract_pdf/Part_I/Sponsorship/AlliedEsportsEntertainmentInc_20190815_8-K_EX-10.34_11788308_EX-10.34_Sponsorship Agreement.pdf | cf48c00dd85b521cb397d45960bbc1b24e7eac0f7bf8ec896ad5c4d185b316a0 | 2026-11-29 |
| cuad-supply-11.pdf | tuning | CUAD CUAD_v1/full_contract_pdf/Part_I/Supply/LohaCompanyltd_20191209_F-1_EX-10.16_11917878_EX-10.16_Supply Agreement.pdf | 4540f4a8bb7090552517312efef883eddc3e5ba87efcbff65f93b9287ec2032e | 2026-11-29 |
| fr-2026-22890.html | tuning | https://www.govinfo.gov/content/pkg/FR-2026-11-10/html/2026-22890.htm | 49b1094ddbded1cdfb500875dcec15c2caa2daa5a57d330a91929b4402fe3d40 | 2026-11-29 |
| fr-2026-22900.html | tuning | https://www.govinfo.gov/content/pkg/FR-2026-11-10/html/2026-22900.htm | e4515b255c7f33e1792290239c1310413b15eb4bb2657768303ac8205f13a684 | 2026-11-29 |
| fr-2026-22972.html | tuning | https://www.govinfo.gov/content/pkg/FR-2026-11-12/html/2026-22972.htm | 7934c3a3514cc089193691d53b1e365167ead6b532150c93a37b2d76b992e091 | 2026-11-29 |
| fr-2026-23088.html | tuning | https://www.govinfo.gov/content/pkg/FR-2026-11-13/html/2026-23088.htm | e563cfb98c8e4491b18646c74522cab3983aefe3df6910ae97ca9b7a98b8eaab | 2026-11-29 |
| fr-2026-23203.html | tuning | https://www.govinfo.gov/content/pkg/FR-2026-11-16/html/2026-23203.htm | 6efdb30866944d97233bb48ba4b5327a884de03779c5cb64b8232423f714eb3f | 2026-11-29 |
| fr-2026-23325.html | tuning | https://www.govinfo.gov/content/pkg/FR-2026-11-17/html/2026-23325.htm | 35ac1bcb4ae3dd103825e853bbc67441b2954da7265f1ba87c3a23018485d92c | 2026-11-29 |
| fr-2026-24115.html | tuning | https://www.govinfo.gov/content/pkg/FR-2026-11-27/html/2026-24115.htm | ac8ef20fb0d6aa59676f98848e3364853e57033182d15fd1f30940bacc173bbe | 2026-11-29 |
| fr-2026-24163.html | tuning | https://www.govinfo.gov/content/pkg/FR-2026-11-27/html/2026-24163.htm | 06a0b9386ff78ece528adbe8e45b689eb28de8ee588ab9760bd9a85bacbf9fc6 | 2026-11-29 |
| irs-a-24-05.pdf | tuning | https://www.irs.gov/pub/irs-drop/a-24-05.pdf | 6f45619005c6b12b2f61f20bb95fc4fb7b118d6465a32de8364aaa7dcc85fb8f | 2026-11-29 |
| irs-a-25-02.pdf | tuning | https://www.irs.gov/pub/irs-drop/a-25-02.pdf | 083d6e5ba005f0a4f77e634cb53d8935b93e39b67d85f2bbff560ae482bff16a | 2026-11-29 |
| irs-n-26-01.pdf | tuning | https://www.irs.gov/pub/irs-drop/n-26-01.pdf | 1799147df290bc563ec450220f799634a29d96e4d3ca902f16eb3d60b7079790 | 2026-11-29 |
| irs-rp-25-06.pdf | tuning | https://www.irs.gov/pub/irs-drop/rp-25-06.pdf | 4339246308eb7c150837a9d24b0fa958f38bd3f129eb9d1319e515c322f498df | 2026-11-29 |
| irs-rp-25-08.pdf | tuning | https://www.irs.gov/pub/irs-drop/rp-25-08.pdf | 9a4b2559d3570e7f8c8a2332e897cdf1ddd4a3254a12e64106f5a95dbb63693e | 2026-11-29 |
| irs-rp-25-09.pdf | tuning | https://www.irs.gov/pub/irs-drop/rp-25-09.pdf | 337a30bfe9d9b8534d3dbcaac681a6f5ddeb28dadf546a79007b944beb3c3e65 | 2026-11-29 |
| irs-rp-26-09.pdf | tuning | https://www.irs.gov/pub/irs-drop/rp-26-09.pdf | 34ad2adbf380af32da70a23f0c28e2be4e786b84e22d878eaa3c3edc5b45ac7e | 2026-11-29 |
| irs-rp-26-10.pdf | tuning | https://www.irs.gov/pub/irs-drop/rp-26-10.pdf | 126a9d72fb82084dd5b71615009d17128d68b787bef1f752050193a6e2cad63c | 2026-11-29 |
