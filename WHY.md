# Why I built this

MedicalChatBOT is the first point of contact a patient has with the clinic. Before they
see a doctor, they tell it what is wrong, in their own words and their own language. The
doctor then walks into the room already holding the patient's details and their
complaint, written down and organised.

This document is the reasoning behind that. It is not a feature list — the
[README](README.md) is that. It is the argument for why the software exists at all, and
for the several places where it deliberately does less than it could.

## The problem

An appointment has a fixed length. The first several minutes of it go to a conversation
that is almost entirely retrieval: what is wrong, since when, is it getting worse, what
have you already taken, are you allergic to anything, has anyone looked at this before.
None of that requires a doctor. All of it requires the doctor's time, and it is spent at
the most expensive minute of the patient's day — the one where their questions are still
unasked.

The usual fix is a paper form at reception. Forms fail in a specific and predictable way:

- **They ask everyone the same questions.** A form cannot follow up. "Chest pain — yes"
  and nothing else, because the box was that size and nobody was there to say *tell me
  more about that*.
- **They are written in clinical language.** "Presenting complaint", "duration of
  symptoms", "comorbidities". Patients answer them by guessing at what is being asked.
- **They are in one language.** In a practice serving a mixed population, the form is in
  the language of the clinic, not the language of the patient. So the patient fills it in
  badly, or a family member fills it in for them, and the account arrives second-hand.
- **Nobody reads them properly.** A completed form is dense and unranked. Under time
  pressure the doctor asks the questions again anyway, which is the honest response to a
  document you cannot scan in twenty seconds.

The information the doctor needs exists. The patient has it. The gap is in how it is
collected and how it is handed over — and both of those are now things software can
genuinely do well.

## Why a conversation, not a form

A conversation can follow up, and following up is where nearly all the value is. A form
gets "headache". A conversation gets *where, since when, worse in the mornings, comes
with nausea, started the week they changed shift patterns, ibuprofen helped the first few
days and then stopped.* That is the difference between a note and a history.

It also asks in the order the patient is thinking, not in the order the form is printed.
The interviewer follows what the patient actually raises rather than marching down a
questionnaire — if they mention something new and important mid-answer, it goes there.
The checklist in `prompts.py` is a checklist *for the model*, not a script the patient
experiences. The patient experiences someone asking what is wrong and listening.

And a conversation can be patient in a way a room full of waiting people cannot. There is
no queue behind the chatbot. Someone who needs four attempts to explain what they mean
gets four attempts.

## Why the patient's own language, separately from the doctor's

This is the part I would keep if I had to throw away everything else.

A patient describing their own body reaches for the language they think in. Made to do it
in a second language, they describe less, they simplify, and they leave out the thing
they lack the vocabulary for — which is quite often the thing that mattered. The clinical
loss here is real and it is invisible: nobody in the room knows what was not said.

So the patient's language and the doctor's language are two separate settings. The
interview runs in Marathi and the report arrives in English. The clinic changes nothing
about how it works, and the patient gets to speak normally. Direct quotes stay in the
original with a translation in brackets, because a paraphrase of how someone described
their pain is not the same evidence as the words they chose.

The alternative — a human interpreter for every intake in every language — is not
something a general practice can staff. This is one of the few places where the
technology is not a slightly cheaper version of the human option; it is the difference
between the thing happening and not happening.

## Why it asks about tests already done

A patient who had blood work last week is carrying the single most useful document the
doctor could have before the appointment, and will usually not think to mention it. It
was a different department, it felt like a closed chapter, nobody asked.

So the interviewer asks every patient once, and if they say yes, opens an upload panel
right then. Not later, not at reception — at the moment they have said the word "scan"
and are thinking about it.

What it does **not** do is read the file. It stores it and shows it to the doctor. The
assistant is told explicitly that it cannot see inside an attachment and must not pretend
otherwise, and it is told not to comment on a value the patient reads out loud. Both of
those are one prompt line away from being violated, which is exactly why they are written
down.

## What it deliberately does not do

Most of the design decisions in this project are subtractions. Each one had an obvious
"and then it could also…" attached, and each was left out for a reason.

**It does not diagnose.** The moment it names a likely condition, the patient's
appointment starts from a position that has to be walked back or confirmed, and the
report stops being a record of what the patient said and becomes a claim to be checked. A
wrong first guess is very hard to unstick from a patient's mind, and from a doctor's
reading of the file. The report contains no diagnosis and no differential — only what the
patient reported, organised.

**It does not triage.** This is the one I expect to be argued with, because urgency
scoring is the obvious next feature and it demos beautifully. It is left out because
getting it wrong is asymmetric in the worst way: a case sorted downward by software is a
case a human has been told not to worry about. Deciding who is seen first stays entirely
with the clinic, exactly as it was before this software existed. Nothing in the intake or
the report ranks or flags anything.

**It does not interpret uploaded reports.** [Designed but not
implemented](README.md#future-scope-reading-the-uploaded-reports) — deliberately. The
hard parts there are not the code. Reference ranges belong to the lab that printed them
and vary by method, age and sex. OCR of a photographed lab sheet misreads decimal points,
and a wrong number in a clinical record is far worse than a missing one.

**It does not verify anything.** Everything in the report is the patient's own account,
and the report says so. It is a better-collected history, not a source of truth.

**It is not an emergency service.** A patient in trouble needs a person immediately, not
a check-in flow. The screen says so and shows the practice number.

The pattern across all five: this software is a **recording and translation layer**, not a
clinical one. It moves what the patient knows to where the doctor can read it, and stops
there. Every temptation to cross that line has been resolved the same way, and I would
rather the project be judged on how firmly it held that line than on how much it did.

## What would tell me it worked

Not accuracy scores. The things I would actually look for in a clinic running this:

- The doctor stops re-asking the intake questions, because the report was fast enough to
  read and complete enough to trust.
- Patients who previously said very little say more — particularly the ones who were
  working in a second language.
- Test reports show up before the appointment instead of at it, or not at all.
- The report contains things the patient would not have volunteered face to face in the
  first two minutes.

And the failure I would watch hardest for: a doctor trusting the report *instead of* the
patient. The report is written so that it reads as testimony rather than as findings —
short, attributed, and explicit about what was never covered — because a document that
sounds authoritative invites exactly that mistake.

## Where it stands

This is a working system, not a mockup: a real interview engine, two front ends over it,
multilingual end to end, with attachments and a clinician view. It is not deployed in a
clinic, and the [Limits](README.md#limits-deliberately) section of the README is honest
about what would have to change first — authentication in front of the clinician view,
and a serious answer for how session data is encrypted, retained and deleted. That folder
holds names, complaints and lab results, and it is the part of this project I would want
reviewed hardest.
