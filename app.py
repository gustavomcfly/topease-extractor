import io
import os
import re
from datetime import date

import pandas as pd
import streamlit as st
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from scraper.extractor import run_extraction


def to_excel_bytes(df: pd.DataFrame, sheet_name: str = "Trade Data") -> bytes:
    """Convert a DataFrame to a styled .xlsx file in memory with auto-fitted columns."""
    output = io.BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=sheet_name)
        ws = writer.sheets[sheet_name]

        # Style header row
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
        for cell in ws[1]:
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")

        # Freeze header row and enable AutoFilter
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

        # Apply number formats and auto-fit column widths
        number_formats = {
            "quantity": "#,##0",
            "amount(usd)": "#,##0.00",
            "uusd": "#,##0.0000",
        }

        for col_idx, col_name in enumerate(df.columns, start=1):
            col_letter = get_column_letter(col_idx)

            # Set Excel number format for numeric columns
            if col_name.lower() in number_formats:
                fmt = number_formats[col_name.lower()]
                for row_idx in range(2, len(df) + 2):
                    ws.cell(row=row_idx, column=col_idx).number_format = fmt

            # Calculate max text length in the column (header + values)
            max_len = max(
                len(str(col_name)),
                df.iloc[:, col_idx - 1].astype(str).map(len).max() if not df.empty else 0,
            )
            # Add padding and cap at 55 so long descriptions stay readable
            ws.column_dimensions[col_letter].width = min(max_len + 4, 55)

    return output.getvalue()


st.set_page_config(page_title="Topease Extractor", layout="wide")
st.title("Topease Trade Data Extractor")

with st.sidebar:
    st.header("Settings")
    cdp_url = st.text_input("Chrome Debug URL", value="http://localhost:9222")
    url_keyword = st.text_input("Tab URL Keyword", value="topease")
    custom_name = st.text_input(
        "File Name (optional)",
        placeholder="Leave blank to use default name",
    )
    remove_dupes = st.checkbox(
        "Remove identical rows",
        value=False,
        help="Leave unchecked to keep legitimate identical shipments on the same date.",
    )
    max_pages = st.number_input("Pages to Scrape", min_value=1, max_value=1000, value=3)
    min_delay = st.slider("Min Delay (sec)", 1.0, 10.0, 2.5)
    max_delay = st.slider("Max Delay (sec)", 2.0, 30.0, 5.0)

    st.subheader("Scrolling")
    scroll_step_pct = st.slider(
        "Scroll Step (% of table height)",
        min_value=20,
        max_value=100,
        value=70,
        step=5,
    )
    scroll_wait = st.slider(
        "Scroll Wait (sec)",
        min_value=0.10,
        max_value=2.00,
        value=0.25,
        step=0.05,
    )

if st.button("Start Extraction", type="primary"):
    progress_bar = st.progress(0)
    status_text = st.empty()

    def update_progress(page, total, row_count):
        progress_bar.progress(page / total)
        status_text.info(f"Scraped page {page}/{total} — {row_count} rows collected...")

    try:
        # Build sanitized base filename and live backup path before scraping starts
        raw_name = custom_name.strip() if custom_name.strip() else "topease_export"
        safe_name = re.sub(r'[\\/*?:"<>|,]+', "_", raw_name).strip(" _.")
        safe_name = re.sub(r"\s+", "_", safe_name)[:60] or "topease_export"
        backup_path = os.path.join("output", f"{safe_name}_{date.today()}_backup.csv")

        result = run_extraction(
            cdp_url=cdp_url,
            url_keyword=url_keyword,
            max_pages=int(max_pages),
            min_delay=min_delay,
            max_delay=max_delay,
            scroll_step_ratio=scroll_step_pct / 100.0,
            scroll_wait=scroll_wait,
            checkpoint_path=backup_path,
            progress_callback=update_progress,
        )

        headers = result["headers"]
        rows = result["rows"]
        error_msg = result["error"]

        if error_msg:
            st.warning(f"Extraction interrupted — {error_msg}")

        if rows:
            # 1. Remove overlay rows and normalize whitespace
            valid_rows = [r for r in rows if sum(1 for cell in r if cell.strip()) >= 4]
            df = pd.DataFrame(valid_rows)
            df = df.apply(lambda col: col.astype(str).str.replace("\xa0", " ").str.strip())

            # 2. Auto-align on YYYY-MM-DD trade date column and drop hidden popup tables
            date_col_idx = 0
            for idx in range(min(3, df.shape[1])):
                if df.iloc[:, idx].str.match(r"^\d{4}-\d{2}-\d{2}$").any():
                    date_col_idx = idx
                    break
            df = df.iloc[:, date_col_idx:]
            df = df[df.iloc[:, 0].str.match(r"^\d{4}-\d{2}-\d{2}$")]

            # 3. Drop empty columns and align headers
            df = df.replace("", pd.NA).dropna(axis=1, how="all").fillna("")
            clean_headers = [h for h in headers if h not in ("#", "Operation")]
            df.columns = [
                clean_headers[i] if i < len(clean_headers) else f"Col_{i+1}"
                for i in range(df.shape[1])
            ]

            # 4. Strip trailing "Translate" button text and optionally deduplicate
            df = df.apply(lambda col: col.str.replace(r"\s*Translate$", "", regex=True).str.strip())
            if remove_dupes:
                df = df.drop_duplicates()
            df = df.reset_index(drop=True)

            # 5. Convert numeric columns so Excel treats them as real numbers
            for col in ["quantity", "amount(usd)", "uusd"]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")

            # 6. Build final .xlsx filename, save to output/, and offer download
            final_filename = f"{safe_name}_{date.today()}.xlsx"
            final_path = os.path.join("output", final_filename)

            excel_bytes = to_excel_bytes(df)
            os.makedirs("output", exist_ok=True)
            with open(final_path, "wb") as f:
                f.write(excel_bytes)

            if error_msg:
                status_text.warning(
                    f"Partial extraction saved ({len(df)} rows) to `{final_path}`."
                )
            else:
                status_text.success(
                    f"Done! Extracted {len(df)} rows and saved to `{final_path}`."
                )

            st.download_button(
                label=f"Download {final_filename}",
                data=excel_bytes,
                file_name=final_filename,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        else:
            st.warning("Connected to the tab, but no table rows were found.")

    except Exception as e:
        st.error(f"Error: {e}")