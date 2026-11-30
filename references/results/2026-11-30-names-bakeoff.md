# Names bake-off

Made with: python references/names/bakeoff.py --models DIR --pins qwen3-1.7b,qwen3-0.6b
Commit: 6da74c69b857ae4b4a54b72a0bbe5a5ba9cbc06d
Machine: 4 CPUs, 15.7 GiB RAM, Linux 6.18.44-fc-v880 x86_64, Python 3.13.18
Date: 2026-11-30 (UTC)
Set: references/names/tuning, 48 files, labelled in references/names/tuning.labels.jsonl.

Each candidate ran in a process of its own, offline, with a limit of 600 seconds per document. The results were scored with --trust-native: lines a text layer gives are accepted without an OCR cross-check, as `ragnaroq evaluate --names` scores them (plan deviation 11). Peak resident memory is the child process's `ru_maxrss`. The times and the memory change from run to run; every other figure is the same for the same commit, model files and machine.

## Summary

| Candidate | Wrong values (issuer, parties) | Coverage (issuer, parties) | Reads failed, timed out | Median seconds | Peak resident memory | Within 6 GiB |
| --- | --- | --- | --- | --- | --- | --- |
| qwen3-1.7b | 2, 2 | 30.4%, 66.7% | 0, 0 | 4.24 | 4.78 GiB | yes |
| qwen3-0.6b | 9, 1 | 21.7%, 53.3% | 0, 0 | 4.11 | 5.19 GiB | yes |

## qwen3-1.7b

Model: namer Qwen/Qwen3-1.7B@70d244cc86cc bfloat16 torch=2.15.0+cu132 transformers=5.24.1 recipe=names-1

| | Issuer | Parties |
| --- | --- | --- |
| Right values | 7 | 30 |
| Wrong values | 2 | 2 |
| Labelled entities | 23 | 45 |
| Covered entities | 7 | 30 |
| Coverage | 30.4% | 66.7% |
| Proposals right | 1 | 4 |
| Proposals wrong | 24 | 8 |

| Run | |
| --- | --- |
| Names the model gave that the text does not hold (dropped) | 5 |
| Documents the model was asked about | 46 |
| Reads that timed out | 0 |
| Reads that failed (no names taken) | 0 |
| Documents timed (answered or timed out) | 46 |
| Seconds per document, median | 4.24 |
| Seconds per document, 95th percentile | 8.65 |
| Seconds per document, maximum | 15.11 |
| Peak resident memory | 4.78 GiB |
| Wall time (copy, read, load the model, name, score) | 257 s (4.3 min) |

### Wrong values

- real/cuad-development-11.pdf (issuer): 'SOFTWARE DEVELOPMENT AGREEMENT': the name is under no label id
- real/cuad-development-11.pdf (parties): 'OBA Seattle Software Developers': the name is under no label id
- real/cuad-distributor-11.pdf (parties): 'PRODUTOS DESCANSOURCE LATIN AMERICA, INC.': the name is under no label id
- real/irs-rp-26-09.pdf (issuer): '2025 National Pool Revenue Procedure': the name is under no label id

### Missed

- generated/circular-schools.html (issuer): calder-vale-education-trust: Calder Vale Education Trust, CVET
- generated/employment-pryce.docx (parties): rowan-hill-dental-ltd: Rowan Hill Dental Ltd
- real/cuad-agency-agreements-11.pdf (parties): tribute-pharmaceuticals-inc: Tribute Pharmaceuticals Inc.
- real/cuad-development-11.pdf (parties): pelican-delivers-inc: Pelican Delivers Inc., PELICAN DELIVERS, INC.
- real/cuad-distributor-11.pdf (parties): scansource-brazil-distribuidora-de-technologias-ltda: ScanSource Brazil Distribuidora de Technologias, Ltda., ScanSource Brazil, SCANSOURCE BRASIL DISTRIBUIDORA DE TECHNOLOGIAS
- real/cuad-distributor-11.pdf (parties): scansource-de-mexico-s-de-r-l-de-c-v: SCANSOURCE DE MEXICO S. DE R.L. DE C.V., ScanSource Mexico
- real/cuad-distributor-11.pdf (parties): scansource-inc: ScanSource, Inc., ScanSource, SCANSOURCE, INC.
- real/cuad-distributor-11.pdf (parties): scansource-latin-america-inc: ScanSource Latin America, Inc., ScanSource Latin America, SCANSOURCE LATIN AMERICA, INC.
- real/cuad-distributor-11.pdf (parties): zebra-technologies-do-brasil-comercio-de-produtos-de-informatica-ltda: Zebra Technologies do Brasil - Comércio de Produtos de Informåtica Ltda., Zebra Brazil, ZEBRA TECHNOLOGIES DO BRASIL- COMÉRCIO DE
- real/cuad-hosting-11.pdf (parties): blackwell-science-ltd: Blackwell Science Ltd, Blackwell Science Limited
- real/cuad-hosting-11.pdf (parties): healthgate-data-corp: Healthgate Data Corp, HealthGate
- real/cuad-hosting-11.pdf (parties): ncc-escrow-international-limited: NCC Escrow International Limited, NCC ESCROW INTERNATIONAL LIMITED, NCC ESCROW INTERNATIONAL, NCC Escrow International, NCC
- real/cuad-maintenance-11.pdf (parties): bank-of-america-na: Bank of America, N.A., Bank of America
- real/cuad-outsourcing-11.pdf (parties): silicon-smelters-pty-ltd: SILICON SMELTERS « Pty » Ltd, SILICON SMELTERS, Silicon Smelters
- real/cuad-reseller-11.pdf (parties): inde-living-holdings-inc: Inde Living Holdings, Inc., Inde Living Holdings, Inc, IndeLiving Holdings, Inc.
- real/cuad-supply-11.pdf (parties): shenzhen-lohas-supply-chain-management-co-ltd: Shenzhen LOHAS Supply Chain Management Co., Ltd.
- real/fr-2026-22890.html (issuer): commodity-futures-trading-commission: Commodity Futures Trading Commission, CFTC, COMMODITY FUTURES TRADING COMMISSION
- real/fr-2026-22900.html (issuer): tennessee-valley-authority: TENNESSEE VALLEY AUTHORITY, TVA
- real/fr-2026-22972.html (issuer): committee-for-purchase-from-people-who-are-blind-or-severely-disabled: COMMITTEE FOR PURCHASE FROM PEOPLE WHO ARE BLIND OR SEVERELY DISABLED, Committee for Purchase From People Who Are Blind or Severely Disabled
- real/fr-2026-23088.html (issuer): securities-and-exchange-commission: Securities and Exchange Commission, SECURITIES AND EXCHANGE COMMISSION
- real/fr-2026-23203.html (issuer): commodity-futures-trading-commission: Commodity Futures Trading Commission, COMMODITY FUTURES TRADING COMMISSION, CFTC
- real/fr-2026-23325.html (issuer): securities-and-exchange-commission: SECURITIES AND EXCHANGE COMMISSION, Securities and Exchange Commission, SEC
- real/fr-2026-24115.html (issuer): institute-of-museum-and-library-services: Institute of Museum and Library Services, IMLS
- real/fr-2026-24163.html (issuer): institute-of-museum-and-library-services: Institute of Museum and Library Services, IMLS
- real/irs-a-25-02.pdf (issuer): department-of-the-treasury: Department of the Treasury, Treasury Department
- real/irs-a-25-02.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- real/irs-n-26-01.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- real/irs-rp-25-08.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- real/irs-rp-25-09.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- real/irs-rp-26-09.pdf (issuer): internal-revenue-service: Internal Revenue Service
- real/irs-rp-26-10.pdf (issuer): internal-revenue-service: IRS

## qwen3-0.6b

Model: namer Qwen/Qwen3-0.6B@c1899de289a0 float32 torch=2.15.0+cu132 transformers=5.24.1 recipe=names-1

| | Issuer | Parties |
| --- | --- | --- |
| Right values | 5 | 24 |
| Wrong values | 9 | 1 |
| Labelled entities | 23 | 45 |
| Covered entities | 5 | 24 |
| Coverage | 21.7% | 53.3% |
| Proposals right | 0 | 4 |
| Proposals wrong | 6 | 0 |

| Run | |
| --- | --- |
| Names the model gave that the text does not hold (dropped) | 20 |
| Documents the model was asked about | 46 |
| Reads that timed out | 0 |
| Reads that failed (no names taken) | 0 |
| Documents timed (answered or timed out) | 46 |
| Seconds per document, median | 4.11 |
| Seconds per document, 95th percentile | 6.68 |
| Seconds per document, maximum | 8.14 |
| Peak resident memory | 5.19 GiB |
| Wall time (copy, read, load the model, name, score) | 237 s (3.9 min) |

### Wrong values

- generated/consultancy-rao.pdf (issuer): 'Consultancy Agreement': the name is under no label id
- generated/licence-oyelaran.html (issuer): 'Game Licence': the name is under no label id
- generated/memo-river.docx (issuer): 'Memorandum': the name is under no label id
- generated/mou-port.md (issuer): 'Memorandum of Understanding': the name is under no label id
- generated/services-agreement.docx (issuer): 'CLEANING SERVICES AGREEMENT': the name is under no label id
- generated/supply-agreement.pdf (issuer): 'SUPPLY AGREEMENT': the name is under no label id
- generated/template-letter.docx (issuer): 'Template for a Letter of Complaint': the name is under no label id
- real/cuad-development-11.pdf (issuer): 'SOFTWARE DEVELOPMENT AGREEMENT': the name is under no label id
- real/cuad-development-11.pdf (parties): 'OBA Seattle Software Developers': the name is under no label id
- real/cuad-reseller-11.pdf (issuer): 'WALABOT-HOME RESELLER AGREEMENT': the name is under no label id

### Missed

- generated/circular-clinics.md (issuer): nvra: NVRA
- generated/circular-schools.html (issuer): calder-vale-education-trust: Calder Vale Education Trust, CVET
- generated/employment-pryce.docx (parties): rowan-hill-dental-ltd: Rowan Hill Dental Ltd
- generated/maintenance-agreement.html (parties): gns: GNS
- generated/memo-river.docx (issuer): marlow-rivers-authority: Marlow Rivers Authority
- real/cuad-co-branding-11.pdf (parties): paperexchange-com-llc: PaperExchange.com, LLC, PaperExchange, PAPEREXCHANGE.COM, LLC, PAPEREXCHANGE, PaperExchange.com
- real/cuad-co-branding-11.pdf (parties): verticalnet-inc: VerticalNet, Inc., VerticalNet, VERTICALNET, INC., VERTICALNET
- real/cuad-development-11.pdf (parties): pelican-delivers-inc: Pelican Delivers Inc., PELICAN DELIVERS, INC.
- real/cuad-distributor-11.pdf (parties): scansource-brazil-distribuidora-de-technologias-ltda: ScanSource Brazil Distribuidora de Technologias, Ltda., ScanSource Brazil, SCANSOURCE BRASIL DISTRIBUIDORA DE TECHNOLOGIAS
- real/cuad-distributor-11.pdf (parties): scansource-de-mexico-s-de-r-l-de-c-v: SCANSOURCE DE MEXICO S. DE R.L. DE C.V., ScanSource Mexico
- real/cuad-distributor-11.pdf (parties): scansource-inc: ScanSource, Inc., ScanSource, SCANSOURCE, INC.
- real/cuad-distributor-11.pdf (parties): scansource-latin-america-inc: ScanSource Latin America, Inc., ScanSource Latin America, SCANSOURCE LATIN AMERICA, INC.
- real/cuad-distributor-11.pdf (parties): xplore-technologies-corporation-of-america: Xplore Technologies Corporation of America, Xplore, XPLORE TECHNOLOGIES CORPORATION OF AMERICA
- real/cuad-distributor-11.pdf (parties): zebra-technologies-do-brasil-comercio-de-produtos-de-informatica-ltda: Zebra Technologies do Brasil - Comércio de Produtos de Informåtica Ltda., Zebra Brazil, ZEBRA TECHNOLOGIES DO BRASIL- COMÉRCIO DE
- real/cuad-hosting-11.pdf (parties): blackwell-science-ltd: Blackwell Science Ltd, Blackwell Science Limited
- real/cuad-hosting-11.pdf (parties): healthgate-data-corp: Healthgate Data Corp, HealthGate
- real/cuad-hosting-11.pdf (parties): ncc-escrow-international-limited: NCC Escrow International Limited, NCC ESCROW INTERNATIONAL LIMITED, NCC ESCROW INTERNATIONAL, NCC Escrow International, NCC
- real/cuad-ip-11.pdf (parties): garrett-motion-inc: GARRETT MOTION INC., Garrett Motion Inc.
- real/cuad-ip-11.pdf (parties): honeywell-international-inc: HONEYWELL INTERNATIONAL INC., Honeywell, Honeywell International Inc., HONEYWELL
- real/cuad-maintenance-11.pdf (parties): bank-of-america-na: Bank of America, N.A., Bank of America
- real/cuad-outsourcing-11.pdf (parties): espacio-information-technology-sa: ESPACIO INFORMATION TECHNOLOGY, SA., ESPACIO INFORMATION TECHNOLOGY, S.A., EIT
- real/cuad-outsourcing-11.pdf (parties): silicon-smelters-pty-ltd: SILICON SMELTERS « Pty » Ltd, SILICON SMELTERS, Silicon Smelters
- real/cuad-reseller-11.pdf (parties): inde-living-holdings-inc: Inde Living Holdings, Inc., Inde Living Holdings, Inc, IndeLiving Holdings, Inc.
- real/cuad-supply-11.pdf (parties): shenzhen-lohas-supply-chain-management-co-ltd: Shenzhen LOHAS Supply Chain Management Co., Ltd.
- real/fr-2026-22890.html (issuer): commodity-futures-trading-commission: Commodity Futures Trading Commission, CFTC, COMMODITY FUTURES TRADING COMMISSION
- real/fr-2026-22900.html (issuer): tennessee-valley-authority: TENNESSEE VALLEY AUTHORITY, TVA
- real/fr-2026-22972.html (issuer): committee-for-purchase-from-people-who-are-blind-or-severely-disabled: COMMITTEE FOR PURCHASE FROM PEOPLE WHO ARE BLIND OR SEVERELY DISABLED, Committee for Purchase From People Who Are Blind or Severely Disabled
- real/fr-2026-23088.html (issuer): securities-and-exchange-commission: Securities and Exchange Commission, SECURITIES AND EXCHANGE COMMISSION
- real/fr-2026-23203.html (issuer): commodity-futures-trading-commission: Commodity Futures Trading Commission, COMMODITY FUTURES TRADING COMMISSION, CFTC
- real/fr-2026-23325.html (issuer): securities-and-exchange-commission: SECURITIES AND EXCHANGE COMMISSION, Securities and Exchange Commission, SEC
- real/fr-2026-24115.html (issuer): institute-of-museum-and-library-services: Institute of Museum and Library Services, IMLS
- real/fr-2026-24163.html (issuer): institute-of-museum-and-library-services: Institute of Museum and Library Services, IMLS
- real/irs-a-25-02.pdf (issuer): department-of-the-treasury: Department of the Treasury, Treasury Department
- real/irs-a-25-02.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- real/irs-n-26-01.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- real/irs-rp-25-08.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- real/irs-rp-25-09.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- real/irs-rp-26-09.pdf (issuer): internal-revenue-service: Internal Revenue Service
- real/irs-rp-26-10.pdf (issuer): internal-revenue-service: IRS

## Not run

- Gemma 4 E2B and Qwen3-4B, the larger models the design named, fit within the floor only when quantised. Loading either with torch alone needs 8 to 10 GB before any quantisation, more than the floor of 6 GiB of peak resident memory, and the one CPU route that avoids that, llama.cpp, has no wheel for this platform (plan deviation 10).
- SmolLM3-3B was dropped before the bake-off: its chat template writes today's date into the prompt, so the same document would be asked a different question each day and its names would not be repeatable. The names model refuses a chat template that reads the date.
