# Inline document indexing implementation plan

> Use the Superpowers executing-plans skill for inline implementation and test-driven development for the regression cases below.

## Goal

Let a grader register, upload a PDF, and get a cited answer using only the deployed website on PythonAnywhere Free. A successful upload makes the PDF searchable immediately.


## Architecture

Add a validated Django setting, `DOCUMENT_INDEXING_MODE`, with `inline` as the default when the setting is absent. Keep `queued` as an explicit opt-in for deployments that run a worker. Both modes use the same embedding model and index format. Inline mode computes the index before opening a transaction and commits the source and chunks together. The existing worker remains available for queued deployments.

## 1. Share index preparation and publishing

- [x] In `knowledge/rag/indexing.py`, extract index preparation from `index_source`. Given text and the embedder, compute the digest, split the text, and validate the resulting vectors using the current rules. Return the metadata and prepared passages.
- [x] Reuse the publishing code for both the worker and inline upload. Keep the worker's conditional content and lease checks. Inline upload creates the source, sets the index metadata, and inserts the chunks in one short transaction. Compute embeddings before that transaction so SQLite writes stay brief.
- [x] Test that the resulting source passes the existing index validator and that a chunk-insert failure leaves no uploaded source or partial index.

## 2. Connect inline mode to upload and retry

- [x] Test that an unset `DOCUMENT_INDEXING_MODE` indexes the PDF on the upload request with no worker running or job left pending. Select `queued` explicitly in the existing worker tests.
- [x] In `knowledge/views.py`, use the production embedder and shared preparation code during a valid inline upload POST. Confirm success only after commit. Route the user to the existing document preview and show **Ready to search**.
- [x] In inline mode, tell users they may need to wait for the upload to finish. Prevent accidental double submission in the page when JavaScript is available. Keep the normal form usable without JavaScript.
- [x] If the model cannot load or indexing fails, show a clear upload error, tell the user to select the PDF again, and log a safe reason code. Ask users to check Documents before resubmitting if their connection timed out after a possible commit.
- [x] Make the existing authorized retry action index saved sources synchronously in inline mode. Label the action **Index now** for legacy queued documents. Allow owners and authorized staff for unowned demo profiles to recover saved records from Documents, including records still marked Processing by the previous deployment. Leave any existing chunks intact on failure. Clear the old queue fields after successful publication using a conditional update so a concurrent change cannot publish stale chunks.
- [x] Test first-request success, model failure, transaction rollback, inline retry of a legacy pending record, and denial for an unauthorized retry. Keep the queued-mode tests.

## 3. Roll out and verify

- [x] Document the shared web app virtualenv, production database settings, and Web tab reload in README. Deploy with the indexing mode unset. If an earlier deployment started a worker, stop it before switching to inline mode. This design requires no new schema migration.
- [ ] The deployment owner must resolve the current embedding-model error, run `prepare_embeddings` successfully in the web app virtualenv, and verify that the web process can load the cached model and reach Gemini before handing the site to graders.
- [ ] Before grading, clear any stale or pending uploads on profiles graders will use. The deployment owner can run a one-time backfill. Owners can also recover existing documents with **Index now** in Documents. A grader starting with a fresh account only needs to upload and ask.
- [x] From `TheRecord/`, run `../.venv/bin/python manage.py test` and `../.venv/bin/python manage.py makemigrations --check --dry-run`.
- [ ] With no indexing mode configured and no worker or console running, open the deployed site in a private browser window. Register a fresh non-staff account, upload a synthetic PDF, confirm the successful response shows **Ready to search**, then ask a question and verify the answer cites that PDF. Complete the entire check through the website without admin access, shell access, or manual indexing. Repeat with a cold web process and the largest representative PDF. Record the upload duration separately from chat latency. Treat request timeouts or unacceptable blocking of the single web worker as a reason to revisit the upload limit or deployment model before relying on inline mode.

Local verification used real embeddings and live Gemini with a fresh account and no worker. PythonAnywhere setup and the deployed grading check are still pending.
