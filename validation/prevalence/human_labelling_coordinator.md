# Coordinating the human labelling (prevalence half A, amendment A2)

For the person running the labelling. The design, the analyses and the way the
result is used are fixed in `validation/prevalence/deviations_A.md`, A2.
Nothing here changes them.

## Who labels

- Recruit **two people** who can read statistical and administrative
  documentation, for example graduate students or research assistants in
  statistics, economics, epidemiology or data science.
- **Not you.** You have read the AI labels and the findings, so you are not
  blind. Exclude anyone else who has read the findings, the labels, the
  deviations file or the paper.
- Record each labeller's name, background, how they were recruited, whether
  they were paid, and the dates they started and finished. Keep this record
  privately. Ask now whether they agree to be named in the paper.

## What to send, and what never to send

- **Send each labeller:**
  - `packet/INSTRUCTIONS.md`;
  - their own `packet/labeller_<n>.xlsx`, or the two CSV files plus
    `column_notes.csv` if they have no Excel.
- **Never send:**
  - anything from `coordinator/`;
  - any file from the paneldx repository's `validation/` folder;
  - the paper or its drafts.
- Do not tell them what the earlier labels or verdicts were, or how many
  datasets were found broken.

## While they work

- Answer questions in writing, and send the same answer to both labellers.
  Keep a log of the questions and answers.
- Ask for a progress note every block or two (20 rows each), and keep the two
  roughly level.
- **Effort.** Expect 10 to 20 minutes per key row. All 173 key rows come to
  about 30 to 60 hours per person; the 28 leakage rows add about 5 to 10.
- **Minimums** (A2, section 5):
  - 3 complete blocks (60 rows) each makes a human audit;
  - all 173 key rows make the paper's human-labelled estimate.
- If a labeller reports seeing earlier results by accident, note the affected
  rows in the log.

## Ordering against the release

0.7.0 was released on 2026-12-28, before the labelling. `labels.csv` and
`audit_labels.csv` were not published, but the findings, the per-dataset
verdicts and the reviewers' disagreements are public. The labellers are told
not to look. Ask each of them to confirm in writing that they have not, and
finish the labelling before the paper circulates.

## After both have returned

    python -m scripts.prevalence.human_labelling score \
        --packet <this folder> \
        --labeller 1=<returned file 1> --labeller 2=<returned file 2> \
        --out <this folder>/scoring

A labeller who returned the two CSV files instead of the workbook gets two
flags, one per file (`--labeller 1=<key rows csv> --labeller 1=<leakage rows
csv>`); the files are merged, and a row in both stops the scoring.

1. This writes `scoring/disagreements.csv`: every row where the two coded
   labels differ, with both labels and their evidence.
2. Hold one meeting with both labellers. For those rows only, they read each
   other's label and evidence, then fill `consensus_label` and
   `consensus_evidence`. A row they cannot agree on stays empty and counts as
   `cannot tell`.
3. Score again with the adjudicated sheet:

       python -m scripts.prevalence.human_labelling score ... \
           --consensus <this folder>/scoring/disagreements.csv

   The file's `analysis.status` says what the return may be used for (A2
   section 5): `pilot` (fewer than 3 complete blocks of key rows by both:
   agreement only, and the file holds no estimate), `audit` (at least 3) or
   `full` (all 173 key rows).
4. Copy the returned sheets (renamed by labeller number, with no names in the
   files), the consensus sheet, `coordinator/key.json`, `manifest.json` and
   `scoring/human_labels_score.json` to
   `validation/results/prevalence/half_a/v0.7.0/amendment_a2/`. Commit them
   with a note of the dates and the number of complete blocks.
