# AI Marketing Crew

A configurable, evaluable two-agent **CrewAI** marketing workflow powered by **Groq** (`groq/openai/gpt-oss-120b`). Given a validated JSON brand brief, it runs a sequential strategy-to-calendar pipeline, checks factual claims against verified brand data, and produces an 8-dimension quality evaluation report.

> **Important:** Generated strategies, calendars, and evaluation reports are **unapproved drafts** for portfolio demonstration and human review. This project does **not** connect to live social media publishing APIs or claim live campaign performance.

---

## Architecture

1. **Configurable Brand Brief (`briefs/*.json` + `src/marketing_crew/brief.py`)**
   - Validates required fields (`brand_name`, `brand_description`, `product_category`, `target_audience`, `marketing_objective`, `brand_voice`, `content_pillars`, `platforms`, `campaign_duration`) and optional `verified_info`.
2. **Sequential Two-Agent Crew (`crew.jsonc` + `agents/*.jsonc`)**
   - **Agent 1 — Senior Digital Marketing Strategist (`senior_digital_marketing_strat.jsonc`):** Produces a 7-section strategy (`Audience Personas`, `Pain Points`, `Brand Positioning`, `Content Pillars`, `Funnel Strategy`, `Weekly Objectives`, `Suggested KPIs`).
   - **Agent 2 — Social Media Content Creator (`instagram_content_creator_for_.jsonc`):** Receives Agent 1's strategy output as `context` and generates a 7-day calendar with 9 structured columns, realistic platform CTAs, and `[VERIFY ...]` placeholders wherever pricing, offers, specs, or stock are unverified.
3. **Factual-Claim Validator & 8-Dimension Evaluator (`src/marketing_crew/validator.py`, `src/marketing_crew/evaluator.py`)**
   - Checks 7-day structure, required fields, duplicate hooks/captions, and unverified prices, promo codes, stock scarcity, deadlines, testimonials, guarantees, or deprecated CTAs (`Swipe Up`).
   - Scores 8 dimensions (`Brand relevance`, `Audience relevance`, `Content variety`, `Funnel coverage`, `CTA quality`, `Factual accuracy`, `Repetition`, `Platform suitability`) into an inspectable markdown/JSON report.

---

## Setup & Environment Variables

1. Clone this repository and ensure Python `3.10–3.13` and CrewAI are installed.
2. Create a `.env` file (never commit `.env` or API keys):
   ```env
   MODEL=groq/openai/gpt-oss-120b
   GROQ_API_KEY=your_groq_api_key_here
   ```
3. Run the CrewAI workflow:
   ```bash
   crewai install
   crewai run
   ```
4. Run the deterministic evaluation & automated tests (no API credits needed; uses mocked LLM responses in tests):
   ```bash
   python -m unittest discover -s tests -v
   ```

---

## Sample Evidence & Outputs (MotoGear Draft)

- **Sample Input Brief:** [`briefs/motogear.json`](briefs/motogear.json)
- **Generated Strategy Draft:** [`examples/motogear_strategy.md`](examples/motogear_strategy.md)
- **Cleaned 7-Day Calendar Draft:** [`content_calendar.md`](content_calendar.md)
- **Evaluation Report:** [`examples/motogear_evaluation_report.md`](examples/motogear_evaluation_report.md)
- **Captured Execution Log:** [`examples/execution_log.txt`](examples/execution_log.txt)

---

## Known Limitations

- Requires a valid `GROQ_API_KEY` for live `crewai run` execution; automated tests mock LLM responses to avoid API credit usage.
- Generated calendars are drafts requiring human verification of `[VERIFY PRICE]`, `[VERIFY OFFER]`, `[VERIFY SPECS]`, and `[VERIFY CTA LINK]` placeholders before publishing.
- No direct Instagram/Meta publishing or live analytics API integration is implemented.
