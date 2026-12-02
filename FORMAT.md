# Question format

Each question is a folder in `source/questions/`, named by its id, holding `question.yaml` and its figure files.

```yaml
id: hippo-roller                 # must match the folder name
title: Hippo Roller              # shown on the site
level: SL                        # SL or HL (an HL question may use HL-only statements and terms)
paper: 2
marks: 6                         # 6 or 10 (Paper 2 questions 1-7, at both levels)
difficulty: 2                    # 1 = foundation, 2 = standard, 3 = challenging
status: draft                    # draft -> reviewed -> published (or rejected; set from the website)
source:
  type: past-paper case study    # or: original
  reference: 26M.2.SL.TZ2.6
figure_rights: past-paper        # original or past-paper (past-paper figures stay off the public site)
stimulus:                        # blocks, in order
- text: Paragraph text. <b>bold</b>, <i>italic</i> and <super>3</super> are allowed.
- figure: hippo.png              # file in this folder
  caption: 'Figure 1: The 75-litre Hippo Roller drum'
  width_mm: 95
  credit: Copyright © 2026 Hippo Roller.
- table:
    caption: 'Table 1: Standing elbow height in mm'
    widths_mm: [50, 38, 38, 38]
    rows:
    - [User group, 5th percentile, 50th percentile, 95th percentile]
    - [Children aged 10, '780', '845', '910']
- bullets: [first point, second point]
- note: Small print, for example "Data written for this practice paper."
parts:
- label: a
  marks: 1
  command_term: State             # from the Command Terms sheet (or the specimen)
  syllabus: [A1.1.3, A1.1.6]      # statement ids from the strands workbook
  question: State the percentile …   # must begin with the command term (or "Using …, <term> …")
  answers:                        # each answer is one ✓ marking point
  - 5th percentile
  notes: Award [1] for … Do not accept …
  answer_space: {lines: 6}        # optional; see "Answer spaces" below (default: 2 dotted lines per mark)
```

**SL and HL.** SL questions may only cite SL statements and must avoid the HL-only words. HL questions are the
same shape (6 or 10 marks, parts at most [4]) but may cite HL-only statements and use those words; the build warns
if an HL question cites no HL-only statement. HL Paper 2 is 80 marks in 2 hours 30 minutes: five 6-mark and two
10-mark questions (SL or HL; the site makes at least three of them HL), then one design challenge.

## The HL design challenge (`type: design-challenge`)

The last 30 marks of HL Paper 2 (questions 8–10 in the IB specimen) follow one design scenario. It is one bank item
whose three numbered questions print as consecutive question numbers (for example 8, 9 and 10):

```yaml
id: market-stall-shade
title: Market stall shade canopy
level: HL                        # always HL
paper: 2
type: design-challenge
marks: 30                        # always 30: the three questions are worth 6, 6 and 18
difficulty: 2
status: draft
source: {type: original}
figure_rights: original
stimulus: [...]                  # the shared scenario, printed at the start of the first question
questions:
- heading: Product analysis
  stimulus: [...]                # optional: material for this question only
  parts:
  - label: ''                    # a question with one part leaves the label blank
    marks: 6
    command_term: Analyse
    question: Analyse the strengths and weaknesses of Product 1 and Product 2 …
    answer_space: {table: {columns: [Strengths, Weaknesses], rows: [Product 1, Product 2], height_mm: 34}}
    ...
- heading: Analyse the challenge
  parts: [ ... one 6-mark Construct part (a problem statement) ... ]
- heading: Specify, design and evaluate
  parts: [ ... (a) Construct [5] specification table, (b) Design [5] with answer_space {box_mm: 150},
           (c) Evaluate [8] ... ]
```

Challenge parts may be worth up to [8]. These command terms and marks (from the HL specimen) are allowed only in a
challenge: Construct [5–6], Analyse [6], Design [5], Evaluate [8]. `tests/fixtures/challenge.yaml` is a complete
example.

## Answer spaces

`answer_space` on a part replaces the dotted lines:
- `{lines: 12}`: that many dotted lines;
- `{box_mm: 150}`: an empty box that many millimetres tall, for a drawing (20–220);
- `{table: {columns: [Essential criteria, Desirable criteria], rows: [Function, Safety], height_mm: 18}}`: a grid
  to write in. `rows` (row labels) and `height_mm` (the height of each row, default 28) are optional.

**Numbering.** Figures and tables are numbered from 1 within each question (Figure 1, Table 1), because the
paper builder decides question numbers.

**Checks.** `python scripts/build_bank.py` refuses any question whose marks don't add up, whose command term is
not on the department list or doesn't match the wording, that cites a missing statement, or that uses
old-syllabus terms. It also refuses an SL question that cites an HL-only statement or uses HL-only terms, and a
design challenge without the 6 + 6 + 18 shape. Problems are listed in `build/data/review.json`.

**Fields added automatically** (leave them as they are):
- `source.generated_by`, `source.generated_on`, `source.model`, `source.target`: on questions written by Gemini
  (`scripts/generator/`). The site marks these questions "AI-written". `source.target.level` is set on HL ones.
- `source.photo`: on questions Gemini wrote from a product photo uploaded on the website. The photo is the
  question's `photo.jpg` (Figure 1); this value (part of the photo's fingerprint) groups questions written on the
  same photo, so a second one takes a different angle.
- `source.photo_id`: on questions written on a photo from the photo bank (Drive `photos/`, see README "Photo bank"):
  the photo's id in the catalogue. It counts how often each photo has been used. `source.photo_site` names where
  the photo came from (e.g. "Wikimedia Commons"), for the site's **Image source** filter.
- `review_history`: a list of decisions made with the website's Review buttons (date, who, status, reason).
  `status: rejected` questions are hidden on the site unless the Rejected filter is ticked; their reasons are
  shown to Gemini so it avoids the same problems.

## Paper 1: multiple choice (`type: multiple-choice`)

A Paper 1 question is one stand-alone item or a set of 2–10 items on one case study, each worth one mark:

```yaml
id: refillable-bottle-set
title: Refillable water bottle
level: SL                        # SL or HL
paper: 1
type: multiple-choice
marks: 5                         # = the number of items
difficulty: 2
status: draft
source: {type: original}
figure_rights: original
stimulus: [...]                  # the case study (needed for a set; optional for a stand-alone question)
items:
- label: a                       # a, b, c… in a set; '' for a stand-alone question
  stem: Which user-centred research method …?
  options: [Observation, Questionnaire, Literature review, Focus group]   # exactly 4, printed A–D
  answer: A
  syllabus: [A2.1.1]
  explanation: Why A is right and the others wrong (shown to teachers in the markscheme view)
- label: c
  stem: Which of the following are advantages of the refillable bottle for the school?
  statements: [fewer single-use bottles are thrown away, …]   # optional: printed I, II, III
  options: [I and II only, I and III only, II and III only, 'I, II and III']
  answer: A
  ...
```

The build refuses a multiple-choice question whose marks aren't its number of items, whose labels aren't a, b, c…
(or blank for one item), with anything other than 4 different options or an answer other than A–D, a set with no
stimulus, or (for SL) HL-only statements or words. `tests/fixtures/mcq_set.yaml` and `mcq_single.yaml` are complete
examples.
