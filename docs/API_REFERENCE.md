# Voice2Learn — Verified API Reference Manual

**Base URL:** `http://localhost:8000/api`  
**Protocol:** HTTP/1.1 REST  
**Data Format:** JSON (UTF-8) / Multipart Form Data (Audio)  
**Authentication Scheme:** Bearer Token (`Authorization: Bearer <JWT>`), see section 2.3  
**Verified Against:** OpenAPI Specification (`http://localhost:8000/openapi.json`) and route handlers in `backend/app/api/routes/`

---

## 1. Architectural Foundation & HTTP Concepts

### 1.1 HTTP Verbs
* **`GET`:** Safe, idempotent retrieval requests that do not modify database state. Used for reading health status, curriculum trees, lessons, questions, and learner progress.
* **`POST`:** Non-idempotent state-mutating requests with a JSON or multipart payload in the request body. Used for learner registration, answer evaluation, audio transcription, and voice interpretation.

### 1.2 Pydantic Validation & Route Handlers
FastAPI routes use Pydantic v2 schemas (`backend/app/api/schemas.py`). If a client submits malformed JSON, missing fields, or incorrect types (e.g. an unrecognised grade band), FastAPI intercepts the request before route handler execution and automatically returns **HTTP 422 Unprocessable Entity** with descriptive field-level error messages.

### 1.3 Client Communication
The React frontend uses a centralised request utility in `frontend/src/api.ts:request<T>()`. It automatically retrieves the active JWT token from browser `localStorage` (`voice2learn_auth_token`), injects the `Authorization: Bearer <token>` header, serialises JSON bodies, and parses JSON responses.

---

## 2. Complete Verified Endpoint Inventory

### 2.1 System & Health

#### `GET /api/health`
* **Purpose:** What the server can do right now. The check loads, downloads and contacts nothing.
* **Request:** None.
* **Response (200 OK):**
```json
{
  "status": "ok",
  "message": "...",
  "offline": true,
  "speech": {"provider": "local", "state": "loaded"},
  "language_model": {"provider": "none", "state": "not_configured"},
  "lessons": "ready"
}
```
* `offline` is true when no part of the app may send words or recordings to another company. `status` is `degraded` when speech is unavailable or there are no lessons.
* **Database Operations:** One read, to see whether there are lessons.
* **Calling Frontend:** Used during service verification and diagnostics.

---

### 2.2 Student Authentication (M03)

#### `POST /api/auth/register`
* **Purpose:** Register a new student profile with nickname and numeric 4-digit PIN.
* **Calling Frontend:** `frontend/src/components/auth/AuthModal.tsx` (`registerStudent`)
* **Request Body:**
```json
{
  "nickname": "Asha",
  "pin": "1234",
  "board": "TN_STATE_BOARD",
  "class_level": 6,
  "grade_band": "6-7"
}
```
* **Validation Rules:** `nickname` (1 to 40 characters after trimming), `pin` (4 to 12 digits; the sign-in form accepts up to 6), `grade_band` must be `"6-7"` or `"8-9"`.
* **Database Operations:** `INSERT INTO students`, `INSERT OR IGNORE INTO learners`.
* **Error Responses:** `409 Conflict` (nickname taken), `422 Unprocessable Entity` (invalid PIN format).
* **Response (201 Created):**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "student": {
    "id": "c1f7a28b-9e4a-4d2b-a01b-8e390c5031b2",
    "nickname": "Asha",
    "board": "TN_STATE_BOARD",
    "class_level": 6,
    "grade_band": "6-7",
    "created_at": "2026-10-20T17:35:00.000Z"
  }
}
```

#### `POST /api/auth/login`
* **Purpose:** Authenticate student using nickname and 4-digit PIN.
* **Calling Frontend:** `frontend/src/components/auth/AuthModal.tsx` (`loginStudent`)
* **Request Body:**
```json
{
  "nickname": "Asha",
  "pin": "1234"
}
```
* **Database Operations:** `SELECT FROM students WHERE LOWER(nickname) = ?`, constant-time PIN verification.
* **Error Responses:** `401 Unauthorized` (incorrect nickname or PIN), `429 Too Many Requests` with `Retry-After` (after 5 wrong PINs for a nickname; the wait doubles from 30 seconds to 15 minutes).
* **Response (200 OK):** Identical to register `AuthResponse`.

#### `GET /api/auth/me`
* **Purpose:** Retrieve the currently authenticated student profile using JWT Bearer token.
* **Calling Frontend:** `frontend/src/api.ts` (`fetchCurrentStudent`)
* **Headers:** `Authorization: Bearer <token>`
* **Error Responses:** `401 Unauthorized` (missing/expired token).
* **Response (200 OK):** `StudentProfile` object.

---

### 2.3 Who Can Call What

Every endpoint needs `Authorization: Bearer <token>` except `GET /api/health`, `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/curriculum/resolve`, `GET /api/subjects`, `GET /api/lessons/{lesson_id}` and the read-only `GET /api/curriculum/...` endpoints. `backend/tests/test_authorization.py` fails if a new route is open and not on that list.

* **`401`**: no token, an expired or altered token, or a token issued before the PIN was changed.
* **`403`**: the `learner_id` in the request is not the signed-in learner. The answer is the same whether or not that learner exists.
* `POST /api/agent/run` ignores `context.learner_id` and uses the signed-in learner.
* Tokens last 30 days. They are signed with `VOICE2LEARN_SECRET_KEY`, or with a random key created next to the database (`.voice2learn-secret-key`, ignored by git).
* `POST /api/learners`, which created profiles without a PIN, was removed on 23 December 2026. An adult can add a PIN to an old profile, or replace a forgotten one, with `python -m app.tools.set_learner_pin <nickname>`.

---

### 2.4 Curriculum Navigation (M01 / M02 / M04)

#### `GET /api/curriculum/subjects`
* **Purpose:** List all active Class 6 curriculum subjects with chapter counts and metadata.
* **Calling Frontend:** `frontend/src/components/curriculum/SubjectExplorer.tsx`
* **Response (200 OK):**
```json
{
  "subjects": [
    {
      "id": "science",
      "name": "Science",
      "code": "SCI-06",
      "icon": "Atom",
      "accent_color": "#22c55e",
      "display_order": 1,
      "chapter_count": 7,
      "terms_available": [1]
    },
    {
      "id": "mathematics",
      "name": "Mathematics",
      "code": "MATH-06",
      "icon": "Calculator",
      "accent_color": "#3b82f6",
      "display_order": 2,
      "chapter_count": 6,
      "terms_available": [1]
    }
  ]
}
```

#### `GET /api/curriculum/subjects/{subject_id}/terms/{term}`
* **Purpose:** List all chapters/units for a subject in a specific academic term.
* **Calling Frontend:** `frontend/src/components/curriculum/SubjectExplorer.tsx`
* **Response (200 OK):** Array of chapters with `chapter_number`, `title`, `description`, `textbook_pages`, and `concept_count`.

#### `GET /api/curriculum/chapters/{chapter_id}`
* **Purpose:** Retrieve full chapter details and nested concepts.
* **Calling Frontend:** `frontend/src/pages/ConceptViewer.tsx`
* **Response (200 OK):** Chapter object including array of concept summaries.

#### `GET /api/curriculum/concepts/{concept_id}/lesson`
* **Purpose:** Retrieve concept learning data with chapter metadata, key points, and previous/next sibling concept links.
* **Calling Frontend:** `frontend/src/pages/ConceptViewer.tsx` (`fetchConceptLesson`)
* **Response (200 OK):**
```json
{
  "id": "sci-ch02-c01",
  "chapter_id": "sci-ch02",
  "title": "Rest and Motion",
  "summary": "An object is in motion if its position changes relative to an observer over time.",
  "key_points": [
    "Motion is relative to the observer.",
    "Rest means no change of position over time."
  ],
  "display_order": 1,
  "index": 0,
  "total": 3,
  "chapter_title": "Force and Motion",
  "chapter_number": 2,
  "term": 1,
  "subject_id": "science",
  "subject_name": "Science",
  "prev_concept": null,
  "next_concept": {
    "id": "sci-ch02-c02",
    "title": "Types of Motion",
    "display_order": 2
  }
}
```

#### `POST /api/curriculum/resolve`
* **Purpose:** Resolve a natural language entity (e.g. *"Science Unit 2"*) into a verified curriculum entity and target URL.
* **Calling Frontend:** Voice navigation and Agent runtime.
* **Request Body:**
```json
{
  "query": "open science unit 2",
  "subject": null,
  "unit_number": null,
  "term": 1
}
```
* **Response (200 OK):**
```json
{
  "found": true,
  "subject_id": "science",
  "subject_name": "Science",
  "chapter_id": "sci-ch02",
  "chapter_title": "Force and Motion",
  "chapter_number": 2,
  "first_concept_id": "sci-ch02-c01",
  "target_url": "/concept/sci-ch02-c01",
  "error": null,
  "available_units": 7
}
```

#### `POST /api/curriculum/ask`
* **Purpose:** Grounded educational question answering over Class 6 curriculum.
* **Calling Frontend:** `frontend/src/api.ts` (`askCurriculumQuestion`)
* **Request Body:**
```json
{
  "question": "What is condensation?",
  "subject_id": "science",
  "concept_id": "sci-ch03-c02"
}
```
* **Response (200 OK):**
```json
{
  "question": "What is condensation?",
  "answer": "Condensation is the process where a gas turns into a liquid when cooled.",
  "supported": true,
  "source": {
    "subject_id": "science",
    "subject_name": "Science",
    "chapter_id": "sci-ch03",
    "chapter_title": "Matter Around Us",
    "concept_id": "sci-ch03-c02",
    "concept_title": "Changes of State"
  },
  "clarification": null
}
```

---

### 2.5 Legacy Content Endpoints

#### `GET /api/subjects`
* **Purpose:** List distinct subject IDs and display names from legacy lessons table.
* **Response (200 OK):** `{"subjects": [{"id": "science", "name": "Science", "language": "English"}]}`

#### `GET /api/lessons/{lesson_id}`
* **Purpose:** Retrieve legacy structured lesson content (summary, key points, vocabulary, activity).
* **Response (200 OK):** Lesson object or `404 Not Found`.

---

### 2.6 Adaptive Quiz Engine

#### `GET /api/quiz/next`
* **Purpose:** Retrieve the next unanswered question calibrated to the learner's ability.
* **Calling Frontend:** `frontend/src/pages/QuizView.tsx` (`getNextQuestion`)
* **Query Parameters:** `learner_id` (UUID, required), `subject` (string, default "science"), `concept_id` (optional), `chapter_id` (optional).
* **Response (200 OK):**
```json
{
  "question": {
    "id": "sci-q01",
    "lesson_id": "science-matter-basics",
    "topic": "States of Matter",
    "difficulty": "medium",
    "prompt": "Which state of matter has a definite shape and volume?",
    "choices": ["Liquid", "Gas", "Solid", "Plasma"],
    "hint": "Think of ice or a stone."
  },
  "message": "Question ready",
  "on_topic": true
}
```
* `concept_id` also takes the id of a full lesson. `on_topic` is false when its questions have run out and this one is about the whole subject.
*Note: Correct answers and ratings are never exposed in the question response.*

#### `POST /api/quiz/answer`
* **Purpose:** Atomically evaluate an answer submission, update Elo rating, streaks, and progress.
* **Calling Frontend:** `frontend/src/pages/QuizView.tsx` (`submitAnswer`)
* **Request Body:**
```json
{
  "learner_id": "c1f7a28b-9e4a-4d2b-a01b-8e390c5031b2",
  "question_id": "sci-q01",
  "answer": "Solid",
  "attempt_id": "5b0c1b1e-6f0e-4a55-9a51-6c1f0a1c2d3e"
}
```
* `attempt_id` is optional. The browser chooses it, so it can look the result up if the reply is lost. The same attempt sent again returns its first result and counts once.
* A question counts once per learner. Any other answer to it returns `duplicate_submission: true`, `points_awarded: 0` and `recorded_answer`, the earlier answer that counted. `correct` then describes that earlier answer.
* `answer` is the text of an option, not its letter. Options are shown in an order of their own for each learner and question.
* **Response (409):** the text is not an option of this question, or the `attempt_id` belongs to another question. Nothing is recorded, and the browser loads the question again.
* **Response (200 OK):**
```json
{
  "correct": true,
  "points_awarded": 15,
  "ability": 1016.0,
  "target_difficulty": "medium",
  "duplicate_submission": false,
  "explanation": "Solids maintain a fixed shape and volume because their particles are tightly packed.",
  "correct_answer": "Solid"
}
```

#### `GET /api/quiz/attempts/{attempt_id}?learner_id=...`
* **Purpose:** Read the result of an answer whose reply was lost. Nothing is graded or saved.
* **Calling Frontend:** `frontend/src/pages/QuizView.tsx` (`findSavedAnswer`)
* **Response (200 OK):** `{"result": ...}` with the fields above, or `{"result": null}` when this learner has no such attempt.
* **Errors:** 401 without a session, 403 for another learner's id.

---

### 2.7 Learner Progress & Position

#### `GET /api/progress/{learner_id}`
* **Purpose:** Retrieve student points, ability rating, streaks, and topic/lesson mastery aggregations.
* **Calling Frontend:** `frontend/src/pages/ProgressView.tsx` (`getProgress`)
* **Response (200 OK):**
```json
{
  "learner_id": "c1f7a28b-9e4a-4d2b-a01b-8e390c5031b2",
  "ability": 1016.0,
  "points": 45,
  "correct_streak": 3,
  "incorrect_streak": 0,
  "target_difficulty": "hard",
  "topics": [
    {
      "topic": "States of Matter",
      "attempts": 3,
      "correct_answers": 3,
      "mastery_percent": 100.0
    }
  ],
  "lessons": [
    {
      "lesson_id": "science-matter-basics",
      "attempts": 3,
      "correct_answers": 3,
      "mastery_percent": 100.0
    }
  ]
}
```

#### `POST /api/progress/position`
* **Purpose:** Save the learner's active curriculum position for "resume where I left off".
* **Request Body:** `{"learner_id": "...", "subject_id": "science", "chapter_id": "sci-ch02", "concept_id": "sci-ch02-c01"}` for a summary, or `{"learner_id": "...", "lesson_id": "science-force-motion"}` for a full lesson. An unknown lesson gives 404, and a mixture 422.
* **Response (200 OK):** `LearnerPositionResponse`

---

### 2.8 Voice Processing & Agent

#### `POST /api/voice/prepare`
* **Purpose:** Load the speech model, so that the browser opens the microphone only when speech can be understood.
* **Response:** `{"provider": "local", "state": "loaded"}`, or 503 when the model is not installed. It never downloads one.

#### `POST /api/voice/transcribe`
* **Purpose:** Transcribe short audio recordings without server-side retention.
* **Calling Frontend:** `frontend/src/useVoice.ts` (`transcribeAudio`)
* **Request:** Multipart form field `audio` (MIME `audio/wav`, `audio/x-wav`, or `audio/webm`; max 10MB).
* **Response (200 OK):**
```json
{
  "text": "open science unit two",
  "turn": "complete",
  "metadata": {
    "language": "en",
    "duration_seconds": 2.1,
    "model": "...",
    "device": "cpu"
  }
}
```
* `turn` says whether the words sound finished. The rules are in `backend/app/voice/turns.py`.
* The server works on a limited number of recordings at a time and refuses more than its queue holds.

#### `POST /api/voice/interpret`
* **Purpose:** Classify transcribed text into an application command or educational question.
* **Calling Frontend:** `frontend/src/useVoice.ts` (`interpretVoice`)
* **Request Body:**
```json
{
  "text": "Please open science.",
  "context": {
    "active_quiz": false,
    "screen": "/dashboard",
    "recent_turns": ["learner: hello"]
  }
}
```
* **Response (200 OK):**
```json
{
  "intent": "command",
  "confidence": 0.94,
  "command": "OPEN_LESSON",
  "answer": null,
  "request": "please open science",
  "category": null,
  "response": null,
  "clarification": null,
  "source": null
}
```
* `request` has the words the command came from, without what the learner took back. "Go to science, no, maths" gives only the maths request.
* `category: "clarification"` with a `response` and no `command` means that nothing should happen and `response` is spoken. Refusals, two requests at once and "what does submit mean?" are answered this way.
* The commands, their wording and their help are in `backend/app/voice/intents.py`. Longer sentences are read by `backend/app/voice/meaning.py`, together with what is on the screen. See `docs/SPRINT_3E.md`.

#### `POST /api/agent/run`
* **Purpose:** Find the page that a request names. Built-in rules do this without a language model. A cloud model is used only when `VOICE2LEARN_CLOUD_AI=true` and a key is set.
* A sentence with neither a command nor a place in it opens nothing, and the reply asks for other words.
* **Request Body:** `AgentRunRequest` (prompt, context, max_steps).
* **Subject on screen:** `context.current_url` may hold a query, such as `/quiz?subject=english`. It decides what "chapter 2" means. See `docs/SPRINT_3A.md`.
* **Choosing a lesson:** when several lessons fit, the reply has `choices`, a list of ids. Send them back as `context.choosing` with the next words of the learner. See `docs/FULL_LESSONS_BY_VOICE.md`.
* **Response (200 OK):** `AgentRunResponse` (run_id, status, steps, final_message, target_url, choices).
