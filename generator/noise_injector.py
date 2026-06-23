"""
noise_injector.py
─────────────────────────────────────────────────────────────────────
CONCEPT: Controlled Data Imperfection
─────────────────────────────────────────────────────────────────────
Why inject noise into a synthetic dataset?
  Real enterprise data is messy. Employees write incident reports
  in different styles, make typos, use abbreviations, truncate
  sentences when in a hurry. If your NLP model or RAG system only
  trains on perfectly clean text, it will fail on real data.

  Noise injection makes the dataset a realistic training ground.

What kinds of noise do we inject?
  1. Abbreviations  — replace full phrases with common logistics
                      shorthand (e.g. 'bill of lading' → 'B/L')
  2. Typos          — randomly swap a character in a word
                      to simulate keyboard errors
  3. Truncation     — cut a sentence short, simulating an
                      incomplete incident report

Key concept — why apply noise at the text level, not row level?
  Noise should feel natural — like a human wrote it imperfectly.
  Replacing whole fields would be too obvious. Injecting noise
  word-by-word or sentence-by-sentence is more realistic.

Key concept — noise rate as a lever:
  All rates come from distributions.yaml. This means you can:
  - Set typo_rate: 0.0 to generate clean data for benchmarking
  - Set abbreviation_rate: 0.5 for highly abbreviated ops-style text
  - Generate multiple dataset variants without touching Python code

Key concept — str.split() and str.join():
  To apply word-level noise, we split the sentence into words,
  process each word, then rejoin. This is the standard Python
  pattern for word-level text manipulation.
─────────────────────────────────────────────────────────────────────
"""

import random
from generator.config_loader import AppConfig


# Abbreviation map: full phrase → abbreviation
# These are real logistics shorthand used in enterprise operations
ABBREVIATIONS = {
    "bill of lading":                "B/L",
    "bill of entry":                 "BoE",
    "purchase order":                "PO",
    "letter of credit":              "LC",
    "third party logistics":         "3PL",
    "warehouse management system":   "WMS",
    "enterprise resource planning":  "ERP",
    "electronic data interchange":   "EDI",
    "transport management system":   "TMS",
    "full truck load":               "FTL",
    "less than truck load":          "LTL",
    "air waybill":                   "AWB",
    "goods received note":           "GRN",
    "certificate of origin":         "CoO",
    "harmonized system":             "HS",
    "standard operating procedure":  "SOP",
    "corrective and preventive action": "CAPA",
    "estimated time of arrival":     "ETA",
    "proof of delivery":             "POD",
    "quality control":               "QC",
    "quality assurance":             "QA",
    "sales and operations planning": "S&OP",
    "distribution center":           "DC",
    "first expired first out":       "FEFO",
    "first in first out":            "FIFO",
    "stock keeping unit":            "SKU",
    "accepted quality limit":        "AQL",
    "key performance indicator":     "KPI",
}


class NoiseInjector:
    """
    Applies configurable noise to text strings.
    All rates are read from AppConfig — no hardcoded values.
    """

    def __init__(self, cfg: AppConfig):
        noise_cfg = cfg.distributions.get("noise", {})
        self.typo_rate         = noise_cfg.get("typo_rate",         0.02)
        self.abbreviation_rate = noise_cfg.get("abbreviation_rate", 0.15)
        self.truncation_rate   = noise_cfg.get("truncation_rate",   0.03)

    def inject(self, text: str) -> str:
        """
        Apply all noise transformations to a text string.
        Order matters: abbreviate first, then potentially truncate,
        then apply typos on whatever remains.

        Args:
            text: original clean string

        Returns:
            string with noise applied (may be identical if no
            noise triggered — noise is probabilistic)
        """
        text = self._apply_abbreviations(text)
        text = self._apply_truncation(text)
        text = self._apply_typos(text)
        return text

    def _apply_abbreviations(self, text: str) -> str:
        """
        With probability abbreviation_rate, replace each known
        full phrase with its abbreviation.

        We check the lowercased text for matches but preserve
        the original casing structure by doing a case-insensitive
        replacement.
        """
        lower = text.lower()
        for phrase, abbrev in ABBREVIATIONS.items():
            if phrase in lower:
                # random.random() < rate is a Bernoulli trial
                if random.random() < self.abbreviation_rate:
                    # re.sub with IGNORECASE would be cleaner but
                    # str.replace on lowercased is simpler here
                    text = text.replace(phrase, abbrev)
                    text = text.replace(phrase.title(), abbrev)
                    text = text.replace(phrase.upper(), abbrev)
        return text

    def _apply_truncation(self, text: str) -> str:
        """
        With probability truncation_rate, cut the text at a
        random word boundary. Simulates an incomplete report.

        Example:
          'Shipment delayed due to customs inspection at port.'
          → 'Shipment delayed due to customs'
        """
        if random.random() < self.truncation_rate:
            words = text.split()
            if len(words) > 4:
                # Keep at least 3 words, cut somewhere in the middle
                cut = random.randint(3, len(words) - 1)
                text = " ".join(words[:cut])
        return text

    def _apply_typos(self, text: str) -> str:
        """
        With probability typo_rate per word, introduce a single
        character-swap typo into that word.

        Character swap: pick two adjacent characters and swap them.
        e.g. 'shipment' → 'shpiment'

        This simulates fast keyboard typing errors, which are
        the most common real-world typo type.
        """
        words = text.split()
        result = []
        for word in words:
            if len(word) > 3 and random.random() < self.typo_rate:
                word = self._swap_chars(word)
            result.append(word)
        return " ".join(result)

    def _swap_chars(self, word: str) -> str:
        """
        Swap two adjacent characters at a random position.
        Only operates on interior characters (not first or last)
        to keep the word recognisable.
        """
        i = random.randint(1, len(word) - 2)
        chars = list(word)
        # Swap position i and i+1
        chars[i], chars[i + 1] = chars[i + 1], chars[i]
        return "".join(chars)