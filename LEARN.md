# Bot Army 1.0 ko samjho (Hinglish guide)

Ye guide project ko **upar se neeche** samjhaati hai: pehle badi picture, phir har folder. Isi order mein padhoge to sabse aasaan rahega.

---

## 1. Badi picture

```
   Frontend: http://localhost:8800  ─┐
   CLI: python -m botarmy ...        ─┼──►  api/app.py  (REST + WebSocket)
                                      │           │
                                      │     runs/manager.py  ── queue, cancel, reports, webhooks
                                      │           │
        ┌─────────────────┬───────────┴──────┬──────────────────┐
     explore            load             chat_eval           hybrid
   (smart/monkey)     (swarm)          (AI judge)     (explore → load)
        │                 │                  │
   brains/ (Gemini, Claude, Monkey)    load/engine.py     chateval/runner.py
   browser/ (Chrome/Edge)              (httpx, workers)
        │                 │                  │
        └────────────►  AAPKI WEBSITE / AI AGENT  ◄────────┘
                          ▲
                safety.py: sirf aapki apni ya verified site
```

**4 tarah ke test:**

| Kind | Ek line mein |
|---|---|
| `explore` | Bots asli browser mein aapki site use karte hain aur bugs aur feedback dete hain |
| `load` | Hazaaron virtual users server pe bojh daalte hain; pata chalta hai kitne users pe server tootega |
| `chat_eval` | Bots aapke chatbot ya data-analyst agent se sawaal poochte hain, aur ek AI judge number deta hai |
| `hybrid` | Pehle bots ghoomte hain, phir jo raaste unhone liye unhi pe load test chalta hai |

---

## 2. Brain: bots ka dimaag (`botarmy/brains/`)

**Idea:** ek hi "interface" (`base.py`) aur teen dimaag. Baaki code ko fark nahi padta ki kaunsa dimaag soch raha hai.

| File | Dimaag | Kharcha |
|---|---|---|
| `gemini.py` | Google Gemini | Gemini API tokens |
| `claude.py` | Anthropic Claude | Claude API tokens |
| `monkey.py` | Koi AI nahi, random par samajhdaar bandar 🐒 | Free |

**Ye kaise kaam karta hai (agent loop):**
```
brain.start(personality, tools)     → session shuru
session.send_user("Task: Sign up")  → dimaag bolta hai: "click(5)"
humara code click karta hai         → result wapas: "Clicked, ab signup page pe ho"
session.send_tool_results(...)      → dimaag: "type_text(3, 'test@example.com')"
... jab tak dimaag "finish" na bole
```

- **Gemini ke liye:** `GEMINI_API_KEY` set karo aur Settings mein **exact model ID** daalo. "carbon" naam ka Gemini model maine nahi pehchana, isliye model ID aap khud chunoge. `GET /api/providers/gemini/models` batata hai ki aapki key se kaunse models chalte hain.
- **Monkey kyu?** Ye free hai, aur bina API key ke bhi 404, JavaScript errors aur form crashes pakad leta hai. Saare tests bhi isi se chalte hain.

---

## 3. Browser: bots ke haath aur aankhen (`botarmy/browser/`)

- `presets.py`: **6 devices** (desktop se lekar 4x slow CPU wala sasta Android tak) aur **4 network** (Wi-Fi se slow 3G tak). Network slow karne ke liye Chrome DevTools Protocol use hota hai.
- `session.py`: ek bot ka ek browser tab. Isme 10 actions hain: `get_page, click, type_text, select_option, press_key, hover, go_to, go_back, scroll, wait`.
  - Har action ke baad **screenshot** leta hai.
  - Bot site se bahar jaaye to wapas le aata hai.
  - Saare errors record karta hai: 404/500, console errors, slow requests, popups.
  - **Heatmap** ke liye har click ki jagah (x, y) save karta hai.
- `scripts.py`: JavaScript jo page ke andar chalti hai:
  - `SNAPSHOT_JS`: har button/link pe number lagata hai, taaki dimaag "click(5)" bol sake.
  - `A11Y_JS`: accessibility check (contrast, labels, alt text, chhote buttons, mobile overflow).
  - `PERF_JS` + `VITALS_INIT_JS`: speed metrics (LCP, CLS, TTFB, page size).
- `__init__.py`: pehle bundled Chromium try karta hai, phir Edge, phir Chrome. Aapke PC pe Edge use hua.

---

## 4. Smart bots ka flow (`botarmy/explore/`)

- `tools.py`: dimaag ko bataya jaata hai ki kaunse tools hain. Isme do khaas tools hain:
  - `report_issue`: bug dikhte hi report, screenshot ke saath.
  - `finish`: rating 1–10, NPS 0–10, quote, suggestions, kahan confuse hua.
- `runner.py`: `run_bot` ek bot chalata hai aur `run_explore` poori squad.
  - `Semaphore` ki wajah se ek saath sirf `parallel` browsers khulte hain, taaki RAM bachi rahe.
  - `Budget` tokens aur dollar ginta hai. Limit paar hote hi bots ruk jaate hain.
- `analysis.py`: sab bots ke results jodta hai:
  - same issue ek hi baar (count ke saath), persona aur device wise table, funnel drop-off, page-wise speed;
  - AI ho to **insights**: kya pehle fix karna hai aur executive summary.
- `codegen.py`: jo bot task poora kar le, uska raasta **Playwright test file** ban jaata hai. Ise CI mein har deploy pe chala sakte ho.

---

## 5. Load engine (`botarmy/load/`)

- `plan.py`:
  - **traffic patterns:** ramp (dheere badhao), spike (achanak 10x), soak (lamba), stress (seedhi jaisa badhte jao);
  - **templates:** `{{random_email}}`, `{{token}}`;
  - **checks:** status 200, body mein text;
  - **extraction:** login ka token nikaalo aur agli request mein bhejo.
- `engine.py`: har 0.2 second mein controller dekhta hai ki abhi kitne users chahiye, aur users badhata ya ghatata hai. Har virtual user ki apni cookies hoti hain, lekin connection pool sab share karte hain.
- `histogram.py`: 10 lakh latencies save karna mehenga hai. Isliye buckets mein ginti hoti hai: ~3% accuracy aur kuch KB memory.
- `runner.py`: `workers=N` diya to N alag processes load banate hain. Python ek process mein ek hi CPU core use karta hai, isliye 5000+ users ke liye workers lagao.
- `aggregate.py`:
  - p50/p95/p99 aur endpoint-wise table;
  - **breaking point:** 3 second ki window mein 5% se zyada server failures, ya p95 > 2 second;
  - **thresholds:** pass/fail;
  - **auto-stop:** server 10 second tak fail ho to test khud ruk jaata hai, taaki aapka server bach jaaye.

**p95 kya hai?** 100 mein se 95 requests isse tez thi. Average slow requests ko chhupa deta hai, p95 nahi chhupata.

---

## 6. AI product tester (`botarmy/chateval/`): aapke data-analyst agent ke liye

```
aapke sawaal + sahi jawab  →  persona apne andaaz mein poochta hai ("bhai sabse zyada kisne becha?")
                           →  aapka agent jawab deta hai
                           →  judge AI number deta hai: sahi? helpful? hallucination?
```

- `endpoint.body_template` mein batao ki aapki API kaisa JSON leti hai, aur `response_path` mein ki jawab kahan milta hai.
- `must_include`: jawab mein ye shabd hona hi chahiye. Ye bina AI ke bhi check hota hai.
- Demo chatbot "sabse zyada kisne becha" ka jawab galat (North) deta hai. Tests mein judge ye pakad leta hai. ✅

---

## 7. Platform (`runs/`, `api/`, `db.py`, `safety.py`)

- `db.py`: SQLite file `data/botarmy.db`. Isme personas, plans, runs aur live events rehte hain.
- `events.py`: har run live events bhejta hai (bot ne kya click kiya, issue mila, metrics). Frontend inhe **WebSocket** se live dikhayega.
- `runs/manager.py`:
  - config check karta hai (Pydantic), limits lagata hai, safety dekhta hai, API key hai ya nahi dekhta hai;
  - phir run chalata hai, report likhta hai aur webhook bhejta hai.
- `runs/scheduler.py`: saved plan ko har N minute chalata hai, jaise roz raat ka test.
- `runs/notify.py`: Slack, Discord ya kisi bhi URL pe message.
- `api/app.py`: frontend ke liye ~50 endpoints. `/api/meta/schemas` har form ka schema deta hai, isliye frontend form khud bana sakta hai: **sab kuch customizable**.
- `safety.py`: localhost hamesha chalega. Baaki site tabhi chalegi jab token file se prove ho ki site aapki hai.

---

## 8. Frontend (`frontend/`)

React (pages), TypeScript (galtiyan pehle pakadne ke liye) aur three.js (3D). Backend se sirf do raaste: `/api/...` (sawaal-jawab) aur `/ws/...` (live events).

| Folder | Kya hai |
|---|---|
| `src/landing/stage.ts` | 3D stage. 50,000 dots GPU pe chalte hain: har dot ko har scene mein apni jagah pata hai, scroll sirf batata hai ki abhi kis scene ke beech mein ho |
| `src/landing/scenes.ts` | 7 scenes ke rang, 3D words aur labels. Rang badalne ho to yahin |
| `scripts/bake-figures.mjs` | Figures kaise bante hain: simple shapes pe dots chhidko, roshni ke hisaab se kam-zyada karo, jo peeche chhupe hain hatao, file mein likh do |
| `src/pages/` | Har page: `Overview`, `NewTest` (forms), `RunPage` (live + report), `Personas`, `Saved`, `Sites`, `Settings` |
| `src/pages/run/` | Report ke hisse: `Replay`, `Heatmap`, `LoadReport`, `ChatReport`, `ExploreReport` |
| `src/ui/` | Baar-baar kaam aane wali cheezein: charts, persona ke chehre, dialog, Ctrl+K menu |
| `src/api.ts` | Backend se saari baat-cheet. Yahin se samajhna shuru karo |

**Rang ka matlab:** Explore = blue, Load = red, Chat test = yellow, Hybrid = black/white. Landing se report tak same.

**Ek seekhne wali baat:** Windows pe `localhost` pehle IPv6 (`::1`) try karta hai aur fail hone pe IPv4 pe aata hai. Isme har naye connection pe ~270 ms jaate hain. Load test ye deri server ke naam likh raha tha. `botarmy/netutil.py` ab seedha sahi address se judta hai.

Frontend badalna ho: `cd frontend`, `npm run dev`, phir http://localhost:5173. Kaam ho jaaye to `npm run build`.

## 9. Commands

```powershell
.\.venv\Scripts\Activate.ps1
python -m botarmy demo                       # demo site (bugs wali)
python -m botarmy serve                      # poora app → http://localhost:8800  (API: /docs)
python -m botarmy explore --url http://localhost:8000 --task "Sign up karo" --bots 4 --provider monkey
python -m botarmy explore --config examples/explore_demo.json
python -m botarmy load --config examples/load_demo.json
python -m botarmy chat-eval --config examples/chat_eval_demo.json
python -m unittest discover -s tests -t .    # 47 tests, koi API kharcha nahi
```

## 10. Seekhne ke liye experiments
1. `/docs` kholo aur `POST /api/runs` se ek monkey explore chalao. Phir `GET /api/runs/{id}` dekho.
2. `examples/load_demo.json` mein `users` 300 se 1000 karo aur `workers` 4. Dekho breaking point kahan aata hai.
3. `demo/server.py` mein "most" wala bug theek karo (East). Phir chat-eval chalao aur `GET /api/compare` se purana aur naya run compare karo.
4. `POST /api/personas/generate` se apne data-analyst agent ke users ke personas banwao.
