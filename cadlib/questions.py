"""Claude's questions to the owner: `projects/<slug>/questions/<ts>-<slug>.yaml` (D-061).

When the photos, reference files, the web and the owner's words leave a value open that
decides whether the part fits or works, or a decision only the owner can make, Claude
writes one question set and stops; the web UI shows it as a form (a number field per
measurement, options for a decision, a text field otherwise), the owner answers there (or
in the chat), and the next run continues with the answers. Format: docs/questions.md.

    status: open | answered | done
    summary, intro, created, run          written by `cad questions add` from Claude's draft
    measurements: [<name>]                saved photo measurements to check (measurements/)
    questions: [{id, type, text, detail, image, unit, estimate, min, max,
                 options, multiple, other, recommended, answer, comment}]
    answered, comment                     written when the owner answers
    iteration, result                     written by `cad questions done`

Files on disk are the only state: the web UI, the chat and later runs read the same file.
Answers are also logged in requirements.md (the owner's words, append-only).
"""

from __future__ import annotations

import datetime as dt
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from cadlib.project import IMAGE_SUFFIXES, Project, ProjectError

MAX_QUESTIONS = 10
ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
NAME_SLUG_MAX = 40
INPUT_IMAGES = "input/images/"

QuestionType = Literal["measure", "choice", "text"]
Answer = float | str | list[str] | None


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Option(_Model):
    label: str = Field(min_length=1, max_length=160)
    detail: str = Field(default="", max_length=600)


class Question(_Model):
    id: str
    type: QuestionType
    text: str = Field(min_length=3, max_length=300)  # the question, one sentence
    detail: str = Field(default="", max_length=1200)  # how to measure, why it matters
    image: str | None = None  # project-relative: input/images/... or questions/<set>/...
    # measure
    unit: str | None = Field(default=None, max_length=12)
    estimate: float | None = None
    min: float | None = None
    max: float | None = None
    # choice
    options: list[Option] = Field(default_factory=list)
    multiple: bool = False
    other: bool = True  # also accept a free-text answer
    recommended: str | None = None
    # the owner's answer
    answer: Answer = None
    comment: str = Field(default="", max_length=2000)

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not ID_RE.match(value):
            raise ValueError("id: lowercase letters, digits, - or _, starting with a letter")
        return value

    @model_validator(mode="after")
    def _by_type(self) -> Question:
        measure_fields = {
            "unit": self.unit,
            "estimate": self.estimate,
            "min": self.min,
            "max": self.max,
        }
        if self.type == "measure":
            if self.options or self.recommended:
                raise ValueError(f"{self.id}: a measure question has no options")
            if self.unit is None:
                self.unit = "mm"
            if self.min is not None and self.max is not None and self.min > self.max:
                raise ValueError(f"{self.id}: min is larger than max")
            if self.answer is not None and not isinstance(self.answer, int | float):
                raise ValueError(f"{self.id}: the answer to a measure question is a number")
        else:
            set_fields = [k for k, v in measure_fields.items() if v is not None]
            if set_fields:
                raise ValueError(f"{self.id}: {', '.join(set_fields)} only for measure questions")
        if self.type == "choice":
            labels = [o.label for o in self.options]
            if len(labels) < 2:
                raise ValueError(f"{self.id}: a choice question needs at least two options")
            if len(set(labels)) != len(labels):
                raise ValueError(f"{self.id}: option labels must differ")
            if self.recommended is not None and self.recommended not in labels:
                raise ValueError(f"{self.id}: recommended must be one of the option labels")
            if self.answer is not None:
                chosen = self.answer if isinstance(self.answer, list) else [self.answer]
                if not self.multiple and len(chosen) > 1:
                    raise ValueError(f"{self.id}: only one option may be chosen")
                for value in chosen:
                    if not isinstance(value, str) or not value.strip():
                        raise ValueError(f"{self.id}: an answer is an option label or text")
                    if value not in labels and not self.other:
                        raise ValueError(f"{self.id}: {value!r} is not one of the options")
        elif self.options or self.recommended or self.multiple:
            raise ValueError(f"{self.id}: options only for choice questions")
        if self.type == "text" and self.answer is not None and not isinstance(self.answer, str):
            raise ValueError(f"{self.id}: the answer to a text question is text")
        return self

    @property
    def answered(self) -> bool:
        return self.answer not in (None, "", []) or bool(self.comment.strip())


class QuestionSet(_Model):
    status: Literal["open", "answered", "done"] = "open"
    summary: str = Field(min_length=3, max_length=160)
    intro: str = Field(default="", max_length=2000)  # what is known already, what happens next
    # saved photo measurements (`cad photo --save <name>`) the owner should check: their
    # check images show the points used; the form shows them above the questions (D-063)
    measurements: list[str] = Field(default_factory=list, max_length=MAX_QUESTIONS)
    created: dt.datetime | None = None
    run: str | None = None  # the web UI run that asked, if any
    answered: dt.datetime | None = None
    comment: str = Field(default="", max_length=4000)  # the owner's general remark
    iteration: int | None = None  # set when done: the changelog iteration that used them
    result: str = ""  # set when done: how the answers were used
    questions: list[Question] = Field(min_length=1, max_length=MAX_QUESTIONS)

    @model_validator(mode="after")
    def _unique_ids(self) -> QuestionSet:
        ids = [q.id for q in self.questions]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"question ids must be unique: {', '.join(dupes)}")
        return self


@dataclass
class QuestionFile:
    path: Path
    data: QuestionSet

    @property
    def name(self) -> str:
        return self.path.name

    def to_dict(self) -> dict[str, Any]:
        return {"file": self.name, **self.data.model_dump(mode="json")}


# --- files ----------------------------------------------------------------------------


def questions_dir(project: Project) -> Path:
    return project.dir / "questions"


def _yaml_load(path: Path) -> Any:
    from ruamel.yaml import YAML

    try:
        return YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ProjectError(f"{path}: {exc}") from exc
    except Exception as exc:
        raise ProjectError(f"{path}: not valid YAML: {exc}") from exc


def _validate(data: Any, where: Path) -> QuestionSet:
    if not isinstance(data, dict):
        raise ProjectError(f"{where}: a question set is a mapping (summary, intro, questions)")
    try:
        return QuestionSet.model_validate(data)
    except ValidationError as exc:
        errors = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg'].removeprefix('Value error, ')}"
            for e in exc.errors()
        )
        raise ProjectError(f"{where}: {errors}") from exc


def parse(path: Path) -> QuestionFile:
    return QuestionFile(path, _validate(_yaml_load(path), path))


QUESTION_DEFAULTS = {"detail": "", "image": None, "unit": None, "estimate": None, "min": None,
                     "max": None, "options": [], "multiple": False, "other": True,
                     "recommended": None, "comment": ""}  # fmt: skip


def render(data: QuestionSet) -> str:
    """The YAML text of a question set: fixed key order, empty optional fields left out."""
    import io

    from ruamel.yaml import YAML

    raw = data.model_dump(mode="json")
    if not raw["measurements"]:
        del raw["measurements"]
    questions = []
    for q in raw.pop("questions"):
        keep = {k: v for k, v in q.items() if k == "answer" or QUESTION_DEFAULTS.get(k, 0) != v}
        if q["type"] == "choice":
            keep["options"] = [
                {k: v for k, v in o.items() if not (k == "detail" and not v)} for o in q["options"]
            ]
        questions.append(keep)
    raw["questions"] = questions
    yaml = YAML()
    yaml.default_flow_style = False
    yaml.allow_unicode = True
    yaml.width = 100
    buf = io.StringIO()
    yaml.dump(raw, buf)
    head = "# Claude's questions to the owner (docs/questions.md). Answer them in the web UI.\n"
    return head + buf.getvalue()


def write(qf: QuestionFile) -> None:
    qf.path.write_text(render(qf.data), encoding="utf-8")


def list_sets(project: Project, status: str | None = None) -> list[QuestionFile]:
    """All question sets, oldest first by file name, optionally of one status."""
    folder = questions_dir(project)
    if not folder.is_dir():
        return []
    found = [parse(p) for p in sorted(folder.glob("*.yaml"))]
    return [q for q in found if status is None or q.data.status == status]


def find(project: Project, name: str) -> QuestionFile:
    folder = questions_dir(project)
    candidate = Path(name).name
    for path in (folder / candidate, folder / f"{candidate}.yaml"):
        if path.is_file():
            return parse(path)
    matches = sorted(folder.glob(f"{candidate}*.yaml")) if folder.is_dir() else []
    if len(matches) == 1:
        return parse(matches[0])
    if matches:
        raise ProjectError(
            f"{name!r} matches several question sets: {', '.join(m.name for m in matches)}"
        )
    raise ProjectError(f"no question set {name!r} in {folder}")


def _slugify(text: str) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if len(words) > NAME_SLUG_MAX:
        words = words[:NAME_SLUG_MAX].rsplit("-", 1)[0] or words[:NAME_SLUG_MAX]
    return words.strip("-") or "questions"


# --- add (Claude) ---------------------------------------------------------------------


def _image_source(project: Project, rel: str, draft: Path) -> Path:
    for base in (project.dir, draft.parent):
        path = (base / rel).resolve()
        if path.is_file():
            if project.dir.resolve() not in path.parents:
                raise ProjectError(f"image {rel!r} is outside the project")
            if path.suffix.lower() not in IMAGE_SUFFIXES:
                raise ProjectError(f"image {rel!r} is not an image file")
            return path
    raise ProjectError(f"image {rel!r} not found (give a path relative to the project folder)")


def add(
    project: Project,
    draft: Path,
    *,
    run: str | None = None,
    now: dt.datetime | None = None,
) -> QuestionFile:
    """Validate Claude's draft (summary, intro, questions) and write it as an open set.

    Images outside `input/` (marked photos in output/scratch/) are copied next to the set,
    `questions/<set>/<id>.png`, so they stay when output/ is cleaned. Never overwrites.
    """
    raw = _yaml_load(draft)
    data = _validate(raw, draft)
    if data.status != "open" or any(q.answer is not None for q in data.questions):
        raise ProjectError(f"{draft}: a new question set is open and has no answers yet")
    open_sets = list_sets(project, "open")
    if open_sets:
        raise ProjectError(
            f"{open_sets[0].name} is still open: wait for those answers (add questions to it by "
            "editing that file, or mark it done with `cad questions done`)"
        )
    from cadlib.photo import measurements_dir

    names = []
    for name in data.measurements:
        name = Path(name).stem  # "label", "label.yaml" or "measurements/label.yaml"
        if not (measurements_dir(project) / f"{name}.yaml").is_file():
            raise ProjectError(
                f"measurement {name!r} not found in measurements/ (save it first: "
                f"`cad photo <slug> <image> ... --seg ... --save {name}`)"
            )
        names.append(name)
    data.measurements = names
    now = (now or dt.datetime.now()).replace(microsecond=0)
    folder = questions_dir(project)
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{now.strftime('%Y-%m-%dT%H%M')}-{_slugify(data.summary)}"
    path, n = folder / f"{stem}.yaml", 2
    while path.exists():
        path, n = folder / f"{stem}-{n}.yaml", n + 1
    for q in data.questions:
        if not q.image:
            continue
        source = _image_source(project, q.image, draft)
        rel = source.relative_to(project.dir.resolve()).as_posix()
        if not rel.startswith(INPUT_IMAGES):
            target = folder / path.stem / f"{q.id}{source.suffix.lower()}"
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            rel = target.relative_to(project.dir).as_posix()
        q.image = rel
    data.created = now
    data.run = run
    qf = QuestionFile(path, data)
    write(qf)
    return qf


# --- answer (owner) -------------------------------------------------------------------


def coerce(question: Question, value: Any) -> Answer:
    """An answer from a form or the command line, in the question's type."""
    if value is None or value == "" or value == []:
        return None
    if question.type == "measure":
        if isinstance(value, bool):
            raise ProjectError(f"{question.id}: a measurement is a number")
        if isinstance(value, int | float):
            return float(value)
        text = str(value).strip().replace(",", ".")
        text = (
            re.sub(rf"\s*{re.escape(question.unit or '')}\s*$", "", text) if question.unit else text
        )
        try:
            return float(text)
        except ValueError as exc:
            raise ProjectError(f"{question.id}: {value!r} is not a number") from exc
    if question.type == "choice" and question.multiple:
        items = value if isinstance(value, list) else [v for v in str(value).split("|")]
        return [str(v).strip() for v in items if str(v).strip()] or None
    if isinstance(value, list):
        raise ProjectError(f"{question.id}: one answer expected")
    return str(value).strip() or None


def answer(
    project: Project,
    name: str,
    answers: dict[str, Any],
    comments: dict[str, str] | None = None,
    comment: str = "",
    *,
    now: dt.datetime | None = None,
    log: bool = True,
) -> QuestionFile:
    """Store the owner's answers (every question needs an answer or a comment), set the
    set to `answered` and log the answers in requirements.md."""
    qf = find(project, name)
    if qf.data.status == "done":
        raise ProjectError(f"{qf.name} is done already: its answers were used")
    known = {q.id for q in qf.data.questions}
    unknown = sorted((set(answers) | set(comments or {})) - known)
    if unknown:
        raise ProjectError(f"{qf.name}: no question {', '.join(unknown)}")
    for q in qf.data.questions:
        if q.id in answers:
            q.answer = coerce(q, answers[q.id])
        if comments and q.id in comments:
            q.comment = comments[q.id].strip()
    qf.data.comment = comment.strip() or qf.data.comment
    data = _validate(qf.data.model_dump(mode="json"), qf.path)  # type checks of the answers
    missing = [q.id for q in data.questions if not q.answered]
    if missing:
        raise ProjectError(
            f"{qf.name}: no answer for {', '.join(missing)} (an answer or a comment)"
        )
    data.status = "answered"
    data.answered = (now or dt.datetime.now()).replace(microsecond=0)
    qf = QuestionFile(qf.path, data)
    write(qf)
    if log:
        log_answers(project, qf, (now or dt.datetime.now()).date())
    return qf


def answer_text(q: Question) -> str:
    """'27.4 mm', 'Hook on the top point', or '—' — with the owner's comment."""
    if q.answer in (None, "", []):
        value = "—"
    elif q.type == "measure":
        value = f"{q.answer:g} {q.unit}".strip()
    elif isinstance(q.answer, list):
        value = "; ".join(q.answer)
    else:
        value = str(q.answer)
    if q.comment.strip():
        value += f" ({' '.join(q.comment.split())})"
    return value


def log_answers(project: Project, qf: QuestionFile, today: dt.date | None = None) -> None:
    """Append the answers to requirements.md under `## <date> — answers questions/<file>`."""
    path = project.dir / "requirements.md"
    old = path.read_text(encoding="utf-8") if path.is_file() else ""
    day = (today or dt.date.today()).isoformat()
    lines = [f"## {day} — answers questions/{qf.name}", ""]
    lines += [f"- {q.text} → {answer_text(q)}" for q in qf.data.questions]
    if qf.data.comment.strip():
        lines += ["", "> " + "\n> ".join(qf.data.comment.strip().splitlines())]
    block = "\n".join(lines) + "\n"
    path.write_text(old.rstrip("\n") + ("\n\n" if old.strip() else "") + block, encoding="utf-8")


# --- done (Claude) --------------------------------------------------------------------


def mark_done(
    project: Project, name: str, result: str, iteration: int | None = None
) -> QuestionFile:
    """An answered set whose answers are in the model: done, with how they were used."""
    from cadlib.changelog import next_iteration

    result = result.strip()
    if not result:
        raise ProjectError("marking a question set done needs a result summary")
    qf = find(project, name)
    qf.data.status = "done"
    qf.data.result = result
    qf.data.iteration = iteration if iteration is not None else next_iteration(project)
    write(qf)
    return qf


# --- text for `cad status` and `cad questions list` -----------------------------------


def question_text(q: Question, with_answer: bool) -> list[str]:
    head = f"{q.id} ({q.type}) {q.text}"
    extra = []
    if q.type == "measure" and q.estimate is not None:
        extra.append(f"estimate {q.estimate:g} {q.unit}")
    if q.type == "choice":
        extra.append("options: " + " | ".join(o.label for o in q.options))
    lines = [head + (f" [{'; '.join(extra)}]" if extra else "")]
    if with_answer:
        lines.append(f"    → {answer_text(q)}")
    return lines


def set_text(qf: QuestionFile, with_answers: bool) -> list[str]:
    d = qf.data
    lines = [f"{qf.name} [{d.status}] — {d.summary}"]
    if d.measurements:
        lines.append(f"  photo measurements shown: {', '.join(d.measurements)}")
    for q in d.questions:
        lines += [f"  {ln}" for ln in question_text(q, with_answers)]
    if with_answers and d.comment.strip():
        lines.append(f"  owner's comment: {' '.join(d.comment.split())}")
    if d.status == "done" and d.result:
        lines.append(f"  → iter {d.iteration}: {d.result}")
    return lines
