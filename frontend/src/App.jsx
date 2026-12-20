import React, { useEffect, useRef, useState } from "react";

const API_BASE = (import.meta.env.VITE_API_URL || "/api").replace(/\/$/, "");
const FALLBACK_WA_URL =
  "https://wa.me/9779800000000?text=Hi%20Sample%20Itahari%20Tech%20Repair%20%26%20Print%20Hub%2C%20I%20have%20a%20question.";

const QUICK_QUESTIONS = [
  "Color A4 print price?",
  "Opening hours on Saturday?",
  "रंगिन प्रिन्ट कति पर्छ?",
  "laptop ssd upgrade kati parcha?",
  "Do you accept eSewa or Khalti?",
  "Can I get a 50% discount?"
];

const WELCOME_MESSAGE = {
  id: "welcome",
  role: "assistant",
  text:
    "Hi! I can answer questions about our published services, NPR prices, hours, payment options, turnaround times, and warranty.\n\nIf something isn't listed here (or you need a discount, refund, or custom quote), I'll pass you straight to our team on WhatsApp.",
  sources: [],
  escalated: false,
  escalationReason: null,
  guardTriggered: false,
  confidence: null,
  whatsappUrl: null
};

export default function App() {
  const [business, setBusiness] = useState(null);
  const [messages, setMessages] = useState([WELCOME_MESSAGE]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const endRef = useRef(null);

  useEffect(() => {
    let active = true;
    fetch(`${API_BASE}/business`)
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (active && data) setBusiness(data);
      })
      .catch(() => {
        // Keep friendly sample defaults when API isn't started yet
      });
    return () => {
      active = false;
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

    try {
      const resp = await fetch(`${API_BASE}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text })
      });
      if (!resp.ok) {
        throw new Error(`Request failed (${resp.status})`);
      }
      const data = await resp.json();
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          text: data.reply,
          sources: data.sources || [],
          escalated: Boolean(data.escalated),
          escalationReason: data.escalation_reason,
          guardTriggered: Boolean(data.guard_triggered),
          confidence: typeof data.confidence === "number" ? data.confidence : null,
          whatsappUrl: data.whatsapp_url || headerWaUrl
        }
      ]);
    } catch {
      setError("Could not reach the support API. Start FastAPI on port 8000 or use WhatsApp directly.");
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          text: "I could not connect to the backend right now. Please tap Chat on WhatsApp to reach the team directly.",
          sources: [],
          escalated: true,
          escalationReason: "network_error",
          guardTriggered: false,
          confidence: null,
          whatsappUrl: headerWaUrl
        }
      ]);
    } finally {
      setLoading(false);
    }
  }

  function handleSubmit(e) {
    e.preventDefault();
    sendMessage(input);
  }

  return (
    <div className="page-shell">
      <div className="chat-card">
        <header className="chat-header">
          <div className="header-main">
            <div className="badge-row">
              <span className="sample-badge">Sample Demo Profile</span>
              <span className="privacy-pill">No PII logged</span>
            </div>
            <h1>{shopName}</h1>
            <p className="subtitle">{hours}</p>
          </div>
          <a
            className="wa-header-btn"
            href={headerWaUrl}
            target="_blank"
            rel="noopener noreferrer"
          >
            Chat on WhatsApp
          </a>
        </header>

        <div className="sample-banner">
          Fictional sample business profile with placeholder WhatsApp number (demo only). Every price is verified against{" "}
          <code>profile/business.yaml</code> before replying.
        </div>

        <section className="messages" aria-live="polite">
          {messages.map((msg) => (
            <article
              key={msg.id}
              className={`msg-row ${msg.role === "user" ? "msg-user" : "msg-bot"}`}
            >
              <div className={`bubble ${msg.escalated ? "bubble-escalated" : ""}`}>
                <p className="msg-text">{msg.text}</p>

                {msg.role === "assistant" && msg.sources.length > 0 && (
                  <div className="meta-row">
                    <span className="source-badge">
                      Source: {msg.sources[0].id}
                      {msg.confidence !== null ? ` · ${msg.confidence.toFixed(2)}` : ""}
                    </span>
                    {msg.guardTriggered && (
                      <span className="guard-badge">Price guard blocked unverified number</span>
                    )}
                  </div>
                )}

                {msg.role === "assistant" && msg.escalated && (
                  <div className="escalation-box">
                    <span className="esc-reason">
                      Handed off to staff ({msg.escalationReason || "escalation"})
                    </span>
                    <a
                      className="wa-inline-btn"
                      href={msg.whatsappUrl || headerWaUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      Chat on WhatsApp →
                    </a>
                  </div>
                )}
              </div>
            </article>
          ))}

          {loading && (
            <div className="msg-row msg-bot">
              <div className="bubble typing-bubble" aria-label="Assistant is typing">
                <span className="dot" />
                <span className="dot" />
                <span className="dot" />
              </div>
            </div>
          )}
          <div ref={endRef} />
        </section>

        <div className="quick-prompts">
          {QUICK_QUESTIONS.map((q) => (
            <button
              key={q}
              type="button"
              className="chip"
              onClick={() => sendMessage(q)}
              disabled={loading}
            >
              {q}
            </button>
          ))}
        </div>

        {error && <div className="error-strip">{error}</div>}

        <form className="composer" onSubmit={handleSubmit}>
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask in English, Nepali, or Roman Nepali..."
            maxLength={1000}
            disabled={loading}
            aria-label="Message input"
          />
          <button type="submit" className="send-btn" disabled={loading || !input.trim()}>
            Send
          </button>
        </form>
      </div>

      <a
        className="wa-sticky-mobile"
        href={headerWaUrl}
        target="_blank"
        rel="noopener noreferrer"
      >
        Chat on WhatsApp
      </a>
    </div>
  );
}
