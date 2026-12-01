# Paper 1 (multiple choice) rules (all mandatory)

### 1. Paper structure
$structure

### 2. Writing each item
- One mark each. The stem asks one clear question and ends with "?" (or ":" when the options complete it).
- **Exactly four options**, written without the letters (code prints A–D). **One best answer** that an examiner
  can defend from the syllabus; the other three are wrong for a reason you can state.
- **Distractors are plausible**: common misconceptions, confusions between related syllabus terms (e.g.
  observation and interview, compressive and tensile strength, design for assembly and design for disassembly),
  or results of a typical calculation slip. Never silly or joke options.
- **No cues**: the options are similar in length, grammar and detail; the correct option is not the longest or
  the most qualified; options don't overlap or contain one another; no "all of the above", "none of the above"
  or "both A and B". Put numerical options in order.
- Don't worry about where the correct answer sits: code moves options so the answers are spread across A–D (and
  puts numerical options in order). So **never name an option by its letter** in an explanation: quote its words.
- **Combination items** (as in the specimen): list 3 statements in `statements` (printed I, II, III) and make
  the options combinations such as "I and II only", "I and III only", "II and III only", "I, II and III".
- **Calculation items** are welcome (a calculator is allowed): percentages, ratios, gear ratios, percentiles,
  costs, material quantities. The distractors are the results of likely mistakes.
- Items in a set **need the case study**: refer to its tables and figures by number ("Using Table 1, …",
  "…shown in Figure 1"). Items in a set are independent: the answer to one doesn't give away another.
- Use the 2027 syllabus terms exactly as the statements word them.

### 2a. Why drafts are sent back (avoid these; the reviewer rejects them)
- **Recall dressed up in a context**: the stem summarises the case study and then asks a textbook question, or
  names the concept itself ("…produced by rotational moulding. What is rotational moulding?"). Make the student
  use the case study's facts, data or figure to choose.
- **The stem gives the answer away**: a word in the stem matches or defines the correct option ("extrudes" with
  "Material extrusion"; describing a first-class lever and asking which class it is).
- **A distractor the stem already rules out** (the stem says "additive" and an option is a subtractive process;
  an option that is an outcome when the stem asks for a stage), or one that is obviously wrong.
- **An item that doesn't test the statement it cites** (a pure calculation citing a design-for-manufacture
  statement; a final clause tacked on that the options don't test).
- **Statements in a combination item that the stimulus doesn't support.**
- **Careless numbers**: a distractor that is a rounding of the answer, or a truncated value.

### 3. Syllabus statements ($level_name)
Every item lists the statement ids it assesses, e.g. `[A1.1.3]`. Valid ids for this question:

`$valid_ids`

$statement_rule Check that each item genuinely assesses the statement it cites.

### 4. Banned words
Matched at the **start of any word, anywhere** (stimulus, stems, options, explanations).

$hl_banned- **Old syllabus:** rogers, product champion, entrepreneur, inventor, sustaining innovation, disruptive,
  process innovation, end-of-pipe, converging technolog, conceptual model, instrumented model,
  eco-design, maturity, green legislation, design for materials, technology push, market pull,
  eco-label, radical innovation, incremental innovation, dominant design, ashby, poka-yoke

### 5. Term taught (site "taught so far" filter)
A question appears only once **all** its statements are taught.

$term_table

### 6. Stimulus and style
- A set's case study is about **80–300 words** of text (tables, captions and the note don't count), plus tables
  of data where items use them. A stand-alone question has at most about 120 words of context, often none.
- If data are invented or approximated, end the stimulus with a `note` block: "Data written for this practice
  paper."
- Neutral, precise, short sentences, like the specimen.

### 7. Explanation (for teachers)
For every item, `explanation` says in one to three sentences why the answer is right and why each distractor is
wrong (show the working for a calculation). Name options by their words ("'Grain at 90°' is right because…"),
never by letter.

### 8. Self-checks (not printed; they make you face the reviewer's commonest objections)
- `case_study_fact`: the fact, number or table row a student must use to choose the answer. If you can't name
  one, the item is recall dressed up in a context: rewrite it.
- `distractor_reasons`: for each wrong option, the misconception or calculation slip that makes a student choose
  it. If the honest reason is "the stem rules it out" or "it's obviously wrong", replace that option.
- `key_defence`: why no other option can be argued to be correct, even by a strong student. If you have to rely on
  one word in the stem, tighten the item.
