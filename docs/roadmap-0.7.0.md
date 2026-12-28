# paneldx 0.7.0 roadmap

Status: closed; delivered in 0.7.0, frozen at 8a92e01 (what shipped and every
study's result are in `CHANGELOG.md`; the shape-aware lookup rule was dropped)
Starting point: 0.6.0
Publication: Paper 1

0.7.0 uses no language models. Its aim is that a user can rely on anchor
lookups without being a statistician, and that the tool declares more of what
a user knows about their kind of panel. Nothing here starts until 0.6.0 has
shipped, and each item is preregistered in the protocol before it is built or
measured, as in 0.6.0. This page is an outline, not a specification.

## Why these items

The 0.6.0 locked final test (protocol 3.33.1) left two lessons:

- **The anchor's error bounds are only as good as the stated source error.** Two
  of three official sources disagreed with a correct key more often than their
  documentation suggested (UN population against the World Bank 7.8%, stated 5%;
  against the IMF 21%, stated 10%). The guide now tells users to measure e;
  0.7.0 should make the tool enforce it.
- **The file alone cannot see damage present from the first period** (3.20 to
  3.26), and declared invariants and counters are what turn "cannot tell" into
  an answer. Most users never declare any.

## Planned

- **Curated domain packs.** Invariants, counters and orderings declared
  automatically for common panel types: hospital and patient records,
  laboratory results, finance (including recycled tickers), geography (lists
  of code changes), education and HR.
- **Source cards.** A record of a lookup source: what it is, the lookup rule,
  and its error *measured* on a trusted sample, with the upper confidence
  bound. A stated source error below the card's measured bound is refused.
- **A shape-aware lookup rule.** A lookup rule that takes the shape of the
  panel and its source into account. The 3.33.1 run showed why: against a
  source with different definitions, the World Bank panel's disputes recurred
  for the same economies year after year (C1).
- **A natural-experiments study.** Real, documented ID breaks (re-numberings,
  code changes, mergers recorded by the issuer) as ground truth that no
  corruption procedure wrote.
- **Prevalence study, part A.** How often entity keys are broken in panels
  people actually use.
- **A locked test on `held_out_3`.** A third held-out split, registered before
  anything is run on it, run once, published as found.

## Carried over from 0.6.0, not yet scheduled

These were deferred by name under protocol 3.27.0 and are not started. Each
needs its own preregistration before it is built.

- Workstream B, the future-information detector.
- Workstream B2, non-linear target reconstruction, and ranking which feature
  carries a leak (with a null for each ranking method).
- Workstream C, datasets from other domains beyond the one customer-shaped
  panel. Eleven of the thirteen development panels are balanced academic
  panels; the one customer-shaped panel is where every 0.6.0 method fails. The
  domain packs and `held_out_3` are the planned answer.
- An exit/re-entry split detector conditioned on the arriving population
  (3.30.1), and a stored trusted-baseline reference (3.16.0 admits it; nothing
  stores one).
- A key-discovery search-bias correction at a feasible cost (200 full
  searches per panel was up to fifty hours).
- The conditional-dynamics approach to day-one damage (3.26.1).

## Not planned here

Language models are 0.8.0 work ([roadmap-0.8.0.md](roadmap-0.8.0.md)).
Hausman and Mundlak panel-model diagnostics were cut in 0.6.0 and are not
coming back; `linearmodels` and R's `plm` implement them.
