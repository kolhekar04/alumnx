# Alumnx AI Assistant

Alumnx Assistant is a Streamlit app with session-based chat history, PDF or DOCX resume attachments, and a cited program Q&A preview. The scripted demo runs without credentials. Streamlit holds attachments in server memory for the session. The app reads an attachment locally when you request a preview and saves no copy to disk. Reloading the page starts a new session.

## Setup

From the project folder, create a virtual environment using Python 3.12 and install the dependencies. If `.venv` already exists, run only the install command.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Run the demo

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open http://localhost:8501 if Streamlit does not open it automatically. Enter a couple of messages to see the conversation history. Use the sidebar to attach a PDF or DOCX resume or clear the chat.

## Check Gemini credentials

Set `GEMINI_FDE_TALENT_HUNT_KEY` in your environment, or copy `.env.example` to `.env` if you do not have one and replace the Gemini placeholder there. The environment takes precedence over the local file. Git ignores `.env`.

```powershell
.\.venv\Scripts\python.exe -m smoke_test_gemini
```

With a key, the command sends one short fictional prompt per model to the organizer's proxy. It checks the example model (`gemini-3.5-flash-lite`) and the application default (`gemini-3.1-flash-lite`). It prints only status or error categories and exits with code 1 on failure. With no configured key, it reports a skip and makes no requests. The proxy logs requests and replies, so use only non-sensitive inputs for tests.

## Supabase and jobs setup

1. Open the [Supabase dashboard](https://supabase.com/dashboard), sign in, and create a project. When it is ready, open **Connect** and copy the **Project URL** and **Publishable key**. Save the URL as `SUPABASE_URL` and the publishable key as `SUPABASE_KEY` in the local `.env` file. Use the publishable key for future user-scoped access. See the [Supabase API key guide](https://supabase.com/docs/guides/getting-started/api-keys).
2. In the Supabase dashboard, go to **Database → Extensions** and enable `vector`. Check it in the SQL Editor with `select extversion from pg_extension where extname = 'vector';`. A returned version confirms that pgvector is enabled. See the [pgvector setup guide](https://supabase.com/docs/guides/database/extensions/pgvector).
3. Save the personal Alumnx Jobs endpoint under `ALUMNX_MCP_URL` in the same local `.env`. Leave the tracked `.env.example` as placeholders.

## Alumnx Q&A preview

The reviewed index covers all 17 pages of the Alumnx overview. The importer checks the body text against the PDF glyphs and the expected row counts for all 22 ruled tables. It keeps page numbers, column labels and section headings. The local archive includes contact fields and named testimonials. The published seed uses role labels and anonymous themes in place of names and direct testimonials. Direct contact addresses, phone numbers and invitation URLs stay in the local extraction.

To rebuild the reviewed edition, install the development requirements, then run the importer locally. Inspect the ignored draft before replacing the public seed. Review the layout and privacy rules before using a new edition.

```powershell
.\.venv\Scripts\python.exe -m import_overview "path-to-overview.pdf"
.\.venv\Scripts\python.exe -m import_overview --find-local "Interview calls"
Copy-Item .alumnx/review_seed.json kb_seed.json
```

For exact rows, direct contacts and original stories, turn on **Search PDF locally** and choose the same overview PDF. Select a page or enter a phrase. The server checks the file checksum against the local archive. This feature requires the ignored archive on the machine running Streamlit. The local search is for the document owner. It reads the full original text directly from the ignored archive without using the model. Keep the PDF, archive, and any personal search output private. Indexing caches matching embeddings locally by model, dimension, heading and content, so an interrupted run can resume with the same command.

With the Gemini key and Supabase API settings already in `.env`, use the following setup once to index the passages. For direct migrations, add the **Session pooler** URI from Supabase Connect as `SUPABASE_DB_URL` in local `.env`.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m index_knowledge_base --apply
.\.venv\Scripts\python.exe -m verify_knowledge_base
```

For dashboard-only setup, run `index_knowledge_base` without `--apply` to create the ignored `.alumnx/load_knowledge_base.sql` file. In Supabase SQL Editor, run `supabase/001_knowledge_base.sql` first, then the generated load file. Run the verifier after activation. If a direct migration fails after the load file is written, retry with `index_knowledge_base --apply-existing` to reuse the embeddings. Update the reviewed seed and re-index when the source changes. A change in embedding dimension also requires a schema migration.

Start Streamlit and toggle **Enable program Q&A** in the sidebar. Try **What does the Standard AI FDE Accelerator plan cost including GST?** The verifier checks the retrieved pricing passage separately from whether the generated answer cites it.

Run the optional live audit with the development dependencies installed. It checks the active database content against every reviewed passage and tests vector self-retrieval. Then it spends one query embedding per page on 17 public sample questions. The separate answer check verifies prices, the office address and the top-ten interview rule with their citations.

```powershell
.\.venv\Scripts\python.exe -m verify_overview
.\.venv\Scripts\python.exe -m verify_knowledge_base
```

## Automatic chat routing

Switch off **Search jobs by keyword** and **Enable program Q&A**, then turn on **Auto-route public messages**. Ask a public question like **Who gets interview calls in the Talent Hunt?**, then try **Find Python jobs**. The router picks a recognized role or skill for job search. If the role is unclear, it asks for one. For other public keywords use the dedicated keyword mode. Program questions may include the most recent relevant topic within the last three exchanges. A job or resume search resets that topic. Resume requests guide you to the local preview and require the fictional-profile confirmation before matching.

## Live job search

Set `ALUMNX_MCP_URL` in local `.env` and enable **Search jobs by keyword** in the sidebar. Enter a short public role or skill such as **Python**. Each search reads the MCP tool schema, calls only `search_jobs_by_keyword`, and shows up to five results with original application links. This mode takes precedence over program Q&A. Chat history and attachments stay out of the keyword request.

## Resume matching

Upload a fictional PDF or DOCX and click **Preview skills locally**. The local preview uses a fixed skill list and the largest explicit whole-year duration in the document. Check it before sharing, especially if the resume lists several project durations. Text-based PDFs up to 10 pages and files up to 5 MB are supported. Scans need a text-based copy.

Confirm the fictional profile and select **Find matching jobs**. Gemini extracts the structured skills and years from the preview. If the extracted values differ from the preview, the search stops. Alumnx Jobs receives the confirmed skill and experience summary via the resume tool. The original document stays local. Only the reviewed summary is sent for matching. The Gemini proxy logs requests and replies.

Up to five portal results are ranked locally. Each shared skill adds one point. Experience inside the advertised range adds one point, outside subtracts one, and missing or unrecognized ranges have no effect. Ties preserve portal order. Each result keeps its original application link.

## Sign-in and saved chats

Apply `supabase/002_saved_chats.sql` and then `supabase/003_chat_titles.sql` once in the Supabase SQL Editor. Enable email/password sign-in in Supabase Auth and configure the confirmation redirect for your app. The runtime uses the project URL, publishable key and the signed-in user's access token. Postgres restricts each account to its own copies.

Open **Sign in or create account** in the sidebar. After registration, confirm your email if prompted, then sign in. Choose **Save a copy** to store the current messages, citation labels and job cards. The file, extracted resume preview and full knowledge-base passages are excluded. Use **Saved chats** to open or delete a copy. Opening replaces your current conversation. The picker shows the 50 most recent copies by UTC time.

**Clear chat** clears session history. **Sign out** clears local chat and attachment state. Reloading or token expiry requires another sign-in. Saved copies remain until deleted or the account is removed.

## Private dashboard

Choose **Dashboard** from the sidebar. **Current chat** works for guests. **Saved chats** reads only your latest 50 private copies through Supabase and lets you focus on one copy. **Sample data** uses fixed fictional data and illustrative rates and is independent of both views.

Filter by an inclusive UTC date range. Older saved replies without timestamps use the copy's save date. Shared reply IDs count once using the newest saved rating. Copies sharing the first recorded reply count as one conversation. Each recorded assistant reply corresponds to a query. The recent questions table shows up to five prompts in the selected view. Question types use the recorded feature plus local keyword rules. Human ratings take priority and local VADER estimates fill in unrated questions. Estimates are separate from the ratings you submitted.

The trend shows reported tokens as a line and estimated INR as bars, grouped by date or by query for one day. Unreported counts and incomplete estimates stay blank. Expand the query and stage tables for details.

## Feedback and chat insights

Choose **Happy**, **Neutral**, or **Not happy** below a reply. Change or remove the rating in the same control. Open **Chat insights** in the sidebar for the active conversation. It lists query categories by feature, personal ratings and a separate local VADER tone estimate based on the average compound score of user messages. This English-language estimate can misread sarcasm and mixed languages. It makes no network calls.

The usage table shows provider-reported Gemini counts for query embedding, answer generation and resume extraction. Thinking tokens are included in output when reported. Some embedding replies omit counts. Empty cells mean unavailable. Estimates cover recorded Gemini responses only. Set the optional INR rates in `.env.example` in your own local `.env` using the organizer's rates, then restart Streamlit. With missing rates or units, the app leaves the cost unavailable. The estimate uses current rates whenever a chat is opened and excludes hosting, Supabase and portal charges.

**Save a copy** stores the ratings, categories and usage alongside the messages in your existing private snapshots. Tone is recalculated locally on opening. To retain a changed rating, save a new copy.

## Checks during development

Run the offline suite after each change, before moving on to the next integration.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

These tests cover demo chat history, session isolation, both resume attachment formats, Gemini proxy settings, embedding dimensions, and smoke-check error handling. They require no credentials and make no external requests. For each live integration, check it with a small non-sensitive input as soon as it is wired up. Start with the standalone Gemini smoke command or the pgvector check above. A skipped live check stays pending until the service can be verified.

## Release verification

Run these commands from the project root after installing the development dependencies.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m verify_knowledge_base
.\.venv\Scripts\python.exe -m verify_saved_chats
```

The offline tests replay the fictional profiles and saved job examples in `tests/fixtures/fictional_jobs.json`. Manual ranking review should check ties, missing experience, shared skills, and exact portal URLs. The knowledge-base verifier uses three public questions and checks the retrieved passages, supporting citations and required facts separately. The saved-chat check requires a local admin database URI. It inserts two temporary test identities inside a transaction, checks private access and rating/usage persistence under the authenticated role, then rolls back.

For optional LangSmith reporting, set `LANGSMITH_API_KEY` in the ignored local `.env` and run `.\.venv\Scripts\python.exe -m verify_knowledge_base --langsmith` instead of the plain verifier. This runs the public questions again. Only benchmark page identifiers and three boolean outcomes are included in the run data. Keep automatic request tracing disabled in the deployed app.

## Deploy to Render

1. Connect your GitHub repository in [Render Blueprints](https://dashboard.render.com/blueprints). Select the branch containing `render.yaml`. The blueprint uses a free Python web service and manual deployments after creation.
2. Supply the four prompted values privately in Render. Use the project URL, Supabase publishable key, organizer Gemini key and Alumnx Jobs endpoint. Keep `SUPABASE_DB_URL` and tracing credentials local. Configure pricing only if you have the organizer's confirmed rates.
3. In Supabase Authentication > URL Configuration, set the Site URL to your Render HTTPS address. Set the email-confirmation destination to the app root. Add any needed development redirect URL separately. Review who can register before sharing the hosted link, as signed-in users share the organizer's quota.
4. Check `/_stcore/health` and the app page. Sign in, ask a public program question, check the citation, rate it and save a copy. Sign out, sign in again, reopen the saved copy and confirm the rating. Verify keyword search and fictional matching, then delete the copy. The private full PDF reader requires the local archive and is unavailable on a clean host. Program retrieval uses Supabase.

Hosted mode opens the account page. Choose **Continue as guest** on either form for Auto chat, job search, fictional resume matching and read-only session or sample analytics. **End guest session** clears guest activity and returns to sign-in. Saved chats require an account. Local mode supports the guest demo. To test the gate in PowerShell, set `$env:ALUMNX_REQUIRE_SIGN_IN = "true"` before starting Streamlit. Remove the setting after the check with `Remove-Item Env:ALUMNX_REQUIRE_SIGN_IN`.
