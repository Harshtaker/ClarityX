# 🚀 ClarityX – AI Intelligence Dashboard

ClarityX is a secure AI-powered intelligence dashboard that enables users to upload documents, build a private AI knowledge base, and generate strategic insights with analytics and downloadable executive reports.

---

## 🧠 What It Does

• Upload PDFs or CSV datasets  
• Automatically index documents using vector embeddings  
• Ask strategic questions powered by LLM (Groq - Llama 3.3 70B)  
• Visualize insights with bar, pie, and trend charts  
• Download executive-level DOCX reports  
• Multi-user authentication with private document memory  

---

## 🏗 Architecture

- **Frontend:** Streamlit  
- **LLM:** Groq (Llama 3.3 70B)  
- **Vector Database:** Pinecone  
- **Authentication & Storage:** Supabase  
- **Embeddings:** Ollama (mxbai-embed-large)  
- **Visualization:** Plotly  
- **Report Generation:** python-docx  

---

## 🔐 Key Features

- Multi-user secure login
- Private namespace per user (vector isolation)
- Auto document chunking & indexing
- Intelligent strategic analysis
- Data visualization
- Executive report export
- Session tracking & duplicate indexing protection

---

## 🖥 How To Run Locally

### 1️⃣ Clone Repository

```bash
git clone https://github.com/Harshtaker/ClarityX.git
cd ClarityX

2️⃣ Install Dependencies
pip install -r requirements.txt

3️⃣ Setup Streamlit Secrets

Create .streamlit/secrets.toml

Add:

GROQ_API_KEY = "your_key"
PINECONE_API_KEY = "your_key"
SUPABASE_URL = "your_url"
SUPABASE_KEY = "your_key"

4️⃣ Run App
streamlit run app.py

📊 Use Cases

• Business intelligence
• Research document analysis
• Academic insights
• Personal AI knowledge system
• Data-driven decision support

🚀 Future Improvements

SaaS deployment
Team workspace mode
Better CSV auto-detection logic
Advanced dashboard analytics
Role-based access control
 
👨‍💻 Built By

Harsh Shukla
B.Tech IT | AI & Product Development Enthusiast