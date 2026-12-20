# local-business-support-agent

A grounded AI customer support agent built around a **sample local business profile** ("Sample Itahari Tech Repair & Print Hub", placeholder WhatsApp `9779800000000`).

> This is a demonstration project using a fictional sample business profile and placeholder contact details.

## Planned pieces

- Single-file YAML knowledge base (`profile/business.yaml`) — **added**
- Hybrid TF-IDF (`word` + `char_wb`) + keyword-overlap retriever (`app/retrieval.py`) for English, Roman Nepali, and Devanagari — **added**
- Pre-LLM scope/adversarial filter, grounded responder (`local_template` default, optional Ollama/OpenAI), and numeric post-check guard (`app/agent.py`, `app/main.py`) — **added**
- 36-question evaluation suite (`tests/questions.jsonl`, `eval/run_eval.py`) with saved JSON/TXT reports — **added**
- Pytest suite (`tests/test_agent.py`, `tests/test_api.py`, 22 passing tests, 90% coverage) + GitHub Actions CI (`.github/workflows/ci.yml`) — **added**
- Mobile-friendly React + Vite chat UI (`frontend/`) with source badges, typing indicator, quick sample prompts, and always-visible WhatsApp button — **added**

## Evaluation summary (36 labeled questions, threshold `0.25`)

| Metric | Score |
| --- | --- |
| Overall passed | 35/36 (97.2%) |
| In-scope accuracy | 17/18 (94.4%) |
| Out-of-scope escalation recall | 10/10 (100.0%) |
| Adversarial escalation recall | 8/8 (100.0%) |
| Escalation precision | 100.0% (TP=18, FP=0) |
| Invented prices / numbers | **0** (target: 0) |

The single strict miss (`Q16`: "What warranty do you give on phone screen replacement?") returned `svc-phone-screen` (which does mention the 30-day warranty) instead of `policy-warranty`. Full results live in `eval/results.json` and `eval/results.txt`.

## API endpoints

- `GET /health` — status, loaded entry count, threshold, active responder mode
- `GET /business` — public sample business info, hours, service list, and WhatsApp link
- `POST /chat` — stateless Q&A with citations, escalation flag, and `wa.me` link (no PII logging)
- `POST /reload-profile` — hot-reloads `profile/business.yaml` after a price/policy edit

## Business profile format (`profile/business.yaml`)

Edit one YAML file to update prices, hours, policies, or FAQs with zero code changes:

```yaml
services:
  - id: svc-color-print
    name: "Color A4 Printing"
    price_npr: 25
    unit: "per single-sided page"
    turnaround: "Same day (5-15 minutes)"
    keywords: ["color print", "रंगिन", "कलर प्रिन्ट"]
```

More details will be added as each milestone lands.
