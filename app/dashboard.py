from __future__ import annotations

import threading
from dataclasses import replace
from pathlib import Path

import pandas as pd
import streamlit as st

from email_sender import EmailSender
from logger import setup_logger
from main import run_outreach
from personalization import PersonalizationEngine, build_context
from utils import load_settings, read_hr_data, save_hr_data


STATUS_COLORS = {
    "sent": "#4ade80",
    "dry_run": "#38bdf8",
    "failed": "#fb7185",
    "retry": "#facc15",
    "pending": "#a3a3a3",
    "invalid": "#fb7185",
    "duplicate": "#f97316",
    "skipped": "#c084fc",
}


def render_dashboard() -> None:
    """Render the production dashboard for HR outreach operations."""
    settings = load_settings()
    _init_state()
    st.set_page_config(page_title="HR Outreach Dashboard", layout="wide", initial_sidebar_state="expanded")
    _inject_styles()

    st.markdown("<h1>HR Outreach Automation</h1>", unsafe_allow_html=True)
    st.caption("Upload contacts, preview personalized emails, monitor delivery, and control safe batch outreach.")

    dashboard_settings = _render_sidebar(settings)
    _render_uploads(dashboard_settings)

    df = _load_contacts(dashboard_settings.data_file)
    log_df = _load_log(dashboard_settings.sent_log_file)

    _render_metrics(df)
    left, right = st.columns([1.15, 0.85], gap="large")
    with left:
        _render_contact_table(df)
        _render_charts(df, log_df)
    with right:
        _render_email_preview(df, dashboard_settings)
        _render_controls(dashboard_settings)
        _render_live_status(df)

    _render_failed_viewer(df, log_df)


def _init_state() -> None:
    defaults = {
        "automation_running": False,
        "automation_progress": [],
        "automation_result": {"value": None},
        "stop_event": threading.Event(),
        "worker": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _inject_styles() -> None:
    st.markdown(
        """
        <style>
        .stApp {
            background: #0b1120;
            color: #e5e7eb;
        }
        h1, h2, h3 {
            color: #f8fafc;
            letter-spacing: 0;
        }
        [data-testid="stMetric"] {
            background: #111827;
            border: 1px solid #1f2937;
            border-radius: 8px;
            padding: 14px;
        }
        [data-testid="stSidebar"] {
            background: #070b16;
            border-right: 1px solid #1f2937;
        }
        .status-pill {
            display: inline-block;
            border-radius: 999px;
            padding: 4px 10px;
            background: #111827;
            border: 1px solid #334155;
            color: #e5e7eb;
            font-size: 0.85rem;
        }
        .preview-box {
            background: #0f172a;
            border: 1px solid #243244;
            border-radius: 8px;
            padding: 16px;
            white-space: pre-wrap;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _render_sidebar(settings):
    st.sidebar.header("Batch Configuration")
    dry_run = st.sidebar.toggle("Dry run", value=settings.dry_run)
    production = st.sidebar.toggle("Production SMTP", value=not settings.dry_run)
    test_email = st.sidebar.text_input("Test email", value=settings.test_email)
    batch_size = st.sidebar.number_input("Emails per batch", min_value=1, max_value=100, value=settings.batch_size)
    min_delay = st.sidebar.number_input(
        "Min delay between emails", min_value=0, max_value=3600, value=settings.min_delay_between_emails_seconds
    )
    max_delay = st.sidebar.number_input(
        "Max delay between emails", min_value=0, max_value=3600, value=settings.max_delay_between_emails_seconds
    )
    batch_delay = st.sidebar.number_input(
        "Delay between batches", min_value=0, max_value=86400, value=settings.delay_between_batches_seconds
    )
    daily_limit = st.sidebar.number_input("Daily send limit", min_value=1, max_value=500, value=settings.daily_send_limit)
    max_retries = st.sidebar.number_input("Retry limit", min_value=0, max_value=10, value=settings.max_retries)

    return replace(
        settings,
        dry_run=not production or dry_run,
        test_mode=bool(test_email.strip()),
        test_email=test_email.strip(),
        batch_size=int(batch_size),
        min_delay_between_emails_seconds=int(min_delay),
        max_delay_between_emails_seconds=int(max(max_delay, min_delay)),
        delay_between_batches_seconds=int(batch_delay),
        daily_send_limit=int(daily_limit),
        max_retries=int(max_retries),
    )


def _render_uploads(settings) -> None:
    csv_file, resume_file = st.columns(2, gap="large")
    with csv_file:
        uploaded_csv = st.file_uploader("Upload HR CSV", type=["csv"])
        if uploaded_csv and st.button("Save HR CSV"):
            # , width="stretch"
            df = pd.read_csv(uploaded_csv, keep_default_na=False)
            save_hr_data(df, settings.data_file)
            st.success(f"Saved contacts to {settings.data_file}")
            st.rerun()
    with resume_file:
        uploaded_resume = st.file_uploader("Upload Resume PDF", type=["pdf"])
        if uploaded_resume and st.button("Save Resume"):
            # , width="stretch"
            settings.resume_file.parent.mkdir(parents=True, exist_ok=True)
            settings.resume_file.write_bytes(uploaded_resume.getbuffer())
            st.success(f"Saved resume to {settings.resume_file}")


def _load_contacts(path: Path) -> pd.DataFrame:
    try:
        return read_hr_data(path)
    except Exception as exc:
        st.error(str(exc))
        return pd.DataFrame(columns=["name", "email", "company", "status", "attempts", "error"])


def _load_log(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path, keep_default_na=False)


def _render_metrics(df: pd.DataFrame) -> None:
    status = df["status"].astype(str).str.lower() if "status" in df.columns else pd.Series(dtype=str)
    sent = int(status.isin(["sent", "dry_run"]).sum())
    failed = int(status.isin(["failed", "invalid"]).sum())
    pending = int(status.isin(["pending", "retry"]).sum())
    skipped = int(status.isin(["duplicate", "opted_out", "do_not_contact"]).sum())

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total", len(df))
    c2.metric("Sent", sent)
    c3.metric("Failed", failed)
    c4.metric("Pending", pending)
    c5.metric("Skipped", skipped)


def _render_contact_table(df: pd.DataFrame) -> None:
    st.subheader("Contacts")
    st.dataframe(df, height=320)
    #  width="stretch",


def _render_charts(df: pd.DataFrame, log_df: pd.DataFrame) -> None:
    st.subheader("Analytics")
    chart_col, trend_col = st.columns(2)
    with chart_col:
        if "status" in df.columns and not df.empty:
            counts = df["status"].astype(str).str.lower().value_counts().rename_axis("status").reset_index(name="count")
            st.bar_chart(counts, x="status", y="count", color="#38bdf8")
        else:
            st.info("No contact data available.")
    with trend_col:
        if "timestamp" in log_df.columns and not log_df.empty:
            trend = log_df.copy()
            trend["date"] = pd.to_datetime(trend["timestamp"], errors="coerce").dt.date
            trend = trend.dropna(subset=["date"]).groupby("date").size().reset_index(name="events")
            st.line_chart(trend, x="date", y="events", color="#4ade80")
        else:
            st.info("No send log activity yet.")


def _render_email_preview(df: pd.DataFrame, settings) -> None:
    st.subheader("Email Preview")
    if df.empty:
        st.info("Upload contacts to preview a personalized email.")
        return

    selected = st.selectbox("Preview contact", df.index, format_func=lambda i: f"{df.at[i, 'name']} - {df.at[i, 'company']}")
    context = build_context(df.loc[selected].to_dict(), settings.sender_name)
    content = PersonalizationEngine(seed=selected).create_email(context)
    st.markdown(f"<div class='status-pill'>Subject: {content.subject}</div>", unsafe_allow_html=True)
    st.markdown(f"<div class='preview-box'>{content.body}</div>", unsafe_allow_html=True)


def _render_controls(settings) -> None:
    st.subheader("Automation")
    sender = EmailSender(settings, setup_logger(settings.log_file, settings.log_level))
    resume_error = sender.validate_attachment(settings.resume_file)
    if resume_error:
        st.warning(resume_error)
    else:
        st.success("Resume is ready.")

    running = _is_worker_running()
    st.session_state.automation_running = running
    start_col, stop_col = st.columns(2)
    with start_col:
        if st.button("Start Automation", disabled=running or bool(resume_error)):
            # , width="stretch"
            _start_worker(settings)
            st.rerun()
    with stop_col:
        if st.button("Stop Automation", disabled=not running):
            # , width="stretch"
            st.session_state.stop_event.set()
            st.warning("Stop requested. The current email attempt will finish first.")

    result = st.session_state.automation_result.get("value")
    if result:
        st.success(f"Last run complete: {result}")


def _start_worker(settings) -> None:
    stop_event = threading.Event()
    st.session_state.stop_event = stop_event
    progress: list[dict[str, str]] = []
    result_box = {"value": None}
    st.session_state.automation_progress = progress
    st.session_state.automation_result = result_box

    def on_progress(event: dict[str, str]) -> None:
        progress.append(event)

    def worker() -> None:
        result = run_outreach(
            settings_override=settings,
            should_stop=stop_event.is_set,
            progress_callback=on_progress,
        )
        result_box["value"] = result

    thread = threading.Thread(target=worker, daemon=True)
    st.session_state.worker = thread
    thread.start()


def _is_worker_running() -> bool:
    worker = st.session_state.get("worker")
    return bool(worker and worker.is_alive())


def _render_live_status(df: pd.DataFrame) -> None:
    st.subheader("Live Sending Status")
    progress = st.session_state.get("automation_progress", [])
    total = max(len(df), 1)
    st.progress(min(len(progress) / total, 1.0))

    if progress:
        st.dataframe(pd.DataFrame(progress).tail(10), height=250)
        # , width="stretch"
    else:
        st.info("No active sending events yet.")


def _render_failed_viewer(df: pd.DataFrame, log_df: pd.DataFrame) -> None:
    st.subheader("Failed Email Viewer")
    failed_contacts = df[df["status"].astype(str).str.lower().isin(["failed", "invalid", "retry"])] if not df.empty else df
    failed_logs = (
        log_df[log_df.get("status", pd.Series(dtype=str)).astype(str).str.lower().isin(["failed", "invalid", "retry"])]
        if not log_df.empty and "status" in log_df.columns
        else pd.DataFrame()
    )

    tab_contacts, tab_logs = st.tabs(["Contacts", "Log Events"])
    with tab_contacts:
        st.dataframe(failed_contacts, height=260)
        # , width="stretch"
    with tab_logs:
        st.dataframe(failed_logs, height=260)
        # , width="stretch"


if __name__ == "__main__":
    render_dashboard()
