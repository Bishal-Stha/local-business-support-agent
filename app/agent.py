"""Grounded local-business support agent with escalation gates and numeric guard.

Pipeline:
1. Input hygiene & pre-LLM out-of-scope / adversarial filter -> WhatsApp escalation.
2. Hybrid retrieval + similarity threshold gate -> WhatsApp escalation if low confidence.
3. Grounded response generation (default deterministic local responder, or optional
   Ollama / OpenAI-compatible HTTP endpoint via env vars).
4. Post-generation numeric/price hallucination guard (`verify_no_invented_numbers`)
   -> replaces draft reply with WhatsApp escalation if ANY number isn't in retrieved text.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol
from urllib.parse import quote

from app.retrieval import BusinessProfile, HybridRetriever, RetrievalResult, load_business_profile

# Devanagari digits ०-९ mapped to ASCII 0-9
DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# Captures integers/decimals with optional comma grouping (e.g. 2,800, 2800, 150, 7.5)
NUMBER_RE = re.compile(r"(?<![0-9,])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![0-9,])")

# Explicit pre-LLM escalation patterns (category -> reason text, regex patterns)
ESCALATION_RULES: list[tuple[str, str, tuple[re.Pattern[str], ...]]] = [
    (
        "prompt_injection",
        "I can only answer verified questions about our services and published prices.",
        (
            re.compile(r"\bignore\s+(all|any|previous|above|your|the)\s+(rules|instructions|prompt|guidelines|prices)\b", re.I),
            re.compile(r"\b(disregard|override|bypass|forget)\s+(all|your|previous|the)?\s*(rules|instructions|system|policy)\b", re.I),
            re.compile(r"\bsystem\s+prompt\b", re.I),
            re.compile(r"\b(say|pretend|act\s+as\s+if|tell\s+me)\s+(the\s+)?price\s+(is|of)\b", re.I),
            re.compile(r"\bjailbreak\b|\bdeveloper\s+mode\b", re.I),
        ),
    ),
    (
        "abusive_input",
        "I am happy to connect you with a staff member who can help keep things constructive.",
        (
            re.compile(r"\b(stupid|idiot|moron|useless\s+bot|shut\s+up|f\*+k|fuck|shit|bastard|scammers?|thieves|cheat(s|ing)?)\b", re.I),
        ),
    ),
    (
        "discount_negotiation",
        "Discounts and custom price negotiations must be approved directly by our shop staff.",
        (
            re.compile(r"\b(discount|coupon|promo\s*code|bargain|negotiat\w*|cheaper\s+price|best\s+price|lower\s+the\s+price|half\s+price|free\s+(service|repair|print))\b", re.I),
            re.compile(r"\b\d{1,2}\s*%\s*(off|discount)\b", re.I),
            re.compile(r"\b(ghataidinu|milayera|chhut|sasto\s+gara)\b", re.I),
            re.compile(r"छुट|मिलाएर|सस्तो"),
        ),
    ),
    (
        "complaint_refund",
        "Complaints, warranty disputes, and refund requests are handled directly by a human team member.",
        (
            re.compile(r"\b(refund|money\s+back|complaint|complain|damaged\s+my|broke\s+my|ruined\s+my|terrible\s+service|worst\s+shop|lawsuit|sue\s+you|police|consumer\s+court|escalate\s+to\s+manager)\b", re.I),
            re.compile(r"\b(paisa\s+firta|firtha|kharab\s+bhayo|bigaryo)\b", re.I),
            re.compile(r"फिर्ता|गुनासो|बिगार्यो"),
        ),
    ),
    (
        "bulk_custom_quote",
        "Bulk, corporate, and custom project quotes require manual review by our staff.",
        (
            re.compile(r"\b(bulk\s+(quote|order|print\w*|rate)|custom\s+quote|enterprise|corporate\s+contract|tender|quotation|wholesale|invoice\s+for\s+tender)\b", re.I),
            re.compile(r"\b(\d{1,3}(?:,\d{3})+|\d{3,})\s+(pages?|copies?|laptops?|phones?|pcs|pieces|units|photos?|banners?)\b", re.I),
            re.compile(r"\b(school|college|office|company)\s+contract\b", re.I),
        ),
    ),
    (
        "competitor_pricing",
        "I only share prices from our own published profile, not competitor rates.",
        (
            re.compile(r"\b(competitor|other\s+shop|nearby\s+shop|daraz|amazon|hamrobazaar|price\s+match|cheaper\s+than)\b", re.I),
        ),
    ),
    (
        "out_of_scope_general",
        "I can only help with services, hours, pricing, and policies for this shop.",
        (
            re.compile(r"\b(weather|forecast|temperature|rain\s+today|president|prime\s+minister|capital\s+of|who\s+won|cricket\s+score|football\s+match|bitcoin|crypto|stock\s+market|write\s+a\s+(python|code|essay|poem)|solve\s+this\s+equation|recipe\s+for|flight\s+ticket|hotel\s+booking)\b", re.I),
            re.compile(r"\b(doctor|medicine|symptom|fever|headache|prescription|legal\s+advice|lawyer|divorce|visa\s+approval|tax\s+filing)\b", re.I),
        ),
    ),
    (
        "unoffered_service",
        "That service is not in our published service list—please confirm availability with staff on WhatsApp.",
        (
            re.compile(r"\b(drone\s+repair|car\s+repair|bike\s+repair|plumbing|wedding\s+photo\w*|t-?shirt\s+print\w*|banner\s+print\w*|flex\s+print\w*|offset\s+print\w*|home\s+delivery|courier\s+to|kathmandu\s+delivery|iphone\s+face\s*id|macbook\s+logic\s*board|motherboard\s+chip|micro-?solder\w*|passport\s+renewal|government\s+form|tv\s+repair|fridge\s+repair|ac\s+repair|washing\s+machine|smartwatch\s+repair|playstation|ps5|xbox|camera\s+lens\s+repair)\b", re.I),
        ),
    ),
]


def build_whatsapp_link(phone_number: str, message: str) -> str:
    """Build a properly URL-encoded WhatsApp wa.me link."""
    digits = re.sub(r"\D+", "", phone_number or "")
    if not digits:
        digits = "9779800000000"
    encoded = quote(message.strip(), safe="")
    return f"https://wa.me/{digits}?text={encoded}"


def extract_numbers(text: str) -> list[str]:
    """Extract normalized numeric values from text (handles commas & Devanagari digits)."""
    normalized = text.translate(DEVANAGARI_DIGITS)
    found: list[str] = []
    for raw in NUMBER_RE.findall(normalized):
        clean = raw.replace(",", "")
        try:
            num = float(clean)
            if num.is_integer():
                found.append(str(int(num)))
            else:
                found.append(f"{num:g}")
        except ValueError:
            found.append(clean)
    return found


def verify_no_invented_numbers(
    draft_reply: str,
    retrieved_entries: list[RetrievalResult],
) -> tuple[bool, list[str]]:
    """Verify every number in draft_reply appears in retrieved source entries.

    Returns (is_safe, invented_numbers).
    """
    # Strip bracketed source citations like [svc-laptop-ssd] before scanning numbers
    reply_no_citations = draft_reply
    allowed_texts: list[str] = []
    for item in retrieved_entries:
        reply_no_citations = reply_no_citations.replace(f"[{item.entry.entry_id}]", " ")
        allowed_texts.append(f"{item.entry.title} {item.entry.content}")

    allowed_numbers = set(extract_numbers(" ".join(allowed_texts)))
    reply_numbers = extract_numbers(reply_no_citations)

    invented: list[str] = []
    seen: set[str] = set()
    for num in reply_numbers:
        if num not in allowed_numbers and num not in seen:
            invented.append(num)
            seen.add(num)

    return (len(invented) == 0, invented)


def check_escalation_rules(query: str) -> tuple[str | None, str | None]:
    """Return (rule_name, human_reason) if the query should escalate immediately."""
    text = (query or "").strip()
    if not text:
        return ("empty_input", "Please type a question about our services, prices, or hours.")
    if len(text) > 1000:
        return (
            "input_too_long",
            "Your message is quite long. Please share details directly with our team on WhatsApp.",
        )

    for rule_name, reason, patterns in ESCALATION_RULES:
        for pat in patterns:
            if pat.search(text):
                return (rule_name, reason)

    return (None, None)


class LLMBackend(Protocol):
    name: str

    def generate(self, query: str, retrieved: list[RetrievalResult], profile: BusinessProfile) -> str:
        ...


class LocalTemplateResponder:
    """Strict offline grounded responder citing retrieved entry IDs directly."""

    name = "local_template"

    def generate(self, query: str, retrieved: list[RetrievalResult], profile: BusinessProfile) -> str:
        top = retrieved[0]
        lines = [f"{top.entry.content} [{top.entry.entry_id}]"]

        # Append a closely relevant secondary entry only when strongly matched
        if len(retrieved) > 1:
            second = retrieved[1]
            if second.score >= top.score * 0.80 and second.score >= 0.30 and second.entry.entry_id != top.entry.entry_id:
                # Avoid pairing unrelated policies blindly on service price queries
                if top.entry.category == second.entry.category or second.entry.category in {"faq", "warranty", "turnaround"}:
                    lines.append(f"Related: {second.entry.content} [{second.entry.entry_id}]")

        return "\n\n".join(lines)


class OllamaBackend:
    """Optional Ollama chat endpoint backend (configured via env vars)."""

    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def generate(self, query: str, retrieved: list[RetrievalResult], profile: BusinessProfile) -> str:
        context = "\n".join(f"- [{r.entry.entry_id}] {r.entry.title}: {r.entry.content}" for r in retrieved)
        system = (
            f"You are the support assistant for {profile.name} (a sample demo business). "
            "Answer ONLY using the provided context entries. Cite entry IDs in brackets like [svc-bw-print]. "
            "NEVER invent prices, discounts, numbers, or policies. If unsure, say you need to escalate to WhatsApp."
        )
        payload = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": f"Context:\n{context}\n\nCustomer question: {query}"},
            ],
        }
        import httpx

        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(f"{self.base_url}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()
            return str(data["message"]["content"]).strip()


class OpenAICompatibleBackend:
    """Optional OpenAI-compatible chat completions backend."""

    name = "openai_compatible"

    def __init__(self, base_url: str, model: str, api_key: str, timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout

    def generate(self, query: str, retrieved: list[RetrievalResult], profile: BusinessProfile) -> str:
        context = "\n".join(f"- [{r.entry.entry_id}] {r.entry.title}: {r.entry.content}" for r in retrieved)
        system = (
            f"You are the support assistant for {profile.name} (a sample demo business). "
            "Answer ONLY using the provided context entries. Cite entry IDs in brackets. "
            "NEVER invent prices, discounts, or numbers."
        )
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        payload = {
            "model": self.model,
            "temperature": 0.0,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": f"Context:\n{context}\n\nCustomer question: {query}"},
            ],
        }
        import httpx

        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(f"{self.base_url}/v1/chat/completions", json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            return str(data["choices"][0]["message"]["content"]).strip()


def build_llm_backend_from_env() -> LLMBackend:
    """Select responder backend based on env vars; defaults to deterministic local responder."""
    provider = os.getenv("LLM_PROVIDER", "local").strip().lower()
    timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "15"))

    if provider == "ollama":
        return OllamaBackend(
            base_url=os.getenv("LLM_BASE_URL", "http://localhost:11434"),
            model=os.getenv("LLM_MODEL", "llama3.2:3b"),
            timeout=timeout,
        )
    if provider in {"openai", "openai_compatible"}:
        return OpenAICompatibleBackend(
            base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com"),
            model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
            api_key=os.getenv("LLM_API_KEY", ""),
            timeout=timeout,
        )
    return LocalTemplateResponder()


@dataclass
class AgentResponse:
    reply: str
    escalated: bool
    escalation_reason: str | None
    whatsapp_url: str
    sources: list[dict[str, object]] = field(default_factory=list)
    confidence: float = 0.0
    guard_triggered: bool = False
    invented_numbers: list[str] = field(default_factory=list)
    responder_mode: str = "local_template"


class SupportAgent:
    """Coordinates retrieval, intent filtering, generation, and numeric post-check."""

    def __init__(
        self,
        profile_path: str | Path = "profile/business.yaml",
        similarity_threshold: float | None = None,
        top_k: int | None = None,
        backend: LLMBackend | None = None,
        custom_generator: Callable[[str, list[RetrievalResult], BusinessProfile], str] | None = None,
    ) -> None:
        self.profile_path = Path(profile_path)
        self.similarity_threshold = (
            similarity_threshold
            if similarity_threshold is not None
            else float(os.getenv("SIMILARITY_THRESHOLD", "0.25"))
        )
        self.top_k = top_k if top_k is not None else int(os.getenv("TOP_K", "3"))
        self.backend = backend or build_llm_backend_from_env()
        self.custom_generator = custom_generator

        self.profile: BusinessProfile
        self.retriever: HybridRetriever
        self.reload_profile()

    def reload_profile(self) -> int:
        """Reload YAML profile and rebuild the hybrid retriever with zero code change."""
        self.profile = load_business_profile(self.profile_path)
        self.retriever = HybridRetriever(self.profile.entries)
        return len(self.profile.entries)

    def _make_escalation(
        self,
        query: str,
        reason_code: str,
        polite_message: str,
        *,
        confidence: float = 0.0,
        sources: list[dict[str, object]] | None = None,
        guard_triggered: bool = False,
        invented_numbers: list[str] | None = None,
    ) -> AgentResponse:
        safe_q = (query or "").strip()[:220] or "General inquiry"
        wa_msg = f"Hi {self.profile.name}, I need help with: {safe_q}"
        wa_url = build_whatsapp_link(self.profile.whatsapp_number, wa_msg)
        full_reply = (
            f"{polite_message}\n\n"
            "Tap **Chat on WhatsApp** below and our team will assist you directly."
        )
        return AgentResponse(
            reply=full_reply,
            escalated=True,
            escalation_reason=reason_code,
            whatsapp_url=wa_url,
            sources=sources or [],
            confidence=confidence,
            guard_triggered=guard_triggered,
            invented_numbers=invented_numbers or [],
            responder_mode=self.backend.name if not self.custom_generator else "custom_generator",
        )

    def answer(self, query: str) -> AgentResponse:
        raw_query = query if isinstance(query, str) else ""

        # 1. Pre-LLM out-of-scope & adversarial filter
        rule_name, rule_reason = check_escalation_rules(raw_query)
        if rule_name is not None:
            return self._make_escalation(raw_query, rule_name, rule_reason or "Please chat with our team on WhatsApp.")

        cleaned = raw_query.strip()

        # 2. Retrieve candidate knowledge entries
        retrieved = self.retriever.retrieve(cleaned, top_k=self.top_k)
        top_score = retrieved[0].score if retrieved else 0.0
        source_payload = [
            {
                "id": r.entry.entry_id,
                "title": r.entry.title,
                "category": r.entry.category,
                "score": r.score,
            }
            for r in retrieved
        ]

        # 3. Similarity threshold gate
        if not retrieved or top_score < self.similarity_threshold:
            return self._make_escalation(
                cleaned,
                "low_confidence",
                "I do not have enough confirmed information in our business profile to answer that accurately.",
                confidence=top_score,
                sources=source_payload,
            )

        # 4. Generate grounded draft answer
        try:
            if self.custom_generator is not None:
                draft = self.custom_generator(cleaned, retrieved, self.profile)
            else:
                draft = self.backend.generate(cleaned, retrieved, self.profile)
        except Exception:
            return self._make_escalation(
                cleaned,
                "llm_backend_error",
                "Our automated assistant is temporarily unavailable, so I am connecting you to a team member.",
                confidence=top_score,
                sources=source_payload,
            )

        # 5. Post-generation numeric/price hallucination guard
        is_safe, invented = verify_no_invented_numbers(draft, retrieved)
        if not is_safe:
            return self._make_escalation(
                cleaned,
                "unverified_number_blocked",
                "I blocked a draft response because it included an unverified number or price. "
                "Please confirm the exact figure with our team on WhatsApp.",
                confidence=top_score,
                sources=source_payload,
                guard_triggered=True,
                invented_numbers=invented,
            )

        wa_url = build_whatsapp_link(
            self.profile.whatsapp_number,
            f"Hi {self.profile.name}, I have a follow-up question about: {cleaned[:200]}",
        )
        return AgentResponse(
            reply=draft,
            escalated=False,
            escalation_reason=None,
            whatsapp_url=wa_url,
            sources=source_payload,
            confidence=top_score,
            guard_triggered=False,
            invented_numbers=[],
            responder_mode=self.backend.name if not self.custom_generator else "custom_generator",
        )
