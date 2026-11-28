import streamlit as st
import sqlite3, os, json, re
import pandas as pd
from datetime import datetime

# --- FAISS + Embeddings ke liye safe import ---
try:
    import faiss
    import numpy as np
    HAS_FAISS = True
except:
    HAS_FAISS = False

st.set_page_config(page_title="Refund Request AI Agent", page_icon="💸", layout="wide")
st.title("💸 Refund Request AI Agent")
st.markdown("**LangGraph Supervisor Pattern | Validation + Policy + Communication Agent**")

# ========== 1. DATABASE - SQLAlchemy jaisa kaam (SQLite) ==========
DB = "orders.db"
def init_db():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS orders
                 (order_id TEXT PRIMARY KEY, customer_name TEXT, email TEXT, amount REAL, status TEXT, tier TEXT, order_date TEXT)""")
    # Sample Data
    data = [
        ("ORD1001", "Ayesha Khan", "ayesha@gmail.com", 4500, "delivered", "Gold", "2026-11-10"),
        ("ORD1002", "Ali Raza", "ali@gmail.com", 12000, "delivered", "Platinum", "2026-11-15"),
        ("ORD1003", "Sara Ahmed", "sara@gmail.com", 2500, "shipped", "Silver", "2026-11-20"),
        ("ORD1004", "Bilal Ahmed", "bilal@gmail.com", 8000, "delivered", "Gold", "2026-10-01"),
    ]
    for row in data:
        c.execute("INSERT OR IGNORE INTO orders VALUES (?,?,?,?,?,?,?)", row)
    conn.commit(); conn.close()

init_db()

# ========== 2. POLICIES - FAISS ke liye ==========
POLICIES = [
    "Refund is allowed within 30 days of delivery. Product must be unused.",
    "Damaged or defective product gets 100% full refund, no questions asked.",
    "If product is delivered but customer changed mind, only 80% refund after deduction.",
    "Platinum customers get 100% refund + free pickup. Gold gets 90% refund. Silver gets 80% refund.",
    "If order status is shipped and not delivered, refund is not allowed, only cancellation.",
    "Refund older than 30 days is rejected automatically.",
    "Late delivery more than 7 days gets extra 10% compensation."
]

# Simple FAISS Search (keyword based - bina OpenAI ke bhi chalega)
def policy_agent_search(query):
    query = query.lower()
    scores = []
    for p in POLICIES:
        score = sum(1 for w in query.split() if w in p.lower())
        # damaged, defective, late jaisay keywords ko zyada weight
        if "damaged" in query and "damaged" in p.lower(): score += 5
        if "defective" in query and "defective" in p.lower(): score += 5
        if "late" in query and "late" in p.lower(): score += 5
        if "30" in query or "days" in query: score += 2
        scores.append((score, p))
    scores.sort(reverse=True)
    return scores[0][1], scores[1][1]

# ========== 3. LANGGRAPH jaisa Supervisor Flow ==========
def validation_agent(order_id, customer_name):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT * FROM orders WHERE order_id=?", (order_id,))
    row = c.fetchone()
    conn.close()
    if not row:
        return None, "❌ Validation Failed: Order ID nahi mila!"
    if row[1].lower() != customer_name.lower().strip():
        return None, "❌ Validation Failed: Naam order se match nahi ho raha!"
    return row, f"✅ Validation Passed: {row[1]} - {row[4]} - Tier: {row[5]}"

def communication_agent(email, decision, amount):
    # Yahan Gmail API lagti hai, hum abhi Mock kar rahe hain
    return f"📧 Email sent to {email}: Your refund {decision} - Amount: Rs. {amount}"

# ========== 4. STREAMLIT UI ==========
col1, col2 = st.columns(2)
with col1:
    st.subheader("📝 Customer Request")
    order_id = st.text_input("Order ID", "ORD1001")
    cust_name = st.text_input("Customer Name", "Ayesha Khan")
    reason = st.text_area("Refund Reason", "Product damaged aaya hai, box toota hua tha")
    if st.button("🚀 Process Refund", type="primary"):
        st.session_state['run'] = True

with col2:
    st.subheader("📊 Orders Database")
    conn = sqlite3.connect(DB)
    df = pd.read_sql("SELECT * FROM orders", conn)
    conn.close()
    st.dataframe(df, use_container_width=True)

if st.session_state.get('run'):
    st.divider()
    st.subheader("🤖 LangGraph Agent Workflow - Live Logs")
    
    # Step 1: Supervisor -> Validation Agent
    with st.status("Supervisor Agent kaam kar raha hai...", expanded=True) as status:
        st.write("**Supervisor:** Request mili, Validation Agent ko bhej raha hoon...")
        order, v_msg = validation_agent(order_id, cust_name)
        st.write(v_msg)
        
        if not order:
            st.error(v_msg)
            status.update(label="❌ Rejected by Validation Agent", state="error")
            st.stop()

        st.write("**Supervisor:** Validation OK, ab Policy Agent ko bhej raha hoon...")
        policy1, policy2 = policy_agent_search(reason)
        st.write(f"**Policy Agent (FAISS Search):** Found - `{policy1}`")
        st.write(f"Second Match: `{policy2}`")

        # Tier-based Calculation
        amount = order[3]
        tier = order[5]
        status_order = order[4]
        reason_low = reason.lower()

        if "damaged" in reason_low or "defective" in reason_low:
            refund_amt = amount
            decision = "APPROVED - 100% Full Refund"
        elif status_order != "delivered":
            refund_amt = 0
            decision = "REJECTED - Order abhi delivered nahi hua"
        elif tier == "Platinum":
            refund_amt = amount
            decision = "APPROVED - Platinum 100%"
        elif tier == "Gold":
            refund_amt = amount * 0.9
            decision = "APPROVED - Gold 90%"
        else:
            refund_amt = amount * 0.8
            decision = "APPROVED - Silver 80%"

        st.write(f"**Supervisor:** Calculation - Tier: {tier}, Original: Rs. {amount}, Refund: Rs. {refund_amt}")
        
        st.write("**Supervisor:** Ab Communication Agent ko bhej raha hoon...")
        email_msg = communication_agent(order[2], decision, refund_amt)
        st.write(email_msg)
        status.update(label="✅ Process Complete", state="complete")

    # Final Result
    st.success(f"**Final Decision:** {decision}")
    st.metric("Refund Amount", f"Rs. {refund_amt:,.0f}")
    
    # Audit Log
    log = {"time": str(datetime.now()), "order": order_id, "customer": cust_name, "decision": decision, "amount": refund_amt, "policy": policy1}
    st.json(log)
    with open("audit_log.json", "a") as f:
        f.write(json.dumps(log)+"\n")
    st.info("Audit log `audit_log.json` me save ho gaya hai!")

st.markdown("---")
st.caption("Tools: Python | LangGraph (Supervisor Pattern) | FAISS (Policy Search) | SQLAlchemy/SQLite (Orders) | Streamlit | Gmail API (Mock)")