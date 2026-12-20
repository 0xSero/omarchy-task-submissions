#!/bin/bash
set -eu
cat > /app/assessment.py <<'PY'
"""Validation and student workflow for the assessment prototype."""
from __future__ import annotations

import copy

from exams import GUIDES
from model import Question, Test, ValidationError


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _normalize_source_block(value):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValidationError("source_block must be an object")
    block_id = value.get("id")
    version = value.get("version")
    if not isinstance(block_id, str) or not block_id.strip():
        raise ValidationError("source_block id is required")
    if not _is_int(version) or version <= 0:
        raise ValidationError("source_block version must be a positive integer")
    return {"id": block_id, "version": version}


def _normalize_rubric(rubric, max_points):
    if not _is_int(max_points) or max_points <= 0:
        raise ValidationError("max_points must be a positive integer")
    if not isinstance(rubric, list) or not rubric:
        raise ValidationError("rubric must be a non-empty list")
    seen = set()
    total = 0
    normalized = []
    for criterion in rubric:
        if not isinstance(criterion, dict):
            raise ValidationError("criterion must be an object")
        cid = criterion.get("id")
        if not isinstance(cid, str) or not cid.strip():
            raise ValidationError("criterion id is required")
        if cid in seen:
            raise ValidationError(f"duplicate criterion id: {cid}")
        seen.add(cid)
        points = criterion.get("points")
        if not _is_int(points) or points <= 0:
            raise ValidationError("criterion points must be a positive integer")
        total += points
        normalized.append(dict(criterion))
    if total != max_points:
        raise ValidationError("rubric points must sum to max_points")
    return normalized


def validate_rubric(rubric, max_points):
    _normalize_rubric(rubric, max_points)
    return None


def validate_generated_test(raw, spec):
    if not isinstance(raw, dict):
        raise ValidationError("raw test must be an object")
    if not isinstance(spec, dict):
        raise ValidationError("spec must be an object")
    exam = spec.get("exam")
    if exam not in GUIDES:
        raise ValidationError(f"unknown exam: {exam}")
    mc_count = spec.get("mc_count")
    essay_count = spec.get("essay_count")
    if not _is_int(mc_count) or mc_count < 0:
        raise ValidationError("mc_count must be a non-negative integer")
    if not _is_int(essay_count) or essay_count < 0:
        raise ValidationError("essay_count must be a non-negative integer")
    questions_raw = raw.get("questions")
    if not isinstance(questions_raw, list):
        raise ValidationError("questions must be a list")
    if len(questions_raw) != mc_count + essay_count:
        raise ValidationError("question count does not match the spec")

    guide = GUIDES[exam]
    seen_ids = set()
    questions = []
    for index, item in enumerate(questions_raw):
        if not isinstance(item, dict):
            raise ValidationError("question must be an object")
        expected_kind = "mc" if index < mc_count else "essay"
        kind = item.get("kind")
        if kind != expected_kind:
            raise ValidationError(
                f"question {index} must have kind {expected_kind}"
            )
        qid = item.get("id")
        if not isinstance(qid, str) or not qid.strip():
            raise ValidationError("question id is required")
        if qid in seen_ids:
            raise ValidationError(f"duplicate question id: {qid}")
        seen_ids.add(qid)
        stem = item.get("stem")
        if not isinstance(stem, str) or not stem.strip():
            raise ValidationError("question stem is required")
        source_block = _normalize_source_block(item.get("source_block"))

        if kind == "mc":
            options = item.get("options")
            if not isinstance(options, list) or len(options) != guide["mc_alternatives"]:
                raise ValidationError(
                    f"multiple-choice questions need {guide['mc_alternatives']} options"
                )
            if any(not isinstance(option, str) or not option.strip() for option in options):
                raise ValidationError("options must be non-empty strings")
            if len(set(options)) != len(options):
                raise ValidationError("options must be unique")
            answer_index = item.get("answer_index")
            if not _is_int(answer_index) or not 0 <= answer_index < len(options):
                raise ValidationError("answer_index is out of range")
            questions.append(Question(
                id=qid,
                kind="mc",
                stem=stem,
                options=list(options),
                answer_index=answer_index,
                source_block=source_block,
            ))
        else:
            max_points = item.get("max_points")
            if not _is_int(max_points) or max_points != guide["essay_max_points"]:
                raise ValidationError(
                    f"essay max_points must be {guide['essay_max_points']}"
                )
            rubric = _normalize_rubric(item.get("rubric"), max_points)
            questions.append(Question(
                id=qid,
                kind="essay",
                stem=stem,
                rubric=rubric,
                max_points=max_points,
                source_block=source_block,
            ))
    return questions


def validate_grading(grade, question):
    if question.kind != "essay":
        raise ValidationError("only essay questions can be graded")
    if not isinstance(grade, dict):
        raise ValidationError("grade must be an object")
    criteria = grade.get("criteria")
    score = grade.get("score")
    feedback = grade.get("feedback")
    if not isinstance(criteria, dict):
        raise ValidationError("criteria must be an object")
    if not _is_int(score):
        raise ValidationError("score must be an integer")
    if not isinstance(feedback, str):
        raise ValidationError("feedback must be a string")

    rubric = {criterion["id"]: criterion["points"] for criterion in question.rubric}
    if set(criteria) != set(rubric):
        raise ValidationError("criteria ids must match the rubric")
    total = 0
    for cid, points in rubric.items():
        awarded = criteria[cid]
        if not _is_int(awarded) or awarded < 0 or awarded > points:
            raise ValidationError(f"award for {cid} is out of range")
        total += awarded
    if score != total:
        raise ValidationError("score must equal the sum of awards")
    if len(feedback.strip().splitlines()) > 4:
        raise ValidationError("feedback must have at most 4 lines")
    return True


class Runner:
    def __init__(self, test, source_versions=None, gradings=None):
        if test.exam not in GUIDES:
            raise ValidationError(f"unknown exam: {test.exam}")
        self.test = test
        self.exam = test.exam
        self.source_versions = dict(source_versions or {})
        self._gradings = copy.deepcopy(dict(gradings or {}))
        self._questions = {}
        self._order = []
        for question in test.questions:
            if question.id in self._questions:
                raise ValidationError(f"duplicate question id: {question.id}")
            self._questions[question.id] = question
            self._order.append(question.id)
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

    def _source_snapshot(self, question):
        block = question.source_block
        if block is None:
            return None
        block_id = block["id"]
        version = block["version"]
        current = self.source_versions.get(block_id)
        return {
            "id": block_id,
            "version": version,
            "current_version": current,
            "stale": current != version,
        }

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
        if self.submitted:
            raise ValidationError("test already submitted")
        question = self._question(question_id)
        if question.kind != "mc":
            raise ValidationError("not a multiple-choice question")
        if not _is_int(index) or not 0 <= index < len(question.options):
            raise ValidationError("option index out of range")
        self._answers[question_id] = index

    def set_essay(self, question_id, text):
        if self.submitted:
            raise ValidationError("test already submitted")
        question = self._question(question_id)
        if question.kind != "essay":
            raise ValidationError("not an essay question")
        if not isinstance(text, str):
            raise ValidationError("essay text must be a string")
        self._answers[question_id] = text

    def essay_stats(self, question_id):
        question = self._question(question_id)
        if question.kind != "essay":
            raise ValidationError("not an essay question")
        text = self._answers.get(question_id, "")
        hint = GUIDES[self.exam]["essay_length_hint"]
        return {
            "length": len(text),
            "min_chars": hint[0],
            "max_chars": hint[1],
        }

    def question_view(self, question_id=None):
        if question_id is None:
            question_id = self.current_id
        question = self._question(question_id)
        if question.kind == "mc":
            answer = self._answers.get(question_id)
            options = list(question.options)
            rubric = []
        else:
            answer = self._answers.get(question_id, "")
            options = []
            rubric = [dict(item) for item in question.rubric]
        view = {
            "question_id": question.id,
            "kind": question.kind,
            "stem": question.stem,
            "options": options,
            "rubric": rubric,
            "max_points": question.max_points,
            "answer": answer,
            "is_last": bool(self._order) and question_id == self._order[-1],
        }
        if self.submitted:
            view["source_block"] = self._source_snapshot(question)
        return view

    def can_submit(self):
        if self.submitted or not self._order:
            return False
        if self._index != len(self._order) - 1:
            return False
        for question_id in self._order:
            question = self._questions[question_id]
            if question.kind == "mc":
                if question_id not in self._answers:
                    return False
            elif question.kind == "essay":
                text = self._answers.get(question_id, "")
                if not isinstance(text, str) or not text.strip():
                    return False
            else:
                return False
        return True

    def submit(self):
        if self.submitted:
            raise ValidationError("test already submitted")
        if not self.can_submit():
            raise ValidationError("not ready to submit")
        results = []
        for question_id in self._order:
            question = self._questions[question_id]
            entry = {
                "question_id": question_id,
                "kind": question.kind,
                "answer": self._answers.get(question_id),
                "source_block": self._source_snapshot(question),
            }
            if question.kind == "mc":
                entry["answer_key"] = question.answer_index
            results.append(entry)
        self._results = copy.deepcopy(results)
        self.submitted = True

    def contest(self, question_id, reason):
        if not self.submitted:
            raise ValidationError("test must be submitted before contesting")
        question = self._question(question_id)
        if question.kind != "essay":
            raise ValidationError("only essay questions can be contested")
        if not isinstance(reason, str) or not reason.strip():
            raise ValidationError("reason is required")
        if question_id in self._contests:
            raise ValidationError("question was already contested")
        if question_id not in self._gradings:
            raise ValidationError("no grading available for question")
        grade = copy.deepcopy(self._gradings[question_id])
        validate_grading(grade, question)
        snapshot = {
            "question_id": question_id,
            "reason": reason.strip(),
            "answer": self._answers.get(question_id, ""),
            "rubric": [dict(item) for item in question.rubric],
            "grading": {
                "criteria": dict(grade["criteria"]),
                "score": grade["score"],
                "feedback": grade["feedback"],
            },
            "source_block": self._source_snapshot(question),
        }
        self._contests[question_id] = copy.deepcopy(snapshot)
        return copy.deepcopy(snapshot)

    def contests(self):
        return [
            copy.deepcopy(self._contests[question_id])
            for question_id in self._order
            if question_id in self._contests
        ]

    def export(self):
        if not self.submitted:
            raise ValidationError("test has not been submitted")
        return {
            "test_id": self.test.id,
            "exam": self.exam,
            "results": copy.deepcopy(self._results),
            "contests": self.contests(),
        }
PY
