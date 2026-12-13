# AI Marketing Crew

A multi-agent AI system built with CrewAI. Give it a brand brief and it produces a marketing strategy and a ready-to-post 7-day Instagram content calendar.

## How it works

1. **Senior Digital Marketing Strategist** analyzes the brand and audience, then writes a strategy: personas, content pillars, platforms, goals and KPIs.
2. **Instagram Content Creator** reads that strategy and writes a 7-day calendar: post type, idea, caption, hashtags, call to action and visual direction.

The two tasks run in sequence, and the strategy is passed to the content task as context.

## Example

- Brand: MotoGear, a bike and car accessories e-commerce brand
- Audience: 18-35 year old bike and car owners in India
- Goal: 1000 new Instagram followers and 50 orders in one month

The full output for this brief is in `content_calendar.md`.

## Tech stack

- Python
- CrewAI
- Groq (LLM provider)

## Run it yourself

1. Install CrewAI and clone this repo.
2. Create a `.env` file with your own key:
   ```
   MODEL=groq/openai/gpt-oss-120b
   GROQ_API_KEY=your_key_here
   ```
3. Run:
   ```
   crewai install
   crewai run
   ```

The brand, audience and goal inputs are set in `crew.jsonc`.

## What I learned

- Clear agent roles and task descriptions matter most for output quality.
- Passing one task's output into the next gives much better results than running agents separately.

## Credits

Built by Abhimanyu, BBA Digital Marketing student. Based on the open-source CrewAI framework and its example crews (crewAIInc/crewAI-examples).