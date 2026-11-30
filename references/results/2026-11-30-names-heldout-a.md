# Names evaluation

Held-out set A, scored once (Task 16 Step 1) on 2026-11-30 at commit 33bc869 (the frozen rules and the pinned model), with `ragnaroq evaluate references/names/heldout-a --names references/names/heldout-a.labels.jsonl --semantic-models DIR --out OUT`, where DIR holds the pinned Qwen3-1.7B files. Gate (zero wrong values for issuer and parties, parties coverage of at least 0.5): **fails** (2 wrong party values; parties coverage 35%).

Model: namer Qwen/Qwen3-1.7B@70d244cc86cc bfloat16 torch=2.15.0+cu132 transformers=5.24.1 recipe=names-1
These results were scored with --trust-native: lines a text layer gives are accepted without an OCR cross-check.
Commit: not known here (the evaluator does not read the checkout).

## Issuer

- right: 0
- wrong: 0
- labelled: 26
- covered: 0
- coverage: 0%
- proposals right: 1
- proposals wrong: 27

## Parties

- right: 14
- wrong: 2
- labelled: 40
- covered: 14
- coverage: 35%
- proposals right: 17
- proposals wrong: 2

Names the model gave that the text does not hold (dropped): 8

Seconds per document asked (31): median 6.65, 95th percentile 10.25, maximum 14.61

## Wrong values

- cuad-hosting-2.pdf (parties): 'Mitchell Vitalis': the name is under no label id
- cuad-hosting-2.pdf (parties): 'Natalija Tunevic': the name is under no label id

## Missed

- cuad-affiliate-agreements-2.pdf (parties): equidata-inc: Equidata, Inc., Equidata, EQUIDATA
- cuad-affiliate-agreements-2.pdf (parties): national-credit-report-com-llc: National Credit Report.com, LLC, National Credit Report LLC, National Credit Report.com
- cuad-development-1.pdf (parties): b-c-marketing-concepts-inc: B C Marketing Concepts Inc., dba Full Sail Brewing Company, B C Marketing Concepts Inc., Full Sail, Full Sail Brewing Company
- cuad-hosting-2.pdf (parties): freecook: FreeCook, Free Cook, FREECOOK
- cuad-hosting-2.pdf (parties): mitchells-web-advance-plc: Mitchell's Web Advance, PLC, Mitchell's Web Advance
- cuad-ip-2.pdf (parties): rare-element-resources-ltd: Rare Element Resources Ltd., RARE ELEMENT RESOURCES LTD, Rare Element Resources Ltd
- cuad-ip-2.pdf (parties): synchron: Synchron
- cuad-license-agreements-2.pdf (parties): beijing-sina-internet-information-service-co: Beijing SINA Internet Information Service Co., Beijing SINA Internet Information Service Co., Ltd., Beijing SINA
- cuad-license-agreements-2.pdf (parties): shanghai-sina-leju-information-technology-co-ltd: Shanghai SINA Leju Information Technology Co. Ltd., SINA Leju
- cuad-maintenance-2.pdf (parties): bank-of-america-na: Bank of America, N. A, Bank of America, N.A., Bank of America
- cuad-manufacturing-2.pdf (parties): stremicks-heritage-foods-llc: STREMICK’S HERITAGE FOODS, LLC, Stremicks Heritage Foods, LLC, Stremick’s Heritage Foods, LLC, Heritage, HERITAGE
- cuad-marketing-2.pdf (parties): care-g-b-plus-ltd: Care G. B. Plus Ltd.
- cuad-marketing-2.pdf (parties): todos-medical-ltd: Todos Medical Ltd., TODOS MEDICAL LTD., Todos, TODOS
- cuad-outsourcing-2.pdf (parties): dai-nippon-printing-co-ltd: Dai Nippon Printing Co., Ltd., DNP, DAI NIPPON PRINTING CO., LTD.
- cuad-outsourcing-2.pdf (parties): photronics-dnp-photomask-corporation: Photronics DNP Photomask Corporation, PDMC, Photronics DNP Mask Corporation
- cuad-outsourcing-2.pdf (parties): photronics-inc: Photronics, Inc., Photronics, PHOTRONICS, INC., PHOTRONICS, PHOTRONICS INC
- cuad-outsourcing-2.pdf (parties): xiamen-american-japan-photronics-mask-co-ltd: Xiamen American Japan Photronics Mask Co., Ltd., Photronics DNP Mask Corporation Xiamen
- cuad-service-1.pdf (parties): constellation-newenergy-inc: Constellation NewEnergy, Inc., Constellation, CONSTELLATION NEWENERGY, INC., CONSTELLATION, Constellation NewEnergy, CONSTELLATION NEWENERGY
- cuad-service-1.pdf (parties): hof-village-llc: HOF Village, LLC, HOFV, HOF VILLAGE, LLC
- cuad-service-1.pdf (parties): national-football-museum-inc: National Football Museum, Inc., PFHOF, Pro Football Hall of Fame, NATIONAL FOOTBALL MUSEUM, INC., PRO FOOTBALL HALL OF FAME
- cuad-service-2.pdf (parties): integrity-funds-distributor-llc: Integrity Funds Distributor, LLC, Integrity, INTEGRITY
- cuad-service-2.pdf (parties): integrity-short-term-government-fund: Integrity Short Term Government Fund
- cuad-supply-1.pdf (parties): exxonmobil-chemical-company: ExxonMobil Chemical Company, EXXONMOBIL CHEMICAL COMPANY, ExxonMobil
- cuad-supply-1.pdf (parties): west-pharmaceutical-services-inc: West Pharmaceutical Services, Inc., West Pharmaceutical Services, WEST PHARMACEUTICAL SERVICES INC, WEST PHARMACEUTICAL SERVICES
- cuad-supply-2.pdf (parties): agape-atp-international-holding-limited: AGAPE ATP INTERNATIONAL HOLDING LIMITED, Agape ATP International Holding Limited
- cuad-supply-2.pdf (parties): organic-preparations-inc: ORGANIC PREPARATIONS INC., Organic Preparations INC.
- fr-2026-22933.html (issuer): department-of-commerce: Department of Commerce, U.S. Department of Commerce, DEPARTMENT OF COMMERCE, DOC
- fr-2026-22991.html (issuer): national-park-service: National Park Service
- fr-2026-23071.html (issuer): department-of-housing-and-urban-development: Department of Housing and Urban Development, DEPARTMENT OF HOUSING AND URBAN DEVELOPMENT, HUD
- fr-2026-23071.html (issuer): office-of-public-and-indian-housing: Office of the Assistant Secretary for Public and Indian Housing, Office of Public and Indian Housing, PIH
- fr-2026-23151.html (issuer): consumer-financial-protection-bureau: Consumer Financial Protection Bureau, CONSUMER FINANCIAL PROTECTION BUREAU, CFPB
- fr-2026-23345.html (issuer): administrative-conference-of-the-united-states: Administrative Conference of the United States, ADMINISTRATIVE CONFERENCE OF THE UNITED STATES, ACUS
- fr-2026-23391.html (issuer): department-of-education: DEPARTMENT OF EDUCATION, Department of Education, ED, U.S. Department of Education
- fr-2026-23391.html (issuer): institute-of-education-sciences: Institute of Education Sciences, IES
- fr-2026-23457.html (issuer): equal-employment-opportunity-commission: EQUAL EMPLOYMENT OPPORTUNITY COMMISSION
- fr-2026-23498.html (issuer): department-of-labor: DEPARTMENT OF LABOR, Department of Labor, DOL
- fr-2026-23683.html (issuer): chemical-safety-and-hazard-investigation-board: CHEMICAL SAFETY AND HAZARD INVESTIGATION BOARD, Chemical Safety and Hazard Investigation Board, CSB
- fr-2026-23701.html (issuer): federal-housing-finance-agency: Federal Housing Finance Agency, FEDERAL HOUSING FINANCE AGENCY, FHFA
- fr-2026-23735.html (issuer): commodity-futures-trading-commission: Commodity Futures Trading Commission, COMMODITY FUTURES TRADING COMMISSION
- fr-2026-23787.html (issuer): election-assistance-commission: Election Assistance Commission, U.S. Election Assistance Commission, ELECTION ASSISTANCE COMMISSION, EAC
- fr-2026-23797.html (issuer): department-of-health-and-human-services: DEPARTMENT OF HEALTH AND HUMAN SERVICES, Department of Health and Human Services, U.S. Department of Health and Human Services, HHS
- fr-2026-23797.html (issuer): office-of-the-assistant-secretary-for-health: Office of the Assistant Secretary for Health
- fr-2026-23822.html (issuer): us-commission-on-civil-rights: U.S. Commission on Civil Rights, COMMISSION ON CIVIL RIGHTS, Commission on Civil Rights
- fr-2026-23905.html (issuer): federal-communications-commission: FEDERAL COMMUNICATIONS COMMISSION, Federal Communications Commission, FCC
- fr-2026-23958.html (issuer): office-of-the-secretary-of-transportation: Office of the Secretary of Transportation, Office of the Secretary, OST
- irs-a-24-03.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- irs-a-24-04.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- irs-a-26-01.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- irs-a-26-02.pdf (issuer): internal-revenue-service: IRS
- irs-n-25-04.pdf (issuer): department-of-the-treasury: Department of the Treasury, Treasury Department
- irs-n-25-04.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- irs-rp-26-06.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
