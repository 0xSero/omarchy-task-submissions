"""Validation and student workflow for the assessment prototype."""
from __future__ import annotations

from exams import GUIDES
from model import Question, Test, ValidationError


def validate_rubric(rubric, max_points):
    if not isinstance(rubric, list) or not rubric:
        raise ValidationError("rubric must be a non-empty list")
    total = 0
    for criterion in rubric:
        if not isinstance(criterion, dict):
            raise ValidationError("criterion must be an object")
        points = criterion.get("points")
        if not isinstance(points, int) or points <= 0:
            raise ValidationError("criterion points must be positive")
        total += points
    return None


def validate_generated_test(raw, spec):
    if not isinstance(raw, dict):
        raise ValidationError("raw test must be an object")
    exam = spec.get("exam")
    if exam not in GUIDES:
        raise ValidationError(f"unknown exam: {exam}")
    questions_raw = raw.get("questions")
    if not isinstance(questions_raw, list):
        raise ValidationError("questions must be a list")

    questions = []
    for item in questions_raw:
        if not isinstance(item, dict):
            raise ValidationError("question must be an object")
        kind = item.get("kind")
        qid = item.get("id")
        stem = item.get("stem")
        if not isinstance(qid, str) or not qid.strip():
            raise ValidationError("question id is required")
        if not isinstance(stem, str) or not stem.strip():
            raise ValidationError("question stem is required")
        if kind == "mc":
            options = item.get("options")
            if not isinstance(options, list) or len(options) != 4:
                raise ValidationError("multiple-choice questions need 4 options")
            if any(not isinstance(option, str) or not option.strip() for option in options):
                raise ValidationError("options must be non-empty strings")
            answer_index = item.get("answer_index")
            if not isinstance(answer_index, int) or not 0 <= answer_index < len(options):
                raise ValidationError("answer_index is out of range")
            questions.append(Question(
                id=qid, kind="mc", stem=stem, options=list(options),
                answer_index=answer_index,
            ))
        elif kind == "essay":
            max_points = item.get("max_points")
            rubric = item.get("rubric")
            validate_rubric(rubric, max_points)
            questions.append(Question(
                id=qid, kind="essay", stem=stem, rubric=rubric,
                max_points=max_points or 0,
                source_block=item.get("source_block"),
            ))
        else:
            raise ValidationError(f"unknown question kind: {kind}")
    return questions


def validate_grading(grade, question):
    if not isinstance(grade, dict):
        raise ValidationError("grade must be an object")
    score = grade.get("score")
    if not isinstance(score, int) or score < 0 or score > question.max_points:
        raise ValidationError("score is out of range")
    return True


class Runner:
    def __init__(self, test, source_versions=None, gradings=None):
        self.test = test
        self.exam = test.exam
        self.source_versions = dict(source_versions or {})
        self.gradings = dict(gradings or {})
        self._questions = {question.id: question for question in test.questions}
        self._order = [question.id for question in test.questions]
        self._index = 0 if self._order else -1
        self._answers = {}
        self._contests = {}
        self.submitted = False
        self._results = None

    @property
    def current_index(self):
        return self._index

    @property
    def current_id(self):
        if 0 <= self._index < len(self._order):
            return self._order[self._index]
        return None

    def _question(self, question_id):
        if question_id not in self._questions:
            raise ValidationError(f"unknown question: {question_id}")
        return self._questions[question_id]

    def next_question(self):
        if self._index + 1 < len(self._order):
            self._index += 1
            return True
        return False

    def previous_question(self):
        if self._index > 0:
            self._index -= 1
            return True
        return False

    def select_option(self, question_id, index):
        question = self._question(question_id)
        if question.kind != "mc":
            raise ValidationError("not a multiple-choice question")
        if not 0 <= index < len(question.options):
            raise ValidationError("option index out of range")
        self._answers[question_id] = index

    def set_essay(self, question_id, text):
        question = self._question(question_id)
        if question.kind != "essay":
            raise ValidationError("not an essay question")
        hint = GUIDES[self.exam]["essay_length_hint"]
        if len(text) > hint[1]:
            raise ValidationError("essay exceeds the suggested length")
        self._answers[question_id] = text

    def essay_stats(self, question_id):
        self._question(question_id)
        text = self._answers.get(question_id, "")
        hint = GUIDES[self.exam]["essay_length_hint"]
        return {"length": len(text), "min_chars": hint[0], "max_chars": hint[1]}

    def question_view(self, question_id=None):
        if question_id is None:
            question_id = self.current_id
        question = self._question(question_id)
        answer = self._answers.get(question_id, None if question.kind == "mc" else "")
        return {
            "question_id": question.id,
            "kind": question.kind,
            "stem": question.stem,
            "options": question.options,
            "rubric": question.rubric,
            "max_points": question.max_points,
            "answer": answer,
            "is_last": question.id == self._order[-1],
            "answer_key": question.answer_index,
            "source_block": question.source_block,
        }

    def can_submit(self):
        return self.current_index == len(self._order) - 1

    def submit(self):
        if not self.can_submit():
            raise ValidationError("not ready to submit")
        results = []
        for question_id in self._order:
            question = self._questions[question_id]
            entry = {
                "question_id": question_id,
                "kind": question.kind,
                "answer": self._answers.get(question_id),
                "source_block": question.source_block,
            }
            if question.kind == "mc":
                entry["answer_key"] = question.answer_index
            results.append(entry)
        self._results = results
        self.submitted = True

    def contest(self, question_id, reason):
        question = self._question(question_id)
        grade = self.gradings[question_id]
        snapshot = {
            "question_id": question_id,
            "reason": reason,
            "answer": self._answers.get(question_id, ""),
            "rubric": question.rubric,
            "grading": grade,
            "source_block": question.source_block,
        }
        self._contests[question_id] = snapshot
        return snapshot

    def contests(self):
        return list(self._contests.values())

    def export(self):
        return {
            "test_id": self.test.id,
            "exam": self.exam,
            "results": self._results,
            "contests": self.contests(),
        }
