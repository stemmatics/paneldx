# Natural experiments: every case and control (shipped|none)

| entry | group | kind | panel | IDs | truth | named | caught | queued at change |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cow-365-ussr-1991 | cases | territorial | cow_nmc | 365 | split | no | no | no |
| cow-345-yugoslavia-1992-2008 | cases | territorial | cow_nmc | 345 | split | no | no | no |
| cow-530-ethiopia-1993 | cases | territorial | cow_nmc | 530 | split | no | no | no |
| cow-625-sudan-2011 | cases | territorial | cow_nmc | 625 | split | no | no | no |
| cow-770-pakistan-1971 | cases | territorial | cow_nmc | 770 | split | no | no | yes |
| cow-816-vietnam-1975 | cases | territorial | cow_nmc | 816 | merge | no | no | no |
| cow-820-malaysia-1963-1965 | cases | territorial | cow_nmc | 820 | merge_and_split | no | no | no |
| cow-651-egypt-uar-1958-1961 | cases | territorial | cow_nmc | 651 | merge_and_split | no | no | no |
| cow-510-tanzania-1964 | cases | territorial | cow_nmc | 510 | merge | no | no | no |
| cow-471-cameroon-1961 | cases | territorial | cow_nmc | 471 | merge | no | no | no |
| cow-260-255-germany-1990 | cases | territorial | cow_nmc | 260, 255 | recode | no | no | no |
| cow-678-679-yemen-1990 | cases | territorial | cow_nmc | 678, 679 | recode | no | no | no |
| cow-315-czechoslovakia-1993 | cases | territorial | cow_nmc | 315, 316, 317 | recode | no | no | no |
| qcew-08013-boulder-2001 | cases | county_fips | qcew_county | 08013 | split | no | no | no |
| qcew-08001-adams-2001 | cases | county_fips | qcew_county | 08001 | split | no | no | no |
| qcew-51005-alleghany-2001 | cases | county_fips | qcew_county | 51005 | merge | no | no | no |
| qcew-51083-halifax-1995 | cases | county_fips | qcew_county | 51083 | merge | no | no | no |
| qcew-51019-bedford-2013 | cases | county_fips | qcew_county | 51019 | merge | no | no | no |
| qcew-02290-yukon-koyukuk-1990 | cases | county_fips | qcew_county | 02290 | split | no | no | no |
| qcew-02195-petersburg-2013 | cases | county_fips | qcew_county | 02195 | merge_and_split | no | no | no |
| qcew-02198-pow-hyder-2013 | cases | county_fips | qcew_county | 02198 | merge | no | no | no |
| qcew-72054-florida-pr-1998 | cases | county_fips | qcew_county | 72054 | merge | no | no | no |
| qcew-shannon-oglala-lakota-2015 | cases | county_fips | qcew_county | 46113, 46102 | recode | no | no | no |
| qcew-wade-hampton-kusilvak-2015 | cases | county_fips | qcew_county | 02270, 02158 | recode | no | no | no |
| qcew-valdez-cordova-2019 | cases | county_fips | qcew_county | 02261, 02063, 02066 | recode | no | no | no |
| qcew-skagway-hoonah-angoon-2007 | cases | county_fips | qcew_county | 02232, 02230, 02105 | recode | no | no | no |
| finra-S-sprint-sentinelone | cases | ticker_recycle | finra_monthly | S | recycle | no | no | no |
| finra-META-roundhill-meta | cases | ticker_recycle | finra_monthly | META | recycle | no | no | no |
| asa-DEN-stapleton-dia-1995 | cases | register_code_reuse | asa_airports | DEN | recycle | no | no | no |
| asa-AUS-mueller-bergstrom-1999 | cases | register_code_reuse | asa_airports | AUS | recycle | no | no | no |
| cow-690-kuwait-1990 | controls | shock | cow_nmc | 690 | shock | no | no | yes |
| cow-517-rwanda-1994 | controls | shock | cow_nmc | 517 | shock | no | no | no |
| cow-811-cambodia-1975 | controls | shock | cow_nmc | 811 | shock | no | no | no |
| cow-652-syria-gap-1958-1961 | controls | gap | cow_nmc | 652 | gap | no | no | no |
| cow-490-zaire-drc-1997 | controls | rename | cow_nmc | 490 | rename | no | no | no |
| cow-775-burma-myanmar-1989 | controls | rename | cow_nmc | 775 | rename | no | no | no |
| qcew-22071-orleans-katrina-2005 | controls | shock | qcew_county | 22071 | shock | no | no | no |
| qcew-22087-st-bernard-katrina-2005 | controls | shock | qcew_county | 22087 | shock | no | no | no |
| qcew-22059-lasalle-parish-2011 | controls | rename | qcew_county | 22059 | rename | no | no | no |
| qcew-connecticut-planning-regions-2024 | controls | recode_group | qcew_county | 09001, 09003, 09005, 09007, 09009, 09011, 09013, 09015, 09110, 09120, 09130, 09140, 09150, 09160, 09170, 09180, 09190 | recode_group | no | no | no |
| finra-AAPL-split-2020 | controls | shock | finra_monthly | AAPL | shock | no | no | no |
| finra-TSLA-splits-2020-2022 | controls | shock | finra_monthly | TSLA | shock | yes | no | no |
| finra-NVDA-splits-2021-2024 | controls | shock | finra_monthly | NVDA | shock | no | no | no |
| finra-AMZN-split-2022 | controls | shock | finra_monthly | AMZN | shock | no | no | no |
| finra-GOOGL-GOOG-split-2022 | controls | shock | finra_monthly | GOOGL, GOOG | shock | yes | no | no |
| finra-SQ-square-block-2021 | controls | rename | finra_monthly | SQ | rename | yes | no | no |
| finra-FB-facebook-meta-name-2021 | controls | rename | finra_monthly | FB | rename | yes | no | no |
| asa-DCA-reagan-1998 | controls | rename | asa_airports | DCA | rename | no | no | no |
