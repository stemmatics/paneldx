# Files of this folder that are not published

Decided at the release of 0.7.0 (2026-12-28), as plan rule 6.5 asks. The
verification queue copies up to five IDs per dataset from the public source
files, and in a few datasets the ID is a person's name. The two label files
copy the same IDs or quote them as evidence. All three are kept by the
maintainer and are available to reviewers and editors on request.

| File | Rows | SHA-256 |
|---|---|---|
| `queue.csv` | 201 | `a8b89cbc7c9dfa39d7637b2dd5eecbc4f9055112a687fd843af392e0efdba81b` |
| `labels.csv` | 201 | `f74d096160ec609d7acb61cc45afd705fe05fc921440b102a72d526c98540033` |
| `audit_labels.csv` | 40 | `c73c7a8b1131dd71371fbde06605ad601225fd4836a08164825b0220968199e0` |

What is published here: the verdict of each queue position (`strata.json`),
the positions drawn for the audit, the agreement of the two reviewers, and
every estimate with its counts of labels by verdict.

Without the three files, `scripts.prevalence.verification estimate` and
`agree`, and the `make` and `score` steps of `scripts.prevalence.human_labelling`,
cannot be re-run, and the tests that read them are skipped. The point
estimates can still be recomputed by hand from the counts in `estimate.json`.
