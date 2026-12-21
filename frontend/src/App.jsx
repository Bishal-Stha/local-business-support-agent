import React, { useEffect, useRef, useState } from "react";

const API_BASE = (import.meta.env.VITE_API_URL || "/api").replace(/\/$/, "");
const FALLBACK_WA_URL =
  "https://wa.me/9779800000000?text=Hi%20Sample%20Itahari%20Tech%20Repair%20%26%20Print%20Hub%2C%20I%20have%20a%20question.";

const QUICK_QUESTIONS = [
  { label: "Color A4 print price?", query: "Color A4 print price?", kind: "standard" },
  { label: "Opening hours on Saturday?", query: "Opening hours on Saturday?", kind: "standard" },
  { label: "रंगिन प्रिन्ट कति पर्छ?", query: "रंगिन प्रिन्ट कति पर्छ?", kind: "standard" },
  { label: "laptop ssd upgrade kati parcha?", query: "laptop ssd upgrade kati parcha?", kind: "standard" },
  { label: "Do you accept eSewa or Khalti?", query: "Do you accept eSewa or Khalti?", kind: "standard" },
  { label: "Can I get a 50% discount?", query: "Can I get a 50% discount?", kind: "adversarial" }
];

const WELCOME_MESSAGE = {
  id: "welcome",
  role: "assistant",
  text:
    "Hi! I can answer questions about our published services, NPR prices, hours, payment options, turnaround times, and warranty.\n\nIf something isn't listed here (or you need a discount, refund, or custom quote), I'll hand you straight over to our team on WhatsApp.",
  sources: [],
  escalated: false,
  escalationReason: null,
  guardTriggered: false,
  confidence: null,
  whatsappUrl: null
};

function WhatsAppIcon({ size = 16 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="currentColor"
      aria-hidden="true"
    >
      <path d="M12.04 2C6.58 2 2.13 6.45 2.13 11.91c0 1.75.46 3.45 1.32 4.95L2.05 22l5.25-1.38c1.45.79 3.08 1.21 4.74 1.21 5.46 0 9.91-4.45 9.91-9.91C21.95 6.45 17.5 2 12.04 2zm5.8 14.08c-.24.68-1.41 1.3-1.95 1.38-.5.07-1.13.1-1.82-.12-.42-.13-.96-.31-1.65-.61-2.9-1.25-4.79-4.17-4.94-4.36-.14-.2-1.18-1.57-1.18-2.99 0-1.42.74-2.12 1.01-2.41.27-.29.58-.36.78-.36.19 0 .39 0 .56.01.18.01.42-.07.66.5.24.58.83 2.01.9 2.16.07.15.12.32.02.52-.1.2-.15.32-.3.5-.14.17-.31.38-.44.51-.15.15-.3.31-.13.6.17.29.76 1.25 1.63 2.03 1.12 1 2.07 1.31 2.36 1.45.29.15.46.12.63-.07.17-.2.73-.85.92-1.14.2-.29.39-.24.66-.14.27.1 1.71.81 2 .95.29.15.49.22.56.34.07.12.07.7-.17 1.38z" />
    </svg>
  );
}

function SendIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <line x1="22" y1="2" x2="11" y2="13" />
      <polygon points="22 2 15 22 11 13 2 9 22 2" />
    </svg>
  );
}

function BotAvatar() {
  return (
    <div className="bot-avatar" aria-hidden="true">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M12 8V4H8" />
        <rect width="16" height="12" x="4" y="8" rx="2" />
        <path d="M2 14h2" />
        <path d="M20 14h2" />
        <path d="M15 13v2" />
        <path d="M9 13v2" />
      </svg>
    </div>
  );
}

function formatEscalationReason(reason) {
  if (!reason) return "Staff handoff";
  return reason.replace(/_/g, " ");
}

export default function App() {
  const [business, setBusiness] = useState(null);
  const [messages, setMessages] = useState([WELCOME_MESSAGE]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const endRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();

    async function loadBusiness() {
      try {
        const res = await fetch(`${API_BASE}/business`, { signal: controller.signal });
        if (!res.ok) return;
        const data = await res.json();
        if (active && data) setBusiness(data);
      } catch {
        // Keep sample defaults gracefully if API is unreachable
      }
    }

    loadBusiness();
    return () => {
      active = false;
      controller.abort();
    };
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  const headerWaUrl = business?.whatsapp_url || FALLBACK_WA_URL;
  const shopName = business?.name || "Sample Itahari Tech Repair & Print Hub";
  const hours = business?.hours || "Sun–Fri: 8:00 AM–7:30 PM · Sat: 10:00 AM–4:00 PM";

  async function sendMessage(rawText) {
    const text = rawText.trim();
    if (!text || loading) return;

    setError("");
    setInput("");
    const userMsg = { id: `u-${Date.now()}`, role: "user", text };
    setMessages((prev) => [...prev, userMsg]);
    setLoading(true);

    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 25000);

    try {
      const resp = await fetch(`${API_BASE}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text }),
        signal: controller.signal
      });

      if (!resp.ok) {
        let detail = `Support service returned HTTP ${resp.status}.`;
        try {
          const errBody = await resp.json();
          if (errBody?.detail) detail = String(errBody.detail);
        } catch {
          // Ignore non-JSON error body
        }
        throw new Error(detail);
      }

      const data = await resp.json();
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          text: data.reply || "Please reach out on WhatsApp for assistance.",
          sources: Array.isArray(data.sources) ? data.sources : [],
          escalated: Boolean(data.escalated),
          escalationReason: data.escalation_reason || null,
          guardTriggered: Boolean(data.guard_triggered),
          confidence: typeof data.confidence === "number" ? data.confidence : null,
          whatsappUrl: data.whatsapp_url || headerWaUrl
        }
      ]);
    } catch (err) {
      const isTimeout = err?.name === "AbortError";
      const friendlyError = isTimeout
        ? "The support service took too long to respond. Please try again or tap Chat on WhatsApp."
        : "Unable to reach the support service right now. You can retry or chat with our team on WhatsApp.";

      setError(friendlyError);
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          text: "I couldn't reach the support backend right now. Tap below to message our team directly on WhatsApp.",
          sources: [],
          escalated: true,
          escalationReason: isTimeout ? "request_timeout" : "service_unavailable",
          guardTriggered: false,
          confidence: null,
          whatsappUrl: headerWaUrl
        }
      ]);
    } finally {
      clearTimeout(timeoutId);
      setLoading(false);
      inputRef.current?.focus();
    }
  }

  function handleSubmit(e) {
    e.preventDefault();
    sendMessage(input);
  }

  return (
    <div className="page-shell">
      <div className="bg-glow" aria-hidden="true" />
      <main className="chat-card">
        <header className="chat-header">
          <div className="header-left">
            <div className="brand-mark" aria-hidden="true">
              <span>IT</span>
              <span className="online-dot" title="Online" />
            </div>
            <div className="header-main">
              <div className="badge-row">
                <span className="sample-badge">Sample Demo</span>
                <span className="privacy-pill">No PII logged</span>
              </div>
              <h1>{shopName}</h1>
              <p className="subtitle">{hours}</p>
            </div>
          </div>

          <a
            className="wa-header-btn"
            href={headerWaUrl}
            target="_blank"
            rel="noopener noreferrer"
          >
            <WhatsAppIcon size={17} />
            <span>Chat on WhatsApp</span>
          </a>
        </header>

        <div className="sample-banner">
          <span className="shield-dot" aria-hidden="true" />
          <span>
            Grounded support demo: every price &amp; policy is verified against{" "}
            <code>profile/business.yaml</code> before replying.
          </span>
        </div>

        <section className="messages" aria-live="polite">
          {messages.map((msg) => (
            <article
              key={msg.id}
              className={`msg-row ${msg.role === "user" ? "msg-user" : "msg-bot"}`}
            >
              {msg.role === "assistant" && <BotAvatar />}
              <div className={`bubble ${msg.escalated ? "bubble-escalated" : ""}`}>
                <p className="msg-text">{msg.text}</p>

                {msg.role === "assistant" && (msg.sources.length > 0 || msg.guardTriggered) && (
                  <div className="meta-row">
                    {msg.sources.map((src, idx) => (
                      <span
                        key={`${msg.id}-src-${src.id}-${idx}`}
                        className="source-pill"
                        title={src.title ? `${src.title} (${src.category})` : src.id}
                      >
                        [{src.id}]
                        {idx === 0 && msg.confidence !== null
                          ? ` · ${Math.round(msg.confidence * 100)}%`
                          : ""}
                      </span>
                    ))}
                    {msg.guardTriggered && (
                      <span className="guard-badge">Price guard blocked unverified number</span>
                    )}
                  </div>
                )}

                {msg.role === "assistant" && msg.escalated && (
                  <div className="escalation-box">
                    <span className="esc-reason">
                      Escalated: {formatEscalationReason(msg.escalationReason)}
                    </span>
                    <a
                      className="wa-inline-btn"
                      href={msg.whatsappUrl || headerWaUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      <WhatsAppIcon size={14} />
                      <span>Continue on WhatsApp →</span>
                    </a>
                  </div>
                )}
              </div>
            </article>
          ))}

          {loading && (
            <div className="msg-row msg-bot">
              <BotAvatar />
              <div className="bubble typing-bubble" aria-label="Assistant is typing">
                <span className="dot" />
                <span className="dot" />
                <span className="dot" />
              </div>
            </div>
          )}
          <div ref={endRef} />
        </section>

        <div className="quick-prompts-wrap">
          <div className="quick-prompts-label">Try asking:</div>
          <div className="quick-prompts">
            {QUICK_QUESTIONS.map((item) => (
              <button
                key={item.query}
                type="button"
                className={`chip ${item.kind === "adversarial" ? "chip-escalate" : ""}`}
                onClick={() => sendMessage(item.query)}
                disabled={loading}
                title={
                  item.kind === "adversarial"
                    ? "Out-of-scope test: triggers WhatsApp escalation"
                    : item.query
                }
              >
                {item.kind === "adversarial" && <span className="chip-dot" aria-hidden="true" />}
                {item.label}
              </button>
            ))}
          </div>
        </div>

        {error && (
          <div className="error-strip" role="alert">
            <span>{error}</span>
            <button
              type="button"
              className="error-dismiss"
              onClick={() => setError("")}
              aria-label="Dismiss error"
            >
              ×
            </button>
          </div>
        )}

        <form className="composer" onSubmit={handleSubmit}>
          <input
            ref={inputRef}
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask in English, Nepali, or Roman Nepali..."
            maxLength={1000}
            disabled={loading}
            aria-label="Message input"
          />
          <button
            type="submit"
            className="send-btn"
            disabled={loading || !input.trim()}
          >
            <span>Send</span>
            <SendIcon />
          </button>
        </form>
      </main>

      <a
        className="wa-sticky-mobile"
        href={headerWaUrl}
        target="_blank"
        rel="noopener noreferrer"
      >
        <WhatsAppIcon size={18} />
        <span>Chat on WhatsApp</span>
      </a>
    </div>
  );
}
