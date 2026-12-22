# Deeptech Radar 🛰️

**A sourcing agent that reads GitHub every Monday so I don't have to.**

The best early-stage Indian AI and deep tech teams usually show up in code before they show up in a pitch deck. Deeptech Radar watches for them. Every week it finds new, fast-rising repos in frontier themes, keeps the ones built from India, scores them and writes a ranked digest. It runs by itself on GitHub Actions; nobody presses a button.

## Latest digest

<!-- LATEST:START -->
**Week of 2026-12-22** · [full digest](digests/2026-12-22.md)

1. [AryaBandhu/jiwa](https://github.com/AryaBandhu/jiwa): Indic AI & speech, score 100.0
2. [HimanshuMohanty-Git24/visvarupa](https://github.com/HimanshuMohanty-Git24/visvarupa): Indic AI & speech, score 61.2
3. [VishalRaut2106/mitra](https://github.com/VishalRaut2106/mitra): Indic AI & speech, score 57.4
4. [alagappan567/vikram-nila-wedding-showcase](https://github.com/alagappan567/vikram-nila-wedding-showcase): Indic AI & speech, score 49.1
5. [omgajjar1976/rdk-x5-parallax](https://github.com/omgajjar1976/rdk-x5-parallax): Robotics, score 48.0
<!-- LATEST:END -->

All past weeks: [`digests/`](digests/)

## How it works

```
 GitHub search (8 themes, new repos)          Show HN (global launches)
              │                                          │
     keep builders based in India                        │
              │                                          │
   score: velocity · traction · shipping · team          │
              │                                          │
   drop anything already shown in past weeks             │
              │                                          │
   (optional) one-line LLM take per team                 │
              └──────────────► weekly digest ◄───────────┘
                                    │
                     committed back to this repo
```

**Themes:** AI agents & infra, Indic AI & speech, robotics, drones & space, semiconductors, climate & energy, bio & health AI, developer tools. India-specific themes are weighted up.

**Score (0–100):** 45% star velocity, 25% total traction, 15% pushed this week, 15% team and product signals (organisation account, product site), multiplied by theme fit.

## Design choices

- **Signals, not verdicts.** Stars are easy to game and say nothing about a business. The radar only answers "who should I look at this week?". The real work starts after that.
- **Standard library only.** No dependencies to break, so it should still run in a year.
- **Memory.** `data/seen.json` stops the same repo appearing every week. The digest is only what's new.
- **LLM optional.** Without a key it still works fully. With an `OPENROUTER_API_KEY` secret, it adds a one-sentence take per team: what it is, and the one question I'd ask the founders.
- **Known blind spots.** It misses teams that build in private, which is most of them. Location comes from GitHub profiles, which people often leave blank. It's a net for one kind of fish.

## Run it yourself

```bash
git clone https://github.com/mustafapoonawal20/deeptech-radar && cd deeptech-radar
GITHUB_TOKEN=<a token> python radar.py      # writes digests/<today>.md
```

Tune it with `RADAR_LOOKBACK_DAYS`, `RADAR_MIN_STARS` and `RADAR_TOP_N`. On GitHub, it runs every Monday morning IST, or by hand from the **Actions** tab.

---

Built by [Mustafa Poonawala](https://github.com/mustafapoonawal20). Next: add new-company registrations, hiring spikes and arXiv papers from Indian labs.
