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

The first Q&A index uses reviewed program passages from the Alumnx AI Labs Company and Program Overview. Each result cites the section and page. The seed covers the Accelerator, curriculum, mentorship, and Talent Hunt, so coverage is limited to those reviewed passages. Keep personal or confidential material out of the seed and Q&A inputs.

With the Gemini key and Supabase API settings already in `.env`, use the following setup once to index the passages. For direct migrations, add the **Session pooler** URI from Supabase Connect as `SUPABASE_DB_URL` in local `.env`.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m index_knowledge_base --apply
.\.venv\Scripts\python.exe -m verify_knowledge_base
```

For dashboard-only setup, run `index_knowledge_base` without `--apply` to create the ignored `.alumnx/load_knowledge_base.sql` file. In Supabase SQL Editor, run `supabase/001_knowledge_base.sql` first, then the generated load file. Run the verifier after activation. If a direct migration fails after the load file is written, retry with `index_knowledge_base --apply-existing` to reuse the embeddings. Update the reviewed seed and re-index when the source changes. A change in embedding dimension also requires a schema migration.

Start Streamlit and toggle **Enable program Q&A** in the sidebar. Try **What does the Standard AI FDE Accelerator plan cost including GST?** The verifier checks the retrieved pricing passage separately from whether the generated answer cites it.

## Live job search

Set `ALUMNX_MCP_URL` in local `.env` and enable **Search jobs by keyword** in the sidebar. Enter a short public role or skill such as **Python**. Each search reads the MCP tool schema, calls only `search_jobs_by_keyword`, and shows up to five results with original application links. This mode takes precedence over program Q&A. Chat history and attachments stay out of the keyword request.

## Resume matching

Upload a fictional PDF or DOCX and click **Preview skills locally**. The local preview uses a fixed skill list and the largest explicit whole-year duration in the document. Check it before sharing, especially if the resume lists several project durations. Text-based PDFs up to 10 pages and files up to 5 MB are supported. Scans need a text-based copy.

Confirm the fictional profile and select **Find matching jobs**. Gemini extracts the structured skills and years from the preview. If the extracted values differ from the preview, the search stops. Alumnx Jobs receives the confirmed skill and experience summary via the resume tool. The original document and chat history stay local. The Gemini proxy logs requests and replies.

Up to five portal results are ranked locally. Each shared skill adds one point. Experience inside the advertised range adds one point, outside subtracts one, and missing or unrecognized ranges have no effect. Ties preserve portal order. Each result keeps its original application link.

## Checks during development

Run the offline suite after each change, before moving on to the next integration.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

These tests cover demo chat history, session isolation, both resume attachment formats, Gemini proxy settings, embedding dimensions, and smoke-check error handling. They require no credentials and make no external requests. For each live integration, check it with a small non-sensitive input as soon as it is wired up. Start with the standalone Gemini smoke command or the pgvector check above. A skipped live check stays pending until the service can be verified.

## Next milestones

See [ARCHITECTURE.md](ARCHITECTURE.md) for routing, retrieval, job search, persistence, and analytics plans. Retrieval requires the official Alumnx Knowledge Base and a Supabase project with pgvector. Job search requires the personal `ALUMNX_MCP_URL`. The demo runs independently of these integrations.
