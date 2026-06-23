1. config/ folder
Files: categories.yaml, distributions.yaml, policies.yaml, suppliers.yaml, warehouses.yaml
Essence
This folder answers one question: "What are the fixed facts about the world this dataset simulates?"
Categories, policies, suppliers, warehouses — these don't change between runs. Whether you generate 100 rows or 20,000, the list of 17 incident categories stays the same. Only the combinations and quantities picked from these lists vary.
Why separate from code
This is the separation of data from logic principle. If "Customs Issue" needs a new policy mapping, you edit one YAML line — you never touch a .py file, never risk breaking generation logic, and someone with zero Python knowledge could make that edit.
distributions.yaml is special
This file is different from the other four — it holds probabilities and ranges, not entities. Severity weights (30/40/20/10), ambiguity rate (5%), noise rates, date ranges. This is the file that controls the statistical shape of your dataset. Everything else (categories, suppliers, warehouses, policies) controls the vocabulary — what words/entities can appear.
Connection point
Nothing in config/ ever gets imported directly by other modules. Everything flows through config_loader.py, which reads these YAML files and converts them into one AppConfig Python object. This is the single source of truth pattern — every other module trusts AppConfig, never the raw files.

2. data/ folder
Subfolders: corrective_actions/, descriptions/, resolutions/, root_causes/
Essence
If config/ is "the world's nouns" (warehouses, suppliers, policies), data/ is "the world's sentences" — the actual human-readable text that gets embedded into rows: what happened, why it happened, how it was fixed, what was done to prevent recurrence.
Why four separate pools instead of one
Each pool answers a different question for a downstream RAG/NLP system:

descriptions → "What is this incident?"
root_causes → "Why did it happen?"
resolutions → "How was it fixed?"
corrective_actions → "What prevents it next time?"

If you trained a retrieval system on this data, each pool teaches the model a different semantic relationship. This is exactly why your original prompt emphasized "semantic diversity" — a RAG system needs to learn that many different sentences can mean the same underlying thing.
pooled.yaml vs per-category files
You started with one file per category in descriptions/ (17 files), then switched to single pooled files for the rest (root_causes/pooled.yaml, etc.) to save tokens. Both are valid — config_loader.py's _load_text_pool() function handles both layouts transparently. This is a small but real lesson in API flexibility: a well-designed loader doesn't care how you organize files, as long as the final shape (a dict of category_key → list[str]) comes out the same.

3. generator/ folder
This is the engine room. Let's go module by module — order matters here because each one builds on the last.
config_loader.py — The Foundation
Essence: Reads every YAML file once, validates nothing is malformed, and hands back one AppConfig object that the rest of the system treats as ground truth.
Core concept — Dependency Injection: Every other module (Sampler, DateEngine, RowBuilder) receives AppConfig as a constructor argument rather than loading it themselves. This means:

You can swap in a fake/test config for unit testing without touching real files
Only one place parses YAML — if the format ever changes, you fix it in one spot

sampler.py — The Decision Maker
Essence: Every random choice in your dataset — which category, which severity, which warehouse — flows through this one class.
Core concept — Weighted random sampling: random.choices(items, weights=[...]) is fundamentally different from random.choice(items). The former respects your configured probabilities (Low severity 30% likely); the latter would make every option equally likely. Your entire severity/category realism depends on this distinction.
Core concept — seeding: random.seed(42) makes every "random" choice afterward 100% reproducible. Same seed, same dataset, every single time, on any machine. This is the difference between a toy random generator and a scientifically reproducible one.
date_engine.py — The Calendar Logic
Essence: Generates created_date and resolved_date pairs that are individually random but jointly constrained — resolved can never be before created, and resolution time scales with severity (Critical resolves faster than Low).
Core concept — constraint-respecting randomness: Pure randomness would happily generate resolved_date before created_date. Real-world logic imposes a constraint, and your date_engine.py encodes that constraint directly into the generation step rather than relying on post-hoc filtering. This is more efficient and more correct than "generate randomly, then throw away bad rows."
row_builder.py — The Assembler
Essence: Takes one row index, calls Sampler and DateEngine for every individual field, and assembles them into one complete dictionary representing one incident.
Core concept — Single Responsibility Principle: row_builder.py does no randomness itself and no date math itself — it delegates everything. Its only job is orchestration: call the right method, in the right order, assemble the result. This is what makes the system testable — you can test Sampler in total isolation from RowBuilder.
Core concept — the ambiguity branch: ~5% of rows deliberately get incomplete, vague text instead of real root causes. This teaches a retrieval/RAG system that not every record is informative — a realistic and important property for production-grade synthetic data.
noise_injector.py — The Imperfection Layer
Essence: Takes clean generated text and deliberately roughens it — abbreviations, typos, truncations — at configurable rates.
Core concept — controlled randomness as a feature, not a bug: This is counter-intuitive at first. Why would you want imperfect data? Because real enterprise text is never perfectly clean, and an NLP model trained only on pristine sentences will fail the moment it sees real human-typed text. Noise injection is synthetic realism engineering.
validator.py — The Quality Gate
Essence: Runs after generation, checking the resulting DataFrame for nulls, duplicate IDs, bad date ordering, and distribution drift from configured weights.
Core concept — QC as a separate, non-blocking concern: Notice validator.py never raises an exception or stops the program — it returns a ValidationResult object with .errors and .warnings lists. This means the caller (your CLI, your Streamlit app, your main.py) decides what to do with problems. The validator's job is purely to observe and report, never to control.

4. exporters/ folder
Files: csv_exporter.py, xlsx_exporter.py, jsonl_exporter.py, __init__.py, __pycache__/
Essence
Three different "shapes" of the exact same data, each suited to a different consumer:

CSV — universal, lightweight, opens anywhere
XLSX — human review, formatted, frozen headers, auto-fit columns
JSONL — the actual RAG/vector-DB ingestion format: one JSON object per line, with text (what gets embedded) separated from metadata (what gets filtered/stored alongside the vector)

Core concept — Open/Closed Principle
Each exporter is one function that takes a DataFrame and a path, and returns a Path. Adding a fourth format (say, Parquet) means writing one new file — you never touch the existing three. This is what "closed for modification, open for extension" means in practice.
About __pycache__/
This isn't something you wrote — Python automatically creates it to cache compiled bytecode (.pyc files) so subsequent imports run faster. It's safe to delete anytime (Python regenerates it), and it should never be committed to GitHub — that goes in .gitignore.

5. Root-level files: main.py, cli.py, preflight_check.py
main.py — The Orchestrator
Essence: The thin coordination layer. It does zero generation logic itself — it just calls config loading, instantiates every module in the right order, loops n_rows times calling row_builder.build(), applies noise, validates, exports.
Core concept — Orchestrator pattern: Notice how short and readable main.py is compared to everything else. That's intentional — a good orchestrator should read almost like English: "load config, build rows, validate, export." All the complexity lives in the modules it calls, not in itself.
cli.py — The Command-Line Interface
Essence: Wraps main.generate() with Typer so you can run things like python cli.py --n-rows 5000 --no-noise from the terminal without editing any code.
Core concept — separating "what the program does" from "how the user controls it": main.py defines capability. cli.py defines one way of accessing that capability. The Streamlit app you'll build next is a second way of accessing the exact same main.py capability — just through buttons and sliders instead of flags.
preflight_check.py — The Pre-Flight Inspector
Essence: What you just ran. Tests every module, every connection, every assumption, on a tiny 10-row sample, before committing to a 20,000-row run.
Core concept — fail fast, fail cheap: Debugging a crash on row 14,832 of 20,000 is painful. Debugging the same logical bug on row 3 of 10 is fast. This script exists purely to make failure (if any) maximally cheap to diagnose.



