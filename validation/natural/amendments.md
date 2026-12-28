# Natural experiments: amendments

Each amendment is dated, made before the run, and depends on no panel value
(plan.json, `deviations_policy`). The plan itself is not edited.

## A1 (2026-12-01): the freeze record is checked, and the pack hook is bound

Found by the pre-release review of 0.7.0, before any panel was opened:

- **The pack hook had nothing to call.** `natural.pack_kwargs` looks up
  `paneldx.packs.validate_key_kwargs`, which did not exist, so every
  `shipped|domain` and `unsampled|domain` unit would have been recorded as
  skipped. The plan's four kinds (`natural.DOMAIN_PACKS`) also name no shipped
  pack. `paneldx.packs.validate_key_kwargs` now exists and binds each kind to
  the shipped pack whose documented scope covers it (`paneldx.packs.PANEL_KINDS`,
  decided from docs/domain-packs.md, not from any panel): `country_year` and
  `us_county_year` to `geography`, `exchange_ticker` to `finance`,
  `airport_code` to none (recorded as having no pack, as the plan provides).
  `natural.py`'s hook is unchanged.
- **The freeze record was required but not checked.** `natural.check_freeze`
  now refuses a run unless `validation/natural/freeze.json` exists, names the
  release commit, and records the current `natural.code_sha256()` and
  `natural.pack_binding()`. This changes `natural.py`, so the code digest the
  freeze records is taken after this amendment.
