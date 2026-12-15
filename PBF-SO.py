import streamlit as st
import pandas as pd
import requests
import sqlite3
import json
import io
import re

from datetime import datetime
from urllib.parse import urlparse

# ============================================================
# 1. STREAMLIT PAGE CONFIGURATION 
# ============================================================

st.set_page_config(
    page_title="Material Price Dashboard",
    page_icon="📦",
    layout="wide"
)

st.title("📦 Material Price Dashboard")

st.caption(
    "Material Price, Stock Quantity and Inventory Valuation"
)

# ============================================================
# 2. API CONFIGURATION
# ============================================================

API_ENDPOINT = (
    "https://azrpscefappgwweb.scef.iasp.tgscloud.net"
    "/api/v1/material/material-price"
)

DATABASE = "material_price.db"
TABLE_NAME = "material_price"

DISPLAY_COLUMNS = {
    "materialNumber": "Material Number",
    "plantId": "Plant",
    "valueArea": "Company Code",
    "valuationType": "Valuation Type",
    "articleCost": "Price (USD)",
    "totalValue": "Stock Value (USD)",
    "totalStockQty": "Stock Quantity",
    "priceController": "Price Controller"
}


def get_secret(name, default=""):
    try:
        return st.secrets.get(name, default)
    except Exception:
        return default


DEFAULT_TOKEN = get_secret("API_TOKEN", "")
DEFAULT_COOKIE = get_secret("API_COOKIE", "")


# ============================================================
# 3. DATABASE FUNCTIONS
# ============================================================

def get_connection():
    return sqlite3.connect(
        DATABASE,
        timeout=30
    )


def save_data(df):
    """
    Save the complete material-price dataset.

    Existing records are replaced with the updated dataset,
    not just the latest API response.
    """

    with get_connection() as conn:

        df.to_sql(
            TABLE_NAME,
            conn,
            if_exists="replace",
            index=False
        )


def load_data():

    try:

        with get_connection() as conn:

            return pd.read_sql_query(
                f'SELECT * FROM "{TABLE_NAME}"',
                conn
            )

    except sqlite3.OperationalError:
        return pd.DataFrame()


# ============================================================
# 4. SESSION STATE
# ============================================================

if "material_price_df" not in st.session_state:
    st.session_state.material_price_df = load_data()

if "last_update" not in st.session_state:
    st.session_state.last_update = None

if "api_diagnostics" not in st.session_state:
    st.session_state.api_diagnostics = None


# ============================================================
# 5. EUROPEAN NUMBER CONVERSION
# ============================================================

def convert_european_number(value):
    """
    Convert API financial values into numeric values.

    Examples:
        864,17       -> 864.17
        1 728,33     -> 1728.33
        1.728,33     -> 1728.33
        2.0          -> 2.0
    """

    if pd.isna(value):
        return None

    if isinstance(value, (int, float)):
        return float(value)

    text = str(value).strip()

    if not text:
        return None

    text = (
        text.replace("\u00a0", "")
        .replace("\u202f", "")
        .replace(" ", "")
    )

    if "," in text and "." in text:

        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")

    elif "," in text:
        text = text.replace(",", ".")

    return pd.to_numeric(text, errors="coerce")


# ============================================================
# 6. NORMALIZE API RESPONSE
# ============================================================

def normalize_material_data(data, material_number, plant):

    if isinstance(data, list):

        df = pd.json_normalize(data)

    elif isinstance(data, dict):

        records = None

        for key in [
            "data",
            "items",
            "results",
            "content",
            "materialPrices",
            "prices"
        ]:

            if isinstance(data.get(key), list):
                records = data[key]
                break

        if records is not None:
            df = pd.json_normalize(records)
        else:
            df = pd.json_normalize(data)

    else:
        raise ValueError(
            "Unsupported API response structure."
        )

    if df.empty:
        return df

    df.columns = df.columns.astype(str).str.strip()

    # Add identifiers if missing.
    if "materialNumber" not in df.columns:
        df["materialNumber"] = material_number

    if "plantId" not in df.columns:
        df["plantId"] = plant

    # Convert numeric fields.
    numeric_columns = [
        "articleCost",
        "totalValue",
        "totalStockQty"
    ]

    for column in numeric_columns:

        if column in df.columns:

            df[column] = df[column].apply(
                convert_european_number
            )

    # Rename API fields.
    df = df.rename(columns=DISPLAY_COLUMNS)

    # Add retrieval timestamp.
    df["Retrieved At"] = datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    # Organize columns.
    preferred_columns = list(DISPLAY_COLUMNS.values())

    existing_columns = [
        col for col in preferred_columns
        if col in df.columns
    ]

    remaining_columns = [
        col for col in df.columns
        if col not in existing_columns
    ]

    df = df[existing_columns + remaining_columns]

    return df


# ============================================================
# 7. API REQUEST FUNCTION
# ============================================================

def get_material_price(
    material_number,
    country,
    plant,
    token,
    cookie="",
    custom_headers=None,
    timeout=120
):

    diagnostics = {
        "status": None,
        "content_type": None,
        "response_size": None,
        "error": None,
        "request_url": API_ENDPOINT
    }

    params = {
        "materialNumber": str(material_number).strip(),
        "country": str(country).strip(),
        "plantId": str(plant).strip()
    }

    headers = {
        "Accept": "application/json, text/plain, */*"
    }

    # --------------------------------------------------------
    # BEARER AUTHENTICATION
    # --------------------------------------------------------

    if token.strip():

        clean_token = token.strip()

        if clean_token.lower().startswith("bearer "):
            clean_token = clean_token[7:].strip()

        headers["Authorization"] = (
            f"Bearer {clean_token}"
        )

    # --------------------------------------------------------
    # OPTIONAL COOKIE
    # --------------------------------------------------------

    if cookie.strip():
        headers["Cookie"] = cookie.strip()

    # --------------------------------------------------------
    # CUSTOM HEADERS
    # --------------------------------------------------------

    if custom_headers:
        headers.update(custom_headers)

    try:

        response = requests.get(
            API_ENDPOINT,
            params=params,
            headers=headers,
            timeout=timeout,
            allow_redirects=False
        )

        diagnostics["status"] = response.status_code

        diagnostics["content_type"] = (
            response.headers.get("Content-Type", "")
        )

        diagnostics["response_size"] = len(response.content)

        # Do not expose authentication information.
        diagnostics["request_url"] = (
            response.request.url
        )

        # ----------------------------------------------------
        # HTTP ERROR HANDLING
        # ----------------------------------------------------

        if response.status_code == 400:

            diagnostics["error"] = (
                "HTTP 400: Bad Request. "
                "Check material number, country and plant ID."
            )

            return None, diagnostics

        elif response.status_code == 401:

            diagnostics["error"] = (
                "HTTP 401: Unauthorized. "
                "The Bearer token may be invalid or expired."
            )

            return None, diagnostics

        elif response.status_code == 403:

            diagnostics["error"] = (
                "HTTP 403: Access Forbidden. "
                "The API rejected the request. "
                "Check token permissions, gateway authorization, "
                "network restrictions and required session headers."
            )

            return None, diagnostics

        elif response.status_code == 404:

            diagnostics["error"] = (
                "HTTP 404: API endpoint not found."
            )

            return None, diagnostics

        elif response.status_code == 429:

            diagnostics["error"] = (
                "HTTP 429: Too many requests."
            )

            return None, diagnostics

        elif response.status_code == 500:

            diagnostics["error"] = (
                "HTTP 500: Internal Server Error."
            )

            return None, diagnostics

        elif response.status_code >= 400:

            diagnostics["error"] = (
                f"HTTP {response.status_code}: "
                "API request failed."
            )

            return None, diagnostics

        elif 300 <= response.status_code < 400:

            diagnostics["error"] = (
                "The API returned a redirect. "
                "Check authentication and endpoint configuration."
            )

            return None, diagnostics

        response.raise_for_status()

        # ----------------------------------------------------
        # PARSE JSON
        # ----------------------------------------------------

        data = response.json()

        df = normalize_material_data(
            data,
            material_number,
            plant
        )

        if df.empty:

            diagnostics["error"] = (
                "The API returned an empty dataset."
            )

            return None, diagnostics

        return df, diagnostics

    except requests.exceptions.Timeout:

        diagnostics["error"] = (
            "API request timed out."
        )

    except requests.exceptions.ConnectionError:

        diagnostics["error"] = (
            "Connection failed. Check VPN, DNS, "
            "firewall and corporate network access."
        )

    except requests.exceptions.RequestException as e:

        diagnostics["error"] = (
            f"Request failed: {type(e).__name__}"
        )

    except ValueError as e:

        diagnostics["error"] = (
            f"Invalid API response: {e}"
        )

    return None, diagnostics


# ============================================================
# 8. MERGE NEW DATA WITH EXISTING DATA
# ============================================================

def merge_material_data(existing_df, new_df):

    if existing_df is None or existing_df.empty:
        return new_df.copy()

    combined = pd.concat(
        [existing_df, new_df],
        ignore_index=True
    )

    # Identify material-price records by material,
    # plant, company code and valuation type.

    key_columns = [
        "Material Number",
        "Plant",
        "Company Code",
        "Valuation Type"
    ]

    available_keys = [
        col for col in key_columns
        if col in combined.columns
    ]

    if available_keys:

        combined = combined.drop_duplicates(
            subset=available_keys,
            keep="last"
        )

    return combined.reset_index(drop=True)


# ============================================================
# 9. SIDEBAR
# ============================================================

with st.sidebar:

    st.header("⚙️ API Configuration")

    st.text_input(
        "API Endpoint",
        value=API_ENDPOINT,
        disabled=True
    )

    token = st.text_input(
        "Bearer Token",
        value=DEFAULT_TOKEN,
        type="password"
    )

    cookie = st.text_input(
        "Session Cookie (Optional)",
        value=DEFAULT_COOKIE,
        type="password"
    )

    st.divider()

    st.subheader("Material Selection")

    material_number = st.text_input(
        "Material Number",
        value="1300018"
    )

    country = st.text_input(
        "Country",
        value="Angola"
    )

    plant = st.text_input(
        "Plant Code",
        value="A080"
    )

    st.divider()

    st.subheader("Additional Headers")

    custom_headers_text = st.text_area(
        "Custom Headers (JSON)",
        value="",
        height=100,
        help=(
            "Enter only API-required headers. "
            "Do not paste authentication secrets here."
        )
    )

    st.divider()

    timeout = st.number_input(
        "Request Timeout (seconds)",
        min_value=30,
        max_value=600,
        value=120,
        step=30
    )

    import_button = st.button(
        "🔄 Import / Refresh Material Price",
        type="primary",
        use_container_width=True
    )

    clear_button = st.button(
        "🗑️ Clear Loaded Data",
        use_container_width=True
    )


# ============================================================
# 10. CLEAR DATA
# ============================================================

if clear_button:

    st.session_state.material_price_df = pd.DataFrame()

    st.session_state.last_update = None

    st.session_state.api_diagnostics = None

    try:

        with get_connection() as conn:
            conn.execute(
                f'DROP TABLE IF EXISTS "{TABLE_NAME}"'
            )

        st.success("Loaded material data cleared.")

    except Exception as e:

        st.warning(
            f"Unable to clear database: {e}"
        )


# ============================================================
# 11. IMPORT MATERIAL PRICE
# ============================================================

if import_button:

    valid_request = True
    custom_headers = {}

    # --------------------------------------------------------
    # VALIDATE INPUTS
    # --------------------------------------------------------

    if not material_number.strip():
        st.error("Material number is required.")
        valid_request = False

    if not country.strip():
        st.error("Country is required.")
        valid_request = False

    if not plant.strip():
        st.error("Plant code is required.")
        valid_request = False

    # --------------------------------------------------------
    # CUSTOM HEADERS
    # --------------------------------------------------------

    if custom_headers_text.strip():

        try:

            custom_headers = json.loads(
                custom_headers_text
            )

            if not isinstance(custom_headers, dict):
                raise ValueError(
                    "Headers must be a JSON object."
                )

            custom_headers = {
                str(k): str(v)
                for k, v in custom_headers.items()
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
            "Retrieving material price information..."
        ):

            new_df, diagnostics = get_material_price(
                material_number=material_number,
                country=country,
                plant=plant,
                token=token,
                cookie=cookie,
                custom_headers=custom_headers,
                timeout=timeout
            )

        st.session_state.api_diagnostics = diagnostics

        if new_df is not None and not new_df.empty:

            existing_df = (
                st.session_state.material_price_df
            )

            combined_df = merge_material_data(
                existing_df,
                new_df
            )

            st.session_state.material_price_df = (
                combined_df
            )

            st.session_state.last_update = (
                datetime.now().strftime(
                    "%Y-%m-%d %H:%M:%S"
                )
            )

            try:

                save_data(combined_df)

                st.success(
                    f"Successfully imported {len(new_df):,} "
                    f"records. Total stored records: "
                    f"{len(combined_df):,}."
                )

            except Exception as e:

                st.warning(
                    "API import succeeded, but database "
                    f"storage failed: {e}"
                )

        else:

            st.error(
                diagnostics.get(
                    "error",
                    "Unable to import material data."
                )
            )


# ============================================================
# 12. API DIAGNOSTICS
# ============================================================

diagnostics = st.session_state.api_diagnostics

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
                diagnostics.get("content_type")
                or "Not provided"
            )

        with col3:

            st.metric(
                "Response Size (bytes)",
                diagnostics.get("response_size") or 0
            )

        st.write("Request URL")

        st.code(
            diagnostics.get("request_url", API_ENDPOINT)
        )

        if diagnostics.get("error"):

            st.error(diagnostics["error"])

        if diagnostics.get("status") == 403:

            st.info(
                "The browser request returned HTTP 200, "
                "but Streamlit received HTTP 403. "
                "Verify the Bearer token's audience and "
                "permissions, approved network access, "
                "and any authentication requirements "
                "configured on the API gateway. "
                "Adding Origin or Referer headers alone "
                "does not grant authorization."
            )


# ============================================================
# 13. MATERIAL PRICE DASHBOARD
# ============================================================

df = st.session_state.material_price_df

if df is not None and not df.empty:

    # Work with a copy.
    df = df.copy()

    # --------------------------------------------------------
    # ENSURE NUMERIC COLUMNS
    # --------------------------------------------------------

    numeric_columns = [
        "Price (USD)",
        "Stock Value (USD)",
        "Stock Quantity"
    ]

    for column in numeric_columns:

        if column in df.columns:

            df[column] = df[column].apply(
                convert_european_number
            )

    st.divider()

    st.subheader("📊 Material Price Overview")

    # --------------------------------------------------------
    # KPI CALCULATIONS
    # --------------------------------------------------------

    total_records = len(df)

    total_materials = (
        df["Material Number"].nunique()
        if "Material Number" in df.columns
        else 0
    )

    total_stock_qty = (
        df["Stock Quantity"].sum()
        if "Stock Quantity" in df.columns
        else 0
    )

    total_stock_value = (
        df["Stock Value (USD)"].sum()
        if "Stock Value (USD)" in df.columns
        else 0
    )

    # --------------------------------------------------------
    # KPI CARDS
    # --------------------------------------------------------

    col1, col2, col3, col4 = st.columns(4)

    with col1:

        st.metric(
            "Total Records",
            f"{total_records:,}"
        )

    with col2:

        st.metric(
            "Unique Materials",
            f"{total_materials:,}"
        )

    with col3:

        st.metric(
            "Total Stock Quantity",
            f"{total_stock_qty:,.2f}"
        )

    with col4:

        st.metric(
            "Total Stock Value (USD)",
            f"${total_stock_value:,.2f}"
        )

    # ========================================================
    # 14. FILTERS
    # ========================================================

    st.divider()

    st.subheader("🔎 Material Price Filters")

    filtered_df = df.copy()

    filter_columns = [
        "Plant",
        "Company Code",
        "Valuation Type",
        "Price Controller"
    ]

    available_filters = [
        col for col in filter_columns
        if col in df.columns
    ]

    filter_grid = st.columns(4)

    for i, column in enumerate(available_filters):

        with filter_grid[i % 4]:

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
        "Search Material Number",
        placeholder="Enter material number"
    )

    if search_text.strip():

        if "Material Number" in filtered_df.columns:

            filtered_df = filtered_df[
                filtered_df["Material Number"]
                .astype(str)
                .str.contains(
                    search_text,
                    case=False,
                    regex=False,
                    na=False
                )
            ]

    # ========================================================
    # 15. FILTERED KPIs
    # ========================================================

    st.divider()

    st.subheader("Filtered Stock Valuation")

    filtered_qty = (
        filtered_df["Stock Quantity"].sum()
        if "Stock Quantity" in filtered_df.columns
        else 0
    )

    filtered_value = (
        filtered_df["Stock Value (USD)"].sum()
        if "Stock Value (USD)" in filtered_df.columns
        else 0
    )

    col1, col2, col3 = st.columns(3)

    with col1:

        st.metric(
            "Filtered Records",
            f"{len(filtered_df):,}"
        )

    with col2:

        st.metric(
            "Filtered Stock Quantity",
            f"{filtered_qty:,.2f}"
        )

    with col3:

        st.metric(
            "Filtered Stock Value",
            f"${filtered_value:,.2f}"
        )

    # ========================================================
    # 16. MATERIAL PRICE TABLE
    # ========================================================

    st.divider()

    st.subheader("📋 Material Price Details")

    st.dataframe(
        filtered_df,
        use_container_width=True,
        hide_index=True,
        height=500,
        column_config={
            "Price (USD)": st.column_config.NumberColumn(
                "Price (USD)",
                format="$%.2f"
            ),
            "Stock Value (USD)": st.column_config.NumberColumn(
                "Stock Value (USD)",
                format="$%.2f"
            ),
            "Stock Quantity": st.column_config.NumberColumn(
                "Stock Quantity",
                format="%.2f"
            )
        }
    )

    # ========================================================
    # 17. STOCK VALUE BY PLANT
    # ========================================================

    if (
        "Plant" in filtered_df.columns
        and "Stock Value (USD)" in filtered_df.columns
    ):

        st.divider()

        st.subheader("📊 Stock Value by Plant")

        plant_summary = (
            filtered_df
            .groupby("Plant", as_index=False)[
                "Stock Value (USD)"
            ]
            .sum()
        )

        st.bar_chart(
            plant_summary,
            x="Plant",
            y="Stock Value (USD)"
        )

    # ========================================================
    # 18. STOCK VALUE BY VALUATION TYPE
    # ========================================================

    if (
        "Valuation Type" in filtered_df.columns
        and "Stock Value (USD)" in filtered_df.columns
    ):

        st.divider()

        st.subheader(
            "📊 Stock Value by Valuation Type"
        )

        valuation_summary = (
            filtered_df
            .groupby(
                "Valuation Type",
                as_index=False
            )["Stock Value (USD)"]
            .sum()
        )

        st.bar_chart(
            valuation_summary,
            x="Valuation Type",
            y="Stock Value (USD)"
        )

    # ========================================================
    # 19. EXCEL EXPORT
    # ========================================================

    st.divider()

    output = io.BytesIO()

    with pd.ExcelWriter(
        output,
        engine="openpyxl"
    ) as writer:

        filtered_df.to_excel(
            writer,
            index=False,
            sheet_name="Material Price"
        )

    st.download_button(
        label="📥 Download Material Price Data",
        data=output.getvalue(),
        file_name="material_price_angola.xlsx",
        mime=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
        use_container_width=True
    )

    # ========================================================
    # 20. LAST UPDATE
    # ========================================================

    if st.session_state.last_update:

        st.caption(
            "Last successful API refresh: "
            f"{st.session_state.last_update}"
        )

else:

    st.info(
        "No material price data available. "
        "Enter a material number and plant code, "
        "then click 'Import / Refresh Material Price'."
    )
