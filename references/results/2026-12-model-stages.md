# Every model stage, run once with 0.6.1

Commit: 18aca432f558de3430b24c5965dde72a3b4cbd50 (ragnaroq 0.6.1)
Machine: 4 CPUs (Intel Xeon @ 2.10GHz, with native bfloat16), 15 GiB RAM, no GPU, Linux 6.18.44 x86_64, Python 3.13.18, Tesseract 5.3.4, torch 2.16.0, torchvision 0.29.2, transformers 5.27.1, EasyOCR 1.7.2, numpy 2.5.5
Date: 2026-12-23 (UTC)

The audit of 10 December 2026 ran only the embedding model. Here each optional stage was fetched with its own download flag, which checks every file against its pinned SHA-256, and then run offline on its tuning set. No held-out set was used. Two questions: does each stage still give its published scores, on another machine and with newer packages, and how long does it take on 4 CPUs without a GPU?

Every number of this run is also in [2026-12-model-stages.json](2026-12-model-stages.json).

## How long each takes

Each stage ran alone on the machine, in a process of its own. The time to load the model, which includes checking its files, is not in the time a piece. The OCR stages were timed on part of their tuning sets: IRS Publication 15 in all four profiles, and the clean scan of the code table, on which the third reader was not timed.

| Stage | Model | Ran on | Mean | Median | Slowest | Load (s) | Peak memory (MiB) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| First OCR engine, for comparison | Tesseract 5.3.4 | 8 scanned IRS pages | 6.6 s a page | 6.2 s | 9.5 s |  |  |
| First OCR engine, for comparison | Tesseract 5.3.4 | 2 scanned pages of the code table | 3.4 s a page | 3.4 s | 3.4 s |  |  |
| Second OCR engine | EasyOCR 1.7.2 | 8 scanned IRS pages | 30.0 s a page | 29.1 s | 38.3 s | 2.2 | 4,984 |
| Second OCR engine | EasyOCR 1.7.2 | 2 scanned pages of the code table | 24.4 s a page | 24.4 s | 24.8 s | 1.9 | 3,966 |
| Third reader | PaddleOCR-VL-1.6 | 135 disputed lines of the IRS pages | 4.3 s a line | 3.9 s | 10.3 s | 16.8 | 3,073 |
| Names | Qwen3-1.7B | 46 documents of the names tuning set | 6.2 s a document | 5.4 s | 21.9 s | 97.5 | 4,691 |
| Image describer | SmolVLM-500M-Instruct | 6 drawn pictures | 16.2 s a picture | 16.6 s | 19.2 s | 24.0 | 3,726 |
| Embedding | bge-small-en-v1.5 | 911 chunks of the names tuning set | 81 s per 1,000 chunks | | | 2.8 | 1,459 |
| Embedding a question | bge-small-en-v1.5 | 77 questions | 20 ms a question | 19 ms | 30 ms | | |

## The scores, beside the published ones

The OCR stages were scored on their whole tuning sets, in runs beside other work whose times do not count. A line is wrong when it is not exactly the answer key, and critical when it is wrong on a number, a date or a negation.

| Stage | Tuning set | Published | This run |
| --- | --- | --- | --- |
| EasyOCR as second engine | IRS scans, 4,468 lines | 71.9% accepted, 5.2% of them wrong, 0 critical, 1,255 lines to a person | the same: 3,213 accepted, 167 wrong, 0 critical, 1,255 to a person |
| EasyOCR as second engine | code table, 348 lines | 7.5% accepted, 0 wrong, 322 to a person | the same: 26 accepted, 0 wrong, 322 to a person |
| Third reader | IRS scans | only a trial on stored readings, before the reader was built: from 1,242 lines to about 650 for a person | 3,796 accepted (85.0%), 171 wrong (4.5%), 0 critical, 672 to a person. It settled 583 lines, 4 of them wrong, none in a critical field |
| Third reader | code table | the same trial: from 322 to 178 | 186 accepted (53.4%), 0 wrong, 162 to a person. It settled 160 lines, none wrong |
| Names | names tuning set, 48 documents | issuer 7 right, 0 wrong of 23; parties 30 right, 0 wrong of 45; 5 answers dropped | the same, with the same 31 names missed |
| Embedding | tuning half of the paraphrase set, 77 questions: top 1, 3 and 10, and the MRR | vector 37, 51, 63, 0.598; hybrid 32, 44, 60, 0.524 | the same |
| Embedding | generated documents, 61 questions | vector 48, 55, 60, 0.862; hybrid 48, 58, 60, 0.877, fused at k = 60 | vector the same; hybrid 48, 58, 60, 0.878, fused at k = 20 as since 0.6.0 |
| Image describer | none exists | none | not scored |

The published scores are those of [Every set under one answer key](../README.md#every-set-under-one-answer-key-022) for EasyOCR, [the names tuning run of 4 December 2026](2026-12-04-names-tuning.md) and [the retrieval tuning](2026-12-08-retrieval-tuning.md).

- **Newer packages change nothing here.** torch 2.16.0 and transformers 5.27.1 give the scores that were published with 2.15.0 and 5.24.1.
- **The third reader now has a score on these two sets.** Until now there was only the trial that came before it. Of the 322 lines of the code table that went to a person, 184 were ones it may settle. It settled 160, all rightly, and left open the 24 blurred ones in which a comma and a full stop cannot be told apart. The trial had left the same 24, and had tried 168 lines.
- **This machine is slower than the one of the published times.** The names model took a median of 5.4 s a document and at most 21.9 s, where 4.05 and 14.12 were published, still under its limit of 31 s. 1,000 chunks took 81 s to embed instead of 56, and the third reader 4.3 s a line instead of 2.5 to 3.5.
- **The image describer** was asked about 12 pictures drawn for this, all in one HTML file: charts, a table, a flow chart, a floor plan, a receipt and others. It wrote a sentence for the first 6, of which 5 were kept, and then the file's time limit of 120 seconds was reached. It takes 16 s a picture here, where `docs/output.md` said about 7. The other 6 have no sentence, and nothing in the output says why. Both are now in the documents.
