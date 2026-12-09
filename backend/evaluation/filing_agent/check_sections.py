"""Check the section splitting against boundaries read from the SEC documents.

Run from backend/:

    .venv/bin/python -m evaluation.filing_agent.check_sections

No model is called. For every filing in section_samples.json the script loads
the cached HTML, extracts the paragraphs, assigns the section labels and
compares the first and last paragraph of each sampled section with the text
recorded in the samples file.
"""

import json
from pathlib import Path

from app.services.filing.filing_paragraph_service import (
    extract_filing_paragraphs_with_headings,
)
from app.services.filing.filing_section_service import assign_section_labels
from app.services.sec.sec_filing_html_service import get_cached_filing_html

SAMPLES_PATH = Path(__file__).parent / "section_samples.json"


def normalize_text(text: str) -> str:
    """Remove the differences that come from the tool used to read the filing.

    Two tools can space the same words differently and write a different
    apostrophe, so all whitespace is removed and curly apostrophes are
    replaced with straight ones before two texts are compared.
    """
    return "".join(text.replace("’", "'").split())


def check_section(
    paragraphs: list[tuple[str, bool]],
    section_labels: list[str | None],
    section_label: str,
    reference: dict,
) -> str:
    """Return one line that describes how a section compares with its reference."""
    # One-based paragraph numbers of the paragraphs the code put in this section.
    paragraph_numbers = [
        paragraph_number
        for paragraph_number, label in enumerate(section_labels, start=1)
        if label == section_label
    ]
    if not paragraph_numbers:
        return "label missing"

    first_paragraph_number = paragraph_numbers[0]
    last_paragraph_number = paragraph_numbers[-1]
    first_reference = normalize_text(reference["first_paragraph_text"])
    last_reference = normalize_text(reference["last_paragraph_text"])

    first_matches = first_reference in normalize_text(
        paragraphs[first_paragraph_number - 1][0]
    )
    last_matches = last_reference in normalize_text(
        paragraphs[last_paragraph_number - 1][0]
    )
    line = (
        f"paragraphs {first_paragraph_number}-{last_paragraph_number}, "
        f"first {'matches' if first_matches else 'DIFFERS'}, "
        f"last {'matches' if last_matches else 'DIFFERS'}"
    )
    if not last_matches:
        # Look for the reference paragraph inside the section, from the end, to
        # show how many paragraphs the code placed after it.
        for paragraph_number in reversed(paragraph_numbers):
            if last_reference in normalize_text(paragraphs[paragraph_number - 1][0]):
                trailing_texts = [
                    paragraphs[trailing_number - 1][0][:40]
                    for trailing_number in range(
                        paragraph_number + 1, last_paragraph_number + 1
                    )
                ]
                return (
                    f"{line} (reference last paragraph is {paragraph_number}; "
                    f"after it: {trailing_texts})"
                )
        return f"{line} (reference last paragraph is not inside the section)"
    return line


def main() -> None:
    samples = json.loads(SAMPLES_PATH.read_text(encoding="utf-8"))
    for filing in samples["filings"]:
        filing_html = get_cached_filing_html(
            filing["central_index_key"],
            filing["accession_number"],
            filing["filing_url"],
        )
        paragraphs = extract_filing_paragraphs_with_headings(filing_html)
        section_labels = assign_section_labels(paragraphs, "10-K")
        for section_label, reference in filing["sections"].items():
            result = check_section(paragraphs, section_labels, section_label, reference)
            print(f"RESULT {filing['ticker']} {section_label}: {result}")


if __name__ == "__main__":
    main()
