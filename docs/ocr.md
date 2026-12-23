# Scanned pages and OCR

Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV files carry their own text, and so does a PDF page with a text layer. A scanned page is only a picture of text, so it has to be read by OCR (optical character recognition). ragnaroq uses OCR in two ways:

- to **read** a scanned page, and a picture inside a Word, PowerPoint, Excel, HTML or Markdown file that has no caption or alt text;
- to **check** a PDF page that has a text layer: an independent OCR reading of the rendered page must agree with the text layer before a line is accepted ([How it decides](how-it-works.md#how-it-decides)).

OCR is optional, but without it no PDF line can be accepted by rule.

## Without an OCR engine

`ragnaroq engines` lists the OCR engines that can run on this machine, one line each with its version, and prints nothing when there is none. With no engine:

- every text-layer PDF line is **flagged** `crosscheck.not-run` ("No independent reading was available to confirm it."), but not a value typed into a form. So each PDF is listed as `review` and `ragnaroq index` exits `2`. The text is still written, chunked and searchable: a search returns flagged chunks unless you filter them out;
- a scanned PDF page is **blocked** (`ocr.unavailable`: "A scanned page and no OCR engine."), so its text is in no chunk;
- a picture in another file that has no caption or alt text gets no description (`image.no-description`).

`--trust-native` (on `convert` and `index`) accepts the clean text-layer lines that no OCR has read (`Policy.accept_native_without_crosscheck`). Four kinds of line are still flagged: one that a validator objects to; one on a page whose text layer sits over a page-sized image, which may be an old OCR layer (`native.image-backed`); one on a page whose text does not read like words, because its character map is likely wrong (`native.text-implausible`); and one in a PDF table. Use it only for PDFs you trust to have a correct text layer: [a wrong one](limits.md#pages-of-a-pdf) that changes only a few letters, or stands on a page with few words, goes unnoticed.

With an engine installed, the option changes little and saves no time. The engine still checks every page, and a line that it reads differently is still flagged. Only on a page that no engine read (`ocr.reader-failed`, `ocr.no-room` or `render.too-large`) are the clean lines accepted unchecked. To leave the check out, add `--ocr none`; scanned pages are then not read either.

## Tesseract

For scanned pages, install the Tesseract program and the language data you need (`eng`, `hin`, …). ragnaroq runs the `tesseract` command it finds on your `PATH`.

```bash
sudo apt-get install tesseract-ocr                  # Debian and Ubuntu: the program, with English
sudo apt-get install tesseract-ocr-hin              # another language: tesseract-ocr-<code>
brew install tesseract                              # macOS, with Homebrew
brew install tesseract-lang                         # macOS: every other language
ragnaroq engines                                    # should now print: tesseract <version>
```

Then read a file as usual. `--lang` names the OCR languages, joined by `+` (`eng` by default), and `--exclude-script` leaves the lines written wholly in a script out of `document.md`, the chunks and the metadata (`document.json` keeps them, marked `excluded`):

```bash
ragnaroq convert notification.pdf --out out/
```

```bash
ragnaroq convert gazette.pdf --out out/ --lang eng+hin --exclude-script Deva
```

Pages are drawn for OCR at `--dpi` (200 by default). A scanned page whose image holds under 150 dots per inch is read at 300 instead, and a page too large for the resolution at the highest that fits ([how-it-works.md](how-it-works.md#how-it-decides)). `ragnaroq index` takes the same options.

There are several sets of language data for Tesseract (`tessdata_fast`, which the packages of Debian and Ubuntu hold, `tessdata_best` and `tessdata`), and what it reads depends on which one is installed. RAGnaroq uses the one that Tesseract itself finds, `TESSDATA_PREFIX` included (a folder with only the `.traineddata` files is enough), and [records its hash](output.md#the-files-of-a-document). With another one, `ragnaroq index` reads every file again that OCR has a part in: PDF, Word, Excel, PowerPoint, HTML and Markdown files.

Tesseract may take 120 seconds for one page or image (`--ocr-timeout`). A scanned page it does not read in time fails, flagged `ocr.timeout`. One for which the system had no process, open file or memory left is flagged `ocr.no-room`, and one it fails on for another reason `ocr.reader-failed`, with the reason. On a page with a text layer only the cross-check is missing: the page is flagged `ocr.no-room`, or `ocr.reader-failed` for any other reason, and its lines have no second reading. An image in a file of another kind gets the same flags, and `ocr.no-room` also when no memory was left to open it. `ragnaroq index` [tries such a file once more](commands.md#what-was-left-unread).

## A second reader: EasyOCR

A second reader for scanned pages, so lines that both readers agree on need no person:

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install "ragnaroq[easyocr]"
ragnaroq convert scan.pdf --out out/ --easyocr-models ~/easyocr-models --easyocr-download
```

The models are fetched once into `--easyocr-models`; leave out `--easyocr-download` afterwards to stay offline. If they are missing, EasyOCR is left out at the start and Tesseract reads alone. EasyOCR confirms scanned pages only: a page with a text layer is cross-checked by the first engine (`Config.native_crosscheck_engines`). It reads one page at a time, whatever `--jobs` says, with no other OCR beside it, and took 24 to 30 seconds a page on 4 CPUs, where Tesseract took 3 to 7 ([measured](../references/results/2026-12-model-stages.md)). A confirming reader that fails on a page flags the page (`ocr.reader-failed`) and the first reader's lines stand.

## A third reader

A third reader for the scanned lines the two readers still dispute, PaddleOCR-VL-1.6 through Hugging Face transformers (an optional extra; about 1.9 GB of model files, checked against pinned SHA-256 sums):

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install "ragnaroq[vlm]"
ragnaroq convert scan.pdf --out out/ --third-reader --vlm-download
```

The files are fetched once, into `--vlm-models` or the Hugging Face cache when it is not given; leave out `--vlm-download` afterwards to stay offline.

What the third reader does not read stays as the first two left it, and the page says why (`third-reader.unread`). Where the system had no process, open file or memory left for it, the page is flagged `ocr.no-room` instead, and `ragnaroq index` [tries the file once more](commands.md#what-was-left-unread).

[How it decides](how-it-works.md#how-it-decides) gives the rule the third reader follows, its measured results and its limits. [evaluating.md](evaluating.md) says how OCR accuracy is measured, and [measuring.md](measuring.md) gives the numbers.
