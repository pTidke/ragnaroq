<!--
Made with: each PDF read in one process with
  convert(path, config=replace(Config(), isolate_pages=False, policy=Policy(accept_native_without_crosscheck=True)), engines=[])
as `ragnaroq convert --ocr none --trust-native` reads it, once with the src of commit 7007500 (before) and once with
7007500 plus commit 01c4523, "Read a ruled box as a table only when it sets text in columns" (after). Counts are over
non-empty lines. Status is `review` when `policy.needs_review` says so. Chunks are `export.chunks.to_chunks`.
Files: the 471 PDFs of CUAD v1 (`CUAD_v1/full_contract_pdf`, from the Hugging Face copy theatticusproject/cuad) that
`references/names/chosen.txt` does not put in a held-out set, and five irs.gov PDFs (f1040, fw4, p15, p501, p505).
Party names: CUAD's "Parties" answers from `master_clauses.csv`, without role words ("Company", "Distributor") and
names under six characters or holding "agreement"; a name is found on a line when it occurs in it, whitespace and case ignored.
The .json beside this file has the numbers of every document with a table before, one a line; the other documents
(308 of them) had no table before and none after, and every number of theirs is the same.
-->

# PDF tables: prose pages read as one table

Measured on 2026-12-03 for the change in `docs/superpowers/specs/2026-12-03-pdf-tables-design.md`: a ruled box is a table only when it sets text in columns.

## CUAD contracts (471)

| | Before | After |
| --- | --- | --- |
| Non-empty lines | 299,223 | 299,223 |
| Table lines | 49,532 (16.6%) | 4,969 (1.7%) |
| Contracts with table lines over 90% / 50% / 20% / any | 57 / 73 / 78 / 163 | 0 / 0 / 3 / 93 |
| Lines accepted | 248,758 | 293,253 |
| Contracts that need review | 186 | 131 |
| Pages flagged `geometry.out-of-bounds` | 1,706 | 0 |
| Tables | 2,909 | 1,068 |
| Table chunks | 2,204 | 896 |
| All chunks | 42,875 | 48,701 |

101 contracts changed their share of table lines, and no document's share went up. 55 contracts went from review to ok and 0 from ok to review.

The 73 contracts over 50% before: table lines 45,068 → 1,484 of 46,989, accepted lines 1,920 → 45,491, needing review 73 → 28.

## The five contracts the brief names

| Document | Lines | Table lines before | After | Tables | Accepted | Status |
| --- | --- | --- | --- | --- | --- | --- |
| usasyntheticfuel strategic alliance (`USASYNTHETICFUELCORP_10_21_2010-EX-10.10-STRATEGIC ALLIANCE AGREEMENT`) | 500 | 100.0% | 0.0% | 20 → 0 | 0 → 500 | review → ok |
| bnlfinancial outsourcing (`BNLFINANCIALCORP_03_30_2007-EX-10.8-OUTSOURCING AGREEMENT`) | 400 | 98.5% | 0.0% | 16 → 0 | 6 → 399 | review → review |
| bluehillsbancorp agency (`BLUEHILLSBANCORP,INC_05_20_2014-EX-1.1-AGENCY AGREEMENT`) | 1,048 | 97.8% | 0.0% | 30 → 0 | 23 → 1,047 | review → review |
| athensbancshares agency (`ATHENSBANCSHARESCORP_11_02_2009-EX-1.2-AGENCY AGREEMENT , 2009`) | 1,145 | 96.5% | 0.0% | 31 → 0 | 40 → 1,145 | review → ok |
| ipayment sponsorship (`IPAYMENT,INC_05_14_2007-EX-10.1-SPONSORSHIP AGREEMENT`) | 1,026 | 96.2% | 0.0% | 43 → 0 | 39 → 1,026 | review → ok |

## Documents with real tables

| Document: its tables | Lines | Table lines before | After | Tables | Accepted | Status |
| --- | --- | --- | --- | --- | --- | --- |
| `BONTONSTORESINC_04_20_2018-EX-99.3-AGENCY AGREEMENT`: store list, 6 columns, on several pages | 2,018 | 34.4% | 33.7% | 19 → 18 | 1,323 → 1,337 | review → review |
| `QuantumGroupIncFl_20090120_8-K_EX-99.2_3672910_EX-99.2_Hosting Agreement`: severity matrix; responsibilities matrix | 1,552 | 26.2% | 26.2% | 19 → 19 | 1,146 → 1,146 | review → review |
| `ASIANDRAGONGROUPINC_08_11_2005-EX-10.5-Reseller Agreement`: reseller prices and licences | 652 | 22.6% | 22.6% | 6 → 6 | 505 → 505 | review → review |
| `JINGWEIINTERNATIONALLTD_10_04_2007-EX-10.7-INTELLECTUAL PROPERTY AGREEMENT`: certificate register; list of contracts | 188 | 18.6% | 18.6% | 2 → 2 | 153 → 153 | review → review |
| `Microgenics Corporation - Collaborative Development and Commercialization Agreement`: index of defined terms (term, section); estimated amounts | 2,058 | 17.2% | 17.2% | 17 → 17 | 1,703 → 1,703 | review → review |
| `Apollo Endosurgery - Manufacturing and Supply Agreement`: milestones and fees; tooling prices; pricing matrix | 597 | 15.2% | 15.2% | 3 → 3 | 506 → 506 | review → review |
| `EuromediaHoldingsCorp_20070215_10SB12G_EX-10.B(01)_525118_EX-10.B(01)_Content License Agreement`: signature block ruled into cells, one short entry a row | 335 | 3.0% | 3.0% | 2 → 2 | 325 → 325 | review → review |
| `AtnInternationalInc_20191108_10-Q_EX-10.1_11878541_EX-10.1_Maintenance Agreement`: signature grid | 2,726 | 0.3% | 0.3% | 1 → 1 | 2,717 → 2,717 | review → review |
| `SFGFINANCIALCORP_05_12_2009-EX-10.1-SOFTWARE LICENSE AND MAINTENANCE AGREEMENT`: fee-rate bands; contact grids (its prose pages sat in background boxes) | 517 | 92.8% | 7.3% | 21 → 3 | 37 → 479 | review → review |
| `GlobalTechnologiesGroupInc_20050928_10KSB_EX-10.9_4148808_EX-10.9_Content License Agreement`: provider details, label and value | 375 | 6.7% | 6.7% | 1 → 1 | 350 → 350 | review → review |
| `IMMUNOMEDICSINC_08_07_2019-EX-10.1-PROMOTION AGREEMENT`: milestone payments; notice details | 1,578 | 0.9% | 0.9% | 2 → 2 | 1,563 → 1,563 | review → review |
| `ADAMSGOLFINC_03_21_2005-EX-10.17-ENDORSEMENT AGREEMENT`: two signature grids (the frame round them goes) | 325 | 3.1% | 2.1% | 3 → 2 | 315 → 318 | review → review |
| `f1040`: Form 1040 (2 pages): form lines and boxes | 166 | 66.9% | 66.9% | 17 → 12 | 55 → 55 | review → review |
| `fw4`: Form W-4: worksheets and tables | 306 | 18.3% | 18.3% | 6 → 6 | 250 → 250 | review → review |
| `p15`: Publication 15: wage and rate tables | 4,750 | 10.5% | 10.5% | 14 → 13 | 4,246 → 4,249 | review → review |
| `p501`: Publication 501: filing tables (a blank worksheet goes) | 2,598 | 9.8% | 6.3% | 11 → 8 | 2,343 → 2,435 | review → review |
| `p505`: Publication 505: worksheets and schedules (one-column boxes and a blank worksheet go) | 3,195 | 19.9% | 9.2% | 41 → 20 | 2,558 → 2,898 | review → review |

## Party names

1,815 CUAD party names of 463 contracts; 1,549 occur on at least one line. A name all of whose lines are table lines cannot be backed by a rule.

| | Before | After |
| --- | --- | --- |
| Names only on table lines | 110 (50 contracts) | 0 (0 contracts) |
| Names on at least one table line | 258 | 50 |

## Every contract whose share changed

| Document | Lines | Table lines before | After | Tables | Accepted | Status |
| --- | --- | --- | --- | --- | --- | --- |
| `BIOAMBERINC_04_10_2013-EX-10.34-DEVELOPMENT AGREEMENT (1)` | 437 | 100.0% | 3.7% | 28 → 10 | 0 → 421 | review → review |
| `BLACKBOXSTOCKSINC_08_05_2014-EX-10.1-DISTRIBUTOR AGREEMENT` | 180 | 100.0% | 0.0% | 7 → 0 | 0 → 180 | review → review |
| `ICORECONNECTINC_10_13_2010-EX-7.1-Strategic Alliance Agreement` | 250 | 100.0% | 0.0% | 9 → 0 | 0 → 250 | review → ok |
| `LejuHoldingsLtd_20140121_DRS (on F-1)_EX-10.26_8473102_EX-10.26_Content License Agreement1` | 470 | 100.0% | 0.0% | 17 → 0 | 0 → 470 | review → ok |
| `PlayboyEnterprisesInc_20090220_10-QA_EX-10.2_4091580_EX-10.2_Content License Agreement_ Marketing Agreement_ Sales-Purchase Agreement2` | 47 | 100.0% | 0.0% | 2 → 0 | 0 → 47 | review → ok |
| `Principal Life Insurance Company - Broker Dealer Marketing and Servicing Agreement ` | 329 | 100.0% | 0.0% | 9 → 0 | 0 → 329 | review → review |
| `SMITHELECTRICVEHICLESCORP_04_04_2012-EX-10.26-FLEET MAINTENANCE AGREEMENT` | 1,083 | 100.0% | 14.2% | 53 → 16 | 0 → 929 | review → review |
| `USASYNTHETICFUELCORP_10_21_2010-EX-10.10-STRATEGIC ALLIANCE AGREEMENT` | 500 | 100.0% | 0.0% | 20 → 0 | 0 → 500 | review → ok |
| `VIRTUALSCOPICS,INC_11_12_2010-EX-10.1-STRATEGIC ALLIANCE AGREEMENT` | 424 | 100.0% | 0.0% | 18 → 0 | 0 → 424 | review → ok |
| `WHITESMOKE,INC_11_08_2011-EX-10.26-PROMOTION AND DISTRIBUTION AGREEMENT` | 734 | 99.3% | 2.9% | 40 → 1 | 5 → 713 | review → review |
| `KALLOINC_11_03_2011-EX-10.1-STRATEGIC ALLIANCE AGREEMENT` | 1,001 | 99.0% | 1.2% | 44 → 1 | 10 → 987 | review → review |
| `RemarkHoldingsInc_20081114_10-Q_EX-10.24_2895649_EX-10.24_Content License Agreement` | 747 | 98.9% | 0.0% | 29 → 0 | 8 → 747 | review → ok |
| `GSITECHNOLOGYINC_11_16_2009-EX-10.2-INTELLECTUAL PROPERTY AGREEMENT between SONY ELECTRONICS INC. and GSI TECHNOLOGY, INC.` | 458 | 98.7% | 7.0% | 34 → 14 | 6 → 426 | review → review |
| `PlayboyEnterprisesInc_20090220_10-QA_EX-10.2_4091580_EX-10.2_Content License Agreement_ Marketing Agreement_ Sales-Purchase Agreement1` | 1,234 | 98.6% | 0.0% | 44 → 0 | 17 → 1,234 | review → ok |
| `CERES,INC_01_25_2012-EX-10.20-Collaboration Agreement` | 4,305 | 98.5% | 15.8% | 591 → 429 | 63 → 3,623 | review → review |
| `BNLFINANCIALCORP_03_30_2007-EX-10.8-OUTSOURCING AGREEMENT` | 400 | 98.5% | 0.0% | 16 → 0 | 6 → 399 | review → review |
| `FulucaiProductionsLtd_20131223_10-Q_EX-10.9_8368347_EX-10.9_Content License Agreement` | 197 | 98.5% | 0.0% | 7 → 0 | 3 → 197 | review → ok |
| `INTRICONCORP_03_10_2009-EX-10.22-Strategic Alliance Agreement` | 587 | 98.5% | 7.2% | 28 → 3 | 9 → 545 | review → review |
| `XENCORINC_10_25_2013-EX-10.24-COLLABORATION AGREEMENT (3)` | 2,419 | 98.5% | 8.9% | 253 → 149 | 37 → 2,204 | review → review |
| `OFGBANCORP_03_28_2007-EX-10.23-OUTSOURCING AGREEMENT` | 1,680 | 98.4% | 0.2% | 46 → 3 | 27 → 1,677 | review → review |
| `GRANTIERRAENERGYINC_05_07_2012-EX-10.6-TRANSPORTATION CONTRACT` | 2,581 | 97.8% | 7.3% | 125 → 21 | 56 → 2,393 | review → review |
| `BLUEHILLSBANCORP,INC_05_20_2014-EX-1.1-AGENCY AGREEMENT` | 1,048 | 97.8% | 0.0% | 30 → 0 | 23 → 1,047 | review → review |
| `PACIRA PHARMACEUTICALS, INC. - A_R STRATEGIC LICENSING, DISTRIBUTION AND MARKETING AGREEMENT ` | 1,536 | 97.4% | 0.0% | 86 → 0 | 39 → 1,535 | review → review |
| `SANDRIDGEENERGYINC_08_06_2009-EX-10.6-OPERATIONS AND MAINTENANCE AGREEMENT` | 773 | 97.3% | 0.0% | 28 → 0 | 21 → 773 | review → ok |
| `MACROGENICSINC_08_02_2013-EX-10-COLLABORATION AGREEMENT` | 1,872 | 97.2% | 0.0% | 73 → 0 | 52 → 1,872 | review → ok |
| `DIVERSINETCORP_03_01_2012-EX-4-RESELLER AGREEMENT` | 735 | 97.1% | 4.2% | 18 → 4 | 21 → 700 | review → review |
| `DigitalCinemaDestinationsCorp_20111220_S-1_EX-10.10_7346719_EX-10.10_Affiliate Agreement` | 1,014 | 97.1% | 0.0% | 34 → 0 | 29 → 1,014 | review → ok |
| `CybergyHoldingsInc_20140520_10-Q_EX-10.27_8605784_EX-10.27_Affiliate Agreement` | 507 | 96.8% | 2.2% | 16 → 1 | 16 → 496 | review → review |
| `WASTE2ENERGYHOLDINGS,INC_06_03_2010-EX-10.2-STRATEGIC ALLIANCE AGREEMENT` | 442 | 96.8% | 0.0% | 45 → 0 | 14 → 442 | review → ok |
| `ATHENSBANCSHARESCORP_11_02_2009-EX-1.2-AGENCY AGREEMENT , 2009` | 1,145 | 96.5% | 0.0% | 31 → 0 | 40 → 1,145 | review → ok |
| `ACCURAYINC_09_01_2010-EX-10.31-DISTRIBUTOR AGREEMENT` | 949 | 96.4% | 0.6% | 37 → 6 | 34 → 943 | review → review |
| `PHLVARIABLEINSURANCECOCT_08_17_2009-EX-10.1-STRATEGIC ALLIANCE AGREEMENT` | 1,042 | 96.4% | 0.0% | 37 → 0 | 38 → 1,042 | review → ok |
| `IPAYMENT,INC_05_14_2007-EX-10.1-SPONSORSHIP AGREEMENT` | 1,026 | 96.2% | 0.0% | 43 → 0 | 39 → 1,026 | review → ok |
| `STWRESOURCESHOLDINGCORP_08_06_2014-EX-10.1-COOPERATION AGREEMENT` | 273 | 96.0% | 0.0% | 9 → 0 | 11 → 273 | review → ok |
| `ZEBRATECHNOLOGIESCORP_04_16_2014-EX-10.1-INTELLECTUAL PROPERTY AGREEMENT` | 1,117 | 95.9% | 0.0% | 38 → 0 | 46 → 1,117 | review → ok |
| `BIOCEPTINC_08_19_2013-EX-10-COLLABORATION AGREEMENT` | 754 | 95.5% | 0.0% | 24 → 0 | 34 → 754 | review → ok |
| `LEJUHOLDINGSLTD_03_12_2014-EX-10.34-INTERNET CHANNEL COOPERATION AGREEMENT` | 421 | 95.5% | 0.0% | 13 → 0 | 19 → 421 | review → ok |
| `MOELIS_CO_03_24_2014-EX-10.19-STRATEGIC ALLIANCE AGREEMENT` | 1,152 | 95.5% | 0.0% | 42 → 0 | 52 → 1,152 | review → review |
| `Reinsurance Group of America, Incorporated - A_R REMARKETING  AGREEMENT` | 877 | 95.0% | 0.0% | 32 → 0 | 44 → 877 | review → ok |
| `LUCIDINC_04_15_2011-EX-10.9-DISTRIBUTOR AGREEMENT` | 159 | 95.0% | 0.0% | 7 → 0 | 8 → 159 | review → ok |
| `MEDIWOUNDLTD_01_15_2014-EX-10.6-SUPPLY AGREEMENT` | 531 | 94.9% | 0.0% | 20 → 0 | 27 → 531 | review → ok |
| `VIOLINMEMORYINC_12_12_2012-EX-10.14-SPONSORSHIP AGREEMENT` | 532 | 94.9% | 0.0% | 18 → 0 | 27 → 532 | review → ok |
| `MIDDLEBROOKPHARMACEUTICALS,INC_03_18_2010-EX-10.1-PROMOTION AGREEMENT` | 620 | 94.0% | 0.0% | 22 → 0 | 37 → 620 | review → ok |
| `SPIENERGYCO,LTD_03_09_2011-EX-99.5-OPERATIONS AND MAINTENANCE AGREEMENT` | 575 | 93.4% | 0.4% | 18 → 2 | 38 → 573 | review → review |
| `AURASYSTEMSINC_06_16_2010-EX-10.25-STRATEGIC ALLIANCE AGREEMENT` | 391 | 93.3% | 0.0% | 14 → 0 | 26 → 391 | review → review |
| `GopageCorp_20140221_10-K_EX-10.1_8432966_EX-10.1_Content License Agreement` | 398 | 93.2% | 0.0% | 21 → 0 | 27 → 398 | review → ok |
| `ASPIRITYHOLDINGSLLC_05_07_2012-EX-10.6-OUTSOURCING AGREEMENT` | 673 | 93.2% | 0.0% | 24 → 0 | 46 → 673 | review → review |
| `DUOSTECHNOLOGIESGROUP,INC_04_21_2009-EX-10.1-STRATEGIC ALLIANCE AGREEMENT` | 392 | 93.1% | 0.0% | 6 → 0 | 27 → 392 | review → ok |
| `SFGFINANCIALCORP_05_12_2009-EX-10.1-SOFTWARE LICENSE AND MAINTENANCE AGREEMENT` | 517 | 92.8% | 7.3% | 21 → 3 | 37 → 479 | review → review |
| `BerkshireHillsBancorpInc_20120809_10-Q_EX-10.16_7708169_EX-10.16_Endorsement Agreement` | 288 | 92.7% | 0.0% | 11 → 0 | 21 → 286 | review → review |
| `CHEETAHMOBILEINC_04_22_2014-EX-10.43-Cooperation Agreement` | 481 | 92.5% | 0.0% | 22 → 0 | 36 → 481 | review → ok |
| `SouthernStarEnergyInc_20051202_SB-2A_EX-9_801890_EX-9_Affiliate Agreement` | 355 | 92.4% | 0.0% | 7 → 0 | 27 → 355 | review → ok |
| `URSCORPNEW_03_17_2014-EX-99-COOPERATION AGREEMENT` | 366 | 92.3% | 0.0% | 12 → 0 | 28 → 366 | review → ok |
| `PhoenixNewMediaLtd_20110421_F-1_EX-10.17_6958322_EX-10.17_Content License Agreement` | 306 | 92.2% | 0.0% | 13 → 0 | 24 → 306 | review → ok |
| `ChinaRealEstateInformationCorp_20090929_F-1_EX-10.32_4771615_EX-10.32_Content License Agreement` | 496 | 91.9% | 0.0% | 16 → 0 | 40 → 496 | review → ok |
| `RUBIOSRESTAURANTSINC_03_31_2008-EX-10.75-SPONSORSHIP AGREEMENT` | 332 | 91.0% | 0.0% | 8 → 0 | 30 → 332 | review → ok |
| `LOOKSMARTLTD_07_20_2012-EX-99.(D)(I)-SPONSORSHIP AGREEMENT` | 220 | 90.5% | 0.0% | 5 → 0 | 21 → 220 | review → ok |
| `ON4COMMUNICATIONSINC_07_02_2009-EX-10.1-PROMOTION AGREEMENT` | 170 | 89.4% | 0.0% | 4 → 0 | 18 → 169 | review → review |
| `PharmagenInc_20120803_8-KA_EX-10.1_7693204_EX-10.1_Endorsement Agreement` | 207 | 87.9% | 0.0% | 5 → 0 | 25 → 207 | review → ok |
| `PerformanceSportsBrandsInc_20110909_S-1_EX-10.10_7220214_EX-10.10_Endorsement Agreement` | 305 | 87.5% | 10.2% | 11 → 1 | 38 → 274 | review → review |
| `VARIABLESEPARATEACCOUNT_04_30_2014-EX-13.C-UNCONDITIONAL CAPITAL MAINTENANCE AGREEMENT` | 155 | 83.9% | 0.0% | 8 → 0 | 25 → 155 | review → ok |
| `CHERRYHILLMORTGAGEINVESTMENTCORP_09_26_2013-EX-10.1-Strategic Alliance Agreement` | 261 | 83.1% | 0.0% | 8 → 0 | 44 → 261 | review → ok |
| `MARTINMIDSTREAMPARTNERSLP_01_23_2004-EX-10.3-TRANSPORTATION SERVICES AGREEMENT` | 146 | 81.5% | 0.0% | 4 → 0 | 27 → 146 | review → ok |
| `MSCIINC_02_28_2008-EX-10.10-` | 155 | 80.0% | 0.0% | 4 → 0 | 31 → 155 | review → ok |
| `CANOPETROLEUM,INC_12_13_2007-EX-10.1-Sponsorship Agreement` | 87 | 78.2% | 0.0% | 2 → 0 | 19 → 86 | review → review |
| `TUNIUCORP_03_06_2014-EX-10-COOPERATION AGREEMENT` | 182 | 75.8% | 0.0% | 6 → 0 | 44 → 182 | review → ok |
| `GAINSCOINC_01_21_2010-EX-10.41-SPONSORSHIP AGREEMENT` | 143 | 72.7% | 0.0% | 4 → 0 | 39 → 142 | review → review |
| `LohaCompanyltd_20191209_F-1_EX-10.16_11917878_EX-10.16_Supply Agreement` | 132 | 72.0% | 0.0% | 7 → 0 | 37 → 132 | review → ok |
| `ULTRAGENYXPHARMACEUTICALINC_12_23_2013-EX-10.9-SUPPLY AGREEMENT` | 167 | 69.5% | 0.0% | 4 → 0 | 51 → 167 | review → ok |
| `CURAEGISTECHNOLOGIES,INC_05_26_2010-EX-1-CORPORATE SPONSORSHIP AGREEMENT` | 141 | 68.8% | 0.0% | 2 → 0 | 44 → 141 | review → ok |
| `TcPipelinesLp_20160226_10-K_EX-99.12_9454048_EX-99.12_Transportation Agreement` | 102 | 68.6% | 0.0% | 2 → 0 | 32 → 102 | review → ok |
| `REWALKROBOTICSLTD_07_10_2014-EX-10.2-STRATEGIC ALLIANCE AGREEMENT` | 157 | 66.9% | 0.0% | 4 → 0 | 52 → 157 | review → ok |
| `SECURIANFUNDSTRUST_05_01_2012-EX-99.28.H.9-NET INVESTMENT INCOME MAINTENANCE AGREEMENT` | 101 | 52.5% | 0.0% | 2 → 0 | 48 → 101 | review → ok |
| `BONTONSTORESINC_04_20_2018-EX-99.3-AGENCY AGREEMENT` | 2,018 | 34.4% | 33.7% | 19 → 18 | 1,323 → 1,337 | review → review |
| `KitovPharmaLtd_20190326_20-F_EX-4.15_11584449_EX-4.15_Manufacturing Agreement` | 585 | 33.0% | 1.4% | 15 → 1 | 392 → 577 | review → review |
| `BIOAMBERINC_04_10_2013-EX-10.34-DEVELOPMENT AGREEMENT - First Amendment` | 74 | 28.4% | 0.0% | 1 → 0 | 53 → 74 | review → ok |
| `VgrabCommunicationsInc_20200129_10-K_EX-10.33_11958828_EX-10.33_Development Agreement` | 262 | 13.0% | 12.2% | 4 → 3 | 228 → 230 | review → review |
| `ELECTRAMECCANICA VEHICLES CORP. - Manufacturing Agreement ` | 541 | 12.4% | 1.3% | 23 → 3 | 474 → 534 | review → review |
| `MEDALISTDIVERSIFIEDREIT,INC_05_18_2020-EX-10.1-CONSULTING AGREEMENT` | 214 | 11.7% | 0.0% | 3 → 0 | 189 → 214 | review → ok |
| `BLACKSTONEGSOLONG-SHORTCREDITINCOMEFUND_05_11_2020-EX-99.(K)(1)-SERVICE AGREEMENT` | 575 | 10.3% | 0.0% | 2 → 0 | 516 → 575 | review → ok |
| `DovaPharmaceuticalsInc_20181108_10-Q_EX-10.2_11414857_EX-10.2_Promotion Agreement` | 1,781 | 8.0% | 0.1% | 35 → 1 | 1,639 → 1,780 | review → review |
| `TELKOMSALTD_01_30_2003-EX-10-LICENCE AND MAINTENANCE AGREEMENT` | 1,607 | 3.4% | 0.0% | 2 → 0 | 1,086 → 1,086 | review → review |
| `ADAMSGOLFINC_03_21_2005-EX-10.17-ENDORSEMENT AGREEMENT` | 325 | 3.1% | 2.1% | 3 → 2 | 315 → 318 | review → review |
| `CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement1` | 1,574 | 2.9% | 1.7% | 3 → 2 | 1,529 → 1,548 | review → review |
| `SLINGERBAGINC_05_27_2020-EX-10.7-CONSULTING AGREEMENT` | 359 | 2.8% | 0.0% | 2 → 0 | 349 → 359 | review → ok |
| `ZogenixInc_20190509_10-Q_EX-10.2_11663313_EX-10.2_Distributor Agreement` | 1,898 | 2.8% | 2.4% | 7 → 6 | 1,845 → 1,852 | review → review |
| `GOOSEHEADINSURANCE,INC_04_02_2018-EX-10.6-Franchise Agreement` | 3,576 | 2.6% | 0.7% | 7 → 4 | 3,483 → 3,551 | review → review |
| `MEETGROUP,INC_06_29_2017-EX-10.1-COOPERATION AGREEMENT` | 550 | 2.5% | 0.5% | 3 → 1 | 536 → 547 | review → review |
| `KINGPHARMACEUTICALSINC_08_09_2006-EX-10.1-PROMOTION AGREEMENT` | 1,457 | 2.5% | 1.2% | 13 → 12 | 1,419 → 1,439 | review → review |
| `AzulSa_20170303_F-1A_EX-10.3_9943903_EX-10.3_Maintenance Agreement1` | 3,616 | 2.3% | 0.9% | 14 → 9 | 3,532 → 3,583 | review → review |
| `FIBROGENINC_10_01_2014-EX-10.11-COLLABORATION AGREEMENT` | 1,565 | 2.2% | 0.0% | 1 → 0 | 1,531 → 1,565 | review → ok |
| `ElPolloLocoHoldingsInc_20200306_10-K_EX-10.16_12041700_EX-10.16_Development Agreement` | 681 | 2.1% | 1.8% | 2 → 1 | 667 → 669 | review → review |
| `VerizonAbsLlc_20200123_8-K_EX-10.4_11952335_EX-10.4_Service Agreement` | 2,860 | 2.0% | 0.0% | 2 → 0 | 2,802 → 2,860 | review → ok |
| `BERKELEYLIGHTS,INC_06_26_2020-EX-10.12-COLLABORATION AGREEMENT` | 1,839 | 2.0% | 0.3% | 7 → 6 | 1,803 → 1,833 | review → review |
| `RevolutionMedicinesInc_20200117_S-1_EX-10.1_11948417_EX-10.1_Development Agreement` | 2,374 | 1.9% | 0.5% | 12 → 11 | 2,328 → 2,361 | review → review |
| `FOUNDATIONMEDICINE,INC_02_02_2015-EX-10.2-Collaboration Agreement` | 2,004 | 1.6% | 0.0% | 1 → 0 | 1,973 → 2,004 | review → review |
| `UpjohnInc_20200121_10-12G_EX-2.6_11948692_EX-2.6_Manufacturing Agreement_ Supply Agreement` | 2,214 | 1.2% | 0.0% | 1 → 0 | 2,187 → 2,214 | review → ok |
| `ENERGOUSCORP_03_16_2017-EX-10.24-STRATEGIC ALLIANCE AGREEMENT` | 783 | 0.5% | 0.0% | 1 → 0 | 779 → 783 | review → ok |
| `ClickstreamCorp_20200330_1-A_EX1A-6 MAT CTRCT_12089935_EX1A-6 MAT CTRCT_Development Agreement` | 397 | 0.5% | 0.0% | 2 → 0 | 395 → 397 | review → ok |
| `BLUEROCKRESIDENTIALGROWTHREIT,INC_06_01_2016-EX-1.1-AGENCY AGREEMENT` | 1,257 | 0.4% | 0.0% | 1 → 0 | 1,252 → 1,257 | review → review |
| `GluMobileInc_20070319_S-1A_EX-10.09_436630_EX-10.09_Content License Agreement1` | 1,198 | 0.2% | 0.0% | 1 → 0 | 1,196 → 1,198 | review → ok |
