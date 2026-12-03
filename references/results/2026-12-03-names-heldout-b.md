# Names evaluation

Held-out set B, scored once (Task 16 Step 3) on 2026-12-03 at commit 4f6ffe6 (the rules frozen after tuning round 6 and its one guard, and the pinned model), with `ragnaroq evaluate references/names/heldout-b --names references/names/heldout-b.labels.jsonl --semantic-models DIR --out OUT`, where DIR holds the pinned Qwen3-1.7B files. Gate (zero wrong values for issuer and parties, parties coverage of at least 0.5): **passes** (no wrong value; parties coverage 23 of 40, 57.5%; issuer coverage 0 of 27, reported with no floor).

Model: namer Qwen/Qwen3-1.7B@70d244cc86cc bfloat16 torch=2.15.0+cu132 transformers=5.24.1 recipe=names-1
These results were scored with --trust-native: lines a text layer gives are accepted without an OCR cross-check.
Commit: not known here (the evaluator does not read the checkout).

## Issuer

- right: 0
- wrong: 0
- labelled: 27
- covered: 0
- coverage: 0%
- proposals right: 2
- proposals wrong: 24

## Parties

- right: 23
- wrong: 0
- labelled: 40
- covered: 23
- coverage: 57%
- proposals right: 10
- proposals wrong: 4

Names the model gave that the text does not hold (dropped): 7

Seconds per document asked (33): median 7.01, 95th percentile 11.78, maximum 12.01

## Wrong values

None.

## Missed

- cuad-co-branding-2.pdf (parties): healthcentral-com-inc: HEALTHCENTRAL.COM INC., HCI, HEALTHCENTRAL COM, HealthCentral.com Inc.
- cuad-co-branding-2.pdf (parties): medialinx-interactive-lp: MEDIALINX INTERACTIVE, L.P., MLX, MediaLinx, MediaLinx Interactive, L.P., MEDIALINX
- cuad-endorsement-2.pdf (parties): bizzingo-inc: Bizzingo, Inc., BIZZINGO, INC., Bizzingo, BIZZINGO
- cuad-endorsement-2.pdf (parties): joseph-theismann: Joseph Theismann, Theismann, Joe Theismann, J. Theismann
- cuad-hosting-1.pdf (parties): elephant-talk-communication-holding-ag: Elephant Talk Communication Holding AG, ELEPHANT TALK, Elephant Talk
- cuad-maintenance-1.pdf (parties): bank-of-america-na: Bank of America, N.A., Bank of America
- cuad-maintenance-1.pdf (parties): cardlytics-inc: Cardlytics, CARDLYTICS, INC., CARDLYTICS
- cuad-outsourcing-1.pdf (parties): chang-chen-bin-architects-office: Chang Chen- Bin Architects Office, Chang Chen-Bin Architects Office
- cuad-outsourcing-1.pdf (parties): huang-jia-country-club-and-recreation-inc: The HUANG JIA Country CLUB and Recreation Inc.
- cuad-reseller-1.pdf (parties): salesforce-com-inc: salesforce.com, inc., Salesforce.com, Inc., SALESFORCE.COM, INC., SFDC, Salesforce
- cuad-reseller-1.pdf (parties): salesforce-org: Salesforce.org
- cuad-reseller-2.pdf (parties): companion-healthcare-technologies-corp: COMPANION HEALTHCARE TECHNOLOGIES CORP, CHT
- cuad-reseller-2.pdf (parties): ehave-inc: EHAVE, INC., Ehave, EHAVE, eHAve
- cuad-transportation-2.pdf (parties): tonglu-tongze-logistics-ltd: Tonglu Tongze Logistics Ltd.
- cuad-transportation-2.pdf (parties): zto-express-co-ltd: ZTO Express Co., Ltd.
- fr-2026-22945.html (issuer): commission-of-fine-arts: COMMISSION OF FINE ARTS, U.S. Commission of Fine Arts, Commission of Fine Arts
- fr-2026-23030.html (issuer): agricultural-marketing-service: Agricultural Marketing Service, AMS
- fr-2026-23062.html (issuer): appraisal-subcommittee: Appraisal Subcommittee of the Federal Financial Institutions Examination Council, APPRAISAL SUBCOMMITTEE OF THE FEDERAL FINANCIAL INSTITUTIONS EXAMINATION COUNCIL, Appraisal Subcommittee, ASC, APPRAISAL SUBCOMMITTEE
- fr-2026-23065.html (issuer): federal-maritime-commission: FEDERAL MARITIME COMMISSION, Federal Maritime Commission
- fr-2026-23087.html (issuer): export-import-bank-of-the-united-states: EXPORT-IMPORT BANK OF THE UNITED STATES, Export-Import Bank of the United States, Export-Import Bank, EXPORT-IMPORT BANK
- fr-2026-23199.html (issuer): consumer-product-safety-commission: CONSUMER PRODUCT SAFETY COMMISSION, Consumer Product Safety Commission, CPSC
- fr-2026-23380.html (issuer): department-of-state: DEPARTMENT OF STATE, Department of State, U.S. Department of State
- fr-2026-23382.html (issuer): internal-revenue-service: Internal Revenue Service, IRS
- fr-2026-23523.html (issuer): environmental-protection-agency: Environmental Protection Agency, ENVIRONMENTAL PROTECTION AGENCY, EPA
- fr-2026-23602.html (issuer): federal-emergency-management-agency: Federal Emergency Management Agency, FEMA
- fr-2026-23655.html (issuer): defense-security-cooperation-agency: Defense Security Cooperation Agency, DSCA
- fr-2026-23655.html (issuer): department-of-defense: Department of Defense, DEPARTMENT OF DEFENSE, DoD, Department of War, DoW
- fr-2026-23671.html (issuer): federal-energy-regulatory-commission: Federal Energy Regulatory Commission, FERC
- fr-2026-23678.html (issuer): department-of-justice: Department of Justice, DEPARTMENT OF JUSTICE, DOJ, Justice Department
- fr-2026-23704.html (issuer): federal-deposit-insurance-corporation: FEDERAL DEPOSIT INSURANCE CORPORATION, Federal Deposit Insurance Corporation, FDIC
- fr-2026-23755.html (issuer): department-of-veterans-affairs: DEPARTMENT OF VETERANS AFFAIRS, Department of Veterans Affairs, VA
- fr-2026-23755.html (issuer): veterans-health-administration: Veterans Health Administration, VHA
- fr-2026-24054.html (issuer): committee-for-purchase-from-people-who-are-blind-or-severely-disabled: COMMITTEE FOR PURCHASE FROM PEOPLE WHO ARE BLIND OR SEVERELY DISABLED, Committee for Purchase From People Who Are Blind or Severely Disabled
- irs-a-25-06.pdf (issuer): internal-revenue-service: IRS, Internal Revenue Service
- irs-a-25-08.pdf (issuer): internal-revenue-service: IRS
- irs-a-25-08.pdf (parties): state-secretariat-for-international-financial-matters: State Secretariat for International Financial Matters, SIF
- irs-a-25-08.pdf (parties): united-states-competent-authority: United States Competent Authority
- irs-n-24-02.pdf (issuer): department-of-the-treasury: Department of the Treasury, Treasury Department
- irs-n-24-02.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- irs-n-24-03.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- irs-n-26-02.pdf (issuer): internal-revenue-service: IRS
- irs-n-26-04.pdf (issuer): department-of-the-treasury: Department of the Treasury, Treasury Department
- irs-n-26-04.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
- irs-rp-25-10.pdf (issuer): internal-revenue-service: Internal Revenue Service, IRS
