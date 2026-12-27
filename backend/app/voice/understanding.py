"""Handle lesson questions using the curriculum available on this server."""

from dataclasses import dataclass
from typing import Any

from app.qa.assistant import CurriculumAssistant, CurriculumSource
from app.voice.interpreter import Interpretation


@dataclass(frozen=True)
class Understanding:
    interpretation: Interpretation
    category: str
    response: str | None = None
    clarification: str | None = None
    source: CurriculumSource | None = None


def understand(
    text: str,
    context: dict[str, Any],
    fallback: Interpretation,
    assistant: CurriculumAssistant | None = None,
) -> Understanding:
    if assistant is not None and fallback.intent == "question":
        ans = assistant.answer_question(text, context)
        return Understanding(
            interpretation=Interpretation(
                intent="question",
                confidence=0.9 if ans.supported else 0.4,
                command=None,
                answer=None,
            ),
            category="learning",
            response=ans.answer,
            clarification=ans.clarification,
            source=ans.source,
        )

    return Understanding(fallback, "learning" if fallback.intent == "question" else "unsupported")
