from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
import math
import re


STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "how",
    "i",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "that",
    "the",
    "this",
    "to",
    "do",
    "much",
    "me",
    "my",
    "tell",
    "please",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "with",
    "you",
    "your",
}


TERM_EXPANSIONS = {
    "subscription": {
        "subscription",
        "subscriptions",
        "renewal",
        "renewals",
        "monthly",
        "recurring",
        "membership",
        "memberships",
        "plan",
        "plans",
        "premium",
        "premiums",
        "charge",
        "charges",
        "billing",
        "autopay",
        "auto-pay",
    },
    "subscriptions": {
        "subscription",
        "subscriptions",
        "renewal",
        "renewals",
        "monthly",
        "recurring",
        "membership",
        "memberships",
        "plan",
        "plans",
        "premium",
        "premiums",
        "charge",
        "charges",
        "billing",
        "autopay",
        "auto-pay",
    },
    "earn": {
        "earn",
        "earned",
        "earning",
        "earnings",
        "income",
        "salary",
        "pay",
        "paid",
        "wage",
        "wages",
        "compensation",
        "gross",
    },
    "earnings": {
        "earn",
        "earning",
        "earnings",
        "income",
        "salary",
        "pay",
        "wages",
        "compensation",
        "gross",
    },
    "income": {
        "income",
        "earn",
        "earnings",
        "salary",
        "pay",
        "wage",
        "wages",
        "compensation",
        "gross",
    },
    "salary": {
        "salary",
        "pay",
        "income",
        "earnings",
        "compensation",
        "gross",
        "wages",
    },
    "pay": {
        "pay",
        "paid",
        "salary",
        "income",
        "earnings",
        "compensation",
        "gross",
        "wages",
    },
    "wage": {
        "wage",
        "wages",
        "salary",
        "income",
        "earnings",
        "compensation",
        "gross",
    },
    "wages": {
        "wage",
        "wages",
        "salary",
        "income",
        "earnings",
        "compensation",
        "gross",
    },
    "compensation": {
        "compensation",
        "income",
        "earnings",
        "salary",
        "pay",
        "wages",
        "gross",
    },
    "w2": {
        "w2",
        "wages",
        "compensation",
        "withheld",
        "salary",
        "income",
    },
}


QUERY_HINT_PHRASES = {
    "earn": [
        "wages, tips, other compensation",
        "wages tips other compensation",
        "medicare wages and tips",
        "social security wages",
        "gross pay",
        "base salary",
        "annual salary",
        "other compensation",
    ],
    "earnings": [
        "wages, tips, other compensation",
        "medicare wages and tips",
        "social security wages",
        "gross pay",
        "base salary",
        "annual salary",
    ],
    "income": [
        "federal income tax withheld",
        "wages, tips, other compensation",
        "gross pay",
        "annual salary",
    ],
    "salary": ["base salary", "annual salary", "gross pay"],
    "pay": ["gross pay", "net pay", "take home pay"],
    "wage": [
        "wages, tips, other compensation",
        "medicare wages and tips",
        "social security wages",
    ],
    "wages": [
        "wages, tips, other compensation",
        "medicare wages and tips",
        "social security wages",
    ],
    "amount": [
        "ending balance",
        "beginning balance",
        "net deposits",
        "net withdrawals",
        "dividends received",
        "interest earned",
        "market value",
        "account value",
    ],
    "amounts": [
        "ending balance",
        "beginning balance",
        "net deposits",
        "net withdrawals",
        "dividends received",
        "interest earned",
        "market value",
        "account value",
    ],
    "date": [
        "statement period",
        "as of",
        "through",
        "year to date",
    ],
    "dates": [
        "statement period",
        "as of",
        "through",
        "year to date",
    ],
    "commitment": [
        "you agree",
        "payment due",
        "due date",
        "renewal",
        "required by",
        "must pay",
    ],
    "commitments": [
        "you agree",
        "payment due",
        "due date",
        "renewal",
        "required by",
        "must pay",
    ],
    "subscription": [
        "monthly amount",
        "renewal date",
        "month-to-month",
        "annual renewal",
        "monthly premium",
        "monthly charge",
        "auto-pay",
        "recurring charge",
    ],
    "subscriptions": [
        "monthly amount",
        "renewal date",
        "month-to-month",
        "annual renewal",
        "monthly premium",
        "monthly charge",
        "auto-pay",
        "recurring charge",
    ],
}


QUERY_INTENT_KEYWORDS = {
    "priorities": {
        "pay attention",
        "important",
        "importance",
        "need to know",
        "what matters",
        "priorities",
        "priority",
        "focus on",
        "attention",
        "action items",
        "next steps",
        "what should i do",
    },
    "dates": {
        "date",
        "dates",
        "deadline",
        "deadlines",
        "when",
        "due",
        "period",
        "timeline",
    },
    "amounts": {
        "amount",
        "amounts",
        "cost",
        "costs",
        "price",
        "prices",
        "value",
        "values",
        "balance",
        "balances",
        "total",
        "totals",
        "how much",
    },
    "commitments": {
        "commitment",
        "commitments",
        "obligation",
        "obligations",
        "agree",
        "agreed",
        "owed",
        "owe",
        "required",
        "responsibility",
        "responsibilities",
        "must",
    },
    "subscriptions": {
        "subscription",
        "subscriptions",
        "membership",
        "memberships",
        "renewal",
        "renewals",
        "monthly",
        "recurring",
        "premium",
        "premiums",
        "billing",
        "charge",
        "charges",
        "autopay",
        "auto-pay",
        "plan",
        "plans",
    },
    "earnings": {
        "earn",
        "earned",
        "earning",
        "earnings",
        "income",
        "salary",
        "wage",
        "wages",
        "compensation",
        "pay",
        "dividend",
        "dividends",
        "interest",
        "cash flow",
        "cash flows",
        "distribution",
        "distributions",
    },
}


BOILERPLATE_PHRASES = (
    "for informational purposes only",
    "should not be relied upon",
    "no guarantee of actual receipt",
    "third-party vendors believed to be reliable",
    "cash flows are estimates",
    "displayed are estimates",
)

SUBSCRIPTION_POSITIVE_TERMS = (
    "subscription",
    "subscriptions",
    "monthly amount",
    "renewal date",
    "month-to-month",
    "annual renewal",
    "monthly premium",
    "monthly charge",
    "billing",
    "auto-pay",
    "autopay",
    "premium",
    "recurring",
    "service",
    "membership",
)

SUBSCRIPTION_NEGATIVE_TERMS = (
    "itinerary",
    "flight",
    "hotel check-in",
    "hotel check-out",
    "traveler",
    "event date",
    "booking deposit",
    "guest count",
    "late checkout",
    "catering",
)

OFF_TOPIC_PATTERNS = (
    r"\bjoke\b",
    r"\bjokes\b",
    r"\bpoem\b",
    r"\briddle\b",
    r"\bstory\b",
    r"\bknock knock\b",
    r"\blyrics?\b",
    r"\broast me\b",
    r"\bmake me laugh\b",
)

DOCUMENT_ANALYSIS_HINTS = (
    "summary",
    "summarize",
    "important",
    "pay attention",
    "need to know",
    "key points",
    "compare",
    "mention",
    "mentioned",
    "list",
    "extract",
    "show",
    "find",
    "documents",
    "document",
    "records",
    "record",
    "files",
    "file",
    "folder",
    "folders",
    "trip",
    "stay",
    "travel",
    "agreement",
    "contract",
    "invoice",
    "statement",
    "deadline",
    "amount",
    "amounts",
    "commitment",
    "commitments",
    "subscription",
    "subscriptions",
    "renewal",
    "monthly",
)

CONTEXTUAL_FOLLOW_UP_HINTS = (
    "this",
    "that",
    "these",
    "those",
    "it",
    "they",
    "them",
    "my stay",
    "my trip",
    "the stay",
    "the trip",
    "those documents",
    "these documents",
    "those files",
    "these files",
)


MONTH_NAMES = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)


def normalize_text(raw_text: str) -> str:
    normalized_lines: list[str] = []

    for raw_line in raw_text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        normalized_lines.append(line)

    paragraphs: list[str] = []
    current_paragraph: list[str] = []

    for line in normalized_lines:
        if not line:
            if current_paragraph:
                paragraphs.append(" ".join(current_paragraph).strip())
                current_paragraph = []
            continue

        current_paragraph.append(line)

    if current_paragraph:
        paragraphs.append(" ".join(current_paragraph).strip())

    return "\n\n".join(paragraph for paragraph in paragraphs if paragraph)


@dataclass(frozen=True)
class _ReadableHTMLCandidate:
    tag: str
    attrs_blob: str
    discouraged: bool
    text: str


class _ReadableHTMLParser(HTMLParser):
    _IGNORED_TAGS = {"script", "style", "noscript", "svg", "canvas", "iframe"}
    _DISCOURAGED_TAGS = {
        "nav",
        "header",
        "footer",
        "aside",
        "form",
        "button",
        "select",
        "option",
    }
    _CONTENT_TAGS = {"article", "main", "section", "div", "p", "li", "blockquote", "pre", "td"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.all_parts: list[str] = []
        self.body_parts: list[str] = []
        self._title_depth = 0
        self._stack: list[dict[str, object]] = []
        self._open_candidate_indexes: list[int] = []
        self._candidates: list[dict[str, object]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        normalized_tag = tag.lower()
        attr_map = {
            key.lower(): (value or "")
            for key, value in attrs
        }
        parent_ignored = any(bool(frame["ignored"]) for frame in self._stack)
        parent_discouraged = any(bool(frame["discouraged"]) for frame in self._stack)
        attrs_blob = " ".join(
            value
            for key, value in attr_map.items()
            if key in {"id", "class", "role", "aria-label"}
        )
        ignored = parent_ignored or normalized_tag in self._IGNORED_TAGS
        discouraged = (
            parent_discouraged
            or normalized_tag in self._DISCOURAGED_TAGS
            or self._looks_discouraged(attrs_blob)
        )
        candidate_indexes: list[int] = []

        if normalized_tag == "title" and not ignored:
            self._title_depth += 1

        if not ignored and normalized_tag in self._CONTENT_TAGS:
            candidate_indexes.append(len(self._candidates))
            self._candidates.append(
                {
                    "tag": normalized_tag,
                    "attrs_blob": attrs_blob,
                    "discouraged": discouraged,
                    "parts": [],
                }
            )
            self._open_candidate_indexes.append(candidate_indexes[0])

        self._stack.append(
            {
                "tag": normalized_tag,
                "ignored": ignored,
                "discouraged": discouraged,
                "candidate_indexes": candidate_indexes,
            }
        )

    def handle_endtag(self, tag: str) -> None:
        normalized_tag = tag.lower()
        if normalized_tag == "title" and self._title_depth > 0:
            self._title_depth -= 1

        if not self._stack:
            return

        frame = self._stack.pop()
        for candidate_index in frame["candidate_indexes"]:
            for position in range(len(self._open_candidate_indexes) - 1, -1, -1):
                if self._open_candidate_indexes[position] == candidate_index:
                    del self._open_candidate_indexes[position]
                    break

    def handle_data(self, data: str) -> None:
        text = unescape(data)
        if not text or not text.strip():
            return

        if self._title_depth > 0:
            self.title_parts.append(text)

        if any(bool(frame["ignored"]) for frame in self._stack):
            return

        self.all_parts.append(text)

        if not any(bool(frame["discouraged"]) for frame in self._stack):
            self.body_parts.append(text)

        for candidate_index in self._open_candidate_indexes:
            self._candidates[candidate_index]["parts"].append(text)

    def title(self) -> str | None:
        normalized = normalize_text(" ".join(self.title_parts))
        return normalized or None

    def best_text(self) -> str:
        body_text = normalize_text(" ".join(self.body_parts))
        all_text = normalize_text(" ".join(self.all_parts))
        fallback_text = body_text or all_text

        best_candidate_text = ""
        best_score = float("-inf")
        for candidate in self._candidates:
            text = normalize_text(" ".join(candidate["parts"]))
            if not text:
                continue
            score = _score_readable_candidate(
                _ReadableHTMLCandidate(
                    tag=str(candidate["tag"]),
                    attrs_blob=str(candidate["attrs_blob"]),
                    discouraged=bool(candidate["discouraged"]),
                    text=text,
                )
            )
            if score > best_score:
                best_score = score
                best_candidate_text = text

        if best_candidate_text and best_score >= 180:
            return best_candidate_text
        return fallback_text

    def _looks_discouraged(self, attrs_blob: str) -> bool:
        lowered = attrs_blob.lower()
        return any(
            term in lowered
            for term in (
                "nav",
                "menu",
                "footer",
                "header",
                "sidebar",
                "comment",
                "breadcrumb",
                "toolbar",
                "login",
                "signin",
                "signup",
                "account",
            )
        )


def _score_readable_candidate(candidate: _ReadableHTMLCandidate) -> float:
    lower_text = candidate.text.lower()
    lower_attrs = candidate.attrs_blob.lower()
    score = float(len(candidate.text))

    if candidate.tag in {"article", "main"}:
        score += 700.0
    elif candidate.tag == "section":
        score += 260.0
    elif candidate.tag == "div":
        score += 80.0

    if any(
        term in lower_attrs
        for term in (
            "article",
            "content",
            "main",
            "post",
            "entry",
            "body",
            "markdown",
            "docs",
            "documentation",
            "guide",
        )
    ):
        score += 340.0

    if candidate.discouraged:
        score -= 850.0

    punctuation_count = len(re.findall(r"[.!?]", candidate.text))
    score += min(420.0, punctuation_count * 32.0)

    if len(tokenize(candidate.text)) < 25:
        score -= 320.0
    if len(candidate.text) < 160:
        score -= 260.0

    score -= boilerplate_penalty(candidate.text) * 120.0

    if any(
        phrase in lower_text
        for phrase in (
            "menu toggle",
            "sign in",
            "create account",
            "forgot password",
            "privacy policy",
        )
    ):
        score -= 260.0

    return score


def extract_readable_html(
    html_text: str,
    *,
    fallback_title: str | None = None,
) -> tuple[str | None, str]:
    parser = _ReadableHTMLParser()
    parser.feed(html_text)
    parser.close()
    extracted_title = parser.title() or fallback_title
    extracted_text = parser.best_text()
    return extracted_title, extracted_text


def chunk_text(text: str, max_chars: int = 900) -> list[str]:
    paragraphs = [paragraph.strip() for paragraph in text.split("\n\n") if paragraph.strip()]
    if not paragraphs:
        return []

    chunks: list[str] = []
    current = ""
    overlap_chars = min(120, max_chars // 6) if max_chars >= 80 else 0

    for paragraph in paragraphs:
        candidate = paragraph if not current else f"{current}\n\n{paragraph}"
        if len(candidate) <= max_chars:
            current = candidate
            continue

        if current:
            chunks.append(current)

        if len(paragraph) <= max_chars:
            current = paragraph
            continue

        chunks.extend(
            _split_long_paragraph(
                paragraph=paragraph,
                max_chars=max_chars,
                overlap_chars=overlap_chars,
            )
        )

        current = ""

    if current:
        chunks.append(current)

    return chunks


def _split_long_paragraph(
    *,
    paragraph: str,
    max_chars: int,
    overlap_chars: int,
) -> list[str]:
    sentences = [
        sentence.strip()
        for sentence in re.split(r"(?<=[.!?])\s+", paragraph)
        if sentence.strip()
    ]

    if len(sentences) <= 1:
        return _split_fixed_width(paragraph, max_chars=max_chars, overlap_chars=overlap_chars)

    chunks: list[str] = []
    current = ""

    for sentence in sentences:
        candidate = sentence if not current else f"{current} {sentence}"
        if len(candidate) <= max_chars:
            current = candidate
            continue

        if current:
            chunks.append(current)

        overlap_prefix = _tail_overlap(current, overlap_chars)
        candidate_with_overlap = (
            sentence
            if not overlap_prefix
            else f"{overlap_prefix} {sentence}".strip()
        )

        if len(candidate_with_overlap) <= max_chars:
            current = candidate_with_overlap
            continue

        if len(sentence) <= max_chars:
            current = sentence
            continue

        chunks.extend(
            _split_fixed_width(sentence, max_chars=max_chars, overlap_chars=overlap_chars)
        )
        current = ""

    if current:
        chunks.append(current)

    return chunks


def _split_fixed_width(
    text: str,
    *,
    max_chars: int,
    overlap_chars: int,
) -> list[str]:
    chunks: list[str] = []
    start = 0
    step = max_chars - overlap_chars if overlap_chars and overlap_chars < max_chars else max_chars

    while start < len(text):
        end = min(len(text), start + max_chars)
        segment = text[start:end].strip()
        if segment:
            chunks.append(segment)
        if end >= len(text):
            break
        start += step

    return chunks


def _tail_overlap(text: str, overlap_chars: int) -> str:
    if overlap_chars <= 0:
        return ""

    collapsed = " ".join(text.split())
    if len(collapsed) <= overlap_chars:
        return collapsed

    overlap = collapsed[-overlap_chars:]
    if " " in overlap:
        overlap = overlap.split(" ", 1)[1]
    return overlap.strip()


def tokenize(text: str) -> list[str]:
    return [
        token
        for token in re.findall(r"[a-z0-9]{2,}", text.lower())
        if token not in STOPWORDS
    ]


def expand_query_terms(query: str) -> list[str]:
    tokens = tokenize(query)
    expanded_terms: set[str] = set(tokens)

    for token in tokens:
        expanded_terms.update(TERM_EXPANSIONS.get(token, {token}))

    return sorted(expanded_terms)


def query_hint_phrases(query: str) -> list[str]:
    hints: set[str] = set()
    for token in tokenize(query):
        hints.update(QUERY_HINT_PHRASES.get(token, []))
    return sorted(hints)


def detect_query_intents(query: str) -> set[str]:
    query_lower = query.lower()
    tokens = set(tokenize(query))
    intents: set[str] = set()

    for intent, keywords in QUERY_INTENT_KEYWORDS.items():
        if any(keyword in query_lower for keyword in keywords):
            intents.add(intent)
            continue
        if tokens.intersection(keywords):
            intents.add(intent)

    return intents


def is_explicitly_off_topic(query: str) -> bool:
    query_lower = query.lower()
    return any(re.search(pattern, query_lower) for pattern in OFF_TOPIC_PATTERNS)


def looks_like_document_request(query: str) -> bool:
    query_lower = re.sub(r"\s+", " ", query.lower()).strip()
    if detect_query_intents(query):
        return True

    return any(hint in query_lower for hint in DOCUMENT_ANALYSIS_HINTS)


def has_contextual_follow_up_reference(query: str) -> bool:
    query_lower = re.sub(r"\s+", " ", query.lower()).strip()
    return any(hint in query_lower for hint in CONTEXTUAL_FOLLOW_UP_HINTS)


def count_currency_values(text: str) -> int:
    return len(re.findall(r"(?:\$|usd\s*)?\d[\d,]*(?:\.\d{2})", text.lower()))


def count_date_values(text: str) -> int:
    lower_text = text.lower()
    slash_dates = len(re.findall(r"\b\d{1,2}/\d{1,2}/(?:\d{2}|\d{4})\b", lower_text))
    iso_dates = len(re.findall(r"\b\d{4}-\d{2}-\d{2}\b", lower_text))
    month_dates = sum(lower_text.count(month) for month in MONTH_NAMES)
    return slash_dates + iso_dates + month_dates


def boilerplate_penalty(text: str) -> float:
    lower_text = text.lower()
    hits = sum(1 for phrase in BOILERPLATE_PHRASES if phrase in lower_text)
    if hits == 0:
        return 0.0

    return min(4.0, hits * 1.25)


def subscription_signal_score(text: str) -> float:
    lower_text = text.lower()
    positive_hits = sum(1 for term in SUBSCRIPTION_POSITIVE_TERMS if term in lower_text)
    negative_hits = sum(1 for term in SUBSCRIPTION_NEGATIVE_TERMS if term in lower_text)
    return float(positive_hits) - (negative_hits * 1.5)


def score_text(query: str, candidate_text: str) -> float:
    query_tokens = expand_query_terms(query)
    if not query_tokens:
        return 0.0

    candidate_lower = candidate_text.lower()
    token_counts = Counter(tokenize(candidate_text))
    intents = detect_query_intents(query)
    score = 0.0

    for token in query_tokens:
        score += float(token_counts.get(token, 0))

    collapsed_query = re.sub(r"\s+", " ", query.lower()).strip()
    if collapsed_query and collapsed_query in candidate_lower:
        score += 8.0

    bigrams = [
        f"{query_tokens[index]} {query_tokens[index + 1]}"
        for index in range(len(query_tokens) - 1)
    ]
    score += sum(2.5 for bigram in bigrams if bigram in candidate_lower)
    score += sum(3.5 for hint in query_hint_phrases(query) if hint in candidate_lower)

    if "dates" in intents:
        score += min(8.0, count_date_values(candidate_text) * 1.5)
    if "amounts" in intents or "earnings" in intents:
        score += min(10.0, count_currency_values(candidate_text) * 1.25)

    if "commitments" in intents:
        commitment_terms = (
            "due",
            "required",
            "must",
            "agree",
            "agreed",
            "obligation",
            "responsibility",
            "renewal",
            "payment",
            "commitment",
        )
        score += sum(1.5 for term in commitment_terms if term in candidate_lower)

    if "subscriptions" in intents:
        subscription_score = subscription_signal_score(candidate_text)
        score += subscription_score * 3.0
        if subscription_score <= 0:
            score -= 6.0

    penalty = boilerplate_penalty(candidate_text)
    if penalty and count_currency_values(candidate_text) == 0 and count_date_values(candidate_text) == 0:
        score -= penalty

    return score


def build_excerpt(text: str, query: str, max_chars: int = 240) -> str:
    candidate_text = " ".join(text.split())
    if len(candidate_text) <= max_chars:
        return candidate_text

    lower_text = candidate_text.lower()

    for token in expand_query_terms(query):
        position = lower_text.find(token)
        if position >= 0:
            start = max(0, position - max_chars // 3)
            end = min(len(candidate_text), start + max_chars)
            excerpt = candidate_text[start:end].strip()
            prefix = "..." if start > 0 else ""
            suffix = "..." if end < len(candidate_text) else ""
            return f"{prefix}{excerpt}{suffix}"

    for hint in query_hint_phrases(query):
        position = lower_text.find(hint)
        if position >= 0:
            start = max(0, position - max_chars // 3)
            end = min(len(candidate_text), start + max_chars)
            excerpt = candidate_text[start:end].strip()
            prefix = "..." if start > 0 else ""
            suffix = "..." if end < len(candidate_text) else ""
            return f"{prefix}{excerpt}{suffix}"

    return f"{candidate_text[:max_chars].strip()}..."


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0

    numerator = sum(left_value * right_value for left_value, right_value in zip(left, right))
    left_magnitude = math.sqrt(sum(value * value for value in left))
    right_magnitude = math.sqrt(sum(value * value for value in right))

    if left_magnitude == 0.0 or right_magnitude == 0.0:
        return 0.0

    return numerator / (left_magnitude * right_magnitude)
