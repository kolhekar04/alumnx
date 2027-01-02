from contextlib import contextmanager, nullcontext
import accounts
from time import monotonic
from math import ceil
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from chat_insights import message_time, RATINGS, Turn, measure_turn, show_insights
from knowledge_base import knowledge_base_ready
from job_search import clean_title


load_dotenv(Path(__file__).with_name(".env"), interpolate=False, encoding="utf-8-sig")

st.set_page_config(page_title="Alumnx Assistant", page_icon="🎓")

def remember_appearance():
    if st.session_state.dark_mode:
        st.query_params["appearance"] = "dark"
    else:
        st.query_params.pop("appearance", None)


dark_mode = st.sidebar.toggle(
    "Dark mode", key="dark_mode", value=st.query_params.get("appearance") == "dark",
    on_change=remember_appearance,
)
styles = Path(__file__).with_name("chat.css").read_text(encoding="utf-8-sig")
if dark_mode:
    styles += Path(__file__).with_name("dark.css").read_text(encoding="utf-8-sig")
st.html(f"<style>{styles}</style>")

if "messages" not in st.session_state:
    st.session_state.messages = []
if "upload_id" not in st.session_state:
    st.session_state.upload_id = 0


@contextmanager
def reply_status(label="Typing"):
    slot = st.empty()

    def show(text):
        slot.markdown(
            f'<div class="reply-progress" role="status">{text}'
            '<span aria-hidden="true"><i></i><i></i><i></i></span></div>',
            unsafe_allow_html=True,
        )

    try:
        show(label)
        yield show
    finally:
        slot.empty()


def reset_preview():
    st.session_state.pop("resume_preview", None)
    st.session_state.pop("fictional_profile", None)


def set_rating(index, key):
    st.session_state.messages[index]["turn"]["rating"] = st.session_state.get(key)


REQUIRE_LOGIN = os.getenv("ALUMNX_REQUIRE_SIGN_IN", "").lower() == "true" or os.getenv("RENDER") == "true"


def account_panel(signup=False):

    token = st.session_state.get("account_token")
    landing = REQUIRE_LOGIN and not token
    title = "Sign up" if signup else "Sign in"
    with nullcontext() if landing else st.expander("Saved chats" if token else "Sign in or create account"):
        if not token:
            if not REQUIRE_LOGIN:
                st.caption("Guest chats last for this session. Sign in to save a copy.")
            with st.form("account", clear_on_submit=True):
                email = st.text_input("Email")
                password = st.text_input("Password", type="password")
                if landing:
                    submitted = st.form_submit_button(title, type="primary", width="stretch")
                    login = submitted and not signup
                    register = submitted and signup
                else:
                    login = st.form_submit_button("Sign in")
                    register = st.form_submit_button("Create account")
            if landing:
                if st.button("Continue as guest", key="continue_guest", width="stretch"):
                    st.session_state.guest = True
                    st.session_state.start_chat = True
                    st.rerun()
                switch = "Already have an account? Sign in" if signup else "New here? Create account"
                if st.button(switch, type="tertiary"):
                    st.session_state.signup_view = not signup
                    st.rerun()
            if login or register:
                remaining = ceil(st.session_state.get("signup_after", 0) - monotonic())
                if register and remaining > 0:
                    st.warning(f"Check your inbox first. Please wait {remaining} seconds before requesting another signup email.")
                    return
                try:
                    token = accounts.authenticate(email, password, register=register)
                except accounts.RateLimited as error:
                    if register:
                        st.session_state.signup_after = monotonic() + (error.seconds or 60)
                    st.warning(str(error))
                    return
                except accounts.AccountError as error:
                    st.error(str(error))
                    return
                if token:
                    st.session_state.account_token = token
                    st.rerun()
                st.session_state.signup_after = monotonic() + 60
                st.info("Check your inbox and spam folder for a confirmation email, then sign in. Wait at least 60 seconds before requesting another email.")
            return

        st.caption("Save a copy of the visible conversation, including citations, job cards, ratings and usage. Uploaded files stay local. Clear chat only clears the current view.")
        try:
            if st.button("Save a copy", disabled=not st.session_state.messages):
                accounts.save_chat(token, st.session_state.messages)
                st.success("Chat saved.")
            chats = accounts.list_chats(token)
            if not chats:
                st.caption("No saved chats yet.")
                return
            def chat_label(chat_id):
                row = chats[chat_id]
                name = row.get("title") or " ".join((row.get("opening") or "").split())[:55]
                return name or "Untitled chat"

            selected = st.selectbox(
                "Recent chats", list(chats), format_func=chat_label, key="selected_chat"
            )
            row = chats[selected]
            started = row.get("started")
            stamp = datetime.fromisoformat(started or row["saved_at"])
            try:
                zone = ZoneInfo(st.context.timezone or "UTC")
            except (ZoneInfoNotFoundError, ValueError):
                zone = timezone.utc
            when = stamp.astimezone(zone).strftime("%d %b %Y, %I:%M %p %Z")
            with st.container(horizontal=True, vertical_alignment="center", gap="small"):
                with st.popover("Rename", icon=":material/edit:"):
                    with st.form(f"rename_{selected}"):
                        title = st.text_input("Chat name", value=chat_label(selected), max_chars=80)
                        if st.form_submit_button("Save name"):
                            accounts.rename_chat(token, selected, title)
                            st.rerun()
                with st.popover("", icon=":material/info:", help="Chat time"):
                    st.text(f"Started: {when}" if started else f"Saved: {when}. Start time unavailable.")
            if st.button("Open saved chat", help="Replace the current chat with this copy."):
                st.session_state.messages = accounts.load_chat(token, selected)
                st.rerun()
            if st.button("Delete saved copy"):
                accounts.delete_chat(token, selected)
                st.rerun()
        except accounts.AccountError as error:
            st.error(str(error))


guest = st.session_state.get("guest", False) and not st.session_state.get("account_token")
if REQUIRE_LOGIN and not guest and not st.session_state.get("account_token"):
    auth_css = Path(__file__).with_name("auth.css").read_text(encoding="utf-8")
    st.html(f"<style>{auth_css}</style>")
    with st.container(key="account_screen"):
        signup = st.session_state.get("signup_view", True)
        st.html("""
            <div class="account-intro">
                <div class="account-brand">
                    <div class="lab-mark" aria-hidden="true"></div>
                    <strong>Alumnx <span>Labs</span></strong>
                </div>
                <p>Explore Alumnx programs, find jobs and pick up where you left off.</p>
            </div>
        """)
        st.title("Sign up" if signup else "Sign in")
        account_panel(signup)
    st.stop()


with st.sidebar:
    st.html('<div class="brand">Alumnx<span> Assistant</span></div>')
    if st.session_state.pop("start_chat", False):
        st.session_state.workspace_view = "Chat"
    view = st.radio("Workspace", ["Chat", "Dashboard"], key="workspace_view", horizontal=True, label_visibility="collapsed")
    if guest:
        st.caption("Guest session · Messages and ratings stay in this session.")
        if st.button("End guest session", width="stretch", help="Clear guest activity and return to sign in."):
            st.session_state.clear()
            st.session_state.signup_view = False
            st.rerun()

if guest and view == "Dashboard":
    from dashboard import render_dashboard

    render_dashboard(st.session_state.messages, None, session_chats=st.session_state.get("guest_chats", []))
    st.stop()

with st.sidebar:
    if st.button("New chat", icon=":material/add:", use_container_width=True):
        if guest and st.session_state.messages:
            st.session_state.setdefault("guest_chats", []).append(st.session_state.messages)
        st.session_state.messages = []
        st.session_state.pop("selected_chat", None)
        st.session_state.upload_id += 1
        reset_preview()
        st.session_state.start_chat = True
        st.rerun()
    st.subheader("Resume")
    resume = st.file_uploader(
        "Upload your resume",
        type=["pdf", "docx"], key=f"resume_{st.session_state.upload_id}",
        help="Choose a PDF or DOCX file.", on_change=reset_preview,
    )
    if resume is not None:
        st.success(f"Attached: {resume.name}")
        st.caption("The file stays in this Streamlit session. Use only a fictional resume for demo matching.")
        if st.button("Preview skills locally"):
            from resume_match import preview_profile

            st.session_state.pop("resume_preview", None)
            try:
                st.session_state.resume_preview = preview_profile(resume.name, resume.getvalue())
            except ValueError as error:
                st.warning(str(error))

        profile = st.session_state.get("resume_preview")
        if profile:
            st.text(profile.summary())
            confirmed = st.checkbox(
                "This profile is fictional and safe to share", key="fictional_profile"
            )
            st.caption("Gemini and Alumnx Jobs receive only these skills and years. The Gemini proxy logs requests and replies.")
            if st.button("Find matching jobs", disabled=not confirmed, type="primary"):
                from chat_router import confirmed_match

                requested_at = datetime.now(timezone.utc).isoformat()
                with reply_status("Searching jobs"), measure_turn() as calls:
                    matches = confirmed_match(profile)
                st.session_state.messages.extend([
                    {"role": "user", "content": "Find jobs for the reviewed fictional profile.", "sent_at": requested_at},
                    {"role": "assistant", "content": matches["reply"], "jobs": matches.get("jobs", []),
                     "turn": Turn(category="Resume matching", usage=calls, created_at=datetime.now(timezone.utc)).model_dump(mode="json")},
                ])
                st.rerun()

    if st.button("Clear chat", disabled=not st.session_state.messages):
        st.session_state.messages = []

    st.subheader("Alumnx Jobs")
    use_jobs = st.toggle("Search jobs by keyword", help="Send a public role or skill to Alumnx Jobs.")
    st.subheader("Alumnx Q&A")
    use_kb = st.checkbox(
        "Enable program Q&A", disabled=use_jobs,
        help="Ask public questions only. The Gemini proxy logs requests and replies.",
    )

    if st.session_state.pop("logout_warning", False):
        st.warning("Signed out locally. Supabase logout could not be confirmed.")
    if st.toggle("Search PDF locally", help="Search exact text in the sidebar only. No Gemini requests for PDF lookup."):
        st.caption("PDF matches appear here only. This search uses no Gemini. For chat answers, turn on Enable program Q&A or Auto-route public messages. Chat uses Gemini to embed the question and generate an answer from the indexed knowledge base.")
        from source_search import render_source_search

        render_source_search()
    use_auto = st.toggle(
        "Auto-route public messages", value=guest, disabled=use_jobs or use_kb,
        help="Turn off the manual modes first. Public program questions go to Gemini. Only recognized job keywords go to Alumnx Jobs.",
    ) and not (use_jobs or use_kb)
    token = st.session_state.get("account_token")
    if token and st.button("Sign out", use_container_width=True):
        try:
            accounts.sign_out(token)
        except accounts.AccountError:
            st.session_state.logout_warning = True
        st.session_state.pop("account_token", None)
        st.session_state.messages = []
        st.session_state.pop("selected_chat", None)
        st.session_state.upload_id += 1
        reset_preview()
        st.rerun()

    if not guest:
        account_panel()
    if view == "Chat":
        show_insights(st.session_state.messages)

if view == "Dashboard":
    from dashboard import render_dashboard

    render_dashboard(st.session_state.messages, st.session_state.get("account_token"))
    st.stop()

kb_ready = use_kb and not use_jobs and knowledge_base_ready()
status = "Job search" if use_jobs else "Program Q&A" if kb_ready else "Demo chat"
if use_kb and not use_jobs and not kb_ready:
    status = "Knowledge base unavailable"
if use_auto:
    status = "Auto chat"
with st.container(key="chat_header", width="content"):
    st.html(
        '<div class="profile"><div class="avatar">A</div>'
        f'<div><strong>Alumnx Assistant</strong><br><small>{status}</small></div></div>'
    )

if use_auto:
    st.info("Auto chat · Ask a public program question or type Find Python jobs. Gemini logs program questions and replies. Resume matching requires sidebar confirmation.")
elif use_jobs:
    st.info("Live job search · Enter a role or skill. Only the keyword goes to Alumnx Jobs.")
elif kb_ready:
    st.info("Alumnx Q&A preview · Ask public program questions only. Gemini processes these questions. Use the sidebar to match a fictional resume.")
elif use_kb:
    st.warning("The knowledge base is unavailable. Check that the Supabase migration and index are active.")
else:
    st.info("Demo chat · Replies are scripted. Enable Alumnx Q&A in the sidebar to ask about the programs.")

if not st.session_state.messages:
    with st.chat_message("assistant"):
        if use_auto:
            st.write("Ask about the Talent Hunt, find jobs by skill, or ask how to match a fictional resume.")
        elif use_jobs:
            st.write("Which role or skill should I look for? Try Python or Data Engineer.")
        elif kb_ready:
            st.write("Hi! Ask about the AI FDE Accelerator, its curriculum, or the Talent Hunt.")
        else:
            st.write("Hi! Ask a career question to try the chat, or attach a resume in the sidebar.")

for index, message in enumerate(st.session_state.messages):
    with st.container(key=f"bubble_{message['role']}_{index}"), st.chat_message(message["role"]):
        sources = message.get("sources", [])
        if sources:
            st.text(message["content"])
        else:
            st.write(message["content"])

        for job in message.get("jobs", []):
            with st.container(border=True):
                st.text(clean_title(job["title"]))
                st.caption(job["details"])
                if job.get("reason"):
                    st.caption(job["reason"])
                st.link_button("Apply on Alumnx", job["url"])

        turn = message.get("turn") if message["role"] == "assistant" else None
        clock = message_time(message, st.context.timezone)
        if sources or turn or clock:
            with st.container(key=f"reply_actions_{index}", horizontal=True, vertical_alignment="center", gap="small"):
                if sources:
                    with st.popover("Sources", icon=":material/menu_book:", key=f"sources_{index}"):
                        for source in sources:
                            st.caption(f"{source['heading']} · {source['source']}, p. {source['page']} · {source['version']}")
                if turn:
                    rating_key = f"feedback_{index}_{turn['id']}"
                    with st.popover(
                        "Rated" if turn.get("rating") else "Rate",
                        icon=":material/check_circle:" if turn.get("rating") else ":material/star_outline:",
                        key=f"rate_{index}",
                    ):
                        st.pills(
                            "Rate this reply", RATINGS, default=turn.get("rating"),
                            key=rating_key, on_change=set_rating, args=(index, rating_key),
                        )
                if clock:
                    st.html(f'<div class="timestamp">{clock}</div>')


placeholder = "Enter a job title or skill" if use_jobs else "Type a message"
if prompt := st.chat_input(placeholder, disabled=use_kb and not use_jobs and not kb_ready):
    question = {"role": "user", "content": prompt, "sent_at": datetime.now(timezone.utc).isoformat()}
    st.session_state.messages.append(question)
    with st.container(key="bubble_user_pending"), st.chat_message("user"):
        st.write(prompt)
    sources = []

    jobs = []
    calls = []
    category = "Demo chat"
    search_metadata = {}
    if use_auto or use_jobs or kb_ready:
        from chat_router import respond

        mode = "auto" if use_auto else "keyword" if use_jobs else "program"
        with reply_status() as show_status, measure_turn() as calls:
            result = respond(prompt, mode, st.session_state.messages[:-1], on_search=lambda: show_status("Searching jobs"))
        category = result["category"]
        if category == "Job search" and result.get("keyword") and len(result["keyword"]) <= 80:
            search_metadata["job_keyword"] = result["keyword"]
        reply = result["reply"]
        jobs = result.get("jobs", [])
        sources = result.get("sources", [])
        if sources and result.get("query") == prompt.strip():
            question["kb_topic"] = True
    elif resume is not None:
        reply = (
            "Demo reply: Your resume is attached. Click Preview skills locally in the sidebar "
            "to review a fictional profile and find matching jobs."
        )
    else:
        reply = (
            "Demo reply: Your message is in this session's chat history. "
            "You can also try attaching a PDF or DOCX resume in the sidebar."
        )

    st.session_state.messages.append({
        "role": "assistant", "content": reply, "sources": sources, "jobs": jobs, **search_metadata,
        "turn": Turn(category=category, usage=calls, created_at=datetime.now(timezone.utc)).model_dump(mode="json"),
    })
    st.rerun()
