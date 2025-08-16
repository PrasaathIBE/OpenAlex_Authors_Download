
import streamlit as st
import pandas as pd
import requests
from io import BytesIO

# -----------------------------
# Config / Constants
# -----------------------------
st.set_page_config(page_title="OpenAlex Author Downloader", layout="wide")

# Canonical mapping from messy names (as in the screenshot) to ISO-2 codes
RAW_COUNTRY_TO_ISO2 = {
    # Column 1
    "poland":"PL", "portugal":"PT", "spain":"ES", "Argentina":"AR",
    "Algeria":"DZ", "cuba":"CU", "netherland":"NL", "sweden":"SE",
    "belgeium":"BE", "Norway":"NO", "brazil":"BR", "Argentina ":"AR",
    "Algeria ":"DZ", "cuba ":"CU", "sri lank":"LK",
    # Column 2
    "pl":"PL", "pt":"PT", "es":"ES", "ar":"AR", "dz":"DZ", "cu":"CU",
    "nl":"NL", "se":"SE", "be":"BE", "no":"NO", "br":"BR", "Ar":"AR",
    "Dz":"DZ", "Cu":"CU", "lk":"LK",
    # Column 3
    "South Africa":"ZA", "bangladesh":"BD", "denmark":"DK", "indonesia":"ID",
    "finland":"FI", "japan":"JP", "thailand":"TH", "korea":"KR",
    "vietnam":"VN", "taiwan":"TW", "netherland ":"NL", "Sweden":"SE",
    "belgeium ":"BE", "norway":"NO",
    # Column 4 (mixed-case errors)
    "za":"ZA", "bd":"BD", "dk":"DK", "id":"ID", "fi":"FI", "jp":"JP",
    "th":"TH", "kr":"KR", "vn":"VN", "tw":"TW", "Nl":"NL", "se ":"SE",
    "be ":"BE", "no ":"NO",
    # Column 5
    "singapore":"SG", "Argentina  ":"AR", "china":"CN", "Taiwan":"TW",
    "South Koria":"KR", "Malaysia":"MY", "pakistan":"PK", "Hong kong":"HK",
    "india":"IN", "poland ":"PL", "portgual":"PT", "Nigeria":"NG",
    "south africa":"ZA", "bangaladesh":"BD",
    # Column 6 (ISO2 short)
    "sg":"SG", "ar ":"AR", "cn":"CN", "tw ":"TW", "kr ":"KR", "my":"MY",
    "pk":"PK", "hk":"HK", "in":"IN", "pl ":"PL", "pt ":"PT", "ng":"NG",
    "za ":"ZA", "bd ":"BD"
}

# Deduplicate and create a clean list of display names -> ISO codes
def normalize_key(k: str) -> str:
    return (k or "").strip().lower()

DISPLAY_TO_ISO = {}
for k, v in RAW_COUNTRY_TO_ISO2.items():
    DISPLAY_TO_ISO[k.strip()] = v.upper()

# Build a unique sorted list for the multiselect
unique_display_names = sorted({k.title() for k in DISPLAY_TO_ISO.keys() if k})

st.title("OpenAlex Author Downloader")

with st.expander("How this works", expanded=False):
    st.markdown(
        """
        - Select one or more countries (messy names from the sheet are normalized to ISO2 codes).
        - Choose **Per-page count** (max 200) and **Pages per country** to control total records.
        - Click **Fetch & Download** to retrieve authors (cursor pagination) filtered by `has_orcid:true`.
        - Output columns: ID, ORCID, Name, Institution, Country, H-index, Citations, Domains.
        """
    )

# -----------------------------
# Sidebar controls
# -----------------------------
selected_countries = st.sidebar.multiselect(
    "Select Countries",
    options=unique_display_names,
    default=["India", "United States"] if "United States" in unique_display_names else ["India"]
)

per_page = st.sidebar.number_input(
    "Per-page count (max 200)",
    min_value=10, max_value=200, value=200, step=10
)

pages_per_country = st.sidebar.number_input(
    "Pages per country (cursor pages)",
    min_value=1, max_value=1000, value=2, step=1,
    help="Total authors ≈ per_page × pages_per_country per country"
)

sort_by = st.sidebar.selectbox(
    "Sort authors by",
    options=["works_count:desc", "cited_by_count:desc", "relevance_score:desc"]
)

require_orcid = st.sidebar.checkbox("Require ORCID", value=True)

# -----------------------------
# Fetching logic
# -----------------------------

BASE_URL = "https://api.openalex.org/authors"

def fetch_country_authors(iso2: str, per_page: int, pages: int, sort_by: str, has_orcid: bool):
    session = requests.Session()
    session.headers.update({"User-Agent": "openalex-streamlit/1.0 (mailto:example@example.com)"})
    authors_rows = []

    # Build filter
    filt = f"last_known_institutions.country_code:{iso2}"
    if has_orcid:
        filt += ",has_orcid:true"

    cursor = "*"
    for p in range(pages):
        params = {
            "filter": filt,
            "sort": sort_by,
            "per_page": per_page,
            "cursor": cursor,
        }
        r = session.get(BASE_URL, params=params, timeout=30)
        r.raise_for_status()
        data = r.json()

        for author in data.get("results", []):
            # extract fields safely
            author_id = author.get("id")
            orcid = author.get("orcid")
            display_name = author.get("display_name")

            # Institution & country
            institution_name = None
            author_country = None
            lki = author.get("last_known_institutions") or []
            if lki:
                inst0 = lki[0] or {}
                institution_name = inst0.get("display_name")
                author_country = inst0.get("country_code")
            if not institution_name:
                affs = author.get("affiliations") or []
                if affs and isinstance(affs[0], dict):
                    inst = (affs[0].get("institution") or {})
                    institution_name = inst.get("display_name")
                    author_country = author_country or inst.get("country_code")

            summary_stats = author.get("summary_stats") or {}
            h_index = summary_stats.get("h_index")
            citations_count = author.get("cited_by_count")

            domains = []
            for topic in (author.get("topics") or [])[:10]:
                if not isinstance(topic, dict):
                    continue
                dom_name = (topic.get("domain") or {}).get("display_name")
                if dom_name and dom_name not in domains:
                    domains.append(dom_name)

            authors_rows.append({
                "ID": author_id,
                "ORCID": orcid,
                "Name": display_name,
                "Institution": institution_name,
                "Country": author_country or iso2,
                "H-index": h_index,
                "Citations": citations_count,
                "Domains": "; ".join(domains),
                "ISO2": iso2,
            })

        cursor = (data.get("meta") or {}).get("next_cursor")
        if not cursor:
            break

    return authors_rows

st.markdown("### Selection")
if not selected_countries:
    st.info("Please select at least one country on the left to begin.")
else:
    st.write(f"Countries selected: {', '.join(selected_countries)}")

run_btn = st.button("🔽 Fetch & Download")

if run_btn and selected_countries:
    # Map selections to ISO2 codes
    iso_list = []
    for disp in selected_countries:
        iso = DISPLAY_TO_ISO.get(disp.strip(), None)
        if iso:
            iso_list.append((disp, iso))

    if not iso_list:
        st.error("Could not map any selected countries to ISO codes. Please adjust selections.")
    else:
        all_rows = []
        progress = st.progress(0.0, text="Starting downloads...")
        status = st.empty()
        total_tasks = len(iso_list) * pages_per_country
        done = 0

        for disp, iso in iso_list:
            status.write(f"Fetching **{disp}** (ISO: {iso}) ...")
            rows = fetch_country_authors(iso, int(per_page), int(pages_per_country), sort_by, require_orcid)
            all_rows.extend(rows)
            done += pages_per_country
            progress.progress(min(done / total_tasks, 1.0))

        # Build DataFrame
        df = pd.DataFrame(all_rows).drop_duplicates(subset=["ID"]).reset_index(drop=True)
        st.success(f"Fetched {len(df)} unique authors across {len(iso_list)} country(ies).")

        # Preview
        with st.expander("Preview (first 50 rows)"):
            st.dataframe(df.head(50))

        # Download as CSV
        csv_buf = BytesIO()
        df.to_csv(csv_buf, index=False, encoding="utf-8")
        csv_bytes = csv_buf.getvalue()
        st.download_button(
            label="💾 Download CSV",
            data=csv_bytes,
            file_name="openalex_authors_by_countries.csv",
            mime="text/csv"
        )

        # Download as Excel
        xls_buf = BytesIO()
        with pd.ExcelWriter(xls_buf, engine="xlsxwriter") as writer:
            df.to_excel(writer, index=False, sheet_name="authors")
        xls_bytes = xls_buf.getvalue()
        st.download_button(
            label="💾 Download Excel",
            data=xls_bytes,
            file_name="openalex_authors_by_countries.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
