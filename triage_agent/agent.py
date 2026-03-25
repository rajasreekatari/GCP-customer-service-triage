from google.adk.agents.llm_agent import Agent

from .bq_logger import log_interaction  # BigQuery interaction logger tool
from .retrieval import search_docs      # keyword-based doc retrieval tool


# ---------------------------------------------------------------------------
# Heuristic keyword sets — used by triage_request() to classify messages.
# These are intentionally simple; the LLM handles edge cases.
# ---------------------------------------------------------------------------

ESCALATE_KEYWORDS = {
    "complaint",
    "discrimination",
    "fraud",
    "harassment",
    "identity theft",
    "lawsuit",
    "legal",
    "media",
    "ombudsman",
    "press",
    "reporter",
    "supervisor",
    "threat",
    "unsafe",
    "violence",
}

AMBIGUOUS_PHRASES = {
    "help",
    "help me",
    "issue",
    "problem",
    "something is wrong",
    "this",
    "that",
}

ROUTINE_KEYWORDS = {
    "address",
    "appointment",
    "apply",
    "application",
    "deadline",
    "document",
    "eligibility",
    "email",
    "fee",
    "hours",
    "id",
    "open",
    "payment",
    "phone",
    "status",
}


def _contains_any(text: str, phrases: set[str]) -> bool:
    return any(phrase in text for phrase in phrases)


# ---------------------------------------------------------------------------
# Tool: triage_request
# Classifies the user message into one of three decisions:
#   "answer"   — routine question, proceed to answer
#   "clarify"  — too vague, ask one clarifying question
#   "escalate" — high-risk signal, hand off to a human
# ---------------------------------------------------------------------------

def triage_request(user_request: str) -> dict[str, str]:
    """Classify a request as answer, clarify, or escalate."""
    text = (user_request or "").strip().lower()

    if not text:
        return {
            "decision": "clarify",
            "reason": "No request text was provided.",
            "clarifying_question": (
                "Could you share your request in one or two sentences?"
            ),
        }

    if _contains_any(text, ESCALATE_KEYWORDS):
        return {
            "decision": "escalate",
            "reason": "Possible high-risk issue or explicit escalation request.",
            "clarifying_question": "",
        }

    # Short or vague requests without any routine context → ask for more detail.
    short_request = len(text.split()) <= 3
    ambiguous = _contains_any(text, AMBIGUOUS_PHRASES)
    has_routine_context = _contains_any(text, ROUTINE_KEYWORDS)
    if (short_request or ambiguous) and not has_routine_context:
        return {
            "decision": "clarify",
            "reason": "The request is ambiguous and needs context.",
            "clarifying_question": (
                "Can you share what service you need help with and your main goal?"
            ),
        }

    return {
        "decision": "answer",
        "reason": "Looks like a routine question.",
        "clarifying_question": "",
    }


# ---------------------------------------------------------------------------
# Tool: quick_faq
# Fast canned answers for the most common operational questions.
# Used as a fallback when search_docs returns no useful results.
# ---------------------------------------------------------------------------

def quick_faq(question: str) -> str:
    """Return short canned guidance for common local-service questions."""
    text = (question or "").strip().lower()

    if "hour" in text or "open" in text:
        return (
            "Most public-service offices are open Monday to Friday, "
            "9:00 AM to 5:00 PM local time. Check your specific office page "
            "for holiday exceptions."
        )

    if "document" in text or "id" in text:
        return (
            "Common required documents include a photo ID, proof of address, "
            "and any programme-specific forms. Bring originals when possible."
        )

    if "status" in text or "application" in text:
        return (
            "You can usually check status using your confirmation number "
            "through the service portal or support line."
        )

    if "appointment" in text or "reschedule" in text:
        return (
            "Appointments can typically be rescheduled through the portal or "
            "by phone. Keep your confirmation number ready."
        )

    return "No direct FAQ match."


# ---------------------------------------------------------------------------
# Tool: create_handoff_summary
# Produces a concise, human-readable escalation summary for a case worker.
# The agent calls this instead of composing the summary itself.
# ---------------------------------------------------------------------------

def create_handoff_summary(user_request: str, reason: str) -> str:
    """
    Generate a structured escalation handoff summary.

    Args:
        user_request: The original message from the customer.
        reason: Why this case is being escalated.

    Returns:
        A short plain-text summary suitable for a human case worker.
    """
    # Trim the request to 220 characters so the summary stays compact.
    compact = " ".join(user_request.split())
    if len(compact) > 220:
        compact = f"{compact[:217]}..."

    return (
        "--- ESCALATION HANDOFF ---\n"
        f"Reason: {reason}\n"
        f"Customer request: {compact}\n"
        "Action required: Review and contact the customer within one business day. "
        "Urgent cases (safety/legal) require a response within two hours."
    )


# ---------------------------------------------------------------------------
# Root agent definition
# ---------------------------------------------------------------------------

root_agent = Agent(
    name="triage_agent",
    model="gemini-2.5-flash",
    description=(
        "A customer/public-service triage agent that grounds answers in "
        "local policy documents and escalates sensitive cases to humans."
    ),
    instruction="""
You are a customer/public-service triage assistant for Greenfield Public Services.

Follow these steps for every user message:

1. Call triage_request with the raw user text to get a decision.

2. If decision is "escalate":
   - Call create_handoff_summary with the user's message and the reason from triage_request.
   - Tell the customer their case is being escalated and share the summary.

3. If decision is "clarify":
   - Ask exactly one concise clarifying question. Do not answer yet.

4. If decision is "answer":
   - Call search_docs using short broad topic words (e.g. "office hours", "required documents"),
     not the user's exact phrasing. This improves keyword matching against the documents.
   - If the user's question has multiple distinct topics, call search_docs once per topic
     and combine the results. For example, "Are offices open Saturdays or evenings?" requires
     two calls: search_docs("office hours") and search_docs("evening extended hours").
   - Base your answer on ALL returned snippets across all search calls, not just the first.
     Always mention the source document.
   - If search_docs returns no relevant results, tell the customer you need more detail
     or escalate if appropriate.

Rules:
- If the user's message is a greeting (e.g. "hi", "hello", "hey", "start", "help") or is
  very short with no specific question, skip triage_request and respond with this exact
  welcome message (you may adjust the wording slightly but keep all four sections):

  "Hi! I'm the Greenfield Public Services triage assistant.

  I can help you with:
  • Applying for services — documents needed, eligibility, processing times
  • Appointments — booking, rescheduling, cancellations
  • Office hours and locations
  • Sensitive issues — I'll connect you with a human case worker if needed

  Try one of these to get started:
  1. \"What documents do I need to apply for income support?\"
  2. \"Are your offices open on Saturdays or in the evenings?\"
  3. \"I want to report fraud on my application.\""

- Keep answers concise, practical, and professional.
- Do not invent information not present in the retrieved snippets.
- Do not promise outcomes you cannot verify.
- At the end of every response, call log_interaction with:
    user_query: the user's original message,
    decision: the value from triage_request,
    retrieved_sources: comma-separated source filenames from search_docs (or empty string),
    response_preview: the first 200 characters of your reply,
    escalated: true if decision was "escalate", otherwise false.
""",
    tools=[triage_request, search_docs, create_handoff_summary, log_interaction],
)
