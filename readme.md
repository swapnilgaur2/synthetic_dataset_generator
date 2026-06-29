# 🚢 Supply Chain Incident Dataset Generator

A clean, configurable, and reproducible synthetic data generator for supply chain incidents. Perfect for training RAG systems, testing NLP models, and building internal analytics tools.

**Why it exists**: Real enterprise data is messy and hard to get. This tool creates realistic-looking incident records with controlled noise, ambiguity, and statistical properties — so you can train and test your models safely.

---

## Quick Start

```bash
1. Install
pip install -r requirements.txt

2. Quick check
python preflight_check.py

3. Generate data via CLI
python cli.py --n-rows 10000 --seed 42

4. Or use the web interface
streamlit run app/streamlit_app.py
```

What Each File Does (Simple Explanation)
Here's what every important file does — perfect for giving demos:
Core Files

main.py
The "brain" of the project. It coordinates everything: loads config, creates rows, applies noise, validates, and saves the output. Think of it as the conductor.

generator/config_loader.py
Reads all your settings and text data from the config/ and data/ folders and turns them into one clean object used by the rest of the code.

generator/sampler.py
Makes all the random choices (which category, severity, warehouse, etc.). It respects your configured weights so realistic distributions are maintained.

generator/date_engine.py
Creates realistic dates — every incident gets a "created" date and a "resolved" date that makes sense based on severity.

generator/row_builder.py
Takes all the pieces (category, dates, text, etc.) and builds one complete row of data. Also creates ~5% "ambiguous" rows that look like real incomplete reports.

generator/noise_injector.py
Adds realistic imperfections to the text (typos, abbreviations, truncated sentences) so the data feels like something humans actually wrote.

generator/validator.py
Quality control step. Checks the final dataset for problems (duplicate IDs, bad dates, wrong distributions, etc.) and reports them.

User Interfaces

app/streamlit_app.py
The nice web interface. You can adjust settings with sliders, see live progress, preview data, and download files.
cli.py
Command-line interface. Best for generating large datasets (100k+ rows) quickly.

Helper Tools

preflight_check.py
Quick health check before you run a big generation. Makes sure everything is wired correctly.

bug_checker.py
Deep quality test after generation — checks for encoding issues, placeholder text leakage, etc.

logger.py
Writes detailed logs so you can see exactly what happened during generation.

Configuration Folders

config/ — All the fixed facts (categories, warehouses, suppliers, probabilities)
data/ — The actual text content used to build incident descriptions, root causes, etc.


How to Use (Demo Script)

Explore settings → Open config/distributions.yaml
Generate data → Run via Streamlit or CLI
Check quality → Look at validation results and logs
Download → Get CSV, XLSX, or JSONL for RAG/vector DBs
Extend → Add new text to data/ folders or change weights in config


Tech Highlights:

Fully reproducible (same seed = same dataset)
Realistic noise + ambiguity
Clean separation of concerns
Good validation and logging
