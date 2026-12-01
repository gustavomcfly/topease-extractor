import pandas as pd
import streamlit as st
from scraper.extractor import run_extraction

st.set_page_config(page_title="Topease Extractor", layout="wide")
st.title("Topease Trade Data Extractor")

with st.sidebar:
    st.header("Settings")
    cdp_url = st.text_input("Chrome Debug URL", value="http://localhost:9222")
    url_keyword = st.text_input("Tab URL Keyword", value="topease")
    max_pages = st.number_input("Pages to Scrape", min_value=1, max_value=100, value=3)
    min_delay = st.slider("Min Delay (sec)", 1.0, 10.0, 2.5)
    max_delay = st.slider("Max Delay (sec)", 2.0, 15.0, 5.0)

if st.button("Start Extraction", type="primary"):
    progress_bar = st.progress(0)
    status_text = st.empty()

    def update_progress(page, total, row_count):
        progress_bar.progress(page / total)
        status_text.info(f"Scraped page {page}/{total} — {row_count} rows collected...")

    try:
        headers, rows = run_extraction(
            cdp_url=cdp_url,
            url_keyword=url_keyword,
            max_pages=int(max_pages),
            min_delay=min_delay,
            max_delay=max_delay,
            progress_callback=update_progress,
        )

        if rows:
            # 1. Remove the extra fixed-column overlay rows (e.g., "1,,,,,,,," at the bottom)
            valid_rows = [r for r in rows if sum(1 for cell in r if cell.strip()) >= 4]

            # 2. Build DataFrame and clean hidden spaces
            df = pd.DataFrame(valid_rows)
            df = df.apply(lambda col: col.astype(str).str.replace("\xa0", " ").str.strip())

            # 3. Auto-align: find the column with YYYY-MM-DD dates and drop anything to its left
            date_col_idx = 0
            for idx in range(min(3, df.shape[1])):
                if df.iloc[:, idx].str.match(r"^\d{4}-\d{2}-\d{2}$").any():
                    date_col_idx = idx
                    break
            df = df.iloc[:, date_col_idx:]

            # 4. Drop any completely empty columns (like the trailing Operation placeholder)
            df = df.replace("", pd.NA).dropna(axis=1, how="all").fillna("")

            # 5. Align headers 1-to-1 starting from "trade date"
            clean_headers = [h for h in headers if h not in ("#", "Operation")]
            df.columns = [
                clean_headers[i] if i < len(clean_headers) else f"Col_{i+1}"
                for i in range(df.shape[1])
            ]

            # 6. Strip trailing "Translate" button text and deduplicate
            df = df.apply(lambda col: col.str.replace(r"\s*Translate$", "", regex=True).str.strip())
            df = df.drop_duplicates()

            status_text.success(f"Done! Extracted {len(df)} unique rows.")
            st.dataframe(df, use_container_width=True)

            # 7. Convert numeric columns so pandas formats decimals with commas for PT-BR Excel
            for col in ["quantity", "amount(usd)", "uusd"]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")

            # 8. Export with sep=";" and decimal="," for Brazilian Excel
            csv_bytes = df.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig")
            st.download_button(
                label="Download CSV (Excel PT-BR)",
                data=csv_bytes,
                file_name="topease_smart_cameras.csv",
                mime="text/csv",
            )
        else:
            st.warning("Connected to the tab, but no table rows were found.")

    except Exception as e:
        st.error(f"Error: {e}")