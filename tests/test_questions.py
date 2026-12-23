"""Claude's questions to the owner (D-061): the question-set format, `cad questions`, and how
`cad status` and `cad changelog` show them; docs/questions.md's example is valid."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import pytest

from cadlib import overview, questions
from cadlib.cli import main
from cadlib.project import ProjectError, new_project

ROOT = Path(__file__).resolve().parents[1]
NOW = dt.datetime(2026, 12, 22, 21, 40)

DRAFT = """\
summary: Socket size before the first model
intro: One measurement fixes the clamp fit.
questions:
  - id: socket_d
    type: measure
    text: Outer diameter of the large cylinder
    detail: Calipers across the smooth part.
    image: output/scratch/marked.png
    estimate: 27
    min: 15
    max: 45
  - id: mount
    type: choice
    text: How should it hold the socket?
    options:
      - label: Spring fingers
        detail: Snap on.
      - label: Screw collar
    recommended: Spring fingers
  - id: cable
    type: text
    text: Where should the cable leave?
"""


@pytest.fixture
def project(workspace: Path):
    proj = new_project("star", purpose="A lamp star").project
    scratch = proj.output_dir / "scratch"
    scratch.mkdir(parents=True)
    from PIL import Image

    Image.new("RGB", (40, 30), "red").save(scratch / "marked.png")
    (scratch / "q.yaml").write_text(DRAFT)
    return proj


def _add(project) -> questions.QuestionFile:
    return questions.add(project, project.output_dir / "scratch" / "q.yaml", now=NOW)


def test_add_writes_an_open_set_and_keeps_its_image(project):
    qf = _add(project)
    assert (
        qf.path
        == project.dir / "questions" / "2026-12-22T2140-socket-size-before-the-first-model.yaml"
    )
    data = questions.parse(qf.path).data
    assert data.status == "open" and data.created == NOW and data.run is None
    socket = data.questions[0]
    assert socket.unit == "mm" and socket.estimate == 27 and socket.answer is None
    # the marked image is copied next to the set: output/ may be cleaned
    assert socket.image == f"questions/{qf.path.stem}/socket_d.png"
    assert (project.dir / socket.image).is_file()
    text = qf.path.read_text()
    assert "answer:" in text and "other:" not in text  # defaults left out, answer slots shown


def test_a_set_names_saved_photo_measurements(project):
    """`measurements:` lists `cad photo --save` records for the owner to check (D-063)."""
    draft = project.output_dir / "scratch" / "q.yaml"
    draft.write_text(DRAFT.replace("questions:\n", "measurements: [socket]\nquestions:\n", 1))
    with pytest.raises(ProjectError, match="measurement 'socket' not found"):
        _add(project)
    (project.dir / "measurements").mkdir()
    (project.dir / "measurements" / "socket.yaml").write_text("name: socket\n")
    draft.write_text(
        DRAFT.replace("questions:\n", "measurements: [measurements/socket.yaml]\nquestions:\n", 1)
    )
    qf = _add(project)
    assert questions.parse(qf.path).data.measurements == ["socket"]
    assert "measurements:\n- socket" in qf.path.read_text()
    assert "photo measurements shown: socket" in "\n".join(questions.set_text(qf, False))


def test_a_set_without_measurements_leaves_the_key_out(project):
    assert "measurements" not in _add(project).path.read_text()


def test_an_open_set_blocks_a_second_one(project):
    _add(project)
    with pytest.raises(ProjectError, match="still open"):
        _add(project)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ("    recommended: Spring fingers\n", "    recommended: Glue\n"),
        ("      - label: Screw collar\n", ""),
        ("    estimate: 27\n", "    estimate: 27\n    colour: red\n"),
        ("    min: 15\n    max: 45\n", "    min: 50\n    max: 45\n"),
        ("    type: text\n", "    type: text\n    unit: mm\n"),
        ("  - id: cable\n", "  - id: socket_d\n"),
        ("  - id: cable\n", "  - id: Cable\n"),
        ("    image: output/scratch/marked.png\n", "    image: output/scratch/none.png\n"),
    ],
)
def test_add_rejects_a_bad_draft(project, change, message):
    draft = project.output_dir / "scratch" / "q.yaml"
    draft.write_text(DRAFT.replace(change, message))
    with pytest.raises(ProjectError):
        questions.add(project, draft, now=NOW)
    assert not list(project.dir.glob("questions/*.yaml"))


def test_answer_validates_logs_and_done(project):
    qf = _add(project)
    with pytest.raises(ProjectError, match="no answer for cable"):
        questions.answer(project, qf.name, {"socket_d": "27,4", "mount": "Spring fingers"})
    with pytest.raises(ProjectError, match="not a number"):
        questions.answer(project, qf.name, {"socket_d": "big", "mount": "x", "cable": "top"})
    with pytest.raises(ProjectError, match="no question nope"):
        questions.answer(project, qf.name, {"nope": 1})
    before = (project.dir / "requirements.md").read_text()
    done = questions.answer(
        project,
        qf.name[:16],  # a unique prefix
        {"socket_d": "27,4 mm", "mount": "My own clamp"},  # "other" is allowed by default
        {"cable": "it leaves at the top"},  # a remark counts as an answer
        "measured with calipers",
        now=NOW,
    )
    data = done.data
    assert data.status == "answered" and data.answered == NOW
    assert [q.answer for q in data.questions] == [27.4, "My own clamp", None]
    log = (project.dir / "requirements.md").read_text()
    assert log.startswith(before.rstrip("\n"))  # append-only
    assert f"## 2026-12-22 — answers questions/{qf.name}" in log
    assert "- Outer diameter of the large cylinder → 27.4 mm" in log
    assert "- Where should the cable leave? → — (it leaves at the top)" in log
    assert "> measured with calipers" in log

    status = overview.text(overview.overview(project))
    assert "questions ANSWERED by the owner" in status and "→ 27.4 mm" in status

    marked = questions.mark_done(project, qf.name, "socket 27.4 mm → bore 27.5 mm")
    assert marked.data.status == "done" and marked.data.iteration == 1
    assert "ANSWERED" not in overview.text(overview.overview(project))
    with pytest.raises(ProjectError, match="done already"):
        questions.answer(project, qf.name, {"socket_d": 1, "mount": "x", "cable": "y"})


def test_choice_without_other_and_multiple(project):
    draft = project.output_dir / "scratch" / "q.yaml"
    draft.write_text(
        DRAFT.replace("    recommended: Spring fingers\n", "    other: false\n    multiple: true\n")
    )
    qf = questions.add(project, draft, now=NOW)
    with pytest.raises(ProjectError, match="not one of the options"):
        questions.answer(project, qf.name, {"socket_d": 27, "mount": "Glue", "cable": "top"})
    done = questions.answer(
        project, qf.name, {"socket_d": 27, "mount": "Spring fingers|Screw collar", "cable": "top"}
    )
    assert done.data.questions[1].answer == ["Spring fingers", "Screw collar"]


def test_status_says_open_sets_wait_and_headless_runs(project, monkeypatch):
    _add(project)
    text = overview.text(overview.overview(project))
    assert "questions waiting for the owner" in text
    assert "socket_d (measure) Outer diameter of the large cylinder [estimate 27 mm]" in text
    assert "headless" not in text
    monkeypatch.setenv("CAD_RUN_ID", "20261222T214000-abcd")
    assert "headless web UI run 20261222T214000-abcd" in overview.text(overview.overview(project))


def test_cli_add_answer_list_done(project, capsys, monkeypatch):
    monkeypatch.setenv("CAD_RUN_ID", "20261222T214000-abcd")
    draft = str(project.output_dir / "scratch" / "q.yaml")
    assert main(["questions", "add", "star", draft]) == 0
    out = capsys.readouterr().out
    assert "Headless web UI run" in out and "Stop here" in out
    [qf] = questions.list_sets(project)
    assert qf.data.run == "20261222T214000-abcd"
    assert main(["questions", "add", "star", draft]) == 2  # still open
    assert "still open" in capsys.readouterr().err
    args = ["questions", "answer", "star", qf.name, "--set", "socket_d=27.4"]
    args += ["--set", "mount=Spring fingers", "--comment", "cable=top", "--note", "ok"]
    assert main(args) == 0
    assert "→ 27.4 mm" in capsys.readouterr().out
    assert main(["questions", "list", "star"]) == 0
    assert "[answered]" in capsys.readouterr().out
    assert main(["questions", "done", "star", qf.name, "--result", "used"]) == 0
    assert main(["questions", "list", "star"]) == 0
    assert "no open or answered question sets" in capsys.readouterr().out
    assert main(["questions", "list", "star", "--all"]) == 0
    assert "→ iter 1: used" in capsys.readouterr().out


def test_changelog_lists_the_sets_used(project):
    from cadlib import changelog

    qf = _add(project)
    questions.answer(project, qf.name, {"socket_d": 27, "mount": "Spring fingers", "cable": "top"})
    questions.mark_done(project, qf.name, "used")
    entry = changelog.add_entry(project, "First model", [], force=True, format_code=False)
    assert f"Answers used: `questions/{qf.name}`" in entry.text


def test_docs_example_is_a_valid_draft(project):
    text = (ROOT / "docs" / "questions.md").read_text()
    example = re.search(r"```yaml\n(.*?)```", text, re.DOTALL).group(1)
    draft = project.output_dir / "scratch" / "docs.yaml"
    from PIL import Image

    photos = project.output_dir / "scratch" / "photos"
    photos.mkdir()
    Image.new("RGB", (8, 8)).save(photos / "PXL_1234-marked.png")
    (project.dir / "measurements").mkdir()
    (project.dir / "measurements" / "socket-length.yaml").write_text("name: socket-length\n")
    draft.write_text(example)
    qf = questions.add(project, draft, now=NOW)
    assert [q.type for q in qf.data.questions] == ["measure", "choice", "text"]
