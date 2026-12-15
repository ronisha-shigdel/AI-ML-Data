# Ridgeline Quote Desk

## Repository

https://github.com/ronisha-shigdel/AI-ML-Data

## How to Run

pip install -r requirements.txt
cp .env.example .env (then add your key)
python run_pipeline.py
python evaluate.py

## Approach

`readers.py` converts each RFQ format into text: images are recorded as OCR/vision stubs, PDFs use `pdfplumber`, Excel rows use `openpyxl` in data-only mode, and text files are read directly.

`extract.py` sends the source text to Anthropic once with temperature `0` and forces the `record-rfq` tool. The fixed output fields capture customer metadata, non-item rows, and each candidate line. Every returned line is validated independently with Pydantic `ExtractedLine`; a bad line remains in the same position with an `unparseable` flag instead of discarding the remaining RFQ.

`match.py` applies the matching rules in order:

1. Exact normalized Ridgeline part number.
2. Competitor part number through `cross_reference.csv`.
3. TF-IDF word and word-pair cosine similarity against product descriptions.

Cross-reference notes, verification dates, ambiguity, and discontinued replacements adjust confidence and flags. The pipeline in `run_pipeline.py` fills missing units from the matched product, routes unresolved or low-confidence lines to human review, and writes one JSON file per RFQ under `outputs/`. Customer names are fuzzy-matched against `customers.csv`, with a strong email-domain fallback.

## Evaluation

`evaluate.py` compares answer-key files positionally with matching pipeline outputs. It calculates:

- Extraction accuracy: quantity and unit both match.
- Match precision: correct proposed parts divided by all proposed parts.
- Match recall: correct expected parts divided by all lines with an expected part.
- Flag hits for `needs_human_review`, `not_carried`, and `discontinued_replaced`.
- Customer ID accuracy.
- Auto-accepted line count and correctness.
- Per-RFQ expected and output line counts.
- Threshold-sweep precision and coverage at 0.50, 0.60, 0.70, 0.80, 0.85, 0.90, and 0.95.

The current evaluation run found no fully extracted answer-key matches, because the available pipeline outputs contain extraction-failure stubs. The recorded metrics are 0.0000 for extraction accuracy, match precision, match recall, customer ID accuracy, and auto-accepted correctness. All thresholds in the sweep also have 0.0000 precision and coverage in this run. Complete metrics are written to `evaluation/results.json`.
## Production

```mermaid
flowchart LR
    A["RFQ files in rfqs/"] --> B["read_rfq"]
    B --> C{"Readable text?"}
    C -->|Image or no text| D["Create stub line"]
    C -->|Text| E["Anthropic record-rfq extraction"]
    E --> F["Pydantic line validation"]
    F -->|Extraction failure| G["Create extractions_failed line"]
    F -->|Validated lines| H["Match each line"]
    F -->|Unparseable lines| I["Preserve position as unparseable"]
    H --> J["Ridgeline part number"]
    H --> K["Cross-reference"]
    H --> L["TF-IDF description"]
    J --> M{"Confidence, quantity, flags, part?"}
    K --> M
    L --> M
    M -->|Needs review| N["Flag for human review"]
    M -->|Auto-accepted| O["Accepted output line"]
    D --> P["Write outputs/<stem>.json"]
    G --> P
    I --> P
    N --> P
    O --> P
    P --> Q["evaluate.py"]
    Q --> R["evaluation/results.json"]
```
