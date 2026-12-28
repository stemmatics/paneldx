# Labelling instructions: does a dataset's ID column keep naming the same thing?

Thank you for labelling. Please read all of this before opening the
spreadsheet. It takes about ten minutes.

## What you are doing

Each row of your spreadsheet describes one public dataset that follows units
(countries, counties, companies, schools, products...) over time. Every
dataset has an **ID column**: the code or name that is supposed to identify
one unit in every period.

Sometimes that is not true. A code is reused for a different unit, two units
are merged under one code, a unit is split, or the codes are renumbered
partway through. Your job is to check, from the publisher's documentation
and from the official register or code list behind the IDs, whether the ID
column of each dataset keeps naming the same unit over the dataset's period.

A second, smaller part (sheet **Leakage rows**) asks a different question
about prediction targets. It is explained at the end. Do it only after the
key rows, and only if you have time.

## Rules that keep the labels independent

These rules matter more than speed. Your labels are used as an independent
reference, and they are worth nothing if any of these is broken.

1. **Work alone.** Do not discuss rows with the other labeller, or with
   anyone else, until you have both returned your sheets. If something in
   these instructions is unclear, ask the coordinator. The coordinator
   answers both labellers in writing with the same answer.
2. **No AI tools.** Do not use ChatGPT, Claude, Gemini, Copilot, Perplexity
   or any other AI assistant, and do not rely on AI-written answers at the top
   of search results. Read the primary pages yourself: the dataset's page,
   the publisher's documentation, the issuer's register or code list. Ordinary
   web search to find those pages is fine.
3. **Do not look for earlier results.** Some software has already looked at
   these datasets, and earlier labels exist. Do not try to find them. Do not
   open the paneldx repository, its papers, reports or results, and do not
   search for any of them. If you come across them by accident, tell the
   coordinator which rows were affected and carry on.
4. **Labels are final.** Once you move to the next row, do not go back and
   change a label. If you later realise something important, write it in the
   `notes` column of the later row instead.

## What each row gives you

| Column | Meaning |
|---|---|
| `row_id`, `block` | The row's ID and its block of 20 rows. |
| `title`, `url` | The dataset and its public page. Start here. |
| `publisher_api` | A machine-readable page for the same dataset, if there is one. Often it holds the fuller description. |
| `file_in_dataset` | Which file of the dataset was used, when the dataset has several. |
| `id_column` | The ID column. "A + B" means the ID is the combination of columns A and B. |
| `time_column` | The column that gives the period. |
| `periods_note` | How the periods below were put in time order, and any caveat. |
| `id_1` .. `id_5` | Five IDs drawn at random from the dataset. Each is shown as `ID  (first period .. last period; number of periods)`. For a combined ID the parts are joined by " \| ". |

The sheet **Column notes** lists the dataset's columns with any description
the publisher gave, by `row_id`.

## The protocol (follow it exactly, for every key row)

1. Read the publisher's documentation of the dataset and of the ID column:
   what entity it names, who issues it, and whether codes are documented as
   reused, recoded or reassigned over the file's period.
2. Look up the five listed IDs. For each, check in the issuer's documentation
   or register that the ID names the same entity in its first and last period
   in the file. Record what was checked and where.
3. Check whether the issuer documents a merge, split or recode inside the
   file's period that the ID column would carry.
4. Label:
   - `broken` for a documented reuse, recode or reassignment inside the
     period, or a looked-up ID that is a different entity in two periods;
   - `not broken` when the documentation defines a stable identifier and all
     five look-ups agree;
   - otherwise `cannot tell`.
5. Write one sentence of evidence per label.

## How to fill in a row

| Column | What to write |
|---|---|
| `label` | `broken`, `not broken` or `cannot tell` (drop-down). |
| `evidence` | One sentence: what settles the label, naming the document or register. |
| `sources_checked` | The URLs you actually relied on, separated by spaces. |
| `ids_lookup_possible` | `yes` if these IDs can be looked up in a public register or code list, else `no`. |
| `minutes` | Roughly how long the row took, in minutes. |
| `notes` | Anything else: a page that would not load, a doubt, an accidental look at earlier results. |

## Practical guidance

- **Budget:** about five look-ups per row, and roughly 10 to 20 minutes. If
  the documentation cannot be reached or does not settle the question, the
  label is `cannot tell`. Do not guess, and do not spend an hour on one row.
- **"Inside the period"** means between the dataset's first and last period.
  A recode before or after the data does not count.
- **Documented stability is not enough on its own.** `not broken` needs both
  a stable definition and all five look-ups agreeing. If you could check only
  three of the five IDs, the label is `cannot tell`, and the reason goes in
  `notes`.
- **The listed periods** come from the file. If a `periods_note` says the
  order could not be established, judge over the period the dataset's page
  states, and say so in `notes`.
- Two invented examples, not from your sheet:
  - An ID column of ISO 3166 country codes, documented as ISO 3166-1
    alpha-3, in a file from 2005 to 2015. The five listed codes name the
    same countries throughout in the ISO register, and none was reassigned
    in that span. Label: `not broken`.
  - A column of school IDs in a file from 2008 to 2018. The education
    department's documentation says that IDs of closed schools are given to
    new schools, and one listed ID belongs to a school that closed in 2012
    and to a different school that opened in 2014. Label: `broken`.

## Blocks and pace

Work through the rows **in order, block by block**. Each block of 20 rows is a
random cross-section of the whole sheet. If you cannot finish everything,
stop at the end of a block: completed blocks can be used and a half-finished
block cannot. Please tell the coordinator after each block or two, so that the
two labellers stay roughly level.

## Leakage rows (second sheet, after the key rows)

Each row names a prediction **target** column and five other columns. Read the
publisher's definition of the target and of the five listed columns, then
label:

- `leak` if a listed column is computed from the target or recorded after it
  is known (a total that includes it, a later measurement, an outcome code);
- `legitimate` if every listed column is documented as known before the
  target and not computed from it;
- otherwise `cannot tell`.

Then write one sentence of evidence. There is no `ids_lookup_possible` on
these rows.

## Returning your work

Save the spreadsheet with your labeller number in the file name and send it
to the coordinator. If you use the CSV files instead, return both. Keep a
copy.
