# Alumnx AI Assistant

Alumnx Assistant is a Streamlit demo with session-based chat history and PDF or DOCX resume attachments. The chat uses scripted replies and runs without credentials. Streamlit holds attachments in server memory for the session. The demo leaves their contents unread, saves no copy to disk, and makes no model calls. Reloading the page starts a new session.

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

## Checks during development

Run the offline suite after each change, before moving on to the next integration.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

These tests cover demo chat history, session isolation, both resume attachment formats, Gemini proxy settings, embedding dimensions, and smoke-check error handling. They require no credentials and make no external requests. For each live integration, check it with a small non-sensitive input as soon as it is wired up. Start with the standalone Gemini smoke command or the pgvector check above. A skipped live check stays pending until the service can be verified.

## Next milestones

See [ARCHITECTURE.md](ARCHITECTURE.md) for routing, retrieval, job search, persistence, and analytics plans. Retrieval requires the official Alumnx Knowledge Base and a Supabase project with pgvector. Job search requires the personal `ALUMNX_MCP_URL`. The demo runs independently of these integrations.
