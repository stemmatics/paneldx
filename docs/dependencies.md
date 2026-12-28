# Dependencies

Every direct dependency is listed here with the licence it ships under and the
reason `paneldx` needs it. A dependency is added because an implemented method
requires it, never to round out a feature list.

## Runtime, always installed

| Package | Licence | Why |
|---|---|---|
| `numpy` | BSD-3-Clause | Array arithmetic behind the invariance, monotonicity and shuffle calculations. |
| `pandas` | BSD-3-Clause | The panel itself: grouping by entity and period, and every input reader. |

Nothing else. `paneldx` is run *before* a modelling stack is chosen, so the base
install must not commit the user to one.

## Optional extras

Install only what you need. Reading a format whose extra is missing stops with
the install command; `import paneldx` never fails because an extra is absent.

| Extra | Package | Licence | Why |
|---|---|---|---|
| `excel` | `openpyxl` | MIT | Reading `.xlsx` panels from the CLI. |
| `parquet` | `pyarrow` | Apache-2.0 | Reading Parquet and Feather panels from the CLI. |
| `ml` | `scikit-learn` | BSD-3-Clause | The non-linear leakage screen (`nonlinear_leakage`, `audit(nonlinear=True)`, `paneldx audit --nonlinear`), which fits gradient-boosted trees. Nothing else uses it, and the base install never imports it. |
| `full` | all of the above | | Convenience. |

`scikit-learn` pulls in `scipy`, `joblib`, `threadpoolctl` and `narwhals`.
Those are transitive and are not declared here.

An `econometrics` extra for `linearmodels` was declared and then removed before
release. It existed for Hausman and Mundlak panel-model tests, which
`linearmodels` and R's `plm` already implement, and which say nothing about
whether an entity key is correct. A dependency is added when a method here
needs it.

## Why the Python floor is 3.11

`scikit-learn` 1.9 requires Python 3.11. Supporting an older interpreter would
mean installing an older scikit-learn there, so the same panel could get a
different answer depending on which Python it ran under. One supported stack is
worth more than a wider compatibility claim.

## Where the versions come from

`pyproject.toml` carries bounded compatible ranges, so a user can install
alongside other packages. `validation/requirements.txt` pins exact versions, so
a recorded result names the stack that produced it.

The lower bounds are not aspirational: the `lower-bounds` CI job installs the
declared floors on the declared minimum interpreter and runs the suite against
them. If that job fails, the bound is wrong and gets raised — the job is not
deleted.

The `base-install` job installs the package with no extras, with each extra
separately, and with `full`, then imports it and runs the CLI. A stray
top-level import of an optional package fails there rather than for a user.
