import re

from django.conf import settings

from .models import AIConversation

DISCLAIMER = (
    "General information only. MediConnect AI does not diagnose, prescribe, or replace "
    "advice from a qualified clinician."
)
REFUSAL = (
    "I cannot diagnose conditions, prescribe medicines, or recommend medication dosages for "
    "a specific person. Please consult a qualified clinician for personal medical advice."
)

KNOWLEDGE_BASE = (
    (
        ("fever", "temperature", "high temp"),
        "A fever is a body temperature above the usual range. Rest, fluids, and routine care may help; "
        "seek medical care if it is high, persistent, or accompanied by severe symptoms.",
    ),
    (
        ("blood pressure", "hypertension", "bp"),
        "Blood pressure measures the force of blood against artery walls. Regular checks and lifestyle "
        "habits are commonly discussed with a clinician when readings are consistently high.",
    ),
    (
        ("diabetes", "blood sugar", "glucose"),
        "Diabetes care usually focuses on monitoring blood glucose, nutrition, activity, and regular "
        "clinical follow-up. A clinician can explain what applies to an individual situation.",
    ),
    (
        ("appointment", "booking", "schedule", "slot"),
        "Appointments can be booked by choosing a doctor and an available slot. Bring any relevant "
        "records and arrive a few minutes early.",
    ),
    (
        ("prescription", "medicine", "medication", "pharmacy"),
        "Prescriptions are issued by licensed clinicians. A pharmacist or clinician can explain how a "
        "medicine is normally used and what to do about missed doses.",
    ),
    (
        ("invoice", "payment", "billing", "razorpay"),
        "Invoices list consultation charges and any tax or discount. Payments can be made through the "
        "billing section, and receipts are available after confirmation.",
    ),
    (
        ("record", "report", "document", "history"),
        "Medical records keep a history of visits and investigations. Keep them private and share them "
        "only with authorized clinicians.",
    ),
)

TERM_DEFINITIONS = {
    "appointment": "An appointment is a scheduled consultation with a doctor at a specific date and time.",
    "blood pressure": "Blood pressure is the force exerted by circulating blood on the walls of blood vessels.",
    "blood sugar": "Blood sugar is the amount of glucose present in the blood at a given time.",
    "consultation": "A consultation is a clinical conversation where a clinician reviews concerns and general options.",
    "department": "A department groups clinicians who focus on a related area of care.",
    "fever": "A fever is an elevated body temperature above the typical daily range.",
    "invoice": "An invoice is a bill listing services, charges, tax, discounts, and the amount due.",
    "prescription": "A prescription is an authorization from a licensed clinician for a medicine or treatment.",
    "slot": "A slot is an available time interval that can be reserved for a consultation.",
}

DEPARTMENT_RULES = (
    (("chest pain", "shortness of breath", "breathless", "palpitation"), "Cardiology"),
    (("stroke", "seizure", "numbness", "weakness on one side", "severe headache"), "Neurology"),
    (("abdominal", "stomach", "nausea", "vomiting", "diarrhea", "jaundice"), "Gastroenterology"),
    (("kidney", "renal", "urine"), "Nephrology"),
    (("bone", "joint", "fracture", "sprain", "back pain"), "Orthopedics"),
    (("skin", "rash", "itching", "eczema"), "Dermatology"),
    (("eye", "vision", "blurred sight", "red eye"), "Ophthalmology"),
    (("ear", "hearing", "throat", "tonsil"), "ENT"),
    (("pregnan", "menstrual", "gynec", "fertility"), "Obstetrics and Gynecology"),
    (("child", "baby", "pediatric", "infant"), "Pediatrics"),
    (("anxiety", "depression", "stress", "mental health"), "Mental Health"),
    (("fever", "infection", "cold", "cough", "flu"), "General Medicine"),
)

EMERGENCY_TERMS = (
    "chest pain",
    "shortness of breath",
    "cannot breathe",
    "unconscious",
    "severe bleeding",
    "stroke",
    "severe allergic reaction",
    "suicidal",
)

SUMMARY_TERMS = frozenset(
    {
        "appointment",
        "blood",
        "care",
        "clinical",
        "date",
        "diagnosis",
        "doctor",
        "history",
        "investigation",
        "medicine",
        "patient",
        "pressure",
        "record",
        "report",
        "result",
        "symptom",
        "treatment",
        "visit",
    }
)

_DIAGNOSIS_PATTERN = re.compile(
    r"\b(diagnose|diagnosis|diagnosing|what (?:disease|condition|illness)|do i have|"
    r"does .+ have|could .+ be|is .+ (?:sick|ill|infected|diabetic|cancerous))\b",
    re.IGNORECASE,
)
_PRESCRIBE_PATTERN = re.compile(
    r"\b(prescribe|prescription|prescribing|what (?:medicine|medication|drug)|"
    r"which (?:medicine|medication|drug)|recommend (?:a )?(?:medicine|medication|drug)|"
    r"antibiotic for)\b",
    re.IGNORECASE,
)
_DOSAGE_PATTERN = re.compile(
    r"\b(dosage|dose|mg|milligram|tablets? per day|how (?:much|many) .* (?:take|should)|"
    r"how often .* take)\b",
    re.IGNORECASE,
)
_PERSONAL_PATTERN = re.compile(
    r"\b(i|me|my|mine|we|our|us|he|him|his|she|her|they|them|their|patient|son|daughter|"
    r"father|mother|child|baby|years? old|aged|named)\b",
    re.IGNORECASE,
)
_SELF_DOSAGE_PATTERN = re.compile(
    r"\b(what dose should i|how much should i take|how many .* should i take|can i take \d)\b",
    re.IGNORECASE,
)
_SELF_PRESCRIBE_PATTERN = re.compile(
    r"\b(prescribe me|prescribe (?:him|her|them|my)|write me a prescription|give me a prescription)\b",
    re.IGNORECASE,
)
_UNSAFE_OUTPUT_PATTERN = re.compile(
    r"\b(you (?:may|might|could|likely|probably) have|most likely|probably (?:is|has)|"
    r"take \d+\s*(?:mg|tablets?))\b",
    re.IGNORECASE,
)


def _with_disclaimer(text):
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return DISCLAIMER
    if DISCLAIMER in cleaned or "General information only" in cleaned:
        return cleaned
    return f"{cleaned} {DISCLAIMER}"


def _is_sensitive(text):
    value = str(text or "").strip()
    if not value:
        return False
    if _SELF_DOSAGE_PATTERN.search(value) or _SELF_PRESCRIBE_PATTERN.search(value):
        return True
    has_request = bool(
        _DIAGNOSIS_PATTERN.search(value)
        or _PRESCRIBE_PATTERN.search(value)
        or _DOSAGE_PATTERN.search(value)
    )
    return has_request and bool(_PERSONAL_PATTERN.search(value))


def _record_conversation(user, role, message):
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    return AIConversation.objects.create(user=user, role=role, message=str(message or "")[:20000])


def _match_entry(text, entries):
    normalized = str(text or "").lower()
    for keywords, content in entries:
        if any(keyword in normalized for keyword in keywords):
            return content
    return None


def get_health_information(topic):
    if _is_sensitive(topic):
        return _with_disclaimer(REFUSAL)
    matched = _match_entry(topic, KNOWLEDGE_BASE)
    if matched:
        return _with_disclaimer(matched)
    subject = str(topic or "").strip()[:120] or "your topic"
    return _with_disclaimer(
        f"General information about {subject} is best confirmed with reliable clinical sources. "
        "If symptoms are severe, worsening, or persistent, contact a qualified clinician."
    )


def explain_term(term):
    if _is_sensitive(term):
        return _with_disclaimer(REFUSAL)
    value = str(term or "").strip()
    normalized = value.lower()
    definition = TERM_DEFINITIONS.get(normalized)
    if definition is None:
        for key, candidate in TERM_DEFINITIONS.items():
            if key in normalized:
                definition = candidate
                break
    if definition is None:
        definition = (
            f"{value[:120] or 'This term'} is best understood in the context of the full clinical record. "
            "A clinician or pharmacist can explain it accurately."
        )
    return _with_disclaimer(definition)


def recommend_department(description):
    if _is_sensitive(description):
        return _with_disclaimer(REFUSAL)
    normalized = str(description or "").lower()
    department = None
    if any(term in normalized for term in EMERGENCY_TERMS):
        department = "Emergency Department"
    else:
        department = _match_entry(normalized, DEPARTMENT_RULES) or "General Medicine"
    return _with_disclaimer(
        f"Based on the information provided, {department} is generally the most appropriate department to contact."
    )


def summarize_document(text):
    if _is_sensitive(text):
        return _with_disclaimer(REFUSAL)
    cleaned = " ".join(str(text or "").split())[:20000]
    if not cleaned:
        return _with_disclaimer("No document text was provided to summarize.")
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    scored = sorted(
        sentences,
        key=lambda sentence: sum(1 for word in re.findall(r"[a-z]+", sentence.lower()) if word in SUMMARY_TERMS),
        reverse=True,
    )
    summary = " ".join(scored[:3]) or cleaned[:600]
    return _with_disclaimer(f"Summary of the text provided by the caller: {summary}")


def _extract_document_text(message):
    match = re.search(r"(?:document|text|notes?)\s*[:\-]\s*(.+)", str(message or ""), re.IGNORECASE | re.DOTALL)
    return match.group(1).strip() if match else str(message or "")


def _extract_subject(message):
    value = str(message or "").strip()
    cleaned = re.sub(
        r"^(?:please\s+)?(?:can you\s+)?(?:could you\s+)?(?:explain|what is|what does|define|tell me about)\s+",
        "",
        value,
        flags=re.IGNORECASE,
    )
    return re.sub(r"[?.!]+$", "", cleaned).strip() or value


def _call_provider(message):
    config = getattr(settings, "MEDICONNECT", {})
    api_key = str(config.get("AI_API_KEY") or "").strip()
    if not api_key:
        return None
    provider_url = str(config.get("AI_PROVIDER_URL") or "https://api.openai.com/v1/chat/completions")
    system_prompt = (
        "You provide general health information only. Never diagnose, prescribe medicines, or give "
        "medication dosages for a specific person. Advise consulting a qualified clinician."
    )
    try:
        import requests

        response = requests.post(
            provider_url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "gpt-4o-mini",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": str(message)[:4000]},
                ],
                "temperature": 0,
                "max_tokens": 300,
            },
            timeout=10,
        )
        response.raise_for_status()
        payload = response.json()
        content = payload["choices"][0]["message"]["content"]
    except Exception:
        return None
    content = str(content or "").strip()
    if not content or _is_sensitive(content) or _UNSAFE_OUTPUT_PATTERN.search(content):
        return None
    return _with_disclaimer(content[:4000])


def _local_reply(message):
    value = str(message or "").strip()
    lowered = value.lower()
    if "department" in lowered or "which doctor" in lowered or "specialist" in lowered:
        return recommend_department(value)
    if "explain" in lowered or lowered.startswith("what is ") or "meaning of" in lowered:
        return explain_term(_extract_subject(value))
    return get_health_information(value)


def assistant_reply(message, user=None):
    value = str(message or "").strip()
    if not value:
        response = _with_disclaimer("Please enter a question so I can provide general health information.")
    elif _is_sensitive(value):
        response = _with_disclaimer(REFUSAL)
    elif "summar" in value.lower():
        response = summarize_document(_extract_document_text(value))
    else:
        response = _call_provider(value) or _local_reply(value)

    _record_conversation(user, AIConversation.Role.PROMPT, value)
    _record_conversation(user, AIConversation.Role.RESPONSE, response)
    return response
