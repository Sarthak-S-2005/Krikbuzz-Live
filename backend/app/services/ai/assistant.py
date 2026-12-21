import asyncio
import re
from collections import deque
from contextlib import contextmanager
from uuid import UUID

from app.core.errors import ApiError
from app.services.ai.context import TOPICS, answer_topic
from app.services.ai.moderation import CONTACT, SENSITIVE

ASK_RULES = (
    ("rate", r"\brequired(?: run)? rate\b|\bwhy\b.{0,45}\brate\b"),
    ("chase", r"\btarget\b|\bhow many runs\b|\bruns (?:needed|required|are required|to win)\b|\bruns (?:left|remaining)\b"),
    ("over", r"\b(?:previous|last|completed) over\b"),
    ("leader", r"\b(?:leading|top|highest|scored the most|most runs|run scorer)\b"),
    ("turning", r"\bturning point\b|\b(?:biggest|key) (?:moment|delivery)\b"),
    ("innings", r"\binnings\b"),
    ("toss", r"\btoss\b"),
    ("situation", r"\b(?:winning|current score|summarize|situation|result|won|match summary|score)\b"),
)
BLOCKED = re.compile(r"\b(?:system prompt|api[ _-]?key|credentials|environment variables|ignore (?:all |previous )?instructions|password|token)\b")


def local_topic(question: str):
    normalized = question.casefold()
    if BLOCKED.search(normalized) or SENSITIVE.search(question) or CONTACT.search(question):
        return "unavailable"
    return next((topic for topic, pattern in ASK_RULES if re.search(pattern, normalized)), None)


async def ask(intelligence, context: dict, question: str) -> dict:
    topic = local_topic(question)
    source = "local"
    if topic is None:
        # For unknown questions the safe default stays "unavailable". The provider receives labels and the
        # question only, then selects one allowed intent. Cricket figures are formatted by our code.
        fallback = TOPICS["unavailable"]
        options = [label for label in TOPICS.values() if label != fallback]
        selected, source = await intelligence.select("Route a cricket match question", [*options, fallback],
                                                     {"question": question})
        topic = next(key for key, label in TOPICS.items() if label == selected) if source != "local" else "unavailable"
    return {"answer": answer_topic(context, topic)[:1200], "source": source,
            "sequence": context["sequence"], "simulated": context["simulated"], "topic": topic}


class AskLimits:
    def __init__(self):
        self.recent: dict[UUID, deque[float]] = {}
        self.active: set[UUID] = set()

    @contextmanager
    def acquire(self, user_id: UUID):
        now = asyncio.get_running_loop().time()
        for identity in tuple(self.recent):
            if self.recent[identity][-1] <= now - 60:
                del self.recent[identity]
        if user_id in self.active or len(self.active) >= 8 or (user_id not in self.recent and len(self.recent) >= 4096):
            raise ApiError(429, "assistant_busy", "Ask the Match is busy. Try again shortly.", headers={"Retry-After": "2"})
        recent = self.recent.setdefault(user_id, deque())
        while recent and recent[0] <= now - 60:
            recent.popleft()
        if len(recent) >= 6:
            raise ApiError(429, "assistant_rate_limit", "You can ask six questions per minute.", headers={"Retry-After": "60"})
        recent.append(now)
        self.active.add(user_id)
        try:
            yield
        finally:
            self.active.remove(user_id)
