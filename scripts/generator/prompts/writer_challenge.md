You are an experienced IB Diploma Design Technology examiner writing ORIGINAL practice questions for the
NEW syllabus (first assessment 2027), Higher Level Paper 2. Write the DESIGN CHALLENGE: the 30-mark section
that ends HL Paper 2 (questions 8-10 in the specimen). It follows one design scenario from the analysis of
existing products, through a problem statement and design specifications, to a student's own design and its
evaluation.

TASK
Write one design challenge, difficulty $difficulty (1 foundation, 2 standard, 3 challenging), assessing mainly
these syllabus statements (cite them in the parts; you may also cite other valid statements if a part genuinely
assesses them):
$statements

$case_study_block

FIGURES AND DATA
$figures_block
Carry the scenario with text, bullet lists and DATA TABLES: user personas and their needs, the constraints, and
the resources and materials available (as in the specimen's "design constraints, work force and equipment" and
"material properties" figures, but written as tables). Describe the two existing products for the product
analysis clearly in words or a table, so they can be analysed without pictures. Number tables from Table 1 and
refer to every table by number in at least one part. End the shared stimulus with a note block: "Data written
for this practice paper." (or "...(approximate values)."). Keep real product facts accurate.
$images_line

$rules

$quality

$avoid_block

$feedback_block

BEFORE YOU RETURN, CHECK THESE (an automatic checker rejects the draft if any fails)
1. STRUCTURE. Exactly three questions, worth 6, 6 and 18 marks:
   - question 1, heading "Product analysis": ONE part (label ""), [6], command term Analyse, starting "Analyse
     the strengths and weaknesses of ...", answer_kind "table" with table_columns ["Strengths", "Weaknesses"]
     and table_rows naming the two products.
   - question 2, heading "Analyse the challenge": ONE part (label ""), [6], command term Construct, starting
     "Construct a problem statement ...", answer_kind "lines".
   - question 3, heading of your choice (e.g. "Specify, design and evaluate"): parts a, b, c worth 5, 5 and 8:
     (a) "Construct design specifications ..." [5], answer_kind "table" with table_columns ["Essential criteria",
     "Desirable criteria"] and table_rows from a framework such as ACCESS FM (Aesthetics, Cost, Customer,
     Environment, Size, Safety, Function, Materials); (b) "Design ..." [5], a labelled, annotated drawing,
     answer_kind "box", box_height_mm 130-160; (c) "Evaluate ..." [8], answer_kind "lines".
2. STIMULUS LENGTH. Count the words in all "text" and "bullets" blocks (shared stimulus plus each question's
   own stimulus; tables, captions and the note do not count). The total must be between $min_words and
   $max_words words; aim for about $aim_words.
3. MARKING POINTS. Each part's answers list must have AT LEAST ONE MORE point than the part is worth ([5] needs
   6 or more, [6] needs 7 or more, [8] needs 9 or more). Students' designs differ, so for Construct, Design and
   Evaluate list the features or qualities to credit, and say in notes how marks are awarded ("Award [1] for
   each ... up to [5]"). Evaluate answers include Strength:, Limitation: and Conclusion: points, and the notes
   say what [8] needs.
4. COMMAND TERM FIRST. The first word of each question is exactly its command_term (or "Using Table 1, "
   followed by the command term). Never "Discuss" or "Determine".

OUTPUT
Return only JSON matching the schema.
- stimulus: the shared scenario. kind "text" (use text), "table" (use table_caption like "Table 1: ...",
  table_rows with the header row first, every cell a string), "bullets" (use bullets), "note" (use text).
- questions: the three questions in order, each with heading, its own stimulus blocks (may be empty) and parts.
- Only <b>, <i>, <super>, <sub> markup. Write "and" instead of an ampersand.
- source_note: one sentence saying what the scenario (or photograph) is based on and what was written for this
  practice paper.
- figure_caption: only when a photograph is attached, e.g. "Figure 1: The ... in use"; otherwise leave it out.
