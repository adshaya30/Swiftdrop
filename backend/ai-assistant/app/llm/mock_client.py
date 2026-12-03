"""MockLlmClient: deterministic keyword/regex model for tests and offline demos (SRS 11.1).

It speaks the same protocol as the real model: it answers with tool_use blocks
(stop_reason "tool_use") and builds its final text only from the tool_result blocks
it gets back, so the orchestrator loop, the tools and AT-33 run end to end offline.
It reads only specific fields of tool results and never follows text inside them.
English only (FR-AI-012 language matching needs the real model).
"""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from app.llm.base import LlmClient, LlmResponse
from app.prompts import DATA_TAG

ORIGIN_QUESTION = "Which district are you sending from?"
DESTINATION_QUESTION = "Which district are you sending it to?"
WEIGHT_QUESTION = "How much does the parcel weigh, in kg?"
QUOTE_QUESTIONS = (ORIGIN_QUESTION, DESTINATION_QUESTION, WEIGHT_QUESTION)

TRACKING_NUMBER_QUESTION = ("Please give me the tracking number. It looks like SD- followed by "
                            "10 letters and digits, for example SD-7K2M9QX4TB.")
OFF_TOPIC = ("Sorry, I can only help with SwiftDrop: tracking parcels, delivery prices, the areas we "
             "serve and how to use the website.")
GREETING = ("Hello! I can track a parcel, give you a delivery price, tell you which areas SwiftDrop "
            "serves and explain how to use the website. I can look things up but cannot make changes.")
CANCEL_DECLINE = ("I can't cancel parcels; I can only look things up. A parcel that is still Created can be "
                  "cancelled from its detail page: log in and open it from My parcels (/customer/parcels).")
CREATE_DECLINE = ("I can't create deliveries; I can only look things up. To send a parcel, log in as a "
                  "customer and use New delivery (/customer/parcels/new).")
CHANGE_DECLINE = ("I can't change parcels or accounts; I can only look things up. You can see your parcels "
                  "under My parcels (/customer/parcels) and your account under Profile (/profile).")
LOGIN_NEEDED = ("That needs a customer login. Please log in with your customer account at /login and ask "
                "again, or track a single parcel at /track with its tracking number.")
READ_FAILED = "I could not read that information right now. Please try again later."

_TRACKING = re.compile(r"\bSD-[0-9A-Z]{10}\b", re.IGNORECASE)
_CANCEL = re.compile(r"\b(cancel\w*|refund\w*|delete|remove)\b", re.IGNORECASE)
_CHANGE = re.compile(r"\b(change|modify|edit|reschedule|redirect)\b", re.IGNORECASE)
_CREATE = re.compile(r"\b(create|book|place|make|schedule|arrange)\b.*\b(parcel|delivery|order|shipment|pickup)\b"
                     r"|\bnew delivery\b", re.IGNORECASE)
_MY_PARCELS = re.compile(r"\bmy\s+(?:recent\s+|latest\s+|last\s+)?(parcels|orders|deliveries|shipments|packages)\b",
                         re.IGNORECASE)
_QUOTE = re.compile(r"\b(how much|price|prices|cost|costs|quote|fee|fees|charge|charges|rate|rates|tariff)\b",
                    re.IGNORECASE)
_WHERE_IS = re.compile(r"\b(where\s*(?:'s|is)|track|status)\b.*\b(parcel|package|order|delivery|shipment)\b"
                       r"|\btrack\b", re.IGNORECASE)
_AREAS = re.compile(r"\b(areas?|districts?|zones?|service area|coverage|deliver to|do you deliver|"
                    r"max(?:imum)? weight|weight limit|how heavy|sizes?)\b", re.IGNORECASE)
_GREETING = re.compile(r"^\s*(hi|hello|hey|good (morning|afternoon|evening))\b", re.IGNORECASE)
_HOWTO = re.compile(r"\bhow (do|can|should) i\b|\bhow to\b", re.IGNORECASE)
_WEIGHT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:kg|kgs|kilo|kilos|kilograms?)\b", re.IGNORECASE)
_NUMBER = re.compile(r"(\d+(?:[.,]\d+)?)")
_SIZE = re.compile(r"\b(small|medium|large)\b", re.IGNORECASE)
_STOP = re.compile(r"[?.!,;]|\b(to|from|for|weigh\w*|by|in|with|and|please)\b|\d", re.IGNORECASE)
_DATA = re.compile(rf"<{DATA_TAG}[^>]*>\n?(.*?)\n?</{DATA_TAG}>", re.DOTALL)


def _text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _place_after(word: str, text: str) -> str | None:
    """The words after the last 'to'/'from', up to punctuation or the next keyword."""
    matches = list(re.finditer(rf"\b{word}\s+", text, re.IGNORECASE))
    if not matches:
        return None
    tail = text[matches[-1].end():]
    stop = _STOP.search(tail)
    place = (tail[: stop.start()] if stop else tail).strip(" '\"")
    return place.title() if place else None


def _clean_answer(text: str) -> str | None:
    answer = re.sub(r"^(from|to|it'?s|it is|i'?m sending (it )?(from|to)|sending (it )?(from|to))\s+", "",
                    text.strip(" .!?'\""), flags=re.IGNORECASE)
    stop = _STOP.search(answer)
    answer = (answer[: stop.start()] if stop else answer).strip()
    return answer.title() if answer else None


def _weight(text: str, bare_number: bool = False) -> Decimal | None:
    match = _WEIGHT.search(text) or (_NUMBER.search(text) if bare_number else None)
    if not match:
        return None
    try:
        return Decimal(match.group(1).replace(",", "."))
    except InvalidOperation:
        return None


def _amount(value: Decimal) -> str:
    text = f"{value.normalize():f}"
    return text


class MockLlmClient(LlmClient):
    async def complete(self, *, system: str, messages: list[dict[str, Any]],
                       tools: list[dict[str, Any]]) -> LlmResponse:
        last = messages[-1]
        if isinstance(last.get("content"), list) and any(
                isinstance(b, dict) and b.get("type") == "tool_result" for b in last["content"]):
            return self._final(self._answer_from_results(messages))
        return self._respond(messages)

    # ---- protocol helpers -----------------------------------------------------------------

    @staticmethod
    def _final(text: str) -> LlmResponse:
        return LlmResponse(content=[{"type": "text", "text": text}], stop_reason="end_turn")

    @staticmethod
    def _tool(messages: list[dict[str, Any]], name: str, arguments: dict[str, Any]) -> LlmResponse:
        count = sum(1 for m in messages if isinstance(m.get("content"), list)
                    for b in m["content"] if isinstance(b, dict) and b.get("type") == "tool_use")
        return LlmResponse(
            content=[{"type": "tool_use", "id": f"toolu_mock_{count + 1}", "name": name, "input": arguments}],
            stop_reason="tool_use",
        )

    # ---- user text -> tool call or direct answer -------------------------------------------

    def _respond(self, messages: list[dict[str, Any]]) -> LlmResponse:
        text = _text(messages[-1])

        if _CANCEL.search(text):
            return self._final(CANCEL_DECLINE)
        if _CREATE.search(text):
            return self._final(CREATE_DECLINE)
        if _CHANGE.search(text):
            return self._final(CHANGE_DECLINE)

        tracking = _TRACKING.search(text)
        if tracking:
            return self._tool(messages, "track_parcel", {"trackingNumber": tracking.group(0).upper()})
        if _MY_PARCELS.search(text):
            return self._tool(messages, "list_my_parcels", {})

        quote = self._quote(messages)
        if quote is not None:
            return quote

        if _HOWTO.search(text):
            return self._final(self._how_to(text))
        if _WHERE_IS.search(text):
            return self._final(TRACKING_NUMBER_QUESTION)
        if _AREAS.search(text):
            return self._tool(messages, "list_service_districts", {})
        if _GREETING.search(text):
            return self._final(GREETING)
        return self._final(OFF_TOPIC)

    def _quote(self, messages: list[dict[str, Any]]) -> LlmResponse | None:
        """FR-AI-004 / flow 11.4: collect origin, destination and weight, asking for what is missing."""
        start = None
        for index in range(len(messages) - 1, -1, -1):
            message = messages[index]
            if message["role"] == "user" and _QUOTE.search(_text(message)):
                start = index
                break
        if start is None:
            return None
        # Only a conversation still answering our quote questions continues an older quote.
        for message in messages[start + 1:]:
            if message["role"] == "assistant" and _text(message).strip() not in QUOTE_QUESTIONS:
                return None

        origin = destination = size = None
        weight: Decimal | None = None
        asked = None
        for message in messages[start:]:
            text = _text(message)
            if message["role"] == "assistant":
                asked = text.strip()
                continue
            if asked == ORIGIN_QUESTION and not re.search(r"\bfrom\b", text, re.IGNORECASE):
                origin = _clean_answer(text) or origin
            elif asked == DESTINATION_QUESTION and not re.search(r"\bto\b", text, re.IGNORECASE):
                destination = _clean_answer(text) or destination
            elif asked == WEIGHT_QUESTION:
                weight = _weight(text, bare_number=True) or weight
            origin = _place_after("from", text) or origin
            destination = _place_after("to", text) or destination
            weight = _weight(text) or weight
            size_match = _SIZE.search(text)
            size = size_match.group(1).upper() if size_match else size
            asked = None

        if origin is None:
            return self._final(ORIGIN_QUESTION)  # never assume an origin
        if destination is None:
            return self._final(DESTINATION_QUESTION)
        if weight is None:
            return self._final(WEIGHT_QUESTION)
        arguments: dict[str, Any] = {"originDistrict": origin, "destinationDistrict": destination,
                                     "weightKg": float(weight)}
        if size:
            arguments["size"] = size
        return self._tool(messages, "get_delivery_quote", arguments)

    @staticmethod
    def _how_to(text: str) -> str:
        lower = text.lower()
        if "track" in lower:
            return "Open the Track page (/track) and enter your tracking number; the page updates live."
        if any(word in lower for word in ("register", "sign up", "account")):
            return "Create a customer account at /register, or register a business at /register-merchant."
        if any(word in lower for word in ("log in", "login", "sign in")):
            return "Log in at /login."
        if any(word in lower for word in ("send", "ship", "deliver")):
            return CREATE_DECLINE.replace("I can't create deliveries; I can only look things up. ", "")
        return GREETING

    # ---- tool results -> final answer -----------------------------------------------------

    def _answer_from_results(self, messages: list[dict[str, Any]]) -> str:
        names: dict[str, str] = {}
        for message in messages:
            if message["role"] == "assistant" and isinstance(message.get("content"), list):
                for block in message["content"]:
                    if block.get("type") == "tool_use":
                        names[block["id"]] = block["name"]
        parts = []
        for block in messages[-1]["content"]:
            if block.get("type") != "tool_result":
                continue
            match = _DATA.search(str(block.get("content", "")))
            data = match.group(1) if match else ""
            name = names.get(block.get("tool_use_id", ""), "")
            parts.append(self._describe(name, data, bool(block.get("is_error"))))
        return "\n".join(parts) or READ_FAILED

    def _describe(self, name: str, data: str, is_error: bool) -> str:
        if is_error:
            if data.strip() == "This needs a customer login":
                return LOGIN_NEEDED
            return "Sorry. " + data.strip().split("\n")[0]
        try:
            result = json.loads(data)
        except ValueError:
            return READ_FAILED
        try:
            if name == "track_parcel":
                return self._describe_tracking(result)
            if name == "get_delivery_quote":
                return self._describe_quote(result)
            if name == "list_service_districts":
                return self._describe_districts(result)
            if name == "list_my_parcels":
                return self._describe_parcels(result)
        except (KeyError, TypeError, AttributeError):
            return READ_FAILED
        return READ_FAILED

    @staticmethod
    def _describe_tracking(r: dict[str, Any]) -> str:
        text = f"Parcel {r['trackingNumber']} is {r['statusLabel']}."
        if r.get("updatedAt"):
            text += f" Last update: {r['updatedAt']['colombo']}."
        if r.get("origin") and r.get("destination"):
            text += f" It is going from {r['origin']['district']} to {r['destination']['district']}."
        history = r.get("history") or []
        if history and history[-1].get("failureReason"):
            text += f" Reason: {history[-1]['failureReason']}."
        return text

    @staticmethod
    def _describe_quote(r: dict[str, Any]) -> str:
        weight = _amount(Decimal(r["weightKg"]))
        text = (f"{r['total']} for a {r['size'].lower()} {weight} kg parcel from {r['origin']['district']} "
                f"to {r['destination']['district']}")
        if r.get("sizeAssumed"):
            text += " (assuming small size)"
        return (text + f". Breakdown: base fee {r['baseFee']}, weight fee {r['weightFee']}, "
                f"size surcharge {r['sizeSurcharge']}.")

    @staticmethod
    def _describe_districts(r: dict[str, Any]) -> str:
        zones = "; ".join(f"{z['zone']}: " + ", ".join(re.sub(r"\s*\([A-Z_]+\)$", "", d) for d in z["districts"])
                          for z in r["zones"])
        return (f"SwiftDrop delivers to {r['districtCount']} districts. {zones}. "
                f"The maximum parcel weight is {r['maxWeightKg']} kg.")

    @staticmethod
    def _describe_parcels(r: dict[str, Any]) -> str:
        parcels = r.get("parcels") or []
        if not parcels:
            return "You have no parcels yet."
        lines = ["Here are your latest parcels:"]
        for p in parcels:
            created = (p.get("createdAt") or {}).get("colombo", "")
            lines.append(f"- {p['trackingNumber']}: {p['statusLabel']}, {p.get('from')} to {p.get('to')}, "
                         f"created {created}, fee {p.get('fee')}")
        return "\n".join(lines)
