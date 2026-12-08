# The name: RAG 'n' AROQ

In Old Norse, *ragna rök* is "the fate of the gods", and *rök* means fate, or judgement. Passing judgement on every line is what this tool is for. So: **RAG 'n' AROQ**, like rock 'n' roll. RAG, and the four jobs that make it trustworthy. That is why the name ends in Q: it is Ragnarök, spelt the way the fourth job reads. It is installed with a Q too: `pip install ragnaroq`.

| | Job | Norse name | Why the name fits |
| --- | --- | --- | --- |
| **A** | **Assess**: every line gets a verdict, *accepted*, *flagged* or *blocked*, by rules. | **The Norns** | Three Norns weave every fate at the roots of Yggdrasil. Three verdicts. |
| **R** | **Read**: the text layer, Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV. | **Runes** | Odin hung nine nights on the world tree to learn to read the runes. |
| **O** | **OCR**: read what is only an image, with independent readers checking each other. | **Heimdall** | The watchman of the gods sees a hundred leagues, by night as well as by day. |
| **Q** | **Questions**: ask your folder and get answers that cite their lines. | **The Völva** | In the *Völuspá*, Odin questions a seeress, and her answer foretells Ragnarök itself. |

And around them:

| Name | Part | Why |
| --- | --- | --- |
| **Mímir** | `metadata.json`, the master file of what every document is and says | The keeper of the well of wisdom. Odin gave an eye for one drink. |
| **Huginn** | A local language model's second opinion (metadata, chunking plan) | Odin's raven of *thought*. |
| **Muninn** | The search index | Odin's raven of *memory*. |
| **Forseti** | The review screen, where a person settles what the readers disagree on | The god who settles every dispute. |
| **Bifröst** | The MCP server: the bridge from your folder to any model, local or on your server | The rainbow bridge between the worlds. |
| **Yggdrasil** | The `.ragnaroq/` folder that ties a processed folder together (0.3) | The world tree that connects the nine worlds. |

Norse names are for the big parts; the plumbing has plain names (`ragnaroq.ocr`, `ragnaroq.policy`). Wherever a Norse name appears, its plain meaning appears with it.

The project was called `pdfanchor` until version 0.0.4.
