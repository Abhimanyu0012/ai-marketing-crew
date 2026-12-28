# Phase 6 Architecture — Multi-Channel Campaign & Content Studio

## Purpose
Expands the preserved Instagram 7-day calendar workflow into a multi-channel campaign package generator (`src/marketing_crew/studio.py`) covering 7 explicitly specified channels without inventing commercial claims or guaranteed performance outcomes.

## Supported Channels (`CHANNEL_SPECS`)
- Social: `instagram`, `facebook`, `linkedin`
- Other: `email`, `blog`, `ad_copy`, `landing_page`

Each channel defines explicit `formats`, `primary_cta_style`, and `required_elements`.

## Key Components
- `generate_channel_asset(brief, channel)` — returns `CreativeAsset` with hooks, caption variants, CTA variants, creative direction, and `[VERIFY ...]` placeholders.
- `build_campaign_brief()` — objectives, audience, funnel stage, channel requirements, KPIs, and timeline.
- `build_ab_test_plan()` — hypothesis, variants, primary metric, guardrails, audience split, success criteria, and decision rules (`status: "planned_not_run"`).
- `build_budget_scenarios()` — transparent scenario allocations (`is_simulation=True`, never guaranteed predictions).
- `build_campaign_package()` — unified package preserving `strategy_reference` and `instagram_calendar_md` (`ready_to_publish: False`).
- `format_campaign_package_markdown()` — inspectable Markdown summary.

## Limitations
- Draft generation only; no live publishing, scheduling, or paid ads API integrations.
