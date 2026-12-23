# Questions to the owner (D-061)

Claude asks the owner only what it cannot find out itself and what changes the design. The
questions are a file, `projects/<slug>/questions/<YYYY-MM-DDTHHMM>-<slug>.yaml`, so the web
UI, the VS Code chat and later runs see the same thing. The web UI shows an open set as a
form (it opens by itself): a number field per measurement, the options of a decision, a text
field otherwise, and a button that saves the answers and starts the next run.

## When to ask

First get every value yourself (skills `cad-new` and `cad-apply`, "Gather the facts"):
the owner's words, `input/notes.md`, reference files (`cad ref`), photos (`cad photo`, scaled
by a known length), the web (datasheets, standards, product pages). Then ask about what is
still open **and** matters:

| situation | do |
|---|---|
| a value decides whether the part fits or works, and your best estimate could be off by more than the fit's clearance | ask to **measure** it (give your estimate) |
| several values come from one photo | ask for **one** reference length on it; derive the others from the photo |
| a decision only the owner can make, and the options give different parts (mounting, which side opens, looks) | ask to **decide**, with your recommendation |
| a design choice you can make (wall, fillet, screw size, clearance, orientation) | decide it yourself; no question |
| low impact, or easy to correct after a test print | assume it: a `source: claude` requirement says so |

Ask once per run, all questions in one set, usually 1–5 (at most 10). No question whose
answer you would not use.

## How to ask

1. Write a draft, e.g. `projects/<slug>/output/scratch/questions.yaml` (Write tool):

```yaml
summary: Socket size before the first model        # one line: the form's title
intro: >-                                          # what you found already; what follows
  Scaled with your 27 mm diameter, the photo gives a 40 mm long cylinder and a 15 mm bulb.
  One measurement fixes the clamp fit; the rest follows from the photo.
measurements: [socket-length]                      # optional: `cad photo ... --save socket-length`
questions:
  - id: socket_d                                   # lowercase, unique in the set
    type: measure                                  # measure | choice | text
    text: Outer diameter of the large black cylinder
    detail: Calipers across the smooth part (yellow line), 5 mm below the rim. Sets the clamp fit.
    image: output/scratch/photos/PXL_1234-marked.png   # optional: project-relative
    unit: mm                                       # default mm
    estimate: 27                                   # your value: the owner can accept it
    min: 15                                        # optional plausible range: the form warns
    max: 45
  - id: mount
    type: choice
    text: How should the star hold the socket?
    options:
      - label: Spring fingers
        detail: Snap on without tools; four fingers grip the cylinder.
      - label: Screw collar
        detail: Holds tighter; needs a printed nut.
    recommended: Spring fingers                    # optional: one of the labels
    multiple: false                                # true: several options may be chosen
    other: true                                    # default true: a free-text answer is allowed
  - id: cable
    type: text
    text: Where should the cable leave the star?
```

2. `cad questions add <slug> <draft>` validates it (unknown fields, missing options and a
   `recommended` that is no option are errors), copies images from outside `input/` next to
   the set, and writes the open set. Fix what it reports and run it again.
3. **Headless web UI run** (`cad status` says so): stop. No build, no changelog; leave the
   requests pending. Reply with what you found and that you wait for the answers.
   **VS Code chat**: ask the same questions in the chat (AskUserQuestion for decisions, a
   short list for measurements) and wait; record the answers with
   `cad questions answer <slug> <file> --set socket_d=27.4 --set mount="Spring fingers"`
   (`--comment id=...` per question, `--note` for a general remark), or let the owner use
   the web form.

Write each question so the owner can answer it without the chat: what to measure and where,
with which tool, why it matters, and a marked photo when the place is not obvious
(`cad photo <slug> <image> --seg A=x1,y1,x2,y2` draws the distance; use the `-marked.png`).

When several sizes of a flat face are open and no photo shows that face with a known
rectangle, one photo can answer them all: ask (`type: text`, or as part of a measure
question's `detail`) for a photo of the part **lying on a sheet of A4 or letter paper**,
the whole sheet in the picture, taken from roughly above; then `cad photo --find-rect`,
`--plane ...=210 --rectify` and measure in mm. A ruler or caliper laid next to the part
(in the same plane) works too: two graduation marks far apart are the `--ref`.

**Show what you measured.** Every `cad photo ... --seg` draws a check image: the photo with
the rectangle corners, the reference and each point used, the rectified view with its grid,
and an enlarged close-up of every point. Save the values the model depends on with
`--save <name>` (`measurements/<name>.yaml` and `<name>.png`) and list them in the set's
`measurements`: the form shows the check images above the questions, so the owner can see
that each crosshair sits on the part and not on a shadow, a rounded corner or a reflection.
The web UI also lists every saved measurement under "Photo measurements".

## Using the answers

`cad status` prints answered sets in full ("questions ANSWERED by the owner"). Use the
answers (requirements with `source: user` for what the owner measured or decided), build,
then mark the set done with how the answers were used, with the requests:

    cad questions done <slug> <file> --result "socket 27.4 mm → clamp bore 27.5 mm; spring fingers"

`cad changelog` lists the sets used in the iteration. Answers are also logged in
`requirements.md` (append-only). An open set blocks a new one: add a forgotten question to
the open file, or mark an outdated set done ("superseded by ...").

## Fields

| field | set by | meaning |
|---|---|---|
| `status` | `cad questions` | `open` → `answered` (owner) → `done` (Claude) |
| `summary`, `intro` | Claude | title and context of the form |
| `measurements` | Claude | saved photo measurements (`measurements/<name>.yaml`) whose check images the form shows |
| `created`, `run` | `cad questions add` | time; the web UI run that asked |
| `questions[].answer` | owner | number (measure), option label or list (choice), text |
| `questions[].comment` | owner | remark, e.g. "cannot measure: glued in" (counts as answered) |
| `answered`, `comment` | owner | time; general remark |
| `iteration`, `result` | `cad questions done` | the changelog iteration that used the answers; how |
