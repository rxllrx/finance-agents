import re
import warnings

from bs4 import BeautifulSoup, Comment, Tag, XMLParsedAsHTMLWarning
from bs4.element import NavigableString, PageElement

_BLOCK_ELEMENTS = {
    "address",
    "article",
    "aside",
    "blockquote",
    "caption",
    "dd",
    "div",
    "dl",
    "dt",
    "footer",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "hr",
    "li",
    "main",
    "ol",
    "p",
    "pre",
    "section",
    "table",
    "td",
    "th",
    "tr",
    "ul",
}
_HIDDEN_STYLE = re.compile(
    r"(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse))", re.IGNORECASE
)
_POINT_DIMENSION = re.compile(r"(?:^|;)\s*(top|left|line-height)\s*:\s*(-?[\d.]+)pt\b")


def _get_style(element: Tag) -> str:
    """Return the style attribute as text; an element without one gives an empty string."""
    style = element.get("style", "")
    # The type of an attribute value allows a list, which only class-like attributes use.
    return style if isinstance(style, str) else ""


def _join_page_continuations(document: BeautifulSoup) -> None:
    """A page number, rule and contents link can interrupt one printed sentence."""
    for rule in document.find_all("hr"):
        if "page-break" not in _get_style(rule):
            continue
        footer = rule.find_previous_sibling()
        header = rule.find_next_sibling()
        if not footer or not header or not footer.get_text(strip=True).isdigit():
            continue
        if header.get_text(strip=True).casefold() != "table of contents":
            continue
        before = footer.find_previous_sibling()
        after = header.find_next_sibling()
        if (
            before
            and after
            and before.name in {"div", "p"}
            and before.name == after.name
        ):
            last_text = before.get_text().rstrip()
            next_text = after.get_text().lstrip()
            if last_text and last_text[-1].isalnum() and next_text[:1].islower():
                before.append(" ")
                for child in list(after.contents):
                    before.append(child.extract())
                after.decompose()
        footer.decompose()
        header.decompose()


def _join_positioned_lines(document: BeautifulSoup) -> None:
    """Group adjacent typeset lines using their vertical spacing and first-line indent."""
    first_line = None
    previous_line = None
    previous_top = previous_left = 0.0
    previous_text = ""
    for line in document.find_all("div", style=True):
        style = _get_style(line)
        if "position:" not in style or "top:" not in style:
            continue
        dimensions: dict[str, str] = dict(_POINT_DIMENSION.findall(style))
        if "top" not in dimensions or "line-height" not in dimensions:
            continue
        first_span = line.find("span")
        if (
            first_span is None
            or line.find_parent("table") is not None
            or line.find("table") is not None
        ):
            continue
        line_text = line.get_text().strip()
        line_is_heading = bool(line_text) and all(
            _is_heading_fragment(text) for text in line.strings if text.strip()
        )
        top = float(dimensions["top"])
        line_height = float(dimensions["line-height"])
        span_dimensions: dict[str, str] = dict(
            _POINT_DIMENSION.findall(_get_style(first_span))
        )
        left = float(span_dimensions.get("left", dimensions.get("left", "0")))
        if (
            first_line is not None
            and previous_line is line.find_previous_sibling()
            and 0 < top - previous_top <= 1.45 * line_height
            and left <= previous_left + 1
        ):
            # Printed compounds such as "AI-" / "related" retain the hyphen.
            separator = "" if re.search(r"\w-$", previous_text) else " "
            first_line.append(separator + line_text)
            if not line_is_heading:
                first_line["data-filing-heading"] = "false"
            line.clear()
        else:
            line["data-filing-heading"] = str(line_is_heading).lower()
            line.string = line_text
            first_line = line
        previous_line, previous_top, previous_left, previous_text = (
            line,
            top,
            left,
            line_text,
        )

    # In this layout a page wrapper places its printed number before its body.
    # The last paragraph on one page may resume on the next without a new indent.
    previous_paragraph = None
    for page in document.find_all("div", style=re.compile(r"--position:\s*absolute")):
        page_parts = page.find_all("div", recursive=False)
        if not page_parts:
            continue
        blocks = [
            block
            for block in page_parts[-1].find_all(recursive=False)
            if block.get_text(strip=True)
        ]
        if not blocks:
            previous_paragraph = None
            continue
        first_block, last_block = blocks[0], blocks[-1]
        if previous_paragraph is not None and first_block.find(True) is None:
            before = previous_paragraph.get_text().rstrip()
            after = first_block.get_text().lstrip()
            if (
                before
                and (before[-1].isalnum() or before.endswith("-"))
                and after[:1].islower()
            ):
                previous_paragraph.append(("" if before.endswith("-") else " ") + after)
                first_block.clear()
                if first_block is last_block:
                    last_block = previous_paragraph
        previous_paragraph = last_block if last_block.find(True) is None else None


def _is_heading_fragment(node: NavigableString) -> bool:
    """Recognize heading tags and the emphasized text SEC filings use for headings."""
    for ancestor in node.parents:
        if ancestor.has_attr("data-filing-heading"):
            return ancestor["data-filing-heading"] == "true"
        if ancestor.name in {
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "b",
            "strong",
            "i",
            "em",
        }:
            return True
        if re.search(
            r"(?:^|;)\s*font-style\s*:\s*italic\b",
            _get_style(ancestor),
            re.IGNORECASE,
        ):
            return True
        font_weight = re.search(
            r"(?:^|;)\s*font-weight\s*:\s*(bold|normal|[1-9]00)\b",
            _get_style(ancestor),
            re.IGNORECASE,
        )
        if font_weight:
            return font_weight.group(1).lower() in {"bold", "600", "700", "800", "900"}
    return False


def extract_filing_paragraphs_with_headings(filing_html: str) -> list[tuple[str, bool]]:
    """Keep paragraph order and flag fully heading-styled blocks, excluding table rows."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        document = BeautifulSoup(filing_html, "lxml")
    for element in document.find_all(True):
        if element.decomposed:
            continue
        if (
            element.name in {"script", "style", "head", "ix:header", "ix:hidden"}
            or element.has_attr("hidden")
            or _HIDDEN_STYLE.search(_get_style(element))
        ):
            element.decompose()
    _join_page_continuations(document)
    _join_positioned_lines(document)

    paragraphs: list[tuple[str, bool]] = []
    fragments: list[str] = []
    heading_fragments: list[bool] = []

    def finish_paragraph() -> None:
        text = " ".join("".join(fragments).split())
        if text:
            paragraphs.append(
                (text, bool(heading_fragments) and all(heading_fragments))
            )
        fragments.clear()
        heading_fragments.clear()

    def visit(node: PageElement, inside_row: bool = False) -> None:
        if isinstance(node, NavigableString):
            if not isinstance(node, Comment):
                fragments.append(str(node))
                if str(node).strip():
                    heading_fragments.append(
                        not inside_row and _is_heading_fragment(node)
                    )
            return
        # Every node in a parsed document is text or a tag; this narrows the type.
        if not isinstance(node, Tag):
            return
        if node.name == "br":
            fragments.append(" ")
            return
        boundary = node.name in _BLOCK_ELEMENTS
        if boundary and inside_row:
            fragments.append(" ")
        elif boundary:
            finish_paragraph()
        row = node.name == "tr" and node.find("table") is None
        for child in node.children:
            visit(child, inside_row or row)
        if row:
            # Accounting tables sometimes print the closing parenthesis in its own cell.
            text = re.sub(r"(?<=\d)\s+\)", ")", "".join(fragments))
            fragments[:] = [text]
        if boundary and inside_row:
            fragments.append(" ")
        elif boundary:
            finish_paragraph()

    visit(document.body or document)
    finish_paragraph()
    return paragraphs


def extract_filing_paragraphs(filing_html: str) -> list[str]:
    """Return readable paragraphs and table rows once, in original document order."""
    return [text for text, _ in extract_filing_paragraphs_with_headings(filing_html)]
