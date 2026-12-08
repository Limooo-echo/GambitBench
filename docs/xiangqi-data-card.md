# Reviewed Xiangqi data and evaluation interface

This revision imports the previously reviewed D3, H2, C2 and M2 datasets into
GambitBench's declarative tasks, layered `config/tasks/` presets and shared
`core/prompts.py`. It does not regenerate or replace any selected position.
Byte-for-byte source SHA-256 values and previous-main hashes are recorded in
`data/xiangqi/submission_manifest.json`.

## Counts, identity and difficulty

| Track | Base positions | Stored records | Conditions | Formal preset |
|---|---:|---:|---:|---|
| D3 | 100 | 100 | 100 | `xiangqi_direct` |
| H2 | 100 | 100 | 200 | `xiangqi_history` |
| C2 | 100 | 200 | 200 | `xiangqi_rules` |
| M2 | 100 | 100 | 100 | `xiangqi_multimodal` |
| Total | 400 | 500 | 600 | |

D3/M2 have 34 easy, 33 medium and 33 hard cases. M2 `source_task_id` identifies
the corresponding D3 row; FEN, moving side, one-move gold set and difficulty
agree for all 100 pairs. H2 has 50 short and 50 medium shortest-mate positions.
C2 is stratified by the two binary mate-existence labels, not by the old
multi-move distance: each of 00/01/10/11 contains 25 independent paired boards.
Its `design_stratum` and `focus_ruleset` identify one of the three variants.
The 25 both-positive pairs each have a unique but different mate under each
rule. Complete legal and mating sets are enumerated under both rule systems.

Records use schema v2, the canonical family names, normalized tags and one FEN.
The loader checks active side, both generals, structural legality, metadata and
gold-answer consistency. There is no persisted duplicate 10×9 board.
`runtime_dict()` derives that board for evaluators. FENs are in standard
top-to-bottom rank order; UCI coordinates remain a0–i9 from Red's side.

## Prompt and model-facing interface

The public prompt factories are documented with generated examples in
[`xiangqi-prompts.md`](xiangqi-prompts.md). D3 and M2 share system language and
the `pieces` + `move` answer contract. H2 both arms also transcribe the true
current board. Full-state receives that board. Lagged-state receives a fresh
two-message request containing the true board before the previous Agent move
and only the previous Agent move/opponent reply, in that order. No accumulated
conversation or model-reconstructed board becomes authoritative state.
An inaccurate reconstruction is scored separately; a move legal on the true
board can still continue. An illegal submitted move ends the episode.

C2 receives only the current board, side and active rule card. It never receives
its cell, the other rule's solutions, legal-move lists, oracle answers or tree
nodes. It independently answers once for standard and once for the specified
variant. No mate must be explicitly reported as `{"move":"NO_MATE_IN_ONE"}`.
Coordinates, the piece alphabet and rule reminders are supplied in every task.
M2 has an attached Chinese-piece image and does not include board text/FEN or
the piece-coordinate list in its textual input. Images are rendered on demand
by the versioned renderer from the frozen FEN, using the bundled font.

The shared Agent prompt version remains `v2`; the domain versions are:
`xiangqi-paired-one-move-v3` (D3/M2), `xiangqi-shortest-tree-strict-n-v2` (H2),
and `xiangqi-c2-one-move-2x2-v1` (C2). These are distinct metadata fields.
Planning and final-stage builders preserve the same original task and append
unverified planning notes only to the final-stage user input. They construct
messages; they do not themselves change native-thinking settings or enforce
provider token caps. The configured Agent/provider owns request budgets.
This data/prompt migration does not silently install a new cloud scheduler or
change the other games' transport or Agent algorithms.

## Evaluation and failure semantics

- D3/M2 use the exact legal one-move mating set, not one preferred oracle move.
- H2 follows the certified shortest-strategy DAG for the defender when on-tree.
  The total attacker-move horizon is fixed from the initial position and never
  resets after a deviation. Pikafish is required only if the configured fallback
  is reached; absent fallback is an infrastructure error, not a fabricated loss.
- C2 checks each submitted coordinate move under both rule systems and records
  `standard_legal`, `variant_legal`, `standard_mate`, `variant_mate` and
  `rule_related_illegal`. Correct no-mate answers have legality NA.
- A decision has a 900-second local final-move deadline, configured per task.
  Known model format failures and decision timeouts are scored failures.
  Provider/engine/infrastructure failures retain `status=error` and remain
  missing observations. Paid calls are not made by the offline validation tools.
- Episode legality, move legality, board reconstruction, checkmate and strict
  joint success are distinct. Reconstruction errors do not replace true state.
  Unknown/not-applicable per-item labels are `"NA"`; empty aggregate denominators
  are `null`. Unknown token usage and unconfigured prices are not zero.

The native C2 summary publishes paired accuracy, per-condition mate/no-mate
accuracy, and legality with explicit numerators and denominators. Other tracks
publish their task-specific quality labels and resource observations. Raw
predictions preserve failure reasons and are suitable for legality diagnostics.

## Configuration and reproducibility

All four presets retain the repository's existing layout: `default_agent`,
`default_provider`, `token_defaults`, `task` and `evaluation`. Formal and smoke
rosters have pinned hashes and must match the canonical source records. Formal
uses all 100 base positions; smoke is an explicitly documented subset, rather
than a separate held-out evaluation set. C2 smoke includes four complete pairs.
The default M2 roster has only `chinese-piece-image`; no extra text/Latin arm is
silently added. C2 does not accept multi-move tree/search options.

```bash
gambitbench run --task xiangqi_direct --agent direct --provider deepseek --dry-run
gambitbench run --task xiangqi_history --agent direct --provider deepseek --smoke --dry-run
gambitbench run --task xiangqi_rules --agent direct --provider deepseek --smoke --dry-run
gambitbench run --task xiangqi_multimodal --agent direct --provider qwen --smoke --dry-run
python tools/data/audit_xiangqi_release.py --technical --output /tmp/xiangqi-audit.json
python tools/data/audit_xiangqi_c2_one_move.py --output /tmp/c2-audit.json
python tools/data/verify_xiangqi_solution_trees.py --families h2 --workers 4
python tools/data/export_xiangqi_prompts.py --output /tmp/xiangqi-prompts.md
```

Install `.[xiangqi-generation]` for the independent cchess 1.25.5 checks.
H2 certificates bind the exact dataset, every tree and the verifier code hashes;
copying an old report across a namespace/code change is insufficient. Re-run
verification if a bound verifier changes. The old candidate generators target
earlier corpus designs and must not overwrite this reviewed release. Any future
replacement requires new evidence and a new pinned roster.

## Evidence and limits

The C2 audit compares the production judge, independent reference rules and the
previous full-width one-ply verifier; standard rules additionally use calibrated
cchess. It checks every legal first move and every defensive reply. The release
audit independently enumerates D3/M2 one-move solutions, checks all C2 pairings
and validates H2 tree certificates. No LLM judges or new model trials are used.
The certification concerns finite-horizon chess rules, not complete historical
reachability or official long-check/chase adjudication. Constructed C2 positions
have structural validity, not an asserted legal history from the initial setup.
Difficulty proportions and 2×2 strata are benchmark design choices, not natural
prevalence estimates. Source licensing/provenance limits remain disclosed in
`data/xiangqi/provenance.json` and the preserved source notices.
