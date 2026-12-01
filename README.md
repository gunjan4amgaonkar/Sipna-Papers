# Sipna Papers

Previous year question papers (MSE 1, MSE 2, ESE) for every department. Students search, open and
download papers, and upload the ones that are missing. Uploads are read by AI and checked for the
right exam, the right department and duplicates.

The 18 papers from your scan are already inside (`seed_papers/`) and load automatically the first
time the app starts.

## 1. Try it on your laptop (5 minutes)

```powershell
cd sipna-papers
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. This uses a local file database, so nothing online is touched.
Without a Gemini key every upload asks the student for the details (year, department, exam...) instead (that is expected).

Run the tests any time: `pip install -r requirements-dev.txt` then `python -m pytest tests -q`.

## 2. Create the free accounts

| What | Where | What you copy |
|---|---|---|
| Database (does not expire) | neon.com, create a project | the connection string (starts with `postgresql://`) |
| AI reader | aistudio.google.com, "Get API key" | the API key |
| Hosting | render.com | (you connect GitHub in step 4) |

## 3. Prove the database works (do this before deploying)

```powershell
$env:DATABASE_URL = "paste-your-neon-connection-string-here"
python check_setup.py
```

Every line must say `OK` and the last line must say `All good`. If anything says `FAIL`, stop and
send me the output.

## 4. Put it online

1. Push this folder to a new GitHub repository.
2. On Render: New > Blueprint (or Web Service) > pick the repository. `render.yaml` has the settings.
3. In Render > Environment, set `DATABASE_URL`, `ADMIN_PASSWORD` and `GEMINI_API_KEY`
   (`SECRET_KEY` is created for you).
4. Open the Render link. You should see the 18 papers under Information Technology and
   Artificial Intelligence & Data Science.

### Keep it awake (free)
Render's free plan sleeps after 15 minutes without visitors and takes about a minute to wake.
Create a free monitor at uptimerobot.com that opens `https://YOUR-APP.onrender.com/healthz` every
5 minutes. That address does not touch the database, so it never wakes Neon either.

## 5. Running it day to day

* Team area: `/admin` (there is no link to it in the app; type the address). It only exists while `ADMIN_PASSWORD` is set in Render: delete that variable (after you pass out) and the area disappears, and the app keeps running by itself. There is no review queue:
  every upload is either filed automatically or refused. Use it only to edit or delete a published paper.
* Share the link in the college groups. Install it on a phone: browser menu > "Add to Home screen".

## How uploads are checked

Students only add the photos or PDF. Nobody picks the department or the exam: the app reads them
from the paper itself.

1. Abuse limits (uploads per hour per place).
2. The file must really be a PDF or photo; it is rebuilt as one small PDF.
3. The exact same file already uploaded: rejected.
4. AI reads the header (college, exam, season/year, semester, course code). Not a question paper,
   or a paper that does not carry this college's name: rejected (the second case shows only
   "This photograph is not valid.").
5. The department comes from `subject_catalog.json` (the known subjects), then the first-year rule
   (semester 1 or 2 goes to Applied Science & Humanities), then the course-code letters.
6. Same course code + exam + season + year already in the app: rejected with a link to it. The
   database itself also enforces this, so two simultaneous uploads can never both be saved.
7. Anything unclear (AI down or out of free quota, unreadable code, a code that looks like a misread of
   a stored subject, unknown department letters, a department bracket that disagrees with the code):
   the student is asked to choose the year, department, exam, season, exam year and subject name,
   and the paper is filed with those details (nothing is published before that). A subject the catalog
   does not know gets a made-up code (MAN + department + semester + name). Papers the AI clearly
   recognises as not from this college are still refused.

## Adding the known subjects of more years

`subject_catalog.json` is built from the college's exam time-table PDFs. For the first-year and
third-year PDFs run (from the project folder):

    python tools/make_catalog.py path/to/timetable.pdf

It adds to the existing file. Read the printed list, then commit the new `subject_catalog.json`.
The letters before the last two characters of a course code (`BTITPC07`**`IT`**`3T`) name the
department that offers the subject; `BRANCH_BY_LETTERS` in `rules.py` maps them.

## One file with several papers
A file of 2 or more pages may hold several papers (for example MSE 1, MSE 2 and ESE). The AI reads every
page once and marks where each paper starts. The file is cut there and each paper is checked and filed on
its own. A paper that is already in the app is skipped and the next one is checked. A paper that cannot be
read is kept for a short time and the student gets an "Add details" button for it.

## Long uploads run in the background
On the real site (when `DATABASE_URL` is set) an upload returns at once and the student's page shows
"Reading your file..." and refreshes itself until the result is ready. This keeps the web request short
(Render's free plan has little CPU and 512 MB of memory) and survives slow AI answers. Set
`ASYNC_UPLOADS=0` to turn it off. A file that is an exact copy of a long stored "paper" is re-read, and the
real papers inside it replace the long entry.

## Open Electives (OE) and MDM sections
Open-elective and MDM subjects differ a lot between departments, so they have their own sections. `/dept/OE` and
`/dept/MDM` list the departments; each department page (`/dept/OE-IT`, `/dept/MDM-AIDS`, ...) shows semester 3 to 8
with MSE 1 / MSE 2 / ESE papers. A paper goes there when its course code has `OE` or `MD` in the 5th-6th place (for
example `BTALOE03IT3T`; the department comes from the letters before the semester digit), or when the student picks a
"Subject type" in the manual form (2nd to final year only) together with the department that offers it. Papers
filed earlier are moved into the right department section automatically at start-up; nothing is deleted.

## Handover: keeping the app alive after the founders leave
Nobody has to approve papers. The AI checks each upload, and students can press "Wrong or unreadable?" under a paper.
When 3 different students report the same paper it is taken down automatically, so the right one can be uploaded again.

The app needs these accounts. Keep them in the name of the club, not of one person, and give 2-3 juniors access:
- **GitHub** repo `gunjan4amgaonkar/Sipna-Papers` (move it to a GitHub organization, add juniors as owners).
- **Render** web service (deploys branch `main`). Start command and settings are in `render.yaml`.
- **Neon** Postgres database; its connection string is the `DATABASE_URL` setting in Render.
- **Google AI Studio** API key for Gemini: the `GEMINI_API_KEY` setting in Render.
- **UptimeRobot** monitor on `/healthz` every 5 minutes (keeps the free Render service awake).
To redeploy somewhere else: create a Render web service from the repo, set `DATABASE_URL`, `GEMINI_API_KEY`,
`SECRET_KEY`, and the app creates its tables on first start.
Every error a visitor sees is a plain message; the technical cause is only written to Render -> Logs.
