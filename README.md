# Khata Saathi · खाता साथी

**A farming family's land is still in the name of a father who died years ago. The bank won't lend against it, and nobody can tell them whether fixing it is a routine filing or a real dispute.**

Khata Saathi tells the family which one it is, carries the routine cases all the way to a corrected land record, and gives the lender a careful land value with a stated confidence.

> Tech4Bharat 2026 · Theme 1 · PS 1.2 · Agentic AI · Team **Git Pull and Pray**: Srishti, Saanvie Yadav, Aditee Swaroop
>
> **Every family, record, photo and sale in this repository is made up.** Nothing here is legal advice.

<p align="center">
  <img src="docs/screenshots/1-review.png" width="720" alt="Two readers read a land record photo; where they disagree, the operator decides">
</p>

---

## The problem

In rural Uttar Pradesh, land passes from parent to children without anyone updating the record, called the *khatauni*. Years later:

```
owner dies → record not updated → land never formally split → papers disagree (names, area)
→ ownership can't be proven → no trusted land value → bank won't lend → moneylender, or years of dispute
```

Everyone holds one piece of the chain. The lekhpal has the record, the survey office the map, the document writer the forms, the lawyer the law, and the bank its own checklist. Nobody holds the whole chain. Families find out about mistakes only after a rejection, and middlemen are paid per trip to the office.

**Our hypothesis:** most land still in a dead owner's name isn't disputed. It's routine paperwork that nobody explained.

## What Khata Saathi does

It's run by a trusted local operator: a Common Service Centre or self-help group member. A case goes through five steps, as in our pitch.

| Step | What happens | AI or rules? |
|---|---|---|
| **1. Read** | The operator photographs the khatauni. **Two readers check it separately**: a vision AI and an OCR scanner. Where they disagree, the operator decides. Then the record is explained, and read aloud, in simple Hindi | AI reads and explains, a person confirms |
| **2. Triage** | Five questions and a family tree sort the case into one of four tiers. Default shares are computed with the law cited | Fixed rules |
| **3. Prepare** | Every paper is checked against every other: names across scripts (रामपाल vs "Ram Pal Singh"), father's name, missing heirs, ID names, plots, dates. Fixes are drafted from fixed templates. Each heir agrees on their own phone | Rules + templates |
| **4. Track** | Filed online or at the tehsil, then tracked stage by stage. A late stage raises an alert and drafts a follow-up letter. The new record is read and checked against what was filed | Rules |
| **5. Value + hand off** | A careful price range with a confidence score and printed reasons, and one PDF the lender's own valuer can use | Rules |

### The four tiers

| Tier | Means | Path |
|---|---|---|
| **1 · Routine** | No objections | Papers → draft → everyone agrees → file → track → new record → bank |
| **2 · Agreement** | The family wants another split, or already farms separate parts | Options and costs → settlement draft → everyone agrees → registration → joins Tier 1 |
| **3 · Disagreement** | Someone objects | A neutral summary of the facts → free mediation. **Nothing is filed.** Agreed → Tier 2; not agreed → Tier 4 |
| **4 · Real dispute** | A will, fraud, occupied land, or a family the rules don't cover | An organised file for a lawyer, free legal aid. **Stop.** |

**Knowing where to stop is the feature.** Rules can't settle fights about facts, so the app never tries.

## Demo: Ram Pal's 0.8 hectares

Ram Pal died in 2019 without a will. His widow Shanti Devi, sons Mahesh and Suresh (who lives in Surat), and daughters Pooja and Sunita. Mahesh was refused a loan in 2026.

| | What you see |
|---|---|
| 1 | The photo is read. A pen mark makes the scanner read **0.8500**, while the AI reads **0.3500**. The operator zooms in and confirms 0.3500 |
| 2 | The record is read aloud in Hindi, and flagged as out of date: it still names a man who died in 2019 |
| 3 | All "no" → **Tier 1**. Shanti, Mahesh, Suresh and Pooja get **1/4 each**, "default under UP Revenue Code 2006, s.108(2)(a), not a ruling". Sunita, married, gets nothing under the current rule |
| 4 | The checker finds **रामपाल vs "Ram Pal Singh"** across two papers and drafts a same-person affidavit. The family register is missing |
| 5 | Each heir gets a private link. Suresh, in Surat, enters a one-time code, sees **only his own share**, and agrees. Sunita is told privately why she gets nothing, that the rule is challenged in court, and where to get free legal aid |
| 6 | Mahesh approves → filed. Weeks of tehsil stages play out in a minute. The lekhpal report runs 7 days late → alert → the family decides to send the letter |
| 7 | The new khatauni is read and checked line by line. A version with a clerk's mistake is **refused** |
| 8 | Only 2 nearby sales → **₹8,00,000, confidence Low**: careful, never one guess. One PDF goes to the bank |
| ✱ | *What if Sunita objects?* → Tier 3, nothing filed, a neutral summary for mediation |

| Papers checked against each other | An heir's own phone | Left out by the rule, told privately |
|---|---|---|
| <img src="docs/screenshots/2-papers.png" width="300"> | <img src="docs/screenshots/3-heir-phone.png" width="200"> | <img src="docs/screenshots/4-heir-left-out.png" width="200"> |

| Tracking, with a late stage | Bank file |
|---|---|
| <img src="docs/screenshots/5-tracking.png" width="380"> | <img src="docs/screenshots/6-bank.png" width="380"> |

## Architecture: AI reads and explains, plain code decides

```mermaid
flowchart TB
    subgraph People
        OP["Operator<br/>(CSC / SHG)<br/>web app"]
        HEIR["Each heir<br/>private link + one-time code<br/>on their own phone"]
    end
    subgraph API["FastAPI: front door"]
        AUTH["Operator sign-in<br/>heir link + OTP"]
    end
    CM["Case manager<br/>picks the next step, the tool,<br/>and who must say yes"]
    SM["State machine<br/>20 states, 29 allowed moves,<br/>each with a precondition"]
    subgraph Tools
        READ["Two readers<br/>Groq vision + Tesseract<br/>→ compare"]
        NAMES["Name matcher<br/>Devanagari ↔ Latin"]
        RULES["Rules<br/>triage · shares (YAML, versioned)"]
        CHECK["Paper checks"]
        FORMS["Form maker<br/>Jinja → PDF"]
        TRACK["Tracker"]
        VALUE["Value engine"]
    end
    LOG[("SQLite + encrypted files<br/>append-only event log")]
    SIM["SIMULATED adapters<br/>tehsil filing · status feed · OTP/SMS · WhatsApp · bank"]

    OP --> AUTH
    HEIR --> AUTH
    AUTH --> CM --> SM
    CM --> Tools
    SM --> LOG
    Tools --> LOG
    FORMS -.-> SIM
    TRACK -.-> SIM
```

### Why it's agentic, and safe
The case manager holds one case for weeks. At every point it knows the next step, which tool does it, and which human must say yes: the operator, the heirs, the family, the bank. But **the AI never moves a case**. Only the state machine does, and only when every precondition holds:

- **Filing** needs: no open objection, no open paper mistake, every heir answered *this exact draft*, an heir with a share approved *this exact draft*, and the land revenue receipt.
- **An objection** can't be made to disappear: not by a new draft, and not by a later "approve" under family pressure. Only agreed mediation closes it.
- **Every move** writes an event row, and the database itself refuses to edit or delete events.

### The two readers
```
photo ─┬─ Groq vision (qwen/qwen3.8-27b), JSON with a fixed shape ─┐
       └─ Tesseract: find the table's cells, Hindi model for words, ├─ match rows ─ compare ─ agree → filled in
          English model for numbers (the Hindi model drops 1s) ────┘                         └ else → a person
```
Then arithmetic checks: an area of 0, a plot listed twice, or areas that don't add up to the total all go to a person, **even when both readers agree**. In testing, both readers once read 0.3500 as 0.8500. Only the total caught it.

The Hindi explanation is written from the **confirmed** record, never the photo, and is thrown away if it contains any number not in the record.

### Matching names across scripts
```
रामपाल  → r-ā-m(a)-p-ā-l(a) → drop the silent "a" (schwa deletion, right to left) → rampal
"Ram Pal Singh" → ram pal | singh                                                   → rampal + surname
```
Same name, extra surname → same-person affidavit. Close but not equal (रमेश / राजेश) → always asked, never merged: brothers share a father's name, so the father's name can't prove two names are one person.

### Valuation
| Step | Rule |
|---|---|
| Base | circle rate × area |
| Sales | nearby, last 3 years, adjusted for water and road |
| Weight | n ÷ (n + 5): more sales, more weight |
| Range | low = lower of base or bottom quarter; high moves from the base toward the top quarter by the weight |
| Thin data | fewer than 3 sales → base only, confidence **Low** |
| Title | mutation not complete → "not pledgeable yet" |

Confidence (0–10) comes from the number of sales, how recent they are, how far apart their prices are, how similar they are, and whether the papers agree on the area. Every reason is printed.

## Results so far

On **24 made-up printed khatauni photos (351 values)**, including blurred, tilted and badly-added-up ones:

| | Right | Wrong | Left blank |
|---|---|---|---|
| Groq vision alone | 339 | 12 | 0 |
| Tesseract alone | 316 | 1 | 34 |
| **Both, compared** | **290 filled in, all right** | **0 wrong values got through unchecked** | 61 sent to a person |

The vision AI never leaves a field blank: when it's unsure it still writes something plausible (रामदुलारी → रमदुलारी). The second reader is what makes it safe.

Also: **420 automated tests**, and the full demo run twice in a row with the internet blocked, from the photo to the bank file.

## What's real and what's simulated

| Real | Simulated (labelled on screen) |
|---|---|
| Photo reading (two readers), name matching, triage, share rules, paper checks, form drafting, the approval gate, the event log, tracking logic, the new-record check, the value engine, the Hindi explanation and voice, encrypted storage | Land record lookup, filing at the tehsil, stage updates (one scripted delay), OTP SMS, WhatsApp, the bank. These systems have no open connection. Each sits behind an adapter: swap the adapter, keep the logic |

Still to be checked with real people before any real use: the current text of s.108 (an amendment is reported and the section is challenged in court), the tehsil's paper list, normal stage times, settlement costs, and a bank's own checklist. They are all marked `[TO VALIDATE]` in the code and on screen.

## Tech stack

| Part | Uses |
|---|---|
| Backend | Python 3.12, FastAPI, SQLModel on SQLite, Pydantic |
| Reading | Groq (`qwen/qwen3.8-27b`), Tesseract 5 with Hindi data, OpenCV for straightening and table cells, rapidfuzz |
| Explaining | Groq (`openai/gpt-oss-120b`) with a numbers check, fixed Hindi sentences otherwise; macOS Hindi voice, offline |
| Documents | Jinja2 templates → WeasyPrint PDF, Noto Sans Devanagari |
| Privacy | Photos, PDFs and voice files encrypted at rest (Fernet); hidden photo data (like GPS) removed; only the last 4 digits of Aadhaar kept |
| Frontend | React, TypeScript, Vite, Tailwind, TanStack Query |
| Tests | pytest (420) |

The prototype uses the simple version of each part. In production these would become Postgres, a durable workflow engine, a task queue, a vector index for law citations, and Bhashini for Indian-language voice.

## Repository

```
backend/
  app/
    state_machine.py   the 20 states and their preconditions
    case_manager.py    next step, tool, who it waits for
    triage.py shares.py valuation.py names.py papers.py    the rules
    extract/           the two readers and the comparison
    consent.py         heir links, one-time codes, answers
    settlement.py tracking.py bank.py    Tier 2/3/4, tracking, hand-off
    drafting/          PDF templates (application, affidavit, settlement, letters, bank file)
    sim/               SIMULATED tehsil, status feed, records
  rules/up_v1.yaml     the succession rule, versioned, with citations
  config/              stages, bank checklist, valuation and settlement numbers [TO VALIDATE]
  tests/
frontend/src/          the operator app and the heir's phone page
data/                  made-up families, photos with their right answers, sales, recorded AI answers
```

## Run it locally (macOS)

```bash
brew install uv node tesseract pango
git clone <this repo> && cd khata-saathi
./start.sh                       # first run installs everything
```
Open `http://localhost:8000` and sign in as **anita**, PIN **2468** (demo operator). Click **Ram Pal, from the photo**.

A Groq key is optional (`export GROQ_API_KEY=…`). Without it, the sample photos use recorded Groq answers, marked **RECORDED**.

## Limits

A hackathon prototype: one state (UP), one record format, printed records only, made-up data, a demo sign-in, and simulated government and bank systems. The share rules are illustrative and not checked by a lawyer. Heirs under 18 aren't handled yet. **Not legal or financial advice.**
