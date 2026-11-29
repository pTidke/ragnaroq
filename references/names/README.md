# Names reference files

Hand-labelled documents for measuring how well a run finds each document's issuer and parties. Nothing here is produced by RAGnaroq: the labels were written by reading each document.

## Labels

`heldout-a.labels.jsonl` and `heldout-b.labels.jsonl` hold one JSON object per document of their set, sorted by path:

```json
{"path": "<file name inside the set>", "issuer": [{"id": "<entity id>", "names": ["<as written>"]}], "parties": [{"id": "<entity id>", "names": ["<as written>"]}]}
```

The rules:

- **Issuer.** The organisation that issues the document. For a Federal Register notice it is the agency its `AGENCY:` line names; when that line names a sub-agency with its department (for example "Food and Drug Administration, HHS") the issuer is the sub-agency, and the department is a second issuer only when the notice says the department issues it. For an irs.gov document the issuer is the Internal Revenue Service, and the Department of the Treasury is a second issuer only when the document says Treasury and the IRS issue it together (a notice that Treasury and the IRS announce or request comments on). A document that does not name its issuer has `"issuer": []`. A contract normally has none.
- **Parties.** The organisations or people the document makes parties: a contract's "between ... and ..." clause, its definitions and its signature blocks. A person who only signs for an organisation is not labelled. An organisation merely mentioned is not a party. A Federal Register notice has none, even when it names the two sides of a proceeding (a complaint, a consent decree): the notice makes nobody a party to anything.
- **Names.** Every spelling of the entity that occurs in the document text as RAGnaroq reads it (full name, short name, acronym, ALL CAPS form, with or without "Inc."), copied verbatim; whitespace runs may be collapsed. A role term ("the Company", "Distributor", "the Service") is never a name. Federal Register pages are printed in columns that RAGnaroq reads interleaved, so a long agency name is often cut in pieces. A piece is listed only when the document has no whole spelling of that agency; three notices are labelled that way: `fr-2026-23457` (EEOC, "EQUAL EMPLOYMENT OPPORTUNITY"), `fr-2026-23735` (CFTC, "Commodity Futures Trading") and `fr-2026-24054` (Committee for Purchase, "Committee for Purchase").
- **Ids.** Lowercase `[a-z0-9-]+`, a short slug of the entity's full name. One organisation or person has one id in both files, and two different entities never share one (`salesforce-com-inc` and `salesforce-org` are two).
- **Checks.** For every contract the parties were compared with CUAD's "Parties" annotation and every difference was settled by reading the text; CUAD's list is a check, not the label. CUAD lists defined role terms and sometimes a redacted name that the document does not spell, and those are not labels.

## Held-out sets A and B

Two disjoint sets of documents, labelled before any rule for finding issuers or parties existed.

| Set | Documents | With parties | With an issuer | Distinct issuer ids |
| --- | --- | --- | --- | --- |
| A (`heldout-a/`) | 42 | 19 | 22 | 19 |
| B (`heldout-b/`) | 43 | 20 | 23 | 19 |

Each set holds CUAD contracts of 16 (A) and 16 (B) agreement types, 19 in all, irs.gov notices, announcements and revenue procedures, and Federal Register notices of many agencies.

Use is restricted. Nothing in Tasks 2-15 of the 0.4.1 plan may open, print, score or tune on either set. The only code that reads them before the final score is `tests/test_names_refs.py`, which checks the files and the labels and never runs the stage. Set A is scored once, in Task 16. Set B is scored only if set A fails. Task 2 builds its tuning set only from sources listed as `unused` in `chosen.txt`.

`chosen.txt` lists every source considered, with the set it went to or `unused`. `fetch_heldout.py` records how each file was fetched and split.

## Sources

CUAD files come from the Contract Understanding Atticus Dataset (CUAD) v1, The Atticus Project, CC BY 4.0, Hugging Face dataset `theatticusproject/cuad` at revision `a3c393f5d103fd0c516374e4fdff676c8176dcb1`. Only the PDFs under `CUAD_v1/full_contract_pdf/` of at most 300 KB were taken, unmodified.

irs.gov documents and Federal Register notices are works of the United States government and are in the public domain. The irs.gov documents come from `https://www.irs.gov/pub/irs-drop/`. The Federal Register notices are the official PDFs on www.govinfo.gov that the Federal Register API's `pdf_url` points to, because federalregister.gov serves notice bodies only behind bot protection.

| File | Set | Source URL or CUAD path | SHA-256 | Fetched on |
| --- | --- | --- | --- | --- |
| cuad-affiliate-agreements-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Affiliate_Agreements/SteelVaultCorp_20081224_10-K_EX-10.16_3074935_EX-10.16_Affiliate Agreement.pdf | 188efe38ab1c503183e853ee80857ec2b14cb8e3b3c4b7b770ed64d7ebee8e50 | 2026-11-29 |
| cuad-co-branding-1.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Co_Branding/2ThemartComInc_19990826_10-12G_EX-10.10_6700288_EX-10.10_Co-Branding Agreement_ Agency Agreement.pdf | db445255a65067160b9e9a7cf23afbd3379a715d000b0576fa8e7f64982e523c | 2026-11-29 |
| cuad-development-1.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Development/ReedsInc_20191113_10-Q_EX-10.4_11888303_EX-10.4_Development Agreement.pdf | 6648dce9a8d19d1d2e56bc660dd42e64a4e677ffcddedc4635b092d10fc17c4a | 2026-11-29 |
| cuad-distributor-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Distributor/GentechHoldingsInc_20190808_1-A_EX1A-6 MAT CTRCT_11776814_EX1A-6 MAT CTRCT_Distributor Agreement.pdf | 54764f10e7bb726a380443e2cc69898c2727d8da278b74efd793aeb30c9614b6 | 2026-11-29 |
| cuad-endorsement-1.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Endorsement/LifewayFoodsInc_20160316_10-K_EX-10.24_9489766_EX-10.24_Endorsement Agreement.pdf | ae54c931d9e443d75557f2458b0db354026be9ed7a8a5ec8736d010af39a95d6 | 2026-11-29 |
| cuad-franchise-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Franchise/RgcResourcesInc_20151216_8-K_EX-10.3_9372751_EX-10.3_Franchise Agreement.pdf | d238b2639eb25207d179381eee57a0b04af6e42fd416acc22d20aebebb462239 | 2026-11-29 |
| cuad-hosting-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Hosting/Freecook_20180605_S-1_EX-10.3_11233807_EX-10.3_Hosting Agreement.pdf | 4f7f73fad7d3f00c1f17c11894ac56867d049a7de006b38f172120e5c7bf458e | 2026-11-29 |
| cuad-ip-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/IP/RareElementResourcesLtd_20171019_SC 13D_EX-99.4_10897534_EX-99.4_Intellectual Property Agreement.pdf | dc26906de897464aacabde5c10965acfc7a78c7e5aaae6f058687fa5a725e8c2 | 2026-11-29 |
| cuad-license-agreements-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/License_Agreements/LejuHoldingsLtd_20140121_DRS (on F-1)_EX-10.26_8473102_EX-10.26_Content License Agreement2.pdf | dd3c95ae44f7becec76047c09939dfa4ecb1cab3cc26cd6634a6948108d4d3d4 | 2026-11-29 |
| cuad-maintenance-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Maintenance/CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement3.pdf | 1ba7a9a96e1c74e09dd157fbe9567931489702159d6ad833b60c44306d3d5c46 | 2026-11-29 |
| cuad-manufacturing-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Manufacturing/BellringBrandsInc_20190920_S-1_EX-10.12_11817081_EX-10.12_Manufacturing Agreement4.pdf | ee800c93c10a97c1d54a1c99793ffbba6f9fed62e128ed2fa8baf1d7ebff5d14 | 2026-11-29 |
| cuad-marketing-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Marketing/TodosMedicalLtd_20190328_20-F_EX-4.10_11587157_EX-4.10_Marketing Agreement_ Reseller Agreement.pdf | e0e2e96e105138d030e44a2d0d94072264bb166a54ac1f7272fd6cff952bf578 | 2026-11-29 |
| cuad-outsourcing-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Outsourcing/PhotronicsInc_20171219_10-QA_EX-10.28_10982650_EX-10.28_Outsourcing Agreement.pdf | c9e8c673a22051250dcf6e5167502343044ac75763f119764b8f717f8457b472 | 2026-11-29 |
| cuad-promotion-1.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Promotion/VnueInc_20150914_8-K_EX-10.1_9259571_EX-10.1_Promotion Agreement.pdf | 1b714e036261180f8dced0853f50e554ade7c056e55a8fd2fb0ae94fc0193d72 | 2026-11-29 |
| cuad-service-1.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Service/GpaqAcquisitionHoldingsInc_20200123_S-4A_EX-10.8_11951679_EX-10.8_Service Agreement.pdf | 7837df24989af83a369b3f1e8cf7aaf8b2cb38d85faef493496dac19830debde | 2026-11-29 |
| cuad-service-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Service/IntegrityFunds_20200121_485BPOS_EX-99.E UNDR CONTR_11948727_EX-99.E UNDR CONTR_Service Agreement.pdf | 594765b113dee282b0daccfdf0e3402cce747d7012fb4ab9915382232fd1363a | 2026-11-29 |
| cuad-service-3.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_II/Commercial Contracts (Part II-A)/Service/FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT_AMENDMENT.pdf | 76e3cd5fc7ddf48d8898991a316b2cdebe2150a901e6e3fba9cca98bae037f2a | 2026-11-29 |
| cuad-supply-1.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Supply/WestPharmaceuticalServicesInc_20200116_8-K_EX-10.1_11947529_EX-10.1_Supply Agreement.pdf | ea25e96ed00b46720b9faaacbce0369e8e9b77c61cb86777cedf87189226af6d | 2026-11-29 |
| cuad-supply-2.pdf | heldout-a | CUAD CUAD_v1/full_contract_pdf/Part_I/Supply/AgapeAtpCorp_20191202_10-KA_EX-10.1_11911128_EX-10.1_Supply Agreement.pdf | 623d1896671b5e948c55988edc44cdd74d0a3e0056e54aa3a266ff4b1480bfb0 | 2026-11-29 |
| fr-2026-22933.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-10/pdf/2026-22933.pdf | fc90fe9bf156763fca22c62a6533a312ac2e1b93ea977e67a7417433881bb37f | 2026-11-29 |
| fr-2026-22991.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-12/pdf/2026-22991.pdf | 393ddcd02922d2db7f3beff113041a2eb41162d75205dfc11f0821a4a9f0874d | 2026-11-29 |
| fr-2026-23071.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-13/pdf/2026-23071.pdf | d45b46e635631d68658ec0ab022bbfa40d92f11e0bf5b7d9089eef41aba0d8bf | 2026-11-29 |
| fr-2026-23151.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-13/pdf/2026-23151.pdf | 36e68ea08f1a9134eaf872a2d07a1face8aaf91c51092ffb8f72434de494fba5 | 2026-11-29 |
| fr-2026-23345.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-17/pdf/2026-23345.pdf | 22f3fff6fe67903c751bbc679651615f98cde34168d0c626be893f9706f2e2c7 | 2026-11-29 |
| fr-2026-23391.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-17/pdf/2026-23391.pdf | 8cb0e6c8b17e8d9e39154a445fc0f17065faf7b046c85c4f84dc9f2c01fcbc3f | 2026-11-29 |
| fr-2026-23457.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-18/pdf/2026-23457.pdf | 206772a7de3985b1af1caf346d87f766f66bf9f79ba815e36d7b72f7ffb3a6e1 | 2026-11-29 |
| fr-2026-23498.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-18/pdf/2026-23498.pdf | 08a28024ef1b1366d6ed7fdc077a9e2dc416b02d5f1de25627400960bef6e3dd | 2026-11-29 |
| fr-2026-23683.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-20/pdf/2026-23683.pdf | 05d3de01a2c1df8fb7440338083df4da80d74004b8d70fceb5885a68e8c30b11 | 2026-11-29 |
| fr-2026-23701.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-20/pdf/2026-23701.pdf | 0ad68c49e85bd011b9465585ed5cae4d71794c0a0e60162fee03b8aeb1089484 | 2026-11-29 |
| fr-2026-23735.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-23/pdf/2026-23735.pdf | 21679600b7800639ee1179d2296cbb184973f7e0b45704d8ae9f324b2b53f0d1 | 2026-11-29 |
| fr-2026-23787.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-23/pdf/2026-23787.pdf | 3ed70a4ff81caaa6074d5ded4954c3d84bddc79323333238306e04906cfcef91 | 2026-11-29 |
| fr-2026-23797.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-23/pdf/2026-23797.pdf | bc8e72298b7bbe76a3359cd018da7a427b19325e39369c90e3a6d7f894ce8e8b | 2026-11-29 |
| fr-2026-23822.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-24/pdf/2026-23822.pdf | c1792de2cab659b81b4fcb3f366014399a426f44df0691e9af694c3123b49f8a | 2026-11-29 |
| fr-2026-23905.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-24/pdf/2026-23905.pdf | 2a7a77eeb05de91a747f8c542acffdf9979f1cbed9d45778656b0a37b10c8d9b | 2026-11-29 |
| fr-2026-23958.pdf | heldout-a | https://www.govinfo.gov/content/pkg/FR-2026-11-25/pdf/2026-23958.pdf | de397b48ea113d11ac6499fa4e09c121974845ee5627d8939b533ba0d923609d | 2026-11-29 |
| irs-a-24-03.pdf | heldout-a | https://www.irs.gov/pub/irs-drop/a-24-03.pdf | bd58aea35d49b1977ea9f4893bdc436e4b7bb2ecd9457e53d54da91bd9919156 | 2026-11-29 |
| irs-a-24-04.pdf | heldout-a | https://www.irs.gov/pub/irs-drop/a-24-04.pdf | a0aea4b86fa9e06b823c88ea7276654bc97f61475c3a71b0e58681d4e3e23188 | 2026-11-29 |
| irs-a-26-01.pdf | heldout-a | https://www.irs.gov/pub/irs-drop/a-26-01.pdf | d07869c6dd871928031e3f153a9523022ec0053afbb90e59d9a6c7842f28d51f | 2026-11-29 |
| irs-a-26-02.pdf | heldout-a | https://www.irs.gov/pub/irs-drop/a-26-02.pdf | d943fa877932bf10208d6e23af59972c229cb9b8d9411a5c895d717b765749a8 | 2026-11-29 |
| irs-n-25-04.pdf | heldout-a | https://www.irs.gov/pub/irs-drop/n-25-04.pdf | d5aae48bedba2e55d1961a2f1b378fd4179f5fb5c9060f4fe74ba20525ceeb5b | 2026-11-29 |
| irs-rp-24-14.pdf | heldout-a | https://www.irs.gov/pub/irs-drop/rp-24-14.pdf | 88e4a4a692b660aeb0af5b0379a51b825af7f1e5f612af6851d702990abfe180 | 2026-11-29 |
| irs-rp-26-06.pdf | heldout-a | https://www.irs.gov/pub/irs-drop/rp-26-06.pdf | 5201b72bd51928ccc9e564d5543e692b438060a6cf85bfe7990841aecdc122d2 | 2026-11-29 |
| cuad-affiliate-agreements-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Affiliate_Agreements/TubeMediaCorp_20060310_8-K_EX-10.1_513921_EX-10.1_Affiliate Agreement.pdf | 8a4eff8f8bcb90448999218e65ee08a5676a60d1df9e0a6f31631c5e1861f3b1 | 2026-11-29 |
| cuad-co-branding-2.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Co_Branding/HealthcentralCom_19991108_S-1A_EX-10.27_6623292_EX-10.27_Co-Branding Agreement.pdf | 346fefe09cc32da6367e30730af0f02cc7532fdff5130628dbafcfea8366e641 | 2026-11-29 |
| cuad-development-2.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Development/ArcaUsTreasuryFund_20200207_N-2_EX-99.K5_11971930_EX-99.K5_Development Agreement.pdf | e917eb721ace4101a21cafb18c530c5449a1814aeee2f29a3a09978ab05ff896 | 2026-11-29 |
| cuad-distributor-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Distributor/ScansourceInc_20190822_10-K_EX-10.39_11793959_EX-10.39_Distributor Agreement.pdf | e73d603d704478a6ded333594741eb009ea3de89cf832114ab624ff3635eb3b5 | 2026-11-29 |
| cuad-distributor-3.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_II/Commercial Contracts (Part II-A)/Distributor/NETGEAR,INC_04_21_2003-EX-10.16-AMENDMENT TO THE DISTRIBUTOR AGREEMENT BETWEEN INGRAM MICRO AND NETGEAR-.pdf | b1ad4c2f07fb2c6a753edcf9c339f9659e0eee2b15aee115f5c9678ee29d9db1 | 2026-11-29 |
| cuad-endorsement-2.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Endorsement/BizzingoInc_20120322_8-K_EX-10.17_7504499_EX-10.17_Endorsement Agreement.pdf | e3bbdb7a34b44ecccb97e2acd20a500f499530ff92f8e50d752740ac3edb3f60 | 2026-11-29 |
| cuad-franchise-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Franchise/SoupmanInc_20150814_8-K_EX-10.1_9230148_EX-10.1_Franchise Agreement3.pdf | ef9e9ec52a71f617e360b3b3210f97eb9bb5da2385461c6f2334ed7044a943af | 2026-11-29 |
| cuad-hosting-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Hosting/PareteumCorp_20081001_8-K_EX-99.1_2654808_EX-99.1_Hosting Agreement.pdf | 72031417b50f6e52fef4056c57923b08f6d643413b5770a838aa9069a717aa47 | 2026-11-29 |
| cuad-ip-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/IP/CerenceInc_20191002_8-K_EX-10.4_11827494_EX-10.4_Intellectual Property Agreement.pdf | 90f601b037396d105278da91ff3db5edc973a673fa87da986327016e5f9a63d6 | 2026-11-29 |
| cuad-license-agreements-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/License_Agreements/XinhuaSportsEntertainmentLtd_20070221_F-1_EX-99.4_645553_EX-99.4_Content License Agreement.pdf | 18bf6bf904264248fc9b98e2ff1ed8fd2bd49133796be6c4584374b294b6a8ed | 2026-11-29 |
| cuad-maintenance-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Maintenance/CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement4.pdf | 0f94e16d4e894aea708da54cb7d133cb77179917fbdcfac66b1601a830e610b0 | 2026-11-29 |
| cuad-manufacturing-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Manufacturing/BellringBrandsInc_20190920_S-1_EX-10.12_11817081_EX-10.12_Manufacturing Agreement2.pdf | c0cc47b84088ef147b795b084b7df61adffe426aff10bc26379303681742460f | 2026-11-29 |
| cuad-marketing-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Marketing/VertexEnergyInc_20200113_8-K_EX-10.1_11943624_EX-10.1_Marketing Agreement.pdf | 499d5177fa01e042ff344a1f9ae3a5f5d700abe9f7efd5beabe5f169755cab08 | 2026-11-29 |
| cuad-outsourcing-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Outsourcing/ImperialGardenResortInc_20161028_DRS (on F-1)_EX-10.13_9963189_EX-10.13_Outsourcing Agreement.pdf | 76fc84de3c64d411971268fda2a5efa607dd26bf80c2ca336922dcd700db712c | 2026-11-29 |
| cuad-reseller-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Reseller/SalesforcecomInc_20171122_10-Q_EX-10.1_10961535_EX-10.1_Reseller Agreement.pdf | e5eac490d8ac0dac0fafd35e0a8872a3f9484e7648a7c93f5548b06cceeccdcd | 2026-11-29 |
| cuad-reseller-2.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Reseller/EhaveInc_20190515_20-F_EX-4.44_11678816_EX-4.44_License Agreement_ Reseller Agreement.pdf | 4ccb55a3acf3506841e0e670fb114aaf6573b70d9d67b3d28c75deab83df0b2f | 2026-11-29 |
| cuad-sponsorship-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Sponsorship/EcoScienceSolutionsInc_20180406_8-K_EX-10.1_11135398_EX-10.1_Sponsorship Agreement.pdf | 952c50ad7875ed86f29dd90104b0dc3d1d1959b642a12ad03926029bff4724cc | 2026-11-29 |
| cuad-sponsorship-2.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Sponsorship/ArcGroupInc_20171211_8-K_EX-10.1_10976103_EX-10.1_Sponsorship Agreement.pdf | 0bc652ae6ab3a7a3c6415671980b954c4acabf5aa5f05e6a298d419160c09508 | 2026-11-29 |
| cuad-transportation-1.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Transportation/PenntexMidstreamPartnersLp_20150416_S-1A_EX-10.4_9042833_EX-10.4_Transportation Agreement.pdf | 2a5f3c4f00225f134976c2ca5a5a1923bb02a679a772a942792c45c77f978047 | 2026-11-29 |
| cuad-transportation-2.pdf | heldout-b | CUAD CUAD_v1/full_contract_pdf/Part_I/Transportation/ZtoExpressCaymanInc_20160930_F-1_EX-10.10_9752871_EX-10.10_Transportation Agreement.pdf | c280c948ce15d74b8134cf46657e00b0ceb89b73bde55e66004f3ac6becf04fe | 2026-11-29 |
| fr-2026-22945.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-12/pdf/2026-22945.pdf | 461edb5b0708b4fd8880ac96ccf4893a3d3cf1daf902896a67eed5a10adbeef0 | 2026-11-29 |
| fr-2026-23030.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-12/pdf/2026-23030.pdf | c96b2ebd69a103428d2cfe10ca0e3db3eab6a8d8af1f003c8e1fc42e15051367 | 2026-11-29 |
| fr-2026-23062.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-12/pdf/2026-23062.pdf | 7e443b1256021a9d13868fa545a9a344c970925b289510e41e66c83221c1bf22 | 2026-11-29 |
| fr-2026-23065.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-12/pdf/2026-23065.pdf | 2dd4e8760fc1454f3d8a3259b8344bbee7512f91a177771a9d3f2431d52120e7 | 2026-11-29 |
| fr-2026-23087.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-13/pdf/2026-23087.pdf | b2cd64463d415186968952429b19139cb7f9bf563f9b805221257cc1d5149828 | 2026-11-29 |
| fr-2026-23199.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-16/pdf/2026-23199.pdf | 12ea6de3dfbaab651ea7b902477a97853c40e92d47fee19fed28472499add07e | 2026-11-29 |
| fr-2026-23380.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-17/pdf/2026-23380.pdf | e3bc14afdcbbc939b932261c0dd6949cc9c92225daf47cda99b0cd4520bf7a0b | 2026-11-29 |
| fr-2026-23382.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-17/pdf/2026-23382.pdf | c3dc4c52345a538ac05ff8e8331804a582270907e014821f895ef94b6877b674 | 2026-11-29 |
| fr-2026-23523.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-19/pdf/2026-23523.pdf | b9ddc71d0175e8566e8d2ab604d7195e7b03b50aca059622a7a0f0bb3479f8f5 | 2026-11-29 |
| fr-2026-23602.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-19/pdf/2026-23602.pdf | cae6992c7f6f57db754633342563c01fb6c41747b04a4350c8f38dd936aee0d4 | 2026-11-29 |
| fr-2026-23655.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-20/pdf/2026-23655.pdf | 6607d23e9c710b4c4bbd080f55c79ab267ad53a1d7ec5e7c48c4bf7ba7d41317 | 2026-11-29 |
| fr-2026-23671.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-20/pdf/2026-23671.pdf | 7cc8dfb21f2be785a00e707fd698a5b5f53919590331ea6a8f09898f6565ceaf | 2026-11-29 |
| fr-2026-23678.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-20/pdf/2026-23678.pdf | 9b8ae5110f424a09e44118f89f54ca3e6561d183ee1e515150c588cdff4ab5c1 | 2026-11-29 |
| fr-2026-23704.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-20/pdf/2026-23704.pdf | 643ac0aa80f8b0560430afe01bf1f8ce4fce1b2a89f72bfe2f63b9dcfb48620b | 2026-11-29 |
| fr-2026-23755.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-23/pdf/2026-23755.pdf | a368c494c9054e1fabc52c25ac1e97b24c39aff1c3279da4cd13b1ab86a28c0e | 2026-11-29 |
| fr-2026-24054.pdf | heldout-b | https://www.govinfo.gov/content/pkg/FR-2026-11-27/pdf/2026-24054.pdf | e7c1afab3f67322588fb02c6865c3e76fc94ca61396fc10cbf0c1cff15ea95fb | 2026-11-29 |
| irs-a-25-06.pdf | heldout-b | https://www.irs.gov/pub/irs-drop/a-25-06.pdf | 8455352425413aeb50fdf53c07326894942cbe2a48cc4ea057c9ac3256cfa181 | 2026-11-29 |
| irs-a-25-08.pdf | heldout-b | https://www.irs.gov/pub/irs-drop/a-25-08.pdf | 62ab78c9659aec3d70cb3297c815801fc91df10bad401661cde5e9e8db3cef03 | 2026-11-29 |
| irs-n-24-02.pdf | heldout-b | https://www.irs.gov/pub/irs-drop/n-24-02.pdf | 4f1e3dde1415ab7d2ecf404faf9750a9e0ab349be160b1cf34253d98c6d36d91 | 2026-11-29 |
| irs-n-24-03.pdf | heldout-b | https://www.irs.gov/pub/irs-drop/n-24-03.pdf | e95fe4c3324c3f473b908a28b7036d66807cadca896fa8e731aec9951517bfe3 | 2026-11-29 |
| irs-n-26-02.pdf | heldout-b | https://www.irs.gov/pub/irs-drop/n-26-02.pdf | 5b3cf75ac589e52e7a65b70bf8000ccc59ba6fa10f3123418958e3d8cf7c9e7c | 2026-11-29 |
| irs-n-26-04.pdf | heldout-b | https://www.irs.gov/pub/irs-drop/n-26-04.pdf | a740381c8b285c7869a9fc1ed60b3bff0b2462d1f14c5d37d8ac74e4d5a3b78c | 2026-11-29 |
| irs-rp-25-10.pdf | heldout-b | https://www.irs.gov/pub/irs-drop/rp-25-10.pdf | 516b3bd7338e2c74715039e96fafa546e7604f20b673c26e68cb85a1267e09e2 | 2026-11-29 |
