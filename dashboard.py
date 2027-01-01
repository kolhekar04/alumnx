"""Private dashboard for the current conversation or recent saved copies."""

from collections import Counter
from decimal import Decimal
from html import escape

import streamlit as st

import accounts
from chat_insights import RATINGS, Turn, conversation_tone, estimated_inr


def collect_turns(chats):
    """Read newest snapshots first. Multiple copies of a turn count once."""
    seen = set()
    turns = []
    for label, messages in chats:
        for message in messages:
            if message["role"] != "assistant" or not message.get("turn"):
                continue
            turn = Turn.model_validate(message["turn"])
            if turn.id not in seen:
                turns.append((label, turn))
                seen.add(turn.id)
    return turns


def summarize(turns):
    queries = []
    stages = []
    costs = []
    for number, (label, turn) in enumerate(turns, 1):
        estimates = [estimated_inr(call) for call in turn.usage]
        cost = None if None in estimates else sum(estimates, Decimal(0))
        costs.append(cost)
        queries.append({
            "Query": number, "Chat": label, "Category": turn.category, "Rating": turn.rating or "Unrated",
            "Calls": len(turn.usage), "Est. INR": float(cost) if cost is not None else None,
        })
        for call, estimate in zip(turn.usage, estimates, strict=True):
            stages.append({
                "Query": number, "Stage": call.stage, "Model": call.model,
                "Input": call.inputs, "Output incl. thinking": call.outputs,
                "Reported tokens": call.total, "Billable characters": call.characters,
                "Est. INR": float(estimate) if estimate is not None else None,
            })
    total = None if None in costs else sum(costs, Decimal(0))
    return queries, stages, total


def bars(counts, colors):
    total = sum(counts.values())
    for (label, value), color in zip(counts.items(), colors):
        percent = 100 * value / total if total else 0
        st.html(
            f'<div class="insight-row"><span>{escape(label)}</span><b>{value}</b></div>'
            f'<div class="insight-track"><div style="background:{color};width:{percent:.2f}%"></div></div>'
        )


def render_dashboard(messages, token):
    with st.container(key="dashboard"):
        st.title("Chat dashboard")
        scope = st.radio("View activity", ["Current chat", "Saved chats"], key="insights_scope", horizontal=True)
        if scope == "Saved chats":
            if not token:
                st.info("Sign in from the sidebar to view your saved chats.")
                return
            try:
                chats = accounts.dashboard_chats(token)
            except accounts.AccountError as error:
                st.error(str(error))
                return
            if not chats:
                st.info("Choose Save a copy from the sidebar to start your saved history.")
                return
            selected = st.selectbox("Conversation", ["All recent copies", *[label for label, _ in chats]])
            if selected != "All recent copies":
                chats = [(label, items) for label, items in chats if label == selected]
            st.caption("Your latest 50 saved copies. Each reply counts once using its newest saved rating. Tone is measured for each copy.")
        else:
            chats = [("Current chat", messages)]
            st.caption("This session only. Sign in and save a copy to keep your ratings and usage.")

        turns = collect_turns(chats)
        if not turns:
            st.info("Send a message in Chat to see your first results here.")
            return
        queries, stages, total = summarize(turns)
        ratings = Counter(turn.rating for _, turn in turns if turn.rating)
        categories = Counter(turn.category for _, turn in turns)
        scores = Counter(conversation_tone(items) for _, items in chats)
        reported = [row["Reported tokens"] for row in stages if row["Reported tokens"] is not None]
        with st.container(key="dashboard_totals"):
            metrics = st.columns(4)
            metrics[0].metric("Replies", len(turns))
            metrics[1].metric("Rated replies", f"{sum(ratings.values())} / {len(turns)}")
            metrics[2].metric("Reported tokens", f"{sum(reported):,}" if reported else "—")
            metrics[3].metric("Est. Gemini cost", f"₹{total:.6f}" if total is not None and stages else "—")
        if stages:
            st.caption(f"Token totals reported for {len(reported)} of {len(stages)} recorded calls. Missing rates or counts leave estimates blank.")
        else:
            st.caption("No Gemini usage recorded for these replies.")

        left, right = st.columns(2)
        with left, st.container(border=True):
            st.subheader("Question categories")
            bars(dict(categories.most_common()), ["#007c69"] * len(categories))
        with right, st.container(border=True):
            st.subheader("Your ratings")
            if ratings:
                bars({label: ratings[label] for label in RATINGS}, ["#008069", "#c48a28", "#ce594f"])
            else:
                st.caption("Choose Happy, Neutral or Not happy below a chat reply.")
        with st.container(border=True):
            st.subheader("Conversation tone")
            st.caption("Local VADER estimate from your messages. This is separate from your ratings.")
            st.write(" · ".join(f"{label}: {count}" for label, count in scores.items()))
        st.subheader("Usage details")
        query_tab, stage_tab = st.tabs(["By query", "By stage"])
        with query_tab:
            st.dataframe(queries, hide_index=True)
        with stage_tab:
            if stages:
                st.dataframe(stages, hide_index=True)
            else:
                st.caption("No model calls recorded.")
