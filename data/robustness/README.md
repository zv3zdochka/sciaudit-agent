# Robustness experiment

Eight frozen original claims cover all six articles and include the two minority verdict classes. Each has one paraphrase and one formatting variant. The same agent v2, model, route, effort and retrieval settings processed 8 originals and 16 variants, one run per input. Full traces and a code/input hash manifest are stored alongside the predictions.

Article formatting changes whitespace only. The preparation script verifies every block after whitespace normalization while preserving original `bid`, block order, metadata and table row boundaries. Paraphrases were prepared to preserve the claim's conditions, quantities and direction. Team members confirmed the equivalence of all eight paraphrases. Reviewer IDs are recorded in `manifest.jsonl`.

Reproduce the scores with `python scripts/score_robustness.py`. Agreement and evidence-set stability use exact matches. One run per input cannot isolate formatting effects from model sampling.
