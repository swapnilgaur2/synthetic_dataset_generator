# 🚢 Supply Chain Incident Dataset Generator

A clean, configurable, and reproducible synthetic data generator for supply chain incidents. Perfect for training RAG systems, testing NLP models, and building internal analytics tools.

**Why it exists**: Real enterprise data is messy and hard to get. This tool creates realistic-looking incident records with controlled noise, ambiguity, and statistical properties — so you can train and test your models safely.

---

## Quick Start

```bash
# 1. Install
pip install -r requirements.txt

# 2. Quick check
python preflight_check.py

# 3. Generate data via CLI
python cli.py --n-rows 10000 --seed 42

# 4. Or use the web interface
streamlit run app/streamlit_app.py
