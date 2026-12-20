# Prototype assessment flow accepts bad rubrics, leaks keys, and loses contest snapshots

`/app/assessment.py` validates generated exams and runs a student through an
assessment. The current prototype hard-codes four multiple-choice options
(even though the exam guides in `/app/exams.py` use five for some exams),
accepts gradings with impossible rubric points or too much feedback, exposes
answer keys and source-block version information before submission, enforces
an essay length cap that the guides do not define, allows submission with
unanswered questions, and stores mutable contest data that later edits can
change.

Fix `/app/assessment.py`. Do not edit `/app/model.py`, `/app/exams.py`, or
`/app/replay.py`. Use only the Python standard library. Run
`python /app/replay.py` to reproduce the failure.

`/app/model.py` defines `ValidationError`, `Question` (fields `id`, `kind`,
`stem`, `options`, `answer_index`, `rubric`, `max_points`, `source_block`),
and `Test` (fields `id`, `exam`, `questions`). `/app/exams.py` defines
`GUIDES` with each exam's `mc_alternatives`, `essay_max_points`, and
`essay_length_hint` as `[min_chars, max_chars]`. Keep all existing public
names in `assessment.py` and implement the following contract.

## Validators

- `validate_rubric(rubric, max_points)` raises `ValidationError` unless
  `max_points` is a positive integer, `rubric` is a non-empty list of
  dictionaries, every criterion has a non-empty unique string `id` and a
  positive integer `points`, and the criterion points sum exactly to
  `max_points`. Booleans are not valid integers. Returns `None` on success.
- `validate_generated_test(raw, spec)` takes a raw dictionary with a
  `questions` list and a spec dictionary with `exam`, `mc_count`, and
  `essay_count`:
  - The exam must exist in `GUIDES`; `mc_count` and `essay_count` must be
    non-negative integers. `raw["questions"]` must have exactly
    `mc_count + essay_count` entries, ordered with all `mc` questions first
    and all `essay` questions second.
  - Each question must have a non-empty unique string `id` and non-empty
    `stem`. An optional `source_block` must be `None`/absent or a dictionary
    with a non-empty string `id` and positive integer `version`.
  - A multiple-choice question must have exactly
    `GUIDES[exam]["mc_alternatives"]` options: non-empty, unique strings, with
    an integer `answer_index` (not bool) in range.
  - An essay question must have `max_points` equal to
    `GUIDES[exam]["essay_max_points"]` and a rubric accepted by
    `validate_rubric`.
  - Return a new list of `Question` objects with copied option, rubric, and
    source-block containers; do not mutate `raw`.
- `validate_grading(grade, question)` returns `True` or raises
  `ValidationError`:
  - The question must be an essay question. `grade` must be a dictionary with
    `criteria`, `score`, and `feedback`.
  - `criteria` must map exactly the rubric criterion ids (no missing, extra, or
    unknown ids) to integer awards, each between `0` and that criterion's
    `points` inclusive. `score` must be an integer equal to the sum of awards.
    Booleans are not valid integers.
  - `feedback` must be a string whose stripped text has at most 4 lines
    (`splitlines()`); trailing whitespace-only lines do not count, internal
    blank lines do.

## `Runner(test, source_versions=None, gradings=None)`

`source_versions` maps source block ids to their current integer version.
`gradings` maps essay question ids to grading dictionaries. Deep-copy stored
gradings so later mutation of the caller's dictionaries cannot affect the
runner. The test exam must exist in `GUIDES`, question ids must be unique, and
the first question (if any) is current (`current_index` 0, else -1).

- Properties `current_index`, `current_id` (question id or `None`), and
  attribute `submitted` (starts `False`).
- `next_question()` / `previous_question()` move one question when possible
  and return `True`; at the bounds they return `False`. Navigation preserves
  saved answers.
- `select_option(question_id, index)` stores an answer for a multiple-choice
  question. Reject after submission, wrong question kind, unknown id, bool
  index, or an index outside the options.
- `set_essay(question_id, text)` stores essay text (any string length is
  valid; there is no hard maximum). Reject after submission, wrong kind,
  unknown id, or non-string text.
- `essay_stats(question_id)` for an essay question returns a dictionary with
  `length` (current saved text length), `min_chars`, and `max_chars` taken from
  the exam guide's `essay_length_hint`. These values are only a hint.
- `question_view(question_id=None)` defaults to the current question and
  returns a new dictionary with `question_id`, `kind`, `stem`, `options`
  (empty for essays), `rubric` (copied criteria for essays, empty for
  multiple-choice), `max_points`, `answer` (saved option index or `None` for
  multiple choice; saved text or `""` for essays), and `is_last`.
  Never include `answer_key` or the multiple-choice answer index in this view.
  Before submission, `source_block` must not be a key in the view. After
  submission, include `source_block`: either `None` when the question had no
  source block, or a dictionary with `id`, generated `version`,
  `current_version` (from `source_versions`, or `None` if absent), and
  `stale` (`current_version != version`).
- `can_submit()` is `True` only when not yet submitted, the current question is
  the last one, and every multiple-choice question has an option selected and
  every essay question has non-whitespace text.
- `submit()` raises `ValidationError` unless `can_submit()` is `True` and
  sets `submitted = True`. Build results in question order with
  `question_id`, `kind`, `answer`, `source_block` (same snapshot semantics as
  above), and for multiple-choice questions `answer_key` equal to the
  question's `answer_index`.
- `contest(question_id, reason)` requires a submitted essay question, a
  non-empty string reason after stripping, a grading present for that question
  that passes `validate_grading`, and no earlier contest for that question.
  Raise `ValidationError` otherwise. Store and return a deep copy of a snapshot
  containing `question_id`, stripped `reason`, `answer`, copied `rubric`,
  `grading` (copied `criteria` dictionary, `score`, `feedback`), and
  `source_block`. Later mutations of the test's rubric or of the original
  grading dictionary must not change stored snapshots, and mutating the
  returned dictionary must not change stored data.
- `contests()` returns deep copies of stored contest snapshots in test
  question order.
- `export()` raises `ValidationError` before submission and otherwise returns
  a JSON-serializable dictionary with `test_id`, `exam`, `results`, and
  `contests`. Mutating the exported dictionary must not affect the runner.
