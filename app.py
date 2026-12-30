import streamlit as st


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
        st.caption("The attachment is held in this session. The demo does not read its contents.")

    if st.button("Clear chat", disabled=not st.session_state.messages):
        st.session_state.messages = []

st.title("Alumnx Assistant")
st.info("Demo chat · The agent is not connected. Replies are scripted.")

if not st.session_state.messages:
    with st.chat_message("assistant"):
        st.write("Hi! Ask a career question to try the chat, or attach a resume in the sidebar.")

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.write(message["content"])

if prompt := st.chat_input("Type a message"):
    st.session_state.messages.append({"role": "user", "content": prompt})

    if resume is not None:
        reply = (
            "Demo reply: Your resume is attached. Resume feedback will be available "
            "once the agent is connected."
        )
    else:
        reply = (
            "Demo reply: Your message is in this session's chat history. "
            "You can also try attaching a PDF or DOCX resume in the sidebar."
        )

    st.session_state.messages.append({"role": "assistant", "content": reply})
    st.rerun()
