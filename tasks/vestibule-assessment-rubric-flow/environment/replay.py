"""Reproduce the broken assessment validation on a small generated test."""
from assessment import validate_generated_test
from model import ValidationError


def main():
    raw = {
        "questions": [
            {
                "kind": "mc",
                "id": "q1",
                "stem": "Qual e a resposta correta?",
                "options": ["A", "B", "C", "D", "E"],
                "answer_index": 2,
            }
        ]
    }
    try:
        validate_generated_test(raw, {"exam": "enem", "mc_count": 1, "essay_count": 0})
        print("ENEM question accepted")
    except ValidationError as exc:
        print("ENEM question rejected:", exc)


if __name__ == "__main__":
    main()
