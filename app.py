import streamlit as st
import pandas as pd
from groq import Groq
from supabase import create_client, Client
import time
import os
from io import BytesIO
from docx import Document
from docx.shared import Inches
import streamlit_authenticator as stauth
from pinecone import Pinecone, ServerlessSpec
from langchain_ollama import OllamaEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader
import plotly.express as px

# ---------------- 0. SESSION TRACKING (THE GATEKEEPER) ----------------
# Prevents duplicate indexing of the same file during reruns
if "indexed_files" not in st.session_state:
    st.session_state.indexed_files = set()

# ---------------- UI UTILS ----------------
def load_css(file_name):
    if os.path.exists(file_name):
        with open(file_name) as f:
            st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)

# ---------------- HEALTH CHECKS ----------------
def _clarityx_check_groq():
    try:
        Groq(api_key=st.secrets["GROQ_API_KEY"]).models.list()
        return True
    except Exception: return False

def _clarityx_check_pinecone():
    try:
        Pinecone(api_key=st.secrets["PINECONE_API_KEY"]).list_indexes()
        return True
    except Exception: return False

# ---------------- SUPABASE ----------------
supabase: Client = create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])

def load_auth_config():
    try:
        res = supabase.table("clarityx_users").select("*").execute()
        credentials = {"usernames": {}}
        for u in res.data:
            credentials["usernames"][u["username"]] = {
                "email": u["email"],
                "name": u["name"],
                "password": u["password_hash"],
                "authorized": True
            }
        return {
            "credentials": credentials,
            "cookie": {"name": "clarity_x_cookie", "key": "clarity_x_key", "expiry_days": 30}
        }
    except Exception:
        return {"credentials": {"usernames": {}}, "cookie": {"name": "clarity_x_cookie", "key": "clarity_x_key", "expiry_days": 30}}

def save_new_user_to_db(username, email, name, password_hash):
    supabase.table("clarityx_users").insert({
        "username": username, "email": email, "name": name, "password_hash": password_hash
    }).execute()

def log_document_to_db(username, file_name, size_kb, chunks):
    # Logs metadata to Supabase. Ensure size_kb and chunks_count columns exist!
    try:
        supabase.table("clarityx_documents").insert({
            "username": username, "file_name": file_name, 
            "size_kb": size_kb, "chunks_count": chunks
        }).execute()
    except Exception:
        pass

# ---------------- REPORT EXPORT ----------------
def generate_docx_report(content_bundle, prompt):
    doc = Document()
    doc.add_heading("Clarity X Executive Intelligence Report", 0)
    doc.add_heading("User Query", level=1)
    doc.add_paragraph(prompt)
    doc.add_heading("Strategic Analysis", level=1)
    doc.add_paragraph(content_bundle["text"])

    for key, title in [("bar", "Comparative Performance"), ("pie", "Distribution Analysis"), ("line", "Trend Trajectory")]:
        if content_bundle.get(key):
            doc.add_heading(title, level=1)
            try:
                img = content_bundle[key].to_image(format="png")
                doc.add_picture(BytesIO(img), width=Inches(5.5))
            except:
                doc.add_paragraph(f"[Visualization included in live dashboard]")

    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()

# ---------------- AUTH SETUP ----------------
config = load_auth_config()
authenticator = stauth.Authenticate(
    config["credentials"],
    config["cookie"]["name"],
    config["cookie"]["key"],
    config["cookie"]["expiry_days"]
)

st.set_page_config(page_title="Clarity X", layout="wide")
load_css("assets/style.css")

# ---------------- LOGIN / REGISTER ----------------
auth_status = st.session_state.get("authentication_status")

if auth_status is None:
    st.markdown("<p class='main-title'>CLARITY X</p>", unsafe_allow_html=True)
    _, col, _ = st.columns([1, 2, 1])

    with col:
        mode = st.radio("Mode", ["Login", "Register"], horizontal=True, label_visibility="collapsed")
        if mode == "Register":
            try:
                res = authenticator.register_user(location='main')
                if res:
                    new_email, new_user, new_name = res
                    user_data = config['credentials']['usernames'][new_user]
                    user_data['authorized'] = True
                    save_new_user_to_db(new_user, new_email, new_name, user_data['password'])
                    st.success('✅ Account Created! Switch to Login.')
                    time.sleep(2)
                    st.rerun()
            except Exception:
                st.info("Registration Portal Active.")
        else:
            try:
                authenticator.login(location="main")
            except Exception: pass
            
            if st.session_state.get("authentication_status") == False:
                st.error("Login failed. Check credentials.")

# ---------------- DASHBOARD ----------------
if st.session_state.get("authentication_status"):
    username, name = st.session_state["username"], st.session_state["name"]
    client = Groq(api_key=st.secrets["GROQ_API_KEY"])

    if not _clarityx_check_groq() or not _clarityx_check_pinecone():
        st.error("⚠️ Systems offline. Check Cloud APIs.")
        st.stop()

    USER_NAMESPACE = f"user_{username}"

    @st.cache_resource
    def init_resources():
        pc = Pinecone(api_key=st.secrets["PINECONE_API_KEY"])
        return pc.Index("clarity-x-main"), OllamaEmbeddings(model="mxbai-embed-large")

    index, embeddings = init_resources()

    def auto_index_file(file):
        # 🔑 DUPLICATE PROTECTION: Checks if this specific file was already processed
        file_key = f"{file.name}_{file.size}"
        if file_key in st.session_state.indexed_files:
            return 

        with st.status(f"Syncing {file.name}...", expanded=False) as status:
            file.seek(0)
            if file.name.endswith(".csv"):
                df = pd.read_csv(file)
                st.session_state[f"df_{file.name}"] = df
                content = df.to_string()
            else:
                content = "\n".join(p.extract_text() for p in PdfReader(file).pages if p.extract_text())

            # 🔑 GRANULAR CHUNKING: Lowered chunk_size to 600 for better detail
            chunks = RecursiveCharacterTextSplitter(
                chunk_size=600, 
                chunk_overlap=60
            ).split_text(content or "")

            if not chunks: return

            vectors = [{
                "id": f"{username}_{file.name}_{i}_{int(time.time())}",
                "values": embeddings.embed_query(chunk),
                "metadata": {"text": chunk, "file": file.name}
            } for i, chunk in enumerate(chunks)]

            index.upsert(vectors=vectors, namespace=USER_NAMESPACE)
            log_document_to_db(username, file.name, round(file.size / 1024, 2), len(chunks))
            
            # Record indexing to prevent repeats
            st.session_state.indexed_files.add(file_key)
            status.update(label=f"✅ {file.name} Secured ({len(chunks)} Chunks)", state="complete")

    with st.sidebar:
        st.markdown('<p style="color:#00ff88; font-weight:bold; font-size:1.5rem;">CLARITY X</p>', unsafe_allow_html=True)
        st.write(f"Analyst: **{name}**")
        authenticator.logout("Logout", "sidebar")
        st.divider()
        uploaded = st.file_uploader("Auto-Sync Vault", ["csv", "pdf"], accept_multiple_files=True)
        if uploaded:
            for f in uploaded: auto_index_file(f)
        
        with st.expander("🛡️ Secured Memory", expanded=False):
            docs = supabase.table("clarityx_documents").select("*").eq("username", username).order("indexed_at", desc=True).execute()
            if docs.data:
                st.dataframe(pd.DataFrame(docs.data)[['file_name', 'indexed_at']], use_container_width=True, hide_index=True)

    # ---------------- MAIN CHAT & VIZ ----------------
    st.title("Intelligence Dashboard")

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    for idx, chat in enumerate(st.session_state.chat_history):
        with st.chat_message(chat["role"]):
            if chat["role"] == "assistant" and isinstance(chat["content"], dict):
                t1, t2, t3, t4 = st.tabs(["Text", "Bar", "Pie", "Trend"])
                with t1: st.markdown(f"<div class='insight-card'>{chat['content']['text']}</div>", unsafe_allow_html=True)
                with t2: 
                    if chat["content"]["bar"]: st.plotly_chart(chat["content"]["bar"], use_container_width=True)
                with t3: 
                    if chat["content"]["pie"]: st.plotly_chart(chat["content"]["pie"], use_container_width=True)
                with t4: 
                    if chat["content"]["line"]: st.plotly_chart(chat["content"]["line"], use_container_width=True)
                
                st.download_button(label="📥 Download Report", data=generate_docx_report(chat["content"], "Historical Query"), file_name=f"Report_{idx}.docx", key=f"dl_{idx}")
            else: st.write(chat["content"])

    if prompt := st.chat_input("Where do you need clarity?"):
        st.session_state.chat_history.append({"role": "user", "content": prompt})
        with st.chat_message("user"): st.write(prompt)

        with st.chat_message("assistant"):
            with st.spinner("Synthesizing..."):
                qv = embeddings.embed_query(prompt)
                search_res = index.query(vector=qv, top_k=4, include_metadata=True, namespace=USER_NAMESPACE)
                context = "\n---\n".join(m["metadata"]["text"] for m in search_res.get("matches", []))

                llm = client.chat.completions.create(
                    model="llama-3.3-70b-versatile",
                    messages=[
                        {"role": "system", "content": "Elite strategist. Provide 3 risks and 3 actions."},
                        {"role": "user", "content": f"Context: {context}\n\nQ: {prompt}"}
                    ]
                )
                answer = llm.choices[0].message.content

                fig_bar = fig_pie = fig_line = None
                df_keys = [k for k in st.session_state.keys() if k.startswith("df_")]
                if df_keys:
                    df = st.session_state[df_keys[-1]]
                    num_cols = df.select_dtypes(include=['number']).columns.tolist()
                    if num_cols:
                        y = num_cols[0]
                        x = df.columns[0]
                        fig_bar = px.bar(df, x=x, y=y, template="plotly_dark", color_discrete_sequence=['#00ff88'])
                        fig_pie = px.pie(df, names=x, values=y, template="plotly_dark")
                        fig_line = px.line(df, x=x, y=y, template="plotly_dark")

                analysis = {"text": answer, "bar": fig_bar, "pie": fig_pie, "line": fig_line}
                
                t1, t2, t3, t4 = st.tabs(["Strategic Text", "Bar Analysis", "Distribution", "Trend"])
                with t1: st.markdown(f"<div class='insight-card'>{answer}</div>", unsafe_allow_html=True)
                with t2: 
                    if fig_bar: st.plotly_chart(fig_bar, use_container_width=True)
                with t3: 
                    if fig_pie: st.plotly_chart(fig_pie, use_container_width=True)
                with t4: 
                    if fig_line: st.plotly_chart(fig_line, use_container_width=True)

                st.download_button(label="📥 Download Report", data=generate_docx_report(analysis, prompt), file_name=f"ClarityX_Live_{int(time.time())}.docx", use_container_width=True)
                st.session_state.chat_history.append({"role": "assistant", "content": analysis})