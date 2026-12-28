# Threshold sensitivity on Kaggle

The plan is `validation/results/experiments/sensitivity/plan.md` (and
`plan.json`). 598 development cases x 119 configurations = 71,162 units, dealt
round-robin to **15 shards** of 4,744 or 4,745 units each, 4 workers per
shard. Run them as three waves of five kernels (Kaggle allows five at once).
The smoke run puts the study at about 170 to 260 vCPU-hours on Kaggle, so 11
to 17 vCPU-hours, roughly 3 to 7 hours, a shard; see plan.md, "Cost and
shards".

All commands run from the repository root, with the repository's virtual
environment, at the commit that holds the plan and the harness. Everything
they produce goes under `$WORK`, outside the repository:

```sh
WORK=~/paneldx-kaggle/sensitivity
mkdir -p $WORK
```

## 1. The code dataset

```sh
COMMIT=$(git rev-parse --short HEAD)
mkdir -p $WORK/upload/code
git archive --format=zip -o $WORK/upload/code/paneldx-code-$COMMIT.zip HEAD
kaggle datasets init -p $WORK/upload/code
# edit $WORK/upload/code/dataset-metadata.json: "id": "<user>/paneldx-code-<COMMIT>", title likewise
kaggle datasets create -p $WORK/upload/code
```

Kaggle may unpack the zip; the launcher finds either the zip or the unpacked
tree.

## 2. The data bundle

The 13 development and calibration panels and a `bundle.json` of their
SHA-256s. Each is checked against the manifest when copied and again before
any case runs.

```sh
PYTHONPATH=. python -m validation.harness.sensitivity --bundle $WORK/upload/bundle \
    --data-dir tests/validation/data
kaggle datasets init -p $WORK/upload/bundle
# edit $WORK/upload/bundle/dataset-metadata.json: "id": "<user>/paneldx-sensitivity-bundle"
kaggle datasets create -p $WORK/upload/bundle
```

About 5 MB. No held-out, locked or external panel is in it.

## 3. The kernels

```sh
PYTHONPATH=. python -m scripts.make_sensitivity_kernels --user <user> \
    --code-dataset <user>/paneldx-code-$COMMIT \
    --data-dataset <user>/paneldx-sensitivity-bundle \
    --shards 15 --workers 4 --out $WORK/kernels
# wave 1
for K in 1 2 3 4 5; do kaggle kernels push -p $WORK/kernels/shard-$K-of-15; done
# wave 2, once wave 1 has finished
for K in 6 7 8 9 10; do kaggle kernels push -p $WORK/kernels/shard-$K-of-15; done
# wave 3, once wave 2 has finished
for K in 11 12 13 14 15; do kaggle kernels push -p $WORK/kernels/shard-$K-of-15; done
```

Each kernel is private, has no internet and no GPU, and runs

```sh
python -m validation.harness.sensitivity --shard K/15 \
    --data-dir <bundle> --out /kaggle/working/sensitivity --workers 4
```

writing `/kaggle/working/sensitivity/shards/shard-KK-of-15.json.gz`.

## 4. Merge

```sh
for K in $(seq 1 15); do
  kaggle kernels output <user>/paneldx-sensitivity-shard-$K-of-15 -p $WORK/outputs/$K
done
mkdir -p $WORK/outputs/shards
cp $WORK/outputs/*/sensitivity/shards/*.json.gz $WORK/outputs/shards/
PYTHONPATH=. python -m validation.harness.sensitivity --merge \
    --shards-dir $WORK/outputs/shards \
    --out validation/results/experiments/sensitivity/run
```

The merge refuses shards from another plan, another code tree or another
shard count, and any missing or duplicated unit. It writes `results.csv`,
`summary.md`, `thresholds.json`, `excluded.json`, `registry_notes.json`,
`units.csv.gz` and `run.json`.

If a shard dies, rerun just that kernel: units are deterministic, so a rerun
shard merges with the others as long as the code is the same.
