import streamlit as st
import anthropic
import json
import os
from datetime import datetime
from dotenv import load_dotenv
from pypdf import PdfReader
import io

load_dotenv()

st.set_page_config(
    page_title="Research Article Summarizer",
    page_icon="📄",
    layout="centered",
)

HISTORY_FILE = "history.json"
MAX_HISTORY = 50
MAX_SUMMARIES_PER_SESSION = 20

SYSTEM_PROMPT = """You are an expert research analyst helping a clinician/researcher quickly digest a peer-reviewed journal article. Output ONLY a valid JSON object — no markdown, no code fences, no explanation.

Schema:
{
  "title": "The article title only — do not include authors, journal, or year",
  "authors": ["List each author with their affiliation if available, e.g. 'Jane Smith, MD - Department of Cardiology, Stanford University'. Empty array if not stated"],
  "corresponding_author": "Name and email address of the corresponding author, e.g. 'Jane Smith, MD (jsmith@stanford.edu)'. Empty string if not stated",
  "methods": {
    "data_source": "Where the data came from, e.g. claims database, EHR, registry, prospective enrollment, survey. Be concise.",
    "study_design": "Type of study only, e.g. 'Randomized controlled trial', 'Retrospective cohort study', 'Cross-sectional survey', 'Meta-analysis'",
    "sample_size": "Total N and key group sizes if applicable, e.g. 'N=412 (206 intervention, 206 control)'",
    "sample_description": "Key population characteristics: setting, age range/mean, key inclusion criteria, condition studied. Concise.",
    "analysis_method": "Statistical or analytical approach used, e.g. 'Intention-to-treat analysis using mixed-effects models'"
  },
  "key_findings": ["3-6 bullet points of the main results, including key statistics (effect sizes, p-values, CIs) where available"],
  "clinical_implications": ["2-4 bullet points on what this means for practice, policy, or future research"],
  "strengths": ["1-4 bullet points on methodological or design strengths — empty array if none stated"],
  "limitations": ["1-4 bullet points on limitations or weaknesses — empty array if none stated"],
  "one_line_summary": "1 sentence plain-language takeaway of the article"
}

IMPORTANT: Each methods subsection should be 1 concise sentence or phrase — no fluff, just the essential information. If a field has no content, use an empty array [] for lists, empty string "" for strings, or "" for methods subsections that aren't stated. Never use placeholder text like None or N/A. Base your summary only on the text provided — do not invent authors, affiliations, emails, statistics, or findings not present in the document."""

SAMPLE_TEXT = """Title: Effectiveness of a Digital Behavioral Intervention for Type 2 Diabetes Management: A Randomized Controlled Trial

Authors:
Lily Chen, MD, PhD - Division of Endocrinology, University of California San Francisco
Rafael Martinez, MD - Department of Internal Medicine, Stanford University School of Medicine
Sonia Patel, PhD - Center for Digital Health, Stanford University School of Medicine

Corresponding Author: Lily Chen, MD, PhD (lily.chen@ucsf.edu)

Journal: Journal of Medical Internet Research, 2025

Abstract:
Background: Digital health interventions show promise for chronic disease management, but evidence on long-term glycemic outcomes remains limited.

Methods: We conducted a 12-month randomized controlled trial enrolling 412 adults with type 2 diabetes (HbA1c 7.5-11.0%) across 8 primary care clinics. Participants were randomized 1:1 to a digital behavioral intervention (app-based coaching, remote monitoring, and personalized feedback) or usual care. The primary outcome was change in HbA1c at 12 months. Secondary outcomes included weight change, medication adherence, and patient-reported quality of life.

Results: At 12 months, the intervention group demonstrated a mean HbA1c reduction of 1.2% (95% CI: 0.9-1.5) compared to 0.4% (95% CI: 0.2-0.6) in the usual care group (between-group difference: -0.8%, p<0.001). The intervention group also showed greater weight loss (mean difference -2.3 kg, 95% CI: -3.1 to -1.5, p<0.001) and improved medication adherence scores (78% vs 61%, p=0.003). Quality of life scores improved significantly more in the intervention arm (p=0.01). Engagement with the app declined over time, with 68% of participants active at month 1 versus 41% at month 12.

Limitations: The study was conducted in primary care settings with relatively high baseline digital literacy, which may limit generalizability to populations with lower technology access. Additionally, the unblinded design may have introduced reporting bias for self-reported outcomes such as quality of life and adherence. Engagement decline over time suggests sustainability challenges that were not fully addressed.

Conclusions: A digital behavioral intervention significantly improved glycemic control, weight, and patient-reported outcomes compared to usual care over 12 months. Declining engagement over time highlights the need for strategies to sustain long-term participation. These findings support consideration of digital interventions as an adjunct to standard diabetes care, though implementation should account for engagement attrition and population-specific technology access."""

EMPTY_PLACEHOLDERS = {"none", "n/a", "none noted", "null", "na", "no flags",
                      "no medications", "not applicable", "[]", ""}

def is_real_value(v) -> bool:
    if v is None:
        return False
    return str(v).strip().lower() not in EMPTY_PLACEHOLDERS

def extract_json(raw: str) -> dict:
    cleaned = raw.replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(cleaned)
    except Exception:
        pass
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end != -1:
        try:
            return json.loads(cleaned[start : end + 1])
        except Exception:
            pass
    try:
        return json.loads(raw)
    except Exception:
        return {}


def extract_text_from_pdf(uploaded_file) -> str:
    """Extract all text from an uploaded PDF file."""
    reader = PdfReader(io.BytesIO(uploaded_file.read()))
    text_parts = []
    for page in reader.pages:
        page_text = page.extract_text()
        if page_text:
            text_parts.append(page_text)
    return "\n\n".join(text_parts)


def load_history() -> list:
    """Load summary history from local JSON file."""
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []


def save_to_history(entry: dict):
    """Prepend a new entry to history and save, keeping only the most recent MAX_HISTORY items."""
    history = load_history()
    history.insert(0, entry)
    history = history[:MAX_HISTORY]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2)


def delete_history_entry(index: int):
    """Remove a single entry from history by index and save."""
    history = load_history()
    if 0 <= index < len(history):
        history.pop(index)
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2)


def clear_history():
    """Delete all history entries."""
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump([], f)


def summarize(document: str, api_key: str) -> dict:
    client = anthropic.Anthropic(api_key=api_key)
    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1500,
        system=SYSTEM_PROMPT,
        messages=[
            {"role": "user", "content": f"Summarize this peer-reviewed article as JSON:\n\n{document}"},
        ],
    )
    raw = response.content[0].text
    return extract_json(raw)


COMPARE_SYSTEM_PROMPT = """You are an expert research analyst. You will be given structured summaries of multiple peer-reviewed articles (as JSON). Compare them and output ONLY a valid JSON object — no markdown, no code fences, no explanation.

Schema:
{
  "overview": "1-2 sentences describing what is being compared (topic/condition in common)",
  "similarities": ["3-5 bullet points on what the studies agree on or share in design/findings"],
  "differences": ["3-5 bullet points on key differences in design, population, methods, or findings"],
  "conflicting_findings": ["bullet points describing any findings that directly conflict or contradict between studies — empty array if none"],
  "synthesis": "2-3 sentences giving an overall takeaway when considering all studies together"
}

IMPORTANT: If a field has no content, use an empty array []. Never use placeholder text like None or N/A. Base your comparison only on the provided summaries."""


def compare_articles(summaries: list, api_key: str) -> dict:
    client = anthropic.Anthropic(api_key=api_key)
    payload = json.dumps(summaries, indent=2)
    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1500,
        system=COMPARE_SYSTEM_PROMPT,
        messages=[
            {"role": "user", "content": f"Compare these article summaries as JSON:\n\n{payload}"},
        ],
    )
    raw = response.content[0].text
    return extract_json(raw)


# Order in which sections should be displayed
SECTION_ORDER = [
    "title",
    "authors",
    "corresponding_author",
    "methods",
    "key_findings",
    "clinical_implications",
    "strengths",
    "limitations",
]

SECTION_ICONS = {
    "title": "📄",
    "authors": "👥",
    "corresponding_author": "✉️",
    "methods": "🔬",
    "key_findings": "🔑",
    "clinical_implications": "🏥",
    "strengths": "✅",
    "limitations": "⚠️",
}

METHODS_SUBSECTION_LABELS = {
    "data_source": "Data Source",
    "study_design": "Study Design",
    "sample_size": "Sample Size",
    "sample_description": "Sample Description",
    "analysis_method": "Analysis Method",
}


def render_summary(data: dict):
    if not data:
        st.error("Could not parse the response. Please try again.")
        return

    # One-line takeaway at top
    summary = data.get("one_line_summary", "")
    if is_real_value(summary):
        st.info(f"**Bottom line:** {summary}")

    # Render sections in fixed order
    for key in SECTION_ORDER:
        if key not in data:
            continue
        value = data[key]
        label = key.replace("_", " ").title()
        icon = SECTION_ICONS.get(key, "")

        if key == "methods" and isinstance(value, dict):
            # Render methods as labeled subsections
            sub_items = []
            for sub_key in ["data_source", "study_design", "sample_size", "sample_description", "analysis_method"]:
                sub_val = value.get(sub_key, "")
                if is_real_value(sub_val):
                    sub_label = METHODS_SUBSECTION_LABELS.get(sub_key, sub_key.replace("_", " ").title())
                    sub_items.append((sub_label, sub_val))
            if not sub_items:
                continue
            st.markdown(f"### {icon} Methods")
            for sub_label, sub_val in sub_items:
                st.markdown(f"**{sub_label}:** {sub_val}")
            continue

        if isinstance(value, list):
            value = [v for v in value if is_real_value(v)]
            if not value:
                continue
            st.markdown(f"### {icon} {label}")
            for item in value:
                st.markdown(f"- {item}")
        elif is_real_value(value):
            st.markdown(f"### {icon} {label}")
            st.markdown(str(value))

    # Any extra fields not in our known order (future-proofing)
    for key, value in data.items():
        if key in SECTION_ORDER or key == "one_line_summary":
            continue
        label = key.replace("_", " ").title()
        if isinstance(value, list):
            value = [v for v in value if is_real_value(v)]
            if not value:
                continue
            st.markdown(f"### {label}")
            for item in value:
                st.markdown(f"- {item}")
        elif is_real_value(value):
            st.markdown(f"### {label}")
            st.markdown(str(value))

    with st.expander("View raw JSON"):
        st.code(json.dumps(data, indent=2), language="json")


COMPARISON_SECTION_ORDER = ["similarities", "differences", "conflicting_findings", "synthesis"]
COMPARISON_ICONS = {
    "similarities": "🟢",
    "differences": "🔁",
    "conflicting_findings": "⚠️",
    "synthesis": "🧩",
}


def render_comparison(data: dict):
    if not data:
        st.error("Could not parse the comparison response. Please try again.")
        return

    overview = data.get("overview", "")
    if is_real_value(overview):
        st.info(f"**Overview:** {overview}")

    for key in COMPARISON_SECTION_ORDER:
        if key not in data:
            continue
        value = data[key]
        label = key.replace("_", " ").title()
        icon = COMPARISON_ICONS.get(key, "")

        if isinstance(value, list):
            value = [v for v in value if is_real_value(v)]
            if not value:
                continue
            st.markdown(f"### {icon} {label}")
            for item in value:
                st.markdown(f"- {item}")
        elif is_real_value(value):
            st.markdown(f"### {icon} {label}")
            st.markdown(str(value))

    with st.expander("View raw JSON"):
        st.code(json.dumps(data, indent=2), language="json")


# ── UI ────────────────────────────────────────────────────────────────────────
st.title("📄 Research Article Summarizer")
st.caption("Paste or upload a peer-reviewed article and get a structured summary: study design, key findings, clinical implications, strengths, and limitations.")

# Rate limiting — per-session summary counter
if "summary_count" not in st.session_state:
    st.session_state["summary_count"] = 0

remaining = MAX_SUMMARIES_PER_SESSION - st.session_state["summary_count"]
if remaining <= 0:
    st.error(
        f"You've reached the limit of {MAX_SUMMARIES_PER_SESSION} summaries for this session. "
        "Please refresh the page to start a new session."
    )
elif remaining <= 5:
    st.warning(f"⚠️ {remaining} summar{'y' if remaining == 1 else 'ies'} remaining this session.")
else:
    st.caption(f"{remaining} of {MAX_SUMMARIES_PER_SESSION} summaries remaining this session.")

api_key = os.getenv("ANTHROPIC_API_KEY", "")
if not api_key:
    api_key = st.text_input(
        "Anthropic API key",
        type="password",
        placeholder="sk-ant-api03-...",
        help="Get your key at console.anthropic.com",
    )

st.divider()

tab1, tab2 = st.tabs(["📄 Single Article", "⚖️ Compare Articles"])

# ── TAB 1: Single Article ───────────────────────────────────────────────────
with tab1:
    # PDF upload
    uploaded_pdf = st.file_uploader("Upload a PDF (optional)", type=["pdf"], key="single_pdf")
    if uploaded_pdf is not None:
        if st.session_state.get("last_pdf_name") != uploaded_pdf.name:
            with st.spinner("Extracting text from PDF..."):
                try:
                    extracted_text = extract_text_from_pdf(uploaded_pdf)
                    if extracted_text.strip():
                        st.session_state["doc_text"] = extracted_text
                        st.session_state["last_pdf_name"] = uploaded_pdf.name
                        st.success(f"Extracted text from {uploaded_pdf.name}")
                    else:
                        st.warning("Could not extract any text from this PDF. It may be a scanned image — try a text-based PDF instead.")
                except Exception as e:
                    st.error(f"Could not read PDF: {e}")

    col1, col2 = st.columns([3, 1])
    with col2:
        if st.button("Load example", use_container_width=True):
            st.session_state["doc_text"] = SAMPLE_TEXT

    doc_text = st.text_area(
        "Paste the article text (abstract, full text, or key sections)",
        value=st.session_state.get("doc_text", ""),
        height=300,
        placeholder="Paste the article abstract or full text here...",
        key="doc_text",
    )

    if st.button("✨ Summarize Article", type="primary", use_container_width=True):
        if not api_key:
            st.warning("Please enter your Anthropic API key above.")
        elif not doc_text.strip():
            st.warning("Please paste or upload an article first.")
        elif st.session_state["summary_count"] >= MAX_SUMMARIES_PER_SESSION:
            st.error(f"You've reached the limit of {MAX_SUMMARIES_PER_SESSION} summaries for this session. Please refresh the page to start a new session.")
        else:
            with st.spinner("Reading and analyzing article..."):
                try:
                    result = summarize(doc_text, api_key)
                    st.session_state["summary_count"] += 1
                    st.divider()
                    render_summary(result)

                    # Save to history
                    save_to_history({
                        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
                        "title": result.get("title", "") or "Untitled article",
                        "summary": result,
                    })
                except anthropic.AuthenticationError:
                    st.error("Invalid API key. Please check it and try again.")
                except anthropic.RateLimitError:
                    st.error("Rate limit hit. Wait a moment and try again.")
                except Exception as e:
                    st.error(f"Something went wrong: {e}")


# ── TAB 2: Compare Articles ──────────────────────────────────────────────────
with tab2:
    st.caption("Upload 2-5 PDFs (or paste text for each) to summarize and compare them side by side.")

    num_articles = st.number_input("How many articles do you want to compare?", min_value=2, max_value=5, value=2, step=1)

    article_texts = []
    for i in range(int(num_articles)):
        st.markdown(f"**Article {i + 1}**")
        pdf_key = f"compare_pdf_{i}"
        text_key = f"compare_text_{i}"

        uploaded = st.file_uploader(f"Upload PDF for Article {i + 1} (optional)", type=["pdf"], key=pdf_key)
        if uploaded is not None:
            if st.session_state.get(f"last_{pdf_key}") != uploaded.name:
                with st.spinner(f"Extracting text from {uploaded.name}..."):
                    try:
                        extracted = extract_text_from_pdf(uploaded)
                        if extracted.strip():
                            st.session_state[text_key] = extracted
                            st.session_state[f"last_{pdf_key}"] = uploaded.name
                            st.success(f"Extracted text from {uploaded.name}")
                        else:
                            st.warning("Could not extract text from this PDF. It may be a scanned image.")
                    except Exception as e:
                        st.error(f"Could not read PDF: {e}")

        text_val = st.text_area(
            f"Article {i + 1} text",
            value=st.session_state.get(text_key, ""),
            height=150,
            placeholder="Paste article text here...",
            key=text_key,
            label_visibility="collapsed",
        )
        article_texts.append(text_val)
        st.divider()

    if st.button("⚖️ Summarize & Compare", type="primary", use_container_width=True):
        # Each article summary + 1 final comparison call all count toward the limit
        calls_needed = int(num_articles) + 1
        if not api_key:
            st.warning("Please enter your Anthropic API key above.")
        elif any(not t.strip() for t in article_texts):
            st.warning("Please provide text for all articles before comparing.")
        elif st.session_state["summary_count"] + calls_needed > MAX_SUMMARIES_PER_SESSION:
            st.error(
                f"This comparison needs {calls_needed} API calls, but you only have "
                f"{MAX_SUMMARIES_PER_SESSION - st.session_state['summary_count']} remaining this session. "
                "Please refresh the page to start a new session, or compare fewer articles."
            )
        else:
            try:
                summaries = []
                for i, text in enumerate(article_texts):
                    with st.spinner(f"Summarizing article {i + 1} of {len(article_texts)}..."):
                        summary = summarize(text, api_key)
                        st.session_state["summary_count"] += 1
                        summaries.append(summary)

                        # Save each to history too
                        save_to_history({
                            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
                            "title": summary.get("title", "") or f"Untitled article {i + 1}",
                            "summary": summary,
                        })

                # Show individual summaries
                st.divider()
                st.subheader("Individual Summaries")
                for i, summary in enumerate(summaries):
                    title = summary.get("title", "") or f"Article {i + 1}"
                    with st.expander(f"Article {i + 1}: {title}", expanded=False):
                        render_summary(summary)

                # Generate comparison
                st.divider()
                st.subheader("⚖️ Comparison")
                with st.spinner("Comparing articles..."):
                    comparison = compare_articles(summaries, api_key)
                    st.session_state["summary_count"] += 1
                    render_comparison(comparison)

            except anthropic.AuthenticationError:
                st.error("Invalid API key. Please check it and try again.")
            except anthropic.RateLimitError:
                st.error("Rate limit hit. Wait a moment and try again.")
            except Exception as e:
                st.error(f"Something went wrong: {e}")


# ── History ──────────────────────────────────────────────────────────────────
st.divider()
st.subheader("📚 History")

history = load_history()

if not history:
    st.caption("Your past summaries will appear here.")
else:
    col_a, col_b = st.columns([3, 1])
    with col_a:
        st.caption(f"{len(history)} saved summar{'y' if len(history) == 1 else 'ies'} (most recent first)")
    with col_b:
        if st.button("Clear all", use_container_width=True):
            clear_history()
            st.rerun()

    for i, entry in enumerate(history):
        title = entry.get("title", "Untitled article")
        timestamp = entry.get("timestamp", "")
        with st.expander(f"{title}  —  {timestamp}"):
            render_summary(entry.get("summary", {}))
            if st.button("🗑️ Delete this entry", key=f"delete_{i}"):
                delete_history_entry(i)
                st.rerun()

