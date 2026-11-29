# Edition Workflow Checklist Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A per-client checklist on the admin dashboard for the 7 days before each send, with Send test / Mark good / Draft now / Redraft / Re-pick buttons and a per-edition Signoff.

**Architecture:** Steps are derived from synced state in a new `newsletter/workflow.py`. Buttons are staff-only POST views in `newsletter/views.py`. Draft now runs as a Huey task.

**Tech Stack:** Django 5.2, Unfold admin, Huey, Notion REST via httpx, pytest.

**Spec:** `docs/superpowers/specs/2026-11-28-edition-workflow-design.md`

## Global Constraints

- Window: checklist shows when `send_at - now <= 7 days`.
- Resets never touch articles outside the working set (`edition.articles` ∪ client's Reviewed), and never act on `sending/sent/partial`.
- Claims use filter-update (`.filter(pk, status__in=…).update(…)`), as in `send_due`.
- Fingerprint = sha256 of `html + "\0" + text + "\0" + subject + "\0" + preview` (hex, 64 chars).

## Review Focus

1. Reset while `send_due` is mid-claim → exactly one wins; tested in Task 3 (`test_reset_refuses_sending`).
2. Notion fails halfway through a reset → the edition stays `planning` with an error message, never back to approvable without a draft; tested in Task 3.
3. Draft now with zero Reviewed articles → skipped run, edition untouched; covered by existing `draft_client` skip test + Task 4.
4. Signoff with several paragraphs → each one a block, appended after Claude finishes; Task 2.
5. Edition edited in Notion after a test → checklist shows "edited since test"; Task 1/3.

---

### Task 1: Model fields, sync of signoff + content_hash

**Files:** `newsletter/models.py`, new migration `0006_workflow.py`, `newsletter/sync.py`, `newsletter/tests/test_sync.py`

**Produces:** `Edition.signoff`, `test_sent_at`, `test_ok_at`, `test_hash`, `content_hash`; `render.fingerprint(html, text, subject, preview) -> str`.

- [ ] Test `test_signoff_and_hash_mirrored`: sync sets `signoff` from Notion `Signoff`, and `content_hash == fingerprint(*render(blocks), subject, preview)`; frozen editions keep their hash.
- [ ] Implement; sync renders blocks once and uses them for both `links` and the hash.

### Task 2: Signoff in the draft, draft a given edition, scheduler guard

**Files:** `newsletter/harness.py`, `newsletter/tasks.py`, `prompts/draft.md`, draft SKILL.md (both copies), `notion-schema.md`, `README.md`, tests in `test_harness.py`, `test_tasks.py`

**Produces:** `harness.draft_client(client, edition=None)`; `tasks.draft_edition_task(edition_id)` (Huey, `lock_task("draft")`).

- [ ] Tests: `test_signoff_appended_after_draft` (append called with signoff paragraphs after the run, prompt says signoff given), `test_draft_given_edition` (uses that edition, no `create_page`), `test_retry_keeps_signoff`, `test_draft_not_due_when_drafted`.
- [ ] Implement. Prompt placeholder `{signoff}`; "(none)" = Claude writes it.

### Task 3: workflow.py — working set, clear letter, redraft/repick, send test

**Files:** new `newsletter/workflow.py`, `newsletter/notion.py` (`delete_block`), `newsletter/sending.py` (`send_test(edition) -> str`), `send_test` command uses it, new `newsletter/tests/test_workflow.py`

**Produces:** `working_set(e)`, `reset(e, to_status: "Reviewed"|"New") -> None` (raises `ValueError` if not claimable), `send_test(e)`, `mark_good(e)`, `steps(e, now) -> list[dict]`, `dashboard_edition(client, now)`.

- [ ] Tests: reset scoping (other Shared articles untouched), refuses sending/sent, clears body/fields/hashes, keeps Theme/Intro/Signoff; send_test sets `test_sent_at`/`test_hash`; steps reports next step and "edited since test".

### Task 4: Views, URLs, dashboard template

**Files:** `newsletter/views.py`, `config/urls.py`, `newsletter/admin.py` (`dashboard_callback`), `templates/admin/index.html`, `newsletter/tests/test_admin.py`

- [ ] Tests: dashboard shows checklist in window; each POST view requires staff, does its action, redirects with message; GET not allowed.
