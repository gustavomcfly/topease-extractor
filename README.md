# Topease Trade Data Extractor

A local Python + Streamlit tool that connects to your logged-in Google Chrome session, extracts trade records from Topease, and exports them directly to a formatted Excel (`.xlsx`) file.

## Requirements

- Windows 10 / 11
- Google Chrome
- [Python 3.11+](https://www.python.org/downloads/) _(check **"Add python.exe to PATH"** during installation)_

## How to Run

1. Download and unzip this repository.
2. Double-click **`Start_Topease_Extractor.bat`**.
   - On the first run, it automatically installs the required libraries (~1 minute).
   - It will open a Chrome window in debug mode and launch the extractor dashboard in your browser.

## How to Use

1. Log into **Topease** in the Chrome window that opens and apply your search filters.
2. Switch to the **Topease Trade Data Extractor** tab (`http://localhost:8501`).
3. Set the number of pages to scrape (and an optional file name) in the sidebar.
4. Click **Start Extraction**, then click **Download** to save your `.xlsx` file.
