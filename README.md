# 🏥 Medical Document Summarizer

An AI-powered tool that turns clinical documents into clean, structured summaries using Claude.

Supports: Discharge summaries, SOAP notes, Research abstracts, General clinical notes.

---

## ⚡ Setup (5 minutes)

### Step 1 — Make sure Python is installed
Open your Terminal (Mac/Linux) or Command Prompt (Windows) and run:
```
python --version
```
You need Python 3.8 or higher. Download it free at https://python.org if needed.

### Step 2 — Install the dependencies
In your terminal, navigate to this folder and run:
```
pip install -r requirements.txt
```

### Step 3 — Add your API key
Open the `.env` file in any text editor and replace the placeholder with your real key:
```
ANTHROPIC_API_KEY=sk-ant-api03-YOUR-REAL-KEY-HERE
```
Get your key at: https://console.anthropic.com → API Keys → Create Key

### Step 4 — Run the app
```
streamlit run app.py
```
Your browser will open automatically at http://localhost:8501

---

## 💰 Cost estimate
- Claude Sonnet 4.6: ~$0.003 per summary
- 300 summaries ≈ $1.00
- You only pay for what you use

## 🔒 Security note
Your API key lives only in the `.env` file on your computer.
It is never sent anywhere except directly to Anthropic's servers.
Never share your `.env` file or commit it to GitHub.

---

## 🚀 Next steps to turn this into a product
1. Add PDF upload (use `pdfplumber` library)
2. Add export to Word/PDF (`python-docx` or `reportlab`)
3. Deploy online with Streamlit Cloud (free tier available)
4. Add user login and per-user history
