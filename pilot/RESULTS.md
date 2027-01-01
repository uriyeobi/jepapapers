# Results rulebook (jepa-results/4)

Readers record what a paper measured. Do **not** open `pilot/results.py`; only this rulebook is needed.
Readers never choose a side.

## What to write

One JSON object per line, one line per assigned paper:

`{"paper": "2612.06223", "data": ["Image", "Video"], "results": [ ... ], "skipped": "one sentence: which topics had nothing usable, and why"}`

`data` lists every kind of data the model reads or predicts: `Image`, `Video`, `Audio`, `Text`, `3D`, `Time series`, `Structured` (tables, graphs, molecules, numerical states), `Other`. Use `["Theory / no data"]` when there is none.

`results` holds zero or more records. A topic may appear more than once when the paper ran more than one experiment for it. Mark exactly one record per topic as the main result (`"main": true`); the others use `"main": false`. Topic counts still use one result per paper: the main one. Choose the main result by the rules below. Every record has:

- `topic`: one of the topics below.
- `main`: true or false. Exactly one main record per topic that has any record.
- `setup`: at most 40 words: what was tested, on what, and against what. Do **not** include the outcome, the scores, or which side won.
- `finding`: at most 35 plain words saying what was measured and what happened. Name what was compared. Include numbers only if they are in the record.
- `setting`: at most 25 words: model, data, test, number of runs if stated.
- `quote`: 20 to 420 characters copied exactly from the paper, supporting the finding. Prefer a sentence over a table row.
- `quote2` (optional): a second 20 to 420 character exact quote when both sides of a table comparison cannot fit in one quote.
- `where`: section and table or figure, for example `§4.2, Table 3`.
- `measure`: what the numbers are, for example `top-1 accuracy (%)`.
- `higher_is_better`: true or false. For `prediction-planning` this describes planning success, not the prediction number. Lower prediction error is recorded with `prediction_is`: `error`.
- `own_method`: true when the authors are testing their own new method.
- the fields for its shape, below.

Write every number as a string, exactly as printed: `"0.940"`, `"81.6"`. Leave out `%` and `±`.
Every number must appear in the paper's text. If a figure has no printed numbers, skip it.

**Which result to mark as main when a paper has several for one topic**, in this order:

1. A matched control: the authors ran both sides themselves with the same data, size and training, and changed only what the topic asks about. This beats a headline comparison with somebody else's published number.
2. The one the abstract stresses.
3. The first table that fits.

Prefer an average over a single task, a multi-seed mean over a best-of-N run, and the largest test over small ones.

## Topics and shapes

### Shape `compare`: JEPA against something else, on the same test

Extra fields: `jepa`, `other` (the two scores), `other_name`, `other_kind`, `wins`, `ties`, `total`, `same_test`, `same_training`, `add_on`.

- `wins`, `ties` and `total` are whole numbers: over the tasks or tests in that same table, on how many does JEPA score better, on how many is it level, out of how many. A tie is an equal score, or one inside the paper's own stated error band. Use `total` 1 when there is only one test.
- `jepa` and `other` come from the average row if one is printed. With two or more tests and no average, write null for both and let the counts speak.
- `same_test` is `yes` when both scores are for the same task, data and measure; for costs, also the same hardware. `no` when the paper shows they are not, `unclear` when it does not say.
- `same_training` is `yes` when both had the same training data and a similar size or compute, `no` when the paper shows they did not, `unclear` when it does not say.
- `add_on` is true when JEPA is a part added to another model, such as an extra loss on a language model, and the other side is that model without it.
- `jepa` is the paper's main JEPA. `other` is the strongest competitor of the kind the topic asks for. **Another JEPA, or a version of the authors' own JEPA, is never the competitor.**

Topics:

- `pixels`: against a method trained to rebuild or generate the input itself (pixels, tokens, signals). `other_kind`: `reconstruction`. Skip it when the JEPA side also rebuilds the input, because then both sides do.
- `language-models`: against an LLM, a vision-language model or a vision-language-action model that is **not** itself built on JEPA. `other_kind`: `LLM`, `VLM` or `VLA`.
- `supervised`: against an ordinary supervised baseline trained on labeled data, when the test is not a low-data test. `other_kind`: `supervised`.
- `less-data`: any comparison made **with few labels, few demonstrations or little training data**, against any other method. Only when the paper itself presents it as a low-data test, and count `wins` over the low-data rows alone. `other_kind`: `reconstruction`, `contrastive`, `supervised`, `LLM`, `VLM`, `VLA` or `other`.
- `less-compute`: measured training or running cost (time, memory, energy, operations) against another method doing the same job. Not parameter counts alone, and not 0 against 0. `higher_is_better` is false for a cost and true for a speed. `other_kind` as for `less-data`. One more field, `quality`: how good JEPA's results were at that cost, `better`, `similar`, `worse` or `unknown`. If the paper prints only a relative percentage, such as "6.8% overhead" or "17% more compute", set `jepa` and `other` to null and add `relative_pct` (the printed number, such as `"6.8"`) and `relative_dir` (`"slower_or_more"` or `"faster_or_less"`).

### Shape `series`: the same thing measured at several levels

Extra fields: `varied`, `levels`: a list of `{"at": "...", "score": "..."}` from smallest to largest.

- `at` is the level as a plain number written out, with its unit in `varied`: `"at": "86"`, `"varied": "encoder size (million parameters)"`. If the paper gives only names such as ViT-S, ViT-B, ViT-L, use the names.
- Give every level the paper reports, not a selection. At least two; `scale` needs three.
- A series must be one model family on one test. Do not join numbers from different tables.

Topics:

- `scale`: a JEPA with more parameters, more training data or longer training. Change one thing at a time; if the paper has several, use model size first, then data.
- `long-plans`: prediction error, or planning success, as the number of steps ahead grows. Add `horizon_kind`: `"lookahead"` when the paper varies how many steps the model predicts, or `"goal_distance"` when it varies how far away the goal is. Add `beats_persistence`: `"yes"`, `"no"`, `"mixed"`, or `"not_reported"`, for whether JEPA beat simply assuming nothing changes, when the paper prints that comparison.

### Shape `physics`: possible against impossible events

Topic `physics`. Extra fields: `score`, `chance`, `control`, `control_name`. For a violation-of-expectation test that prints only a p-value and no score, set `score` to null and give `p_value` and `p_direction` (`"above"` or `"near"`).

- Only for tests that ask whether a model can tell physically possible or expected events from impossible or unexpected ones. Reading out mass, speed or position does not count.
- `chance` is the score from guessing, if the paper states it, otherwise null.
- `control` is the best score from something that should not know physics: an untrained copy, a motion or pixel-change detector, shuffled data. Null if there is none.
- At least one of `chance`, `control`, or a printed `p_value` must be given. Otherwise skip the topic.

### Shape `planning`: does lower prediction error mean better planning?

Topic `prediction-planning`. Extra fields: `prediction_is`, and either `pairs` or `correlation`.

- `prediction_is`: `error` when a lower prediction number is better, `quality` when a higher one is (cosine similarity, or a correlation with minus the error).
- `pairs`: a list of `{"name": "...", "prediction": "...", "success": "..."}`, one for every model or setting the paper compares, at least three, not only the best.
- `correlation`: when the paper reports one between the prediction number and success, with the sign as printed.

### Shape `collapse`: what stopped the model giving the same answer to everything?

Topic `collapse`. Extra fields: `safeguard`, `without`, `with`.

- `safeguard`: `spread term` (SIGReg, VICReg, variance or covariance terms), `slow copy` (EMA teacher, stop-gradient), `task signal` (actions, rewards, labels), `rebuilding` (a reconstruction loss) or `other`. If several were removed together, write `several`.
- `without` and `with`: `collapsed`, `partly` or `fine`, as the paper itself reports it for the same model with that safeguard removed and present. Only when the paper ran that test and itself says the outputs collapsed, lost most of their variety, or did not. Lower accuracy alone is not collapse.

## Check your file

`python3 -B pilot/results.py check <your file>`

It checks the fields, that each quote and number is in the paper, and word limits. It cannot check meaning. Fix a problem by rereading.

Version 4 adds `setup` and allows more than one experiment per topic. Version 3 was used for the 10-paper check on 29 December 2026.

## How code picks the side

Written before the readings they apply to. If a rule changes, the rubric gets a new number. Version 1 was used for the 40-paper trial on 29 December 2026; both readers' notes on it led to version 2.

- **`compare`**: `same_test` is not `yes` → `unclear`. `pixels` and `less-data` also need `same_training` not to be `no`; for language models and costs it is shown beside the result instead. With two or more tests: JEPA wins at least three quarters → ahead; loses at least three quarters → behind; otherwise mixed. With one test: a tie, or scores within 1% of each other → mixed; otherwise the better one. `less-compute`: cheaper but `worse` → mixed; cheaper and `unknown` → `unclear`.
- **`scale`**: fewer than three levels → `unclear`. The last level is no better than the one before, or than the best earlier level → stops or reverses. The last step gains less than half of the average earlier step → gains shrink. Otherwise → keeps helping. When every level is a number, gains are compared per doubling.
- **`long-plans`**: fewer than two levels → `unclear`. The last score is worse than the first by more than 10% of the first → drifts. Otherwise → holds up. Lookahead and goal distance are counted separately.
- **`physics`**: a printed p-value with no score uses `p_direction`. No `chance`, no `control` and no p-value → `unclear`. The control does as well or better → a simple check does as well. Score no more than a tenth of the way from chance to perfect → near chance. Otherwise → above chance.
- **`planning`**: with a correlation, turned so that positive means better prediction goes with better plans: above 0.5 → better prediction, better plans; below 0.2 → not reliably; between → mixed. With pairs: take every two models that differ in both numbers. If the better predictor also plans better in at least three quarters of them → better prediction, better plans; in at most half → not reliably; otherwise mixed.
- **`collapse`**: collapsed or partly without, and fine with → the safeguard mattered (grouped by kind). Fine without → not needed here. Not fine with → not enough.
