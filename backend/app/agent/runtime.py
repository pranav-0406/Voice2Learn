"""Local curriculum navigation and action resolution."""

from __future__ import annotations

import re
import uuid
from typing import Any
from urllib.parse import parse_qs

from app.agent.schemas import (
    ActionType,
    AgentAction,
    AgentRunRequest,
    AgentRunResponse,
    AgentStep,
)
from app.curriculum.lesson_choice import LessonChooser, LessonReply
from app.curriculum.resolver import CurriculumResolver, ResolvedCurriculum, topic_of
from app.db.database import Database
from app.curriculum.topics import curriculum_topics
from app.voice.meaning import Topic, interpret, scene_of
from app.voice.navigation import unclear_navigation


ALLOWED_EXACT_ROUTES = {"/dashboard", "/quiz", "/progress", "/login", "/register"}
ALLOWED_ROUTE_PREFIXES = ("/concept/", "/lesson/")
SUBJECT_IDS = {"science", "mathematics", "english", "social_science"}


def is_valid_route(url: str | None) -> bool:
    """Validate that target navigation URL belongs to an allowed application screen."""
    if not url or not isinstance(url, str):
        return False
    clean = url.strip()
    base_path = clean.split("?")[0].strip()
    if base_path in ALLOWED_EXACT_ROUTES:
        return True
    if any(base_path.startswith(p) for p in ALLOWED_ROUTE_PREFIXES):
        parts = base_path.split("/")
        if len(parts) == 3 and parts[2].strip() and bool(re.match(r"^[a-zA-Z0-9_-]+$", parts[2])):
            return True
    return False


def _address(position: dict[str, Any] | None) -> str | None:
    """Where the learner was: a full lesson or a summary."""
    if position and position.get("lesson_id"):
        return f"/lesson/{position['lesson_id']}"
    return f"/concept/{position['concept_id']}" if position and position.get("concept_id") else None


class AgentRuntime:
    """Resolves navigation requests against the local curriculum."""

    def __init__(
        self,
        database: Database,
        resolver: CurriculumResolver,
        topics: tuple[Topic, ...] | None = None,
    ) -> None:
        self.database = database
        self.resolver = resolver
        self.lessons = LessonChooser(database, resolver)
        self.topics = curriculum_topics(database) if topics is None else topics

    def execute_curriculum_resolution(self, args: dict[str, Any]) -> dict[str, Any]:
        """Resolve curriculum entity against real SQLite database."""
        subject = args.get("subject", "")
        unit_number = args.get("unit_number")
        topic_query = args.get("topic_query")

        resolved = self.resolver.resolve(
            query=topic_query,
            subject=subject,
            unit_number=unit_number,
        )
        return {
            "found": resolved.found,
            "subject_id": resolved.subject_id,
            "subject_name": resolved.subject_name,
            "chapter_id": resolved.chapter_id,
            "chapter_title": resolved.chapter_title,
            "chapter_number": resolved.chapter_number,
            "concept_id": resolved.concept_id,
            "target_url": resolved.target_url,
            "error": resolved.error or self._missing_lesson(resolved),
            "available_units": resolved.available_units,
        }

    @staticmethod
    def _missing_lesson(resolved: ResolvedCurriculum) -> str | None:
        """A chapter without any lesson must not be announced as opened."""
        if not resolved.found or resolved.concept_id or resolved.lesson_id:
            return None
        return (
            f"{resolved.subject_name} {resolved.chapter_title} has no lesson yet. "
            "Here are the chapters."
        )

    def _subject_on_screen(self, url: str) -> str | None:
        """The subject of the open lesson, quiz or chapter list."""
        path, _, query = url.partition("?")
        if path.startswith("/lesson/"):
            chapter = self.database.chapter_of_lesson(path.removeprefix("/lesson/"))
            return str(chapter["subject_id"]) if chapter else None
        if path.startswith("/concept/"):
            lesson = self.database.get_concept_lesson(path.removeprefix("/concept/"))
            return str(lesson["subject_id"]) if lesson else None
        subject = parse_qs(query).get("subject", [None])[0]
        if subject is None and path == "/quiz":
            # The quiz opens on Science when no subject is named.
            return "science"
        return subject if subject in SUBJECT_IDS else None

    def _exists(self, url: str | None) -> bool:
        """An allowed address whose lesson is in the curriculum."""
        if not is_valid_route(url):
            return False
        path = str(url).strip().partition("?")[0]
        if path.startswith("/lesson/"):
            return self.database.chapter_of_lesson(path.removeprefix("/lesson/")) is not None
        if path.startswith("/concept/"):
            return self.database.get_concept(path.removeprefix("/concept/")) is not None
        return True

    def _reply(
        self, run_id: str, message: str, target_url: str | None = None, choices: tuple[str, ...] = ()
    ) -> AgentRunResponse:
        """One finished step: go somewhere, or ask."""
        action = AgentAction(
            action_type=ActionType.NAVIGATE if target_url else ActionType.ASK_CLARIFICATION,
            thought="Resolved by local navigation rules",
            target_url=target_url,
            message=message,
            success=target_url is not None,
        )
        return AgentRunResponse(
            run_id=run_id,
            status="completed" if target_url else "needs_clarification",
            steps=[AgentStep(step_number=1, thought=action.thought, action=action)],
            final_message=message,
            target_url=target_url,
            choices=list(choices),
            total_steps=1,
        )

    def _chosen_lesson(self, request: AgentRunRequest, wanted: str | None) -> LessonReply | None:
        """A request about a full or a short lesson, or the answer to "Which full lesson?"."""
        screen, offered = request.context.current_url, request.context.choosing
        if offered and (wanted in (None, "full lesson", "short lesson") or self.lessons.is_place(request.prompt)):
            return self.lessons.choose(request.prompt, offered) or LessonReply(
                "I did not catch which lesson. Say its name, or cancel.", choices=tuple(offered)
            )
        if wanted and wanted.startswith("full lesson"):
            return self.lessons.open_full(wanted, screen)
        if wanted == "short lesson":
            return self.lessons.open_short(wanted, screen)
        # "No, I meant animals" after "Which full lesson?" still asks for a full one.
        if offered and wanted and re.search(r" chapter \d+$", wanted):
            return self.lessons.open_full(f"full lesson {wanted}", screen)
        return None

    def _local_reply(self, run_id: str, request: AgentRunRequest) -> AgentRunResponse | None:
        """Resolve direct requests before trying broader navigation rules."""
        understood = interpret(request.prompt, scene_of({"screen": request.context.current_url}, self.topics))
        # The browser may send the words of the learner, or the request found in them.
        if re.match(r"(?:full|short) lesson\b", request.prompt):
            wanted: str | None = request.prompt
        else:
            wanted = None if understood.command else understood.request
        if chosen := self._chosen_lesson(request, wanted):
            return self._reply(run_id, chosen.message, chosen.url, chosen.choices)
        question = unclear_navigation(request.prompt)
        if question:
            return self._reply(run_id, question)
        if understood.request and not understood.command:
            request.prompt = understood.request  # Such as "science chapter 4".
        elif not understood.command:
            # Naming a place is not asking for it: "Miss told us to finish chapter two".
            return self._reply(run_id, "I'm not sure what you want to do. Could you say that another way?")

        named, number = self.resolver.extract_entities(request.prompt)
        subject = named or self._subject_on_screen(request.context.current_url)
        if number is not None and not named:
            if not subject:
                return self._reply(run_id, "Which subject? Say, for example, Science chapter 2.")
            return self._open_chapter(run_id, self.resolver.resolve(subject=subject, unit_number=number))

        if number is None and re.search(r"\b(?:chapters|units|lessons)\b", request.prompt.lower()):
            if not subject:
                return self._reply(run_id, "Which subject? Say, for example, show Science chapters.")
            details = self.database.get_curriculum_subject(subject)
            ready = [c for c in self.database.get_chapters_by_term(subject, 1) if c["concept_count"] or c["lesson_id"]]
            listed = ". ".join(f"{c['chapter_number']}, {topic_of(c['title'])}" for c in ready)
            return self._reply(
                run_id,
                f"{details['name']} has lessons in these chapters. {listed}. Say, for example, "
                f"chapter {ready[-1]['chapter_number']}.",
                f"/dashboard?subject={subject}",
            )
        return None

    def _open_chapter(self, run_id: str, resolved: ResolvedCurriculum) -> AgentRunResponse:
        missing = self._missing_lesson(resolved)
        if missing:
            return self._reply(run_id, missing, f"/dashboard?subject={resolved.subject_id}")
        if not resolved.found:
            return self._reply(run_id, resolved.error or "I could not find that chapter.")
        return self._reply(run_id, self._opened(resolved), resolved.target_url)

    @staticmethod
    def _opened(resolved: ResolvedCurriculum) -> str:
        opened = f"I have opened {resolved.subject_name} {resolved.chapter_title}."
        if not resolved.lesson_id:
            return opened
        if not resolved.concept_id:
            return f"{opened} It has only the full lesson."
        return f"{opened} This is the short lesson. Say full lesson for the longer one."

    def run(self, request: AgentRunRequest) -> AgentRunResponse:
        """Resolve a local request, then try the remaining navigation rules."""
        run_id = f"run_{uuid.uuid4().hex[:8]}"
        local = self._local_reply(run_id, request)
        if local:
            return local
        return self._fallback_rule_execution(run_id, request)

    def _fallback_rule_execution(self, run_id: str, request: AgentRunRequest) -> AgentRunResponse:
        """Resolve remaining quiz, navigation and lesson requests locally."""
        prompt_lower = request.prompt.lower()

        # Quiz request
        if "quiz" in prompt_lower:
            target_subj = (
                "social_science" if "social" in prompt_lower
                else "mathematics" if ("math" in prompt_lower or "mathematics" in prompt_lower)
                else "english" if "english" in prompt_lower
                else "science" if "science" in prompt_lower
                else None
            )
            quiz_url = f"/quiz?subject={target_subj}" if target_subj else "/quiz"
            subj_display = target_subj.replace("_", " ").title() if target_subj else "adaptive"
            msg = f"Here is your {subj_display} quiz. Let's practice!"
            action = AgentAction(
                action_type=ActionType.NAVIGATE,
                thought=f"Student requested {subj_display} quiz",
                target_url=quiz_url,
            )
            return AgentRunResponse(
                run_id=run_id,
                status="completed",
                steps=[
                    AgentStep(step_number=1, thought=action.thought, action=action),
                    AgentStep(
                        step_number=2,
                        thought="Task complete",
                        action=AgentAction(
                            action_type=ActionType.COMPLETE_TASK,
                            thought=f"Navigated to {subj_display} quiz",
                            message=msg,
                            success=True,
                        ),
                    ),
                ],
                final_message=msg,
                target_url=quiz_url,
                total_steps=2,
            )

        # Dashboard / Home request
        if any(w in prompt_lower for w in ("dashboard", "home", "main menu")):
            action = AgentAction(
                action_type=ActionType.NAVIGATE,
                thought="Student requested dashboard",
                target_url="/dashboard",
            )
            return AgentRunResponse(
                run_id=run_id,
                status="completed",
                steps=[
                    AgentStep(step_number=1, thought=action.thought, action=action),
                    AgentStep(
                        step_number=2,
                        thought="Task complete",
                        action=AgentAction(
                            action_type=ActionType.COMPLETE_TASK,
                            thought="Navigated to dashboard",
                            message="Here is your main dashboard.",
                            success=True,
                        ),
                    ),
                ],
                final_message="Here is your main dashboard.",
                target_url="/dashboard",
                total_steps=2,
            )

        # Progress request
        if "progress" in prompt_lower or "score" in prompt_lower or "stats" in prompt_lower:
            action = AgentAction(
                action_type=ActionType.NAVIGATE,
                thought="Student requested progress view",
                target_url="/progress",
            )
            return AgentRunResponse(
                run_id=run_id,
                status="completed",
                steps=[
                    AgentStep(step_number=1, thought=action.thought, action=action),
                    AgentStep(
                        step_number=2,
                        thought="Task complete",
                        action=AgentAction(
                            action_type=ActionType.COMPLETE_TASK,
                            thought="Navigated to progress",
                            message="Here is your learning progress and scores.",
                            success=True,
                        ),
                    ),
                ],
                final_message="Here is your learning progress and scores.",
                target_url="/progress",
                total_steps=2,
            )

        # General continue / resume learning request (no specific unit given)
        if (
            not re.search(r"\b(?:unit|chapter)\b", prompt_lower)
            and any(w in prompt_lower for w in ("continue", "where i left off", "resume", "keep learning"))
        ):
            pos = self.database.get_active_position(request.context.learner_id)
            concept_url = _address(pos) or "/concept/sci-ch01-c01"
            if is_valid_route(concept_url):
                msg = (
                    "Welcome back! Let's continue right where you left off."
                    if pos
                    else "Let's continue learning! Opening your first lesson."
                )
                step1 = AgentStep(
                    step_number=1,
                    thought="Resuming learner position",
                    action=AgentAction(
                        action_type=ActionType.NAVIGATE,
                        thought="Navigating to active concept",
                        target_url=concept_url,
                    ),
                )
                step2 = AgentStep(
                    step_number=2,
                    thought="Speaking confirmation to student",
                    action=AgentAction(
                        action_type=ActionType.COMPLETE_TASK,
                        thought="Finished navigation",
                        message=msg,
                        success=True,
                    ),
                )
                return AgentRunResponse(
                    run_id=run_id,
                    status="completed",
                    steps=[step1, step2],
                    final_message=msg,
                    target_url=concept_url,
                    total_steps=2,
                )

        # Curriculum resolution
        resolved = self.resolver.resolve(query=request.prompt)
        if self._missing_lesson(resolved):
            return self._open_chapter(run_id, resolved)
        if resolved.found:
            concept_url = resolved.target_url or f"/concept/{resolved.concept_id}"

            # Check if student requested to start where left off
            if "where i left off" in prompt_lower or "continue" in prompt_lower:
                pos = self.database.get_active_position(
                    request.context.learner_id,
                    subject_id=resolved.subject_id,
                )
                concept_url = _address(pos) or concept_url

            if is_valid_route(concept_url):
                step1 = AgentStep(
                    step_number=1,
                    thought=f"Resolved to {resolved.subject_name} Chapter {resolved.chapter_number}: {resolved.chapter_title}",
                    action=AgentAction(
                        action_type=ActionType.NAVIGATE,
                        thought="Navigating to concept lesson",
                        target_url=concept_url,
                    ),
                )
                step2 = AgentStep(
                    step_number=2,
                    thought="Speaking confirmation to student",
                    action=AgentAction(
                        action_type=ActionType.COMPLETE_TASK,
                        thought="Finished navigation",
                        message=self._opened(resolved),
                        success=True,
                    ),
                )
                return AgentRunResponse(
                    run_id=run_id,
                    status="completed",
                    steps=[step1, step2],
                    final_message=step2.action.message or "Lesson opened.",
                    target_url=concept_url,
                    total_steps=2,
                )

        # Not found / honest error
        error_msg = resolved.error or "I could not find that lesson in our Class 6 curriculum."
        return AgentRunResponse(
            run_id=run_id,
            status="needs_clarification",
            steps=[
                AgentStep(
                    step_number=1,
                    thought="Curriculum query was not found or invalid",
                    action=AgentAction(
                        action_type=ActionType.ASK_CLARIFICATION,
                        thought="Explaining available units to student",
                        message=error_msg,
                        success=False,
                    ),
                )
            ],
            final_message=error_msg,
            target_url=None,
            total_steps=1,
        )
