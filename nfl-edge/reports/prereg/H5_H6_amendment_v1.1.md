# Amendment 1 to EDGE-PREREG-H5H6-v1 (protocol version 1.1)

**Recorded:** before any H5/H6 estimand was computed on the holdout or the prospective sample, and before the first post-T0 kickoff (SF @ LAC, 2026-12-18 01:15 UTC).
**Ledger:** `record_type = "preregistration_amendment"`, which references the preregistration record (seq 772).
**Everything not listed here is unchanged.** That covers the hypotheses, estimands, frozen C1/C2 constants, samples, bootstrap, α, looks, decision rules and power statement in `H5_H6_protocol_v1.md`.

## Defect

nflverse play-by-play labels every season with the **current** franchise code (LA, LAC, LV). The nflverse schedule file uses the code **of that season** (STL until 2015, SD until 2016, OAK until 2019).

The model keys team ratings by the play-by-play offense code and looks teams up by schedule code. For any game involving a relocated franchise under its old code, this silently:

1. gave that team a league-average rating, because the lookup missed;
2. credited the franchise's offense with the **opponent's** points, and the wrong home sign, in its home games.

The defect was found while checking the downloaded 1999–2015 play-by-play schema against the schedule. No model was run in that check. 45–51 games per season mismatch in 1999–2015, which is about 17% of the holdout.

The defect also affected production:

| Scope | Games affected | Mean change in pred_margin after the fix |
|---|---|---|
| SD 2016 | 15 | |
| OAK 2016–2019 | 16 per season | |
| Discovery sample (OAK 2018–19) | 32 of 2435 (1.3%) | 3.80 pts |
| Other discovery games | — | 0.11 pts (via stage-2 maps) |
| 2026 upcoming games | — | 0.04 pts mean, 0.10 pts max |

## Change

- `edge/data.py`:
  - the schedule's `home_team` and `away_team` are normalised to franchise codes `{"STL": "LA", "SD": "LAC", "OAK": "LV"}`;
  - `SCHEMA_VERSION = 2`.
- `edge/pipeline.py`:
  - `build_team_games` **raises** if any play-by-play offense code matches neither team in the schedule, so a join failure can never pass silently again;
  - the walk-forward cache key includes `SCHEMA_VERSION`, so pre-fix cached features cannot be reused.
- `edge/prereg.py`:
  - `FROZEN_MODEL_CODE_SHA` is set to the fixed code's hash, and the v1 model hash is listed as superseded and **not accepted**;
  - `frozen_hashes()` makes the latest amendment's file hashes the ones in force.
- `edge/holdout.py`: checks files against `frozen_hashes()`, which now includes this file and `tests/test_prereg.py`.
- `tests/test_prereg.py`: three tests added. Existing tests are unchanged.
- Model version 1.2.1. Its `model_output` records are the only ones eligible for the prospective sample.

## Consequences

**Holdout.** It will be computed once, with the fixed code. It has not been computed with either version.

**Prospective sample.**
- `model_output` records logged at 21:55 UTC under the v1 model hash are ineligible. They stay in the ledger unmodified and are reported among the exclusions as `model_code_not_frozen`.
- T0 is unchanged (21:51:14 UTC). No post-T0 game had kicked off when this amendment was recorded, so no prospective outcome existed.

**Discovery reference.**
- The section-9 values were computed with the defective join. They remain the frozen reference, and the C1/C2 maps fitted on them are **not** refitted.
- A fixed-model discovery reference will be computed after this amendment and reported next to the original, labelled in-sample. Neither is evidence.

**Hypotheses.** Unchanged. H5 and H6 were generated from predictions that include 32 defective games. That is disclosed here and does not alter them.

## Deviation from the letter of section 12

Section 12 allows amendments only for defects that *prevent* computation. This defect does not prevent computation; it **corrupts** it silently. Running the holdout with a join known to be wrong for about 17% of its games would not test the frozen model. It would test a different, broken model.

This amendment is therefore reported as a **deviation from the letter of section 12**. Its justification:
- it was recorded before any affected estimand was computed on any evidentiary sample;
- it changes only data alignment;
- it touches no hypothesis, estimand, constant or decision rule.

Samples on which an H5/H6 estimand had been computed at the time of this amendment: **discovery only** (in-sample reference).
