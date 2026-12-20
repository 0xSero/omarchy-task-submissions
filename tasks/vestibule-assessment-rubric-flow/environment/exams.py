"""Curated exam format guides used by generation and the student runner."""
from __future__ import annotations

GUIDES = {
    "enem": {
        "mc_alternatives": 5,
        "essay_max_points": 10,
        "essay_length_hint": [600, 1200],
    },
    "fuvest": {
        "mc_alternatives": 5,
        "essay_max_points": 5,
        "essay_length_hint": [500, 1000],
    },
    "unicamp": {
        "mc_alternatives": 4,
        "essay_max_points": 4,
        "essay_length_hint": [400, 800],
    },
}
