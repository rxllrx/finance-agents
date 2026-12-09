"""Assign each paragraph of a 10-K or 10-Q to the Item section it belongs to.

The input is the paragraph list from extract_filing_paragraphs_with_headings.
A heading paragraph whose text looks like an Item heading starts a new section,
and every paragraph after it belongs to that section until the next Item heading.
"""

import re

# "Item 1A. Risk Factors" or "ITEM 7. MANAGEMENT'S DISCUSSION ...": the word
# Item, then a number of one or two digits with an optional letter. The
# parentheses capture the number, for example "1A".
_ITEM_HEADING = re.compile(r"^item\s+(\d{1,2}[a-z]?)\b", re.IGNORECASE)
# "PART II. OTHER INFORMATION": the word Part, then a Roman numeral from I to IV.
_PART_HEADING = re.compile(r"^part\s+(i{1,3}|iv)\b", re.IGNORECASE)


def assign_section_labels(
    paragraphs: list[tuple[str, bool]], form: str
) -> list[str | None]:
    """Return one section label per paragraph, in the same order as paragraphs.

    paragraphs holds (text, is_heading) pairs. form is "10-K" or "10-Q".
    A 10-K label looks like "Item 1A". A 10-Q label includes the part, for
    example "Part I, Item 2", because Item numbers repeat in Part I and Part II.
    A paragraph before the first Item heading gets None.
    """
    # A 10-Q always opens with Part I, and some filings print that heading only
    # in the table of contents, so Part I is assumed until Part II appears.
    current_part = "Part I" if form == "10-Q" else None
    current_label = None
    section_labels: list[str | None] = []
    for paragraph_text, is_heading in paragraphs:
        # Only a heading can start a section. The table of contents and the page
        # headers repeat the Item names, but they are not flagged as headings.
        if is_heading:
            part_match = _PART_HEADING.match(paragraph_text)
            item_match = _ITEM_HEADING.match(paragraph_text)
            if part_match:
                current_part = f"Part {part_match.group(1).upper()}"
            elif item_match:
                current_label = f"Item {item_match.group(1).upper()}"
                if form == "10-Q":
                    current_label = f"{current_part}, {current_label}"
        section_labels.append(current_label)
    return section_labels
