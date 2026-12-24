"""Does the check notice what it should? Two frames in the wrong order, a frame that cuts a line off, a frame
that is missing: each must be refused. teeth.py CACHE"""
import sys
from io import BytesIO
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import label_pages as lp  # noqa: E402

cache = Path(sys.argv[1])
refused = kept = 0
for document in lp.DOCUMENTS:
    data = (HERE / document.file).read_bytes()
    passages = document.text(*(lp.fetch(url, cache) for url in document.texts))
    with lp.pdfplumber.open(BytesIO(data)) as pdf:
        for page, (_, frames) in zip(pdf.pages, document.pages.values(), strict=True):
            body = [n for n, f in enumerate(frames) if f.role == "body" and not f.apart]
            wrong = []
            for a, b in zip(body, body[1:], strict=False):
                swapped = list(frames)
                swapped[a], swapped[b] = swapped[b], swapped[a]
                wrong.append(("swapped", a, b, swapped))
            for n in body[1:-1]:
                wrong.append(("missing", n, n, [f for m, f in enumerate(frames) if m != n]))
            for n in body:
                f = frames[n]
                wrong.append(("narrow", n, n, [*frames[:n], f._replace(x1=f.x0 + (f.x1 - f.x0) * 0.5), *frames[n + 1:]]))
            for kind, a, b, tried in wrong:
                try:
                    lp.check(tried, [lp.printed(page, f) for f in tried], passages)
                    kept += 1
                    print("NOT NOTICED", document.file, page.page_number, kind, a, b)
                except ValueError:
                    refused += 1
print("refused", refused, "not noticed", kept)
