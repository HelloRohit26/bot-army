<img src="docs/hero.webp" width="100%" alt="Bot Army: bots that test your site before real users do. They use it like real people, send in a crowd, put your chatbot on trial and give you one clear report.">

# Bot Army

Bot Army sends AI bots to your website, server or chatbot before your users get there. Each bot is a different person, with its own age, phone, network speed and patience. You get a report of what broke, with proof.

**[Try it](#try-it-in-5-minutes)** · **[How to use it](#how-to-use-it)** · **[Add an AI brain](#add-an-ai-brain)** · **[Test your live site](#test-your-live-site)** · **[Command line](#use-it-from-the-command-line)**

## What it does

<table>
  <tr>
    <td width="33%"><img src="docs/explore.webp" width="100%" alt="A student bot fills in a sign-up form on a phone and gets stuck on Error 422"></td>
    <td width="33%"><img src="docs/load.webp" width="100%" alt="Response time climbs as users are added; the server starts to struggle at 480 users"></td>
    <td width="33%"><img src="docs/judge.webp" width="100%" alt="A chatbot answers North, the judge stamps it Wrong: it was East"></td>
  </tr>
  <tr>
    <td valign="top"><b>Explore</b><br>Bots open your site in a real browser, try to finish a task, and report what stops them.</td>
    <td valign="top"><b>Load</b><br>A growing crowd of virtual users finds the number where your server gives up.</td>
    <td valign="top"><b>Chat test</b><br>Bots question your chatbot, and an AI judge marks every answer.</td>
  </tr>
</table>

There is also **Hybrid**: bots explore first, then a crowd walks the routes they found. The clips above are drawn from real runs on the practice site in this repo.

## Try it in 5 minutes

You need Windows, [Python](https://www.python.org/downloads/) (tested on 3.14), [Node.js](https://nodejs.org/) 20.19 or newer, and Edge or Chrome. No API key is needed for this part.

**1. Get the code and install it** (PowerShell)

```powershell
git clone https://github.com/HelloRohit26/bot-army.git
cd bot-army
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd frontend; npm install; npm run build; cd ..
```

**2. Start the app**

```powershell
python -m botarmy serve
```

**3. Open http://localhost:8800/#/app and press "Run the free demo".**

It starts a small practice site with bugs planted in it, and sends four free bots there. This is what you see, sped up:

<img src="docs/live.webp" width="100%" alt="Screen recording of the free demo: four bots click through the practice site, then the report opens">

> [!TIP]
> If PowerShell says that running scripts is disabled, run `Set-ExecutionPolicy -Scope Process Bypass` in that window and try again.

## How to use it

### 1. Choose a test

Open the **Control room** and pick Explore, Load, Chat test or Hybrid.

<img src="docs/control.webp" width="100%" alt="The control room with four cards: Explore, Load, Chat test and Hybrid">

### 2. Say where to go and what to try

Fill in your site's address and a task in plain words, such as "Create an account on the Pro plan". Choose who does the thinking and which personas to send, then press **Send the bots**.

New here? Press **Use the practice site** and the form fills itself in.

<img src="docs/new.webp" width="100%" alt="The Explore form with a site address, a task, a choice of brain and the Send the bots button">

### 3. Watch, then read the report

You can watch every bot's screen while it works, and stop the run at any time. The report opens by itself when they finish.

| In the report | What it tells you |
|---|---|
| **Summary** | The main result in one number, and what to fix first |
| **Problems** | Every problem, how serious it is, who hit it, and a screenshot |
| **Sessions** | A step-by-step replay of what each bot saw and did |
| **Pages** | Speed, accessibility and a tap heatmap for each page |

<img src="docs/problems.webp" width="100%" alt="A list of 26 problems, sorted by severity, each with a screenshot">

A load test shows the breaking point, and a chat test shows how often your bot was right:

<table>
  <tr>
    <td width="50%"><img src="docs/load-report.webp" width="100%" alt="Load report: your server starts to struggle at 480 users at the same time"></td>
    <td width="50%"><img src="docs/chat-report.webp" width="100%" alt="Chat report: your chatbot was right in 63% of 8 conversations"></td>
  </tr>
</table>

### 4. Fix it and run it again

Press **Run again** on the report to repeat the same test. Use **Save this test** on the form to keep it, run it with one click, or put it on a schedule.

## Meet the bots

There are 20 personas, from a retired teacher to a chaos tester who breaks forms for fun. Edit them, write your own, or describe your audience and let the AI write them.

<img src="docs/personas.webp" width="100%" alt="The personas page with 20 bot faces, each with an age, a job, a device and a network">

## Add an AI brain

The free **Monkey** bots click around at random. For bots that read the page and think like a person, and for chat tests, connect Gemini or Claude:

1. Get a key from [Google AI Studio](https://aistudio.google.com/apikey) or the [Claude Console](https://platform.claude.com/).
2. In the app, open **Settings**, paste the key and press **Save**.
3. Choose a model from the list and press **Save** again.

The key is stored unencrypted in the `data` folder on your computer, and git ignores that folder. You can use the `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` environment variable instead.

> [!NOTE]
> AI runs use your own API credit. Start with 2 bots, and set a token limit on the form.

## Test your live site

Anything on `localhost` works right away. For a live site you first prove that it is yours:

1. Open **Sites** and add your address.
2. Put the token it gives you in a file on your site at `/.well-known/botarmy-verify.txt`.
3. Press **Check**.

> [!IMPORTANT]
> A load test sends real traffic. Start small, choose a quiet hour, and check your hosting plan's rules first.

Bots label their traffic, use test data only, and do not get around CAPTCHAs.

## Use it from the command line

Start the practice site in one terminal with `python -m botarmy demo`, then in another:

```powershell
python -m botarmy explore --url http://localhost:8000 --task "Sign up for Pro" --bots 4 --provider monkey   # free
python -m botarmy load --config examples/load_demo.json                # free: traffic spike
python -m botarmy explore --config examples/explore_demo.json          # AI: smart bots
python -m botarmy chat-eval --config examples/chat_eval_demo.json      # AI: grade the chatbot
python -m botarmy run --config examples/hybrid_demo.json               # free: explore, then load
```

A load test that misses its limits exits with code 2, so it can fail a CI build. For a live site: `python -m botarmy target add https://your-site.com`, put the token on the site, then `python -m botarmy target verify https://your-site.com`.

## More detail

<details>
<summary><b>Everything it can do</b></summary>
<br>

**Smart bots**
- 20 built-in personas (senior with low vision, impatient mobile user, Hinglish-speaking shop owner on slow 3G, chaos tester, keyboard-only user...), your own custom personas, or personas **generated by AI** from a description of your audience
- 6 device profiles (desktop to low-end Android with a 4x slower CPU), 4 network profiles (Wi-Fi to slow 3G), locale and timezone per persona
- Optional **vision**: the brain sees screenshots, not just page text
- Bots report issues the moment they see them, each with a screenshot, then give a UX rating, NPS, quote, suggestions and confusion points
- Automatic audits on every page: accessibility (contrast, labels, alt text, tap targets, mobile overflow...), Core Web Vitals (LCP, CLS, TTFB, load time, page weight), console errors, HTTP errors, failed and slow requests, off-site links
- Success criteria, funnels with drop-off, click heatmap data, per-persona and per-device breakdowns
- AI insights: duplicate issues clustered, top fixes ranked, executive summary
- Successful sessions become **Playwright regression tests** for CI
- Budget caps (tokens / USD), parallel browsers, cancel at any time

**Load engine** (k6 / Locust class)
- Patterns: ramp, spike, soak, stress, custom stages
- Multi-step scenarios with weights, templates (`{{random_email}}`, data rows...), variable extraction (JSON / regex / header / cookie), checks
- Thresholds with pass/fail verdict (CI exit code 2), breaking-point detection, **auto-stop** that protects your server
- Multi-process workers, constant-memory latency histograms, per-endpoint p50/p95/p99, live per-second metrics

**Platform**
- REST + WebSocket API ready for a frontend: everything is configurable, and JSON Schemas for every form come from `/api/meta/schemas`
- Saved plans, schedules (every N minutes), Slack / Discord / generic webhooks, run comparison (better / worse), HTML + Markdown + JSON reports
- Safety: only localhost or verified sites (token at `/.well-known/botarmy-verify.txt`), all traffic labeled (`BotArmy-Tester` User-Agent + `X-Bot-Army` header), hard limits, test data only, no CAPTCHA bypass

</details>

<details>
<summary><b>API</b></summary>
<br>

| Area | Endpoints |
|---|---|
| Meta | `GET /api/meta` (devices, networks, providers, limits), `GET /api/meta/schemas` (form schemas), `GET /api/stats` |
| Settings | `GET/PUT /api/settings` (keys are masked), `GET /api/providers/{claude,gemini}/models`, `POST /api/providers/test` |
| Personas | CRUD `/api/personas`, `POST /api/personas/generate`, `POST /api/personas/reset` |
| Targets | `GET/POST /api/targets`, `POST /api/targets/{id}/verify` |
| Runs | `POST /api/runs {kind, config}`, `GET /api/runs`, `GET /api/runs/{id}`, `/bots/{bot_id}`, `/events`, `/report?format=html\|md\|json`, `POST /cancel`, `DELETE`, `GET /api/compare?a=&b=` |
| Demo | `GET /api/demo`, `POST /api/demo/start`, `POST /api/demo/stop` (practice site) |
| Live | `WS /ws/runs/{id}` (history + live events), `WS /ws/live` (all runs) |
| Reuse | CRUD `/api/plans` (+ `POST /api/plans/{id}/run`), `/api/scenarios` (+ `from-run/{id}`), `/api/schedules`, `/api/webhooks` (+ `/test`) |
| Files | `/artifacts/{run_id}/...` screenshots, reports, generated tests |

Set `BOTARMY_API_TOKEN` to require `Authorization: Bearer <token>`.

Interactive API docs are at http://localhost:8800/docs while the app is running.

</details>

<details>
<summary><b>Working on the frontend</b></summary>
<br>

React + TypeScript + three.js, in `frontend/`. The built version in `frontend/dist` is what `serve` shows.

```powershell
cd frontend
npm install
npm run dev      # http://localhost:5173, reloads as you edit (keep `python -m botarmy serve` running)
npm run build    # type-check and update frontend/dist
npm run bake     # only after editing the dot figures in scripts/bake-figures.mjs
```

</details>

<details>
<summary><b>Tests</b></summary>
<br>

```powershell
python -m unittest discover -s tests -t .
```

The 47 tests cover brains (with fake clients), real browsers on the demo site, the load engine with workers and auto-stop, the chat judge, and the whole API. They make no paid API calls.

</details>

<details>
<summary><b>Project layout</b></summary>
<br>

```
botarmy/
  api/app.py          REST + WebSocket backend
  runs/               run manager, scheduler, webhooks
  brains/             claude.py, gemini.py, monkey.py behind one interface
  browser/            devices & networks, page session, in-page audit scripts
  explore/            smart-bot loop, tools, findings analysis, test generation
  load/               engine, multi-process runner, histograms, aggregation
  chateval/           AI product tester with judge
  personas/           20 built-in personas, library, AI generator
  reports/            Markdown + HTML (charts) + JSON
  demo/server.py      demo target with planted bugs and APIs
frontend/             the app: src/landing (3D stage), src/pages, src/ui, scripts (dot figures)
demo_site/  examples/  tests/  LEARN.md (Hinglish walkthrough)
```

</details>
