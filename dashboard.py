"""Private activity, feedback and provider usage for the chat dashboard."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from html import escape
from random import Random
import re
from uuid import UUID

import streamlit as st

import accounts
from chat_insights import RATINGS, Turn, Usage, conversation_tone, estimated_inr


@dataclass
class Entry:
    label: str
    conversation: UUID
    day: date
    prompt: str
    turn: Turn


def activity(chats):
    """Prefer the newest saved revision, but count a shared reply only once."""
    seen = set()
    entries = []
    for label, messages in chats:
        saved = label.partition(". ")[-1]
        try:
            fallback = datetime.strptime(saved, "%d %b %Y, %H:%M:%S UTC").date()
        except ValueError:
            fallback = datetime.now(timezone.utc).date()
        root = None
        prompt = ""
        for message in messages:
            if message["role"] == "user":
                prompt = message["content"]
                continue
            if not message.get("turn"):
                prompt = ""
                continue
            turn = Turn.model_validate(message["turn"])
            root = root or turn.id
            if turn.id not in seen:
                day = turn.created_at.astimezone(timezone.utc).date() if turn.created_at else fallback
                entries.append(Entry(label, root, day, prompt, turn))
                seen.add(turn.id)
            prompt = ""
    return entries


def collect_turns(chats):
    return [(entry.label, entry.turn) for entry in activity(chats)]


def summarize(turns, price=estimated_inr):
    queries = []
    stages = []
    costs = []
    for number, (label, turn) in enumerate(turns, 1):
        estimates = [price(call) for call in turn.usage]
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
                "Query length (chars)": call.query_length,
                "Est. INR": float(estimate) if estimate is not None else None,
            })
    total = None if None in costs else sum(costs, Decimal(0))
    return queries, stages, total


def example_activity():
    """Local, deterministic preview. No session content or credentials."""
    rng = Random(18)
    samples = [
        ("Program Q&A", "What programs does Alumnx AI Labs offer?"),
        ("Job search", "Find Python developer jobs"),
        ("Program Q&A", "When does the next cohort start?"),
        ("Resume matching", "Which jobs fit this fictional resume?"),
        ("Program Q&A", "What is covered in week four?"),
        ("Clarification", "Can you explain that?"),
        ("Program Q&A", "Does the Standard plan include mock interviews?"),
    ]
    entries = []
    for i in range(25):
        day = date(2026, 12, 1) + timedelta(days=i)
        for chat in range(2 + i // 5 + rng.randrange(3)):
            root = UUID(int=len(entries) + 1)
            for _ in range(rng.randint(2, 5)):
                mode, prompt = rng.choice(samples)
                inputs, outputs = rng.randint(600, 3500), rng.randint(60, 680)
                calls = [] if mode in ("Job search", "Clarification") else [
                    Usage(stage="Answer" if mode == "Program Q&A" else "Resume extraction",
                          model="Example", inputs=inputs, outputs=outputs, total=inputs + outputs)
                ]
                turn = Turn(id=UUID(int=len(entries) + 1), category=mode, usage=calls,
                            rating=rng.choice(["Happy", "Happy", "Happy", "Neutral", "Not happy", None, None]))
                entries.append(Entry(f"{day} · Chat {chat + 1}", root, day, prompt, turn))
    return entries


def sample_price(call):
    return Decimal(call.inputs + 4 * call.outputs) / 100000


def category(entry):
    if entry.turn.category in ("Job search", "Resume matching"):
        return "Job opportunities" if entry.turn.category == "Job search" else "Resume matching"
    if entry.turn.category == "Program Q&A":
        if re.search(r"\b(admissions?|cohorts?|apply|deadlines?|eligibility|eligible|intake|registration)\b", entry.prompt, re.I):
            return "Admissions & cohorts"
        return "Programs & courses"
    return "Other"


def feedback(entry):
    if entry.turn.rating:
        return entry.turn.rating, "Human provided"
    tone = conversation_tone([{"role": "user", "content": entry.prompt}]) if entry.prompt else "Unrated"
    if tone == "Unrated":
        return "Unrated", "Unavailable"
    return {"Positive": "Happy", "Negative": "Not happy", "Neutral": "Neutral"}[tone], "Local VADER"


def money(value):
    if value is None:
        return "—"
    if 0 < value < .0001:
        return "<₹0.0001"
    return f"₹{value:,.4f}" if 0 < value < 1 else f"₹{value:,.2f}"


def percent(n, total):
    return round(n * 100 / total) if total else 0


def bars(counts, colors, wide=False):
    total = sum(counts.values())
    html = ""
    for (name, count), color in zip(counts.items(), colors):
        width = 100 * count / total if total else 0
        html += (
            f'<div class="dash-bar {"stacked" if wide else ""}" title="{count} of {total}">'
            f'<span>{escape(name)}</span><div class="dash-track">'
            f'<div style="background:{color};width:{width}%"></div></div>'
            f'<b>{percent(count,total)}%</b></div>'
        )
    return html


def distribution(entries, feedbacks):
    categories = Counter(category(item) for item in entries)
    ordered = dict(categories.most_common())
    for name in ("Programs & courses", "Job opportunities", "Admissions & cohorts", "Resume matching", "Other"):
        ordered.setdefault(name, 0)
    sentiment = Counter(label for label, _ in feedbacks)
    sources = Counter(origin for _, origin in feedbacks)
    total = sum(sentiment[label] for label in RATINGS)
    ring = []
    legend = ""
    offset = 0
    for label, color in zip(RATINGS, ("#0ea44b", "#ffc928", "#ef394a"), strict=True):
        end = offset + 100 * sentiment[label] / total if total else 0
        ring.append(f"{color} {offset}% {end}%")
        legend += (
            f'<div class="dash-key"><i style="background:{color}"></i>{label}'
            f'<b>{percent(sentiment[label], total)}%</b></div>'
        )
        offset = end
    fill = f"conic-gradient({','.join(ring)})" if total else "#e1f3ea"
    source_counts = {key: sources[key] for key in ("Human provided", "Local VADER")}
    st.html(
        '<div class="dash-panels"><section><h3>Question types</h3>'
        + bars(ordered, ["#006b5d", "#098875", "#28aa8f", "#62c3a6", "#97d6c0"])
        + '</section><section><h3>Sentiment distribution</h3><div class="dash-chart">'
        + f'<div class="dash-ring" style="background:{fill}"><div><b>{total:,}</b>Replies</div></div>'
        + f'<div class="dash-legend">{legend}</div></div></section>'
        + '<section><h3>Feedback source</h3>'
        + bars(source_counts, ["#007c69", "#5bc1a2"], wide=True)
        + '</section></div>'
    )


def trend_data(entries, queries):
    by_day = len({entry.day for entry in entries}) > 1
    points = defaultdict(list)
    for entry, row in zip(entries, queries, strict=True):
        key = entry.day.strftime("%d %b %Y") if by_day else f"Q{row['Query']}"
        points[key].append((entry.turn, row["Est. INR"]))
    result = []
    for label, values in points.items():
        tokens = [call.total for turn, _ in values for call in turn.usage if call.total is not None]
        costs = [cost for _, cost in values]
        result.append({
            "Period": label,
            "Tokens": sum(tokens) if tokens else None,
            "INR": sum(costs) if None not in costs and any(t.usage for t, _ in values) else None,
        })
    return result


def trend(data):
    if not any(row["Tokens"] is not None or row["INR"] is not None for row in data):
        st.caption("No reported usage yet. Try a program question to see Gemini activity.")
        return
    night = st.session_state.get("dark_mode", False)
    ink = "#d6e9e5" if night else "#244b43"
    layers = []
    for field, title, color, mark, side in (
        ("INR", "Estimated cost (INR)", "#36786b" if night else "#a1deca", {"type": "bar", "cornerRadiusTopLeft": 3, "cornerRadiusTopRight": 3, "size": 14}, "right"),
        ("Tokens", "Reported tokens", "#68efc5" if night else "#007864", {"type": "line", "point": {"filled": False, "fill": "#17292d" if night else "white", "size": 45}, "strokeWidth": 2.5}, "left"),
    ):
        if any(row[field] is not None for row in data):
            layers.append({
                "mark": dict(mark, color=color),
                "encoding": {"y": {"field": field, "type": "quantitative", "title": title,
                                   "axis": {"orient": side, "tickCount": 5, "grid": side == "left"}}},
            })
    st.vega_lite_chart({
        "data": {"values": data}, "height": 185, "layer": layers,
        "encoding": {
            "x": {"field": "Period", "type": "ordinal", "sort": None,
                  "axis": {"labelAngle": 0, "labelOverlap": True, "title": None}},
            "tooltip": [{"field": "Period", "type": "ordinal"}, {"field": "Tokens", "type": "quantitative"},
                        {"field": "INR", "type": "quantitative", "format": ".6f"}],
        },
        "resolve": {"scale": {"y": "independent"}},
        "background": "transparent",
        "config": {"view": {"stroke": None}, "axis": {"domain": False, "labelColor": ink,
                   "titleColor": ink, "gridColor": "#345054" if night else "#deefe8"}},
    }, use_container_width=True, theme=None)


def recent(entries, queries, feedbacks):
    body = ""
    icons = {"Happy": "☺", "Neutral": "•", "Not happy": "☹", "Unrated": "–"}
    for n in range(len(entries)-1, max(-1, len(entries)-6), -1):
        item = entries[n]
        label, origin = feedbacks[n]
        totals = []
        for attr in ("inputs", "outputs"):
            counts = [getattr(call, attr) for call in item.turn.usage if call.stage != "Query embedding"]
            totals.append(f"{sum(counts):,}" if counts and None not in counts else "—")
        prompt = " ".join(item.prompt.split()) or item.turn.category
        sample = escape(prompt[:85] + ("…" if len(prompt) > 85 else ""))
        body += (
            f'<tr><td>{n+1}</td><td>{sample}</td><td><span class="face face-{label.split()[0]}">{icons[label]}</span> {label}</td>'
            f'<td>{origin}</td><td>{" / ".join(totals)}</td><td>{money(queries[n]["Est. INR"])}</td></tr>'
        )
    st.html(
        '<div class="dash-recent"><table><thead><tr><th>#</th><th>User question</th><th>Feedback</th>'
        '<th>Source</th><th>Tokens (in / out)</th><th>Cost</th></tr></thead>'
        f'<tbody>{body}</tbody></table></div>'
    )


def render_dashboard(messages, token, *, session_chats=None):
    with st.container(key="dashboard"):
        with st.container(key="analytics_header"):
            title, calendar = st.columns([2.7, 1], vertical_alignment="center")
            with title:
                st.html(
                    '<div class="analytics-brand"><div class="lab-mark"></div>'
                    '<strong>Alumnx AI Labs</strong><div class="analytics-name">'
                    '<h1>Agent Analytics Dashboard</h1>'
                    '<span>Questions, feedback, sentiment and Gemini usage</span></div></div>'
                )
        scopes = ["Current chat", "Saved chats", "Sample data"] if token else ["Current session", "Sample data"]
        scope = st.radio(
            "View activity", scopes,
            key="insights_scope", horizontal=True, label_visibility="collapsed",
        )
        sample = scope == "Sample data"
        chats = []
        if scope == "Saved chats":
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
            entries = activity(chats)
        else:
            if sample:
                entries = example_activity()
            else:
                conversations = [(f"Chat {n}", items) for n, items in enumerate(session_chats or [], 1)]
                entries = activity([*conversations, ("Current chat", messages)])

        # Supabase supplies newest copies first. Keep each copy's query order.
        copy_order = {label: -i for i, (label, _) in enumerate(chats)}
        entries.sort(key=lambda item: (item.day, copy_order.get(item.label, 0)))
        dates = sorted({entry.day for entry in entries})
        if dates:
            with calendar:
                    window = st.date_input(
                        "Date range (UTC)", value=(dates[0], dates[-1]),
                        key=f"report_dates_{scope}_{dates[0]}_{dates[-1]}",
                        format="DD/MM/YYYY", label_visibility="collapsed",
                    )
                    if len(window) != 2:
                        st.caption("Select the end date.")
                        return
                    entries = [entry for entry in entries if window[0] <= entry.day <= window[1]]
        if sample:
            st.caption("Sample data · Fictional conversations and illustrative rates. These figures are separate from your session.")
        elif scope == "Saved chats":
            st.caption("Latest 50 private copies · Repeated turns use the latest rating. Older replies use the save date when their original date is missing.")
        else:
            st.caption("Current session · Read-only analytics for this session." if not token else
                       "Current chat · Save a copy to include these replies in saved history.")
        if not entries:
            st.info("No activity here yet. Send a message, change the dates or choose Sample data to explore the dashboard.")
            return

        turns = [(entry.label, entry.turn) for entry in entries]
        queries, stages, cost = summarize(turns, sample_price if sample else estimated_inr)
        ratings = [feedback(entry) for entry in entries]
        totals = [stage["Reported tokens"] for stage in stages if stage["Reported tokens"] is not None]
        partial = cost is None and any(row["Est. INR"] is not None for row in stages)
        if partial:
            cost = sum(row["Est. INR"] for row in stages if row["Est. INR"] is not None)
        count = len({item.conversation for item in entries})
        with st.container(key="report_metrics"):
            cards = st.columns(4, gap="small")
            for card, label, number in zip(
                cards, ["Total conversations", "Total queries", "Total tokens", "Partial cost" if partial else "Estimated cost"],
                [f"{count:,}", f"{len(turns):,}", f"{sum(totals):,}" if totals else "—",
                 money(cost) if stages else "—"],
                strict=True,
            ):
                with card, st.container(border=True):
                    st.metric(label, number)
        if partial:
            missing = sum(row["Est. INR"] is None for row in stages)
            st.caption(f"Partial estimate: {missing} of {len(stages)} calls lack pricing or usage. Only priced stages are included.")
        if not sample and any(row["Stage"] == "Query embedding" and row["Input"] is None
                              and row["Reported tokens"] is None and row["Est. INR"] is not None for row in stages):
            st.caption("Embedding cost uses an approximate 4 characters per token when token counts are missing.")
        distribution(entries, ratings)
        left, right = st.columns([.95, 1.15], gap="small")
        with left, st.container(border=True):
            st.subheader("Token usage & cost trend")
            st.html('<div class="dash-labels"><span>● &nbsp;Tokens</span><span>▰ &nbsp;Estimated cost (INR)</span></div>')
            trend(trend_data(entries, queries))
        with right, st.container(border=True):
            st.subheader("Recent conversations")
            recent(entries, queries, ratings)
        st.caption(
            "Human ratings take priority. Unrated questions use a local VADER tone estimate. "
            f"Token counts available for {len(totals)} of {len(stages)} recorded calls. "
            "Dashes indicate unavailable data. Cost requires provider counts and INR rates."
        )
        with st.expander("Query and stage details"):
            st.dataframe(queries, hide_index=True)
            if stages:
                st.dataframe(stages, hide_index=True)
