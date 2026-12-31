# API contract

The REST API that the frontend consumes. This document is generated from the code on `main` at `6b5202b`
(API version `0.5.0`). It was checked against the FastAPI routes in `app/api/routes/`, the Pydantic schemas in
`app/schemas/`, the access rules in `app/services/access.py`, and the app's generated OpenAPI document.

- **Source of truth:** the running backend's `GET /openapi.json` (Swagger UI at `/docs`, ReDoc at `/redoc`).
  If this file and the code disagree, the code wins. Fix this file in the next PR.
- **WebSocket:** live recognition is documented in [../websocket-protocol.md](../websocket-protocol.md) and
  summarised in [§ WebSocket](#websocket--live-recognition).
- **Changing this contract:** see [collaboration-workflow.md §5](collaboration-workflow.md#5-changing-the-api-contract).
- Items the frontend needs but the backend does not provide yet are marked **`BACKEND IMPLEMENTATION REQUIRED`**.

---

## Conventions

### Base URL

All endpoints are under `/api/v1`. In local development the API listens on `http://localhost:8000`.
`compose.yaml` binds it to `127.0.0.1` and `::1` only.

### Authentication

1. `POST /api/v1/auth/login` with an **`application/x-www-form-urlencoded`** body (`username`, `password`).
   `username` accepts either the username or the e-mail address (case-insensitive).
2. Send the returned `access_token` on every other request: `Authorization: Bearer <access_token>`.
3. Tokens are tied to a server-side session. They stop working on logout, on `DELETE /auth/sessions/{id}`, at
   `expires_at` (default 480 minutes), or when the user is deactivated. There is **no refresh token**. On any
   `401`, send the user back to the login screen.

Only `GET /api/v1/health` and `POST /api/v1/auth/login` are public.

### Roles

`UserRole`: `admin` | `teacher` | `student`. Visibility rules (`app/services/access.py`):

| Role | Sees |
|---|---|
| `admin` | everything |
| `teacher` | courses assigned to them (`course.teacher_id` = their teacher profile) and students enrolled in those courses |
| `student` | their own student profile and the courses they are enrolled in |

"**Course manager**" below means: `admin`, or the `teacher` assigned to that course.
`GET /auth/me` returns `teacher_id` / `student_id` so the frontend knows the user's profile ID.

### Errors

| Status | Body | When |
|---|---|---|
| `400` | `ErrorResponse` | business rule violated (e.g. invalid date range, wrong role for a profile link) |
| `401` | `ErrorResponse` + `WWW-Authenticate: Bearer` | missing, invalid, expired or revoked token; inactive user |
| `403` | `ErrorResponse` | role not allowed, or the record is outside the user's visibility |
| `404` | `ErrorResponse` | record does not exist |
| `409` | `ErrorResponse` | duplicate, record still referenced, or wrong state (e.g. session not active) |
| `413` / `415` | `ErrorResponse` | face sample too large / wrong content type |
| `422` | FastAPI validation body **or** `ErrorResponse` | request validation failed (see below) |
| `503` | `ErrorResponse` or health body | face engine or encryption key unavailable; database down (health) |

`ErrorResponse` is `{"detail": "<Turkish message>"}`. The message is meant for display.

Validation errors from FastAPI have a different shape: `{"detail": [{"loc": [...], "msg": "...", "type": "..."}]}`.
The face-sample endpoint also returns `422` with a plain `ErrorResponse` (unusable image). **The frontend error
handler must accept `detail` as a string or as an array.**

### Pagination

List endpoints marked *paginated* accept `skip` (≥ 0, default 0) and `limit` (1–200, default 50). The total
count is in the **`X-Total-Count`** response header. The body is a plain JSON array.

### Data formats

- Timestamps (`*_at`, `start_time`/`end_time` of sessions) are ISO 8601 date-times.
- `date_from` / `date_to` query parameters are `YYYY-MM-DD`. They are interpreted in the server time zone
  (`TIMEZONE`, default `Europe/Istanbul`), and `date_to` is inclusive. `date_from` > `date_to` → `400`.
- Schedule times (`start_time`/`end_time` in schedules) are `HH:MM[:SS]`. `weekday` is `0`–`6`.
- IDs are integers, except auth session IDs (`string`).

### Enums

| Enum | Values |
|---|---|
| `UserRole` | `admin`, `teacher`, `student` |
| `AttendanceSessionStatus` | `planned`, `active`, `ended` |
| `AttendanceStatus` | `present`, `absent`, `late`, `excused` |
| `RecognitionMethod` | `face`, `manual`, `system` |
| `FaceEnrollmentStatus` | `pending`, `active`, `revoked` |
| `CandidateStatus` | `pending`, `approved`, `rejected`, `superseded`, `expired` |

### Calling the API from the browser

The backend has **no CORS middleware**. A page served from the Vite dev server (`http://localhost:5173`) cannot
call `http://localhost:8000` directly; the browser blocks the request. Options:

- **Development, no backend change:** use the Vite dev server proxy. Proxy `/api` to `http://localhost:8000` with
  `ws: true`, and leave `VITE_API_BASE_URL` / `VITE_WS_BASE_URL` empty or relative, so requests stay same-origin.
- **Cross-origin calls (any environment):** **`BACKEND IMPLEMENTATION REQUIRED`**. See
  [Missing capabilities](#missing-capabilities) item 1.

Frontend configuration (in `frontend/.env.example`, no secrets):

```
VITE_API_BASE_URL=          # e.g. http://localhost:8000 ; empty = same origin / Vite proxy
VITE_WS_BASE_URL=           # e.g. ws://localhost:8000   ; empty = derive from window.location
```

---

## Endpoints

Columns: **Auth** = token required; **Roles** = who may call it; **Request** = body / query; **Response** =
success status and schema; **Errors** = error statuses beyond `401` (all authenticated endpoints) and `422`
(validation, on every endpoint that has parameters or a body).

### System

| Method | Path | Auth | Roles | Request | Response | Errors |
|---|---|---|---|---|---|---|
| GET | `/api/v1/health` | no | public | — | `200` `{status:"ok", service, version, database:"ok", face_recognition}` | `503` same body with `status:"degraded"`, `database:"unavailable"` |

`face_recognition` is `ready` \| `not_loaded` \| `unavailable`. The frontend can use it to disable the
enrollment and live-camera screens when the value is `unavailable`.

### Authentication — `/api/v1/auth`

| Method | Path | Auth | Roles | Request | Response | Errors |
|---|---|---|---|---|---|---|
| POST | `/auth/login` | no | public | form: `username`*, `password`* | `200` `LoginResponse` | `401` wrong credentials or inactive user |
| POST | `/auth/logout` | yes | any | — | `204` (revokes the current session) | — |
| GET | `/auth/me` | yes | any | — | `200` `MeResponse` | — |
| POST | `/auth/change-password` | yes | any | `PasswordChange` | `204` | `400` current password wrong / new equals old |
| GET | `/auth/sessions` | yes | any (own sessions) | — | `200` `AuthSessionResponse[]` | — |
| DELETE | `/auth/sessions/{session_id}` | yes | any (own sessions) | path `session_id`: string | `204` | `404` |

### Users — `/api/v1/users` (admin only)

| Method | Path | Auth | Roles | Request | Response | Errors |
|---|---|---|---|---|---|---|
| GET | `/users` | yes | admin | query: `search`, `role`: UserRole, *paginated* | `200` `UserResponse[]` | `403` |
| POST | `/users` | yes | admin | `UserCreate` | `201` `UserResponse` | `400` `teacher_id`/`student_id` given for the wrong role; `403`; `404` linked profile not found; `409` username/e-mail taken or profile already linked |
| GET | `/users/{user_id}` | yes | admin | — | `200` `UserResponse` | `403`, `404` |
| PATCH | `/users/{user_id}` | yes | admin | `UserUpdate` | `200` `UserResponse` | `400` deactivating yourself; `403`, `404`; `409` e-mail taken |
| DELETE | `/users/{user_id}` | yes | admin | — | `204` | `400` deleting yourself; `403`, `404` |

### Students — `/api/v1/students`

| Method | Path | Auth | Roles | Request | Response | Errors |
|---|---|---|---|---|---|---|
| POST | `/students` | yes | admin | `StudentCreate` | `201` `StudentResponse` | `403`, `409` duplicate number/e-mail |
| GET | `/students` | yes | any — admin: all; teacher: students in own courses; student: self | query: `search`, `course_id`, *paginated* | `200` `StudentResponse[]` | `403` |
| GET | `/students/{student_id}` | yes | any, if visible (same rule) | — | `200` `StudentResponse` | `403`, `404` |
| PATCH | `/students/{student_id}` | yes | admin | `StudentUpdate` | `200` `StudentResponse` | `403`, `404`, `409` |
| DELETE | `/students/{student_id}` | yes | admin | — | `204` | `403`, `404`, `409` has attendance records |
| GET | `/students/{student_id}/courses` | yes | any, if student visible; courses filtered by the caller's visibility | — | `200` `CourseResponse[]` | `403`, `404` |
| GET | `/students/{student_id}/attendance` | yes | any, if student visible; teacher sees only records from own courses | query: `course_id`, `date_from`, `date_to`, *paginated* | `200` `StudentAttendanceItem[]` (newest first) | `403`, `404` |

### Teachers — `/api/v1/teachers`

| Method | Path | Auth | Roles | Request | Response | Errors |
|---|---|---|---|---|---|---|
| POST | `/teachers` | yes | admin | `TeacherCreate` | `201` `TeacherResponse` | `403`, `409` |
| GET | `/teachers` | yes | admin | query: `search`, *paginated* | `200` `TeacherResponse[]` | `403` |
| GET | `/teachers/{teacher_id}` | yes | admin, or that teacher | — | `200` `TeacherResponse` | `403`, `404` |
| PATCH | `/teachers/{teacher_id}` | yes | admin | `TeacherUpdate` | `200` `TeacherResponse` | `403`, `404`, `409` |
| DELETE | `/teachers/{teacher_id}` | yes | admin | — | `204` | `403`, `404` |
| GET | `/teachers/{teacher_id}/courses` | yes | admin, or that teacher | — | `200` `CourseResponse[]` | `403`, `404` |

### Courses — `/api/v1/courses`

| Method | Path | Auth | Roles | Request | Response | Errors |
|---|---|---|---|---|---|---|
| POST | `/courses` | yes | admin | `CourseCreate` | `201` `CourseResponse` | `403`, `404` teacher not found, `409` duplicate code |
| GET | `/courses` | yes | any — filtered by visibility | query: `search`, `teacher_id`, *paginated* | `200` `CourseResponse[]` (by code) | `403` |
| GET | `/courses/{course_id}` | yes | any, if course visible | — | `200` `CourseDetailResponse` | `403`, `404` |
| PATCH | `/courses/{course_id}` | yes | admin (also assigns teacher) | `CourseUpdate` | `200` `CourseResponse` | `403`, `404`, `409` |
| DELETE | `/courses/{course_id}` | yes | admin | — | `204` | `403`, `404`, `409` has attendance sessions |
| GET | `/courses/{course_id}/students` | yes | course manager | — | `200` `StudentResponse[]` | `403`, `404` |
| POST | `/courses/{course_id}/students` | yes | admin | `EnrollStudentsRequest` | `200` `EnrollStudentsResponse` | `403`, `404` |
| DELETE | `/courses/{course_id}/students/{student_id}` | yes | admin | — | `204` | `403`, `404` |
| GET | `/courses/{course_id}/schedules` | yes | any, if course visible | — | `200` `ScheduleResponse[]` | `403`, `404` |
| POST | `/courses/{course_id}/schedules` | yes | admin | `ScheduleCreate` | `201` `ScheduleResponse` | `403`, `404`, `409` classroom already booked at that time |
| DELETE | `/courses/{course_id}/schedules/{schedule_id}` | yes | admin | — | `204` | `403`, `404` |

### Classrooms — `/api/v1/classrooms`

| Method | Path | Auth | Roles | Request | Response | Errors |
|---|---|---|---|---|---|---|
| POST | `/classrooms` | yes | admin | `ClassroomCreate` | `201` `ClassroomResponse` | `403`, `409` |
| GET | `/classrooms` | yes | admin, teacher | query: `search`, *paginated* | `200` `ClassroomResponse[]` | `403` |
| GET | `/classrooms/{classroom_id}` | yes | admin, teacher | — | `200` `ClassroomResponse` | `403`, `404` |
| PATCH | `/classrooms/{classroom_id}` | yes | admin | `ClassroomUpdate` | `200` `ClassroomResponse` | `403`, `404`, `409` |
| DELETE | `/classrooms/{classroom_id}` | yes | admin | — | `204` | `403`, `404`, `409` used by attendance sessions |
| GET | `/classrooms/{classroom_id}/schedules` | yes | admin, teacher | — | `200` `ScheduleResponse[]` | `403`, `404` |

### Attendance — `/api/v1/attendance`

Session lifecycle: `planned` → (`/start`) → `active` → (`/end`) → `ended`. Attendance is written only by the
backend (`attendance_service.record_attendance()`); the frontend never decides `present` vs `late`.

| Method | Path | Auth | Roles | Request | Response | Errors |
|---|---|---|---|---|---|---|
| POST | `/attendance/sessions` | yes | course manager | `SessionCreate` | `201` `AttendanceSessionResponse` (status `planned`) | `403`, `404` course/classroom |
| GET | `/attendance/sessions` | yes | any — admin: all; teacher: own courses; student: enrolled courses | query: `course_id`, `classroom_id`, `status`, `date_from`, `date_to`, *paginated* | `200` `AttendanceSessionResponse[]` (newest first) | `403` |
| GET | `/attendance/sessions/{session_id}` | yes | any, if course visible | — | `200` `AttendanceSessionResponse` | `403`, `404` |
| DELETE | `/attendance/sessions/{session_id}` | yes | course manager | — | `204` | `403`, `404`, `409` session not `planned` |
| POST | `/attendance/sessions/{session_id}/start` | yes | course manager | — | `200` `AttendanceSessionResponse` | `403`, `404`, `409` not `planned` |
| POST | `/attendance/sessions/{session_id}/end` | yes | course manager | query: `mark_absent` (bool, default `true`), `force` (bool, default `false`) | `200` `SessionEndResponse` | `403`, `404`, `409` not `active`, or pending review candidates exist and `force=false` |
| GET | `/attendance/sessions/{session_id}/roster` | yes | course manager | — | `200` `RosterEntry[]` (all enrolled students; `record` null if none yet) | `403`, `404` |
| GET | `/attendance/sessions/{session_id}/records` | yes | course manager | — | `200` `RecordResponse[]` | `403`, `404` |
| POST | `/attendance/sessions/{session_id}/records` | yes | course manager | `RecordCreate` | `201` `RecordCreateResponse` (`created:true`), or **`200`** with the existing record (`created:false`) | `400` student not enrolled; `403`; `404` session/student; `409` session not open for attendance |
| PATCH | `/attendance/records/{record_id}` | yes | course manager | `RecordUpdate` | `200` `RecordResponse` (correction logged) | `400` already in that status; `403`, `404` |
| GET | `/attendance/records/{record_id}/corrections` | yes | course manager | — | `200` `CorrectionResponse[]` | `403`, `404` |

### Recognition review — `/api/v1/attendance/sessions/{session_id}/candidates`

Borderline face matches (`LOW ≤ similarity < HIGH`) that a teacher approves or rejects. **`similarity` is a
cosine similarity, not a probability. Do not show it as a percentage.** No images are stored or returned.

| Method | Path | Auth | Roles | Request | Response | Errors |
|---|---|---|---|---|---|---|
| GET | `/candidates` | yes | course manager | query: `status`: CandidateStatus | `200` `CandidateResponse[]` | `403`, `404` |
| GET | `/candidates/{candidate_id}` | yes | course manager | — | `200` `CandidateResponse` | `403`, `404` |
| POST | `/candidates/{candidate_id}/approve` | yes | course manager | — | `200` `CandidateResponse` (attendance written, `attendance_record_id` set) | `403`, `404`, `409` already decided / session not active / enrollment not active / student not enrolled |
| POST | `/candidates/{candidate_id}/reject` | yes | course manager | — | `200` `CandidateResponse` | `403`, `404`, `409` already decided |

### Reports — `/api/v1/reports`

All reports count only records the caller is allowed to see.

| Method | Path | Auth | Roles | Request | Response | Errors |
|---|---|---|---|---|---|---|
| GET | `/reports/summary` | yes | any | query: `course_id`, `student_id`, `date_from`, `date_to` | `200` `SummaryReport` | `400` date range |
| GET | `/reports/courses/{course_id}` | yes | course manager (admin, teacher) | query: `date_from`, `date_to` | `200` `CourseReport` | `400`, `403`, `404` |
| GET | `/reports/students/{student_id}` | yes | any, if student visible | query: `date_from`, `date_to` | `200` `StudentReport` | `400`, `403`, `404` |
| GET | `/reports/export.csv` | yes | any | query: `course_id`, `student_id`, `date_from`, `date_to` | `200` `text/csv` — `;`-separated, UTF-8 with BOM, `Content-Disposition: attachment; filename="faceattend-yoklama-<YYYYMMDD-HHMM>.csv"` | `400` |

To download the CSV from the browser, `fetch` it with the `Authorization` header and save the blob. A plain
`<a href>` link will not send the token.

### Dashboard — `/api/v1/dashboard`

| Method | Path | Auth | Roles | Request | Response | Errors |
|---|---|---|---|---|---|---|
| GET | `/dashboard` | yes | admin, teacher | — | `200` `DashboardResponse` | `403` (students) |

For teachers, `totals.teachers` is `null`, counts are limited to their courses, and `recent_activity` shows only
their own actions. `recent_activity` holds at most 10 items. `trend` covers the last 14 days.

### Face enrollment — `/api/v1/face-enrollments`

Consent-based enrollment. Flow: create with `consent_confirmed: true` → upload samples (at least
`FACE_ENROLL_MIN_SAMPLES`, default 3, at most `FACE_ENROLL_MAX_SAMPLES`, default 10) → activate. Embeddings are
encrypted and **never returned**. Uploaded images are not stored.

| Method | Path | Auth | Roles | Request | Response | Errors |
|---|---|---|---|---|---|---|
| POST | `/face-enrollments/students/{student_id}` | yes | admin | `FaceEnrollmentCreate` | `201` `FaceEnrollmentResponse` (`pending`) | `403`, `404`, `409` already exists |
| POST | `/face-enrollments/students/{student_id}/samples` | yes | admin | **raw body**, one image, `Content-Type: image/jpeg` or `image/png`, ≤ `FACE_MAX_FRAME_BYTES` (2 MB) | `200` `FaceEnrollmentResponse` (`sample_count` +1) | `403`, `404`; `409` not `pending` / changed concurrently; `413` too large; `415` wrong content type; `422` no usable face, several faces, image dimensions out of range, too blurry, unreadable, or max samples reached; `503` engine or key unavailable |
| POST | `/face-enrollments/students/{student_id}/activate` | yes | admin | — | `200` `FaceEnrollmentResponse` (`active`) | `403`, `404`, `409` not `pending` / no consent / too few samples; `503` |
| POST | `/face-enrollments/students/{student_id}/revoke` | yes | admin | — | `200` `FaceEnrollmentResponse` (`revoked`, biometric data removed) | `403`, `404`, `409` already revoked |
| DELETE | `/face-enrollments/students/{student_id}` | yes | admin | — | `204` (enrollment and biometric data deleted) | `403`, `404` |
| GET | `/face-enrollments/students/{student_id}` | yes | admin, or that student | — | `200` `FaceEnrollmentResponse` | `403`, `404` |
| GET | `/face-enrollments` | yes | admin | query: `status`: FaceEnrollmentStatus, *paginated* | `200` `FaceEnrollmentResponse[]` | `403` |

---

## Schemas

`*` = required. `?` = may be `null`. Constraints are enforced by the backend; the frontend may mirror them for
form validation but must still handle `422`.

### Auth and users

| Schema | Fields |
|---|---|
| `LoginResponse` | `access_token`*: string, `token_type`: string (`"bearer"`), `expires_at`*: datetime, `user`*: `MeResponse` |
| `MeResponse` | `id`*, `username`*, `email`*, `role`*: UserRole, `is_active`*: bool, `created_at`*, `teacher_id`?: int, `student_id`?: int, `full_name`?: string |
| `PasswordChange` | `current_password`*: 1–128 chars, `new_password`*: 8–128 chars |
| `AuthSessionResponse` (OpenAPI: `app__schemas__user__SessionResponse`) | `id`*: string, `created_at`*, `expires_at`*, `user_agent`?: string, `is_current`: bool |
| `UserCreate` | `username`*: 3–50, `[A-Za-z0-9_.-]`; `email`*: e-mail; `password`*: 8–128; `role`*: UserRole; `teacher_id`?: int (only with `teacher`); `student_id`?: int (only with `student`) |
| `UserUpdate` | `email`?: e-mail, `is_active`?: bool, `password`?: 8–128 |
| `UserResponse` | `id`*, `username`*, `email`*, `role`*, `is_active`*, `created_at`*, `teacher_id`?, `student_id`? |

### People, courses, rooms

| Schema | Fields |
|---|---|
| `StudentCreate` | `full_name`*: 2–150, `student_number`*: 1–30, `email`?: e-mail ≤ 150 |
| `StudentUpdate` | all of the above, optional |
| `StudentResponse` | `id`*, `full_name`*, `student_number`*, `email`?, `created_at`* |
| `TeacherCreate` | `full_name`*: 2–150, `email`*: e-mail ≤ 150 |
| `TeacherUpdate` | both optional |
| `TeacherResponse` | `id`*, `full_name`*, `email`*, `user_id`?, `created_at`* |
| `CourseCreate` | `course_name`*: 2–150, `course_code`*: 2–30, `teacher_id`?: int |
| `CourseUpdate` | all optional (`teacher_id` assigns/unassigns the teacher) |
| `CourseResponse` | `id`*, `course_name`*, `course_code`*, `teacher_id`?, `created_at`* |
| `CourseDetailResponse` | `CourseResponse` + `teacher`?: `TeacherResponse`, `student_count`*: int |
| `EnrollStudentsRequest` | `student_ids`*: int[] |
| `EnrollStudentsResponse` | `enrolled`*: int[], `already_enrolled`*: int[] |
| `ScheduleCreate` | `classroom_id`*, `weekday`*: 0–6, `start_time`*: time, `end_time`*: time (> `start_time`) |
| `ScheduleResponse` | `id`*, `course_id`*, `classroom_id`*, `weekday`*, `start_time`*, `end_time`* |
| `ClassroomCreate` | `classroom_name`*: 1–100, `capacity`*: 1–10000 |
| `ClassroomUpdate` | both optional |
| `ClassroomResponse` | `id`*, `classroom_name`*, `capacity`*, `created_at`* |

### Attendance

| Schema | Fields |
|---|---|
| `SessionCreate` | `course_id`*, `classroom_id`* |
| `AttendanceSessionResponse` (OpenAPI: `app__schemas__attendance__SessionResponse`) | `id`*, `course_id`*, `course_code`*, `course_name`*, `classroom_id`*, `classroom_name`*, `status`*: AttendanceSessionStatus, `start_time`?: datetime, `end_time`?: datetime, `created_at`*, `created_by`?: int, `counts`*: `StatusCounts` |
| `StatusCounts` | `present`, `late`, `absent`, `excused`, `enrolled`: int (default 0) |
| `SessionEndResponse` | `AttendanceSessionResponse` + `marked_absent`*: int, `expired_candidates`: int |
| `RosterEntry` | `student_id`*, `full_name`*, `student_number`*, `record`?: `RecordResponse` |
| `RecordCreate` | `student_id`*, `attendance_status`: AttendanceStatus (default `present`) |
| `RecordUpdate` | `attendance_status`*, `reason`?: ≤ 500 |
| `RecordResponse` | `id`*, `attendance_session_id`*, `student_id`*, `student_full_name`*, `student_number`*, `attendance_status`*, `recognition_method`*, `confidence`?: number, `recorded_at`*, `reviewed_by`?: int, `correction_count`: int |
| `RecordCreateResponse` | `RecordResponse` + `created`*: bool |
| `CorrectionResponse` | `id`*, `attendance_record_id`*, `previous_status`*, `new_status`*, `reason`?, `corrected_by`?: int, `corrected_at`* |
| `StudentAttendanceItem` | `record_id`*, `attendance_session_id`*, `course_id`*, `course_code`*, `course_name`*, `session_date`?: datetime, `attendance_status`*, `recognition_method`*, `recorded_at`* |

### Recognition and face enrollment

| Schema | Fields |
|---|---|
| `CandidateResponse` | `id`*, `attendance_session_id`*, `student`*: `{id, student_number, full_name}`, `similarity`*: number, `status`*: CandidateStatus, `detected_at`*, `last_seen_at`*, `seen_count`*: int, `decided_by`?: int, `decided_at`?: datetime, `attendance_record_id`?: int |
| `FaceEnrollmentCreate` | `consent_confirmed`*: bool (must be `true`) |
| `FaceEnrollmentResponse` | `student_id`*, `enrollment_status`*: FaceEnrollmentStatus, `sample_count`*: int, `embedding_model`?: string, `consent_given_at`?: datetime, `consent_recorded_by`?: int, `created_at`*, `updated_at`* |

### Reports and dashboard

| Schema | Fields |
|---|---|
| `Counts` | `present`, `late`, `absent`, `excused`, `total`: int; `attendance_rate`?: number |
| `SummaryReport` | `session_count`*, `counts`*: `Counts` |
| `CourseReport` | `course_id`*, `course_code`*, `course_name`*, `session_count`*, `counts`*, `students`*: `{student_id, full_name, student_number, counts}[]` |
| `StudentReport` | `student_id`*, `full_name`*, `student_number`*, `counts`*, `courses`*: `{course_id, course_code, course_name, counts}[]` |
| `DashboardResponse` | `totals`*: `{students, teachers?, courses, classrooms}`, `active_sessions`*: `AttendanceSessionResponse[]`, `today`*: `Counts`, `last_30_days`*: `Counts`, `trend`*: `{day: date, present, late, absent, excused}[]`, `recent_activity`*: `{id, actor?, action, entity_type, description, created_at}[]` |

---

## WebSocket — live recognition

Full protocol: [../websocket-protocol.md](../websocket-protocol.md). Summary:

| Item | Value |
|---|---|
| URL | `ws(s)://<host>/api/v1/attendance/sessions/{session_id}/recognize` |
| Roles | course manager (admin or the course's teacher); session must be `active` |
| Auth | first message, within 5 s: `{"type":"auth","token":"<JWT>"}`. **Never put the token in the URL.** |
| Client → server | binary messages, one JPEG/PNG frame each, ≤ 2 MB, ≥ 200 ms apart, **one frame in flight** (wait for the reply) |
| Server → client | `ready`, `frame_result`, `no_face_detected`, `invalid_frame`, `processing_busy`, `session_closed`, `error` |
| `frame_result.faces[].result` | `recognized_and_recorded`, `duplicate_attendance`, `pending_review`, `unknown_face` |
| Boxes | `[x, y, w, h]` in the coordinates of the frame that was sent (`frame_size`) |
| Close codes | `4401` auth, `4403` forbidden, `4404` session not found, `4409` session not active, `4503` engine unavailable, `1009` message too large |

Frontend rules for the camera screen: capture with `getUserMedia`, encode to JPEG with a canvas, send, wait for
the reply, repeat. Do not keep frames after sending them, and never write them to browser storage. After
`pending_review`, refresh the candidates list; after `recognized_and_recorded`, refresh the roster. The
WebSocket only pushes results to the camera client, so other open screens must poll.

---

## Missing capabilities

Things the planned frontend screens need that the backend does not provide today. Each item is a proposal for the
backend developer. Shapes are agreed through
[collaboration-workflow.md §5](collaboration-workflow.md#5-changing-the-api-contract). Nothing here exists yet.

| # | Need | Screen | Status |
|---|---|---|---|
| 1 | **CORS configuration.** Allowed origins come from an environment variable (e.g. `CORS_ALLOW_ORIGINS`, empty by default). `expose_headers` must include `X-Total-Count` and `Content-Disposition`, otherwise the browser cannot read pagination totals or CSV filenames. Not needed if dev uses the Vite proxy and production serves the frontend and API from the same origin. **The team must decide which.** | all | **BACKEND IMPLEMENTATION REQUIRED** (if cross-origin is chosen) |
| 2 | **Read-only client configuration**, e.g. `GET /api/v1/config`: `late_after_minutes`, `timezone`, `face_enroll_min_samples`, `face_enroll_max_samples`, `face_max_frame_bytes`, `access_token_expire_minutes`. Without it the frontend would hard-code backend settings (enrollment progress "3 of 3", upload size checks, settings page). WebSocket limits are already sent in `ready.limits`. | Settings, face enrollment | **BACKEND IMPLEMENTATION REQUIRED** |
| 3 | **Change a user's role or linked profile** after creation. `UserUpdate` only allows `email`, `is_active`, `password`. Today the admin must delete the user and create a new one. | User management | **BACKEND IMPLEMENTATION REQUIRED** (if the UI needs it) |
| 4 | **Audit log list** (paginated, filterable). Today only the last 10 items appear in `dashboard.recent_activity`. | Reports / admin settings | **BACKEND IMPLEMENTATION REQUIRED** (if an audit page is planned) |
| 5 | **Edit a schedule entry.** Only create and delete exist (`POST`/`DELETE /courses/{id}/schedules`). The UI can do delete + create, but that is not atomic. | Course management | **BACKEND IMPLEMENTATION REQUIRED** (optional) |
| 6 | **Student home dashboard.** `GET /dashboard` returns `403` for students. A student page can be built from existing endpoints (`/auth/me` → `/reports/students/{student_id}` + `/students/{student_id}/attendance` + `/face-enrollments/students/{student_id}`), so this is optional. | Student dashboard | not required; optional convenience endpoint |
| 7 | **Face enrollment status in student lists.** `StudentResponse` has no enrollment status. The admin UI must combine `GET /students` with `GET /face-enrollments` (both paginated). | Student management | not required; optional field |

**Intentionally not provided (do not request):** face images or thumbnails for review candidates, embeddings,
stored camera frames, similarity shown as a probability. These are privacy decisions from Phase 4.
