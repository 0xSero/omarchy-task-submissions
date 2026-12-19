"""The argument grammar of Omarchy's omarchy-notification-send, and what it refuses.

parse(argv) returns (note, error): note holds the headline, description,
options, flags, the click command (--exec) and the buttons (--action, with the
--with arguments appended), or error is the message the real command prints
before exiting 1.
"""

import re

VALUED = {"-g": "glyph", "--glyph": "glyph", "-u": "urgency", "--urgency": "urgency", "--app-name": "app",
          "-i": "icon", "--icon": "icon", "--image": "image", "--body-text": "body-text", "-r": "replace",
          "--replace-id": "replace", "-t": "expire", "--expire-time": "expire"}
FLAGS = {"-p": "print-id", "--print-id": "print-id", "--transient": "transient", "--sticky": "sticky"}
KNOWN = set(VALUED) | set(FLAGS) | {"--exec", "--action"}


class Refused(Exception):
    pass


def option(argv, i, note):
    """Consume one option at argv[i] the way parse_omarchy_option does; return how many words, or 0."""
    word = argv[i]
    if word in FLAGS:
        note["flags"].add(FLAGS[word])
        return 1
    name, eq, value = word.partition("=") if word.startswith("--") and "=" in word[2:] else (word, "", None)
    if name not in VALUED:
        return 0
    if not eq:
        if i + 1 >= len(argv):
            raise Refused(f"Missing value for {name}")
        value = argv[i + 1]
    key = VALUED[name]
    if key == "replace" and not re.fullmatch(r"[0-9]+", value):
        raise Refused(f"Invalid {name} value (numeric id expected): {value}")
    if key == "expire" and not re.fullmatch(r"-?[0-9]+", value):
        raise Refused(f"Invalid {name} value (milliseconds expected): {value}")
    note["options"][key] = value
    if key == "body-text":
        note["description"] = value
    return 1 if eq else 2


def parse(argv):
    note = {"options": {}, "flags": set(), "headline": None, "description": None, "exec": None, "actions": []}
    try:
        i = 0
        while i < len(argv):
            used = option(argv, i, note)
            if not used:
                break
            i += used
        if i >= len(argv):
            raise Refused("Usage: omarchy-notification-send [options] <headline> [description]")
        note["headline"] = argv[i]
        i += 1
        if "body-text" not in note["options"] and i < len(argv) and argv[i] not in KNOWN \
                and not re.match(r"--(glyph|urgency|app-name|icon|expire-time|image|body-text|replace-id)=", argv[i]):
            note["description"] = argv[i]
            i += 1
        labels, words_of, with_args, exec_present = [], [], [], False
        while i < len(argv):
            word = argv[i]
            if word == "--exec":
                note["exec"] = argv[i + 1:]
                exec_present = True
                break
            if word == "--action":
                if len(argv) - i - 1 < 2 or not argv[i + 1] or not argv[i + 2]:
                    raise Refused("--action needs a label and a command: --action <label> <program> [words...]")
                label, j, words = argv[i + 1], i + 2, []
                while j < len(argv) and argv[j] not in ("--action", "--with", "--exec"):
                    words.append(argv[j])
                    j += 1
                if len(words) == 1 and re.search(r"\s", words[0]):
                    raise Refused("--action takes the command as separate words, not one quoted string.")
                labels.append(label)
                words_of.append(words)
                i = j
                continue
            if word == "--with":
                with_args = argv[i + 1:]
                break
            used = option(argv, i, note)
            if not used:
                raise Refused(f"Unknown option: {word}")
            i += used
        if note["options"].get("urgency", "normal") not in ("low", "normal", "critical"):
            raise Refused(f"Unknown urgency: {note['options']['urgency']} (use low, normal, or critical)")
        if exec_present:
            if not note["exec"] or not note["exec"][0]:
                raise Refused("--exec needs a command: --exec <program> [args...]")
            if len(note["exec"]) == 1 and re.search(r"\s", note["exec"][0]):
                raise Refused("--exec takes the command as separate words, not one quoted string.")
        if labels:
            if exec_present:
                raise Refused("--exec and --action cannot be combined: the card click runs the first action.")
            if len(labels) > 3:
                raise Refused("A notification takes at most 3 actions.")
            note["actions"] = [(label, words + with_args) for label, words in zip(labels, words_of)]
            # The card click runs the first action.
            note["exec"] = note["actions"][0][1]
        elif with_args:
            raise Refused("--with gives arguments to --action; it needs at least one --action before it.")
    except Refused as refused:
        return None, str(refused)
    return note, None
