<!--
Made with: ragnaroq evaluate references/chunking/public --chunking references/chunking/public.questions.jsonl --out DIR
Code: commit c942a47, the rules frozen after tuning on the generated half. Run once, as the release gate requires.
The command exits 1 because questions 23 and 24 (0-based) have an answer held whole by no 0.4 chunk; see references/chunking/README.md.
The report below is chunking.md as written; nothing else is edited.
-->

# Chunking evaluation

64 questions.

| Chunker | Top 1 | Top 3 | Top 10 | MRR | Mean chars | Chunks |
| --- | --- | --- | --- | --- | --- | --- |
| 0.3 | 38 (59%) | 51 (80%) | 58 (91%) | 0.701 | 609 | 484 |
| 0.4 | 43 (67%) | 53 (83%) | 60 (94%) | 0.760 | 580 | 541 |

## Questions

- What counts as gross income for deciding whether I must file? [p501.html]: rank 0.3 17, 0.4 16
- Does a Puerto Rico resident include Puerto Rico income in U.S. gross income? [p501.html]: rank 0.3 1, 0.4 1
- What if my marriage is annulled by a court decree? [p501.html]: rank 0.3 1, 0.4 1
- Can I file jointly for 2025 if my spouse died in 2026 before filing? [p501.html]: rank 0.3 1, 0.4 1
- How do I request innocent spouse relief from a joint return? [p501.html]: rank 0.3 1, 0.4 1
- When might married filing separately be a good choice? [p501.html]: rank 0.3 3, 0.4 4
- Can I claim the earned income credit if I file separately? [p501.html]: rank 0.3 7, 0.4 9
- How do I select head of household filing status on the form? [p501.html]: rank 0.3 1, 0.4 1
- When am I considered married if I choose to treat my nonresident alien spouse as a resident? [p501.html]: rank 0.3 1, 0.4 1
- Who can I claim as a dependent in terms of citizenship? [p501.html]: rank 0.3 8, 0.4 8
- Who is the qualifying child of divorced or separated parents? [p501.html]: rank 0.3 2, 0.4 2
- What must a noncustodial parent attach if the divorce decree took effect after 2008? [p501.html]: rank 0.3 1, 0.4 1
- Who treats the child as qualifying if no parent claims the child? [p501.html]: rank 0.3 1, 0.4 1
- Can I claim a dependent who died during the year? [p501.html]: rank 0.3 1, 0.4 1
- How are household expenses divided when figuring support? [p501.html]: rank 0.3 1, 0.4 1
- Do Medicare benefits count as support? [p501.html]: rank 0.3 1, 0.4 1
- Are alimony payments treated as support of a dependent? [p501.html]: rank 0.3 1, 0.4 1
- What must a dependent alien without an SSN do? [p501.html]: rank 0.3 1, 0.4 1
- What is the standard deduction limit for someone claimed as a dependent? [p501.html]: rank 0.3 1, 0.4 1
- How do I decide between the standard deduction and itemizing? [p501.html]: rank 0.3 3, 0.4 3
- What can I do with an IRS online account? [p501.html]: rank 0.3 4, 0.4 5
- How long can an amended return take to show up in the IRS system? [p501.html]: rank 0.3 1, 0.4 1
- Where can I get help with general tax topics from the Taxpayer Advocate? [p501.html]: rank 0.3 3, 0.4 3
- What is the 2025 standard deduction for married couples filing jointly? [rp-24-40.pdf]: rank 0.3 none, 0.4 none (answer in no 0.4 chunk)
- What is the 2025 standard deduction for heads of household? [rp-24-40.pdf]: rank 0.3 none, 0.4 none (answer in no 0.4 chunk)
- How much extra standard deduction do the aged or blind get for 2025? [rp-24-40.pdf]: rank 0.3 2, 0.4 2
- What amount reduces net unearned income under the kiddie tax in 2025? [rp-24-40.pdf]: rank 0.3 1, 0.4 1
- How much is the adoption credit for a child with special needs in 2025? [rp-24-40.pdf]: rank 0.3 1, 0.4 1
- How much of the child tax credit may be refundable in 2025? [rp-24-40.pdf]: rank 0.3 1, 0.4 1
- What investment income level disqualifies you from the earned income credit in 2025? [rp-24-40.pdf]: rank 0.3 1, 0.4 1
- How much can an eligible educator deduct for classroom expenses in 2025? [rp-24-40.pdf]: rank 0.3 1, 0.4 1
- What is the 2025 limit for health flexible spending arrangements? [rp-24-40.pdf]: rank 0.3 1, 0.4 1
- What is the monthly limit for the qualified parking exclusion in 2025? [rp-24-40.pdf]: rank 0.3 none, 0.4 1
- How large is the annual gift tax exclusion for 2025? [rp-24-40.pdf]: rank 0.3 3, 0.4 217
- What is the estate tax basic exclusion amount for 2025? [rp-24-40.pdf]: rank 0.3 none, 0.4 1
- What is the foreign earned income exclusion for 2025? [rp-24-40.pdf]: rank 0.3 1, 0.4 1
- At what tax debt amount can a passport be denied or revoked? [rp-24-40.pdf]: rank 0.3 1, 0.4 1
- What is the attorney fee award limit per hour for 2025? [rp-24-40.pdf]: rank 0.3 1, 0.4 1
- How much can a small employer HRA reimburse for 2025? [rp-24-40.pdf]: rank 0.3 2, 0.4 2
- What is the section 179 expensing limit and the SUV cap for 2025? [rp-24-40.pdf]: rank 0.3 2, 0.4 2
- What is the minimum penalty for filing a return late? [rp-24-40.pdf]: rank 0.3 10, 0.4 10
- Who wrote this revenue procedure? [rp-24-40.pdf]: rank 0.3 1, 0.4 1
- What is this revenue procedure for? [rp-24-40.pdf]: rank 0.3 2, 0.4 2
- What is the penalty base amount for failing to file a partnership return? [rp-24-40.pdf]: rank 0.3 1, 0.4 1
- What is the tax on each domestic air travel segment in 2025? [rp-24-40.pdf]: rank 0.3 1, 0.4 1
- How much value of books and tools is exempt from levy? [rp-24-40.pdf]: rank 0.3 none, 0.4 1
- How long does a change of address take to process? [faq-address-changes.html]: rank 0.3 1, 0.4 1
- Can someone else change my address with the IRS? [faq-address-changes.html]: rank 0.3 1, 0.4 2
- Which form do I use to change my address? [faq-address-changes.html]: rank 0.3 1, 0.4 1
- What if my spouse and I filed jointly but now live apart? [faq-address-changes.html]: rank 0.3 7, 0.4 6
- Where do I mail a written statement of my new address? [faq-address-changes.html]: rank 0.3 1, 0.4 1
- Is telling the post office enough to change my address with the IRS? [faq-address-changes.html]: rank 0.3 2, 0.4 2
- What happens if my refund check was cashed by someone else? [faq-refund-inquiries.html]: rank 0.3 1, 0.4 1
- Into how many accounts can I split my refund? [faq-refund-inquiries.html]: rank 0.3 1, 0.4 1
- Which form do I use to split my refund? [faq-refund-inquiries.html]: rank 0.3 4, 0.4 3
- Can I split my refund if I file an injured spouse claim? [faq-refund-inquiries.html]: rank 0.3 1, 0.4 1
- By when must a refund reach my IRA to count for the prior year? [faq-refund-inquiries.html]: rank 0.3 2, 0.4 1
- How long do banks have to answer a refund trace? [faq-refund-inquiries.html]: rank 0.3 1, 0.4 1
- Can I change my bank account after I filed my return? [faq-refund-inquiries.html]: rank 0.3 10, 0.4 9
- Who can help me collect overdue child support? [faq-refund-inquiries.html]: rank 0.3 2, 0.4 1
- Can the IRS tell me where someone else's refund was deposited? [faq-refund-inquiries.html]: rank 0.3 1, 0.4 1
- Into whose accounts can my refund be deposited? [faq-refund-inquiries.html]: rank 0.3 3, 0.4 1
- How long can the Fiscal Service review of a cashed check take? [faq-refund-inquiries.html]: rank 0.3 1, 0.4 1
- Can I file an amended return electronically if the original was on paper? [faq-amended-returns.html]: rank 0.3 1, 0.4 1
