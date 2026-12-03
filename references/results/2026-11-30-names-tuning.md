# Names evaluation

Frozen rules on the tuning set (Task 15 Step 5). Run on 2026-11-30 at commit 2e44a71 plus the change committed with this report (the pinned model and the per-document limit of 31 seconds), with `ragnaroq evaluate references/names/tuning --names references/names/tuning.labels.jsonl --semantic-models DIR --out OUT`, where DIR holds the pinned Qwen3-1.7B files.

Model: namer Qwen/Qwen3-1.7B@70d244cc86cc bfloat16 torch=2.15.0+cu132 transformers=5.24.1 recipe=names-1
These results were scored with --trust-native: lines a text layer gives are accepted without an OCR cross-check.
Commit: not known here (the evaluator does not read the checkout).

## Issuer

- right: 7
- wrong: 0
- labelled: 23
- covered: 7
- coverage: 30%
- proposals right: 1
- proposals wrong: 24

## Parties

- right: 26
- wrong: 0
- labelled: 45
- covered: 26
- coverage: 58%
- proposals right: 8
- proposals wrong: 9

Names the model gave that the text does not hold (dropped): 5

Seconds per document asked (46): median 5.13, 95th percentile 10.20, maximum 15.50

## Wrong values

None.

## Missed

- generated/circular-schools.html (issuer): calder-vale-education-trust: Calder Vale Education Trust, CVET
- generated/employment-pryce.docx (parties): rowan-hill-dental-ltd: Rowan Hill Dental Ltd
- real/cuad-agency-agreements-11.pdf (parties): tribute-pharmaceuticals-inc: Tribute Pharmaceuticals Inc.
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
- real/cuad-license-agreements-11.pdf (parties): fox-mobile-entertainment-inc: Fox Mobile Entertainment, Inc., Fox
- real/cuad-license-agreements-11.pdf (parties): glu-mobile-inc: Glu Mobile Inc., GLU MOBILE INC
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
