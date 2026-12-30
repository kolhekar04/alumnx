# Alumnx AI Assistant architecture

## Gemini key setup

- Use the official Python SDK (`google-genai`) and `python-dotenv` for local setup. Read `GEMINI_FDE_TALENT_HUNT_KEY` from the environment. Initialize `genai.Client` with that key and `http_options={"base_url": "https://fde-talent-hunt-geminikeys.onrender.com"}`. Use the configured client for generation and embeddings, including model calls inside LangGraph nodes.
- Use `gemini-3.5-flash-lite` for one short, non-sensitive credential smoke test, following the organizer's setup example. Use `gemini-3.1-flash-lite` as the app default, following the revised submission and the organizer's supported model list. Verify that model with one short request when the key is configured. If either request fails, report its error category and keep the local app runnable.
- Use `gemini-embedding-2` for passages and queries. Send one text per embedding request. Use the same model and vector dimension for indexing and search, and re-index if either changes. The initial shared dimension is 768.
- Keep `.env` out of Git and use placeholders in `.env.example`. Keep the key and personal MCP URL out of logs and command output.
- The organizer proxy supports text, function calling, and text embeddings. It allows 30 requests per minute, 200 KB per request, and 4,096 output tokens including thinking, with a ₹50 monthly budget. Trim history, pace indexing, and distinguish rate limits from exhausted budget. Treat a quota response without a clear cause as ambiguous.
- The proxy logs requests and replies. Use fictional resumes and non-sensitive inputs for model tests and traces. Parse documents locally and keep personal or confidential text out of proxy requests.

## 1. UI and persistence

Use Python and Streamlit for a WhatsApp-inspired chat and analytics dashboard. Use Supabase Auth for sign-in and Supabase PostgreSQL for conversations, messages, feedback, sentiment, and usage. Use row-level access rules so users can reopen their own chats. Render is the planned host.

## 2. LangGraph and program Q&A

Route messages to knowledge-base Q&A, keyword job search, or resume matching. Load recent conversation context and ask a short question when the intent is unclear. Answer factual Alumnx questions using only retrieved passages and cite the supporting section. When the answer is missing, say “I couldn't find that information in the Alumnx Knowledge Base.”

## 3. Retrieval

Manually ingest the official Alumnx Knowledge Base. Split at headings and group complete paragraphs, bullets, or table rows into chunks of at most 400 tokens. Allow up to 60 tokens of overlap within a section and repeat table headers when splitting tables. Store heading, source, document version, and chunk ID with each embedding. Use pgvector cosine search to retrieve the top four passages from the active version. Refresh manually at first.

## 4. Resume and job search

Parse PDF and DOCX locally. Use `search_jobs_by_keyword` for keyword requests and `search_jobs_by_resume` for resume requests. Connect to the Alumnx Jobs portal through a server-side MCP client using `ALUMNX_MCP_URL`. Read both input schemas from the server before calling either tool. Allow only those two search tools.

For fictional demo resumes, use Flash-Lite to extract skills and experience and explain rankings alongside explicit skill and experience rules. Preserve the exact portal links. Distinguish no matches from a failed search.

## 5. Analytics and evaluation

Collect Happy, Neutral, or Not happy on responses. Show human ratings and AI-inferred conversation sentiment with their source labels. Track question categories, provider-reported tokens by stage, and estimated costs by query and conversation. Use pytest, LangSmith with non-sensitive test data, and manual review. Check whether retrieval found the expected passage separately from whether the answer used it correctly. Use fictional resumes and saved job examples for repeatable ranking checks.

## First milestone

- Finish and verify the Streamlit demo chat with session history and PDF or DOCX upload.
- Keep placeholder replies labeled as demos until retrieval is connected.
- Add the configured Gemini client and a standalone smoke-test command.
- Document local setup and run commands, keep `.env` ignored, and provide `.env.example`.
- Verify Streamlit startup. Run the two small Gemini checks only when the key is already configured. Report what works and identify remaining credentials and source data.
