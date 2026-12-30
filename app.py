import streamlit as st

from knowledge_base import knowledge_base_ready


st.set_page_config(page_title="Alumnx Assistant", page_icon="🎓")

if "messages" not in st.session_state:
    st.session_state.messages = []

with st.sidebar:
    st.header("Resume")
    resume = st.file_uploader(
        "Upload your resume",
        type=["pdf", "docx"],
        help="Choose a PDF or DOCX file.",
    )
    if resume is not None:
        st.success(f"Attached: {resume.name}")
        st.caption("The attachment is held in this session. Q&A does not read it.")

    if st.button("Clear chat", disabled=not st.session_state.messages):
        st.session_state.messages = []

    st.header("Alumnx Q&A")
    use_kb = st.checkbox(
        "Enable program Q&A",
        help="Ask public questions only. The Gemini proxy logs requests and replies.",
    )

st.title("Alumnx Assistant")
kb_ready = use_kb and knowledge_base_ready()
if kb_ready:
    st.info("Alumnx Q&A preview · Ask public program questions only. Gemini processes these questions. Resume matching and job search are still demos.")
elif use_kb:
    st.warning("The knowledge base is unavailable. Check that the Supabase migration and index are active.")
else:
    st.info("Demo chat · Replies are scripted. Enable Alumnx Q&A in the sidebar to ask about the programs.")

if not st.session_state.messages:
    with st.chat_message("assistant"):
        if kb_ready:
            st.write("Hi! Ask about the AI FDE Accelerator, its curriculum, or the Talent Hunt.")
        else:
            st.write("Hi! Ask a career question to try the chat, or attach a resume in the sidebar.")

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        sources = message.get("sources", [])
        if sources:
            st.text(message["content"])
            for source in sources:
                st.caption(f"{source['heading']} · {source['source']}, p. {source['page']} · {source['version']}")
        else:
            st.write(message["content"])

if prompt := st.chat_input("Type a message", disabled=use_kb and not kb_ready):
    question = {"role": "user", "content": prompt}
    previous_topic = next(
        (message["content"] for message in reversed(st.session_state.messages) if message.get("kb_topic")),
        "",
    )
    st.session_state.messages.append(question)
    sources = []

    if kb_ready:
        from qa_agent import ask_knowledge_base

        with st.spinner("Checking the Alumnx Knowledge Base…"):
            result = ask_knowledge_base(prompt, previous_topic)
        reply = result["reply"]
        sources = result.get("sources", [])
        if sources and result.get("query") == prompt.strip():
            question["kb_topic"] = True
    elif resume is not None:
        reply = (
            "Demo reply: Your resume is attached. Resume feedback will be available "
            "once the agent is connected."
        )
    else:
        reply = (
            "Demo reply: Your message is in this session's chat history. "
            "You can also try attaching a PDF or DOCX resume in the sidebar."
        )

    st.session_state.messages.append({"role": "assistant", "content": reply, "sources": sources})
    st.rerun()
