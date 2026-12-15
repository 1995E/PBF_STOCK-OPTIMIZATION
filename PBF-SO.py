import streamlit as st
import pandas as pd
import requests
import sqlite3
import json
import io

from datetime import datetime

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
    "Material Price, Stock Quantity and Stock Valuation"
)

# ============================================================
# 2. API CONFIGURATION
# ============================================================

BASE_URL = (
    "https://azrpscefappgwweb.scef.iasp.tgscloud.net"
)

API_ENDPOINT = (
    f"{BASE_URL}/api/v1/material/material-price"
)

DATABASE = "material_price.db"

TABLE_NAME = "material_price"


def get_secret(name, default=""):
    try:
        return st.secrets.get(name, default)
    except Exception:
        return default


DEFAULT_TOKEN = get_secret("API_TOKEN", "")

DEFAULT_COOKIE = get_secret("API_COOKIE", "")

# ============================================================
# 3. DATABASE CONNECTION
# ============================================================

def get_connection():

    return sqlite3.connect(
        DATABASE,
        timeout=30
    )


# ============================================================
# 4. SAVE DATA
# ============================================================

def save_data(df):

    with get_connection() as conn:

        df.to_sql(
            TABLE_NAME,
            conn,
            if_exists="replace",
            index=False
        )


# ============================================================
# 5. LOAD DATA
# ============================================================

def load_data():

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
# 6. SESSION STATE
# ============================================================

if "material_price_df" not in st.session_state:

    st.session_state.material_price_df = load_data()

if "last_update" not in st.session_state:

    st.session_state.last_update = None

if "api_error" not in st.session_state:

    st.session_state.api_error = None


# ============================================================
# 7. API REQUEST FUNCTION
# ============================================================

def get_material_price(
    material_number,
    country,
    plant,
    token,
    cookie="",
    custom_headers=None
):

    params = {
        "materialNumber": material_number,
        "country": country,
        "plantId": plant
    }

    headers = {
        "Accept": "application/json"
    }

    # Bearer token authentication

    if token:

        clean_token = token.strip()

        if clean_token.lower().startswith("bearer "):

            clean_token = clean_token[7:].strip()

        headers["Authorization"] = (
            f"Bearer {clean_token}"
        )

    # Optional session cookie

    if cookie:

        headers["Cookie"] = cookie.strip()

    # Optional custom headers

    if custom_headers:

        headers.update(custom_headers)

    try:

        response = requests.get(
            API_ENDPOINT,
            params=params,
            headers=headers,
            timeout=120
        )

        # --------------------------------------------
        # HTTP STATUS CHECK
        # --------------------------------------------

        if response.status_code == 401:

            return None, (
                "HTTP 401: Unauthorized. "
                "Check your Bearer token."
            )

        if response.status_code == 403:

            return None, (
                "HTTP 403: Access denied. "
                "Check your API permissions."
            )

        if response.status_code == 404:

            return None, (
                "HTTP 404: Endpoint not found."
            )

        if response.status_code == 500:

            return None, (
                "HTTP 500: Internal Server Error. "
                "Verify material number, country, "
                "plant ID and authentication."
            )

        response.raise_for_status()

        # --------------------------------------------
        # CONVERT JSON RESPONSE
        # --------------------------------------------

        data = response.json()

        return data, None

    except requests.exceptions.Timeout:

        return None, "API request timed out."

    except requests.exceptions.ConnectionError:

        return None, (
            "Connection failed. Check network, "
            "VPN and API accessibility."
        )

    except requests.exceptions.RequestException as e:

        return None, str(e)

    except ValueError:

        return None, (
            "The API did not return valid JSON."
        )


# ============================================================
# 8. JSON TO DATAFRAME
# ============================================================

def convert_to_dataframe(data):

    if isinstance(data, list):

        df = pd.json_normalize(data)

    elif isinstance(data, dict):

        # Handle common API response structures

        possible_keys = [
            "data",
            "items",
            "results",
            "content",
            "materialPrices",
            "prices"
        ]

        records = None

        for key in possible_keys:

            if isinstance(data.get(key), list):

                records = data[key]

                break

        if records is not None:

            df = pd.json_normalize(records)

        else:

            df = pd.json_normalize(data)

    else:

        df = pd.DataFrame()

    if not df.empty:

        df.columns = (
            df.columns
            .astype(str)
            .str.strip()
        )

    return df


# ============================================================
# 9. SIDEBAR CONFIGURATION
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
        value="A070"
    )

    st.divider()

    st.subheader("Additional Headers")

    custom_headers_text = st.text_area(
        "Custom Headers (JSON)",
        value="",
        height=100
    )

    st.divider()

    import_button = st.button(
        "🔄 Import Material Price",
        type="primary",
        use_container_width=True
    )


# ============================================================
# 10. IMPORT DATA
# ============================================================

if import_button:

    custom_headers = {}

    valid_request = True

    if custom_headers_text.strip():

        try:

            custom_headers = json.loads(
                custom_headers_text
            )

            if not isinstance(custom_headers, dict):

                raise ValueError(
                    "Headers must be a JSON object."
                )

        except Exception as e:

            st.error(
                f"Invalid custom headers: {e}"
            )

            valid_request = False

    if not material_number.strip():

        st.error("Enter a material number.")

        valid_request = False

    if not plant.strip():

        st.error("Enter a plant code.")

        valid_request = False

    if valid_request:

        with st.spinner(
            "Retrieving material price information..."
        ):

            data, error = get_material_price(
                material_number=material_number,
                country=country,
                plant=plant,
                token=token,
                cookie=cookie,
                custom_headers=custom_headers
            )

        if error:

            st.session_state.api_error = error

            st.error(error)

        else:

            st.session_state.api_error = None

            df = convert_to_dataframe(data)

            if not df.empty:

                # Add query identifiers if not returned
                # by the API.

                if "Material Number" not in df.columns:

                    df["Material Number"] = material_number

                if "Country" not in df.columns:

                    df["Country"] = country

                if "Requested Plant" not in df.columns:

                    df["Requested Plant"] = plant

                # Store dataframe

                st.session_state.material_price_df = df

                st.session_state.last_update = (
                    datetime.now().strftime(
                        "%Y-%m-%d %H:%M:%S"
                    )
                )

                # Save database

                try:

                    save_data(df)

                    st.success(
                        f"Successfully imported "
                        f"{len(df):,} records."
                    )

                except Exception as e:

                    st.warning(
                        "Data imported successfully, "
                        f"but database storage failed: {e}"
                    )

            else:

                st.warning(
                    "The API returned an empty dataset."
                )


# ============================================================
# 11. MATERIAL PRICE DASHBOARD
# ============================================================

df = st.session_state.material_price_df

if df is not None and not df.empty:

    st.divider()

    st.subheader("📊 Material Price Overview")

    # ========================================================
    # 12. NORMALIZE NUMERIC COLUMNS
    # ========================================================

    numeric_keywords = [
        "price",
        "stock quantity",
        "stock value"
    ]

    for col in df.columns:

        if any(
            keyword in col.lower()
            for keyword in numeric_keywords
        ):

            # Only convert columns containing numeric
            # values or numeric strings.

            converted = pd.to_numeric(
                df[col],
                errors="coerce"
            )

            if converted.notna().any():

                df[col] = converted

    # ========================================================
    # 13. KPI CARDS
    # ========================================================

    col1, col2, col3, col4 = st.columns(4)

    with col1:

        st.metric(
            "Total Records",
            f"{len(df):,}"
        )

    # Stock Quantity

    stock_qty_col = next(
        (
            col for col in df.columns
            if "stock" in col.lower()
            and "quantity" in col.lower()
        ),
        None
    )

    with col2:

        if stock_qty_col:

            total_qty = pd.to_numeric(
                df[stock_qty_col],
                errors="coerce"
            ).sum()

        else:

            total_qty = 0

        st.metric(
            "Total Stock Quantity",
            f"{total_qty:,.2f}"
        )

    # Stock Value

    stock_value_col = next(
        (
            col for col in df.columns
            if "stock" in col.lower()
            and "value" in col.lower()
        ),
        None
    )

    with col3:

        if stock_value_col:

            total_value = pd.to_numeric(
                df[stock_value_col],
                errors="coerce"
            ).sum()

        else:

            total_value = 0

        st.metric(
            "Total Stock Value",
            f"${total_value:,.2f}"
        )

    # Valuation Type

    valuation_col = next(
        (
            col for col in df.columns
            if "valuation" in col.lower()
        ),
        None
    )

    with col4:

        if valuation_col:

            total_valuations = (
                df[valuation_col].nunique()
            )

        else:

            total_valuations = 0

        st.metric(
            "Valuation Types",
            total_valuations
        )

    # ========================================================
    # 14. FILTERS
    # ========================================================

    st.divider()

    st.subheader("🔎 Material Price Filters")

    filtered_df = df.copy()

    filter_columns = [
        col for col in df.columns
        if any(
            term in col.lower()
            for term in [
                "plant",
                "valuation",
                "company",
                "controller"
            ]
        )
    ]

    filter_grid = st.columns(3)

    for i, column in enumerate(filter_columns):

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

    # ========================================================
    # 15. DATA TABLE
    # ========================================================

    st.divider()

    st.subheader("📋 Material Price Details")

    st.caption(
        f"Showing {len(filtered_df):,} records"
    )

    st.dataframe(
        filtered_df,
        use_container_width=True,
        hide_index=True,
        height=500
    )

    # ========================================================
    # 16. DOWNLOAD EXCEL
    # ========================================================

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
        "📥 Download Material Price Data",
        data=output.getvalue(),
        file_name="material_price.xlsx",
        mime=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
        use_container_width=True
    )

    # ========================================================
    # 17. LAST UPDATE
    # ========================================================

    if st.session_state.last_update:

        st.caption(
            "Last API Refresh: "
            f"{st.session_state.last_update}"
        )

else:

    st.info(
        "Enter a material number and plant code, "
        "then click 'Import Material Price'."
    )
