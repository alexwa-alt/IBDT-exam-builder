# IB Design technology practice-paper builder

A staff-only website for building IB DT practice papers (first assessment 2027). Staff filter a bank of
questions by syllabus, teaching order, command term, difficulty and level, pick questions (or press **Auto-build** for a
complete SL or HL Paper 1 or 2, laid out like the IB specimen papers), and download an exam-style PDF with a
markscheme. Choosing Paper 1 or Paper 2 above **Your paper** also filters the question list to that paper.
The **Image source** filter picks questions by where their figures come from: **IB Past Papers** (questions with
`figure_rights: past-paper`), **Wikimedia Commons** (a photo-bank photo from Wikimedia, or a figure whose credit names
it), **User-uploaded** (a photo uploaded in the Generate dialog), **No image** and **Other**.

## SL and HL Paper 2

The switches above **Your paper** choose the paper: **SL / HL** and **Paper 1 / Paper 2**.

| | SL Paper 2 | HL Paper 2 |
|---|---|---|
| Time and marks | 1 hour 30 minutes, 50 marks | 2 hours 30 minutes, 80 marks |
| Questions 1–7 | five 6-mark and two 10-mark questions (SL only) | five 6-mark and two 10-mark questions, SL or HL, at least three with HL-only content |
| Questions 8–10 | (none) | one 30-mark **design challenge**: product analysis [6], a problem statement [6], design specifications [5], a design drawing [5] and an evaluation [8] |

Both follow the IB specimen papers. An SL paper can't take HL questions or design challenges (their **Add to paper**
button is greyed out). Switching from HL to SL takes them off the paper, with an Undo. The number of HL-content
questions **Auto-build** insists on is `hl_min` in `FORMATS` at the top of `site/app.js`. Cards show an **HL**
badge, and the **Level** and **Type** filters pick out HL questions and design challenges.

## Paper 1 (multiple choice)

| | SL Paper 1 | HL Paper 1 |
|---|---|---|
| Time and marks | 1 hour, 30 one-mark questions | 1 hour 30 minutes, 40 one-mark questions |
| Specimen layout | questions 1–5 stand alone, then sets 6a–e, 7a–e, 8a–c, 9a–c, 10a–i | questions 1–7 stand alone (1–5 as SL), then sets 8a–e … 13a–i |

Each Paper 1 question is a **stand-alone question** (one item) or a **set** of 2–10 items on one case study. An item
is a stem with four options A–D, sometimes with statements I, II and III to combine ("I and II only"). The
**Auto-build** button picks at least five (SL) or seven (HL) stand-alone questions and fills the rest with sets so the
total is exactly 30 or 40; HL papers may use SL questions and need at least eight items on HL content
(`singles_min` and `hl_min_marks` in `FORMATS`, `site/app.js`). The PDF and Word files end with a compact
**answer key** ("1. B, 8a. C …", as in the specimen) when **Include answer key** is ticked. Each item's explanation
(why the answer is right) shows in the site's markscheme view. The **Paper** and **Type** filters pick out Paper 1
questions and sets.

Questions are written as source files (one `question.yaml` per question, see [FORMAT.md](FORMAT.md)) in a
**staff-only Google Drive folder**. This repository holds **code only**. Question content, figures, rendered
images and the review pack are never committed (see `.gitignore`).

## How it works

```
Google Drive (staff only)            GitHub Actions (nightly, or on demand)              GitHub Pages (public URL)
questions/<id>/question.yaml  ──►  fetch_drive.py → syllabus_import.py → build_bank.py  ──►  encrypted site
syllabus/DT_IB_Strands.xlsx          → encrypt_site.py (staff password)                       (login screen)
review/DT_bank_review_pack.pdf ◄──  review pack uploaded back to Drive
review/DT_question_catalogue.xlsx ◄─ question catalogue (bank_catalogue.py) uploaded back to Drive
```

| File | What it does |
|---|---|
| `scripts/fetch_drive.py` | Downloads the Drive folder into `source/`; uploads the review pack back to `review/` |
| `scripts/syllabus_import.py` | Strands workbook → `site/data/dt/syllabus.json` (+ `syllabus_review.json` of workbook problems) |
| `scripts/build_bank.py` | Checks every question, renders question and markscheme images, writes `build/` and the review pack |
| `scripts/encrypt_site.py` | Copies `site/` to `public/` and adds every data file and image, encrypted with the staff password |
| `scripts/bank_catalogue.py` | Writes the question catalogue spreadsheet (see "The question catalogue" below) |
| `scripts/build_summary.py` | Writes the list of problems shown on each GitHub Actions run page |
| `site/` | The website: `vault.js` (unlocking), `app.js` (filters, cards, paper list), `paper.js` (PDF) |
| `.github/workflows/build.yml` | The automatic build and publish |
| `scripts/generator/` | The Gemini question generator (see "Gemini question generator" below) |
| `scripts/generator/photos.py` | Reads the photo bank (Drive `photos/`) and chooses a photo for a question |
| `scripts/photo_site.py` | Puts the photo bank's catalogue and small previews into the site (nightly build) |
| `scripts/photo_review.py` | Saves the website's photo decisions (Approve, Reject, Retire) in the catalogue |
| `scripts/collect_photos.py` | Finds open-licence photos on Wikimedia Commons and adds them as candidates |
| `.github/workflows/collect-photos.yml` | The **Collect photos** workflow (started by hand) |
| `site/photos.js` | The website's photo-bank picker (Generate dialog) and Photo bank dialog |
| `scripts/review_apply.py` | Saves review decisions made on the website into Drive |
| `scripts/request_crypto.py` | Opens the encrypted requests the website's Generate and Review buttons send |
| `site/staff.js` | The website's Generate questions dialog and Review buttons |
| `.github/workflows/generate.yml` | Nightly (00:47 Bangkok) and on-demand question generation |
| `.github/workflows/review.yml` | Applies website reviews to Drive, then rebuilds the site |
| `.github/workflows/catalogue.yml` | One-off: lists the case studies in the past-paper PDF |
| `generator.yaml` | Gemini model name, limits, target mix, Drive ids of the reference PDFs |
| `config.yaml` | Which question statuses are published; whether past-paper figures go on the site |

**Encryption.** The password is stretched into a key with PBKDF2 (600,000 rounds), and each file is encrypted
with AES-256-GCM under a random file name. The only readable data file on the site is `data/lock.json`, which
holds no question content. The browser decrypts files after login. "Remember me" stores the derived key, never
the password. Changing the password logs every device out.

## Setting up (browser only)

### 1. Turn on GitHub Pages
1. In this repository, open **Settings** → **Pages**.
2. Under **Build and deployment** → **Source**, choose **GitHub Actions**.

### 2. Add the secrets
For each secret: **Settings** → **Secrets and variables** → **Actions** → **New repository secret**, type the
name exactly as shown, paste the value, then **Add secret**.

| Name | Value |
|---|---|
| `SITE_PASSWORD` | The staff password for the site (at least 8 characters; a short phrase is best) |
| `DRIVE_FOLDER_ID` | `1FEAN1bv9KM3Hn_4YkKbpe1Sf0HN9pRzt` |
| `GDRIVE_SERVICE_ACCOUNT_JSON` | The service account's JSON key: open the downloaded `.json` file in a text editor and paste all of it |

### 3. Create the service account (once school IT agrees)
A service account is a robot Google account that lets GitHub read the Drive folder.
1. Go to <https://console.cloud.google.com>, create a project (e.g. "DT paper builder").
2. **APIs & Services** → **Library** → search **Google Drive API** → **Enable**.
3. **IAM & Admin** → **Service accounts** → **Create service account**. Give it a name and press **Done**
   (no roles needed).
4. Open the new account → **Keys** → **Add key** → **Create new key** → **JSON**. A file downloads. That file is
   the `GDRIVE_SERVICE_ACCOUNT_JSON` secret. Keep it private and delete the download once it's pasted.
5. Copy the account's email address (it ends in `iam.gserviceaccount.com`). In Google Drive, share the DT folder
   with it as **Viewer**, and the `review` subfolder as **Contributor**, so the build can update the review pack.

### 4. Run it
1. Open the **Actions** tab → **Build and publish** → **Run workflow**.
2. When it finishes (about 2–3 minutes), the run page shows a summary: questions published, questions left out
   because of errors, and strands-workbook problems. The site address is shown on the **deploy** step.

It then runs automatically every night at 02:17 Bangkok time, so edits made in Drive appear the next morning.
To change the password, edit the `SITE_PASSWORD` secret and run the workflow again.

## The question catalogue

Every nightly build also writes **`review/DT_question_catalogue.xlsx`** in Drive. Open it from Drive (it opens in
Google Sheets). It has two sheets:

- **Coverage**: how many more questions of each type the bank needs for a number of full papers of each kind
  (SL/HL, Paper 1/Paper 2). Type the number of papers into the yellow cell (1.5 to start with); **Still to write** shows
  the gap. Rejected questions are not counted, but drafts are. Underneath, **The bank by type** counts every level
  and kind of question.
- **Questions**: one row per question: id, title, level, paper, kind, marks, multiple-choice items, HL content,
  difficulty, status, build problems, who wrote it, source, topics, syllabus statements, command terms and image
  source. Use **Data → Create a filter** (or a filter view) to sort and filter it.

The file is replaced each night, so make a copy (**File → Make a copy**) before adding your own notes. The first
upload creates the file, which needs the `GDRIVE_OAUTH_JSON` secret ("Saving files as you" below); after that the
robot account just replaces it. To build it on a computer: `python scripts/bank_catalogue.py --source source`.

## The user guide

**Download guide** (top right of the site, left of **Photo bank…**) saves the staff user guide, a PDF with
screenshots and FAQs, to the teacher's device. The guide shows real questions and past-paper figures, so it is
**not** kept in this public repository: put it in a folder called `guide` in the Drive bank folder (for example
`guide/DT_Paper_Builder_User_Guide.pdf`). The nightly build copies it into the site and encrypts it with the staff
password, like the questions. To update the guide, replace the file in Drive; the site has the new one the next
morning (or run **Build and publish**). If `guide/` holds several PDFs, the last by name is used. With no PDF there,
the button is hidden.

## Gemini question generator

Gemini writes one new question every night (and more on demand from the website), whichever the bank is shortest
of (`target_share` in `generator.yaml`): Paper 1 or Paper 2 (aiming at 35% of the bank's marks on Paper 1); SL or HL
(60% / 40%); on Paper 2 a short question or, for HL, a design challenge (15% of HL questions); on Paper 1 a
stand-alone multiple-choice question or a set on a case study (80% of Paper 1 marks in sets). HL questions must use
HL-only content. Each question is
based on a case study from the old-syllabus past papers, checked by the same rules as the nightly build plus
stricter ones (`scripts/generator/extra_checks.py`), reviewed by a second Gemini "Head of DT" prompt, and added
to Drive `questions/` as a **draft** marked **AI-written**. Hand-written questions work exactly as before.

```
generate.yml ─► read the bank, find the gaps ─► choose target + case study ─► Gemini writes (JSON)
             ─► convert to question.yaml ─► checker (+ up to 2 repairs) ─► Gemini reviewer (+ 1 revision)
             ─► questions/<id>/question.yaml in Drive  +  private log in Drive generation-log/
```

**Privacy.** This repository and its Actions logs are public. Past-paper text, the specimen, the case-study list
and Gemini's replies are only ever read from or written to Drive; the logs show only question ids and targets.

### Reviewing on the website
Open a question (click its picture). Staff see **Approve**, **Publish**, **Reject** (with a reason) and **Back to
draft**. Decisions collect in **Reviews to send**; type your name and press **Send reviews**. About 5 minutes later
the site has rebuilt with the new statuses. Rejected questions are hidden (tick **Status → Rejected** to see or
restore them), and their reasons are given to Gemini so it learns what the department doesn't want. Nobody needs
to open the Drive folder, and the website can only change a question's status, never its text or files.

**Generate questions…** (top right) asks for 1–5 new questions now. First choose **What to write**: **Paper 1**
(multiple choice: a set of 3–9 questions on a case study, or a stand-alone question), **Paper 2** (a 6- or 10-mark
question, or an HL design challenge), or **Either** (the generator fills the bank's biggest gap); and SL or HL. It
starts on the paper and level chosen above **Your paper**. Then choose what to base them on:
- **A past-paper case study** (the usual way): optionally name one, or let the generator pick.
- **A product photo**: upload a photo of any product. Gemini looks at it and writes the case study around that
  product, and the photo is printed in the question as **Figure 1** (saved as `photo.jpg` beside
  `question.yaml`). Optionally add a note about the product (its name, materials, users: anything Gemini can't
  see) and a credit line printed under the photo. The page shrinks the photo (to at most about 1,000 pixels
  across, roughly 45 KB) before sending it, because GitHub limits how much a website can send when it starts a
  job. That is plenty for Gemini and for a printed figure about 9 cm wide.

Either way you can also choose the number of questions in a Paper 1 set, the **marks** of a Paper 2 question,
**difficulty**, up to 3 **command terms** (each must start at least one part) and up to 4 **syllabus statements**
(HL topics are marked HL). A design challenge always has the same marks and command terms, so those options are
hidden for it, and multiple-choice questions have no command terms. HL questions are shown the IB HL specimen (Drive
`reference/Specimen Papers 2027 - English 1.pdf`) to copy its style; SL Paper 2 questions are shown the SL specimen;
Paper 1 questions are shown the full specimen file and told which Paper 1 to copy. Generated multiple-choice
questions are also checked for the usual giveaways: the correct option much longer than the others, "all of the
above", or the same letter being the answer too often in a set. The number beside each term and statement is how many questions in
the bank already use it. Anything left blank is chosen to fill the bank's biggest gaps; when no command terms are
chosen, Gemini is nudged towards the terms the bank uses least. While the job runs, the Generate button becomes a progress bar (waiting, setting up, writing with an estimate of the
time left at about 5 minutes per question, updating the site); it carries on if the dialog is closed or the page
reloaded. Questions appear about 10 minutes later. If a run writes nothing (every draft failed the checks or
the review) or stops with a problem, the bar turns amber and says so, with **Try again
with the same settings** (showing its estimated cost) and **Change settings**.

**Keeping costs down.** The generator sends Gemini only the specimen pages for the kind of question it is
writing (`specimen_pages` in `generator.yaml`, cut from the full specimen file during the run) rather than all 144
pages, which saves about $0.10 a question. Stand-alone Paper 1 questions are written **5 at a time**
(`mcq_batch`): one call writes the batch and one call reviews it, and each question is kept or dropped on its own,
so they cost about a quarter as much each. When it chooses the size of a Paper 1 set it picks 4-5 questions
(bigger sets were rejected far more often; a set costs about the same whatever its size; staff can still ask for
up to 10). Repairs and revisions use less thinking than first drafts (`light_thinking_level`), because Gemini's
thinking is billed as output and is most of its cost. The reviewer's recent objections are kept in Drive
`generation-log/review_notes.json` and shown to the writer next time, with a standing list of the most common
ones, so fewer drafts are rejected. Each run's private log records the tokens of every call, including the
cached input (billed at `cached_input`, a 90% discount) and Gemini's thinking (billed as output).

**How drafts are reviewed.** Before the reviewer (a paid call) sees a multiple-choice draft, code checks for the
commonest giveaways for free: a correct option that is clearly the longest, or that repeats distinctive words from
the stem that no wrong option uses. Code also moves options so the correct answers are spread across A–D and puts
numerical options in order, so explanations name options by their words, not their letters. The writer fills in
three self-checks for every item (the case-study fact a student must use, the misconception behind each wrong
option, and why no other option can be argued); they are not printed. The reviewer sorts its problems into
**major** (sends the draft back) and **minor** (fine to keep). A Paper 1 set is reviewed **item by item**: items with
a major problem are rewritten on their own while the case study and good items stay, an item with 3 or more major
problems (`mcq_drop_item_after_problems`) is dropped, and the set is kept if at least 3 items pass
(`mcq_min_set_items`), relabelled a, b, c… A draft with 6 or more major problems (`abandon_after_problems`) is
dropped rather than revised, since one revision rarely rescues it.

**Cost estimate.** Above the Generate button the dialog shows what the request should cost, in US dollars with Thai
baht in brackets, e.g. "about $1.27 (฿42) for 3 attempts", and, once there is enough history, the average cost per
question that passes review (rejected drafts still cost money). The figures come from `generation-log/costs.json`
in Drive: after every run the generator adds each question's own cost there (paid-key attempts only, the last 30
of each type; types, counts and dollars, no question content), and the nightly site build encrypts it into the
site. Until a type has two recorded attempts, the dialog shows rough figures from the first runs. The baht rate is
`usd_to_thb` in `generator.yaml`: change it there when the rate moves.

Both buttons start GitHub workflows. The request (and any photo) is encrypted with the staff password before it
leaves the browser, so the public Actions page shows only scrambled text.

### Setting up the generator (browser only)
1. **Gemini key.** At <https://aistudio.google.com/apikey> create an API key. Add it as repository secret
   `GEMINI_API_KEY` (the paid key). Optionally add a second, free-tier key (from another project) as
   `GEMINI_API_KEY2`. Requests from the staff site and runs started by hand use the paid key first and switch to
   the free key when it runs out of credit or hits its daily quota. **The nightly (scheduled) run never uses the
   paid key**: it isn't given that secret, and it runs with `--free-only`. It uses the free key alone, tries
   the older Flash model if Google says the free model is busy, and stops if the free quota runs out. Only
   runs started by staff (the website's Generate button, or Run workflow) can spend money. Without `GEMINI_API_KEY2` the nightly run writes nothing.
2. **Drive folders.** In the bank folder create two folders, `reference` and `generation-log`. Give the robot
   (service) account **Contributor** on `questions`, `reference` and `generation-log` (it already has Viewer on the
   bank). Share with it as **Viewer**: the past-paper PDF *Case Study style questions - from past syllabus* and the
   specimen paper parts 10–12 (ids in `generator.yaml`).
3. **Catalogue the case studies (once).** Actions → **Catalogue case studies** → **Run workflow**. It saves
   `reference/case_studies.json` in Drive: a list of every case study, its text and the topics it suits. Skim it
   and correct anything odd (it is plain text and can be edited in Drive).
4. **Website buttons.** On GitHub: your picture → **Settings** → **Developer settings** → **Personal access
   tokens** → **Fine-grained tokens** → **Generate new token**. Repository access: *Only select repositories* →
   this repository. Permissions → Repository permissions → **Actions: Read and write** (nothing else). Choose an
   expiry (up to a year; set a reminder to renew it). Copy the token and add it as repository secret
   `GEN_DISPATCH_TOKEN`, then run **Build and publish**. The token is stored encrypted in the site, so only staff
   with the password can use it, and it can do nothing except start and read workflows in this repository.
   Without it the site works as before, without the Generate and Review buttons.
5. **Try it.** Actions → **Generate questions** → **Run workflow** (count 1). The run page lists what was added;
   the full log is in Drive `generation-log/`. To try HL, type `HL` in **level** (and `challenge` in **kind** for a
   design challenge).
6. **HL topics for the case studies (once).** The case-study list was made when only SL topics were offered. Run
   Actions → **Catalogue case studies** → **Run workflow** with **Only re-tag the saved case studies** ticked. It asks
   Gemini which SL and HL topics each saved case study suits (a few cheap calls) and keeps everything else.

### Photo bank (open-licence product photos)
A folder of product photos in Drive that the generator can base questions on, alongside the past-paper case studies.
Each photo is printed as **Figure 1** with its credit line underneath, exactly like a photo uploaded on the website,
and the question records which photo it used (`source.photo_id`), so no photo is used more than twice
(`max_questions_per_photo` in `generator.yaml`) and a second question on it takes a different angle.

**What's in Drive.** The bank folder has a `photos` folder holding the photos (JPEG, PNG or WebP) and a Google Sheet
called `catalogue` (or an uploaded `catalogue.xlsx` or `catalogue.csv`) with one row per photo. Row 1 holds the column
headings:

| Column | What to put | Needed? |
|---|---|---|
| `file` | The photo's file name in `photos`, e.g. `kettle.jpg` | Yes |
| `id` | A short name, e.g. `steel-kettle`. Blank = made from the file name | No |
| `product` | What it is, e.g. "stainless steel electric kettle" | Recommended |
| `product_note` | Facts the photo can't show: materials, maker, users, price, where it's sold | Recommended |
| `topics` | Syllabus topics it suits, e.g. `A1.1, B2.1`. Blank = any topic | Recommended |
| `author` | Who took the photo | For CC BY and CC BY-SA |
| `licence` | `CC0`, `Public domain`, `CC BY 4.0`, `CC BY-SA 4.0` (any version) or `Own photo` | Yes |
| `source_url` | The page the photo came from (the evidence of its licence) | For CC BY and CC BY-SA |
| `credit` | Printed under the photo as [Source: …]. Blank = made from author, licence and site, e.g. "J. Smith, CC BY-SA 4.0, via Wikimedia Commons" | No |
| `status` | Blank or `approved` = may be used; `candidate`, `retired` or `rejected` = not used | No |

**Licences.** Only photos anyone may reuse and adapt are allowed: CC0 and public domain (no conditions), CC BY
(credit the author) and CC BY-SA (credit the author; anything adapted from the photo is shared on the same terms),
plus photos taken by staff or students (`Own photo`). Rows with an **NC** (non-commercial) or **ND** (no changes)
licence, or one the generator doesn't recognise, are skipped and listed as a warning on the run page, as are rows
whose file is missing or whose CC BY photo has no author or source. Good places to look: Wikimedia Commons
(each photo's page shows its licence and author), [Openverse](https://openverse.org) (searches many CC collections),
and museum open-access collections (Cooper Hewitt, Smithsonian, Rijksmuseum, the Met; mostly CC0). Avoid photos with
recognisable people (crop them out) and photos dominated by a logo.

**How the generator uses it.** For each question (other than stand-alone multiple-choice ones) it uses a bank photo
while fewer than `target_share.bank_photo` (30%) of the bank's questions are on bank photos, and always when no
past-paper case study is left (instead of inventing a context). It picks the approved photo whose `topics` best
match the question's syllabus statements, used least so far. A photo with topics is only chosen for a question that
shares one of them; a photo with no topics suits any question. The product and its note are given to the AI as facts.
To ask for one photo, type `photo:` and its id in the **case_study** box when running **Generate questions** (or
**Generate questions with Claude**), e.g. `photo:steel-kettle`. Naming a past-paper case study, or uploading a photo
on the website, leaves the bank out of that run.

**On the website.** Staff with the password see two things (both need the website buttons, step 4 of "Setting up
the generator"):
- **Generate questions… → A photo from the photo bank** is always offered. While the bank has no approved photos it
  says so and points to **Find more photos** and the **Photo bank…** dialog (and Generate won't start). Otherwise it
  shows the approved photos, with a topic filter and how many
  questions each has been used for. Pick one, or **Let the generator choose** (the approved photo that best suits the
  syllabus statements, even if it has been used before).
- **Photo bank…** (top right) lists the photos under **Waiting for review** (status `candidate`), **Approved**, and
  **Retired or rejected**, each with its preview, licence, author, a link to its source page, its topics and any
  problem that stops it being used. **Approve** and **Reject** (with a reason) are offered for photos waiting for
  review, **Retire** for approved ones (e.g. once it has been used enough), and **Approve** again for retired ones.
  Decisions collect in **Decisions to send**; type your name and press **Send decisions**. The **Apply reviews**
  workflow writes each one into the catalogue (the `status` cell, plus `reviewed_by`, `reviewed_on` and
  `review_note` columns it adds at the end if they're missing) and rebuilds the site.

The nightly build (`scripts/photo_site.py`) makes a small preview of every photo in the catalogue and encrypts the
previews and the catalogue into the site, like the questions. If the photo bank can't be read the site still
publishes, without it.

**Access (once).** The robot account reads `photos` with the Viewer access it already has on the bank folder, which is
all the generator and the nightly build need. For the website's **Send decisions** it must also edit the catalogue:
1. In Drive, open the `catalogue` Sheet → **Share** → add the robot account's address (it ends in
   `iam.gserviceaccount.com`) as **Editor**. (With a `catalogue.xlsx` or `.csv` instead, give it **Contributor** on
   the `photos` folder.)
2. In <https://console.cloud.google.com>, choose the robot account's project → **APIs & Services** → **Library** →
   search **Google Sheets API** → **Enable**. The decisions are written cell by cell, so other edits to the Sheet are
   never overwritten.

If either step is missing, the Apply reviews run page says which. Anyone who can edit the Drive folder can still
add, approve or retire photos directly in the Sheet.

**Collecting photos automatically.** Every night (03:37 Bangkok) the **Collect photos** job keeps the review queue
topped up; staff can also start it on the website: **Generate questions…** → **Find more photos for the photo bank**
(at the bottom), or the **Find more photos** tab of the **Photo bank…** dialog. Type a product to search for, or leave it blank to work through the department's list; choose how
many products and photos per product; press **Find photos**. A progress bar follows the job (it carries on if the
dialog is closed or the page reloaded), and when it ends says whether photos were added, with a link to the run page
listing them. It is free: it doesn't use Gemini. The same job can be started by hand: Actions → **Collect photos** →
**Run workflow**. Either way it searches Wikimedia Commons and adds
new photos to the bank as **candidates**, which then wait under **Waiting for review** in the website's Photo bank
dialog. It keeps only JPEG photos at least 1,000 pixels wide, licensed CC0, public domain, CC BY or CC BY-SA, with no
extra restrictions (such as a recognisable person's personality rights), that the catalogue doesn't already hold
(by their Wikimedia page). Each one is shrunk to 1,600 pixels, saved in `photos`, and given a catalogue row with its
author, licence, Wikimedia page, the search's product name and topics, and Wikimedia's own description in
`product_note` (check it when approving: it is given to the AI as facts about the product). New columns `found_by`
and `found_on` record the search and the date. The site rebuilds afterwards so the candidates appear.
- **Nightly.** While fewer than `max_waiting` (200) photos are waiting for review, the night's run adds up to
  `nightly.per_search` (3) photos for each of `nightly.searches` (8) products, never more than are needed to reach 200,
  and stops after `nightly.max_minutes` (40). Once 200 are waiting it collects nothing; as staff approve or reject
  photos, the following nights refill the queue, so it stays at about 200.
- **The product list.** Runs with the boxes left blank work through the searches listed under `photo_collect:` in
  `generator.yaml`: about 170 products, each with its search words, product name and topics (add or remove lines
  freely; keep a line's `key` once photos have been found with it). A run takes the products with the fewest photos
  in the catalogue so far (rejected ones count too, so a search that finds poor photos doesn't keep coming first).
- **Never the same photos twice.** Each search remembers how far through Wikimedia's results it has got, in Drive
  `generation-log/photo_collect_state.json`, and the next run carries on from there. A search whose results have run
  out is not tried again; delete its line from that file to start it from the top.
- Runs started by hand or from the website take `searches_per_run` (5) products and `per_search` (3) photos each
  unless told otherwise, and aren't held back by the 200 limit.
- **Filters.** Besides the licence and size checks, a photo is skipped if its title, description, author or Wikimedia
  categories contain one of `photo_collect.blocked_words` (crime, police evidence, weapons, nudity, drugs, alcohol and
  similar: freely licensed material that is still unsuitable for school; add words freely), or if it is another copy
  (e.g. "cropped") of a photo already in the bank. Wikimedia descriptions that are only licence wording are left out of
  `product_note`. Changing a product's search words in `generator.yaml` starts that search again from the top, even if
  it had run out. Wikimedia's search still returns some wrong products, so check each candidate before approving it.
- Or type a **search** (e.g. `solar lantern`), optionally with a **product** name and **topics** (e.g. `A3.4, C2.1`),
  to collect photos of one product.
- It runs on GitHub's computers and identifies itself to Wikimedia with this repository's address, as Wikimedia asks
  automated tools to. Wikimedia limits how fast it may be asked, so the run waits whenever it is told to: a run of 5
  searches usually takes 5–15 minutes. It adds new files to Drive, so it uses `GDRIVE_OAUTH_JSON` ("Saving files as
  you") like the generator.

### Writing questions with Claude (hand-started, owner approval)
A second generator writes questions with **Claude** (Anthropic's model) instead of Gemini. It usually gets more
questions right, but costs more, so it is kept out of the staff website: only the repository owner can start it, and
every run waits for the owner's approval before it can spend anything. The website's Generate button still uses
Gemini, and the nightly run still uses the free Gemini key. Questions written by Claude go into the bank as drafts in
exactly the same way (their `source.generated_by` is `claude`) and are not counted in the website's cost estimates.

**Why an approval step?** The website's GitHub token (`GEN_DISPATCH_TOKEN`) is allowed to start *any* workflow in
this repository, not just `generate.yml`. So the Claude key is not a normal repository secret: it is kept in a
GitHub **environment** (a named set of secrets that GitHub hands to a run only after the rules you set are met) with
you as the required reviewer. Even if someone used the website's token to start the Claude workflow, it would sit
waiting for your approval and never see the key.

**Set up (once, in the browser):**
1. **Claude key.** At <https://platform.claude.com> → **API keys** → **Create key**. Under **Settings → Limits**
   set a monthly spending limit you are comfortable with (this is the real cap on cost).
2. **Environment.** On GitHub: this repository → **Settings** → **Environments** → **New environment**, name it
   `claude` (exactly). Tick **Required reviewers** and add yourself; leave *Prevent self-review* unticked so you
   can approve your own runs. Under **Deployment branches and tags** choose *Selected branches* → add `main`.
   Save.
3. **Secret.** On the same page, under **Environment secrets** → **Add environment secret**: name
   `ANTHROPIC_API_KEY`, value the key from step 1. (Do **not** add it as a repository secret: those are given to
   every workflow without approval.)

**Use it:** Actions → **Generate questions with Claude** → **Run workflow**. The boxes are the same as the Gemini
workflow's (count, level, kind, marks, difficulty, statements, case study, command terms). The run then shows
*Waiting for review*: click **Review deployments**, tick `claude`, **Approve and deploy**. When it finishes, the
run page lists what was added and roughly what it cost, and the site is rebuilt. If you change your mind, click
**Reject** instead and nothing is spent.

**Top up** (tick box): instead of choosing what to write, the run works out how many full papers' worth of every
paper the bank holds (SL and HL, Paper 1 and Paper 2, counted exactly as in the catalogue's Coverage sheet, by
`scripts/generator/capacity.py`) and writes whatever is needed for a quarter of a paper more (`top_up_papers` in
`generator.yaml`). For example, a bank that can make 1.5 of every paper is topped up to 1.75. The run page starts with
the plan ("writing 3 question(s): 1 x SL MCQ set of 3, ..."). A run writes at most `top_up_max_questions` (20); if
a question fails review, or more were needed, tick Top up again: it aims at the same quarter until it is reached.

**Settings** are under `claude:` in `generator.yaml`: the model (`claude-opus-5-5`), `effort` (how hard Claude
thinks: `low` … `max`; higher costs more), `revision_effort` (for repairs and revisions, `medium`: cheaper), and
prices for the cost estimate in the run summary. The specimen pages go first in every request and can be kept by
Anthropic for a few minutes (*prompt caching*, `cache_ttl`), so a later request pays about a tenth of the normal
price for them. Keeping them costs a quarter more than sending them, and a cached specimen can only be reused by
the same kind of question, so it is cached only when it will be reused: from the start in a run of several
questions of one type and level, otherwise from its second use. A "Test mix" run (one of each type) caches
nothing. Claude reads a PDF page as both text and a picture, so the
specimen costs about four times as many tokens as with Gemini. So by default only the specimen's text is sent
(`specimen_as_text: true`): in a test of one question of each type this cost $4.15 against $6.65 with the PDF, with
the same pass rate, but Claude doesn't see the specimen's diagrams and layout. Tick **Send the specimen as a PDF**
when you run the workflow to send the PDF for that run. If Claude's safety checks wrongly decline a request, it is re-run
on another Claude model automatically (`fallbacks: default`); set `fallbacks:` blank to turn that off.

### Saving files as you (needed when the bank is in My Drive)
Google does not let the robot (service) account create new files in a **My Drive** folder ("Service Accounts do
not have storage quota"). It can still read and edit existing files, so the nightly site build is fine, but the
generator, the catalogue and the private logs must create files. They therefore sign in as **you**, using a
*refresh token*: a long-lasting permission code that lets a program act on your Drive without your password.
New files then belong to you, as if you had made them. Do this once (browser only, about 10 minutes):

1. **Consent screen.** Go to <https://console.cloud.google.com>, choose the project that holds the robot account
   (*dt-paper-builder*). Menu → **APIs & Services** → **OAuth consent screen** (may be called **Google Auth
   Platform**) → **Get started**. App name: `DT question generator`; support email: yours. **Audience:
   Internal** (only people at school can use it). If *Internal* is not offered, choose *External*, finish, then
   on the **Audience** page press **Publish app**. Without that, Google cancels the permission after 7 days.
2. **Client.** **Clients** (or **Credentials** → **Create credentials** → **OAuth client ID**) → Application type
   **Web application**, name `DT generator`. Under **Authorised redirect URIs** add
   `https://developers.google.com/oauthplayground` → **Create**. Copy the **Client ID** and **Client secret**.
3. **Get the refresh token.** Open <https://developers.google.com/oauthplayground>. Click the **gear** (top
   right) → tick **Use your own OAuth credentials** → paste the Client ID and secret → close the box. In the left
   panel, type `https://www.googleapis.com/auth/drive` in the box at the bottom → **Authorize APIs** → sign in
   with your school account → **Allow** (with an *External* app, click **Advanced** → **Go to DT question
   generator** at the "unverified" warning: it is your own app). Then press **Exchange authorization code for
   tokens** and copy the **Refresh token**.
4. **Secret.** Add repository secret `GDRIVE_OAUTH_JSON` with this value (your three values, in quotes):
   `{"client_id": "...", "client_secret": "...", "refresh_token": "..."}`
5. Run **Catalogue case studies** again.

Keep it private: the refresh token gives full access to your Google Drive. It is only used by the Generate, Review
and Catalogue jobs. To cancel it, remove *DT question generator* at <https://myaccount.google.com/permissions>.
If Google ever refuses it (the run says so), repeat steps 3–4.

The daily cap (`max_per_day`) limits only the nightly scheduled run; runs started by staff are not capped, and the
paid key's spending limit in Google AI Studio is what stops them costing too much. To change the model, the number
per night, the daily cap or the mix of marks and difficulty, edit
`generator.yaml`. To change the time, edit the `cron` line in `.github/workflows/generate.yml`. GitHub often
starts scheduled runs late, so any run that adds a question (nightly or on demand) rebuilds the site straight
away rather than waiting for the next nightly build.

**Call limit.** `max_calls_per_question` caps the Gemini calls that come back with an answer (the ones Google
bills). Refusals (out of credit, "model busy") and their retries don't count towards it; the log reports them
separately as `gemini_requests`. One call is always kept back for the review, so a draft that passes the checks
is never thrown away just before it is reviewed.

## Testing on a computer (for developers)

Put a copy of the Drive folder in `local-source/` (ignored by git), then:
```bash
pip install -r requirements.txt
python scripts/syllabus_import.py local-source/syllabus/DT_IB_Strands.xlsx
python scripts/build_bank.py --source local-source
SITE_PASSWORD=test-password python scripts/encrypt_site.py
python -m http.server 8000 --directory public
```

Generator and review tests (no keys needed): `pip install pydantic pytest && python -m pytest tests`.
A trial generation without uploading (needs `GEMINI_API_KEY` and a local `case_studies.json`):
```bash
python scripts/generator/generate.py --source local-source --catalogue case_studies.json --dry-run --out drafts-out
```
Add `--photo-bank local-photos` to use a local copy of the `photos` folder (with `catalogue.xlsx` or
`catalogue.csv`), `--bank-photo steel-kettle` to ask for one photo, or `--no-bank-photos` to leave the bank out.
Then open <http://localhost:8000>. (The login needs `localhost` or `https://`: browsers only allow the
built-in encryption on secure addresses.)

## Still to come
- Unit names: fill in `UNIT_NAMES` at the top of `site/app.js`.
