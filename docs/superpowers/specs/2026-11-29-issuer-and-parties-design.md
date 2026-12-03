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

- **Cleaning the name:** each name the model returns is cleaned before anything else. Whitespace is collapsed; a trailing ",", ":" or ";" and one matching pair of surrounding quotes, straight or curly, are removed until nothing changes; then every leading word that starts with a lower-case letter ("the", "and", "between") is removed, up to a word that holds a capital or a digit ("eBay", "i3", "iPAYMENT"). The cleaned name must look like a name. If it does not, it is dropped: it is no value and no proposal. It must:
  - start with a capital letter or a digit, or with a lower-case word that holds a capital or a digit, and hold such a word or a word that starts with a capital that is not a link ("of", "the", "for"), a legal suffix, a stop word or a role word;
  - not be a role word or a job title, or a run of them with qualifiers: "the Seller", "Party A", "Disclosing Party", "Seller/Buyer", "Director";
  - not be a document's title or type: neither its first nor its last word is a document word such as Agreement, Notice, Procedure, Memorandum or Schedule ("Services Agreement", "Revenue Procedure");
  - not start with a cue ("Issued by", "Published by", "Prepared by", "By order of", "On behalf of", "By", "Name", "Title", "Signed", "From", "To") or a legal suffix, and not hold ":";
  - not hold a trade-name or former-name marker anywhere ("dba", "d/b/a", "oba", "fka", "aka", "t/a", "nka", "formerly"; an opening bracket or quote before it and a closing one or a stop after it are ignored), nor the words "known as", "doing business as", "trading as" or "operating as";
  - hold no description after a comma ("Acme Ltd, a company incorporated in England"), and not end in a link, a particle, "&" or a stop word. A last word that starts with a lower-case letter is allowed only when it is a legal suffix or holds a capital or a digit.

  Two names run together ("Acme Pty Ltd Beta S.A.") are not refused here. A rule that refused a legal suffix followed by another capitalised word was removed in tuning round 3, because it dropped real legal forms ("Riverside Energy Partners Limited Partnership", "Kessler Maschinenbau GmbH & Co. KG"); a reply that runs two names together with clean edges can be backed whole, a known limit.
- **Finding the name:** each name the model returns must occur verbatim, case-sensitive with whitespace collapsed, in the text of a place it read. Every occurrence in those places is found.
  - **A party in the text's own spelling.** A party, not an issuer, is also found in every spelling of the text that differs from the reply's only in letter case, or in how a quote mark or apostrophe is written (' ‘ ’ ʼ ` are one mark, and " “ ” are another). Such a spelling counts only when it is itself a name: name-shaped, not a role term and not a dropped name.
  - **Order.** The reply's own spelling is tried first, for the signatory test and for backing. Another spelling backs only when no occurrence of the reply's own spelling is backed.
  - **The value** is the text's spelling, entered once per spelling.
  - **An issuer is not folded.** Folding it backed a wrong letterhead.
- **Grounding it:** each occurrence is grounded with `locate` and `_grounded`, as 0.4's values are. It gets `text` as written, `line_ids`, `cite`, and `status` as the lowest of its lines.
- **Dropped names:**
  - A name that occurs in no place is dropped, and the informational flag `names.unquoted` counts the drops.
  - A name shorter than 2 characters, made only of digits, or longer than 200 characters is dropped.
  - A name the model gives as a role term ("the Contractor") becomes the name its bracketed definition gives in that document only when the model also gives that name itself, in either list. Otherwise the defined name becomes a proposal in that role, with the reason "named only by its role term", because the defined name was found by a rule alone and no model quoted it. A role term defined with two different names is dropped, and so is a role term with no definition.
  - A name that holds a word with no letter or digit, other than "&", "-", "–" or "—", is dropped and is no proposal either ("Acme Ltd / Beta Inc.", "Section 2 --- Prices", "[●]").
  - A lower-case word that holds a capital or a digit ("eBay", "i3", "iPAYMENT") is a name word. It is not dropped from the front of a name or a role term, and it can start or end a name.
- **Line status:** only a value from accepted lines can reach a chunk. A value from a flagged line stays a proposal, with the reason "line flagged", because an OCR misreading of a name would be a wrong filter value.

### 4. Backing the role

The model says which role each name has. A rule must then back that same role at one of the name's occurrences. The rule's name is recorded in `backed_by`.

**The contract tests.** They were set on 2026-11-30, in tuning rounds 4 and 5. Round 6 changed them on 2026-12-03 on a development set of real documents.

- **A formation sentence** is a sentence that forms the document.
  - **Its list word.** It holds "between". A sentence with no "between" can hold "among" or "amongst" instead, and its last such word then plays the part of "between" below. A `between` place takes only sentences with "between", so only an `issued-by` place can hold a formation sentence with "among".
  - **Its start.** After an optional enumerator ("1.", "(a)") and opening quotes, it either starts with "This" in any case, or starts with a title.
  - **A title.** Every word up to and including its first document word starts with a capital letter or a digit, or is one of the links to, and, for, the and "&". Its first word is not "The", "A" or "An". The links leave out "of": a title with "of" before its first document word names an act on another document ("Approval of the ... Compact Amendment Between ...", "Notice of Filing of ...", "Heads of Terms between ...").
  - **What a title also needs,** after the enumerator:
    - no whitespace token before the sentence's last "between" that ends in a colon once closing quotation marks are stripped from it. Such a token is a field label: "Description:", "Filing:", "Synopsis:", "PURPOSE(S):", "Agreement No.:", "SUPPLEMENTARY INFORMATION:".
    - no whitespace token before its first document word's token that ends in a comma or a semicolon. That is a clause break: "WHEREAS, the Loan Agreement between", "On July 1, 2020, the Agreement between".
    - a first word, in any case, that is none of these function and part-reference words: about, above, according, after, against, along, also, although, among, and, around, as, at, because, before, besides, between, beyond, but, by, concerning, despite, during, except, following, for, from, further, however, if, in, including, into, like, moreover, nor, notwithstanding, of, on, once, or, per, pursuant, regarding, since, so, subject, than, then, though, through, throughout, to, toward, towards, under, unless, until, upon, via, when, where, whereas, whether, while, with, within, without, yet, chapter, article, section, subsection, part, subpart, paragraph, subparagraph, clause, item.

    The "This" form needs none of these three.
  - **The document word.** Either way, the sentence's first document word stands before its last "between" (or "among" or "amongst") and is a contract word.
    - A document word is one of the words the names rules drop as a document's title or type (agreement, memorandum, notice, letter, procedure and the others), a final "s" allowed.
    - The contract words among them are agreement, contract, licence, license, lease, deed, amendment, addendum, schedule, exhibit, annex, appendix, terms, conditions and statement. "memorandum" counts only in "memorandum of understanding" or "memorandum of agreement", and "letter" only in "letter agreement".
  - **These form the document:** "This Agreement is made between ...", "THIS SOFTWARE DEVELOPMENT AGREEMENT ... by and between ...", "Supply Agreement dated ... between ...", "This Agreement is entered into by and among ...".
  - **These do not,** because they describe an agreement between others:
    - "This revenue procedure provides the form of closing agreement entered into between ...";
    - "The proposed Consent Decree, entered into between ...";
    - "This memorandum summarises the Supply Agreement dated ... between ...";
    - "Description: Sec. 205(d) Rate Filing: Interconnection Agreement between ...";
    - "Synopsis: The Amendment revises the arrangement between ...";
    - "Under the Settlement Agreement between ...", "Pursuant to the Regulatory Services Agreement between ...", "WHEREAS, the Loan Agreement between ...", "Chapter 4 of the Agreement between ...";
    - "Reference is hereby made to that certain ... Agreement ... between ...".
  - **The cost of the test.** A title with a field label or a clause break before its "between" forms nothing either ("SUPPLY AGREEMENT No.: 42 between ...", "ACME, INC. SUPPLY AGREEMENT between ...").
- **A contract title** is a line of the `opening` place that holds a contract's title or exhibit legend: "AGENCY AGREEMENT", "Exhibit 10.65", "Contract of Employment".
  - Every word of the line starts with a capital letter or a digit, or is one of of, to, and, for and the.
  - Its first or its last word is a contract word, a final "s" allowed.

  A notice's title ("Notice of Road Closure", "Boat Licences for the Coming Season") is none.
- **An execution block** is a line that is not excluded and, stripped of whitespace at its ends, has one of these:
  - **At its start, a signature cue written with a capital:**
    - "By", "Name", "Its", "Per" or "Signature", in title or upper case, then a colon, a space allowed before it ("By:", "NAME :");
    - "By /s/" or "BY /s/", "/s/", or "\s\";
    - "Signed" or "SIGNED", then "by" or "for" in lower or upper case as a whole word;
    - "Authorized", "Authorised" or "Legal", in title or upper case, then "Signatory" or "Representative" in title, lower or upper case, then a colon.
  - **At its start, in any case:**
    - a testimonium ("in witness whereof", "in witness thereof", "in witness hereof");
    - an acceptance: "accepted", "agreed", "acknowledged" or "confirmed", an optional "to", "and" or "&", then one of the four as a whole word ("Accepted and agreed", "Agreed to and accepted"), or "accepted as of".
  - **At its end, in any case:** "(seal)", "(signature)", "(corporate seal)" or "(common seal)".
- **The party test.** A document makes parties only when its parties executed it. It needs both of these:
  - an execution block;
  - a naming signal: a formation sentence in a `between` or `issued-by` place, or a contract title on a line of the `opening` place.

  A bracketed role definition alone does not make parties: a notice defines short names (`Acme Advisers LLC (the "Adviser")`). A party label ("Party A:") is no naming signal either. Some documents make no parties at all:
  - An unsigned contract makes no parties.
  - A notice or guidance document makes none unless it shows an execution block. No Federal Register notice and no irs.gov document of the development set's fitting half has one.

  A signed notice that holds a formation sentence or a contract title does make parties. This is a known limit.
- **The issuer gate.** A document passes it only when it has no `between` place, no bracketed role definition, no formation sentence and no contract title. A document that fails it is treated as a contract for the issuer rules.

**Organisation shape.** A name that `issuer.letterhead` or `issuer.signature` backs by its line alone must look like an organisation's. Its last word must be a legal suffix, or one of these words, case-folded and without punctuation at its ends: administration, agency, association, authority, bank, board, bureau, centre, center, college, commission, committee, council, department, division, federation, foundation, fund, group, hospital, institute, institution, ministry, office, organisation, organization, partnership, service, services, society, trust, union, university. A document's title ("2025 Standard Mileage Rates"), a section heading ("Part III") or a person's line is none. The list is English only.

**Issuer:**
- `issuer.letterhead`:
  - **Where.** In `opening`, on a line that holds the name and at most an address or contact part, not a sentence. No cue of another role ("under", "to", "Dear", "Attention", "for") may stand before it on that line. The name has the organisation shape.
  - **When it is closed.** It backs nothing in a document that has a formation sentence in a `between` or `issued-by` place or a contract title on an opening line: a contract normally has no issuer.
  - **A party is not its contract's issuer.** In a document that fails the issuer gate, it does not back a name the reply also gives as a party, or a role definition's name. The names are compared whitespace-collapsed, in any letter case, with every quote mark and apostrophe written one way.
- `issuer.issued-by`: the name follows an issuing cue that starts its sentence, in a document that passes the issuer gate.
  - **The cue.** The whole text before the name in its sentence is whitespace-collapsed and case-folded, and one last "the" is removed. It must then be "issued by", "published by", "prepared by", "by order of" or "on behalf of", also "for and on behalf of" or "for, & on behalf of", with an optional "signed " before it.
  - "Issued by the Pennine Water Authority under its powers." and "Signed for and on behalf of Alder Brook Foundation" back the name.
  - "This notice is issued by X" and "... guidance issued by the Department of the Treasury ..." do not.
- `issuer.signature`: in `signature`, in a document that passes the issuer gate: no `between` place, no bracketed role definition, no formation sentence and no contract title (not a contract). It must stand on a line of its own, or after "For" or "On behalf of", and it has the organisation shape.

**Party.** Each rule backs only in a document that makes parties (the party test), and never at an occurrence the representative guard below refuses.
- `party.between` backs in three ways.
  - **A formation sentence.** The name is inside the span of a formation sentence that a `between` or `issued-by` place holds, as one of the things it joins. A span starts after "between", "among" or "amongst".
  - **A cover block.** A line of the `opening` place backs a name when all of these hold:
    - the name is the whole line;
    - the line directly follows a link line, or directly precedes an "and" line. A link line is one word, "between", "and", "among" or "amongst" in any case, a colon allowed ("BETWEEN", "AND:");
    - the name holds no capitalised stop word ("TO", "ON", "BY").
  - **A party label.** A whole name backs when all of these hold:
    - the text before it on its line of the `opening` place is only "Party", one letter or digit and a colon, in any case, with a space allowed on either side of the letter or digit and a full-width colon allowed ("Party A:", "PARTY B :", "Party 1：");
    - the name holds no capitalised stop word.
- `party.definition` backs in two ways.
  - **The name of a bracketed role definition**, as its exact range.
  - **A descriptor definition.** A whole name backs when it stands at an entry edge and its own role definition follows it.
    - **An entry edge** is one of these:
      - a list edge: after "between", "and", "among" or "amongst", one "the" skipped; after a word that ends in ",", ";" or ":"; or after an enumerator;
      - after "by";
      - after nothing but punctuation in its passage.
    - **Its own role definition** is one of these:
      - a bracket that holds a quoted term or "hereinafter", directly or after ", " ('(the "Licensor")', '(hereinafter referred to as ...)');
      - the word "hereinafter";
      - a descriptor that ends at such a bracket or at "hereinafter". It starts with "a" or "an", is at most 250 characters, and holds no bracket, ";" or sentence end (", a Delaware corporation", "a company registered in England").

  Either way, two kinds of name are refused:
  - **A recital's name.** A recital defines the companies, places and bodies a contract refers to, not its parties. No name in a passage whose first word is "whereas", in any case, is backed this way.
  - **A name tied to another by "of" (the relation guard).** A name that directly follows the word "of", or "of" and one article ("the", "a" or "an"), in any letter case, is not backed this way, whatever word stands before "of". Such a name is a body defined by its tie to a party or a person: 'a wholly owned subsidiary of Gamma Holdings plc ("Gamma")', 'a shareholder of the Acme Ltd ("Acme")', 'Mr. X, in his individual capacity and as a member of the Y Group (the "Y Designee")'. The definition's name scan stops at the lower-case words before the name, so without the guard it would take the group or company after "member of the" as the defined name. A name that holds "of" starts before it and is not refused: 'Bank of America, N.A. (the "Bank")', 'the Government of Canada (the "Government")'. The words are compared as the text writes them, with any punctuation attached, so a name after "of:", "of," or "of (a)" is not refused. The cost: a party defined right after "of" is not backed this way: 'in favour of Delta Bank plc (the "Lender")', 'X will, upon request of Gamma Services, LLC ("Gamma"), pay', 'common shares (the "Securities") of Gamma Inc. (the "Corporation")', 'Omega Series Trust, on behalf of the Acme Growth Fund (the "Fund")'. A tie in other words ('whose parent company is Gamma plc ("Gamma")') is not refused.
- `party.signature`: in `signature`. The signatory test runs first.
  - **A signature cue.** It follows "For and on behalf of" or "By:", or stands on its own line above "By:" or "Name:".
  - **Two blocks side by side.** It stands on a line above two signature blocks side by side: the next line holds two cues, or the cues are staggered. The line must be exactly two of the reply's party names, or one of them twice. The names are compared as the reply writes them, cleaned and whitespace-collapsed.

**The representative guard.** A person who acts for a party is no party. No party rule backs an occurrence in either of these cases:
- **A cue before it.** The text before it in its passage is whitespace-collapsed, case-folded and taken back to the last "between", "among", "amongst", "and" or ";", however far that is. That text holds "represented by", "in the person of", "acting through", "through its", "by its", "legal representative", or "authorised" or "authorized representative" ("Acme Ltd, represented by its director, John Smith").
- **A cue right after it.** It is directly followed by one of these:
  - ", acting on behalf of", also with "for and" or "for, &" before "on behalf of", or without "acting";
  - ", acting for";
  - ", " then an optional "its", "the", "a" or "an", up to two words, a title, and "of" or "for" ("Mr. R. Kumar, Managing Director of Kumar Textiles Ltd").

  The title is director, president, chairman, chairwoman, chairperson, secretary, treasurer, CEO, CFO, COO or "chief ... officer", in any case.

**What happens to the result:**
- A backed value goes into `issuers` or `parties` of the document's entry.
- An unbacked value goes into `proposed`, with its role and a plain reason, for example `no rule backs issuer: the name follows "under the authority of"`.
- **One role for each document.** No rule backs an issuer in a document that makes parties, and no rule backs a party in one that does not.
  - In a document that makes parties, `issuer.letterhead` backs nothing, since such a document has a formation sentence or a contract title, and the issuer gate closes `issuer.issued-by` and `issuer.signature`.
  - So one name holds both roles in one document only when `ragnaroq.toml` confirms the second.
  - A contract that makes parties, or that has a contract title or a formation sentence, has an issuer only through `[confirm]`, even one of its parties that issued it on its own letterhead.
- **A contract that names no parties** can have an issuer without `[confirm]`. Such a contract has neither a formation sentence nor a contract title, for example:
  - a letter whose only sentence that names both sides is a "Re:" subject line the title test refuses;
  - a signed guaranty "made by X in favor of Y" under the heading "GUARANTY".

  There `issuer.letterhead` backs a name with the organisation shape alone on a line of its opening, such as the sender's or a guarantor's letterhead, when the reply gives it as the issuer.
  - **Where the gate is closed.** If the document fails the issuer gate (a between place or a role definition), the letterhead rule refuses a name the reply also gives as a party, or a role definition's name, in any letter case and quote mark. So "NORTHWIND PHARMACEUTICALS, INC." on the letterhead is refused by the party "Northwind Pharmaceuticals, Inc.".
  - **Where the gate opens.** A refused sentence may sit only in an issued-by place, in a document with no between place, no role definition and no contract title. Then the issuer gate opens too, so `issuer.issued-by` and `issuer.signature` can back an issuer there (seen only in an invented layout).
- **Known limits.** These cases, and a signed notice or guidance document that holds or reprints an agreement, are known limits (`references/names/README.md`, "Known limits").
- A name is never moved from the role the model gave it to the other.

**People:** a person can be a party when the document makes them one, for example an employee in an employment contract or a taxpayer in an agreement. A person who signs for an organisation ("By: Jane Roe, Director") is not a party; the organisation is. Nor is a person who acts for a party in its party clause (the representative guard). Values come only from the user's own files and stay in their folder.

The cue lists start as above. The builder may extend them on the tuning half, never on the held-out half.

### 5. Grouping names across the folder

This runs at the end of every `index` run.
- **Confirmed names:** the groups that reach chunks, and their names, are made from confirmed values and `[names]` only. A proposal can never rename a group or merge two, because a wrong proposal would otherwise change values on chunks.
- **Proposals:** they are grouped the same way, but only for the review list.

Two names are grouped when:

1. **Same spelling apart from case and punctuation:** they are the same after Unicode NFKC, case-folding, removing `.,'’"` and hyphens, and collapsing whitespace.
2. **A legal suffix and its abbreviation:** Ltd and Limited, Inc and Incorporated, Co and Company, Corp and Corporation, Pvt and Private, LLC and L.L.C. A different suffix is never grouped (Ltd is never Inc).
3. **An acronym the folder spells out:** an acronym of 2 to 8 capitals is grouped with a full name only when a document of the folder gives them together, on accepted lines: `Full Name (ACR)`, `ACR (Full Name)` or `Full Name (the "ACR")`.
   - **The initials:** the acronym's letters, dots removed, must be the initials of the full name's words, counted with every word or without "of", "the", "for", "&", name particles and legal suffixes. "Bank of America (BOA)" pairs. "Exchange Commission (SEC)", the fragment of "Securities and Exchange Commission (SEC)", does not. A full name inside the brackets needs at least two words.
   - **Confirmed names only:** a pair joins two groups only when one already holds the acronym and the other the full name as confirmed values. It never adds a variant, makes a group, or joins two `[names]` groups.
   - **One meaning only:** an acronym that the folder spells out to two different full names joins neither.
   - Initials alone never group, because they would merge different organisations across documents.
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

**If set A fails the gate,** 0.4.1 is held. The cause is fixed on the tuning set only. Set A did fail, and the owner then widened this: the cause is fixed on the tuning set and on the fitting half of a development set of real documents from outside every reference set. Its checking half is scored once after the freeze (`references/names/README.md`, "Round 6"). The code is frozen again and scored once on set B, and the release ships only if set B passes. Set A's result and the change are recorded either way. If set B also fails, the owner decides. Set B, scored once at the rules frozen after round 6, passed: no wrong value, parties 23 of 40 covered, issuer 0 of 27 (`references/results/2026-12-03-names-heldout-b.md`).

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
