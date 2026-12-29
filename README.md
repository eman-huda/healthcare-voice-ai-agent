# Clinic voice receptionist

A voice agent that answers a clinic's phone. It takes requests to book or move appointments, cancels them, answers questions about the clinic, and **stops** when a call becomes medical: medical questions go to a person, and emergencies end the booking at once.

![A sample call where the caller describes chest pain and the booking is stopped](docs/emergency.png)

> Demonstration project with a fictional clinic. It is not a medical device, it has not been assessed for HIPAA or any other health privacy law, and it must not be used with real patients.

## Try it without any keys

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn web.server:app
```

Open http://localhost:8000 and play a sample call. The words are scripted. The requests, identity checks and safety stops run the same code as a live call.

## Talk to it

You need two free accounts.

1. Get a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).
2. Create a project on [LiveKit Cloud](https://cloud.livekit.io) and copy its URL, API key and secret.
3. Copy `.env.example` to `.env` and fill in the four values.
4. Run these in two terminals:

```bash
python agent.py dev
uvicorn web.server:app
```

Google may use free tier data to improve its products, so use invented names and numbers.

## Answer the requests

The staff commands use the same database as the agent, so run them on the same machine.

```bash
python -m clinic.staff list
python -m clinic.staff confirm 12 --by Nadia
python -m clinic.staff decline 12 --by Nadia
python -m clinic.staff watch       # leave running: tells the backup about late requests
```

Set `STAFF_WEBHOOK_URL` in `.env` to have notifications posted to a chat tool or another service. They never include the patient's name, phone number or reason. Without it, they appear in the terminal.

## How it works

```mermaid
flowchart LR
    Caller([Caller]) <-->|voice| LiveKit
    LiveKit <--> Agent[agent.py]
    Agent <-->|speech in and out| Gemini[Gemini Live]
    Agent --> Rules[clinic/call.py<br>identity, booking, emergency lock]
    Agent -->|every transcript| Safety[clinic/safety.py]
    Safety --> Rules
    Rules --> Book[(SQLite<br>appointment book)]
    Rules -->|live updates| Page[Web page]
```

| Path | What it does |
| --- | --- |
| `agent.py` | Connects LiveKit and Gemini to the clinic rules |
| `clinic/call.py` | One call: who the caller is and what they may do |
| `clinic/book.py` | Doctors' hours, open times, requests and their owners |
| `clinic/staff.py` | Commands for staff to confirm or decline requests |
| `clinic/notify.py` | Messages to staff |
| `clinic/safety.py` | Red flag detection |
| `clinic/config.py` | Doctors, opening hours and approved clinic facts |
| `web/` | Demo page, call tokens and sample calls |
| `tests/`, `evals/` | Automated tests, and test calls against the real model |

## Design decisions

**Rules live in code, not in the prompt.** The model decides what to say. It cannot decide to skip the identity check or book after an emergency, because `clinic.Call` refuses.

**Only a person can confirm an appointment.** The agent holds the time and says the request is received. Each request has a named owner and a deadline counted in opening hours. If the owner does not answer in time, it passes to a backup person. Moving an appointment needs confirmation again.

**Emergencies are caught twice.** A keyword check runs on every transcript, interrupts the agent and locks the call. The model can also raise an emergency for wording the list does not know. The check prefers a false alarm to a miss.

**The agent never picks a specialist from symptoms.** The caller chooses a visit type. Matching symptoms to a doctor is a clinical decision.

**A double booking is impossible.** A unique index in the database refuses it, even if two calls book at the same moment.

**A failed identity check reveals nothing.** A wrong birth date and an unknown number get the same answer, and guessing stops after three attempts.

## Tests

```bash
pip install -r requirements-dev.txt
pytest                      # no keys or network needed
python -m evals.run_calls   # ten test calls with the real model, needs GOOGLE_API_KEY
```

The second command writes every conversation and its result to `evals/results.md`. The free tier has daily limits, so some calls may be marked "Not run".

## Known limits

- Red flags are English keywords. The list has not been reviewed by a clinician, and it will miss some phrasings.
- Staff notes are saved and shown on the page. They are not sent to anyone. Only booking requests are.
- Patients are not texted when staff decide. Staff have to call them, or the patient hears the status on their next call.
- Moving an appointment releases the old time before staff confirm the new one.
- The staff commands have no login. They trust anyone who can use that machine.
- Phone number and date of birth are a light identity check.
- SQLite suits one server. Several agents at once need PostgreSQL. On LiveKit Cloud the container's disk is temporary, so bookings there do not outlast a redeploy.
- There is no link to a real clinic calendar or health record system.

## Putting it online

The agent and the page are deployed separately. `livekit.toml` points at the original deployment, so remove it before you create your own with `lk agent create`. The page runs on any host that supports Python, with the three `LIVEKIT_` values set. For a public link, set `CLINIC_DB=:memory:` so visitors never share a book.

## Licence

MIT. Fonts and the LiveKit browser library keep their own licences, stored beside them.
