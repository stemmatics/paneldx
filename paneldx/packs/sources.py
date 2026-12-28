"""The literature the packs rest on, cited once and reused by the rules."""

from __future__ import annotations

from .rules import Source

HAGGER_JOHNSON_2015 = Source(
    "Hagger-Johnson G, Harron K, Gonzalez-Izquierdo A, et al. Identifying possible false "
    "matches in anonymized hospital administrative data without patient identifiers. "
    "Health Serv Res. 2015;50(4):1162-1178 (six implausible scenarios, including "
    "re-admission after death and simultaneous admissions; 0.1% of 507,778 infants)",
    "https://doi.org/10.1111/1475-6773.12272",
)
FINNEY_2011 = Source(
    "Finney JM, Walker AS, Peto TEA, Wyllie DH. An efficient record linkage scheme using "
    "graphical analysis for identifier error detection. BMC Med Inform Decis Mak. 2011;11:7",
    "https://doi.org/10.1186/1472-6947-11-7",
)
DEFINITIONAL = Source(
    "Definitional: follows from what the quantity is, not from an empirical source",
    note="its natural violation rate on real data still has to be measured",
)

CASTRO_CASTRO_2021 = Source(
    "Castro-Castro MJ, Sanchez-Navarro L. Estimation of change limits (deltacheck) in "
    "clinical laboratory. Adv Lab Med. 2021;2(3):417-423, Tables 1-2: 5th and 95th "
    "percentiles of the relative change between consecutive scheduled inpatient results "
    "within one year (Bellvitge University Hospital, 2018)",
    "https://doi.org/10.1515/almed-2020-0114",
    "p5/p95 limits are broken by 10% of consecutive results on the source population by "
    "construction; that is the rule's stated expected rate",
)
IIZUKA_1982 = Source(
    "Iizuka Y, Kume H, Kitamura M. Multivariate delta check method for detecting specimen "
    "mix-up. Clin Chem. 1982;28(11):2244-2248",
    "https://doi.org/10.1093/clinchem/28.11.2244",
)
LADENSON_1975 = Source(
    "Ladenson JH. Patients as their own controls: use of the computer to identify "
    "'laboratory error'. Clin Chem. 1975;21(11):1648-1653",
    "https://doi.org/10.1093/clinchem/21.11.1648",
)
NOSANCHUK_1974 = Source(
    "Nosanchuk JS, Gottmann AW. CUMS and delta checks. A systematic approach to quality "
    "control. Am J Clin Pathol. 1974;62(5):707-712",
    "https://doi.org/10.1093/ajcp/62.5.707",
)
OVENS_2012 = Source(
    "Ovens K, Naugler C. How useful are delta checks in the 21st century? A "
    "stochastic-dynamic model of specimen mix-up and detection. J Pathol Inform. 2012;3:5",
    "https://doi.org/10.4103/2153-3539.93402",
)

JARMIN_MIRANDA_2002 = Source(
    "Jarmin RS, Miranda J. The Longitudinal Business Database. U.S. Census Bureau, Center "
    "for Economic Studies Working Paper CES-WP-02-17, 2002 (identifiers in the Business "
    "Register change, so longitudinal links have to be rebuilt)",
)
SEC_CIK = Source(
    "U.S. Securities and Exchange Commission, EDGAR: the Central Index Key identifies a "
    "filer and is not reassigned",
    note="a merger or reorganisation can put a security under a new filer",
)
CRSP_IDS = Source(
    "Center for Research in Security Prices, US Stock Databases Data Descriptions Guide: "
    "PERMNO and PERMCO are permanent identifiers that are never reassigned, unlike tickers "
    "and CUSIPs",
)
COMPUSTAT_GVKEY = Source(
    "S&P Global Market Intelligence, Compustat data guide: GVKEY is the permanent "
    "company identifier",
)
