"""YAML business profile loader and hybrid TF-IDF + token-overlap retriever.

Handles English, Roman Nepali, Devanagari, and mixed-script queries using
word n-grams combined with Unicode character n-grams (`char_wb`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

TOKEN_RE = re.compile(r"[\w\u0900-\u097F]+", re.UNICODE)


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _tokenize(text: str) -> set[str]:
    return {t for t in TOKEN_RE.findall(text.lower()) if len(t) >= 2}


def _fmt_npr(amount: int | float) -> str:
    if isinstance(amount, float) and not amount.is_integer():
        return f"NPR {amount:,.2f}"
    return f"NPR {int(amount):,}"


@dataclass(frozen=True)
class KnowledgeEntry:
    """Single structured, retrievable chunk built from the business YAML."""

    entry_id: str
    category: str  # business | hours | payment | turnaround | warranty | service | faq
    title: str
    content: str
    keywords: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def search_text(self) -> str:
        kw = " ".join(self.keywords)
        # Repeat title & keywords lightly to anchor short queries like "color print price"
        return _normalize_text(f"{self.title} {self.title} {self.content} {kw} {kw}")

    @property
    def keyword_tokens(self) -> set[str]:
        return _tokenize(f"{self.title} {' '.join(self.keywords)}")

    @property
    def all_tokens(self) -> set[str]:
        return _tokenize(f"{self.title} {self.content} {' '.join(self.keywords)}")


@dataclass(frozen=True)
class RetrievalResult:
    entry: KnowledgeEntry
    score: float
    word_score: float
    char_score: float
    overlap_score: float


@dataclass
class BusinessProfile:
    """Parsed business profile with metadata and retrievable entries."""

    name: str
    is_sample: bool
    tagline: str
    city: str
    address: str
    landmark: str
    whatsapp_number: str
    email: str
    note: str
    raw: dict[str, Any]
    entries: list[KnowledgeEntry]


def load_business_profile(profile_path: str | Path) -> BusinessProfile:
    """Load and validate the single-file YAML business knowledge base."""
    path = Path(profile_path)
    if not path.exists():
        raise FileNotFoundError(f"Business profile not found: {path}")

    with path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}

    biz = raw.get("business") or {}
    entries: list[KnowledgeEntry] = []

    # Business overview / location
    biz_name = str(biz.get("name", "Sample Local Business"))
    address = str(biz.get("address", ""))
    landmark = str(biz.get("landmark", ""))
    city = str(biz.get("city", ""))
    tagline = str(biz.get("tagline", ""))
    entries.append(
        KnowledgeEntry(
            entry_id="biz-info",
            category="business",
            title=biz_name,
            content=(
                f"{biz_name} offers {tagline}. Located at {address} ({landmark}), {city}. "
                f"Note: {biz.get('note', 'Sample profile.')}"
            ),
            keywords=("shop", "business", "about", "services", "location", "address", "itahari", "name"),
            metadata={"city": city, "address": address},
        )
    )

    # Opening hours
    hours = raw.get("hours") or {}
    if hours:
        hours_text = (
            f"Opening hours: {hours.get('schedule', '')}. "
            f"Closed on: {hours.get('closed_on', 'None listed')}. "
            f"{hours.get('lunch_break', '')}"
        ).strip()
        entries.append(
            KnowledgeEntry(
                entry_id="policy-hours",
                category="hours",
                title="Opening Hours",
                content=hours_text,
                keywords=tuple(str(k) for k in hours.get("keywords", ())),
            )
        )

    # Payment methods
    payment = raw.get("payment_methods") or {}
    if payment:
        methods = ", ".join(str(m) for m in payment.get("accepted", []))
        pay_text = f"Accepted payment methods: {methods}. {payment.get('notes', '')}".strip()
        entries.append(
            KnowledgeEntry(
                entry_id="policy-payment",
                category="payment",
                title="Payment Methods",
                content=pay_text,
                keywords=tuple(str(k) for k in payment.get("keywords", ())),
            )
        )

    # Turnaround times
    turnaround = raw.get("turnaround") or {}
    if turnaround:
        t_text = f"{turnaround.get('summary', '')} {turnaround.get('express', '')}".strip()
        entries.append(
            KnowledgeEntry(
                entry_id="policy-turnaround",
                category="turnaround",
                title="Turnaround Times",
                content=t_text,
                keywords=tuple(str(k) for k in turnaround.get("keywords", ())),
            )
        )

    # Warranty policy
    warranty = raw.get("warranty") or {}
    if warranty:
        w_text = (
            f"{warranty.get('summary', '')} Exclusions: {warranty.get('exclusions', '')}"
        ).strip()
        entries.append(
            KnowledgeEntry(
                entry_id="policy-warranty",
                category="warranty",
                title="Warranty Policy",
                content=w_text,
                keywords=tuple(str(k) for k in warranty.get("keywords", ())),
            )
        )

    # Services with exact NPR pricing
    for svc in raw.get("services") or []:
        svc_id = str(svc["id"])
        name = str(svc["name"])
        price = svc["price_npr"]
        unit = str(svc.get("unit", ""))
        svc_turnaround = str(svc.get("turnaround", ""))
        details = str(svc.get("details", ""))

        price_str = _fmt_npr(price)
        parts = [f"{name}: {price_str} ({unit})."]
        if details:
            parts.append(details)
        if svc_turnaround:
            parts.append(f"Typical turnaround: {svc_turnaround}.")

        extra_prices = svc.get("extra_prices") or []
        keywords = [str(k) for k in svc.get("keywords", ())]
        keywords.extend(["price", "cost", "rate", "npr", "rs", "fee", "charge", "कति", "मूल्य"])

        entries.append(
            KnowledgeEntry(
                entry_id=svc_id,
                category="service",
                title=name,
                content=" ".join(parts),
                keywords=tuple(dict.fromkeys(keywords)),
                metadata={
                    "price_npr": price,
                    "unit": unit,
                    "turnaround": svc_turnaround,
                    "extra_prices": extra_prices,
                },
            )
        )

    # FAQ entries
    for faq in raw.get("faqs") or []:
        faq_id = str(faq["id"])
        question = str(faq["question"])
        answer = str(faq["answer"])
        entries.append(
            KnowledgeEntry(
                entry_id=faq_id,
                category="faq",
                title=question,
                content=answer,
                keywords=tuple(str(k) for k in faq.get("keywords", ())),
            )
        )

    return BusinessProfile(
        name=biz_name,
        is_sample=bool(biz.get("is_sample", True)),
        tagline=tagline,
        city=city,
        address=address,
        landmark=landmark,
        whatsapp_number=str(biz.get("whatsapp_number", "9779800000000")),
        email=str(biz.get("email", "demo@example.invalid")),
        note=str(biz.get("note", "")),
        raw=raw,
        entries=entries,
    )


class HybridRetriever:
    """Hybrid word TF-IDF + char_wb TF-IDF + keyword/token overlap retriever."""

    def __init__(self, entries: list[KnowledgeEntry]) -> None:
        if not entries:
            raise ValueError("Cannot build retriever with empty entries list")
        self.entries = entries
        corpus = [e.search_text for e in entries]

        self._word_vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            token_pattern=r"(?u)[\w\u0900-\u097F]{2,}",
            sublinear_tf=True,
        )
        self._char_vectorizer = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            sublinear_tf=True,
        )
        self._word_matrix = self._word_vectorizer.fit_transform(corpus)
        self._char_matrix = self._char_vectorizer.fit_transform(corpus)

    def retrieve(self, query: str, top_k: int = 3) -> list[RetrievalResult]:
        cleaned = _normalize_text(query)
        if not cleaned:
            return []

        q_word = self._word_vectorizer.transform([cleaned])
        q_char = self._char_vectorizer.transform([cleaned])

        word_sims = cosine_similarity(q_word, self._word_matrix).ravel()
        char_sims = cosine_similarity(q_char, self._char_matrix).ravel()

        q_tokens = _tokenize(cleaned)
        # Filter ultra-generic query tokens when measuring keyword recall
        generic = {"what", "when", "where", "how", "much", "does", "your", "shop", "have", "can", "you", "the", "for", "and", "with", "cost", "price", "rate", "npr", "rs", "is", "are", "in", "on", "of", "to", "do", "please", "tell", "me", "kati", "parcha", "ho", "छ", "कति", "पर्छ", "को", "हो"}
        specific_q = q_tokens - generic

        results: list[RetrievalResult] = []
        for idx, entry in enumerate(self.entries):
            overlap = 0.0
            if q_tokens:
                kw_hits = len(q_tokens & entry.keyword_tokens)
                all_hits = len(q_tokens & entry.all_tokens)
                specific_hits = len(specific_q & entry.all_tokens) if specific_q else all_hits
                denom = max(len(specific_q), 1) if specific_q else len(q_tokens)
                overlap = min(1.0, (0.55 * (specific_hits / denom)) + (0.45 * min(kw_hits / max(len(q_tokens), 1), 1.0)))

            # Blend keeps char_wb helpful for typos & Devanagari while rewarding exact terms
            score = float(0.45 * word_sims[idx] + 0.30 * char_sims[idx] + 0.25 * overlap)
            results.append(
                RetrievalResult(
                    entry=entry,
                    score=round(score, 4),
                    word_score=round(float(word_sims[idx]), 4),
                    char_score=round(float(char_sims[idx]), 4),
                    overlap_score=round(float(overlap), 4),
                )
            )

        results.sort(key=lambda r: r.score, reverse=True)
        return results[: max(top_k, 1)]
