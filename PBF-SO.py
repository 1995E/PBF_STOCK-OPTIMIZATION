import streamlit as st
import pandas as pd
import requests
import sqlite3
import io
import json
import zipfile

from datetime import datetime
from urllib.parse import urlparse

# ============================================================
# 1. PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Material Stock Dashboard",
    page_icon="📦",
    layout="wide"
)

st.title("📦 Material Stock Dashboard")
st.caption("Import material stock information from an external API")

# ============================================================
# 2. API CONFIGURATION
# ============================================================

# Copy the exact Request URL from Chrome DevTools.
# Do not use an approximate or reconstructed hostname.

DEFAULT_API_URL = (
    "https://YOUR-API-HOST/"
    "api/v1/material/availability-on-stock/export"
    "?country=Angola"
)

DATABASE = "material_stock.db"
TABLE_NAME = "material_stock"


def get_secret(name, default=""):
    try:
        return st.secrets.get(name, default)
    except Exception:
        return default


API_URL = get_secret("API_URL", DEFAULT_API_URL)
API_TOKEN = get_secret("API_TOKEN", "")
API_COOKIE = get_secret("API_COOKIE", "")

# ============================================================
# 3. DATABASE FUNCTIONS
# ============================================================

def get_connection():
    return sqlite3.connect(DATABASE, timeout=30)


def save_to_database(df):

    with get_connection() as conn:

        df.to_sql(
            TABLE_NAME,
            conn,
            if_exists="replace",
            index=False
        )


def load_from_database():

    try:

        with get_connection() as conn:

            return pd.read_sql_query(
                f'SELECT * FROM "{TABLE_NAME}"',
                conn
            )

    except Exception:
        return pd.DataFrame()


# ============================================================
# 4. SESSION STATE
# ============================================================

if "material_df" not in st.session_state:
    st.session_state.material_df = load_from_database()

if "last_update" not in st.session_state:
    st.session_state.last_update = None

if "api_diagnostics" not in st.session_state:
    st.session_state.api_diagnostics = None


# ============================================================
# 5. VALIDATE API URL
# ============================================================

def validate_api_url(url):

    parsed = urlparse(url)

    if parsed.scheme != "https":
        raise ValueError(
            "The API endpoint must use HTTPS."
        )

    if not parsed.netloc:
        raise ValueError(
            "The API endpoint has no valid hostname."
        )

    if "YOUR-API-HOST" in url:
        raise ValueError(
            "Replace YOUR-API-HOST with the actual API hostname."
        )

    return True


# ============================================================
# 6. BUILD REQUEST HEADERS
# ============================================================

def build_headers(token="", cookie="", extra_headers=None):

    headers = {
        "Accept": (
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet, "
            "application/vnd.ms-excel, "
            "application/json, */*"
        ),
        "User-Agent": "Mozilla/5.0"
    }

    if token.strip():

        clean_token = token.strip()

        if clean_token.lower().startswith("bearer "):
            clean_token = clean_token[7:].strip()

        headers["Authorization"] = (
            f"Bearer {clean_token}"
        )

    if cookie.strip():
        headers["Cookie"] = cookie.strip()

    if extra_headers:
        headers.update(extra_headers)

    return headers


# ============================================================
# 7. PARSE API RESPONSE
# ============================================================

def parse_api_response(response):

    content = response.content

    content_type = response.headers.get(
        "Content-Type", ""
    ).lower()

    # --------------------------------------------------------
    # XLSX
    # --------------------------------------------------------

    if (
        content.startswith(b"PK\x03\x04")
        or "spreadsheetml" in content_type
    ):

        if not zipfile.is_zipfile(io.BytesIO(content)):
            raise ValueError(
                "The response is not a valid XLSX file."
            )

        df = pd.read_excel(
            io.BytesIO(content),
            engine="openpyxl"
        )

        return df

    # --------------------------------------------------------
    # XLS
    # --------------------------------------------------------

    if content.startswith(b"\xd0\xcf\x11\xe0"):

        return pd.read_excel(
            io.BytesIO(content),
            engine="xlrd"
        )

    # --------------------------------------------------------
    # CSV
    # --------------------------------------------------------

    if "csv" in content_type:

        return pd.read_csv(
            io.BytesIO(content)
        )

    # --------------------------------------------------------
    # JSON
    # --------------------------------------------------------

    if (
        "json" in content_type
        or content.lstrip().startswith((b"{", b"["))
    ):

        data = response.json()

        if isinstance(data, list):
            return pd.json_normalize(data)

        if isinstance(data, dict):

            for key in [
                "data",
                "items",
                "results",
                "content",
                "records"
            ]:

                if isinstance(data.get(key), list):
                    return pd.json_normalize(data[key])

            return pd.json_normalize(data)

    # --------------------------------------------------------
    # UNEXPECTED RESPONSE
    # --------------------------------------------------------

    raise ValueError(
        "Unexpected API response format. "
        f"Content-Type: {content_type}. "
        "The endpoint may have returned an HTML login page "
        "or an unsupported file format."
    )


# ============================================================
# 8. API CONNECTION FUNCTION
# ============================================================

def fetch_api_data(
    api_url,
    token="",
    cookie="",
    payload=None,
    request_mode="No body",
    extra_headers=None,
    timeout=180
):

    diagnostics = {
        "status_code": None,
        "content_type": None,
        "response_preview": None,
        "error": None
    }

    try:

        validate_api_url(api_url)

        headers = build_headers(
            token=token,
            cookie=cookie,
            extra_headers=extra_headers
        )

        request_args = {
            "url": api_url,
            "headers": headers,
            "timeout": timeout,
            "allow_redirects": True
        }

        # ----------------------------------------------------
        # REQUEST BODY
        # ----------------------------------------------------

        if request_mode == "JSON":

            headers["Content-Type"] = "application/json"

            request_args["json"] = (
                payload if payload is not None else {}
            )

        elif request_mode == "Form data":

            headers["Content-Type"] = (
                "application/x-www-form-urlencoded"
            )

            request_args["data"] = (
                payload if payload is not None else {}
            )

        elif request_mode == "No body":
            pass

        # ----------------------------------------------------
        # EXECUTE POST REQUEST
        # ----------------------------------------------------

        response = requests.post(**request_args)

        diagnostics["status_code"] = response.status_code

        diagnostics["content_type"] = (
            response.headers.get("Content-Type", "")
        )

        diagnostics["response_preview"] = (
            response.text[:3000]
            if "json" in diagnostics["content_type"].lower()
            or "text" in diagnostics["content_type"].lower()
            else "Binary response"
        )

        # ----------------------------------------------------
        # HANDLE HTTP ERRORS
        # ----------------------------------------------------

        if response.status_code == 400:

            diagnostics["error"] = (
                "HTTP 400: Bad Request. "
                "The API may require a different payload."
            )

            return None, diagnostics

        elif response.status_code == 401:

            diagnostics["error"] = (
                "HTTP 401: Authentication failed. "
                "The Bearer token may be expired or invalid."
            )

            return None, diagnostics

        elif response.status_code == 403:

            diagnostics["error"] = (
                "HTTP 403: Access denied. "
                "Check API permissions, cookies, or CSRF headers."
            )

            return None, diagnostics

        elif response.status_code == 404:

            diagnostics["error"] = (
                "HTTP 404: Endpoint not found. "
                "Verify the complete API URL."
            )

            return None, diagnostics

        elif response.status_code == 405:

            diagnostics["error"] = (
                "HTTP 405: Method not allowed. "
                "Verify that POST is supported."
            )

            return None, diagnostics

        elif response.status_code == 500:

            diagnostics["error"] = (
                "HTTP 500: Internal Server Error. "
                "The server failed while processing the request. "
                "Compare the request URL, payload, headers, "
                "authentication and cookies against the "
                "successful browser request."
            )

            return None, diagnostics

        elif response.status_code == 502:

            diagnostics["error"] = (
                "HTTP 502: Bad Gateway. "
                "The API gateway could not obtain a valid "
                "response from the upstream server."
            )

            return None, diagnostics

        elif response.status_code == 503:

            diagnostics["error"] = (
                "HTTP 503: Service Unavailable."
            )

            return None, diagnostics

        elif response.status_code == 504:

            diagnostics["error"] = (
                "HTTP 504: Gateway Timeout."
            )

            return None, diagnostics

        response.raise_for_status()

        # ----------------------------------------------------
        # PARSE RESPONSE
        # ----------------------------------------------------

        df = parse_api_response(response)

        if df.empty:

            diagnostics["error"] = (
                "The API returned an empty dataset."
            )

            return None, diagnostics

        df.columns = (
            df.columns.astype(str).str.strip()
        )

        df = df.dropna(how="all")

        return df, diagnostics

    except requests.exceptions.Timeout:

        diagnostics["error"] = (
            "Connection timeout. The API did not respond "
            "within the configured time."
        )

    except requests.exceptions.ConnectionError as e:

        diagnostics["error"] = (
            f"Connection failed: {str(e)}"
        )

    except requests.exceptions.RequestException as e:

        diagnostics["error"] = (
            f"HTTP request error: {str(e)}"
        )

    except Exception as e:

        diagnostics["error"] = (
            f"Processing error: {str(e)}"
        )

    return None, diagnostics


# ============================================================
# 9. SIDEBAR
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

    st.subheader("Request Configuration")

    request_mode = st.selectbox(
        "POST Request Body",
        [
            "No body",
            "JSON",
            "Form data"
        ],
        index=0
    )

    payload_text = st.text_area(
        "Request Payload",
        value="",
        height=120,
        help=(
            "Copy the request body from "
            "Chrome DevTools > Network > Payload."
        )
    )

    st.divider()

    st.subheader("Additional Headers")

    extra_headers_text = st.text_area(
        "Custom Headers (JSON)",
        value="",
        height=100,
        help=(
            'Example: {"X-CSRF-Token": "your-token"}. '
            "Do not enter credentials in this field "
            "unless absolutely required."
        )
    )

    st.divider()

    timeout = st.number_input(
        "Request Timeout (seconds)",
        min_value=30,
        max_value=600,
        value=180,
        step=30
    )

    import_button = st.button(
        "🔄 Import / Refresh API Data",
        type="primary",
        use_container_width=True
    )


# ============================================================
# 10. IMPORT DATA
# ============================================================

if import_button:

    payload = None
    extra_headers = None
    valid_request = True

    # --------------------------------------------------------
    # PARSE PAYLOAD
    # --------------------------------------------------------

    if request_mode != "No body":

        if payload_text.strip():

            try:

                payload = json.loads(payload_text)

                if not isinstance(payload, dict):
                    raise ValueError(
                        "The payload must be a JSON object."
                    )

            except Exception as e:

                st.error(
                    f"Invalid request payload: {e}"
                )

                valid_request = False

        else:
            payload = {}

    # --------------------------------------------------------
    # PARSE ADDITIONAL HEADERS
    # --------------------------------------------------------

    if extra_headers_text.strip():

        try:

            extra_headers = json.loads(
                extra_headers_text
            )

            if not isinstance(extra_headers, dict):
                raise ValueError(
                    "Headers must be a JSON object."
                )

            extra_headers = {
                str(key): str(value)
                for key, value in extra_headers.items()
            }

        except Exception as e:

            st.error(
                f"Invalid custom headers: {e}"
            )

            valid_request = False

    # --------------------------------------------------------
    # CALL API
    # --------------------------------------------------------

    if valid_request:

        with st.spinner(
            "Connecting to API and importing material data..."
        ):

            df, diagnostics = fetch_api_data(
                api_url=api_url,
                token=token,
                cookie=cookie,
                payload=payload,
                request_mode=request_mode,
                extra_headers=extra_headers,
                timeout=timeout
            )

        st.session_state.api_diagnostics = diagnostics

        if df is not None and not df.empty:

            try:

                save_to_database(df)

                st.session_state.material_df = df

                st.session_state.last_update = (
                    datetime.now().strftime(
                        "%Y-%m-%d %H:%M:%S"
                    )
                )

                st.success(
                    f"Successfully imported {len(df):,} records."
                )

            except Exception as e:

                st.error(
                    f"Data imported but database save failed: {e}"
                )

                st.session_state.material_df = df

        else:

            st.error(
                diagnostics.get(
                    "error",
                    "Unable to import data."
                )
            )


# ============================================================
# 11. API DIAGNOSTICS
# ============================================================

diagnostics = st.session_state.api_diagnostics

if diagnostics:

    with st.expander(
        "🔍 API Diagnostics",
        expanded=bool(diagnostics.get("error"))
    ):

        st.write(
            "HTTP Status:",
            diagnostics.get("status_code")
        )

        st.write(
            "Response Content-Type:",
            diagnostics.get("content_type")
        )

        if diagnostics.get("error"):

            st.error(
                diagnostics["error"]
            )

        st.subheader("Server Response")

        response_preview = diagnostics.get(
            "response_preview"
        )

        if response_preview:

            st.code(
                response_preview,
                language="text"
            )

        st.info(
            "For HTTP 500, compare the successful browser "
            "request with the Streamlit request. "
            "Check the exact URL, POST payload, "
            "authentication headers, session cookies, "
            "CSRF requirements and server logs. "
            "A server-side defect may also require "
            "the API administrator to investigate."
        )


# ============================================================
# 12. DATA DASHBOARD
# ============================================================

df = st.session_state.material_df

if df is not None and not df.empty:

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

        material_col = next(
            (
                col for col in [
                    "Material",
                    "Material Number",
                    "Material Code"
                ]
                if col in df.columns
            ),
            None
        )

        unique_materials = (
            df[material_col].nunique()
            if material_col else 0
        )

        st.metric(
            "Unique Materials",
            f"{unique_materials:,}"
        )

    with col3:

        plant_col = next(
            (
                col for col in [
                    "Plant",
                    "Plant Code"
                ]
                if col in df.columns
            ),
            None
        )

        total_plants = (
            df[plant_col].nunique()
            if plant_col else 0
        )

        st.metric(
            "Total Plants",
            f"{total_plants:,}"
        )

    with col4:

        dead_materials = 0

        if "FASD" in df.columns:

            dead_materials = (
                df["FASD"]
                .astype(str)
                .str.strip()
                .str.lower()
                .eq("dead")
                .sum()
            )

        st.metric(
            "Dead Materials",
            f"{dead_materials:,}"
        )

    # --------------------------------------------------------
    # FILTERS
    # --------------------------------------------------------

    st.divider()

    st.subheader("🔎 Material Filters")

    filtered_df = df.copy()

    filter_columns = [
        "Plant",
        "Plant Code",
        "Material Group",
        "Material Discipline",
        "Material Regime",
        "Criticality",
        "FASD",
        "Availability Status",
        "Blocking Status"
    ]

    available_filters = [
        col for col in filter_columns
        if col in df.columns
    ]

    filter_grid = st.columns(3)

    for i, column in enumerate(available_filters):

        with filter_grid[i % 3]:

            options = sorted(
                df[column]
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
    # MATERIAL SEARCH
    # --------------------------------------------------------

    search_text = st.text_input(
        "Search Material",
        placeholder=(
            "Material number, description or manufacturer"
        )
    )

    if search_text.strip():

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
                        regex=False,
                        na=False
                    )
                )

            filtered_df = filtered_df[mask]

    # --------------------------------------------------------
    # DISPLAY DATA
    # --------------------------------------------------------

    st.divider()

    st.subheader("📋 Material Stock Data")

    st.caption(
        f"Showing {len(filtered_df):,} "
        f"of {len(df):,} records"
    )

    st.dataframe(
        filtered_df,
        use_container_width=True,
        hide_index=True,
        height=550
    )

    # --------------------------------------------------------
    # EXCEL EXPORT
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
        "📥 Download Filtered Data",
        data=output.getvalue(),
        file_name="material_stock_export.xlsx",
        mime=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
        use_container_width=True
    )

    if st.session_state.last_update:

        st.caption(
            "Last successful refresh: "
            f"{st.session_state.last_update}"
        )

else:

    st.info(
        "No material stock data available. "
        "Configure the API endpoint and click "
        "'Import / Refresh API Data'."
    )
