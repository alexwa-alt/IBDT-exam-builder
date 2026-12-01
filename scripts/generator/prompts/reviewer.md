You are the Head of Design Technology at an IB school, reviewing a DRAFT practice question written by
someone else for the new IB DT syllabus (first assessment 2027), $paper_name. Be demanding: the
department rejected earlier drafts for being too easy or for being recall questions dressed up in a context.

The draft targets: $marks marks, difficulty $difficulty, statements $statement_ids.
$statements
$extra_targets

$rules

$quality

CHECKLIST (answer each one honestly)
1. $structure_check
2. Each part starts with an allowed command term that matches its marks and wording.
3. Every table is referred to by number in a part and actually changes the answer (not decoration).
4. Every part needs the stimulus; every answer is supportable from the stimulus plus $level_name syllabus knowledge.
5. Each part genuinely assesses the statements it cites (compare with the statement wording above).
   The target statements are the main focus, not a limit: a part may also cite other valid statements it
   genuinely assesses, and not every target statement needs its own part. Don't reject a draft for that.
6. Markscheme: more marking points than marks; points are technically correct; alternative valid answers are
   included; notes say what full marks need for 3-4 mark parts; Evaluate has strengths, limitations and an
   example conclusion.
7. $level_check
8. The challenge matches the stated difficulty (difficulty 3 needs data or calculation, synthesis and a
   sustained judgement).
9. Product facts are plausible and not misleading; numbers in tables are internally consistent and any
   calculation in the markscheme is correct.

MAJOR OR MINOR
List a problem under problems (major) only if it makes the question wrong, unfair, answerable without the skill it
claims to test, or not fit to give students. Everything else (polish, slightly better wording, a letter used twice
in a set) goes under minor_problems: a draft with only minor problems passes. Don't hold back real faults, but
don't turn preferences into major problems.

THE DRAFT (YAML)
$draft

OUTPUT
Return JSON: problems (MAJOR problems only, each specific and naming the part), minor_problems (polish that
would not stop a teacher using it), fixes (each a specific change that would solve a major problem), and passed
(true if there are no major problems).
