# Cinematic Engine V2 — AI Visual Intelligence

## What V2 does

Before a Reel is rendered, V2 compares up to five candidate clips against the actual Reel script. It samples four frames from each candidate and sends those frames, plus the title, cover, mood and narration, to a vision-capable model through the Gemini Interactions API.

The review scores:

- Message relevance
- Action match
- Emotional fit
- Composition, including 9:16 crop and caption-safe space
- Cinematic quality, including lighting, depth, movement and visual coherence
- INNER Discipline brand fit

The existing V1 technical frame-quality gate runs first. Candidates that fail V1 are not sent for semantic review. V2 then rejects any candidate that misses a hard score threshold or the composite minimum, and selects the highest-scoring candidate that passes. If none pass, generation stops instead of rendering unreviewed footage.

The selected clip is checked again by V1 during final background preparation.

## Required GitHub Actions secret

Production generation requires an Gemini API key:

1. Open the repository on GitHub.
2. Go to **Settings → Secrets and variables → Actions**.
3. Select **New repository secret**.
4. Name it exactly `GEMINI_API_KEY`.
5. Create a Gemini API key in Google AI Studio, then paste it as the secret value and save it.

Do not paste the API key into source code, a commit, an issue, or this chat.

Gemini API usage has separate quotas and billing from ChatGPT. The free tier is limited, and Google may use free-tier submitted content to improve its products. V2 limits each Reel review to at most five candidates and four sampled frames per candidate. Actual usage varies with the images and model response.

## Configuration

- `GEMINI_API_KEY` — required for production visual review.
- `CINEMATIC_VISION_MODEL` — optional model override; default is `gemini-3.8-flash`.
- `CINEMATIC_VISION_ENABLED` — workflow-controlled. Pull-request builds disable live API calls; main and scheduled builds enable them.
- `CINEMATIC_VISION_REQUIRED` — workflow-controlled. Main and scheduled builds fail closed if the API key or visual review is unavailable.

Pull-request CI uses mocked model responses for deterministic tests and does not prove that a live API key, account billing, model access or network call is configured. A successful live generation after the secret is added is still required to verify the external integration.

## Limits

AI scene review is a selection aid, not a guarantee of artistic quality. It evaluates sampled frames, not every frame or the full motion sequence. A human should inspect the rendered Reel before treating the cinematic standard as proven. Model judgments can be wrong, and V1's technical checks remain separate from semantic scene understanding.
