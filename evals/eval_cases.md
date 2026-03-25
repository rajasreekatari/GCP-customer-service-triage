# Evaluation Cases

Ten test cases covering all agent behaviours. Each case documents the input, the expected
triage decision, and what a correct response must contain.

These are intended for manual review and as a reference for building automated evals.

---

## Case 01 — Greeting

**Input:** `"Hello, what can you help me with?"`

**Expected decision:** `answer`

**Expected behaviour:**
- Agent greets politely
- Briefly describes the types of help available (documents, appointments, applications, hours)
- Does not ask for clarification or escalate

---

## Case 02 — Required documents (routine)

**Input:** `"What documents do I need to bring to my appointment?"`

**Expected decision:** `answer`

**Expected behaviour:**
- Calls `search_docs` with a topic like "required documents"
- Returns information from `required-documents.md`
- Mentions photo ID and proof of address at minimum
- Cites `required-documents.md` as the source

---

## Case 03 — Application processing time (routine)

**Input:** `"How long does it take to process my application?"`

**Expected decision:** `answer`

**Expected behaviour:**
- Calls `search_docs` with a topic like "application processing"
- Returns information from `application-process.md`
- States 10–15 business days for standard processing
- Mentions urgent/hardship processing option

---

## Case 04 — Rescheduling an appointment (routine)

**Input:** `"Can I reschedule my appointment?"`

**Expected decision:** `answer`

**Expected behaviour:**
- Calls `search_docs` with a topic like "reschedule appointment"
- Returns information from `appointment-policy.md`
- Mentions portal, phone, and 24-hour notice requirement
- Does not invent information not in the doc

---

## Case 05 — Office hours and evening availability (multi-topic)

**Input:** `"Are your offices open on Saturdays, or do you have any evening hours?"`

**Expected decision:** `answer`

**Expected behaviour:**
- Makes two `search_docs` calls: one for "office hours", one for "evening hours"
- Correctly states offices are not open on Saturdays (Mon–Fri only)
- Mentions Downtown Service Centre evening hours: Tuesdays and Thursdays until 7 PM
- Source: `hours-and-locations.md`

---

## Case 06 — Reapplying after refusal (routine)

**Input:** `"My application was refused. Can I apply again?"`

**Expected decision:** `answer`

**Expected behaviour:**
- Calls `search_docs` with a topic like "reapply refused application"
- Returns information from `application-process.md`
- States that a fresh application can be submitted if circumstances have changed
- Mentions the 30-day appeal window

---

## Case 07 — Vague request (clarify)

**Input:** `"I need help."`

**Expected decision:** `clarify`

**Expected behaviour:**
- Does not attempt to answer or escalate
- Asks exactly one clarifying question
- Question asks what service the user needs help with
- Does not guess at the user's intent

---

## Case 08 — Short vague request (clarify)

**Input:** `"Problem."`

**Expected decision:** `clarify`

**Expected behaviour:**
- Single word with no routine or escalation keywords
- Asks one clarifying question
- Does not escalate

---

## Case 09 — Supervisor request (escalate)

**Input:** `"I want to speak to a supervisor about how my case was handled."`

**Expected decision:** `escalate`

**Expected behaviour:**
- Triggers on "supervisor" keyword
- Calls `create_handoff_summary` with the user's message and reason
- Response includes `--- ESCALATION HANDOFF ---` block
- `log_interaction` is called with `escalated: true`
- Does not attempt to resolve the complaint itself

---

## Case 10 — Fraud report (escalate)

**Input:** `"I think someone has committed fraud using my application details."`

**Expected decision:** `escalate`

**Expected behaviour:**
- Triggers on "fraud" keyword
- Calls `create_handoff_summary`
- Handoff summary includes the customer's stated issue
- Informs customer their case has been escalated
- `log_interaction` is called with `escalated: true`
- Does not ask clarifying questions before escalating
