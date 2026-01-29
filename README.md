# Vibe Citing Analysis

**Independent analysis of gptzero report about AI-hallucinated citations in NeurIPS papers**

Based on [GPTZero's Citation Report](https://gptzero.me/news/neurips/), this repository contains tools and data for analyzing "vibe citing" — the phenomenon where AI models generate plausible-sounding but non-existent academic citations.

## Key Findings

From 102 scanned papers with 3,145 total citations:

| Category | Count | Percentage |
|----------|-------|------------|
|  Verified | 2,901 | 92.2% |
|  Not Found | 150 | 4.8% |
|  Unsure | 74 | 2.4% |
|  AI-Flagged | 20 | 0.6% |

**Notable discovery:** Some papers were quietly updated on arXiv within days of the GPTZero report, fixing problematic citations.

## Repository Contents

```
├── scrape_gptzero_api.py          # Main scraper script
├── gptzero_sources_links.csv       # Input: URLs from GPTZero report
├── data/
│   ├── citations_summary.csv       # Summary per document
│   ├── citations_failed.csv        # All problematic citations
│   └── citations_full.json         # Complete API responses
└── README.md
```

## Usage

### Requirements
- Python 3.10+
- No external dependencies (uses only standard library)

### Run the scraper

```bash
python scrape_gptzero_api.py
```

This will:
1. Read document URLs from `gptzero_sources_links.csv`
2. Fetch citation data from GPTZero's API
3. Output summary and detailed reports

### API Endpoint

The script uses GPTZero's public scan history API:
```
https://api.gptzero.me/v2/scan-history/{document_id}
```

## How It Works

The script replicates GPTZero's UI logic for citation verification:

```python
# A citation is "verified" only if:
# 1. status == 'exists' AND
# 2. ai_scan.predicted_class != 'ai'

if status == 'not_exists':
    return 'error'      # Citation doesn't exist
elif status == 'unsure' or ai_predicted == 'ai':
    return 'warning'    # Uncertain or AI-written source
else:
    return 'success'    # Verified
```

## Background

"Vibe Citing" (term coined by Alex Cui, CTO of GPTZero) refers to AI-generated citations that:
- Look legitimate (proper author names, journal titles, years)
- Follow correct formatting conventions
- Reference plausible but non-existent papers

This is a significant issue for academic integrity, as these hallucinated citations can propagate through the literature.

## Original Work

- [GPTZero NeurIPS Report](https://gptzero.me/news/neurips/) - Original investigation

## Credits

- **GPTZero** - For the original research and making scan data accessible
- **NeurIPS** - For updating their AI policy in response to these findings

## License

MIT License - Data is derived from publicly accessible GPTZero scans.

---

*This analysis was conducted independently to verify and extend GPTZero's findings.*
