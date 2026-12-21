# M8 walkthrough: portfolio docs

M8 does not add pipeline behavior. It turns the measured M7 results and the
existing walkthroughs into documents a reviewer or interviewer can read
without opening every source file.

---

## 1. File by file

### `README.md`
Portfolio overview: what the platform does, how to run it, milestone index,
and a results table copied from `docs/MEASUREMENTS.md`.

### `docs/CUSTOMER_ONBOARDING.md`
Customer-engineer checklist: tenant, connector, secrets, mapping, sync,
quarantine, reprocess.

### `docs/INTERVIEW_PREP.md`
Resume bullets and talking points. Numbers match the measurement file.

### `docs/WALKTHROUGH_M1.md` … `docs/WALKTHROUGH_M8.md`
One walkthrough per milestone: files, design choices, alternatives, interview
questions.

### `docs/MEASUREMENTS.md`
Source of the results table. Re-run `scripts/measure.py` to replace it.

---

## 2. Design choices

### Copy measured numbers; do not restate them from memory
The README table uses the same figures as `docs/MEASUREMENTS.md`. If a later
run changes the timings, both files should be updated together.

### Onboarding guide is operational
It lists the HTTP calls and the failure modes (quarantine reasons, webhook
duplicates) a customer engineer actually uses.

---

## 3. Alternatives considered

- **A generated docs site:** extra tooling for a repo whose audience reads
  Markdown next to the code.
- **A single giant walkthrough:** harder to review milestone by milestone.

---

## 4. Likely interview questions

**Where do the README numbers come from?**  
`scripts/measure.py` wrote `docs/MEASUREMENTS.md` on the machine named there.

**What is still out of scope?**  
LLM mapping suggestions, a hosted multi-node deploy, and real customer data.
