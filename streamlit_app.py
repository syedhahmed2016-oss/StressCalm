import streamlit as st
import pandas as pd
from datetime import datetime
import json
import sqlite3
import hashlib
import os

# ---------- DATABASE ----------
DB_FILE = "planner.db"

def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            priority TEXT,
            urgency INTEGER,
            importance INTEGER,
            energy INTEGER,
            hours INTEGER,
            actions TEXT,
            completed INTEGER,
            accurate INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
            UNIQUE(user_id, date)
        )
    ''')
    conn.commit()
    conn.close()

# ---------- SIMPLE HASHING (SHA-256) ----------
def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

def verify_password(password: str, hashed: str) -> bool:
    return hash_password(password) == hashed

def create_user(username: str, password: str) -> bool:
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        hashed = hash_password(password)
        c.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)", (username, hashed))
        conn.commit()
        conn.close()
        return True
    except sqlite3.IntegrityError:
        return False

def get_user(username: str):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT id, username, password_hash FROM users WHERE username = ?", (username,))
    user = c.fetchone()
    conn.close()
    return user  # (id, username, password_hash) or None

def save_entry(user_id: int, entry: dict):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT id FROM entries WHERE user_id = ? AND date = ?", (user_id, entry["date"]))
    existing = c.fetchone()
    if existing:
        c.execute('''
            UPDATE entries SET
                priority = ?, urgency = ?, importance = ?, energy = ?, hours = ?,
                actions = ?, completed = ?, accurate = ?
            WHERE id = ?
        ''', (
            entry["priority"], entry["urgency"], entry["importance"],
            entry["energy"], entry["hours"],
            json.dumps(entry["actions"]),
            entry.get("completed"), entry.get("accurate"),
            existing[0]
        ))
    else:
        c.execute('''
            INSERT INTO entries
            (user_id, date, priority, urgency, importance, energy, hours, actions, completed, accurate)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            user_id, entry["date"], entry["priority"], entry["urgency"],
            entry["importance"], entry["energy"], entry["hours"],
            json.dumps(entry["actions"]),
            entry.get("completed"), entry.get("accurate")
        ))
    conn.commit()
    conn.close()

def get_user_entries(user_id: int):
    conn = sqlite3.connect(DB_FILE)
    df = pd.read_sql_query("SELECT * FROM entries WHERE user_id = ? ORDER BY date", conn, params=(user_id,))
    conn.close()
    if not df.empty:
        df["actions"] = df["actions"].apply(lambda x: json.loads(x) if x else [])
    return df

# ---------- STREAMLIT APP ----------
st.set_page_config(page_title="Daily Planner", page_icon="📋", layout="wide")

init_db()

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
if "user_id" not in st.session_state:
    st.session_state.user_id = None
if "username" not in st.session_state:
    st.session_state.username = None
if "history" not in st.session_state:
    st.session_state.history = pd.DataFrame()

# ---------- LOGIN / SIGNUP ----------
def login_screen():
    st.title("📋 Daily Planner")
    st.caption("Log in to track your daily priorities")
    
    tab1, tab2 = st.tabs(["Login", "Sign Up"])
    
    with tab1:
        with st.form("login_form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Login")
            if submitted:
                user = get_user(username)
                if user and verify_password(password, user[2]):
                    st.session_state.logged_in = True
                    st.session_state.user_id = user[0]
                    st.session_state.username = user[1]
                    st.session_state.history = get_user_entries(user[0])
                    st.rerun()
                else:
                    st.error("Invalid username or password")
    
    with tab2:
        with st.form("signup_form"):
            new_username = st.text_input("Choose a username")
            new_password = st.text_input("Choose a password (min 6 chars)", type="password")
            confirm = st.text_input("Confirm password", type="password")
            submitted = st.form_submit_button("Create Account")
            if submitted:
                if len(new_password) < 6:
                    st.error("Password must be at least 6 characters")
                elif new_password != confirm:
                    st.error("Passwords do not match")
                elif not new_username.strip():
                    st.error("Username cannot be empty")
                else:
                    if create_user(new_username, new_password):
                        st.success("Account created! Please log in.")
                    else:
                        st.error("Username already exists")

# ---------- MAIN APP ----------
if not st.session_state.logged_in:
    login_screen()
    st.stop()

# Sidebar with user info and logout
st.sidebar.header(f"👤 {st.session_state.username}")
if st.sidebar.button("Logout"):
    st.session_state.logged_in = False
    st.session_state.user_id = None
    st.session_state.username = None
    st.session_state.history = pd.DataFrame()
    st.rerun()

st.sidebar.divider()

st.sidebar.subheader("💾 Your Data")
uploaded = st.sidebar.file_uploader("Import history (JSON)", type=["json"])
if uploaded:
    try:
        imported = json.load(uploaded)
        for entry in imported:
            save_entry(st.session_state.user_id, entry)
        st.session_state.history = get_user_entries(st.session_state.user_id)
        st.sidebar.success(f"Imported {len(imported)} entries")
    except Exception as e:
        st.sidebar.error(f"Error importing: {e}")

if st.sidebar.button("Export history"):
    df = st.session_state.history
    if not df.empty:
        records = df.to_dict(orient="records")
        json_str = json.dumps(records, indent=2, default=str)
        st.sidebar.download_button(
            label="Download JSON",
            data=json_str,
            file_name=f"planner_{st.session_state.username}_{datetime.now().strftime('%Y%m%d')}.json",
            mime="application/json"
        )
    else:
        st.sidebar.warning("No data to export")

if st.sidebar.button("Clear all my data"):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("DELETE FROM entries WHERE user_id = ?", (st.session_state.user_id,))
    conn.commit()
    conn.close()
    st.session_state.history = pd.DataFrame()
    st.sidebar.success("All data cleared")

st.sidebar.divider()
st.sidebar.caption(f"Total entries: {len(st.session_state.history)}")

# ---------- MAIN CONTENT ----------
st.title("📋 Daily Planner")
st.caption(f"Welcome, {st.session_state.username}! Set your ONE priority for today.")

today = datetime.now().strftime("%Y-%m-%d")

today_entry = None
if not st.session_state.history.empty:
    today_rows = st.session_state.history[st.session_state.history["date"] == today]
    if not today_rows.empty:
        today_entry = today_rows.iloc[0].to_dict()

st.subheader("🌅 Morning Check-in")

if today_entry is None:
    priority = st.text_input("What is your ONE priority today?", placeholder="Finish project report")
    col1, col2 = st.columns(2)
    with col1:
        urgency = st.slider("Urgency (1-10)", 1, 10, 5)
        energy = st.slider("Energy right now (1-10)", 1, 10, 5)
    with col2:
        importance = st.slider("Importance (1-10)", 1, 10, 5)
        hours = st.slider("Hours available today", 1, 12, 8)

    if st.button("Save Plan", type="primary"):
        if not priority.strip():
            st.warning("Please enter your priority")
        else:
            if urgency >= 8 and importance >= 8:
                action1 = f"**DO THIS NOW:** Work on {priority} for 60 min"
                action2 = "Schedule follow-up for tomorrow"
                action3 = "Delegate everything else"
            elif energy >= 7 and hours >= 4:
                action1 = f"Deep work: {priority} (90 min, start NOW)"
                action2 = "Break: 15 min walk"
                action3 = f"Second session: {priority} (60 min)"
            elif energy <= 4 and hours >= 3:
                action1 = f"Small start: 25 min on {priority}"
                action2 = "Take a 20 min power nap"
                action3 = f"Continue {priority} for 45 min after nap"
            else:
                action1 = f"Plan tomorrow: break {priority} into 3 steps"
                action2 = "Today: do only 1 small task"
                action3 = "Reset tomorrow with fresh energy"

            entry = {
                "date": today,
                "priority": priority,
                "urgency": urgency,
                "importance": importance,
                "energy": energy,
                "hours": hours,
                "actions": [action1, action2, action3],
                "completed": None,
                "accurate": None
            }
            save_entry(st.session_state.user_id, entry)
            st.session_state.history = get_user_entries(st.session_state.user_id)
            st.success("Plan saved!")
            st.rerun()
else:
    st.info("✅ You already logged today's priority")
    st.subheader("📋 Your 3 actions")
    actions = today_entry["actions"]
    if isinstance(actions, str):
        actions = json.loads(actions)
    for i, action in enumerate(actions, 1):
        st.markdown(f"{i}. {action}")
    
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Urgency", today_entry["urgency"])
    with col2:
        st.metric("Importance", today_entry["importance"])
    with col3:
        st.metric("Energy", today_entry["energy"])
    with col4:
        st.metric("Hours", today_entry["hours"])

if today_entry is not None and today_entry.get("completed") is None:
    st.divider()
    st.subheader("🌙 Evening Check-in")
    col1, col2 = st.columns(2)
    with col1:
        completed = st.slider("How much did you complete today? (1-10)", 1, 10, 5)
    with col2:
        accurate = st.slider("How accurate was your plan? (1-10)", 1, 10, 5)
    if st.button("Save Evening Rating", type="primary"):
        entry = today_entry.copy()
        entry["completed"] = completed
        entry["accurate"] = accurate
        save_entry(st.session_state.user_id, entry)
        st.session_state.history = get_user_entries(st.session_state.user_id)
        st.success("Saved!")
        st.rerun()

st.divider()
st.subheader("📊 Your History")

if not st.session_state.history.empty:
    df = st.session_state.history.copy()
    if "completed" in df.columns and df["completed"].notna().sum() > 0:
        chart_data = df[["date", "energy", "completed"]].dropna()
        if not chart_data.empty:
            st.subheader("📈 Progress Chart")
            st.line_chart(chart_data.set_index("date"))
    
    if len(df) >= 5:
        st.subheader("📈 Weekly Insights")
        completed_df = df[df["completed"].notna()]
        if len(completed_df) >= 3:
            col1, col2 = st.columns(2)
            high_energy = completed_df[completed_df["energy"] >= 7]
            low_energy = completed_df[completed_df["energy"] <= 4]
            if len(high_energy) > 0 and len(low_energy) > 0:
                high_avg = high_energy["completed"].mean()
                low_avg = low_energy["completed"].mean()
                with col1:
                    if high_avg > low_avg:
                        st.success(f"⚡ High energy days: **{high_avg:.1f}/10**")
                        st.info("💡 Do priority work when energy is highest")
                    else:
                        st.info("You're consistent regardless of energy")
            if "date" in completed_df.columns:
                completed_df["weekday"] = pd.to_datetime(completed_df["date"]).dt.day_name()
                best_day = completed_df.groupby("weekday")["completed"].mean().idxmax()
                with col2:
                    st.metric("⭐ Your best day", best_day)
    
    with st.expander("📄 View all your data"):
        st.dataframe(df)
else:
    st.info("No data yet. Start your first day!")

st.divider()
st.caption("Your data is stored locally in planner.db. Only you can access it.")