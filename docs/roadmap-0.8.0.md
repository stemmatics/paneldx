# paneldx 0.8.0 roadmap

Status: planned
Starting point: 0.7.0
Publication: Paper 2

0.8.0 asks whether language models can do safely what a person does in 0.6.0
and 0.7.0: judge a disputed lookup, and propose the rules a domain pack would
otherwise need written by hand, measured against what 0.7.0 achieves without
them. This page is an outline, not a specification; each item is
preregistered before it is built.

## Planned

- **An LLM dispute judge.** When a lookup and the panel disagree, decide
  whether the disagreement is a mislinked ID or a difference in definitions.
- **LLM-proposed rules.** Candidate invariants, counters and orderings for a
  panel, proposed by a model.
- **A fine-tuned open model** (Qwen3.5-2B), so the above can run locally and be
  reproduced.
- **Prevalence study, part B**, completing part A of 0.7.0.
- **A held-out split of its own**, registered before any model sees it.

## Not planned here

The monitor, integrations and the workspace app come in later versions.
