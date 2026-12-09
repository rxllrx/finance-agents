"""Deterministic claim checks against this run's evidence.

A passed check means the stated value or quotation matched the cited evidence.
It does not establish that an interpretation, concept choice or analytical
conclusion is correct.
"""

import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal

from app.schemas.agents.filing_agents.models import FilingModelClaim

# How much a claim's value is multiplied by when its unit contains the word.
SCALE_WORDS = {
    "thousand": Decimal(1000),
    "thousands": Decimal(1000),
    "million": Decimal(10) ** 6,
    "millions": Decimal(10) ** 6,
    "billion": Decimal(10) ** 9,
    "billions": Decimal(10) ** 9,
}
CURRENCY_WORDS = {"usd", "dollar", "dollars"}
SHARE_WORDS = {"share", "shares"}
# A table row rarely states its scale, which is in the table heading, so a
# passage number without a scale word is tried at each of these.
PASSAGE_SCALES = (Decimal(1), Decimal(1000), Decimal(10) ** 6, Decimal(10) ** 9)
# A quotation is the text between a pair of curly or straight double quotes.
# The parentheses capture the text without the quote marks themselves.
QUOTATION_PATTERN = re.compile(r"“([^”]+)”|\"([^\"]+)\"")
# A number in a passage has three captured parts: the whole digits, with
# thousands separators tried first so that 92,279 is one number; an optional
# fraction including its dot; and an optional scale word. The \b keeps
# "million" from matching inside a longer word such as "millionaires".
PASSAGE_NUMBER_PATTERN = re.compile(
    r"(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?:\s*(thousand|million|billion)s?\b)?",
    re.IGNORECASE,
)

# The patterns below mark numbers in answer prose that are not amounts. The
# list is deliberately short and is extended from real runs.
MONTH_NAME = (
    r"(?:January|February|March|April|May|June|July|August|September|October|"
    r"November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\.?"
)
# 2026-09-30, September 30, 2026, September 2026 and 30 September 2026.
DATE_PATTERN = re.compile(
    r"\b\d{4}-\d{2}-\d{2}\b"
    rf"|\b{MONTH_NAME}\s+\d{{1,2}}\b(?:,?\s*\d{{4}}\b)?"
    rf"|\b{MONTH_NAME}\s+\d{{4}}\b"
    rf"|\b\d{{1,2}}\s+{MONTH_NAME}(?:\s+\d{{4}}\b)?"
)
# Matched against the text before a number: "paragraph 12", "Note 5", "Item 7".
REFERENCE_WORD_PATTERN = re.compile(r"(?:paragraphs?|notes?|items?)\s*$", re.IGNORECASE)
# Matched against the text before a number: a letter directly before it, or
# before its hyphen, makes it part of a label such as Q3 or evidence-1.
LABEL_PREFIX_PATTERN = re.compile(r"[A-Za-z]-?$")
# Matched against the text after a number: the form names 10-K, 10-Q and 20-F.
FORM_SUFFIX_PATTERN = re.compile(r"-[A-Za-z]")
# Matched against the text after a number: 12% and 12 percent.
PERCENT_SUFFIX_PATTERN = re.compile(r"\s*(?:%|percent\b)", re.IGNORECASE)


def parse_unit(unit: str | None) -> tuple[str | None, Decimal]:
    """Turn the unit a claim states into the Company Facts unit and a scale.

    The model writes units freely, for example "USD millions". Company Facts
    uses USD, shares or USD/shares. The scale is what the claim's value is
    multiplied by to get the full amount; it is 1 when the unit names no scale.
    """
    if unit is None:
        return None, Decimal(1)
    # "$" is not a letter, so it is replaced with a word the pattern can find.
    words = re.findall(r"[a-z]+", unit.lower().replace("$", " usd "))
    scale = Decimal(1)
    for word in words:
        if word in SCALE_WORDS:
            scale = SCALE_WORDS[word]
    has_currency = any(word in CURRENCY_WORDS for word in words)
    has_shares = any(word in SHARE_WORDS for word in words)
    if has_currency and has_shares:
        return "USD/shares", scale
    if has_currency:
        return "USD", scale
    if has_shares:
        return "shares", scale
    return None, scale


def claim_amount(claim: FilingModelClaim) -> tuple[Decimal, Decimal]:
    """Return the claim's full amount and the precision it was written with.

    A claim of 92.3 "USD billions" is 92,300,000,000 with a precision of
    100,000,000: one decimal place of a billion. The caller must only pass a
    claim that has a value.
    """
    # Through str, because Decimal(92.3) would keep the float's binary error.
    value = Decimal(str(claim.value))
    _, scale = parse_unit(claim.unit)
    # The exponent is -1 for 92.3 and 0 for 92; it is not an integer for
    # special values such as infinity.
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and exponent < 0:
        decimal_place_count = -exponent
    else:
        decimal_place_count = 0
    return value * scale, scale / Decimal(10) ** decimal_place_count


def amounts_match(
    first_amount: Decimal,
    first_resolution: Decimal,
    second_amount: Decimal,
    second_resolution: Decimal,
) -> bool:
    """Compare two full amounts at the coarser of their two precisions.

    92,300,000,000 written to the nearest 100,000,000 matches 92,279,000,000:
    both are 923 when counted in units of 100,000,000.
    """
    resolution = max(first_resolution, second_resolution)

    def round_to_resolution(amount: Decimal) -> Decimal:
        # ROUND_HALF_UP is the rounding filings use: 2.5 becomes 3. Python's
        # default would round 2.5 to 2.
        return (amount / resolution).quantize(Decimal(1), rounding=ROUND_HALF_UP)

    return round_to_resolution(first_amount) == round_to_resolution(second_amount)


def format_period(start_date: str | None, end_date: str | None) -> str:
    """Describe a period in words; a balance has no start date, only an as-of date."""
    if start_date is None:
        return f"as of {end_date}"
    return f"{start_date} to {end_date}"


def check_numeric_record(
    claim: FilingModelClaim, evidence_identifier: str, record: dict
) -> list[str]:
    """Return what differs between a claim and one reported numeric record.

    An empty list means company, unit, period and value all match. Every
    mismatch is listed, because the messages are sent back to the model.
    """
    failures = []
    # What the evidence says, repeated in every message so each one stands alone.
    description = (
        f"{evidence_identifier} reports {record['value']:,} {record['unit']} for "
        f"{format_period(record['start_date'], record['end_date'])} "
        f"({record['company']['ticker']}, accession "
        f"{record['source']['accession_number']})"
    )
    # A claim without a ticker is compared as an empty string, which never matches.
    if (claim.ticker or "").upper() != record["company"]["ticker"]:
        failures.append(
            f"Company mismatch: {description}; the claim names {claim.ticker}."
        )
    claim_unit, _ = parse_unit(claim.unit)
    if claim_unit != record["unit"]:
        failures.append(
            f"Unit mismatch: {description}; the claim states unit {claim.unit}."
        )
    # Both dates must be equal, so a full-year amount never matches a quarter.
    if (claim.start_date, claim.end_date) != (record["start_date"], record["end_date"]):
        failures.append(
            f"Period mismatch: {description}; the claim states "
            f"{format_period(claim.start_date, claim.end_date)}."
        )
    amount, resolution = claim_amount(claim)
    # The record holds the full reported number, so its precision is 1.
    if not amounts_match(amount, resolution, Decimal(str(record["value"])), Decimal(1)):
        failures.append(
            f"Value mismatch: {description}; the claim states {claim.value} {claim.unit}."
        )
    return failures


def check_claim(claim: FilingModelClaim, evidence_by_identifier: dict) -> dict:
    """Return a FilingClaimCheck-shaped dict for one model claim.

    evidence_by_identifier maps each evidence ID of this run to its evidence.
    A value is checked against reported numeric evidence when the claim cites
    any, and otherwise looked for in the cited passages. Every quotation in the
    claim's text is looked for in the cited passages. A claim with neither a
    value nor a quotation fails; a value the model calculated is not checked.
    """
    failures = []
    methods = []
    matched_identifiers = []
    unchecked_fields = []
    note = None

    # dict.fromkeys drops repeated IDs and keeps their order.
    cited_evidence = []
    for evidence_identifier in dict.fromkeys(claim.evidence_ids):
        if evidence_identifier in evidence_by_identifier:
            cited_evidence.append(evidence_by_identifier[evidence_identifier])
        else:
            failures.append(f"Evidence ID {evidence_identifier} is not in this run.")

    numeric_evidence = [
        evidence
        for evidence in cited_evidence
        if evidence["kind"] == "reported_numeric"
    ]
    text_evidence = [
        evidence for evidence in cited_evidence if evidence["kind"] == "text"
    ]

    # "is not None" and not truthiness, because a value of 0 is still a value.
    if claim.value is not None and claim.is_model_calculation:
        note = "The model calculated this value itself; it is not checked."
    elif claim.value is not None and numeric_evidence:
        methods.append("reported_numeric")
        record_failures = []
        for evidence in numeric_evidence:
            current_failures = check_numeric_record(
                claim, evidence["evidence_id"], evidence["record"]
            )
            if not current_failures:
                # One fully matching record is enough; the others are ignored.
                matched_identifiers.append(evidence["evidence_id"])
                break
            record_failures += current_failures
        else:
            # The else of a for loop runs only when the loop was not stopped by
            # break, which here means that no record matched.
            failures += record_failures
    elif claim.value is not None and text_evidence:
        # Reached only without numeric evidence, which checks more and so
        # comes first. A passage carries no unit or period to compare.
        methods.append("passage_amount")
        unchecked_fields = ["unit", "period"]
        matching_passages = [
            evidence
            for evidence in text_evidence
            if passage_contains_amount(claim, evidence["text"])
        ]
        if matching_passages:
            matched_identifiers += [
                evidence["evidence_id"] for evidence in matching_passages
            ]
        else:
            failures.append(
                f"Value {claim.value} {claim.unit} does not appear in cited passages "
                f"{', '.join(evidence['evidence_id'] for evidence in text_evidence)} "
                "at any ordinary display scale."
            )
    elif claim.value is not None:
        failures.append(
            f"The claim states {claim.value} {claim.unit} for "
            f"{format_period(claim.start_date, claim.end_date)} ({claim.ticker}) "
            "but cites no evidence from this run that contains a value."
        )

    # Not part of the if chain above: a claim can hold a value and quotations,
    # and both are checked.
    quotations = extract_quotations(claim.text)
    if quotations:
        methods.append("quotation")
    for quotation in quotations:
        matching_passages = [
            evidence
            for evidence in text_evidence
            if passage_contains_quotation(quotation, evidence["text"])
        ]
        if matching_passages:
            matched_identifiers += [
                evidence["evidence_id"] for evidence in matching_passages
            ]
        else:
            failures.append(
                f"Quotation “{quotation}” does not appear in the cited passages "
                f"({', '.join(claim.evidence_ids)})."
            )

    # A passage amount or quotation must also come from a filing of the company
    # the claim names. Numeric records had it compared in check_numeric_record.
    if "passage_amount" in methods or "quotation" in methods:
        for evidence in text_evidence:
            if evidence["evidence_id"] in matched_identifiers and (
                (claim.ticker or "").upper() != evidence["company"]["ticker"]
            ):
                failures.append(
                    f"Company mismatch: {evidence['evidence_id']} is from "
                    f"{evidence['company']['ticker']}; the claim names {claim.ticker}."
                )

    # Failures are looked at first, so a matched value does not hide an unknown ID.
    if failures:
        status = "failed"
    elif methods:
        status = "passed"
    elif note is not None:
        # The only note so far is the one for a value the model calculated
        # itself, which no evidence can confirm.
        status = "not_checked"
    else:
        # Nothing to check is a failure: otherwise a claim would pass through
        # unchecked simply by leaving out the value and the quote marks.
        status = "failed"
        failures.append(
            "The claim has no numeric value and no direct quotation, so it cannot "
            "be checked. State the value with its unit and period, or quote the "
            "cited passage exactly in double quotes."
        )
    return {
        "status": status,
        # One passage can hold two quotations, so its ID may be listed twice.
        "methods": list(dict.fromkeys(methods)),
        "matched_evidence_ids": list(dict.fromkeys(matched_identifiers)),
        "unchecked_fields": unchecked_fields,
        "failures": failures,
        "note": note,
    }


def normalize_quotation_text(text: str) -> str:
    """Remove typographic differences so a quotation can be compared with a passage.

    Filings use curly quotes, special dashes and irregular spacing, while the
    model usually writes the plain keyboard characters. Words are not changed.
    """
    # NFKC replaces look-alike characters, such as a non-breaking space, with
    # the ordinary one.
    text = unicodedata.normalize("NFKC", text)
    for character in "‘’‛′":
        text = text.replace(character, "'")
    for character in "“”„″":
        text = text.replace(character, '"')
    for character in "‐‑‒–—―":
        text = text.replace(character, "-")
    # Any run of spaces, tabs and line breaks becomes one space.
    return re.sub(r"\s+", " ", text).strip().casefold()


def quotation_fragments(quotation: str) -> list[str]:
    """Split a quotation at each ellipsis and drop the punctuation around the parts.

    "competition is intense ... and we expect it to increase." gives two
    fragments, which are then looked up one after the other.
    """
    fragments = []
    # NFKC has already turned the single ellipsis character into three dots.
    for fragment in normalize_quotation_text(quotation).split("..."):
        # The model often puts a full stop inside the quotes that the filing
        # does not have at that place.
        fragment = fragment.strip(" .,;:!?\"'")
        if fragment:
            fragments.append(fragment)
    return fragments


def extract_quotations(claim_text: str) -> list[str]:
    """Return the quotations in a claim's text, as the model wrote them."""
    quotations = []
    for match in QUOTATION_PATTERN.finditer(claim_text):
        # Group 1 is filled for curly quotes and group 2 for straight quotes.
        quotation = match.group(1) or match.group(2)
        # Quotes around only punctuation leave nothing to look up.
        if quotation_fragments(quotation):
            quotations.append(quotation)
    return quotations


def passage_contains_quotation(quotation: str, text: str) -> bool:
    """Return whether every fragment of a quotation appears in a passage, in order.

    Each fragment is searched for after the end of the previous one, so the
    parts around an ellipsis cannot be taken from the passage in another order.
    """
    normalized_text = normalize_quotation_text(text)
    position = 0
    for fragment in quotation_fragments(quotation):
        # find returns where the fragment starts, or -1 when it is not there.
        position = normalized_text.find(fragment, position)
        if position < 0:
            return False
        # The next fragment must come after the end of this one.
        position += len(fragment)
    return True


def passage_amounts(text: str) -> list[tuple[Decimal, Decimal, Decimal | None]]:
    """Return every number in a passage as (number, precision, stated scale).

    The scale is None when no scale word follows the number, which is usual for
    a table row whose scale is only stated in the table heading. Years and note
    numbers are returned too; this function does not decide what is an amount.
    """
    amounts = []
    for match in PASSAGE_NUMBER_PATTERN.finditer(text):
        integer_part, fraction_part, scale_word = match.groups()
        number = Decimal(integer_part.replace(",", "") + (fraction_part or ""))
        # fraction_part includes its dot, so ".25" has two decimal places.
        if fraction_part:
            decimal_place_count = len(fraction_part) - 1
        else:
            decimal_place_count = 0
        precision = Decimal(10) ** -decimal_place_count
        if scale_word:
            stated_scale = SCALE_WORDS[scale_word.lower()]
        else:
            stated_scale = None
        amounts.append((number, precision, stated_scale))
    return amounts


def passage_contains_amount(claim: FilingModelClaim, text: str) -> bool:
    """Return whether the claim's amount appears among the numbers of a passage.

    Only the number is compared. The passage does not carry a unit or a period,
    and the sign is ignored because tables show outflows in parentheses. The
    caller must only pass a claim that has a value.
    """
    amount, resolution = claim_amount(claim)
    amount = abs(amount)
    for number, precision, stated_scale in passage_amounts(text):
        for scaled_amount, scaled_precision in scaled_amounts(
            number, precision, stated_scale
        ):
            if amounts_match(amount, resolution, scaled_amount, scaled_precision):
                return True
    return False


def scaled_amounts(
    number: Decimal, precision: Decimal, stated_scale: Decimal | None
) -> list[tuple[Decimal, Decimal]]:
    """Return the full amounts a written number may stand for, each with its precision.

    A stated scale is used as written; only a missing one is guessed, at each
    of PASSAGE_SCALES.
    """
    if stated_scale is not None:
        scales = (stated_scale,)
    else:
        scales = PASSAGE_SCALES
    return [(number * scale, precision * scale) for scale in scales]


def prose_amounts(text: str) -> list[tuple[str, Decimal, Decimal, Decimal | None]]:
    """Return the amounts in answer prose as (written text, number, precision, scale).

    Unlike passage_amounts, numbers that are clearly not amounts are left out:
    years, dates, labels and form names such as Q3 and 10-K, paragraph, note
    and item numbers, and percentages.
    """
    date_spans = [match.span() for match in DATE_PATTERN.finditer(text)]
    amounts = []
    for match in PASSAGE_NUMBER_PATTERN.finditer(text):
        text_before = text[: match.start()]
        text_after = text[match.end() :]
        integer_part, fraction_part, scale_word = match.groups()
        has_currency_sign = text_before.rstrip().endswith("$")

        is_in_date = any(start <= match.start() < end for start, end in date_spans)
        # 2,026 and $2026 and 2026 million are amounts; a bare 2026 is a year.
        is_year = (
            fraction_part is None
            and scale_word is None
            and not has_currency_sign
            and len(integer_part) == 4
            and 1900 <= int(integer_part) <= 2100
        )
        is_label = (
            LABEL_PREFIX_PATTERN.search(text_before) is not None
            or FORM_SUFFIX_PATTERN.match(text_after) is not None
        )
        is_reference = REFERENCE_WORD_PATTERN.search(text_before) is not None
        is_percentage = PERCENT_SUFFIX_PATTERN.match(text_after) is not None
        if is_in_date or is_year or is_label or is_reference or is_percentage:
            continue

        written_text = match.group(0)
        # The same pattern found this text, so passage_amounts returns one item.
        number, precision, stated_scale = passage_amounts(written_text)[0]
        if has_currency_sign:
            written_text = "$" + written_text
        amounts.append((written_text, number, precision, stated_scale))
    return amounts


def find_uncited_amounts(
    answer: str, model_claims: list[FilingModelClaim], evidence_by_identifier: dict
) -> list[str]:
    """Return the amounts in the answer prose that no claim supports, as written.

    An amount is supported when it matches a claim's value, or a number in the
    evidence that a claim cites. Evidence that no claim cites does not count.
    answer must be the model's own prose, before the citation list is added.
    """
    # Every amount the prose may state, each with its precision.
    supported_amounts = []
    for claim in model_claims:
        if claim.value is not None:
            amount, resolution = claim_amount(claim)
            supported_amounts.append((abs(amount), resolution))
        for evidence_identifier in dict.fromkeys(claim.evidence_ids):
            evidence = evidence_by_identifier.get(evidence_identifier)
            if evidence is None:
                continue
            if evidence["kind"] == "reported_numeric":
                # The record holds the full reported number, so its precision is 1.
                reported_value = Decimal(str(evidence["record"]["value"]))
                supported_amounts.append((abs(reported_value), Decimal(1)))
            else:
                for number, precision, stated_scale in passage_amounts(
                    evidence["text"]
                ):
                    supported_amounts += scaled_amounts(number, precision, stated_scale)

    uncited_amounts = []
    for written_text, number, precision, stated_scale in prose_amounts(answer):
        is_supported = False
        for amount, resolution in scaled_amounts(number, precision, stated_scale):
            for supported_amount, supported_resolution in supported_amounts:
                # A coarser amount cannot support a finer one: a claim of
                # 92 billion does not confirm 92.4 billion in the prose.
                if supported_resolution > resolution:
                    continue
                if amounts_match(
                    amount, resolution, supported_amount, supported_resolution
                ):
                    is_supported = True
        if not is_supported:
            uncited_amounts.append(written_text)
    # The same amount written twice is reported once.
    return list(dict.fromkeys(uncited_amounts))


def build_revision_feedback(
    model_claims: list[FilingModelClaim],
    checks: list[dict],
    uncited_amounts: list[str],
) -> str:
    """Write the message that asks the model to correct its answer once.

    checks holds one check_claim result per claim, in the same order. Claims
    that passed or were not checked are left out of the message.
    uncited_amounts holds the amounts in the answer prose that no claim supports.
    """
    lines = ["Backend claim check found problems in your final answer."]
    # zip pairs each claim with its check; enumerate numbers the pairs from 1,
    # so the number is the claim's position in the answer.
    for claim_number, (claim, check) in enumerate(zip(model_claims, checks), start=1):
        if check["status"] != "failed":
            continue
        lines.append(
            f"Claim {claim_number} did not match the cited evidence from this run: "
            f"{claim.text} (evidence_ids: {claim.evidence_ids})"
        )
        lines += [f"- {failure}" for failure in check["failures"]]
    if uncited_amounts:
        lines.append(
            "These amounts in the answer are not supported by any claim: "
            + ", ".join(uncited_amounts)
            + ". Add a claim with evidence_ids for each one, or remove it from the answer."
        )
    lines.append(
        "Return the complete final answer again in the same JSON format. Correct each "
        "problem using only evidence already retrieved in this run, or remove the "
        "statement and state the limitation. Keep the claims that passed unchanged."
    )
    return "\n".join(lines)
