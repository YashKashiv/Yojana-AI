import json
import os
import re
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib import error, request


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"
DATA_FILE = BASE_DIR / "yojana_schemes_db.json"
ENV_FILE = BASE_DIR / ".env"


def load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_env_file(ENV_FILE)

HOST = os.getenv("APP_HOST", "127.0.0.1")
PORT = int(os.getenv("APP_PORT", "8000"))
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"


with DATA_FILE.open(encoding="utf-8") as handle:
    SCHEMES = json.load(handle)


def unique_values(extractor) -> List[str]:
    values = set()
    for scheme in SCHEMES:
        for value in extractor(scheme):
            if value:
                values.add(str(value).strip())
    return sorted(values)


AVAILABLE_STATES = unique_values(
    lambda scheme: scheme.get("eligibility", {}).get("residence", {}).get("states", [])
)
AVAILABLE_CATEGORIES = unique_values(
    lambda scheme: scheme.get("eligibility", {}).get("category", [])
)
AVAILABLE_OCCUPATIONS = unique_values(
    lambda scheme: scheme.get("eligibility", {}).get("occupation", [])
)
AVAILABLE_GENDERS = sorted(
    {
        scheme.get("eligibility", {}).get("gender")
        for scheme in SCHEMES
        if scheme.get("eligibility", {}).get("gender")
    }
)

UI_TEXT = {
    "en": {
        "needs_more_info": "A few details are still needed before checking the best schemes.",
        "no_match": "I could not find a strong exact match for {profile}. Try adding more details.",
        "found_match": "Found {count} likely schemes for {profile}. The strongest match is {scheme}.",
        "app_name": "Yojana AI",
    },
    "hi": {
        "needs_more_info": "बेहतर योजना मिलान के लिए कुछ और जानकारी चाहिए।",
        "no_match": "{profile} के लिए अभी कोई मजबूत सटीक योजना मैच नहीं मिला। कृपया कुछ और जानकारी जोड़ें।",
        "found_match": "{profile} के लिए {count} संभावित योजनाएं मिलीं। सबसे मजबूत मैच {scheme} है।",
        "app_name": "योजना AI",
    },
}

QUESTION_TEXT = {
    "en": {
        "age": ("Age", "Enter your age"),
        "gender": ("Gender", None),
        "state": ("State", None),
        "category": ("Category / Caste", None),
        "annual_income": ("Annual Income (INR)", "Example: 180000"),
        "occupation": ("Occupation", None),
        "land_owner": ("Do you own agricultural land?", None),
    },
    "hi": {
        "age": ("उम्र", "अपनी उम्र लिखें"),
        "gender": ("लिंग", None),
        "state": ("राज्य", None),
        "category": ("श्रेणी / जाति", None),
        "annual_income": ("वार्षिक आय (रुपये)", "उदाहरण: 180000"),
        "occupation": ("पेशा", None),
        "land_owner": ("क्या आपके पास कृषि भूमि है?", None),
    },
}

OPTION_LABELS = {
    "en": {
        "Female": "Female",
        "Male": "Male",
        "Other": "Other",
        "Yes": "Yes",
        "No": "No",
    },
    "hi": {
        "Female": "महिला",
        "Male": "पुरुष",
        "Other": "अन्य",
        "Yes": "हाँ",
        "No": "नहीं",
    },
}


def json_response(handler: BaseHTTPRequestHandler, payload: Dict[str, Any], status: int = 200) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def text_response(
    handler: BaseHTTPRequestHandler,
    content: str,
    content_type: str = "text/html; charset=utf-8",
    status: int = 200,
) -> None:
    body = content.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def normalize_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(value)).strip()
    return cleaned or None


def normalize_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return None
    text = str(value).strip().lower()
    if text in {"yes", "true", "1", "owned", "owner", "have land"}:
        return True
    if text in {"no", "false", "0", "no land", "landless"}:
        return False
    return None


def normalize_number(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value)
    digits = re.sub(r"[^\d]", "", str(value))
    return int(digits) if digits else None


def normalize_state(value: Optional[str]) -> Optional[str]:
    value = normalize_text(value)
    if not value:
        return None
    for state in AVAILABLE_STATES:
        if value.lower() == state.lower():
            return state
    return value.title()


def normalize_gender(value: Optional[str]) -> Optional[str]:
    value = normalize_text(value)
    if not value:
        return None
    mapping = {
        "male": "Male",
        "female": "Female",
        "man": "Male",
        "woman": "Female",
        "all": "All",
        "other": "Other",
    }
    return mapping.get(value.lower(), value.title())


def normalize_category(value: Optional[str]) -> Optional[str]:
    value = normalize_text(value)
    if not value:
        return None
    aliases = {
        "OBC": "OBC",
        "SC": "SC",
        "ST": "ST",
        "EWS": "EWS",
        "BPL": "BPL",
        "AAY": "AAY",
        "GENERAL": "General",
        "MINORITY": "Minority",
    }
    return aliases.get(value.upper(), value.title())


def normalize_occupation(value: Optional[str]) -> Optional[str]:
    value = normalize_text(value)
    if not value:
        return None
    for occupation in AVAILABLE_OCCUPATIONS:
        if value.lower() == occupation.lower():
            return occupation
    singular_map = {
        "farmer": "Farmer",
        "farmers": "Farmers",
        "student": "Student",
        "housewife": "Housewife",
        "homemaker": "Homemaker",
        "fisherman": "Fishermen",
        "fishermen": "Fishermen",
    }
    return singular_map.get(value.lower(), value.title())


def normalize_profile(profile: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "name": normalize_text(profile.get("name")),
        "age": normalize_number(profile.get("age")),
        "gender": normalize_gender(profile.get("gender")),
        "state": normalize_state(profile.get("state")),
        "category": normalize_category(profile.get("category")),
        "annual_income": normalize_number(profile.get("annual_income")),
        "occupation": normalize_occupation(profile.get("occupation")),
        "land_owner": normalize_bool(profile.get("land_owner")),
        "notes": normalize_text(profile.get("notes")),
    }


def detect_language(text: str) -> str:
    if re.search(r"[\u0900-\u097F]", text or ""):
        return "hi"
    return "en"


def localized_option(value: str, language: str) -> Dict[str, str]:
    return {
        "value": value,
        "label": OPTION_LABELS.get(language, OPTION_LABELS["en"]).get(value, value),
    }


def regex_extract(narrative: str) -> Dict[str, Any]:
    text = narrative or ""
    lower = text.lower()
    result: Dict[str, Any] = {
        "name": None,
        "age": None,
        "gender": None,
        "state": None,
        "category": None,
        "annual_income": None,
        "occupation": None,
        "land_owner": None,
        "notes": None,
    }

    name_match = re.search(r"\bname\s+is\s+([A-Za-z][A-Za-z\s]{1,40})", text, re.IGNORECASE)
    if name_match:
        result["name"] = name_match.group(1).strip()

    age_match = re.search(r"\b(\d{1,3})\s+years?\s+old\b|\bage\s+is\s+(\d{1,3})\b", lower)
    if age_match:
        result["age"] = int(next(group for group in age_match.groups() if group))

    if "female" in lower or "woman" in lower:
        result["gender"] = "Female"
    elif "male" in lower or "man" in lower:
        result["gender"] = "Male"

    for state in AVAILABLE_STATES:
        if state.lower() in lower:
            result["state"] = state
            break

    for category in AVAILABLE_CATEGORIES:
        if category.lower() in lower:
            result["category"] = category
            break

    income_match = re.search(r"(income|annual income|yearly income)[^\d]{0,10}([\d,]+)", lower)
    if income_match:
        result["annual_income"] = normalize_number(income_match.group(2))

    for occupation in AVAILABLE_OCCUPATIONS:
        if occupation.lower() in lower:
            result["occupation"] = occupation
            break

    if "landless" in lower or "no land" in lower:
        result["land_owner"] = False
    elif "own land" in lower or "land owner" in lower or "have land" in lower:
        result["land_owner"] = True

    return normalize_profile(result)


def groq_extract(narrative: str) -> Dict[str, Any]:
    if not GROQ_API_KEY:
        return regex_extract(narrative)

    prompt = (
        "Extract the applicant profile from the paragraph. "
        "Return strict JSON only with keys: name, age, gender, state, category, "
        "annual_income, occupation, land_owner, notes. Use null for unknown values. "
        "annual_income must be yearly income in INR if stated."
    )
    candidate_models = []
    for model_name in [GROQ_MODEL, "llama-3.3-70b-versatile", "llama-3.1-8b-instant"]:
        if model_name and model_name not in candidate_models:
            candidate_models.append(model_name)

    for model_name in candidate_models:
        payload = {
            "model": model_name,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": narrative},
            ],
            "response_format": {"type": "json_object"},
        }
        body = json.dumps(payload).encode("utf-8")
        groq_request = request.Request(
            GROQ_API_URL,
            data=body,
            headers={
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with request.urlopen(groq_request, timeout=25) as response:
                raw = json.loads(response.read().decode("utf-8"))
            content = raw["choices"][0]["message"]["content"]
            return normalize_profile(json.loads(content))
        except (error.URLError, error.HTTPError, TimeoutError, KeyError, IndexError, TypeError, json.JSONDecodeError):
            continue

    return regex_extract(narrative)


def merge_profile(base: Dict[str, Any], overrides: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(base)
    for key, value in overrides.items():
        if value not in (None, "", []):
            merged[key] = value
    return normalize_profile(merged)


def get_follow_up_questions(profile: Dict[str, Any], language: str) -> List[Dict[str, Any]]:
    questions: List[Dict[str, Any]] = []
    text_map = QUESTION_TEXT.get(language, QUESTION_TEXT["en"])
    if profile.get("age") is None:
        questions.append({"field": "age", "label": text_map["age"][0], "type": "number", "placeholder": text_map["age"][1]})
    if not profile.get("gender"):
        questions.append({
            "field": "gender",
            "label": text_map["gender"][0],
            "type": "select",
            "options": [localized_option(value, language) for value in ["Female", "Male", "Other"]],
        })
    if not profile.get("state"):
        questions.append({"field": "state", "label": text_map["state"][0], "type": "select", "options": AVAILABLE_STATES})
    if not profile.get("category"):
        questions.append({
            "field": "category",
            "label": text_map["category"][0],
            "type": "select",
            "options": [value for value in AVAILABLE_CATEGORIES if value != "All"],
        })
    if profile.get("annual_income") is None:
        questions.append({
            "field": "annual_income",
            "label": text_map["annual_income"][0],
            "type": "number",
            "placeholder": text_map["annual_income"][1],
        })
    if not profile.get("occupation"):
        questions.append({
            "field": "occupation",
            "label": text_map["occupation"][0],
            "type": "select",
            "options": [value for value in AVAILABLE_OCCUPATIONS if value != "All"],
        })
    if profile.get("land_owner") is None:
        questions.append({
            "field": "land_owner",
            "label": text_map["land_owner"][0],
            "type": "select",
            "options": [localized_option(value, language) for value in ["Yes", "No"]],
        })
    return questions


@dataclass
class MatchResult:
    score: int
    scheme: Dict[str, Any]
    reasons: List[str]
    cautions: List[str]


def evaluate_scheme(profile: Dict[str, Any], scheme: Dict[str, Any]) -> Optional[MatchResult]:
    eligibility = scheme.get("eligibility", {})
    reasons: List[str] = []
    cautions: List[str] = []
    score = 0

    age = profile.get("age")
    age_rule = eligibility.get("age", {})
    min_age = age_rule.get("min")
    max_age = age_rule.get("max")
    if age is not None:
        if min_age not in (None, 0) and age < min_age:
            return None
        if max_age not in (None, 0) and age > max_age:
            return None
        if min_age not in (None, 0) or max_age not in (None, 0):
            reasons.append(f"Matches age rule ({min_age or 'Any'}-{max_age or 'Any'})")
            score += 10

    gender_rule = normalize_gender(eligibility.get("gender"))
    if profile.get("gender") and gender_rule and gender_rule != "All":
        if profile["gender"] != gender_rule:
            return None
        reasons.append(f"Eligible gender: {gender_rule}")
        score += 12

    residence = eligibility.get("residence", {})
    eligible_states = residence.get("states", []) or []
    if profile.get("state") and eligible_states:
        if profile["state"] not in eligible_states:
            return None
        reasons.append(f"Available in {profile['state']}")
        score += 20

    category_rule = eligibility.get("category", []) or []
    user_category = profile.get("category")
    if user_category and category_rule and "All" not in category_rule:
        if user_category not in category_rule:
            return None
        reasons.append(f"Category fits: {user_category}")
        score += 12

    income_rule = eligibility.get("income", {})
    user_income = profile.get("annual_income")
    if user_income is not None:
        max_income = income_rule.get("max")
        min_income = income_rule.get("min")
        if max_income not in (None, 0) and user_income > max_income:
            return None
        if min_income not in (None, 0) and user_income < min_income:
            return None
        if max_income not in (None, 0) or min_income not in (None, 0):
            reasons.append("Income appears within the scheme limit")
            score += 14

    occupation_rule = eligibility.get("occupation", []) or []
    user_occupation = profile.get("occupation")
    if user_occupation and occupation_rule and "All" not in occupation_rule:
        lower_rule = {value.lower() for value in occupation_rule}
        if user_occupation.lower() not in lower_rule:
            return None
        reasons.append(f"Occupation fits: {user_occupation}")
        score += 10

    land_required = eligibility.get("land_ownership_required")
    if land_required and profile.get("land_owner") is False:
        return None
    if land_required and profile.get("land_owner") is True:
        reasons.append("Land ownership requirement satisfied")
        score += 8

    if eligibility.get("special_conditions"):
        cautions.append(eligibility["special_conditions"])
    if scheme.get("benefits", {}).get("financial"):
        score += 6
    if scheme.get("application", {}).get("official_website"):
        score += 2

    return MatchResult(score=score, scheme=scheme, reasons=reasons, cautions=cautions)


def rank_schemes(profile: Dict[str, Any], limit: int = 8) -> List[Dict[str, Any]]:
    matches: List[MatchResult] = []
    for scheme in SCHEMES:
        match = evaluate_scheme(profile, scheme)
        if match is not None:
            matches.append(match)

    matches.sort(
        key=lambda item: (item.score, item.scheme.get("metadata", {}).get("launch_year") or 0),
        reverse=True,
    )

    ranked = []
    for item in matches[:limit]:
        scheme = item.scheme
        ranked.append(
            {
                "scheme_id": scheme.get("scheme_id"),
                "scheme_name": scheme.get("scheme_name"),
                "scheme_type": scheme.get("scheme_type"),
                "description": scheme.get("description"),
                "financial_benefit": scheme.get("benefits", {}).get("financial"),
                "non_financial_benefit": scheme.get("benefits", {}).get("non_financial"),
                "documents_required": scheme.get("documents_required", []),
                "apply_mode": scheme.get("application", {}).get("mode"),
                "apply_link": scheme.get("application", {}).get("apply_link"),
                "official_website": scheme.get("application", {}).get("official_website"),
                "special_conditions": scheme.get("eligibility", {}).get("special_conditions"),
                "tags": scheme.get("tags", []),
                "score": item.score,
                "reasons": item.reasons,
                "cautions": item.cautions,
            }
        )
    return ranked


def translate_results_with_groq(results: List[Dict[str, Any]], summary: str, language: str) -> Dict[str, Any]:
    if language != "hi" or not GROQ_API_KEY or not results:
        return {"summary": summary, "results": results}

    compact_results = []
    for item in results:
        compact_results.append(
            {
                "scheme_name": item["scheme_name"],
                "scheme_type": item["scheme_type"],
                "description": item["description"],
                "financial_benefit": item["financial_benefit"],
                "non_financial_benefit": item["non_financial_benefit"],
                "reasons": item["reasons"],
                "cautions": item["cautions"],
            }
        )

    prompt = (
        "Translate the provided JSON to Hindi in natural user-facing language. "
        "Keep scheme names and URLs unchanged. Return strict JSON with keys summary and results."
    )
    candidate_models = []
    for model_name in [GROQ_MODEL, "llama-3.3-70b-versatile", "llama-3.1-8b-instant"]:
        if model_name and model_name not in candidate_models:
            candidate_models.append(model_name)

    for model_name in candidate_models:
        payload = {
            "model": model_name,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps({"summary": summary, "results": compact_results}, ensure_ascii=False)},
            ],
            "response_format": {"type": "json_object"},
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        groq_request = request.Request(
            GROQ_API_URL,
            data=body,
            headers={
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with request.urlopen(groq_request, timeout=30) as response:
                raw = json.loads(response.read().decode("utf-8"))
            translated = json.loads(raw["choices"][0]["message"]["content"])
            translated_results = translated.get("results", [])
            for index, item in enumerate(translated_results):
                if index < len(results):
                    for key in ["scheme_type", "description", "financial_benefit", "non_financial_benefit", "reasons", "cautions"]:
                        if key in item:
                            results[index][key] = item[key]
            return {"summary": translated.get("summary", summary), "results": results}
        except (error.URLError, error.HTTPError, TimeoutError, KeyError, IndexError, TypeError, json.JSONDecodeError):
            continue

    return {"summary": summary, "results": results}


def build_summary(profile: Dict[str, Any], results: List[Dict[str, Any]], language: str) -> str:
    parts = []
    if profile.get("name"):
        parts.append(profile["name"])
    if profile.get("age") is not None:
        parts.append(f"{profile['age']} years" if language == "en" else f"{profile['age']} वर्ष")
    if profile.get("state"):
        parts.append(profile["state"])
    if profile.get("category"):
        parts.append(profile["category"])
    profile_text = ", ".join(parts) if parts else ("this applicant" if language == "en" else "इस आवेदक")
    if not results:
        return UI_TEXT[language]["no_match"].format(profile=profile_text)
    return UI_TEXT[language]["found_match"].format(
        count=len(results),
        profile=profile_text,
        scheme=results[0]["scheme_name"],
    )


class YojanaHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            text_response(self, (TEMPLATES_DIR / "index.html").read_text(encoding="utf-8"))
            return
        if self.path == "/static/styles.css":
            text_response(self, (STATIC_DIR / "styles.css").read_text(encoding="utf-8"), "text/css; charset=utf-8")
            return
        if self.path == "/static/app.js":
            text_response(self, (STATIC_DIR / "app.js").read_text(encoding="utf-8"), "application/javascript; charset=utf-8")
            return
        if self.path == "/api/meta":
            json_response(
                self,
                {
                    "states": AVAILABLE_STATES,
                    "categories": [value for value in AVAILABLE_CATEGORIES if value != "All"],
                    "occupations": [value for value in AVAILABLE_OCCUPATIONS if value != "All"],
                    "genders": [value for value in AVAILABLE_GENDERS if value != "All"],
                    "scheme_count": len(SCHEMES),
                    "groq_enabled": bool(GROQ_API_KEY),
                    "groq_model": GROQ_MODEL,
                    "app_name_en": UI_TEXT["en"]["app_name"],
                    "app_name_hi": UI_TEXT["hi"]["app_name"],
                },
            )
            return
        json_response(self, {"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if self.path != "/api/process":
            json_response(self, {"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
            return

        content_length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(content_length).decode("utf-8") if content_length else "{}"
        try:
            payload = json.loads(raw_body)
        except json.JSONDecodeError:
            json_response(self, {"error": "Invalid JSON body"}, status=HTTPStatus.BAD_REQUEST)
            return

        narrative = normalize_text(payload.get("narrative")) or ""
        answers = payload.get("answers") or {}
        language = detect_language(narrative)
        if not narrative and not answers:
            json_response(self, {"error": "Please provide a paragraph or answers to continue."}, status=HTTPStatus.BAD_REQUEST)
            return

        extracted = groq_extract(narrative) if narrative else {}
        profile = merge_profile(extracted, answers)
        questions = get_follow_up_questions(profile, language)
        if questions:
            json_response(
                self,
                {
                    "status": "needs_more_info",
                    "language": language,
                    "profile": profile,
                    "questions": questions,
                    "message": UI_TEXT[language]["needs_more_info"],
                },
            )
            return

        results = rank_schemes(profile)
        summary = build_summary(profile, results, language)
        localized = translate_results_with_groq(results, summary, language)
        json_response(
            self,
            {
                "status": "complete",
                "language": language,
                "profile": profile,
                "summary": localized["summary"],
                "results": localized["results"],
                "groq_enabled": bool(GROQ_API_KEY),
                "groq_model": GROQ_MODEL,
            },
        )

    def log_message(self, format: str, *args: Any) -> None:
        return


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), YojanaHandler)
    print(f"Yojana AI running at http://{HOST}:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
