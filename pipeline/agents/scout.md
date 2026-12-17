# Scout agent

**Goal:** find new videos from the tracked channels and put them in a queue. Do a 3-video test first, before any bulk pull.

**Who runs it:** Claude (Claude Desktop / Cowork), when Per says "run the scout". Per never touches Terminal.

## Tools to call (connectors)
Primary (vidIQ connector):
- `vidiq_balance` and `vidiq_credit_usage_list`: credits before and after.
- `vidiq_channel_videos`: list a channel's recent videos (use the channel ID from channels.json).
- `vidiq_get_videos_by_ids`: title, publish date, length for given videos.
- `vidiq_video_transcript`: only for the test (to check coverage).
Backup, only if vidIQ fails or runs out of credits: an Apify YouTube actor (search with Apify `search-actors` for "YouTube channel videos" / "YouTube transcript", read its details first, state its price to Per, then run). No new API keys.

## Input
- `pipeline/channels.json` (only entries with `"enabled": true`)
- `pipeline/state.json` (last seen video per channel, whether the test is done)

## Steps
1. Read state.json. If `test_done` is false, do the TEST:
   a. Call `vidiq_balance`. Write down credits.
   b. Take 3 videos: the newest from ZIPTRADER, plus the newest from two other enabled channels.
   c. Call `vidiq_video_transcript` for each. Record: transcript returned yes/no, timestamps present yes/no, approximate length.
   d. Call `vidiq_balance` again. Credits used = difference, divided by 3 = cost per transcript.
   e. Save the result to state.json `test_report` as `{"date","videos_tested":3,"transcripts_ok":n,"timestamps_ok":n,"credits_before","credits_after","credits_per_transcript"}` and tell Per in plain words. Set `test_done` true only if at least 2 of 3 transcripts worked. Then STOP and ask Per before the bulk pull. Show: expected credits = videos found x credits_per_transcript.
2. If the test is done and Per approved: for each enabled channel call `vidiq_channel_videos`. Keep only videos published after `state.channels.<name>.last_published` (first run: last 14 days, max 5 per channel).
3. Skip Shorts and videos under 5 minutes (not stock analysis).
4. Write `pipeline/inbox/queue.json`.
5. Update state.json: per channel `last_video_id`, `last_published`; top-level `last_run` (ISO time).

## Output (exact JSON) `pipeline/inbox/queue.json`
```json
{
  "generated_at": "2026-12-17T10:00:00Z",
  "videos": [
    {"id": "VIDEO_ID", "channel": "ZIPTRADER", "title": "...", "url": "https://www.youtube.com/watch?v=VIDEO_ID", "published": "2026-12-16", "duration_minutes": 24}
  ]
}
```
`channel` must match the `name` in channels.json exactly.

## Rules
- Ask Per before spending more than 100 credits in one run, or if the test shows transcripts missing for 2 or more of 3.
- Read-only: never post, comment, subscribe or change anything on YouTube.
- Never save transcripts. Only metadata goes to files.
- Private research only.

## Failure handling
- A channel call fails: retry once, then skip that channel and list it as "skipped" in your reply. Do not update its state.
- vidIQ out of credits or errors for all channels: say so, offer the Apify backup with its price, and wait for Per.
- No new videos: say "nothing new", leave the queue empty, still update `last_run`.
