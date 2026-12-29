# Names: issuer and parties

New in 0.4.1, optional and off by default. A small local language model reads the few places where a document names who issued it and who its parties are, and rules check every name it gives. A vector database can then be filtered by them: only the notices of one authority, only the contracts with one company.

Two keys on every chunk hold them:

| Key | Holds |
| --- | --- |
| `issuer` | The names of the bodies the document says issued it: its letterhead, an "Issued by" sentence, the signature of a notice or a letter |
| `parties` | The names of the parties a signed contract or agreement is made between, people included when the document makes them parties |

Both are lists of strings, the same on every chunk of a document, and each value is the name of its group in the folder ([Grouping names](#grouping-names)). A list holds at most 50 values, and a chunk with none holds `[""]`, as the other list keys do. Only names that a rule backed or that you confirmed are there, and only from accepted lines. The stage never changes a chunk's `text`, `embedding_text` or id, so a change of names needs no new embeddings: a store updates the payload. [vector-databases.md](vector-databases.md) shows the filters.

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install "ragnaroq[semantic,formats]"
ragnaroq index ./my-folder --semantic --semantic-download
```

The `formats` extra reads Word, Excel, PowerPoint, HTML and Markdown files; leave it out if the folder holds only PDFs and the formats of the core install.

The rules are strict on purpose: a wrong name on a chunk would be a wrong filter, so they let a right name go before they let a wrong one through. On the held-out documents they were scored on, no value on a chunk was wrong, 57.5% of the labelled parties reached the chunks and no issuer did ([Measuring the names](#measuring-the-names)). A name the model found that no rule backs is kept as a proposal, and an entry in `[confirm]` of `ragnaroq.toml` confirms it when the name stands on an accepted line.

## How names are found

**Places.** Rules pick the places where a document names its issuer and parties, from the stored `document.json`. Excluded lines are left out. Each place is a run of whole lines or sentences:

| Place | What it is | Caps |
| --- | --- | --- |
| `opening` | The first lines: letterhead, title block, "From:", "To:" and reference lines, up to the first body paragraph of more than 30 words; a table among them adds its cells. For a deck, the first slide; for a sheet, the rows of its first table | 12 lines, 1,000 characters |
| `issued-by` | A sentence with "issued by", "published by", "prepared by", "by order of" or "on behalf of" | 3 sentences |
| `between` | A sentence with "between … and …", "by and between" or "made / entered into … between", on the first three pages or in the first fifth of the document | 3 sentences |
| `definition` | A bracketed role definition: `Acme Ltd (the "Contractor")`, `Acme Ltd (hereinafter "the Supplier")`, `Acme Ltd ("Licensee")` | 10 |
| `signature` | The last lines, and each line that starts with "Signed", "For and on behalf of", "By:", "Name:", "Title:" or "Authorised signatory", with the line above it | 15 lines, 1,000 characters |

The lines each place took are recorded in the document's `places`, so a reviewer can see what was read.

**A pinned local model reads them.** The places go to the model in document order, each under a marker that names its kind (`[opening]`, `[between]`), at most 4,000 characters a document. A passage that is in two places goes once. A passage that would pass the limit is left out, and a later, shorter one still goes in. A document with no place gets no model call. A document whose places hold no passage that fits is still sent, with an empty input, so no name the model gives can be grounded; that takes every line over 1,000 characters (so there is no opening and no signature) and every issued-by, between or definition sentence over about 4,000. The model has a fixed prompt and three fixed examples (a notice, a contract and a letter, about invented organisations). It answers with JSON of exactly the shape `{"issuer": [...], "parties": [...]}`, which may stand in one fenced `json` block. Anything else, or more than 10 names in a list, gives no names and the flag `names.unreadable`. Decoding is greedy, with at most 200 new tokens, so on one machine the same files and the same input give the same reply.

**Exact quotes.** A name counts only where it stands as the model wrote it, in a passage the model read: the same letters, case and punctuation, with only runs of whitespace forgiven, and not inside a longer word ("Acme" inside "Acmeco" does not count). A party is also found in the text's own spelling when that differs from the reply's only in letter case, or in how a quote mark or apostrophe is written ("ACME LTD" for "Acme Ltd", "O’Neil" for "O'Neil"). The reply's own spelling is tried first, and the value is written as the text spells it. An issuer must match exactly. A name the text does not hold is dropped, and the flag `names.unquoted` counts the drops.

Before that search a name is cleaned: surrounding quotes, a trailing `,`, `:` or `;`, and leading lower-case words such as "the" are removed. A lower-case word that holds a capital or a digit ("eBay", "i3") is a name word and stays. The name must then look like a name. If it does not, it is dropped, with no value and no proposal (unless the model gave only the role term of a definition that names it: then the defined name is a proposal, `named only by its role term`). It is dropped when it:

- is a role word or a run of them ("the Seller", "Party A", "Disclosing Party", "Director");
- starts or ends with a document word, as a document's title or type does ("Services Agreement", "Revenue Procedure");
- holds a trade-name or former-name marker ("dba", "d/b/a", "fka", "formerly", "trading as", "known as");
- holds a word of punctuation alone, other than "&" or a dash ("Acme Ltd / Beta Inc.", "Section 2 --- Prices", "[●]");
- starts with a cue, in any case: the word "From", "To", "By", "Name", "Title" or "Signed", or "Issued by", "Published by", "Prepared by", "On behalf of" or "For and on behalf of". So real names such as "From You Flowers, LLC", "Title Resources Guaranty Company" and "To Go Brands Inc." are dropped too;
- starts with a legal suffix, or holds ":";
- has a description after a comma ("Acme Ltd, a company incorporated in England");
- ends in "of", "the", "for", "and", "&" or a particle such as "de" or "van";
- is shorter than 2 characters or longer than 200.

`[confirm]` can still put such a name on a file's chunks when it stands on an accepted line in a place the stage read: a confirmed value must be quoted, but its shape is not tested.

A role term the document defines ("the Contractor" in `Acme Ltd (the "Contractor")`) becomes the defined name only when the model also gives that name itself. Otherwise the defined name is a proposal (`named only by its role term`). A role term defined with two names, or with none, is dropped.

**Which documents have parties.** A document makes parties only when its parties executed it. It needs both of these:

- **An execution block:** a line that starts with one of these:
  - "By:", "Name:", "Its:", "Per:" or "Signature:", or the same word in capitals, with any space before the colon ("NAME :");
  - "By /s/" or "BY /s/", "/s/", or "\s\";
  - "Signed" or "SIGNED", then "by" or "for" in lower case or in capitals ("Signed by", "SIGNED FOR", "Signed BY");
  - "Authorised", "Authorized" or "Legal", or the same word in capitals, then "Signatory" or "Representative" with or without its capital or in capitals, then a colon, with any space before it ("Authorised signatory:", "LEGAL REPRESENTATIVE :").

  Or a line that starts, in any case, with "In witness whereof", "In witness thereof" or "In witness hereof"; with an acceptance, two of "accepted", "agreed", "acknowledged" and "confirmed" joined by "and" or "&", with "to" allowed after the first ("Accepted and agreed", "Agreed to and accepted", "Acknowledged & confirmed"); or with "Accepted as of". Or a line that ends in "(Seal)", "(Signature)", "(Corporate Seal)" or "(Common Seal)", in any case.
- **A naming signal:** a formation sentence in a between or issued-by place, or a contract title on a line of the opening.

A formation sentence forms the document. It holds "between". A sentence with "among" or "amongst" and no "between" counts only when it also holds an issuing cue such as "on behalf of", because the between place takes only sentences with "between" and the issued-by place only sentences with a cue. So most "by and among" preambles form nothing. A formation sentence starts with "This", or with a title: every word up to its first document word starts with a capital letter or a digit (to, and, for, the and "&" aside), and its first word is not "The", "A", "An" or a word such as "Under", "Whereas" or "Section". Either way, its first document word stands before that "between" and is a contract word. These form the document: "This Agreement is made between …", "THIS SOFTWARE DEVELOPMENT AGREEMENT … by and between …", "Supply Agreement dated … between …". A sentence about an agreement between others forms nothing: "The proposed Consent Decree, entered into between …", "Under the Settlement Agreement between …", "Approval of the … Compact Amendment Between …" (a title with "of" before its document word), "Description: … Agreement between …" (a field label).

A contract title is a line of the opening whose words all start with a capital or a digit (of, to, and, for and the aside), and whose first or last word is a contract word: "AGENCY AGREEMENT", "Exhibit 10.65", "Contract of Employment". The contract words are agreement, contract, licence, license, lease, deed, amendment, addendum, schedule, exhibit, annex, appendix, terms, conditions and statement, with "memorandum" only in "memorandum of understanding" or "memorandum of agreement", and "letter" only in "letter agreement".

So an unsigned contract makes no parties, and nor does a notice or a guidance document with no execution line. A role definition or a "Party A:" label alone is no naming signal, because notices define short names too.

**One role for each document.** No rule backs an issuer in a document that makes parties, and no rule backs a party in one that does not. The rules that back an issuer from a sentence or a signature work only in a document with no between place, no role definition, no formation sentence and no contract title: the issuer gate. The letterhead rule works only in a document with no formation sentence and no contract title. So a contract has an issuer only through `[confirm]`.

**A backing rule for each role.** The model says which role a name has. A rule must then back that same role at one of the name's occurrences, and its name is recorded in `backed_by`:

| Rule | Backs a name that stands |
| --- | --- |
| `issuer.letterhead` | At the start of a line of the opening, or after "From:" alone. The rest of the line is at most a short address or contact part: no sentence, no lower-case word but links and contact words (tel, fax, email), and no "of", "and", "the" or "&" at its end. The name ends like an organisation's: in a legal suffix, or in a word such as authority, bank, board, council, department, office, service, trust or university. In a document with a between place or a role definition, a name the reply also gives as a party, or that a role definition names, is not backed (`a party of this contract`) |
| `issuer.issued-by` | In a document that passes the issuer gate, right after an issuing cue that starts its sentence: "Issued by", "Published by", "Prepared by", "By order of" or "On behalf of" (also "For and on behalf of", and any of them after "Signed"), with one "the" allowed. "This notice is issued by X" backs nothing |
| `issuer.signature` | In the signature of a document that passes the issuer gate, on a line of its own or after "For" or "On behalf of", ending like an organisation's name |
| `party.between` | In a formation sentence, after its "between", "among" or "amongst" and before the clause ends (at ";", at a comma followed by "which", "who", "whose" or "that", at "whereas", in any case, or at the sentence's end, outside brackets), as one of the things it joins: right after that word or "and" (one "the" skipped), after a comma, semicolon or colon, or after an enumerator such as "(1)". Also a name that is a whole line of the opening directly after a "BETWEEN" or "AND" line, or directly before an "and" line (a cover block), and a whole name after "Party A:" or "PARTY 1 :" at the start of a line of the opening (a party label). A cover block's or party label's name holds no capitalised "TO", "ON" or "BY" |
| `party.definition` | As the exact name of a bracketed role definition (`Acme Ltd (the "Supplier")`), or as a whole name followed by its own role definition, with at most a short descriptor that starts with "a" or "an" between them ('Beta Corp, a Delaware corporation ("Beta")'), standing after "between", "and", "by", a comma, a semicolon, a colon or an enumerator. Never in a recital (a passage that starts with "Whereas"), and never right after "of", or "of" and "the", "a" or "an" ('a wholly owned subsidiary of Gamma plc ("Gamma")'). Never when the bracket's term names a document: its last word is a contract word or one of indenture, plan, note, certificate and prospectus ('Lehman Brothers Inc. (the "Original Remarketing Agreement")'). And never for the last of a list of names right after "to" whose plural term is followed by "pursuant to" and the title of another document ("the Underwriting Agreement", "an Old Deed"), unless the clause says "hereby" ('sold to X and Y (the "Underwriters") pursuant to the Underwriting Agreement'). The list is read only in the 200 characters before the name, so a longer one is not refused |
| `party.signature` | In the signature: after "For and on behalf of", or alone on the line directly above a "By:" or "Name:" line. A line above two signature blocks side by side backs a name only when the line is exactly two of the reply's party names, or one of them twice |

Every rule but a definition's exact range needs the whole name, not the start of a longer one: "Acme" is not backed by "Acme Ltd", "Acme-Beta Ltd" or "Acme (UK) Ltd". A name is never moved from the role the model gave it to the other.

**People.** A person can be a party when the document makes them one, such as an employee in an employment contract. A person who signs for an organisation is not: a name after "By:" or "Name:" in a signature is a proposal (`signs for a party`). Nor is a person who acts for a party. No party rule backs a name after "represented by", "by its", "through its", "acting through", "in the person of", "legal representative" or "authorised representative" in its part of the clause. Nor does one back a name followed by ", acting on behalf of", ", acting for", or a title and "of" or "for" ("Mr. R. Kumar, Managing Director of Kumar Textiles Ltd"). The titles are director, president, chairman, chairwoman, chairperson, secretary, treasurer, CEO, CFO, COO and "chief … officer".

**Proposals.** A name the text gives whose role no rule backs stays in the document's `metadata.json` as a proposal, with its role and a plain reason: `no rule backs issuer: the name follows "under the authority of"`, `signs for a party`, `a party of this contract` or `named only by its role term`. A proposal never reaches a chunk. The folder lists every proposal for review, and an entry in `[confirm]` confirms one when the name stands on an accepted line ([`[confirm]`](#ragnaroqtoml-names-confirm-and-reject)).

**Only accepted lines.** A value reaches a chunk only when every line it cites is `accepted`. A name on a flagged or blocked line is a proposal (`line flagged`, `line blocked`), because a misread name would be a wrong filter value. So names from a text-layer PDF reach chunks only when its lines are accepted: cross-checked by OCR, or under `--trust-native`. A line of a PDF that the reader takes for a table is never accepted, even under `--trust-native`, so a name that stands only on such lines reaches no chunk. `[confirm]` cannot give a name that stands only on flagged or blocked lines either. [`ragnaroq review`](commands.md#ragnaroq-review) can settle those lines and tables: what a person compared with the page is accepted, and so are the names on it. The model is asked again only when a line that it reads was corrected.

[references/names/README.md](../references/names/README.md) records each rule, why it was made and what it costs, round by round.

## Switching it on

`--semantic` turns the stage on for `ragnaroq index` and `ragnaroq convert`. Four more flags go with it:

- `--semantic-models DIR`: the folder that holds the model's files. Without it, the Hugging Face cache.
- `--semantic-download`: fetch the missing files, into `--semantic-models` or the cache. Without it nothing is fetched, and a run whose files are missing stops with exit code `1` and a message that names this flag.
- `--semantic-seconds SECONDS`: the time one document may take the model (default 31). A document over it gets no names and the flag `names.timeout`; a later run asks again only under a longer limit.
- `--semantic-budget SECONDS`: the time the model may spend in one run. Documents it does not reach are flagged `names.budget`, and a later run names them.

The extra `ragnaroq[semantic]` holds PyTorch and transformers, in the same ranges as `ragnaroq[vlm]`; the core install does not change. The model is Qwen3-1.7B (`Qwen/Qwen3-1.7B`, Apache-2.0), loaded in bfloat16: about 4.1 GB of files. Its files are pinned to one revision and checked against SHA-256 sums before anything is loaded; they are safetensors only, and no code from the model's repository is run. It runs offline on a CPU, and only `--semantic-download` uses the network.

On the build machine (4 CPUs, 15.7 GiB of RAM, no GPU) it peaked at 4.50 GiB of resident memory in the bake-off that chose it. A document asked took a median of 5.30 seconds on the tuning set (95th percentile 10.42, maximum 19.29), and 7.01 seconds on held-out set B (95th percentile 11.78, maximum 12.01). The default limit of 31 seconds is three times the 95th percentile measured when the model was chosen (10.33 seconds), rounded up. The one-time load of the model is not counted in a document's seconds. A model that will not load fails the document (`names.failed`), and a later run asks again.

Turning the stage on or off, or changing its model or its settings, never reads a file again, runs OCR or cuts chunks again: the stage reads only the stored `document.json`, and a change of names only relabels chunks. The `names.*` flags (`names.unquoted`, `names.unreadable`, `names.timeout`, `names.failed`, `names.budget`) only inform; they never change a file's status. An index run says on stderr how many documents the model could not read (timed out, failed, or not reached within the budget). A failed or skipped document is asked again on the next run, and a timed-out one only under a longer limit.

`ragnaroq convert FILE --out DIR --semantic` names one file and labels its chunks in `DIR`. It reads no `ragnaroq.toml`, so `[names]`, `[confirm]` and `[reject]` do not apply to it.

## `ragnaroq.toml`: `[names]`, `[confirm]` and `[reject]`

Three tables join `[chunking]` ([Overrides](chunking.md#overrides-ragnaroqtoml)) and `[index]` ([Commands](commands.md#settings-that-stay-index)):

```toml
[names]
"Internal Revenue Service" = ["IRS", "I.R.S."]

[confirm]
"notices/notice-2026-07.pdf" = { issuer = ["IRS"] }
"contracts/acme.docx" = { parties = ["Acme Ltd", "Beta Corp"] }

[reject]
"contracts/acme.docx" = { parties = ["Gamma plc"] }
```

- **`[names]`** gives a group's name and its variants. It is applied before the acronym rule, which never joins two of its groups. Its spellings are compared as grouping compares them, with case, punctuation and the short form of a legal suffix set aside (Ltd and Limited fold together, Ltd and Inc do not; [Grouping names](#grouping-names)), so it can join groups but cannot split names that fold together. Two entries whose spellings fold together, such as `"Acme Ltd"` and `"ACME Limited"`, are an error that names both lines, and a variant listed under two names is an error that names its line; a name and its own variants may fold together.
- **`[confirm]`** puts names on one file's chunks, with `backed_by` `ragnaroq.toml`. It takes the file's exact path from the folder's root, not a pattern: a path that holds brackets, `*` or `?` is written as it is (`"scans/Supply [signed].pdf"`). A value must still be quoted: the text of a proposal, or of a name in a place the stage read for that file, on an accepted line. A value that is not, or that stands only on flagged or blocked lines, is reported with its line and ignored. Each entry of the folder's `proposals` gives the line to paste for its one name (`confirm`).
  - **One entry for each file.** To confirm several names of one file, put them in one entry, as `"contracts/acme.docx"` above, with `issuer = [...]` beside `parties = [...]` when it needs both. The folder's `confirm` gives that entry for each file with a proposal: one line with every name proposed for it, each once. It holds every proposal, so take out any name you do not want confirmed before you paste it. When the file already has an entry, add the new names to that entry instead. The same path twice under the `[confirm]` or `[reject]` header, or in a `[confirm."path"]` table, stops the run with a message that names both lines and says to merge them; written another way (a quoted `["confirm"]` header, or `confirm."path"` keys before any header), it stops the run with TOML's message and its line.
  - **The line keeps the model's role.** A party the model gave only as the issuer is proposed as an issuer, so its line says `issuer`. To put it on the chunks as a party, write it under `parties`.
- **`[reject]`** takes names off one file, backed or proposed, by its exact path, written as it is, as for `[confirm]`. Write each name as the document writes it: the `text` of the value or proposal in the file's `metadata.json`, not the group name on its chunks. Case counts; only runs of whitespace are forgiven. A name that matches nothing is ignored without a note.

A mistake stops the run before any file is read, with a message that names the line, as for `[chunking]`; any other table is still an error. A `[confirm]` or `[reject]` key that names no file of the run (one that is not in the folder, or that failed or was skipped) is reported with its line and not applied; when the key holds `*`, `?` or `[`, the note adds that a key is an exact path, not a pattern. Editing the three tables relabels chunks: it never calls the model, reads a file again or cuts chunks again. With the stage off they are not applied, and a run says so once.

## What the stage writes

- **`files/<file-id>/names.json`**: the model's raw reply, with the model, the SHA-256 of what it read, the time limit and the seconds it took. It is keyed by the file's content, how the file was read, the model and the version of what the model reads (`NAMES_VERSION`), so a run with the same key never asks the model again. The rules that back a name have their own version (`BACKING_VERSION`): when it changes, every file is named again from the answer kept here, without the model. A run with the stage off keeps it, so turning the stage back on costs nothing. A timeout is kept with its limit; a failure, and a document the budget did not reach, are not kept and are asked again on the next run. `convert --semantic` writes it into `--out`.
- **A document's `metadata.json`** gains `issuers` and `parties` (each value grounded as every value is, with `backed_by` and the model that found it), `proposed` (each with its role and reason), `aliases` (the acronyms the document spells out beside one of these names, on accepted lines) and `places` (the lines of each place read). A name's `value` there is `""`, and its `text` is the name as written.
- **The folder's `.ragnaroq/metadata.json`** gains `names`, every group once, with its name, its roles, its variants and its documents (for each, the text as written, `backed_by` and the citation), `proposals`, every proposal, with its file, role, text, group, reason, citation and its line for `[confirm]` (`confirm`), and `confirm`, one entry for each file with a proposal, with its path and its whole `[confirm]` entry (`confirm`), which holds every name proposed for the file. A line confirms a name only when it stands on an accepted line, so it does not work for a `line flagged` or `line blocked` proposal whose name stands on no accepted line. In its `documents`, each issuer and party has as its `value` the name of its group, the value its chunks carry.

## Grouping names

At the end of every index run the confirmed names of the whole folder are grouped. Two names are one group when:

1. **They differ only in case and punctuation:** they are the same after Unicode NFKC, case-folding, removing `.,'’"` and hyphens, and collapsing whitespace.
2. **They differ only in a legal suffix and its abbreviation:** Ltd and Limited, Inc and Incorporated, Co and Company, Corp and Corporation, Pvt and Private, LLC and L.L.C. A different suffix never groups: Ltd is never Inc.
3. **A document of the folder spells out an acronym** of 2 to 8 capitals beside a full name, as `Full Name (ACR)`, `ACR (Full Name)` or `Full Name (the "ACR")`, and the acronym's letters are the initials of the full name's words. The pair only joins two names that are already confirmed values of the folder; it never adds a name. An acronym spelled out to two different names joins neither. Initials alone never group, because they would merge different organisations.
4. **`[names]` says so.** It is applied first. It can join groups, but it cannot split names that rules 1 and 2 make one.

A group's name is its `[names]` key if it has one. Otherwise it is the longest variant that is not an acronym; ties go to the variant in the most documents, then to the first in sorted order. Groups and their names are made from confirmed values and `[names]` only: a proposal can never rename a group or merge two. Because grouping is folder-wide, a new file can rename a group; the run then rewrites the two keys of the chunks concerned, without cutting them again, and lists the chunks whose `issuer` or `parties` changed in `chunks_changed`. `convert --semantic` groups the one document's own names.

## Measuring the names

`ragnaroq evaluate FOLDER --names LABELS --out DIR` names a copy of the folder and scores the values on its chunks against hand-written labels: a value is wrong when it is not a labelled name of that document and role, and a wrong merge is wrong. [evaluating.md](evaluating.md#evaluating-the-names) has the details.

The release gate, on a held-out set of public contracts, irs.gov documents and Federal Register notices scored once: no wrong value on a chunk, for issuer and parties alike, and at least half the labelled parties covered. Issuer coverage is reported, with no floor.

| Set | Issuer: right / wrong / labelled | Parties: right / wrong / labelled | Seconds a document asked: median, 95th percentile, maximum |
| --- | --- | --- | --- |
| Held-out set A, scored once, at the rules of tuning round 5 | 0 / 0 / 26 (0%) | 14 / 2 / 40 (35%) | 6.65, 10.25, 14.61 (31 documents) |
| Held-out set B, scored once, at the final rules of 0.4.1 | 0 / 0 / 27 (0%) | 23 / 0 / 40 (57.5%) | 7.01, 11.78, 12.01 (33 documents) |
| Tuning set, at the final rules of 0.4.1 | 7 / 0 / 23 (30.4%) | 30 / 0 / 45 (66.7%) | 5.30, 10.42, 19.29 (46 documents) |
| Tuning set, at the rules of 0.4.2 | 7 / 0 / 23 (30.4%) | 30 / 0 / 45 (66.7%) | 4.05, 8.40, 14.12 (46 documents) |

Set A was scored before the one-time load of the model was taken out of the clock, so the seconds of the first document asked there include the load; set B and the tuning set were scored after that change.

Set A failed the gate. The rules were then fixed on other documents (the tuning set and a development set of real documents from outside every reference set), frozen again, and set B, kept unread for this case, was scored once: it passes. 0.4.2 reads a page of PDF prose as text, not as a one-column table, and adds two guards on role definitions; the held-out sets were not scored again. On the development set it covers 51.4% of the labelled parties with no wrong value, against 43.4% at 0.4.1. The reports are in [references/results/](../references/results), and the [changelog](../CHANGELOG.md) gives every number.

## Limits of the names

- **Only the places are read.** A name given only elsewhere is missed. Issuer coverage is low for this reason: many issuers are named only where the rules do not look, such as the `AGENCY:` field of a Federal Register notice or the subject of "the IRS published".
- **Parties need a signed and named contract.** An unsigned contract, a draft or a form makes no parties. Neither does a signed one with no formation sentence and no contract title, such as "made by X and Y" under no title, or a guaranty. A "by and among" preamble with no issuing cue forms nothing either: under a contract title its names are backed only by their own role definitions, a cover block, a party label or a signature block, and with no title the contract makes no parties.
- **Many right names stay proposals.** A name on a flagged line, a name the rules cannot place in a clause they accept, and a party the model gives only as the issuer are not backed. `[confirm]` gives a name the rules cannot place, or a party given only as the issuer (written under `parties`). It cannot give a name that stands only on flagged or blocked lines: that name reaches the chunks only once its line is accepted, by an OCR cross-check or under `--trust-native`, and a line of a PDF read as a table is never accepted.
- **A few rare shapes can still put a wrong value on a chunk.** They include a letterhead taken as the issuer of a letter agreement or a guaranty that has no title line, a signed notice that quotes or reprints an agreement, a person with a title the rules do not list ("General Manager of"), a role definition of a company that is not a party (an insurer, a guarantor) or that bought in an earlier deal and stands alone ('sold the shares to Gamma plc (the "Purchaser") pursuant to the Share Purchase Agreement'), and two columns read as one line.
- **English only is measured.** Other languages are best-effort.
- **The cache holds on one machine.** The cache, and the same output for the same input, hold on one machine: another machine, or another version of PyTorch or transformers, may give another reply, and an upgrade of either asks the model again.
- **The time limit and the budget are wall-clock limits,** so on a slow or busy machine they can change which documents get names.
- [CHANGELOG.md](../CHANGELOG.md) lists every limit of 0.4.2, with its cost.
