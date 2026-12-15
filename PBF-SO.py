import streamlit as st
import pandas as pd
import requests
import sqlite3
import io
import os
from datetime import datetime

# ============================================================
# 1. STREAMLIT CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="SAP Material Stock Dashboard",
    page_icon="📦",
    layout="wide"
)

st.title("📦 Material Stock Dashboard")
st.caption("Import material stock information from the external API")

# ============================================================
# 2. API CONFIGURATION
# ============================================================

# Copy the complete Request URL from Chrome DevTools.
# Network > Select export request > Headers > Request URL

DEFAULT_API_URL = (
    "https://YOUR-API-HOST/"
    "api/v1/material/availability-on-stock/export?country=Angola"
)

# Optional Streamlit secrets:
#
# API_URL = "https://your-real-api-host/api/v1/material/availability-on-stock/export?country=Angola"
# API_TOKEN = "your_bearer_token"
# API_COOKIE = "your_session_cookie"
#
# Do not hardcode real credentials in your source code.

def get_secret(name, default=""):
    try:
        return st.secrets.get(name, default)
    except Exception:
        return default


API_URL = get_secret("API_URL", DEFAULT_API_URL)

API_TOKEN = get_secret("API_TOKEN", "")
API_COOKIE = get_secret("API_COOKIE", "")

# ============================================================
# 3. DATABASE CONFIGURATION
# ============================================================

# SQLite persists between local application reruns.
# On Streamlit Community Cloud, local files are not guaranteed
# to survive application restarts or redeployments.
#
# For permanent cloud storage, use PostgreSQL.

DATABASE = "material_stock.db"
TABLE_NAME = "material_stock"

def get_connection():
    return sqlite3.connect(DATABASE)


# ============================================================
# 4. API REQUEST FUNCTION
# ============================================================

def fetch_api_data(api_url, token="", cookie="", payload=None):

    headers = {
        "Accept": (
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet, application/octet-stream, */*"
        ),
        "User-Agent": "Streamlit-Material-Stock/1.0"
    }

    if token:
        headers["Authorization"] = f"Bearer {token}"

    if cookie:
        headers["Cookie"] = cookie

    try:

        # Screenshot confirms POST, but does not show whether
        # the request has a JSON body.
        #
        # If DevTools > Payload shows JSON, provide it below.
        # Otherwise send the POST request without a body.

        request_args = {
            "url": api_url,
            "headers": headers,
            "timeout": 180
        }

        if payload is not None:
            request_args["json"] = payload
            headers["Content-Type"] = "application/json"

        response = requests.post(**request_args)

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        content = response.content

        # Check for an Excel XLSX response.
        is_xlsx = (
            content.startswith(b"PK\x03\x04")
            or "spreadsheetml" in content_type
        )

        is_xls = (
            content.startswith(b"\xd0\xcf\x11\xe0")
        )

        if is_xlsx:
            df = pd.read_excel(
                io.BytesIO(content),
                engine="openpyxl"
            )

        elif is_xls:
            df = pd.read_excel(
                io.BytesIO(content),
                engine="xlrd"
            )

        elif "csv" in content_type:
            df = pd.read_csv(
                io.BytesIO(content)
            )

        elif "json" in content_type:

            data = response.json()

            if isinstance(data, list):
                df = pd.json_normalize(data)

            elif isinstance(data, dict):

                records = next(
                    (
                        data[key]
                        for key in ("data", "items", "results")
                        if isinstance(data.get(key), list)
                    ),
                    None
                )

                if records is not None:
                    df = pd.json_normalize(records)
                else:
                    df = pd.json_normalize(data)

            else:
                raise ValueError(
                    "Unsupported JSON response structure."
                )

        else:
            raise ValueError(
                "Unexpected API response format. "
                f"Content-Type: {content_type}. "
                "Check authentication and the API request payload."
            )

        return df

    except requests.exceptions.HTTPError as e:

        status = e.response.status_code

        if status == 401:
            st.error(
                "Authentication failed. "
                "Check your Bearer token or session cookie."
            )

        elif status == 403:
            st.error(
                "Access denied. Your account may not have "
                "permission to export this information."
            )

        else:
            st.error(
                f"API request failed with HTTP status {status}."
            )

        return None

    except requests.exceptions.RequestException as e:
        st.error(f"Connection error: {e}")
        return None

    except Exception as e:
        st.error(f"Data processing error: {e}")
        return None


# ============================================================
# 5. SAVE DATA TO SQLITE
# ============================================================

def save_to_database(df):

    with get_connection() as conn:

        df.to_sql(
            TABLE_NAME,
            conn,
            if_exists="replace",
            index=False
        )

    return True


# ============================================================
# 6. LOAD DATA FROM SQLITE
# ============================================================

def load_from_database():

    try:

        with get_connection() as conn:

            df = pd.read_sql_query(
                f'SELECT * FROM "{TABLE_NAME}"',
                conn
            )

        return df

    except Exception:
        return pd.DataFrame()


# ============================================================
# 7. SESSION STATE
# ============================================================

if "material_df" not in st.session_state:
    st.session_state.material_df = load_from_database()

if "last_update" not in st.session_state:
    st.session_state.last_update = None


# ============================================================
# 8. SIDEBAR CONFIGURATION
# ============================================================

with st.sidebar:

    st.header("⚙️ API Configuration")

    api_url = st.text_input(
        "API Endpoint",
        value=API_URL
    )

    token = st.text_input(
        "Bearer Token",
        value=API_TOKEN,
        type="password"
    )

    cookie = st.text_input(
        "Session Cookie (if required)",
        value=API_COOKIE,
        type="password"
    )

    st.divider()

    st.subheader("Request Payload")

    payload_text = st.text_area(
        "Optional JSON payload",
        value="",
        height=100,
        help=(
            "Copy the JSON request body from "
            "Chrome DevTools > Network > Payload, "
            "if the API requires one."
        )
    )

    st.divider()

    import_button = st.button(
        "🔄 Import / Refresh API Data",
        use_container_width=True,
        type="primary"
    )


# ============================================================
# 9. IMPORT DATA FROM API
# ============================================================

if import_button:

    import json

    if (
        not api_url.startswith("https://")
        or "YOUR-API-HOST" in api_url
    ):
        st.error(
            "Please enter the complete HTTPS API endpoint."
        )

    else:

        payload = None
        valid_payload = True

        if payload_text.strip():

            try:
                payload = json.loads(payload_text)

            except json.JSONDecodeError as e:
                st.error(f"Invalid JSON payload: {e}")
                valid_payload = False

        if valid_payload:

            with st.spinner("Importing material stock data..."):

                df = fetch_api_data(
                    api_url=api_url,
                    token=token,
                    cookie=cookie,
                    payload=payload
                )

                if df is not None and not df.empty:

                    # Normalize column names.
                    df.columns = (
                        df.columns.astype(str).str.strip()
                    )

                    # Remove completely empty rows.
                    df = df.dropna(how="all")

                    # Save data locally.
                    save_to_database(df)

                    # Store data in session state.
                    st.session_state.material_df = df

                    st.session_state.last_update = (
                        datetime.now().strftime(
                            "%Y-%m-%d %H:%M:%S"
                        )
                    )

                    st.success(
                        f"Successfully imported "
                        f"{len(df):,} records!"
                    )

                elif df is not None:
                    st.warning(
                        "The API returned an empty dataset."
                    )


# ============================================================
# 10. DISPLAY DATA
# ============================================================

df = st.session_state.material_df

if not df.empty:

    st.divider()

    st.subheader("📊 Material Stock Overview")

    # --------------------------------------------------------
    # KPI CARDS
    # --------------------------------------------------------

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        st.metric(
            "Total Records",
            f"{len(df):,}"
        )

    with col2:

        if "Material" in df.columns:
            unique_materials = df["Material"].nunique()
        else:
            unique_materials = 0

        st.metric(
            "Unique Materials",
            f"{unique_materials:,}"
        )

    with col3:

        plant_column = next(
            (
                col for col in ["Plant", "Plant Code"]
                if col in df.columns
            ),
            None
        )

        total_plants = (
            df[plant_column].nunique()
            if plant_column else 0
        )

        st.metric(
            "Total Plants",
            f"{total_plants:,}"
        )

    with col4:

        if "FASD" in df.columns:

            dead_materials = (
                df["FASD"]
                .astype(str)
                .str.strip()
                .str.lower()
                .eq("dead")
                .sum()
            )

        else:
            dead_materials = 0

        st.metric(
            "Dead Materials",
            f"{dead_materials:,}"
        )

    # --------------------------------------------------------
    # FILTERS
    # --------------------------------------------------------

    st.divider()
    st.subheader("🔎 Filter Material Data")

    filtered_df = df.copy()

    filter_columns = [
        "Plant",
        "Plant Code",
        "Material Group",
        "Material Discipline",
        "Criticality",
        "FASD",
        "Availability Status",
        "Blocking Status"
    ]

    available_filters = [
        col for col in filter_columns
        if col in filtered_df.columns
    ]

    if available_filters:

        filter_grid = st.columns(3)

        for i, column in enumerate(available_filters):

            with filter_grid[i % 3]:

                options = sorted(
                    filtered_df[column]
                    .dropna()
                    .astype(str)
                    .unique()
                    .tolist()
                )

                selected = st.multiselect(
                    column,
                    options=options,
                    key=f"filter_{column}"
                )

                if selected:

                    filtered_df = filtered_df[
                        filtered_df[column]
                        .astype(str)
                        .isin(selected)
                    ]

    # --------------------------------------------------------
    # SEARCH MATERIALS
    # --------------------------------------------------------

    search_text = st.text_input(
        "Search Material / Description / Manufacturer",
        placeholder="Enter material number or description"
    )

    if search_text:

        search_columns = [
            col for col in filtered_df.columns
            if any(
                term in col.lower()
                for term in [
                    "material",
                    "description",
                    "manufacturer",
                    "part number"
                ]
            )
        ]

        if search_columns:

            mask = pd.Series(
                False,
                index=filtered_df.index
            )

            for column in search_columns:

                mask |= (
                    filtered_df[column]
                    .astype(str)
                    .str.contains(
                        search_text,
                        case=False,
                        na=False,
                        regex=False
                    )
                )

            filtered_df = filtered_df[mask]

    # --------------------------------------------------------
    # DATA TABLE
    # --------------------------------------------------------

    st.divider()

    st.subheader("📋 Material Stock Data")

    st.caption(
        f"Displaying {len(filtered_df):,} "
        f"of {len(df):,} records"
    )

    st.dataframe(
        filtered_df,
        use_container_width=True,
        hide_index=True,
        height=550
    )

    # --------------------------------------------------------
    # DOWNLOAD EXCEL
    # --------------------------------------------------------

    output = io.BytesIO()

    with pd.ExcelWriter(
        output,
        engine="openpyxl"
    ) as writer:

        filtered_df.to_excel(
            writer,
            index=False,
            sheet_name="Material Stock"
        )

    st.download_button(
        label="📥 Download Filtered Data (Excel)",
        data=output.getvalue(),
        file_name="material_stock_export.xlsx",
        mime=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
        use_container_width=True
    )

    # --------------------------------------------------------
    # LAST UPDATE
    # --------------------------------------------------------

    if st.session_state.last_update:

        st.caption(
            "Last API refresh: "
            f"{st.session_state.last_update}"
        )

else:

    st.info(
        "No material stock data available. "
        "Configure the API endpoint and click "
        "'Import / Refresh API Data'."
    )
