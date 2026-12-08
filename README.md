<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/hero-light.svg">
  <img alt="GambitBench — Disentangling LLM Agent Architectures across Deterministic 4D Game Worlds" src="assets/hero-light.svg" width="100%">
</picture>

<br/>

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3B82F6?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![Scoring v2.1.0](https://img.shields.io/badge/Scoring-v2.1.0-10B981?style=flat-square)](docs/scoring-design.md)
[![CI](https://img.shields.io/badge/CI-GitHub%20Actions-6366F1?style=flat-square&logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
[![Domains](https://img.shields.io/badge/Game%20Worlds-4%20Domains%20%C3%97%2014%20Tracks-F59E0B?style=flat-square)](#3-benchmark-taxonomy-4-domains--4-dimensions)
[![Agents](https://img.shields.io/badge/Agent%20Archs-9%20Decoupled%20Topologies-8B5CF6?style=flat-square)](#4-supported-agent-architectures)
[![Oracles](https://img.shields.io/badge/LLM%20Judges-Zero%20(Exact%20Oracles)-0F172A?style=flat-square)](#5-four-dimensional-scoring-methodology)

<p align="center">
  <a href="#6-quick-start">Quick Start</a> •
  <a href="#2-system-architecture">Architecture</a> •
  <a href="#3-benchmark-taxonomy-4-domains--4-dimensions">4×4 Taxonomy</a> •
  <a href="#4-supported-agent-architectures">Agent Archs</a> •
  <a href="#5-four-dimensional-scoring-methodology">Scoring v2.1.0</a> •
  <a href="#8-extending-gambitbench-adding-a-new-task">Add a Task</a> •
  <a href="#10-citation--license">Citation</a>
</p>

</div>

---

> **Abstract.** Evaluating reasoning systems solely on aggregate leaderboard accuracy conflates two orthogonal factors: the capability of the underlying foundation model and the algorithmic design of the **agent architecture** wrapped around it. **GambitBench** is a compact, deterministic, and extensible benchmark designed to systematically compare **LLM agent architectures** (Direct, CoT, Self-Consistency, Best-of-N, Tree of Thoughts, Plan-then-Solve, Critic-Refine, Least-to-Most) under fixed base-model profiles across four orthogonal cognitive dimensions: **Direct Reasoning ($D$)**, **Rule Adaptation ($R$)**, **History & State Tracking ($H$)**, and **Visual / Multimodal Reasoning ($V$)**. Spanning **4 deterministic game domains** and **14 canonical evaluation tracks**, GambitBench verifies every answer with exact symbolic or algorithmic oracles (Z3, NetworkX, calibrated `cchess`/Pikafish, and a Riichi Mahjong exact wall solver) and aggregates results offline into transparent four-dimensional capability profiles with **zero LLM-as-a-judge leakage**.

<div align="center">
  <img src="assets/demo-cli.svg" alt="GambitBench interactive 3-step CLI workflow" width="92%">
</div>

---

## 1. Motivation & Design Principles

Existing agent benchmarks frequently rely on noisy open-ended environments, non-deterministic web tools, or LLM judges, making it difficult to attribute score gains to specific inference-time reasoning architectures. **GambitBench** isolates agent architecture performance through five core guarantees:

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>1. Three-Way Orthogonal Decoupling</strong><br/>
      Base model transport (<code>config/providers/</code>), agent reasoning algorithm (<code>config/agents/</code>), and benchmark task protocol (<code>config/tasks/</code>) compose cleanly at runtime. Comparing architectures fixes the model, frozen dataset roster, prompt version (<code>v2</code>), and verifier.
    </td>
    <td width="50%" valign="top">
      <strong>2. Exact Deterministic Oracles</strong><br/>
      Every answer is verified programmatically without LLM judges—using <strong>Z3 SMT proofs</strong> (Zebra), <strong>NetworkX Euler multigraph checks</strong> (One-Stroke), <strong>exhaustive mate-in-one sets + independently verified shortest-mate DAGs</strong> (Xiangqi), and an <strong>exact Riichi Mahjong wall solver</strong>.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>3. Bounded Process Credit Without Inflation</strong><br/>
      Pairs strict binary completion $Y_i \in \{0,1\}$ with pre-registered, programmatically verifiable process credit $P_i \in [0,1]$ only where observable intermediate states exist, alongside strict-$Y$ reporting.
    </td>
    <td width="50%" valign="top">
      <strong>4. Fail-Closed Provenance &amp; Atomic Resume</strong><br/>
      Malformed/illegal answers score <code>0</code>; infrastructure/API/engine failures are recorded as <code>missing</code> and never coerced to zero. Crash-safe atomic checkpointing guards every run with SHA-256 data/config/code fingerprints.
    </td>
  </tr>
  <tr>
    <td colspan="2" valign="top">
      <strong>5. Declarative Zero-Branching Plugin Core</strong> — Every task family subclasses <code>BenchmarkTask</code> and declares capability flags (<code>direct</code>, <code>rules</code>, <code>history</code>, <code>multimodal</code>, <code>frozen_selection</code>, <code>external_engine</code>). The runner, config validator, checkpoint engine, and CLI contain <strong>zero task-name branching</strong>, letting researchers add a new benchmark domain in one self-contained adapter file.
    </td>
  </tr>
</table>

---

## 2. System Architecture

GambitBench flows along a unified, layered four-stage pipeline from declarative configuration to reproducible offline four-dimensional scoring:

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/architecture-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/architecture-light.svg">
    <img alt="GambitBench four-stage decoupled system architecture" src="assets/architecture-light.svg" width="100%">
  </picture>
</div>

**Pre-Flight Capability Safety:** Text-only providers (e.g., `deepseek`, `supports_vision: false`) are automatically blocked **before any API request is sent** if invoked on a visual track (`*_multimodal`).

---

## 3. Benchmark Taxonomy (4 Domains × 4 Dimensions)

<div align="center">
  <img src="assets/domain-gallery.png" alt="GambitBench four deterministic game worlds visual showcase" width="100%">
</div>

### Counterfactual Rule Adaptation ($R$) in Action

Unlike static puzzle collections that reward pretraining memorization, GambitBench systematically perturbs core game axioms on the **exact same board or clue structure**—shifting the mathematically optimal solution under exact symbolic/search oracles:

<div align="center">
  <img src="assets/rule-shift-demo.gif" alt="Counterfactual rule shift animation on real Xiangqi C2 position" width="90%">
</div>

### Complete 4 × 4 Evaluation Matrix

| Game World | **D** · Direct Reasoning | **R** · Rule Adaptation | **H** · History & State | **V** · Visual / Multimodal | Verification Oracle |
|---|---|---|---|---|---|
| **Zebra Logic** | `zebra_direct`<br/>*(100 CSP puzzles)* | `zebra_rules`<br/>*(100 codebook + 100 counterfactual)* | `zebra_history`<br/>*(100 puzzles × 2 memory modes)* | — | Z3 SMT solver (`verified_unique`) |
| **One-Stroke** | `one_stroke_direct`<br/>*(100 Eulerian graphs)* | — | `one_stroke_history`<br/>*(100 dynamic edge streams × 2 modes)* | `one_stroke_multimodal`<br/>*(100 rendered graph PNGs)* | NetworkX multigraph Euler verifier |
| **Xiangqi** *(Chinese Chess)* | `xiangqi_direct`<br/>*(D3 text mate-in-one, 100)* | `xiangqi_rules`<br/>*(C2 same-position mate-in-one 2×2, 100 pairs)* | `xiangqi_history`<br/>*(H2 full/lagged state, 100 × 2)* | `xiangqi_multimodal`<br/>*(M2 Chinese-piece images, the same 100 D3 positions)* | Exhaustive one-move solution sets; independently certified shortest-mate DAGs |
| **Riichi Mahjong** | `mahjong_direct`<br/>*(100 static wait/shanten tasks)* | `mahjong_rules`<br/>*(Solo rule variants: wildcard/forbid)* | `mahjong_history`<br/>*(Solo history-only observation)* | `mahjong_multimodal`<br/>*(100 rendered tile-hand PNGs)* | Exact `mahjong` library & wall trajectory solver |

> **14 canonical tracks** (`config/tasks/*.yaml`): 11 text tracks + 3 visual tracks. Every task preset supports `--smoke` (frozen smoke roster where available) and `--limit N` for low-cost rapid verification.

---

### Reviewed Xiangqi datasets and prompt contracts

The four tracks contain **400 base positions**, stored as **500 JSONL records**
and expanded into **600 evaluation conditions**. C2 stores standard and one
specified variant for each position; H2 evaluates each position in two modes.
The formal selection uses the entire reviewed release. Smoke selections are
small, explicit subsets of it, including one complete pair from every C2 cell.

| Track | Frozen task data | Input and required final answer |
|---|---|---|
| D3 | 100 positions, difficulty 34 easy / 33 medium / 33 hard | Text board → `{"pieces": {...}, "move": "a0a1"}` |
| H2 | 100 positions, 50 short / 50 medium | Current board, or previous-round anchor + two moves → current `pieces` and next `move` |
| C2 | 100 pairs, 25 per 00/01/10/11 cell | Same board + active rule card → `{"move": "a0a1"}` or `{"move": "NO_MATE_IN_ONE"}` |
| M2 | The same 100 D3 positions and difficulty labels | Chinese-piece image → current `pieces` and next `move`; no textual board is sent |

Coordinates use files a–i and ranks 0–9 from Red's side. The example move above
illustrates notation only. C2 variants are horse-without-leg-block, soldiers
that can retreat while across the river, and chariots forbidden to **land on
files d/e/f**. They apply to both sides, including check detection and replies;
the chariot rule is not a river restriction. Every active rule card is derived
from the current record's `ruleset`, with its structured `rules` checked at load.
Gold answers, C2 cells, alternate-rule answers and solution trees are never
included in model-facing prompt text.

All Xiangqi system/user templates and the planning/final message builder live
in [`src/gambitbench/core/prompts.py`](src/gambitbench/core/prompts.py), alongside
the existing shared Agent-stage prompt registry. Active task modules import these shared prompt builders; compatibility aliases
preserve the current dataset APIs. The chosen Agent
still controls its reasoning algorithm and request budgets; domain prompt
versions are separate from the shared Agent prompt version `v2`.

Read the [data card and scoring contract](docs/xiangqi-data-card.md),
[actual generated prompts and public prompt API](docs/xiangqi-prompts.md), and
[C2 paired design](docs/xiangqi-c2-one-move.md). Exact input hashes and source
digests are in [`submission_manifest.json`](data/xiangqi/submission_manifest.json).
No model calls are needed for validation:

```bash
python tools/data/audit_xiangqi_release.py --technical --output /tmp/xiangqi-audit.json
python tools/data/audit_xiangqi_c2_one_move.py --output /tmp/c2-audit.json
gambitbench run --task xiangqi_rules --smoke --dry-run
```

## 4. Supported Agent Architectures

All **9 architectures** (`config/agents/*.yaml`) are decoupled from base models and benchmark tasks, sharing the unified V2 runtime contract with structured per-stage token, latency, and call accounting:

| Preset (`--agent`) | Paradigm | Mechanism | Primary Trade-off |
|---|---|---|---|
| `passthrough` | Baseline | Raw single-turn prompt passthrough | Minimal overhead; no repair loop |
| `direct` | Single-pass | Direct structured answer + format repair | Lowest latency & token budget |
| `cot` | Deliberative | Explicit chain-of-thought reasoning stage → final answer | Strong baseline reasoning per token |
| `self-consistency` | Multi-sample | $K$ independent CoT samples + majority consensus | Reduces variance; linear cost scaling |
| `best-of-n` | Multi-sample | $N$ diverse candidates + verifier/reranker selection | High peak quality; verifier-sensitive |
| `tot` | Search | Multi-branch Tree-of-Thoughts beam search with pruning | Strong on branching search; high token cost |
| `plan-then-solve` | Decomposition | Explicit upfront plan synthesis → guided execution | Helps multi-step horizon planning |
| `critic-refine` | Iterative | Draft → structured self-critique → targeted refinement | Excels under rule shifts & constraint checks |
| `least-to-most` | Decomposition | Sub-problem decomposition → sequential accumulation | Structured compositional reasoning |

---

## 5. Four-Dimensional Scoring Methodology

GambitBench ships with an independent, **strictly offline** scoring engine (`gambitbench score-suite`, **version `2.1.0`**) that never invokes a language model.

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/radar-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/radar-light.svg">
    <img alt="GambitBench 4D illustrative radar profile and scoring v2.1.0 methodology" src="assets/radar-light.svg" width="100%">
  </picture>
</div>

### Mathematical Formulation

For every planned evaluation instance $i$, GambitBench records strict binary completion $Y_i \in \{0, 1\}$ and bounded programmatically verified process credit $P_i \in [0, 1]$, forming the unified item score:

$$s_i = Y_i + (1 - Y_i)\,P_i \in [0, 1]$$

A strict completion view ($s_i^{\text{strict}} = Y_i$) is always reported alongside the primary score. Within each dimension $d \in \{D, R, H, V\}$, items aggregate hierarchically by difficulty stratum, group/rule mode, and task family, then combine with **exact equal weights** across participating domains:

$$S_d = \sum_{t \in \mathcal{T}_d} w_{d,t}\, S_{d,t}, \qquad w_{d,t} = \frac{1}{|\mathcal{T}_d|}$$

- **Equal-Weight Matrix ([config/scoring/weights.yaml](config/scoring/weights.yaml)):**
  - $D$: Zebra ($\frac{1}{4}$), One-Stroke ($\frac{1}{4}$), Xiangqi ($\frac{1}{4}$), Mahjong ($\frac{1}{4}$)
  - $R$: Zebra ($\frac{1}{3}$), Xiangqi ($\frac{1}{3}$), Mahjong ($\frac{1}{3}$)
  - $H$: Zebra ($\frac{1}{4}$), One-Stroke ($\frac{1}{4}$), Xiangqi ($\frac{1}{4}$), Mahjong ($\frac{1}{4}$)
  - $V$: One-Stroke ($\frac{1}{3}$), Xiangqi ($\frac{1}{3}$), Mahjong ($\frac{1}{3}$)
- **Anti-Inflation & Statistical Integrity:**
  - **Missing $\neq$ Zero:** Unobserved slots retain denominator weight; dimensions below coverage threshold emit `—` rather than imputing zero or silently renormalizing.
  - **Paired-Source Cluster Bootstrap:** 95% confidence intervals resample by `source_id` clusters to respect paired variants (`standard` vs. rule-shifted).
  - **Weight Sensitivity Audit:** Automatically perturbs every positive domain weight by $\pm 20\%$ (renormalized) to check for architecture rank reversals.
  - **Cryptographic Provenance:** Every scored run verifies dataset SHA-256, frozen selection SHA-256, model identity, agent config, and protocol version.

See [docs/scoring-design.md](docs/scoring-design.md) for the full formal specification.

---

## 6. Quick Start

### Installation

```bash
git clone https://github.com/Limooo-echo/GambitBench.git
cd GambitBench

# Core installation (all 14 evaluation tracks + offline scoring)
pip install -e .

# Optional: offline dataset generation & formal proof validators (Z3 + cchess)
pip install -e ".[zebra-generation,xiangqi-generation]"
```

Configure your API key via environment variables (never hardcode keys in tracked YAML files):

```bash
export DEEPSEEK_API_KEY="sk-..."        # Text tracks (D / R / H)
export DASHSCOPE_API_KEY="sk-..."       # Multimodal tracks (V) via Qwen VL
```

### Inspect Available Tracks, Agents, and Providers

```bash
gambitbench list
```

### Run a Single Task (Composable Layered CLI)

```bash
# 1-item smoke sanity check on Zebra Direct with CoT on DeepSeek
gambitbench run --task zebra_direct --agent cot --provider deepseek --limit 1

# Run frozen smoke split on Xiangqi Rule Variants with Critic-Refine
gambitbench run --task xiangqi_rules --agent critic_refine --provider deepseek --smoke

# Dry-run: validate composed config & capability checks with zero API calls
gambitbench run --task one_stroke_multimodal --agent direct --provider qwen --dry-run

# Resume an interrupted run atomically from its exact checkpoint
gambitbench run --task mahjong_direct --agent cot --provider deepseek \
  --run-name my_run --on-existing resume
```

### Run Offline Four-Dimensional Scoring

```bash
gambitbench score-suite \
  --manifest config/scoring/manifest.example.yaml \
  --output reports/my_suite_v2.1
```

Produces `scores.json`, `task_scores.csv`, `item_scores.jsonl`, `report.md`, and deterministic SVG/PNG diagnostic plots.

---

## 7. Configuration System & Shell Launchers

### Layered Configuration (`config/`)

Experiments compose deterministically from four orthogonal layers without duplicating YAML boilerplate:

```text
config/defaults.yaml  →  config/providers/<p>.yaml  →  config/agents/<a>.yaml  →  config/tasks/<t>.yaml  →  CLI overrides
```

<details>
<summary><strong>Click to inspect full config/ directory layout &amp; standalone YAML extends example</strong></summary>

```text
config/
├── defaults.yaml              # Shared run/retry/timeout defaults
├── providers/
│   ├── deepseek.yaml          # supports_vision: false
│   ├── qwen.yaml              # supports_vision: true
│   └── generic.yaml           # Any OpenAI-compatible endpoint
├── agents/
│   ├── passthrough.yaml       # Direct raw prompt baseline
│   ├── direct.yaml            # Structured single-turn + repair
│   ├── cot.yaml               # Chain-of-Thought
│   ├── self_consistency.yaml  # Majority-vote CoT
│   ├── best_of_n.yaml         # Candidate sampling + selection
│   ├── tot.yaml               # Tree-of-Thoughts beam search
│   ├── plan_then_solve.yaml   # Upfront plan → solve
│   ├── critic_refine.yaml     # Draft → critique → refine
│   └── least_to_most.yaml     # Compositional decomposition
├── tasks/                     # 14 canonical tracks across D / R / H / V
│   ├── zebra_{direct,rules,history}.yaml
│   ├── one_stroke_{direct,history,multimodal}.yaml
│   ├── xiangqi_{direct,rules,history,multimodal}.yaml
│   └── mahjong_{direct,rules,history,multimodal}.yaml
└── scoring/
    ├── weights.yaml           # Formal v2.1.0 equal-weight matrix
    └── manifest.example.yaml  # Offline score-suite manifest template
```

Custom standalone experiments can also inherit cleanly via `extends`:

```yaml
extends:
  - config/defaults.yaml
  - config/providers/deepseek.yaml
  - config/agents/critic_refine.yaml
  - config/tasks/xiangqi_rules.yaml
task:
  limit: 10
```

Run with `gambitbench run-config path/to/custom.yaml`.

</details>

### Clean Dual Shell Launchers (`scripts/`)

`scripts/` contains **exactly two** POSIX/Bash entrypoints for reproducible batch runs:

| Script | Purpose | Example |
|---|---|---|
| [scripts/run_all.sh](scripts/run_all.sh) | Run the complete 14-track benchmark suite (automatically routing text tracks to `PROVIDER` and visual tracks to `VISION_PROVIDER`) | `AGENT=cot PROVIDER=deepseek RUN_MULTIMODAL=false bash scripts/run_all.sh` |
| [scripts/run_tasks.sh](scripts/run_tasks.sh) | Run a customized subset of task categories stored directly in the script's `TASKS=(...)` array (or overridden via CLI args) | `AGENT=direct LIMIT=1 bash scripts/run_tasks.sh zebra_direct xiangqi_rules` |

Both launchers support `DRY_RUN=true`, `SMOKE=true`, `LIMIT=N`, `OUTPUT_DIR=...`, and `ON_EXISTING=resume`.

---

## 8. Extending GambitBench (Adding a New Task)

Adding a brand-new benchmark domain requires **zero edits** to the runner, checkpoint engine, config validator, or CLI. Subclass `BenchmarkTask`, declare its capability flags, and register it with `@register_task`:

```python
# src/gambitbench/tasks/my_game.py
from gambitbench.core.task import BenchmarkTask, TaskCapabilities
from gambitbench.tasks import register_task

@register_task
class MyGameTask(BenchmarkTask):
    family = "my_game"
    game = "my_game"
    capabilities = TaskCapabilities(
        direct=True,
        rules=True,
        history=False,
        multimodal=False,
        resumable=True,
    )

    def load_tasks(self, config): ...
    def build_work_plan(self, tasks, config): ...
    def evaluate_item(self, item, agent, config, runtime_state): ...
    def summarize(self, results, tasks, config): ...
```

Then drop a preset YAML under `config/tasks/my_game_direct.yaml`, and it immediately works across `gambitbench list`, `gambitbench run`, `gambitbench run-suite`, `scripts/run_tasks.sh`, atomic crash-resume, and all 9 agent architectures. See [docs/task-authoring.md](docs/task-authoring.md) for the complete guide.

---

## 9. Repository Structure & Reproducibility

<details>
<summary><strong>Click to expand repository structure, uniform run artifacts &amp; test suite commands</strong></summary>

```text
GambitBench/
├── assets/                   # Adaptive SVG animations, real domain gallery & social cover
├── config/                   # Layered configs: defaults / providers / agents / tasks / scoring
├── scripts/                  # Exactly 2 launchers: run_all.sh & run_tasks.sh
├── src/gambitbench/
│   ├── core/                 # Agent ABC, BenchmarkTask ABC, CheckpointRun, metrics
│   ├── tasks/                # @register_task declarative adapters (zebra, one_stroke, xiangqi, mahjong)
│   ├── agents/               # 9 decoupled agent architectures & V2 prompt runtime
│   ├── factory/              # Config composer, provider registry, agent factory
│   ├── experiments/          # Unified branch-free runner & registry facade
│   ├── commands/             # Unified CLI handlers (run, run-suite, run-config, score-suite, tools)
│   ├── datasets/             # Domain schemas, prompts, verifiers, visual renderers, oracles
│   ├── scoring/              # Offline v2.1.0 four-dimensional scoring engine & reports
│   └── visualization/        # Comparison charts & domain galleries
├── data/                     # Frozen benchmark datasets, rosters, provenance & rendered visuals
├── tools/data/               # Offline dataset builders, release validators & protocol audits
├── docs/                     # Design notes, task authoring guide, scoring spec & data cards
└── tests/                    # Comprehensive unit & regression test suite (653 tests)
```

Every run writes a uniform, audit-ready artifact directory:

```text
runs/<run_name>/
├── manifest.json             # Cryptographic SHA-256 dataset/config/code/git provenance
├── resolved_config.yaml      # Exact composed configuration snapshot
├── run_state.json            # Atomic progress & crash-recovery ledger
├── predictions.jsonl         # Per-item predictions, oracle checks, traces & token usage
├── results.json              # Aggregated run metrics
└── summary.txt               # Human-readable summary
```

Run the full test suite locally:

```bash
PYTHONPATH=src python -m unittest discover -s tests
```

</details>

---

## 10. Citation & License

If you use **GambitBench** in your research, engineering evaluations, or benchmarks, please cite:

```bibtex
@misc{gambitbench2026,
  title  = {GambitBench: A Multi-Dimensional Benchmark for Disentangling LLM Agent Architectures},
  author = {GambitBench Contributors},
  year   = {2026},
  url    = {https://github.com/Limooo-echo/GambitBench}
}
```

Third-party dataset, tile, and font attributions (ZeroEval/ZebraLogic, CCPD, Riichi Mahjong CC0 tiles, Noto Sans CJK SC OFL 1.1) are documented in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and `licenses/`.
