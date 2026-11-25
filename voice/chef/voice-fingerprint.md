# Voice Fingerprint — Matthew Kantor

> Snapshot from speech analysis. Updated each walking-interview round.
> Not a clinical assessment. Treat findings as hypotheses that update over time.

---

## Functional Summary
*(Last updated: 2026-07-06 after Round 01)*

**What this file answers:** What's the unmistakable signature of how I sound? What do I say all the time without noticing? What would AI need to know to write content that sounds like me, not generic ChatGPT?

**Grounded in:** LIWC (Pennebaker) · Stylometry (Mosteller/Holmes) · Rhetorical Mode (Aristotle) · Gricean Maxims (Grice 1975) · Hedging/Boosting (Lakoff 1973; Holmes 1995) · Linguistic Complexity (Flesch-Kincaid; TTR; MDL) · Labov Narrative Clauses (Labov 1972). See "Science behind this file" at the bottom for why these frameworks matter.

**Headline findings (read these first):**
- **Thinks out loud on the page.** He answers abstractly and circuitously, doubles back, and only lands the concrete point at the end ("if I had to choose, probably morning"). The circling IS the voice — don't cut to the conclusion.
- **Hedges everything except his convictions — but that's the *spoken* register.** "I think / probably / kind of / I'd say" wrap almost every sentence when he talks; in writing he'd edit most of them out. So in written work the hedge is an occasional seasoning, not a wall — and it still vanishes completely on load-bearing beliefs ("It's costing me everything." "I'm never gonna have a full-time job again."). The unhedged sentence is where he actually stands.
- **Systems-and-machinery metaphors, mid-flow.** Michael Jordan's shoelaces, "look under the hood", "see around corners", "the world has laws", "a thousand cuts". Mechanical/detective imagery, generated live, not rehearsed.
- **Fiercely honest, structurally messy.** He flags his own uncertainty constantly ("I honestly don't know how people remember this") and never fakes an answer — but his sentences run on, self-interrupt, and reframe the question. Protects truth, flouts tidiness.
- **A code-switcher: blue-collar punch meets boardroom jargon.** "Doing basic shit" sits one clause away from "first-party data activation" and "revenue architecture". Wide register range is the signature — flatten it and he sounds like nobody.

**How AI should use this file:** Load before generating any written content. Preserve the signature moves (especially the structural patterns, not just vocabulary). Use the Do/Don't list at the bottom as the final check before output.

---

## Detailed walkthrough

### Round 01 — 2026-07-06
*Source: pantry/my-output/walking-interviews/2026-07-06-session-01.md (~3,400 participant words). Captured as typed/voice-to-text answers in a Claude chat, not a live recorded voice walk — so filler markers (um/uh) and punctuation are proxies, not verbatim prosody. All quotes below are participant speech only.*

#### Clinical observations — LIWC + Stylometry
*Framework: Pennebaker's Linguistic Inquiry and Word Count (LIWC) — function words reveal personality more reliably than content words because they're processed unconsciously. Combined with stylometry (Mosteller & Wallace 1964; Holmes 1998) — statistical patterns in style are distinctive enough to attribute disputed authorship.*

- **Pronoun distribution:** Heavily "I"-dominant, consistent with self-reflective introspection and a solo-operator identity ("I prefer to be a morning person because I get more done"; "I like trying to figure out puzzles"). "We" is nearly absent — even describing team leadership he frames it as *I* driving *them* ("driving them based on their own answers"), not "we". "You" appears as the generalized-you, not the interlocutor ("before you know it, it's nine thirty at night"; "you forgot to turn it on"). **Op for AI:** default to first-person singular. Do NOT reach for "we"/team-collective framing — it's not how he narrates his own work.
- **Cognitive process words frequency:** Very high — *think, understand, figure out, realize, know, dig in, root cause* saturate the transcript ("I'm trying to understand what the expectations are"; "trying to understand why somebody made something a certain way"; "It's a bit of root cause analysis"). This is the densest single category in his speech. **Op for AI:** his content should visibly *reason*, not just assert — show the "why did that happen, and why did that happen" chain.
- **Article use:** Moderate; leans conceptual/abstract over object-concrete. He names systems and processes ("the mechanical and the behavioral", "the building blocks of business revenue") more than physical objects. **Op for AI:** favour conceptual nouns over concrete-object description.
- **Big words (>6 letters) ratio:** Mixed and deliberately so — Latinate business/technical terms ("psychological warfare", "context switching", "first-party data activation", "root cause analysis") interleaved with short punchy Anglo-Saxon ("sucked", "crap", "basic shit"). See Linguistic complexity for the code-switch pattern.
- **Sentence length variance:** High. Long associative run-ons (the entire Q2 root-cause answer is one breathless chain) sit next to two-word verdicts ("Sucked." "Fight of My Life."). The variance is the rhythm.
- **Tense distribution:** Present + past mixed, with a strong future/aspirational lean on identity statements ("Now I wanna work on really big problems"; "I'm never gonna have a full-time job again. That's my goal."). Past tense dominates the reflective/story answers (Q4, Q9).
- **Lexical diversity (Type-Token Ratio):** Medium. High-frequency repeats — *think, problem, understand, I don't know* — coexist with precise reach-words when the domain demands ("ICP", "churn", "offer design", "due diligence"). Repetition is often deliberate emphasis: "digging and digging and digging".
- **Negation use:** High, and mostly in the honest/self-correcting register rather than defensive — "it's not always the case", "It might be wrong, but it's not misplaced", "I don't niche down as much as I tell people to". **Op for AI:** negation is a truth-calibration tool for him, not defensiveness — preserve "no, that's not it" style corrections.

#### Signature moves
*Framework: Stylometric n-gram analysis + qualitative pattern observation. Signature moves are recurring structural patterns the speaker may not consciously deploy.*

- **Echo-the-question, then answer it:** He restates the interviewer's question as a rhetorical question before answering. "When was I sharp? My god."; "Do I get a second wind after lunch? Yeah."; "What actually gets in the way..." → "Fear of missing out, I think." **Op for AI:** when writing Q&A, hooks, or replies, open by echoing the question as a fragment, then answer — don't jump straight to the answer.
- **Abstract-first, concrete-last (the spiral):** He opens general/hedged and only lands a specific scene when pushed. Q1 spirals morning→evening→"probably morning"; Q2 stays theoretical until "Working for Dow Chemical…" finally grounds it. The interviewer had to use "push for specific moment" repeatedly. **Op for AI:** structure his long-form as spiral-in — principle first, then the one concrete anchor case at the end. Don't front-load the example.
- **Self-posed "why" laddering:** Root-cause questions stacked on themselves. "It broke because of this reason — why did that happen, and why did that happen?" **Op for AI:** use recursive "why" chains as a rhetorical device in analytical content.
- **Assume-and-disprove framing:** "I make an assumption, and I evaluate the negative. I assume the person did this bad behavior, and then I try and prove it, disprove it." A named personal method. **Op for AI:** frame investigative/diagnostic content as hypothesis→falsification, not neutral exploration.
- **Deliberate emphatic repetition:** "digging and digging and digging"; "I gotta move it to this time, I gotta move it to this time". **Op for AI:** triple-repeat a verb/phrase to signal intensity — don't smooth to a single adverb.
- **Self-implicating turn at the end of a grievance:** He tells a story where he was wronged, then undercuts himself. "so maybe I was the one in the wrong place, I don't know"; "some of that's on me"; "Ultimately I think the answer is probably it's my fault". **Op for AI:** never let his conflict stories end in clean blame — close with the self-questioning turn.
- **Two-word verdict:** Drops a hard punchy fragment as a full "sentence" for weight. "Sucked." "This is not good." "Dig deep." "Fight of My Life." **Op for AI:** deploy sparingly as a paragraph-ending gut-punch after a long reasoning chain.

#### Verbal tics and recurring phrases
*Framework: N-gram frequency analysis (stylometry). Recurring bigrams/trigrams are highly distinctive per speaker.*

- **"I think"** — pervasive opener/hedge; appears in nearly every answer ("I think it depends", "I think there's a lot of detective work", "I think having kids has really changed me").
- **"I'd say (that)"** — signature answer-opener ("I'd say that if the opportunity arises"; "I'd say that that's a pretty common theme"; "I'd say this is rare").
- **"probably"** — softens claims and estimates ("probably morning"; "I probably stayed too long"; "probably it's my fault").
- **"I don't know" / "I honestly don't know"** — recurs as an honesty flag, not evasion ("I don't have a clue"; "I don't know what lunch is"; "I don't know these days"; "so maybe I was the one in the wrong place, I don't know").
- **"kind of" / "kinda"** — approximator ("kind of a worry type thing"; "endurance is kinda crap").
- **"So" / "And" / "But" / "Well" sentence-openers** — conjunctive launches mid-thought, signalling continuous stream.
- **"gonna / gotta / wanna / kinda"** — consistent casual contraction even around serious content.
- **"you know"** — occasional filler/solidarity marker ("being a fractional CTO and, you know…").
- **"the thing is / the fact is"** — evaluative pivot into his actual point ("The fact is, sometimes I'm really just punching above my weight").

#### Signature words (direct instruction, 2026-09-21)
*Chosen by Matt from his own speech and posts. The how-many rule is in root `CLAUDE.md`; this table is how he uses each one.*

| Word | How he uses it | Example |
|---|---|---|
| **screwed** | Blunt verdict on a bad outcome, usually one he can see coming | "If we don't, we're screwed." |
| **on steroids** | Amplifier, sometimes stacked | "It's Excel Solver on steroids, and then put that on steroids." |
| **wild** | Flags something genuinely unusual | "The wild part is nobody on the team could see it." |
| **nonsense** | Dismisses conventional wisdom or hype | "Most of the 'AI strategy' decks out there are nonsense." |
| **massive** | Size of a gap, leak, or win | "A massive leak hiding in plain sight." |
| **banger** | Something that works unreasonably well | "That one question is a banger." |
| **magic** | Often sarcastic, the fix people wish existed | "Everybody wants the magic thing that fixes it." |
| **dead** | Something that's finished and doesn't work anymore, or "dead right" as emphasis | "Cold outbound is dead for this buyer." |

#### Rhetorical mode mix
*Framework: Aristotle's three modes of persuasive appeal — ethos (credibility), pathos (emotion), logos (logic). The MIX reveals worldview and persuasion default.*

- **Logos:** ~55% — dominant. Reasons in mechanisms, causes, and systems: "any event causes other events to happen, and understanding that process isn't trivial"; the entire root-cause/detective method; "the world works a certain way, and it has laws".
- **Ethos:** ~30% — strong secondary. Track record and pattern-recognition authority: "I've seen this before. I've heard this before"; "Something I learned during an acquisition — due diligence"; the Dow Chemical corporate-standard win; "I'm a pretty smart fellow".
- **Pathos:** ~15% — present but restrained, and it lands hardest when it breaks through the logic: "It's costing me everything. My health is not good."; the family-strain close. Emotion is usually delivered *through* a mechanical frame ("marry the mechanical and the behavioral").
- **Default mode:** **Logos, delivered via Ethos** (his own experience as proof). **Implication for content strategy:** his sweet spot is rigorous systems-thinking smuggled inside a first-person war story (Dow Chemical, GrowthLoop). Lead with the mechanism; prove it with his track record; let emotion punch through only at the turn. Pure-pathos inspirational content will read as fake in his voice.

#### Gricean maxim profile
*Framework: Grice's Cooperative Principle and four maxims — Quantity, Quality, Relation, Manner.*

- **Quantity:** **Flouted (over-quantity).** He gives far more than asked, using volume as a thinking-out-loud tool — the Q2 answer is a long chain where one sentence would "answer" it. He even flags it: "So I don't know if that answers the question, but…".
- **Quality:** **Honoured, fiercely.** He refuses to state what he can't stand behind, explicitly flagging the limits of his knowledge ("I honestly don't know how people remember something like this"; "It might be wrong, but it's not misplaced"). Real-time self-correction protects quality in flight.
- **Relation:** **Mostly honoured, with reframing.** He sometimes answers a reframed version of the question ("Is it a problem only for one person? Is it a problem for multiple people?") — the pivot is a deliberate reframe that loops back, not a dodge.
- **Manner:** **Flouted.** Run-ons, self-interruptions, abstract-before-concrete ordering. Not brief, not always orderly — but never obscure for its own sake.
- **Dominant flout:** **Quantity + Manner** — the classic "thinking out loud" register. **Op for AI:** preserve the over-quantity and the loose ordering; NEVER sacrifice Quality to make him sound more confident — if he'd hedge or flag uncertainty, keep the flag.

#### Hedging vs Boosting distribution
*Framework: Lakoff (1973) hedges + Holmes (1995) boosters.*

- **Hedge inventory:** "I think" (very high), "probably" (high), "kind of/kinda" (medium), "I'd say" (high), "maybe", "I guess", "I don't know", "to some extent", "sort of".
- **Booster inventory:** emphatic profanity ("everything", "basic shit"), universal quantifiers ("everything", "never", "always", "all the time"), certainty verbs on convictions ("That's my goal", "it's what I'm going with"), deliberate repetition ("digging and digging and digging").
- **Hedge-to-boost ratio:** **Hedge-heavy in speech** — his spoken baseline is tentative and self-qualifying. **Channel caveat:** this inventory comes from a spoken transcript, where hedges surface unedited. In writing he'd cut most of them on the pass. Treat the speech ratio as evidence of *where his uncertainty genuinely sits*, not as a target density for prose.
- **Hedge-drop pattern (load-bearing belief lives here):** The hedges vanish on his convictions. Health: "It's costing me everything. My health is not good… This is not good." Career: "I'm never gonna have a full-time job again. That's my goal." Worldview: "the world works a certain way, and it has laws." Hot takes (Q7): "AI is not gonna take everyone's jobs" — flat, unhedged. **These unhedged clauses are the actual beliefs.**
- **Boost-then-hedge (deflation) pattern:** Appears on self-worth and blame — he boosts then softens with a self-doubt tail: "which were clearly good decisions" → later "so maybe I was the one in the wrong place, I don't know". Confidence on his competence, deflation on his standing/relationships.
- **Op for AI (channel-dependent):**
  - **Writing (default):** hedge *sparingly* — roughly one hedge per few paragraphs, placed where he's genuinely unsure, not as ambient texture. A written piece stacked with "I think"/"probably"/"kind of" reads like an unedited transcript, not like him. Don't strip them to zero either: keeping one or two live uncertainty flags is what makes it honest.
  - **Speech, dialogue, DMs, voice-note scripts:** the hedge wall is real — keep the higher density, it's how he actually talks.
  - **Both channels:** on his convictions (health, autonomy, systems-worldview, hot takes), DROP the hedges entirely — unhedged is where he means it. Never add hedges to those.

#### Linguistic complexity profile
*Framework: Flesch-Kincaid readability, Type-Token Ratio, mean dependency length.*

- **Flesch-Kincaid grade-level band:** Estimated mean ~grade 8–9, **high variance (SD wide)** — swings from grade-5 punch ("Sucked." "This is not good.") to grade-13 clause-stacked business analysis ("understanding all the building blocks of business revenue, not just go-to-market or sales, but churn, first-party data activation, onboarding, pricing, client ICP, offer design").
- **Type-Token Ratio:** Medium — high-frequency function/process words repeat, but domain vocabulary is precise and reached-for when needed.
- **Mean Dependency Length / clause-stacking:** High and variable. Long subordinate chains in analytical answers (Q2, Q10), flat and short in emotional/verdict moments (Q3 cost, Q11 close).
- **Register width:** **Wide — a genuine code-switcher.** Blue-collar directness and boardroom jargon coexist within a single paragraph, mirroring his biography (expelled/GED → physics degree → executive chef → fractional CTO).
- **Op for AI:** Replicate the *variance*, not a middle average. Within one piece, allow a grade-13 systems sentence to be followed by a grade-5 gut-punch fragment. A uniform medium-register draft is the #1 way to make him sound generic.

#### Labov narrative clause profile
*Framework: Labov (1972) six-clause structure — abstract, orientation, complicating action, evaluation, resolution, coda.*

- **Abstract use:** Present — he telegraphs the general point before the story ("I'd say that's a pretty common theme, and that happens a bit" before the exercise-avoidance scene).
- **Orientation use:** **Light.** Minimal scene-setting; assumes shared context and jumps toward the point (names "GrowthLoop", "Dow Chemical" without much staging).
- **Complicating action use:** Medium — present but subordinated to commentary.
- **Evaluation use:** **Heavy — the dominant clause type.** He constantly interrupts his own stories to comment on what they mean: "Really stressful when somebody does that while you're trying to lead a team"; "I look back now and wonder if he was trying to push me out"; "The fact is, sometimes I'm really just punching above my weight." He is a compulsive self-narrator/reframer.
- **Resolution use:** **Split by story type.** Win stories resolve cleanly and triumphantly (Dow Chemical: "it wound up becoming a corporate standard, used everywhere, because it was so flexible"). Conflict/failure stories have their resolution *undercut* by self-blame or open doubt (GrowthLoop: "so maybe I was the one in the wrong place, I don't know") — contamination arcs left deliberately unresolved.
- **Coda use:** Present on the imprint questions — he pulls stories to present-day implication ("How does that show up now" → "I don't work with people like that… I'm never gonna have a full-time job again").
- **Dominant clause type:** **Evaluation-heavy self-narrator, orientation-light.**
- **Op for AI:** Weight generated stories toward *evaluation* — interrupt the narrative to comment on meaning, that's his signature. Keep orientation minimal. For win stories, land a clean resolution. For conflict/failure stories, do NOT insert a tidy redemptive ending — close with the self-questioning, unresolved turn.

#### Written signature (inferred from speech)
*Round 01 limitation: written voice is inferred from spoken patterns. Replace with pantry-ingested writing samples in Module 01.5+.*

- Likely punctuation patterns *(the em-dash half is superseded: no em dashes in written work, see root `CLAUDE.md`)*: em-dash-heavy for the mid-thought asides and self-corrections; sentence fragments used as standalone lines for emphasis; comma-spliced run-ons in analytical passages.
- Likely paragraph rhythm: long reasoning paragraph → short punch line. Spiral-in structure (principle, elaboration, then the concrete case).
- Formality register range: wide — casual contractions and mild profanity alongside precise business terminology.

#### Lived examples (quoted passages)

> "I just have the coffee because that's my process… in the same way that Michael Jordan wears a new pair of shoes every day, and that he has to put the laces in himself." — organic mid-flow metaphor instinct (mechanical/ritual imagery).

> "I make an assumption, and I evaluate the negative. I assume the person did this bad behavior, and then I try and prove it, disprove it." — named personal method; logos default; assume-and-disprove signature move.

> "It's costing me everything. My health is not good… This is not good." — total hedge-drop; pathos breaking through the logic; two-word-verdict weight.

> "so maybe I was the one in the wrong place, I don't know." — self-implicating turn; undercut resolution on a grievance story (Labov contamination arc).

> "Revenue architect is a term nobody understands, but it's what I'm going with." — compound-concept coinage delivered with self-aware defiance.

> "AI is not gonna take everyone's jobs. It's just gonna move shit around… Dig deep." — unhedged conviction register + two-word imperative punch.

#### Contradictions and tensions

- **Stated vs demonstrated confidence:** He *sounds* tentative (hedge-heavy default) but *acts* certain (assume-and-disprove, "the world has laws", "it's pretty obvious to me"). The tentative surface is politeness/humility performance over genuine underlying conviction. Don't take the hedges as low confidence.
- **Delegation vs FOMO (flagged for operating-laws/philosophies too):** Q2 he delegates fast to whoever solves it faster; Q8 he can't niche down because he sees money-making problems everywhere and won't let go. Efficient-lever instinct vs can't-narrow-focus — a genuine unresolved tension, not resolved.
- **"Person of action" vs planning-paralysis:** "I've always been a person of action, but I don't know these days" — self-image collides with the exercise-avoidance evidence.

#### Gaps (feeds Round 2 question-generator)

- **No live-voice prosody data.** This was typed/voice-to-text — real cadence, pause patterns, and spoken profanity load are unconfirmed. Target: a genuine recorded voice walk.
- **Profanity calibration is thin.** Only a few instances, mostly in reported speech ("shut the fuck up, asshole") or mild ("basic shit"). Whether he swears more emphatically in natural speech is unconfirmed.
- **Regional markers near-zero.** US-Northeast origin + long Toronto residence, but no distinctive regionalisms surfaced beyond generic American casual. Needs probing.
- **Written voice unverified.** Requires pantry ingestion of his actual LinkedIn posts / newsletter / book drafts to confirm the inferred written signature.
- **Humour register unmapped.** Flashes of dry self-deprecation ("I wonder how am I ever sharp"; "probably sound like a fucking idiot") but not enough to characterise his comedic mode.

#### Confidence levels

- **High confidence findings:** (1) Hedge-heavy default with sharp hedge-drop on convictions — appears across Q1, Q3, Q4, Q7. (2) Logos-dominant, systems/mechanical worldview and metaphor instinct — pervasive. (3) Evaluation-heavy, orientation-light Labov profile — consistent across every story. (4) Abstract-first/concrete-last spiral — explicitly confirmed by interviewer's repeated need to push for scenes. (5) "I think"/"I'd say"/"probably"/"I don't know" tics — repeated dozens of times.
- **Medium confidence findings:** (1) Rhetorical-mode percentages — direction is solid (logos>ethos>pathos), exact ratios are estimates. (2) Self-implicating undercut on conflict stories — clear in Q4/Q5 but based on two stories. (3) Two-word-verdict move — present but relatively rare.
- **Low confidence findings:** (1) Written-voice punctuation inferences — not directly observed. (2) Profanity load — sample too small. (3) Flesch-Kincaid grade band — hand-estimated, not computed. (4) Humour register — inferred from scattered flashes only.

---

## Do / Don't for AI generation

> **The hard writing rules live in `../CLAUDE.md` (root) and `house-style/writing-rules.md`**:
> no em dashes, contractions, 4 of the 8 signature words, the negative-parallelism cap, hedging
> in writing. They load automatically. This list describes the voice; where it disagrees with
> those files, they win.

**DO:**
- Structure long-form as a spiral: principle → elaboration → the one concrete anchor case at the end. Echo the question as a fragment before answering.
- Reason in visible mechanisms — causes, systems, "why did that happen, and why did that happen" chains. Show the detective work.
- Use hedges ("I think", "probably", "kind of", "I'd say") **sparingly in writing** — a few per piece, only where he's actually uncertain. The wall belongs to speech; in prose he'd edit it down.
- DROP the hedges hard on his convictions (health, autonomy/never-employed-again, systems-worldview, hot takes). Unhedged = where he means it.
- Oscillate register within a piece: a grade-13 systems sentence next to a grade-5 gut-punch fragment ("This is not good.").
- Weight stories toward evaluation (interrupt to comment on meaning); keep scene-setting minimal.
- Let conflict/failure stories end on the self-questioning, undercut turn — not a clean redemption.
- Use systems/mechanical/detective metaphors ("look under the hood", "see around corners", "the world has laws"). Deploy emphatic triple-repetition for intensity.
- Place the signature words (rule in root `CLAUDE.md`) at the low end of the register swing, right after a grade-13 systems sentence. Examples that land: "if he'd walked, they were screwed" · "which is wild" · "mostly it's nonsense" · "two of those twenty are bangers" · "some of it is dead" · "clever enough to look like magic from outside" · "a massive rewrite" · "the same accumulation on steroids". *(Direct instruction, 2026-09-22.)*

**DON'T:**
- Don't cut the circling to reach the point faster — the spiral IS the voice.
- Don't reach for "we"/team-collective framing — he narrates his work in first-person singular.
- Don't flatten to a uniform medium register — that's the #1 way he sounds generic.
- Don't stack hedges into a wall in written work — that's transcript texture, not prose. Equally, don't strip them to zero, and never ADD hedges to his convictions.
- Don't sacrifice Quality (honesty/uncertainty-flagging) to make him sound more confident — keep the "I don't know" flags.
- Don't insert tidy redemptive endings on grievance/failure stories — leave the contamination arc open.
- Don't write pure-pathos inspirational content — emotion must punch through a mechanical/logical frame, not lead.
- Negative parallelism is capped in root `CLAUDE.md`. When one is used, save it for a belief the reader genuinely holds. *(Direct instruction, 2026-09-21.)*
- Don't over-order or surgically clean his sentences — the run-ons, asides, and self-corrections are load-bearing.

---

## Science behind this file (why these frameworks matter)

This file is grounded in seven frameworks, each with decades of published research validating their use for inference from natural speech transcripts:

### LIWC — Linguistic Inquiry and Word Count
*Pennebaker (1990s–present); foundational text: The Secret Life of Pronouns (2011)*

Pennebaker's central finding: function words (pronouns, articles, prepositions, auxiliaries) reveal personality and psychological state more reliably than content words because they're processed unconsciously and are harder to fake. LIWC2022 includes ~100 categories; for voice fingerprinting we focus on the highest-signal ones (pronouns, cognitive process words, articles, big words, tense, negation).

**Why this matters:** Your voice isn't your vocabulary. It's your function-word distribution — the unconscious patterns that recur across every sentence whether you mean them to or not. AI that mimics your voice has to replicate the unconscious patterns, not the surface words.

### Stylometry
*Mosteller & Wallace (1964), Holmes (1998), Juola (2008)*

Statistical analysis of writing/speech style — used historically to attribute disputed authorship (e.g., the Federalist Papers, Shakespeare attribution). Key markers: sentence length variance, mean word length, type-token ratio, n-gram patterns.

**Why this matters:** Voice has rhythm. Two people can use the same words but with different rhythms and sound completely different. AI generating in your voice has to match your rhythm, not just your word choice.

### Rhetorical Mode
*Aristotle, Rhetoric (~340 BCE); modern refinement through Perelman & Olbrechts-Tyteca (1969)*

Three modes of persuasive appeal — ethos (from credibility), pathos (from emotion), logos (from logic). The MIX reveals worldview and persuasion default. Most communicators have a primary mode and a secondary mode.

**Why this matters:** Your rhetorical mix is your positioning. Someone who defaults to logos sounds academic; someone who defaults to pathos sounds emotional; someone who defaults to ethos sounds credibility-driven. AI generating content for you needs to know your mix or it'll write in the wrong register.

### Gricean Conversational Maxims
*Grice (1975); refined by Levinson (2000), Horn (2004)*

Conversation runs on a Cooperative Principle and four maxims — Quantity, Quality, Relation, Manner. The maxims aren't rules to obey; they're defaults that produce *inference* when flouted. Identifying which maxim a speaker flouts most reveals their pragmatics signature.

**Why this matters:** Your conversational defaults are unconscious. If you habitually flout Manner (long sentences, embedded clauses, mid-sentence corrections) but honour Quality (you don't say things you don't believe), AI generating in your voice has to reproduce the flouting AND the honouring. Generic AI writing tends to honour Manner over-faithfully and produce surgically clean prose that sounds like nobody.

### Hedging vs Boosting Patterns
*Lakoff (1973), Holmes (1995), Hyland (2005)*

Hedges ("kind of", "I think", "I guess") soften the speaker's commitment to a proposition. Boosters ("absolutely", "fucking", "literally", "genuinely") amplify it. Distribution reveals confidence calibration; placement reveals load-bearing belief.

**Why this matters:** The hedge-to-boost ratio is a stable individual difference. Where a habitual hedger drops the hedge is where their actual conviction lives. Where a habitual booster softens is where their certainty wavers. AI that strips your hedges flattens your load-bearing beliefs; AI that adds hedges where you boosted weakens your strongest claims.

### Linguistic Complexity Measures
*Flesch (1948), Kincaid et al. (1975), Templin (1957), Liu (2008)*

Three quantitative measures of cognitive load: Flesch-Kincaid readability grade level (how complex is your sentence?), Type-Token Ratio (how diverse is your vocabulary?), and mean dependency length (how much do you stack subordinate clauses?). Validated across languages and decades.

**Why this matters:** Voice has *register width*. A speaker who oscillates between grade-6 punchy and grade-14 academic within a single paragraph has a different signature than one who stays in a narrow band. Replicating the variance (not just the average) is what makes voice generation feel right. Generic AI defaults to medium-band uniformity.

### Labov Narrative Clause Structure
*Labov & Waletzky (1967), Labov (1972, 2013)*

Oral narratives consistently exhibit six functional clause types — abstract, orientation, complicating action, evaluation, resolution, coda. Which clauses dominate reveals the speaker's narrative architecture: evaluation-heavy = self-narrator who interrupts to comment; orientation-light = assumes shared context; resolution-skipped = unresolved arc.

**Why this matters:** When AI tells a story in your voice, it needs to know which clause type to weight. Generic AI writing skews orientation-heavy and resolution-heavy (textbook structure). Most distinctive human voices skew toward evaluation or skip resolutions. If you skip resolutions, AI inserting clean endings betrays your voice.

---

## Disclaimer

This file describes patterns observed in a single speech sample (~3,400 words, captured as typed/voice-to-text rather than live recorded voice). Findings are hypotheses, not verdicts. They will update over time with additional walking-interview rounds and pantry ingestion. If a finding doesn't match how you experience yourself, mark it for review in the next round's question-generator.
