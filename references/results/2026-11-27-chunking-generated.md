<!--
Made with: ragnaroq evaluate references/chunking/generated --chunking references/chunking/generated.questions.jsonl --out DIR
Code: commit 121ee9f (the parent of the commit that adds this file) plus the changes that commit makes: the definition
chunk cut to whole sentences (src/ragnaroq/chunking/additions.py) and the four fixed tuning questions (lines 11, 42, 43 and 44 of generated.questions.jsonl).
Thresholds in src/ragnaroq/semantic/rules.py: unchanged. The report below is chunking.md as written; nothing else is edited.
-->

# Chunking evaluation

61 questions.

| Chunker | Top 1 | Top 3 | Top 10 | MRR | Mean chars | Chunks |
| --- | --- | --- | --- | --- | --- | --- |
| 0.3 | 40 (66%) | 51 (84%) | 58 (95%) | 0.764 | 429 | 117 |
| 0.4 | 44 (72%) | 57 (93%) | 60 (98%) | 0.830 | 614 | 86 |

## Questions

- When do applications for stall permits open? [notice.pdf]: rank 0.3 1, 0.4 1
- How much liability insurance must a stall holder have? [notice.pdf]: rank 0.3 1, 0.4 1
- What does a half-day pitch cost? [notice.pdf]: rank 0.3 1, 0.4 1
- Do charities pay less for a pitch? [notice.pdf]: rank 0.3 1, 0.4 1
- What happens after a second finding of an unclean stall? [notice.pdf]: rank 0.3 1, 0.4 1
- What must stall holders do with used cooking oil? [notice.pdf]: rank 0.3 1, 0.4 1
- Where do I put the waste from my stall? [notice.pdf]: rank 0.3 2, 0.4 1
- Can I appeal if a permit is refused? [notice.pdf]: rank 0.3 2, 0.4 1
- When does a trading period start and end? [notice.pdf]: rank 0.3 2, 0.4 2
- How quickly will I get an answer to my application? [notice.pdf]: rank 0.3 4, 0.4 9
- Who may join the library? [faq.docx]: rank 0.3 1, 0.4 1
- How many items can a child borrow? [faq.docx]: rank 0.3 1, 0.4 1
- How do I renew a loan? [faq.docx]: rank 0.3 2, 0.4 1
- Why can't I renew a reserved item? [faq.docx]: rank 0.3 1, 0.4 1
- Can I get my loan extended while I am on holiday? [faq.docx]: rank 0.3 5, 0.4 1
- Are overdue charges applied to children's books? [faq.docx]: rank 0.3 1, 0.4 1
- What happens when my fines go over ten pounds? [faq.docx]: rank 0.3 5, 0.4 1
- Do you send library charges to debt collectors? [faq.docx]: rank 0.3 2, 0.4 2
- How many people does the community room hold? [faq.docx]: rank 0.3 1, 0.4 2
- What is the cancellation charge for the community room? [faq.docx]: rank 0.3 1, 0.4 1
- How much does printing cost? [faq.docx]: rank 0.3 1, 0.4 1
- When is Rhyme Time for babies? [faq.docx]: rank 0.3 1, 0.4 1
- How much memory does Pennant need? [manual.md]: rank 0.3 4, 0.4 2
- What happens to a backup missed because the computer was off? [manual.md]: rank 0.3 2, 0.4 2
- How long are older versions of my files kept? [manual.md]: rank 0.3 3, 0.4 2
- What should I do if the backup disk is not recognised? [manual.md]: rank 0.3 2, 0.4 2
- What is the default time for nightly backups? [manual.html]: rank 0.3 1, 0.4 1
- How do I pause a running backup? [manual.html]: rank 0.3 1, 0.4 1
- Why do backups usually fail? [manual.html]: rank 0.3 43, 0.4 48
- How does Pennant treat very large video files? [manual.html]: rank 0.3 1, 0.4 1
- What does the word Premises cover in the contract? [contract.docx]: rank 0.3 3, 0.4 3
- How long is the contract term? [contract.docx]: rank 0.3 7, 0.4 2
- When must the cleaner finish each evening? [contract.docx]: rank 0.3 1, 0.4 1
- How quickly must an invoice be paid? [contract.docx]: rank 0.3 5, 0.4 4
- What interest is charged on late payment? [contract.docx]: rank 0.3 1, 0.4 1
- What notice is needed to end the contract? [contract.docx]: rank 0.3 1, 0.4 2
- What should a trainee do before answering a caller? [deck.pptx]: rank 0.3 2, 0.4 2
- How should an angry caller be handled? [deck.pptx]: rank 0.3 1, 0.4 1
- How long does the training session last? [deck.pptx]: rank 0.3 1, 0.4 1
- When is the next training session? [deck.pptx]: rank 0.3 1, 0.4 1
- What should a caller be told at the end of a call? [deck.pptx]: rank 0.3 1, 0.4 1
- Which item code is the Cedar post Grade C of 2.4 metres kept at the East depot at 64? [rates.xlsx]: rank 0.3 1, 0.4 1
- Which item code is the rough maple block of 4.2 metres kept at the West depot at 95.75? [rates.xlsx]: rank 0.3 9, 0.4 9
- Which item code is the rough maple block of 4.8 metres kept at the West depot at 95.75? [rates.xlsx]: rank 0.3 1, 0.4 1
- Which machine powers the site office? [records.json]: rank 0.3 1, 0.4 1
- What work was done to the excavator at its last service? [records.json]: rank 0.3 32, 0.4 1
- Which machine was serviced with its drum paddles welded? [records.json]: rank 0.3 2, 0.4 1
- Why can wheelchair users not board at Old Mill? [table.json]: rank 0.3 1, 0.4 2
- Which bus stop has a night service to the emergency department? [table.json]: rank 0.3 1, 0.4 1
- Does the bus to the school run at weekends? [table.json]: rank 0.3 1, 0.4 1
- How does a tree cool a street? [essay.md]: rank 0.3 1, 0.4 1
- Why do young street trees die? [essay.md]: rank 0.3 1, 0.4 1
- What happened in the district where neighbours water the trees? [essay.md]: rank 0.3 1, 0.4 1
- How much water does a young tree need? [essay.md]: rank 0.3 1, 0.4 1
- Why mix tree species in one street? [essay.md]: rank 0.3 1, 0.4 1
- What should an agent write down before ending a call? [deck.pptx]: rank 0.3 1, 0.4 1
- When should a call be passed to a senior colleague? [deck.pptx]: rank 0.3 1, 0.4 1
- Which machine lifts roof trusses? [records.json]: rank 0.3 1, 0.4 1
- What was done to the pump at its last service? [records.json]: rank 0.3 33, 0.4 3
- Why is Elm Avenue not accessible? [table.json]: rank 0.3 1, 0.4 1
- When do extra buses run at the football ground? [table.json]: rank 0.3 1, 0.4 1
