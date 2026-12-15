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
# 1. STREAMLIT CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Material Stock Dashboard",
    page_icon="📦",
    layout="wide"
)

st.title("📦 Material Stock Dashboard")
st.caption("Material Availability on Stock - Angola")

# ============================================================
# 2. API CONFIGURATION
# ============================================================

DEFAULT_API_URL = (
    "https://azrpscefappgwweb.scef.iasp.tgscloud.net/"
    "api/v1/material/availability-on-stock/export?country=Angola"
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

if "diagnostics" not in st.session_state:
    st.session_state.diagnostics = None

# ============================================================
# 5. RESPONSE PARSER
# ============================================================

def parse_response(response):

    content = response.content
    content_type = response.headers.get(
        "Content-Type", ""
    ).lower()

    # Excel XLSX
    if zipfile.is_zipfile(io.BytesIO(content)):
        return pd.read_excel(
            io.BytesIO(content),
            engine="openpyxl"
        )

    # Excel XLS
    if content.startswith(b"\xd0\xcf\x11\xe0"):
        return pd.read_excel(
            io.BytesIO(content),
            engine="xlrd"
        )

    # CSV
    if "csv" in content_type:
        return pd.read_csv(io.BytesIO(content))

    # JSON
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
                "records",
                "content"
            ]:
                if isinstance(data.get(key), list):
                    return pd.json_normalize(data[key])

            return pd.json_normalize(data)

    raise ValueError(
        f"Unsupported response format: {content_type}"
    )


# ============================================================
# 6. SAFE ERROR RESPONSE INSPECTION
# ============================================================

def inspect_error_response(response):

    content_type = response.headers.get(
        "Content-Type", ""
    ).lower()

    content = response.content[:5000]

    # Avoid displaying arbitrary server responses because
    # they may contain sensitive internal information.

    if (
        "json" in content_type
        or content.lstrip().startswith((b"{", b"["))
    ):
        try:
            data = response.json()

            if isinstance(data, dict):
                safe_fields = {}

                for key in [
                    "status",
                    "statusCode",
                    "error",
                    "code",
                    "message",
                    "title"
                ]:
                    if key in data:
                        safe_fields[key] = str(data[key])[:300]

                return safe_fields or {
                    "info": "JSON error response received."
                }

        except Exception:
            pass

    if not content:
        return {"info": "Server returned an empty response."}

    return {
        "info": (
            "The server returned an error response. "
            "Review the API server logs for full details."
        )
    }


# ============================================================
# 7. API REQUEST FUNCTION
# ============================================================

def fetch_material_data(
    api_url,
    token,
    cookie,
    payload,
    request_mode,
    extra_headers,
    timeout
):

    diagnostics = {
        "status": None,
        "content_type": None,
        "response_size": None,
        "error": None,
        "server_details": None
    }

    try:

        parsed = urlparse(api_url)

        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError(
                "Enter a valid HTTPS API endpoint."
            )

        headers = {
            "Accept": (
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet, application/vnd.ms-excel, "
                "application/json, */*"
            )
        }

        # Bearer token
        if token.strip():

            clean_token = token.strip()

            if clean_token.lower().startswith("bearer "):
                clean_token = clean_token[7:].strip()

            headers["Authorization"] = (
                f"Bearer {clean_token}"
            )

        # Session cookie
        if cookie.strip():
            headers["Cookie"] = cookie.strip()

        # Additional headers
        if extra_headers:
            headers.update(extra_headers)

        request_args = {
            "url": api_url,
            "headers": headers,
            "timeout": timeout,
            "allow_redirects": False
        }

        # ----------------------------------------------------
        # REQUEST BODY
        # ----------------------------------------------------

        if request_mode == "JSON":

            request_args["json"] = (
                payload if payload is not None else {}
            )

            headers["Content-Type"] = "application/json"

        elif request_mode == "Form data":

            request_args["data"] = (
                payload if payload is not None else {}
            )

            headers["Content-Type"] = (
                "application/x-www-form-urlencoded"
            )

        elif request_mode == "Raw JSON":

            request_args["data"] = (
                json.dumps(payload)
                if payload is not None else ""
            )

            headers["Content-Type"] = "application/json"

        # ----------------------------------------------------
        # EXECUTE POST
        # ----------------------------------------------------

        response = requests.post(**request_args)

        diagnostics["status"] = response.status_code

        diagnostics["content_type"] = (
            response.headers.get("Content-Type", "")
        )

        diagnostics["response_size"] = len(response.content)

        # ----------------------------------------------------
        # HTTP ERROR HANDLING
        # ----------------------------------------------------

        if response.status_code >= 400:

            diagnostics["server_details"] = (
                inspect_error_response(response)
            )

            error_messages = {
                400: "Bad Request: Check the JSON payload.",
                401: "Unauthorized: Check your Bearer token.",
                403: "Forbidden: Check access permissions.",
                404: "Endpoint not found.",
                405: "POST method not allowed.",
                413: "Request payload is too large.",
                415: "Unsupported Content-Type.",
                429: "API rate limit exceeded.",
                500: (
                    "Internal Server Error. The server failed "
                    "while processing the request."
                ),
                502: "Bad Gateway.",
                503: "Service Unavailable.",
                504: "Gateway Timeout."
            }

            diagnostics["error"] = error_messages.get(
                response.status_code,
                f"HTTP error {response.status_code}"
            )

            return None, diagnostics

        if 300 <= response.status_code < 400:
            diagnostics["error"] = (
                "The API returned a redirect. "
                "Authentication or the endpoint may be incorrect."
            )
            return None, diagnostics

        response.raise_for_status()

        # ----------------------------------------------------
        # CONVERT RESPONSE TO DATAFRAME
        # ----------------------------------------------------

        df = parse_response(response)

        if df.empty:
            diagnostics["error"] = (
                "The API returned an empty dataset."
            )
            return None, diagnostics

        df.columns = df.columns.astype(str).str.strip()

        df = df.dropna(how="all")

        return df, diagnostics

    except requests.exceptions.Timeout:
        diagnostics["error"] = "API request timed out."

    except requests.exceptions.ConnectionError:
        diagnostics["error"] = (
            "Connection failed. Check network access, "
            "VPN, DNS, and firewall configuration."
        )

    except requests.exceptions.RequestException as e:
        diagnostics["error"] = (
            f"HTTP request failed: {type(e).__name__}"
        )

    except Exception as e:
        diagnostics["error"] = (
            f"Request processing failed: {str(e)}"
        )

    return None, diagnostics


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

    st.subheader("Request Configuration")

    request_mode = st.selectbox(
        "POST Request Body",
        [
            "No body",
            "JSON",
            "Raw JSON",
            "Form data"
        ],
        index=1
    )

    payload_text = st.text_area(
        "Request Payload",
        value="",
        height=180,
        help=(
            "Paste the complete JSON payload from "
            "Chrome DevTools > Network > Payload."
        )
    )

    st.caption(
        "The exact payload must match the successful "
        "browser request."
    )

    st.divider()

    st.subheader("Additional Headers")

    extra_headers_text = st.text_area(
        "Custom Headers (JSON)",
        value="",
        height=100,
        help=(
            'Example: {"X-CSRF-Token": "token-value"}. '
            "Use only headers required by the API."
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
# 9. IMPORT MATERIAL DATA
# ============================================================

if import_button:

    valid_request = True
    payload = None
    extra_headers = {}

    # Parse JSON payload
    if request_mode != "No body":

        if payload_text.strip():

            try:
                payload = json.loads(payload_text)

            except json.JSONDecodeError as e:
                st.error(f"Invalid JSON payload: {e}")
                valid_request = False

        else:
            st.warning(
                "No payload was entered. The request will "
                "use an empty JSON object or form body."
            )
            payload = {}

    # Parse custom headers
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
                str(k): str(v)
                for k, v in extra_headers.items()
            }

        except Exception as e:

            st.error(f"Invalid headers: {e}")
            valid_request = False

    if valid_request:

        with st.spinner(
            "Connecting to API and importing material data..."
        ):

            df, diagnostics = fetch_material_data(
                api_url=api_url,
                token=token,
                cookie=cookie,
                payload=payload,
                request_mode=request_mode,
                extra_headers=extra_headers,
                timeout=timeout
            )

        st.session_state.diagnostics = diagnostics

        if df is not None and not df.empty:

            st.session_state.material_df = df

            st.session_state.last_update = (
                datetime.now().strftime(
                    "%Y-%m-%d %H:%M:%S"
                )
            )

            try:

                save_to_database(df)

                st.success(
                    f"Successfully imported {len(df):,} records."
                )

            except Exception as e:

                st.warning(
                    "Data imported successfully, but local "
                    f"database storage failed: {e}"
                )

        else:

            st.error(
                diagnostics.get(
                    "error",
                    "Unable to import material data."
                )
            )


# ============================================================
# 10. API DIAGNOSTICS
# ============================================================

diagnostics = st.session_state.diagnostics

if diagnostics:

    with st.expander(
        "🔍 API Diagnostics",
        expanded=bool(diagnostics.get("error"))
    ):

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric(
                "HTTP Status",
                diagnostics.get("status") or "N/A"
            )

        with col2:
            st.write("Content-Type")
            st.code(
                diagnostics.get("content_type") or "Not provided"
            )

        with col3:
            st.metric(
                "Response Size (bytes)",
                diagnostics.get("response_size") or 0
            )

        if diagnostics.get("error"):
            st.error(diagnostics["error"])

        if diagnostics.get("server_details"):

            st.subheader("Server Error Details")

            st.json(diagnostics["server_details"])

        if diagnostics.get("status") == 500:

            st.warning(
                "HTTP 500 does not identify the root cause. "
                "Compare the exact POST body, headers, "
                "authentication and cookies with the "
                "successful request in Chrome DevTools. "
                "If they match, contact the API administrator "
                "to investigate the server logs."
            )


# ============================================================
# 11. MATERIAL STOCK DASHBOARD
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

        total_materials = (
            df[material_col].nunique()
            if material_col else 0
        )

        st.metric(
            "Unique Materials",
            f"{total_materials:,}"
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
            "Search by material number, description "
            "or manufacturer"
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
        "Configure the API endpoint, enter the correct "
        "request payload, and click Import / Refresh API Data."
    )
