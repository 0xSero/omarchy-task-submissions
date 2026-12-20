import copy
import json
import sys

sys.path.insert(0, "/app")
from exams import GUIDES
from model import Question, Test, ValidationError
from assessment import (
    Runner,
    validate_generated_test,
    validate_grading,
    validate_rubric,
)


def raises(exc_type, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except exc_type:
        return
    raise AssertionError(f"expected {exc_type.__name__}")


def mc_raw(qid="q1", options=None, answer=0, block=None):
    if options is None:
        options = ["A", "B", "C", "D", "E"]
    item = {
        "kind": "mc",
        "id": qid,
        "stem": "Question stem",
        "options": options,
        "answer_index": answer,
    }
    if block is not None:
        item["source_block"] = block
    return item


def essay_raw(qid="q2", max_points=5, rubric=None, block=None):
    if rubric is None:
        rubric = [
            {"id": "c1", "points": 2, "description": "concept"},
            {"id": "c2", "points": 3, "description": "detail"},
        ]
    item = {
        "kind": "essay",
        "id": qid,
        "stem": "Essay stem",
        "max_points": max_points,
        "rubric": rubric,
    }
    if block is not None:
        item["source_block"] = block
    return item


def test_generated_tests_use_exam_alternatives_and_copy_data():
    for exam, options, max_points in (
        ("enem", ["A", "B", "C", "D", "E"], 10),
        ("fuvest", ["A", "B", "C", "D", "E"], 5),
        ("unicamp", ["A", "B", "C", "D"], 4),
    ):
        rubric = [
            {"id": "a", "points": max_points - 1},
            {"id": "b", "points": 1},
        ]
        raw = {
            "questions": [
                mc_raw("m1", options=options, answer=len(options) - 1, block={"id": "b1", "version": 2}),
                essay_raw("e1", max_points=max_points, rubric=rubric, block={"id": "b2", "version": 1}),
            ]
        }
        snapshot = copy.deepcopy(raw)
        spec = {"exam": exam, "mc_count": 1, "essay_count": 1}
        questions = validate_generated_test(raw, spec)
        assert raw == snapshot
        assert [q.kind for q in questions] == ["mc", "essay"]
        assert questions[0].options == options
        assert isinstance(questions[0].options, list)
        assert questions[0].answer_index == len(options) - 1
        assert questions[1].rubric == rubric
        assert isinstance(questions[1].rubric, list)
        assert questions[1].rubric is not raw["questions"][1]["rubric"]
        assert questions[0].source_block == {"id": "b1", "version": 2}
        assert questions[1].source_block is not raw["questions"][1]["source_block"]
        questions[0].options.append("Z")
        assert raw["questions"][0]["options"] == options


def test_generated_test_rejects_invalid_structure_and_counts():
    spec = {"exam": "enem", "mc_count": 1, "essay_count": 1}
    raises(ValidationError, validate_generated_test, {"questions": []}, spec)
    raises(ValidationError, validate_generated_test,
           {"questions": [mc_raw("m1", options=["A", "B", "C", "D"])]}, {"exam": "enem", "mc_count": 1, "essay_count": 0})
    raises(ValidationError, validate_generated_test,
           {"questions": [mc_raw("m1"), mc_raw("m2")]}, {"exam": "enem", "mc_count": 1, "essay_count": 1})
    # Wrong ordering: essay before mc.
    raises(ValidationError, validate_generated_test,
           {"questions": [essay_raw("e1", max_points=10, rubric=[{"id": "a", "points": 10}]), mc_raw("m1")]},
           {"exam": "enem", "mc_count": 1, "essay_count": 1})
    raises(ValidationError, validate_generated_test,
           {"questions": [mc_raw("m1")]}, {"exam": "unknown", "mc_count": 1, "essay_count": 0})
    raises(ValidationError, validate_generated_test,
           {"questions": [mc_raw("m1")]}, {"exam": "enem", "mc_count": True, "essay_count": 0})
    raises(ValidationError, validate_generated_test,
           {"questions": [mc_raw("m1"), mc_raw("m1")]}, {"exam": "enem", "mc_count": 2, "essay_count": 0})
    raises(ValidationError, validate_generated_test,
           {"questions": [mc_raw("m1", options=["A", "A", "B", "C", "D"])]}, {"exam": "enem", "mc_count": 1, "essay_count": 0})
    raises(ValidationError, validate_generated_test,
           {"questions": [mc_raw("m1", answer=5)]}, {"exam": "enem", "mc_count": 1, "essay_count": 0})
    raises(ValidationError, validate_generated_test,
           {"questions": [mc_raw("m1", answer=True)]}, {"exam": "enem", "mc_count": 1, "essay_count": 0})
    raises(ValidationError, validate_generated_test,
           {"questions": [mc_raw("m1", block={"id": "", "version": 1})]}, {"exam": "enem", "mc_count": 1, "essay_count": 0})
    raises(ValidationError, validate_generated_test,
           {"questions": [mc_raw("m1", block={"id": "b", "version": 0})]}, {"exam": "enem", "mc_count": 1, "essay_count": 0})
    empty_stem = mc_raw("m1")
    empty_stem["stem"] = "   "
    raises(ValidationError, validate_generated_test,
           {"questions": [empty_stem]}, {"exam": "enem", "mc_count": 1, "essay_count": 0})


def test_rubric_validation_and_essay_generation():
    rubric = [{"id": "c1", "points": 2}, {"id": "c2", "points": 3}]
    assert validate_rubric(rubric, 5) is None
    raises(ValidationError, validate_rubric, rubric, 6)
    raises(ValidationError, validate_rubric, [], 5)
    raises(ValidationError, validate_rubric, [{"id": "c1", "points": 5}, {"id": "c1", "points": 0}], 5)
    raises(ValidationError, validate_rubric, [{"id": "c1", "points": 2}, {"id": "c2", "points": 3}], 0)
    raises(ValidationError, validate_rubric, [{"id": "c1", "points": True}], 1)
    raises(ValidationError, validate_rubric, [{"id": "", "points": 5}], 5)

    spec = {"exam": "fuvest", "mc_count": 0, "essay_count": 1}
    raises(ValidationError, validate_generated_test,
           {"questions": [essay_raw("e1", max_points=4)]}, spec)
    raises(ValidationError, validate_generated_test,
           {"questions": [essay_raw("e1", max_points=5, rubric=[{"id": "c1", "points": 4}])]}, spec)
    raises(ValidationError, validate_generated_test,
           {"questions": [essay_raw("e1", max_points=5, rubric=[{"id": "c1", "points": 5}, {"id": "c1", "points": 0}])]}, spec)
    raises(ValidationError, validate_generated_test,
           {"questions": [essay_raw("e1", max_points=5, rubric=[{"id": "c1", "points": 2}, {"id": "c2", "points": 3}], block={"id": "b", "version": True})]}, spec)


def test_grading_validation_rejects_over_awards_line_count_and_mismatches():
    question = Question(
        "q1", "essay", "Prompt",
        rubric=[{"id": "c1", "points": 2}, {"id": "c2", "points": 3}],
        max_points=5,
    )
    valid = {"criteria": {"c1": 1, "c2": 3}, "score": 4, "feedback": "line1\nline2\nline3\nline4"}
    assert validate_grading(valid, question) is True
    assert validate_grading(
        {"criteria": {"c1": 2, "c2": 3}, "score": 5, "feedback": "l1\nl2\nl3\nl4\n\n"},
        question,
    ) is True

    raises(ValidationError, validate_grading,
           {"criteria": {"c1": 1, "c2": 3}, "score": 5, "feedback": "ok"}, question)
    raises(ValidationError, validate_grading,
           {"criteria": {"c1": 3, "c2": 2}, "score": 5, "feedback": "ok"}, question)
    raises(ValidationError, validate_grading,
           {"criteria": {"c1": 1, "c2": 3}, "score": 4, "feedback": "1\n2\n3\n4\n5"}, question)
    raises(ValidationError, validate_grading,
           {"criteria": {"c1": 1, "c2": 3}, "score": 4, "feedback": "1\n\n2\n3\n4"}, question)
    raises(ValidationError, validate_grading,
           {"criteria": {"c1": 1}, "score": 1, "feedback": "ok"}, question)
    raises(ValidationError, validate_grading,
           {"criteria": {"c1": 1, "c2": 3, "c3": 0}, "score": 4, "feedback": "ok"}, question)
    raises(ValidationError, validate_grading,
           {"criteria": {"c1": -1, "c2": 3}, "score": 2, "feedback": "ok"}, question)
    raises(ValidationError, validate_grading,
           {"criteria": {"c1": True, "c2": 3}, "score": 4, "feedback": "ok"}, question)
    raises(ValidationError, validate_grading,
           {"criteria": {"c1": 1, "c2": 3}, "score": True, "feedback": "ok"}, question)
    raises(ValidationError, validate_grading,
           {"criteria": {"c1": 1, "c2": 3}, "score": 4, "feedback": None}, question)
    mc_question = Question("m1", "mc", "Prompt", options=["A", "B"], answer_index=0)
    raises(ValidationError, validate_grading, valid, mc_question)


def make_runner_test():
    return Test("exam-1", "fuvest", [
        Question(
            "q1", "mc", "First", options=["A", "B", "C", "D", "E"],
            answer_index=2, source_block={"id": "blk1", "version": 3},
        ),
        Question(
            "q2", "essay", "Second",
            rubric=[{"id": "c1", "points": 2}, {"id": "c2", "points": 3}],
            max_points=5, source_block={"id": "blk2", "version": 1},
        ),
        Question(
            "q3", "mc", "Third", options=["A", "B", "C", "D", "E"],
            answer_index=0,
        ),
    ])


def fill_runner(runner, essay_text):
    runner.select_option("q1", 1)
    runner.set_essay("q2", essay_text)
    runner.select_option("q3", 4)
    runner.next_question()
    runner.next_question()


def test_runner_navigation_views_and_no_fake_limits():
    test = make_runner_test()
    runner = Runner(test, source_versions={"blk1": 3, "blk2": 2})
    assert runner.current_index == 0 and runner.current_id == "q1"
    assert runner.submitted is False

    view = runner.question_view()
    assert "answer_key" not in view
    assert "source_block" not in view
    assert view["options"] == ["A", "B", "C", "D", "E"]
    assert view["answer"] is None
    view["options"].append("Z")
    assert test.questions[0].options == ["A", "B", "C", "D", "E"]

    assert runner.previous_question() is False
    assert runner.select_option("q1", 1) is None
    assert runner.question_view("q1")["answer"] == 1
    raises(ValidationError, runner.select_option, "q1", True)
    raises(ValidationError, runner.select_option, "q1", 5)
    raises(ValidationError, runner.select_option, "q2", 0)
    raises(ValidationError, runner.select_option, "missing", 0)

    assert runner.next_question() is True
    assert runner.current_id == "q2"
    essay_view = runner.question_view()
    assert "source_block" not in essay_view
    assert "answer_key" not in essay_view
    assert essay_view["rubric"] == test.questions[1].rubric
    essay_view["rubric"][0]["points"] = 999
    assert test.questions[1].rubric[0]["points"] == 2
    assert essay_view["answer"] == ""

    long_text = "x" * 5000
    assert runner.set_essay("q2", long_text) is None
    stats = runner.essay_stats("q2")
    assert stats == {
        "length": 5000,
        "min_chars": GUIDES["fuvest"]["essay_length_hint"][0],
        "max_chars": GUIDES["fuvest"]["essay_length_hint"][1],
    }
    assert runner.question_view("q2")["answer"] == long_text
    raises(ValidationError, runner.set_essay, "q1", "nope")
    raises(ValidationError, runner.set_essay, "q2", 123)
    raises(ValidationError, runner.essay_stats, "q1")

    assert runner.next_question() is True
    assert runner.current_id == "q3"
    assert runner.next_question() is False
    assert runner.question_view()["is_last"] is True
    assert runner.select_option("q3", 4) is None
    assert runner.set_essay("q2", long_text) is None
    assert runner.previous_question() is True
    assert runner.current_id == "q2"
    assert runner.question_view("q1")["answer"] == 1
    assert runner.question_view("q2")["answer"] == long_text


def test_submission_requirements_results_and_source_staleness():
    test = make_runner_test()
    grades = {
        "q2": {
            "criteria": {"c1": 2, "c2": 1},
            "score": 3,
            "feedback": "good",
        }
    }
    runner = Runner(test, source_versions={"blk1": 3, "blk2": 2}, gradings=grades)
    raises(ValidationError, runner.export)
    raises(ValidationError, runner.contest, "q2", "unfair")

    runner.select_option("q1", 1)
    runner.next_question()
    raises(ValidationError, runner.submit)
    runner.set_essay("q2", "essay answer")
    runner.next_question()
    raises(ValidationError, runner.submit)
    runner.select_option("q3", 4)
    assert runner.can_submit() is True
    runner.previous_question()
    assert runner.can_submit() is False
    runner.next_question()
    assert runner.can_submit() is True

    runner.submit()
    assert runner.submitted is True
    raises(ValidationError, runner.submit)
    raises(ValidationError, runner.select_option, "q1", 0)
    raises(ValidationError, runner.set_essay, "q2", "changed")

    export = runner.export()
    assert export["test_id"] == "exam-1"
    assert export["exam"] == "fuvest"
    results = export["results"]
    assert [r["question_id"] for r in results] == ["q1", "q2", "q3"]
    assert results[0]["answer"] == 1
    assert results[0]["answer_key"] == 2
    assert results[0]["source_block"] == {
        "id": "blk1", "version": 3, "current_version": 3, "stale": False,
    }
    assert results[1]["answer"] == "essay answer"
    assert "answer_key" not in results[1]
    assert results[1]["source_block"] == {
        "id": "blk2", "version": 1, "current_version": 2, "stale": True,
    }
    assert results[2]["answer"] == 4
    assert results[2]["answer_key"] == 0
    assert results[2]["source_block"] is None

    post_view = runner.question_view("q1")
    assert "answer_key" not in post_view
    assert post_view["source_block"]["stale"] is False
    assert runner.question_view("q2")["source_block"]["stale"] is True
    assert runner.question_view("q3")["source_block"] is None

    export["results"][0]["answer"] = 99
    assert runner.export()["results"][0]["answer"] == 1
    assert json.loads(json.dumps(runner.export()))["exam"] == "fuvest"


def test_contest_validation_snapshots_and_export():
    test = make_runner_test()
    grade = {"criteria": {"c1": 2, "c2": 1}, "score": 3, "feedback": "good"}
    grades = {"q2": grade}
    runner = Runner(test, source_versions={"blk2": 5}, gradings=grades)
    fill_runner(runner, "essay answer")
    runner.submit()
    grade["score"] = 5
    grade["criteria"]["c1"] = 0

    raises(ValidationError, runner.contest, "q1", "not an essay")
    raises(ValidationError, runner.contest, "missing", "reason")
    raises(ValidationError, runner.contest, "q2", "   ")

    snapshot = runner.contest("q2", "  please review  ")
    assert snapshot["question_id"] == "q2"
    assert snapshot["reason"] == "please review"
    assert snapshot["answer"] == "essay answer"
    assert snapshot["rubric"] == [{"id": "c1", "points": 2}, {"id": "c2", "points": 3}]
    assert snapshot["grading"] == {
        "criteria": {"c1": 2, "c2": 1},
        "score": 3,
        "feedback": "good",
    }
    assert snapshot["source_block"] == {
        "id": "blk2", "version": 1, "current_version": 5, "stale": True,
    }

    snapshot["grading"]["criteria"]["c1"] = 0
    snapshot["rubric"][0]["points"] = 0
    test.questions[1].rubric[0]["points"] = 99
    stored = runner.contests()
    assert len(stored) == 1
    assert stored[0]["grading"]["criteria"]["c1"] == 2
    assert stored[0]["rubric"][0]["points"] == 2
    raises(ValidationError, runner.contest, "q2", "second attempt")

    exported = runner.export()
    assert exported["contests"][0]["reason"] == "please review"
    exported["contests"][0]["answer"] = "mutated"
    assert runner.export()["contests"][0]["answer"] == "essay answer"


def test_contest_rejects_invalid_grading_and_orders_by_question():
    test = make_runner_test()
    bad_grade = {
        "criteria": {"c1": 1, "c2": 1},
        "score": 5,
        "feedback": "ok",
    }
    runner = Runner(test, gradings={"q2": bad_grade})
    fill_runner(runner, "essay answer")
    runner.submit()
    raises(ValidationError, runner.contest, "q2", "bad grade")

    rubric = [{"id": "a", "points": 5}]
    two_essays = Test("exam-2", "unicamp", [
        Question("e1", "essay", "One", rubric=rubric, max_points=5),
        Question("e2", "essay", "Two", rubric=copy.deepcopy(rubric), max_points=5),
    ])
    gradings = {
        "e1": {"criteria": {"a": 4}, "score": 4, "feedback": "ok"},
        "e2": {"criteria": {"a": 5}, "score": 5, "feedback": "ok"},
    }
    second = Runner(two_essays, gradings=gradings)
    second.set_essay("e1", "first answer")
    second.set_essay("e2", "second answer")
    second.next_question()
    second.submit()
    second.contest("e2", "second")
    second.contest("e1", "first")
    assert [c["question_id"] for c in second.contests()] == ["e1", "e2"]


def test_runner_constructor_rejects_bad_test_and_source_version_defaults():
    raises(ValidationError, Runner, Test("x", "unknown", []))
    duplicate = Test("x", "fuvest", [
        Question("q", "mc", "A", options=["A"], answer_index=0),
        Question("q", "mc", "B", options=["A"], answer_index=0),
    ])
    raises(ValidationError, Runner, duplicate)

    test = make_runner_test()
    runner = Runner(test, source_versions={})
    fill_runner(runner, "essay answer")
    runner.submit()
    results = runner.export()["results"]
    assert results[0]["source_block"]["current_version"] is None
    assert results[0]["source_block"]["stale"] is True
    assert results[1]["source_block"]["stale"] is True
    assert results[2]["source_block"] is None


def main():
    tests = [
        value for name, value in sorted(globals().items())
        if name.startswith("test_") and callable(value)
    ]
    for fn in tests:
        fn()


if __name__ == "__main__":
    main()
