# 0.4.1: Issuer and parties, read by a local model and backed by rules

Status: approved by the owner on 2026-11-29. Approach B.

## Why

In the owner's words: "Filter retrieval by issuer and parties; fields first." Someone querying a vector database built from a RAGnaroq folder wants to narrow the results to the documents of one issuer ("only CBDT circulars", "only IRS notices") or to the documents one party is in ("only the contracts with Acme Ltd"). 0.4.0's `metadata.json` holds only what rules can find (dates, amounts, references, definitions), so no such filter exists.

The roadmap's 0.4.x row holds two projects: fields that need a model, and a model's second opinion on the chunking plan. The owner put the fields first, and within them issuer and parties, because those are what the filters need. The second opinion, the document's own type, its topics and its main date come later.

The library is for general use. Nothing here is tuned to one domain or one application.

## Goals

1. **Issuer and parties in `metadata.json`.** For every document, the issuer or issuers and the parties, each a name quoted exactly from lines of the document, with those lines, their citation and their status, as every 0.4 value has. Each value also says which model proposed it and which rule backed its role.
2. **Two filter keys on every chunk,** `issuer` and `parties`, lists of strings like `dates`. They hold only values whose role a rule backed or a person confirmed, under the name the folder groups them by.
3. **Names kept as written, with safe grouping.** Variants of one name are grouped: case and punctuation, a legal suffix and its abbreviation, an acronym the folder itself spells out, and a contract's own definition. The folder's `metadata.json` lists every name once, with its variants and the documents it is in. Anything else is grouped by an alias table in `ragnaroq.toml`.
4. **Proposals for what no rule backs.** A name the model found whose role no rule backs stays in `metadata.json` as a proposal and is not put on chunks. The folder lists proposals for review, and one line in `ragnaroq.toml` confirms one (or rejects a value).
5. **A pinned local model, opt-in, on a CPU.** It reads only the few places where issuers and parties are named. It is pinned by revision and checksum like RAGnaroq's two other models, runs offline once downloaded, and is cached per file. Turning it on never reads a file again.
6. **Measured.** `ragnaroq evaluate --names LABELS` scores the values that reach chunks against hand-written labels. The release gate is held on real public documents kept aside and scored once: zero wrong values on chunks, and a floor on coverage.

## Non-goals

- **The document's own type, its topics and its main date.** They are summaries, not quotes, so they cannot be grounded the same way. A later release.
- **The model's second opinion on the chunking plan,** and `ragnaroq plan --accept`. A later release.
- **Other entities:** people or organisations merely mentioned, places, products. Only the issuer and the parties.
- **Ollama, Gemini and OpenAI backends.** The model sits behind one small interface so they can be added later; this release ships one pinned Hugging Face model.
- **LangExtract.** It is not needed to read a few short places, and it would pull Google Cloud libraries and pandas into the extra. It may come back for fields that need a whole document.
- **Any change to `embedding_text`, chunk text or chunk ids.**
- **The review screen** (0.5). Review in this release is a list in `metadata.json` and lines in `ragnaroq.toml`.
- **Guaranteed quality outside English.** English is required and measured. Other languages are best-effort and documented as such: no open model that can be the default has confirmed Hindi.

## Anti-goals

These would make the release a failure even if it ran:

- **A wrong value on a chunk:** a name that is not the document's issuer or a party, a name in the wrong role, or two different organisations merged into one name. This is the gate.
- **A value that is not quoted exactly** from non-excluded lines of the document.
- **Reading a file again,** or running OCR again, because the stage was turned on, turned off, or its model changed.
- **A heavier core install.** PyTorch and transformers stay in the optional extra.
- **Network access during a run,** except to download the pinned model when asked to.
- **Different output for the same input** on the same machine with the same model files.
- **A hostile file that stalls a run.** The places read, the model's input and its output are capped, and each document has a time limit.
- **Chunk ids or `embedding_text` changed by this stage,** which would force users to embed their folder again.

## Constraints

- Python 3.12 or newer. The core's dependencies do not change.
- The stage runs on a CPU and must fit an ordinary laptop with 8 GB of RAM. On the build machine (4 CPUs, 15 GB, no GPU) it is measured for time.
- Build environment, checked on 2026-11-29:
  - **Reachable:**
    - Hugging Face, for models and datasets, with Xet transfers turned off, which `disable_xet()` already does.
    - PyPI and irs.gov.
    - federalregister.gov, which the owner chose to allow for the held-out set (section 9).
  - **Blocked:** Ollama's registry, site and downloads; api.openai.com; sec.gov, gov.uk, govinfo.gov, legislation.gov.uk, EUR-Lex and incometaxindia.gov.in; the PyTorch CPU wheel index. PyTorch installs from PyPI with its CUDA libraries, about 5 GB.
- **Chunks keep 0.4's rules:** the same keys on every chunk; lists of strings; `[""]` for an empty list; at most 50 values in a list.
- `ragnaroq index` stays POSIX-only. `ragnaroq convert` works anywhere.
- **`ragnaroq.toml` keeps its 0.4.0 strictness:** an unknown table or key is an error that names its line. It gains exactly three tables, `[names]`, `[confirm]` and `[reject]` (section 6).

## Approaches

| | Approach | Trade-off |
| --- | --- | --- |
| A | **LangExtract over the whole document, Ollama by default,** as the roadmap says; role rules check what it returns. | Ollama is blocked here, so this could not be built or measured unless the owner allowed it in the environment. Ollama models cannot be pinned by checksum the way RAGnaroq pins its others. A whole document on a CPU takes minutes. The extra would pull in Google Cloud libraries and pandas. |
| **B** | **Rules pick the places, a pinned local model reads them, rules check the roles.** The places are the letterhead and opening lines, "issued by" sentences, "between … and …" clauses, bracketed definitions and the signature block. | **Chosen by the owner.** It can be built and measured here, reads a few hundred words a document, follows the pattern of the two existing model features, and the role checks come from the places read. It misses a name given only somewhere else, and it needs PyTorch, as the OCR and image-description extras already do. |
| C | **Rules only, model later.** Patterns such as "between X and Y", `X (the "Contractor")` and letterhead lines. | Deterministic and free to install, but telling a name from the words around it by rule is fragile, so coverage on varied documents would likely miss the floor. It also isn't the model release. |

## Decided with the owner

- **Fields first.** Issuer and parties, for filtering retrieval. The rest of 0.4.x comes later.
- **Names as written, plus safe grouping, plus an alias table** in `ragnaroq.toml`.
- **A model-found value reaches chunks only once a rule backs its role.** Otherwise it is a proposal, which one line in `ragnaroq.toml` can confirm.
- **The gate:** zero wrong values on chunks, plus a floor on coverage, on real documents kept aside and scored once.
- **Approach B.**
- **Held-out sources:** contracts from CUAD for parties; irs.gov and federalregister.gov documents for issuers, with federalregister.gov allowed in the build environment.
- **If the first held-out score fails:** hold the release, fix it on the tuning documents, then score a second held-out set kept in reserve from the start.
- **Proposed in the conversation, and not objected to:**
  - an opt-in local stage that fits a laptop with 8 GB of RAM;
  - filter keys only, with no change to embedded text or chunk ids;
  - no reading a file again when the stage is switched on;
  - English required, other languages best-effort.

## Design

### 1. Where names are looked for

The stage works on a document's paragraphs as `semantic/paragraphs.py` builds them, so excluded lines are already absent. Rules pick up to five kinds of place, each a run of whole lines:

| Place | What it is | Caps |
| --- | --- | --- |
| `opening` | The first lines of the document: letterhead, title block, "From:", "To:" and reference lines, up to the first body paragraph after the title. For a deck, the first slide; for a sheet, its title rows. | 12 lines, 1,000 characters |
| `issued-by` | A sentence with an issuing cue: "issued by", "published by", "prepared by", "by order of", "on behalf of". | 3 sentences |
| `between` | A sentence with "between … and …", "by and between", or "made / entered into … between". Only in the first fifth of the document, or its first three pages. | 3 sentences |
| `definition` | A bracketed role definition: `Acme Ltd (the "Contractor")`, `Acme Ltd (hereinafter "the Supplier")`, `Acme Ltd ("Licensee")`. | 10 |
| `signature` | The last lines of the document, plus lines next to "Signed", "For and on behalf of", "By:", "Name:", "Title:", "Authorised signatory". | 15 lines, 1,000 characters |

The bracketed definition is a new rule. 0.4.0's definitions finder reads only `"X" means …` and `X means …`.

The model's input is at most 4,000 characters for a document: the places in document order, each with a marker naming its kind. A document with no place gets no model call. The lines of each place used are recorded in the document's entry, so a reviewer can see what was read.

### 2. The model reads the places

- **Input:**
  - a fixed prompt, versioned as a recipe (`names-1`);
  - a few fixed examples, general and not tied to a domain;
  - the places' text.
- **Output:** JSON of exactly the shape `{"issuer": [...], "parties": [...]}`, each entry a name copied from the text.
  - Output is parsed strictly. Invalid JSON, another shape, or more than 10 names in a list gives no names for that document, and the informational flag `names.unreadable`.
- **Decoding:** greedy, at most 200 new tokens, and a time limit for each document. The limit's default is the builder's call, set from measurement.
  - A document over the limit gets no names and the flag `names.timeout`.
  - An optional budget for the run stops the stage, with a flag on each document it skipped.
- **The model:**
  - **The pin:** one model from Hugging Face, pinned by revision and by the SHA-256 of each file, as `ocr/describe.py` pins SmolVLM. It is safetensors only, with no remote code, loaded from local files only.
  - **Download:** a missing file is fetched only when the user asks for it, as with `--describe-download`. It is checked against its pinned checksum before loading.
  - **Choice:** the builder picks it by a bake-off on the tuning half, among models with an Apache-2.0 or MIT licence, ungated, that run in 8 GB of RAM on a CPU. Candidates checked on 2026-11-29:
    - Qwen3-1.7B: 2.0 B parameters. Its thinking mode is off for this.
    - Gemma 4 E2B-it: 5.1 B stored parameters, so it fits only quantised.
    - Qwen3-4B-Instruct-2507: 4.0 B parameters, so it also fits only quantised.
  - **Identity:** the model's repository, revision and recipe are recorded with each value.
- **The interface:** one small protocol (`name`, `version()`, `read(places, seconds)`), as the describer has. Tests use stand-ins, and later backends (Ollama, Gemini) plug in behind it.

### 3. Grounding: exact quotes only

- **Finding the name:** each name the model returns must occur verbatim, case-sensitive with whitespace collapsed, in the text of a place it read. Every occurrence in those places is found.
- **Grounding it:** each occurrence is grounded with `locate` and `_grounded`, as 0.4's values are. It gets `text` as written, `line_ids`, `cite`, and `status` as the lowest of its lines.
- **Dropped names:**
  - A name that occurs in no place is dropped, and the informational flag `names.unquoted` counts the drops.
  - A name shorter than 2 characters, made only of digits, or longer than 200 characters is dropped.
  - A name the model gives as a role term ("the Contractor") is replaced by the name its bracketed definition gives in that document. If there is no such definition, it is dropped.
- **Line status:** only a value from accepted lines can reach a chunk. A value from a flagged line stays a proposal, with the reason "line flagged", because an OCR misreading of a name would be a wrong filter value.

### 4. Backing the role

The model says which role each name has. A rule must then back that same role at one of the name's occurrences. The rule's name is recorded in `backed_by`.

**Two contract tests** (set on 2026-11-30, in tuning rounds 4 and 5):
- **A formation sentence** is a `between` sentence that forms the document. After an optional enumerator ("1.", "(a)") and opening quotes, it either starts with "This" in any case, or starts with a title: every word up to and including its first document word starts with a capital letter or a digit or is one of the links of, to, and, for, the, "&", and its first word is not "The", "A" or "An". A title also needs, after the enumerator: no whitespace token before the sentence's last "between" that ends in a colon once closing quotation marks are stripped from it (a field label: "Description:", "Filing:", "Synopsis:", "PURPOSE(S):", "Agreement No.:", "SUPPLEMENTARY INFORMATION:"); no whitespace token before its first document word's token that ends in a comma or a semicolon (a clause break: "WHEREAS, the Loan Agreement between", "On July 1, 2020, the Agreement between"); and a first word, in any case, that is none of these function and part-reference words: about, above, according, after, against, along, also, although, among, and, around, as, at, because, before, besides, between, beyond, but, by, concerning, despite, during, except, following, for, from, further, however, if, in, including, into, like, moreover, nor, notwithstanding, of, on, once, or, per, pursuant, regarding, since, so, subject, than, then, though, through, throughout, to, toward, towards, under, unless, until, upon, via, when, where, whereas, whether, while, with, within, without, yet, chapter, article, section, subsection, part, subpart, paragraph, subparagraph, clause, item. The "This" form needs none of these three. Either way, that first document word stands before the sentence's last "between" and is a contract word. A document word is one of the words the names rules drop as a document's title or type (agreement, memorandum, notice, letter, procedure and the others), a final "s" allowed. The contract words among them are agreement, contract, licence, license, lease, deed, amendment, addendum, schedule, exhibit, annex, appendix, terms, conditions and statement; "memorandum" counts only in "memorandum of understanding" or "memorandum of agreement", and "letter" only in "letter agreement".
  - These form the document: "This Agreement is made between ...", "THIS SOFTWARE DEVELOPMENT AGREEMENT ... by and between ...", "Supply Agreement dated ... between ...".
  - These do not, because they describe an agreement between others: "This revenue procedure provides the form of closing agreement entered into between ...", "The proposed Consent Decree, entered into between ...", "This memorandum summarises the Supply Agreement dated ... between ...", "Description: Sec. 205(d) Rate Filing: Interconnection Agreement between ...", "Synopsis: The Amendment revises the arrangement between ...", "Under the Settlement Agreement between ...", "Pursuant to the Regulatory Services Agreement between ...", "WHEREAS, the Loan Agreement between ...", "Chapter 4 of the Agreement between ...". Neither does "Reference is hereby made to that certain ... Agreement ... between ...", nor a title with a field label or a clause break before its "between" ("SUPPLY AGREEMENT No.: 42 between ...", "ACME, INC. SUPPLY AGREEMENT between ..."), the cost of the test.
- **The party test:** a document makes parties only when one of its `between` or `issued-by` places holds a formation sentence. A bracketed role definition alone does not make parties: a notice defines short names (`Acme Advisers LLC (the "Adviser")`).
- **The issuer gate:** a document passes it only when it has no `between` place, no bracketed role definition and no formation sentence. A document that fails it is treated as a contract for the issuer rules.

**Issuer:**
- `issuer.letterhead`: in `opening`, on a line that holds the name and at most an address or contact part, not a sentence. No cue of another role ("under", "to", "Dear", "Attention", "for") may stand before it on that line. It backs nothing in a document that makes parties (the party test): a contract normally has no issuer. In a document that fails the issuer gate, it does not back a name the reply also gives as a party, or a role definition's name.
- `issuer.issued-by`: straight after an issuing cue in its sentence, in a document that passes the issuer gate.
- `issuer.signature`: in `signature`, in a document that passes the issuer gate: no `between` place, no bracketed role definition and no formation sentence (not a contract). It must stand on a line of its own, or after "For" or "On behalf of".

**Party:**
- `party.between`: inside the span of a formation sentence that a `between` or `issued-by` place holds, as one of the things it joins.
- `party.definition`: the name of a bracketed role definition, in a document that makes parties (the party test).
- `party.signature`: in `signature`, in a document that makes parties (the party test). It must follow "For and on behalf of" or "By:", or stand on its own line above "By:" or "Name:".

**What happens to the result:**
- A backed value goes into `issuers` or `parties` of the document's entry.
- An unbacked value goes into `proposed`, with its role and a plain reason, for example `no rule backs issuer: the name follows "under the authority of"`.
- No rule backs an issuer in a document that makes parties (`issuer.letterhead` backs nothing there, and the issuer gate closes `issuer.issued-by` and `issuer.signature`), and no rule backs a party in one that does not. So one name holds both roles in one document only when `ragnaroq.toml` confirms the second, and a contract that makes parties has an issuer only through `[confirm]`, even one of its parties that issued it on its own letterhead. A contract that makes no parties can have one without it. When the only sentence that would form it is one the title test refuses (a "Re:" subject line, or a "WHEREAS, the ... Agreement between ..." recital in a contract whose preamble has no "between"), `issuer.letterhead` backs a name alone on a line of its opening, such as the sender's or a guarantor's letterhead, when the reply gives it as the issuer. There it refuses a name the reply also gives as a party, or a role definition's name, only when the two texts are equal, case included, once whitespace runs are collapsed: "NORTHWIND PHARMACEUTICALS, INC." on the letterhead is not refused by the party "Northwind Pharmaceuticals, Inc.". And when that refused sentence sits only in an issued-by place, in a document with no between place and no role definition, the issuer gate opens too, so `issuer.issued-by` and `issuer.signature` can back an issuer there (seen only in an invented layout). These are known limits (`references/names/README.md`, "Known limits"). A name is never moved from the role the model gave it to the other.

**People:** a person can be a party when the document makes them one, for example an employee in an employment contract or a taxpayer in an agreement. A person who signs for an organisation ("By: Jane Roe, Director") is not a party; the organisation is. Values come only from the user's own files and stay in their folder.

The cue lists start as above. The builder may extend them on the tuning half, never on the held-out half.

### 5. Grouping names across the folder

This runs at the end of every `index` run.
- **Confirmed names:** the groups that reach chunks, and their names, are made from confirmed values and `[names]` only. A proposal can never rename a group or merge two, because a wrong proposal would otherwise change values on chunks.
- **Proposals:** they are grouped the same way, but only for the review list.

Two names are grouped when:

1. **Same spelling apart from case and punctuation:** they are the same after Unicode NFKC, case-folding, removing `.,'’"` and hyphens, and collapsing whitespace.
2. **A legal suffix and its abbreviation:** Ltd and Limited, Inc and Incorporated, Co and Company, Corp and Corporation, Pvt and Private, LLC and L.L.C. A different suffix is never grouped (Ltd is never Inc).
3. **An acronym the folder spells out:** an acronym of 2 to 8 capitals is grouped with a full name only when a document of the folder gives them together: `Full Name (ACR)`, `ACR (Full Name)` or `Full Name (the "ACR")`. Initials alone never group, because they would merge different organisations across documents.
4. **The alias table:** `[names]` in `ragnaroq.toml`. It is applied first and overrides the rules above.

A group's name is the `[names]` key if it has one. Otherwise it is the longest variant that is not an acronym; ties go to the variant in the most documents, then the first in sorted order.

The folder's `metadata.json` gains:
- **`names`:** each group with its name, its roles, its variants and its documents. For each document it gives the text as written, `backed_by` or `proposed`, and the citation.
- **`proposals`:** each unbacked value, with its file, role, text, reason, and the `[confirm]` line that would confirm it.

Because grouping is folder-wide, a new file can change a group's name. At the end of the run a relabel pass works out each file's `issuer` and `parties` values from the groups.
- **A changed value:** for each file whose values changed, it rewrites only those two keys in the file's `chunks.jsonl` and in the folder's `chunks.jsonl`, without cutting chunks again.
- **`changes.json`:** it lists exactly the chunks whose `issuer` or `parties` list changed, in `chunks_changed`. It compares each chunk's old and new values by chunk id. On the upgrade from 0.4.0 every chunk gains the two keys, so every chunk is listed.
- **When it runs:** the manifest records a hash of the groups and of the three `ragnaroq.toml` tables, so a run knows when a relabel is due even if no file changed.

### 6. `ragnaroq.toml`: names, confirm, reject

```toml
[names]
"Central Board of Direct Taxes" = ["CBDT", "C.B.D.T."]

[confirm]
"circulars/c-7-2026.pdf" = { issuer = ["CBDT"] }
"contracts/acme.docx" = { parties = ["Acme Ltd", "Beta Corp"] }

[reject]
"contracts/acme.docx" = { parties = ["Gamma plc"] }
```

- **`[names]`:** a group's name with its variants. A variant listed under two names is an error that names the line.
- **`[confirm]`:** keyed by a file's exact path from the folder's root. Each value must be the text of a proposal, or of a grounded occurrence in a place that file's stage read. It is then confirmed with `backed_by` `ragnaroq.toml`. A value with no grounded occurrence is reported naming its line and ignored, because a confirmed value must still be quoted.
- **`[reject]`:** removes a value, backed or proposed, from that file.
- **Errors** name their line as for `[chunking]`. Any other table is still an error.
- **What a change costs:** changing `[names]`, `[confirm]` or `[reject]` relabels chunks. It never calls the model, re-reads a file or re-cuts chunks.
- **With the stage off:** the three tables are not applied, and a run says so once on stderr, naming the tables. With no stage, no value or place exists to confirm.

### 7. Chunks: format 0.4.1

- **New keys:** two list keys on every chunk, `issuer` and `parties`. They hold the group names of the document's confirmed values: `[""]` when there are none or the stage is off, and at most 50 values.
- **Unchanged:** `text`, `embedding_text` and the chunk id. Upgrading from 0.4.0 lists every chunk in `chunks_changed` because its metadata changed. A store updates the payload and needs no new embeddings.
- **Docs and tests:** `docs/vector-databases.md` shows filtering on the two keys in each store it covers. The exact key list and its test change as for 0.4.0's keys.

### 8. Incremental runs and the cache

- **Source:** the stage reads only the stored `document.json`, never the original file.
- **Cache key:** each file's manifest entry gains a `names` key. It is a hash of the places' text, the model's identity, the recipe and `NAMES_VERSION`.
  - It is separate from the reading key, so enabling or changing the model never re-reads a file or runs OCR.
  - It is also separate from the chunking key, so the model's results don't re-cut chunks: a changed value only relabels them.
- **Cached results:** the model's raw output is kept beside the file's outputs, in `names.json`, with the model identity and seconds. A run with the same key never calls the model. A run with the stage off does not delete it, so turning the stage back on costs nothing.
- **With the stage off,** documents have empty `issuers`, `parties` and `proposed`, and chunks have `[""]`.
- **`convert`** runs the same stage on one file, behind the same switch.

### 9. Measuring

**The evaluator:** `ragnaroq evaluate FOLDER --names LABELS --out DIR`.
- It runs the stage as `index` does and reads labels from JSON Lines, one line per document: `{"path": …, "issuer": [...], "parties": [...]}`, as written, with any variant allowed.
- It reports, for issuer and parties separately:
  - values on chunks, right and wrong;
  - coverage: labelled values that reached chunks;
  - proposals, right and wrong;
  - names dropped as unquoted;
  - seconds per document, median and maximum;
  - the model's identity.
- **What counts as wrong:** a chunk value is wrong when it matches no label of its role for that document, after both sides are grouped by the folder's groups. A wrong merge therefore counts as a wrong value.
- It exits 1 when any value on a chunk is wrong.

**Reference sets,** in `references/names/`, each document labelled by hand:
- **Tuning set,** used to tune the cues, prompt and examples and to choose the model:
  - **Generated documents,** made byte for byte by a script, as `references/chunking/make_generated.py` makes 0.4's.
    - Formats: notices, circulars, letters, memoranda of understanding and contracts, as Word, PDF, Markdown and HTML.
    - All organisations are invented.
    - Labelled cases include: an authority named next to the issuer; a recital that names a non-party; acronyms with and without their full name; bracketed definitions; an issuer given only in the signature; a document with no issuer; a person as a party, and a person who only signs.
  - **Real documents:** CUAD contracts, irs.gov documents and federalregister.gov notices, none of them in either held-out set.
- **Two held-out sets, A and B,** drawn from the same sources and fixed before any tuning.
  - **Sources:**
    - Contracts from CUAD (the Atticus Project's Contract Understanding Atticus Dataset: 510 commercial contracts from SEC filings, CC BY 4.0, on Hugging Face), for parties.
    - Notices and other documents from irs.gov and federalregister.gov, whose issuers are many agencies, for issuers.
  - **Size:** each set has at least 40 documents. At least 15 have parties, and at least 15 have issuers from at least 8 different organisations.
  - **Committed before tuning:** each set's files and labels are committed, with their sources and hashes and CUAD's attribution, before any cue, prompt or model choice is tuned.
  - **Labels:** the labels are written by hand. CUAD's own party annotations may be used to check them, not as them.
  - **Use:** set A is scored once with the frozen code. Set B is kept in reserve, unread, for the one case below.

**The gate,** on held-out set A with the default model on a CPU:
- zero wrong values on chunks, issuer and parties alike;
- coverage of at least half the labelled parties.
- Issuer coverage is reported, with no floor. The owner set this on 2026-11-30, after the tuning set showed that most issuers are named only where these rules do not look: the Federal Register's AGENCY field, or the subject of a sentence such as "the IRS published". Even a perfect reply could reach about a third of the tuning set's issuers.

**If set A fails the gate,** 0.4.1 is held. The cause is fixed on the tuning set only. The code is frozen again and scored once on set B, and the release ships only if set B passes. Set A's result and the change are recorded either way. If set B also fails, the owner decides.

### 10. Release

- **Versions:** the package is 0.4.1. The metadata format and the chunk format are 0.4.1. `document.json` does not change; whether its schema string moves with them is the builder's call.
- **The extra:** `ragnaroq[semantic]`, the roadmap's name, with the same PyTorch and transformers ranges as `[vlm]`.
- **Docs:**
  - `CHANGELOG.md`.
  - README: the new fields, the switch, the three `ragnaroq.toml` tables, and upgrading from 0.4.0.
  - `docs/vector-databases.md`: filter examples.
  - `docs/chunking.md` and `docs/roadmap.md`: what moved to later releases.
  - The regenerated schema files.

## Left to the builder

- **Rules:** the exact cue lists and their regular expressions, and the place caps, within the limits above.
- **Model:**
  - the prompt and its examples;
  - the per-document time limit's default;
  - the model, chosen from the candidates by a bake-off on the tuning half;
  - its quantisation if needed, within the RAM floor.
- **Code:** the module layout, the CLI flags' names, and the chunk keys' order. Flags such as `--semantic`, `--semantic-models` and `--semantic-download` would mirror `--describe-images`, `--describe-models` and `--describe-download`.
- **Reports:** the wording of the evaluation report and of proposal reasons.
- **Documents:** which CUAD contracts and which irs.gov and federalregister.gov documents go into the tuning set and into held-out sets A and B, within the counts and the sources above.
- **CI:** whether CI runs the real model. Its tests may be skipped in CI, as the describer's are.

## Calls made in writing this

These were not discussed with the owner; each is the writer's call, for checking:

- **Versions:** the release is 0.4.1, and the metadata and chunk formats are 0.4.1.
- **Key names:** the chunk keys are `issuer` and `parties`, and the document fields are `issuers`, `parties` and `proposed`.
- **Line status:** only values from accepted lines reach chunks. A value from a flagged line stays a proposal.
- **Acronyms:** an acronym groups with a full name only when a document of the folder spells it out. This is tighter than "an acronym that matches a name's initials": it avoids merging different organisations.
- **Legal suffixes:** a suffix groups with its own abbreviation, never with another suffix.
- **Role terms:** "the Contractor" resolves only inside its own document, and never groups across documents.
- **`[confirm]` and `[reject]`:** they take exact paths, not patterns, and a confirmed value must still be quoted.
- **LangExtract:** not used in this release.
- **The bracketed definition** is a new rule, not 0.4.0's.
- **No relabelling cost to users:** chunk ids and embedded text stay as they are. A folder-wide relabel pass applies group-name changes, and `changes.json` lists exactly the chunks whose values changed.
- **The coverage floor** is half, separately for issuer and for parties.
- **Grouping:** group names and merges come from confirmed values and `[names]` only. Proposals never change a value on a chunk.
- **People** can be parties. Someone who signs for an organisation is not one.
- **With the stage off,** `[names]`, `[confirm]` and `[reject]` are not applied, and a run says so.
- **The tuning set** includes real documents as well as generated ones, never the same documents as either held-out set.
- **The held-out sizes:** at least 40 documents a set, at least 15 with parties, and at least 15 with issuers from at least 8 organisations.
