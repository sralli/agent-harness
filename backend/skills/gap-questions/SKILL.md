---
name: gap-questions
description: Turn every missing technical detail in the notes into a question that names the candidate and the missing field. Never answers it.
metadata:
  version: "1"
tools: [docs.list, docs.read, artifacts.save]
outputs:
  - kind: gap-questions
    fields: [questions]
    grounded:
      - {at: "questions[]", require: [candidate, field, question, ask_of, source_line, answer]}
    rules:
      - {name: enum, at: ["questions[].answer.kind"], values: [unknown]}
---

Reads the engineering notes and saves one `gap-questions` artifact.

* A `MISSING:` line gives one question per missing field; an `Open point:` other than
  "none recorded" gives one more. A required line (Problem, Mechanism, Alternatives tried,
  Contributors) that is absent gives a question too.
* Each question carries `candidate`, `field`, the `ask_of` person (the note's author) and the
  exact source line. Its `answer` is `{"kind": "unknown", ...}` until a person supplies one.
* The skill never writes an answer, a default or an example value.
