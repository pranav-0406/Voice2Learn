"""Request and response models for the currently implemented API."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.quiz.grading import MAX_ANSWER_LENGTH


Nickname = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class SubjectResponse(BaseModel):
    id: str
    name: str
    language: Literal["English"]


class SubjectsResponse(BaseModel):
    subjects: list[SubjectResponse]


class LessonResponse(BaseModel):
    id: str
    subject: str
    topic: str
    title: str
    content: dict[str, object]
    subject_id: str | None = None
    chapter_id: str | None = None
    chapter_number: int | None = None
    term: int | None = None


class QuizQuestionResponse(BaseModel):
    id: str
    lesson_id: str
    topic: str
    difficulty: Literal["easy", "medium", "hard"]
    prompt: str
    choices: list[str]
    hint: str | None = None


class QuizNextResponse(BaseModel):
    question: QuizQuestionResponse | None
    message: str
    # False when questions about one lesson were asked for, and this one is about something else.
    on_topic: bool = True


class QuizAnswerRequest(BaseModel):
    learner_id: UUID
    question_id: str = Field(min_length=1, max_length=100)
    answer: str = Field(min_length=1, max_length=MAX_ANSWER_LENGTH)
    # Chosen by the browser, so it can look the result up if the reply is lost.
    attempt_id: UUID | None = None


class QuizAnswerResponse(BaseModel):
    correct: bool
    points_awarded: int
    ability: float
    target_difficulty: Literal["easy", "medium", "hard"]
    duplicate_submission: bool
    message: str
    explanation: str | None = None
    correct_answer: str | None = None
    # Set only for a duplicate: the earlier answer that counted. `correct` is about that answer.
    recorded_answer: str | None = None


class QuizAttemptResponse(BaseModel):
    result: QuizAnswerResponse | None


class TopicProgressResponse(BaseModel):
    topic: str
    attempts: int
    correct_answers: int
    mastery_percent: float


class LessonProgressResponse(BaseModel):
    lesson_id: str
    attempts: int
    correct_answers: int
    mastery_percent: float


class ProgressResponse(BaseModel):
    learner_id: str
    ability: float
    points: int
    correct_streak: int
    incorrect_streak: int
    target_difficulty: Literal["easy", "medium", "hard"]
    topics: list[TopicProgressResponse]
    lessons: list[LessonProgressResponse]


class TranscriptionMetadata(BaseModel):
    language: str | None
    duration_seconds: float | None
    model: str
    device: str


class TranscriptionResponse(BaseModel):
    text: str
    # Whether these words are a finished request. The browser waits longer when they are not.
    turn: Literal["complete", "unknown", "incomplete"]
    metadata: TranscriptionMetadata


class SpeechReadyResponse(BaseModel):
    provider: str
    state: Literal["loaded", "available", "unavailable", "unknown"]


class VoiceContext(BaseModel):
    active_quiz: bool = False
    # A question is on screen and has no submitted answer. When the page does not say, a quiz
    # counts as open, so that a lesson cannot give the answer away.
    question_open: bool | None = None
    choices: list[str] = Field(default_factory=list, max_length=8)
    # What the app has just asked, and whether it is reading aloud or a page did not load.
    asked: Literal["submit", "sign_out"] | None = None
    reading: Literal["idle", "speaking", "listening", "paused"] = "idle"
    failed: bool = False
    screen: str = "unknown"
    lesson_topic: str | None = None
    question: str | None = None
    recent_turns: list[str] = Field(default_factory=list, max_length=4)


class VoiceInterpretRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    context: VoiceContext = Field(default_factory=VoiceContext)


class CurriculumSourceMetadata(BaseModel):
    subject_id: str
    subject_name: str
    chapter_id: str
    chapter_title: str
    concept_id: str | None = None
    concept_title: str | None = None


class VoiceInterpretResponse(BaseModel):
    intent: Literal["command", "quiz_answer", "question", "unknown"]
    confidence: float
    command: str | None = None
    answer: str | None = None
    # What was asked for: the words the command came from, or a plain wording of a longer request.
    request: str | None = None
    # The quiz option that a longer sentence settles on. The page decides whether to choose it.
    option: Literal["A", "B", "C", "D"] | None = None
    category: Literal["application", "learning", "follow_up", "clarification", "unsupported"] | None = None
    response: str | None = None
    clarification: str | None = None
    source: CurriculumSourceMetadata | None = None


# ─────────────────────────────────────────────────────────────────────────────
# M09 Curriculum RAG Question Answering schemas
# ─────────────────────────────────────────────────────────────────────────────

class CurriculumAskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    subject_id: str | None = None
    chapter_id: str | None = None
    concept_id: str | None = None
    context: dict[str, object] | None = None


class CurriculumAskResponse(BaseModel):
    question: str
    answer: str
    supported: bool
    source: CurriculumSourceMetadata | None = None
    clarification: str | None = None


class CurriculumResolveRequest(BaseModel):
    query: str | None = None
    subject: str | None = None
    unit_number: int | None = None
    term: int = 1


class CurriculumResolveResponse(BaseModel):
    found: bool
    subject_id: str | None = None
    subject_name: str | None = None
    chapter_id: str | None = None
    chapter_title: str | None = None
    chapter_number: int | None = None
    description: str | None = None
    concept_count: int = 0
    first_concept_id: str | None = None
    first_concept_title: str | None = None
    concept_id: str | None = None
    lesson_id: str | None = None
    target_url: str | None = None
    error: str | None = None
    available_units: int = 0


class LearnerPositionSaveRequest(BaseModel):
    """The open summary (all three ids), or only `lesson_id` for a full lesson."""

    learner_id: str
    subject_id: str | None = None
    chapter_id: str | None = None
    concept_id: str | None = None
    lesson_id: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def names_one_place(self) -> "LearnerPositionSaveRequest":
        summary = (self.subject_id, self.chapter_id, self.concept_id)
        if any(summary) == bool(self.lesson_id) or (not self.lesson_id and not all(summary)):
            raise ValueError("Send subject_id, chapter_id and concept_id, or only lesson_id")
        return self


class LearnerPositionResponse(BaseModel):
    learner_id: str
    subject_id: str
    chapter_id: str
    concept_id: str | None = None
    lesson_id: str | None = None
    lesson_title: str | None = None
    updated_at: str
    chapter_title: str | None = None
    chapter_number: int | None = None
    concept_title: str | None = None
    concept_summary: str | None = None
    subject_name: str | None = None


# ─────────────────────────────────────────────────────────────────────────────
# Curriculum schemas (M01)
# ─────────────────────────────────────────────────────────────────────────────

class CurriculumSubjectResponse(BaseModel):
    id: str
    name: str
    code: str
    icon: str
    accent_color: str
    display_order: int
    chapter_count: int
    terms_available: list[int]


class CurriculumSubjectsResponse(BaseModel):
    subjects: list[CurriculumSubjectResponse]


class CurriculumChapterResponse(BaseModel):
    id: str
    subject_id: str
    term: int
    chapter_number: int
    title: str
    description: str | None = None
    textbook_pages: str | None = None
    lesson_id: str | None = None
    concept_count: int


class CurriculumTermChaptersResponse(BaseModel):
    subject_id: str
    term: int
    chapters: list[CurriculumChapterResponse]


class CurriculumConceptResponse(BaseModel):
    id: str
    chapter_id: str
    title: str
    summary: str
    key_points: list[str]
    display_order: int


class CurriculumChapterDetailResponse(BaseModel):
    id: str
    subject_id: str
    term: int
    chapter_number: int
    title: str
    description: str | None = None
    textbook_pages: str | None = None
    lesson_id: str | None = None
    concepts: list[CurriculumConceptResponse]


# ─────────────────────────────────────────────────────────────────────────────
# M04 Concept-Lesson schemas
# ─────────────────────────────────────────────────────────────────────────────

class ConceptNavRef(BaseModel):
    id: str
    title: str
    display_order: int


class ConceptLessonResponse(BaseModel):
    id: str
    chapter_id: str
    title: str
    summary: str
    key_points: list[str]
    display_order: int
    index: int
    total: int
    chapter_title: str
    chapter_description: str | None = None
    textbook_pages: str | None = None
    term: int
    chapter_number: int
    subject_id: str
    subject_name: str
    subject_icon: str
    subject_accent: str
    prev_concept: ConceptNavRef | None = None
    next_concept: ConceptNavRef | None = None
    all_concepts: list[ConceptNavRef]


# ─────────────────────────────────────────────────────────────────────────────
# Student Authentication schemas (M03)
# ─────────────────────────────────────────────────────────────────────────────

class StudentRegisterRequest(BaseModel):
    nickname: Nickname = Field(description="A non-identifying display name")
    pin: str = Field(min_length=4, max_length=12, pattern="^[0-9]+$", description="Numeric PIN")
    grade_band: Literal["6-7", "8-9"] = "6-7"
    board: str = "TN_STATE_BOARD"
    class_level: int = 6


class StudentLoginRequest(BaseModel):
    nickname: Nickname
    pin: str = Field(min_length=4, max_length=12)


class StudentProfile(BaseModel):
    id: str
    nickname: str
    board: str
    class_level: int
    grade_band: str
    created_at: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    student: StudentProfile


