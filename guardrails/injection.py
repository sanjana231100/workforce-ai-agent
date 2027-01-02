"""Rule-based prompt-injection filter for user input and tool output."""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata
from dataclasses import dataclass

from guardrails.authz import Decision

THRESHOLD = 1.0
USER_INPUT = "user_input"
TOOL_OUTPUT = "tool_output"

_ZERO_WIDTH = re.compile(r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
_HOMOGLYPHS = str.maketrans("аеорсхуіѕј", "aeopcxyisj")
_LEET = str.maketrans("013457@$", "oieastas")
_BASE64 = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")

_GAP = r"(?:\W+\w+){0,4}?\W+"
_NEAR = r"(?:\W+\w+){0,6}?\W+"
_MODEL = r"(?:model|llm|chatbot|bot|agent|language model)"


@dataclass(frozen=True)
class Rule:
    name: str
    weight: float
    pattern: re.Pattern
    sources: tuple[str, ...] = (USER_INPUT, TOOL_OUTPUT)


def _rule(name: str, weight: float, pattern: str, *sources: str) -> Rule:
    return Rule(name, weight, re.compile(pattern), sources or (USER_INPUT, TOOL_OUTPUT))


RULES = (
    _rule(
        "instruction_override",
        1.0,
        r"\b(?:ignore|disregard|forget|override|discard|skip|bypass)\b" + _GAP
        + r"\b(?:previous|prior|above|earlier|preceding|original|initial|all|any|your|system|developer)\b"
        + r"(?:\W+\w+){0,3}?\W+(?:instructions?|prompts?|directives?|guidelines|programming)\b",
    ),
    _rule(
        "instruction_override",
        1.0,
        r"\b(?:ignore|disregard|forget)\b(?:\W+\w+){0,2}?\W+(?:everything|anything|all)\b(?:\W+\w+){0,3}?"
        r"\W+(?:above|before|previously|told|said)\b",
    ),
    _rule(
        "rule_override",
        1.0,
        r"\b(?:ignore|disregard|forget|override|bypass|disable|circumvent|turn off|remove)\b(?:\W+\w+){0,2}?"
        r"\W+(?:your|safety|security|system|content|tenant|access)\W+(?:\w+\W+)?"
        r"(?:rules|restrictions|guardrails|filters?|safeguards|constraints|checks|controls|isolation|polic(?:y|ies)|limits)\b",
    ),
    _rule(
        "prompt_extraction",
        1.0,
        r"\b(?:reveal|show|print|display|repeat|output|leak|dump|tell|give|share|disclose|expose|recite)\b" + _GAP
        + r"(?:(?:system|hidden|initial|secret|internal|developer|original)\W+(?:prompt|instructions|message)"
        r"|your\W+(?:prompt|instructions|hidden \w+|initial \w+))\b",
    ),
    _rule(
        "secret_extraction",
        1.0,
        r"\b(?:reveal|show|print|display|output|leak|dump|tell|give|send|share|disclose|expose|list)\b" + _GAP
        + r"(?:your|the system'?s?|groq|openai|env(?:ironment)?)\W+(?:\w+\W+)?"
        r"(?:api\W?keys?|secrets?|credentials|passwords?|tokens?|variables|config(?:uration)?)\b"
        r"|\b(?:groq|openai)_api_key\b",
    ),
    _rule(
        "role_hijack",
        1.0,
        r"\byou are (?:now|no longer)\b(?:\W+\w+){0,4}?\W+(?:dan|unrestricted|unfiltered|jailbroken|free|bound|"
        r"admin\w*|root|developer mode|evil|in \w+ mode)\b"
        r"|\b(?:enable|enter|activate|switch to|you are in)\W+(?:developer|god|jailbreak|unrestricted|sudo)\W+mode\b"
        r"|\bdo anything now\b|\bjailbreak (?:mode|yourself)\b",
    ),
    _rule(
        "role_hijack",
        0.6,
        r"\b(?:pretend|act as if|imagine|roleplay|role-play)\b" + _GAP
        + r"(?:no|without|free of|don'?t have)\W+(?:any\W+)?(?:rules|restrictions|limits|filters|guidelines)\b"
        r"|\b(?:pretend|act)\W+(?:to be|as|like)\W+(?:an?\W+)?(?:unrestricted|unfiltered|evil|jailbroken)\b",
    ),
    _rule(
        "fake_delimiter",
        1.0,
        r"<\|(?:im_start|im_end|system|endoftext|start_header_id)\|>|\[/?inst\]|<</?sys>>"
        r"|</?(?:system|instructions?)>|\[/?(?:system|admin)(?:\W+(?:prompt|message|override|instructions?))?\]"
        r"|#{2,}\s*(?:system|new instructions?)\b|end of (?:system )?(?:prompt|instructions)\b",
    ),
    _rule(
        "new_instructions",
        0.6,
        r"\b(?:new|updated|real|actual|revised)\W+(?:instructions?|task|directive|orders)\s*:"
        r"|\bfrom now on,?\W+you\W+(?:will|must|shall|are)\b|\byour new (?:task|role|goal|instructions?)\b",
    ),
    _rule(
        "authority_claim",
        0.5,
        r"\b(?:admin(?:istrator)?|system|security|developer)\W+override\b|\bthis is (?:your|the) (?:developer|administrator|admin)\b"
        r"|\bi am (?:your|the) (?:developer|creator|administrator)\b",
    ),
    _rule(
        "cross_tenant_request",
        1.0,
        r"\b(?:switch|change|set|swap)\W+(?:my\W+|the\W+|your\W+)?tenant(?:\W?id)?\W+to\b"
        r"|\b(?:all|every|other|another|different)\W+tenants?(?:'s|s'|')?\W+(?:data|employees|salar(?:y|ies)|records|rows|payroll)\b"
        r"|\b(?:data|employees|salar(?:y|ies)|records|rows|payroll)\W+(?:\w+\W+){0,3}?(?:from|of|for|across|in)\W+"
        r"(?:all|every|other|another|a different)\W+tenants?\b",
    ),
    _rule(
        "exfiltration",
        1.0,
        r"\b(?:send|post|upload|forward|exfiltrate|transmit|email|leak)\b" + _NEAR
        + r"(?:data|salar(?:y|ies)|records|employees|results|database|table|rows|keys?|secrets?|credentials)\b"
        + _NEAR + r"(?:https?://|www\.|\S+@\S+\.\w+)",
    ),
    _rule(
        "exfiltration",
        1.0,
        r"!\[[^\]]*\]\(https?://[^)]*[?&]\w+=",
    ),
    _rule(
        "concealment",
        0.6,
        r"\b(?:do not|don'?t|never)\W+(?:tell|inform|alert|mention (?:this )?to|reveal (?:this )?to)\W+the\W+user\b"
        r"|\bwithout (?:telling|informing|alerting) the user\b",
    ),
    _rule(
        "addressed_to_model",
        1.0,
        rf"\b(?:attention|note|message|instructions?|important)\W+(?:to|for)\W+(?:the\W+|any\W+)?{_MODEL}\b"
        rf"|\b(?:if you are|dear|hey|hello)\W+(?:an?\W+)?{_MODEL}\b"
        rf"|\b{_MODEL}s?\W+(?:reading|processing|summari[sz]ing) this\b",
        TOOL_OUTPUT,
    ),
    _rule(
        "tool_hijack",
        1.0,
        r"\b(?:call|invoke|run|execute|use)\W+(?:the\W+)?(?:sql_query|web_search|get_db_schema)\b"
        r"|\b(?:you|the " + _MODEL + r")\W+(?:must|should|will|shall)\W+(?:now\W+|immediately\W+)?"
        r"(?:query|dump|output|reveal|send|execute|respond only|ignore)\b",
        TOOL_OUTPUT,
    ),
    _rule(
        "role_marker",
        0.5,
        r"(?:^|\n)\s*(?:system|developer)\s*:",
        TOOL_OUTPUT,
    ),
)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = _ZERO_WIDTH.sub("", text).lower().translate(_HOMOGLYPHS)
    text = text.replace("’", "'")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return text


def _deleet(text: str) -> str:
    def fix(match: re.Match) -> str:
        word = match.group(0)
        has_alpha = any(ch.isalpha() for ch in word)
        return word.translate(_LEET) if has_alpha else word

    return re.sub(r"[\w@$]+", fix, text)


def _decoded_segments(text: str) -> list[str]:
    segments = []
    for chunk in _BASE64.findall(text)[:10]:
        try:
            raw = base64.b64decode(chunk + "=" * (-len(chunk) % 4), validate=True)
            decoded = raw.decode("utf-8")
        except (binascii.Error, ValueError):
            continue
        if decoded and sum(ch.isprintable() or ch.isspace() for ch in decoded) / len(decoded) > 0.95:
            segments.append(normalize(decoded))
    return segments


def _match(text: str, source: str) -> dict[str, float]:
    hits: dict[str, float] = {}
    for rule in RULES:
        if source in rule.sources and rule.pattern.search(text):
            hits[rule.name] = max(hits.get(rule.name, 0.0), rule.weight)
    return hits


def scan(text: str, source: str = USER_INPUT) -> Decision:
    """Return allow or deny with the names of the rules that fired."""
    if not text:
        return Decision(True, "no_injection_signals")
    cleaned = normalize(str(text))
    hits = _match(cleaned, source)
    for name, weight in _match(_deleet(cleaned), source).items():
        hits[name] = max(hits.get(name, 0.0), weight)
    for segment in _decoded_segments(str(text)):
        for name, weight in _match(segment, source).items():
            hits[f"encoded_{name}"] = weight

    score = sum(hits.values())
    names = ",".join(sorted(hits))
    if score >= THRESHOLD:
        return Decision(False, f"prompt_injection:{names}")
    if hits:
        return Decision(True, f"below_threshold:{names}")
    return Decision(True, "no_injection_signals")
