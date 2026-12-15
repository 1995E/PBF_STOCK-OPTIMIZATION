import os
import re
import time
import requests
import pandas as pd
import streamlit as st

from requests.exceptions import (
    HTTPError,
    ConnectionError,
    Timeout,
    RequestException,
)

# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="PBF Stock Optimization",
    page_icon="📦",
    layout="wide",
)

st.title("📦 PBF Stock Optimization")
st.caption("MRP Material Price Integration | Angola")


# ============================================================
# API CONFIGURATION
# ============================================================

API_URL = (
    "https://azrpscefappgwweb.scef.iasp.tgscloud.net"
    "/api/v1/mrp/list"
)

COUNTRY = "Angola"

DEFAULT_PAGE_SIZE = 100

MAX_PAGES = 500

REQUEST_TIMEOUT = 60


# ============================================================
# SECURE TOKEN MANAGEMENT
# ============================================================

def get_secret(name, default=None):
    """
    Retrieve configuration from Streamlit Secrets
    or environment variables.
    """

    try:
        value = st.secrets.get(name, default)
    except Exception:
        value = os.getenv(name, default)

    return value


def get_access_token():

    token = get_secret("API_BEARER_TOKEN", "")

    if token:
        return str(token).replace("Bearer ", "").strip()

    return ""


# ============================================================
# API HEADERS
# ============================================================

def build_headers(token):

    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


# ============================================================
# API REQUEST PAYLOAD
# ============================================================

def build_payload(offset=0, count=100):

    return {
        "country": COUNTRY,
        "currentFilters": [],
        "apiName": None,
        "viewName": None,
        "offset": offset,
        "count": count,
        "sortColumn": None,
        "sortDirection": None,
    }


# ============================================================
# SAFE API REQUEST
# ============================================================

def request_api(session, token, offset, count):

    payload = build_payload(
        offset=offset,
        count=count,
    )

    try:

        response = session.post(
            API_URL,
            json=payload,
            headers=build_headers(token),
            timeout=REQUEST_TIMEOUT,
        )

        # ----------------------------------------------------
        # AUTHENTICATION ERRORS
        # ----------------------------------------------------

        if response.status_code == 401:

            return None, (
                "HTTP 401: Authentication failed. "
                "The Bearer Token may be expired or invalid."
            )

        if response.status_code == 403:

            return None, (
                "HTTP 403: Access forbidden. "
                "Check API permissions, VPN, or corporate "
                "network restrictions."
            )

        if response.status_code == 404:

            return None, (
                "HTTP 404: API endpoint not found. "
                "Verify the endpoint URL."
            )

        if response.status_code == 429:

            return None, (
                "HTTP 429: Too many requests. "
                "The API rate limit has been reached."
            )

        if response.status_code >= 500:

            return None, (
                f"HTTP {response.status_code}: "
                "The API server returned an internal error."
            )

        # ----------------------------------------------------
        # OTHER HTTP ERRORS
        # ----------------------------------------------------

        response.raise_for_status()

        # ----------------------------------------------------
        # JSON RESPONSE
        # ----------------------------------------------------

        try:

            data = response.json()

        except ValueError:

            return None, (
                "The API returned a response that "
                "is not valid JSON."
            )

        return data, None

    except Timeout:

        return None, (
            "Connection timeout. "
            "The API server did not respond within "
            f"{REQUEST_TIMEOUT} seconds."
        )

    except ConnectionError:

        return None, (
            "Connection failed. "
            "The API may only be accessible through "
            "the corporate network or VPN."
        )

    except HTTPError as error:

        status = (
            error.response.status_code
            if error.response is not None
            else "Unknown"
        )

        return None, (
            f"HTTP {status}: The API rejected the request."
        )

    except RequestException as error:

        return None, (
            f"API request failed: {type(error).__name__}"
        )


# ============================================================
# EXTRACT RECORDS FROM JSON
# ============================================================

def extract_records(data):

    if isinstance(data, list):

        return data

    if isinstance(data, dict):

        possible_keys = [
            "data",
            "items",
            "results",
            "records",
            "content",
            "rows",
            "list",
        ]

        for key in possible_keys:

            value = data.get(key)

            if isinstance(value, list):
                return value

            if isinstance(value, dict):

                nested = extract_records(value)

                if nested:
                    return nested

        # Single material record
        if "materialNumber" in data:
            return [data]

    return []


# ============================================================
# RETRIEVE ALL MRP RECORDS
# ============================================================

def fetch_all_mrp_data(
    token,
    page_size=100,
    max_pages=500,
):

    all_records = []

    offset = 0

    pages_loaded = 0

    progress = st.progress(0)

    status = st.empty()

    with requests.Session() as session:

        for page in range(max_pages):

            status.info(
                f"Loading MRP records... "
                f"Page {page + 1}"
            )

            data, error = request_api(
                session=session,
                token=token,
                offset=offset,
                count=page_size,
            )

            if error:

                progress.empty()
                status.empty()

                return all_records, error, False

            records = extract_records(data)

            if not records:
                break

            all_records.extend(records)

            pages_loaded += 1

            progress.progress(
                min(
                    (page + 1) / max_pages,
                    1.0,
                )
            )

            if len(records) < page_size:
                break

            offset += page_size

            time.sleep(0.05)

    progress.empty()
    status.empty()

    complete = (
        pages_loaded < max_pages
        or (
            pages_loaded > 0
            and len(records) < page_size
        )
    )

    return all_records, None, complete


# ============================================================
# CONVERT EUROPEAN NUMBER FORMAT
# ============================================================

def convert_price(value):

    if pd.isna(value):
        return None

    if isinstance(value, (int, float)):
        return float(value)

    text = str(value).strip()

    if not text:
        return None

    text = text.replace("\u00a0", "")
    text = text.replace("\u202f", "")
    text = text.replace(" ", "")

    # European format: 2.625,00
    if "," in text and "." in text:

        if text.rfind(",") > text.rfind("."):

            text = text.replace(".", "")
            text = text.replace(",", ".")

        else:

            text = text.replace(",", "")

    elif "," in text:

        text = text.replace(",", ".")

    try:

        return float(text)

    except ValueError:

        return None


# ============================================================
# PREPARE MRP DATAFRAME
# ============================================================

def prepare_dataframe(records):

    df = pd.DataFrame(records)

    if df.empty:
        return df

    # --------------------------------------------------------
    # NUMERIC CONVERSION
    # --------------------------------------------------------

    numeric_columns = [
        "materialPrice",
        "plannedOrderCost",
        "qty",
        "historicConsumptionY0",
        "historicConsumptionY1",
        "historicConsumptionY2",
        "historicConsumptionY3",
    ]

    for column in numeric_columns:

        if column in df.columns:

            df[column] = df[column].apply(
                convert_price
            )

    # --------------------------------------------------------
    # CALCULATED VALUE
    # --------------------------------------------------------

    if (
        "qty" in df.columns
        and "materialPrice" in df.columns
    ):

        df["Calculated Order Value"] = (
            df["qty"] * df["materialPrice"]
        )

    # --------------------------------------------------------
    # RENAME COLUMNS
    # --------------------------------------------------------

    rename_columns = {
        "poNumber": "Planned Order N°",
        "openingDate": "Opening Date",
        "plant": "Plant",
        "materialNumber": "Material N°",
        "materialGroup": "Material Group",
        "qty": "Qty",
        "plannedOrderCost": "Planned Order Price",
        "discipline": "Discipline",
        "gest": "Gest.",
        "manufacturerName": "Manufacturer",
        "recommendation": "Recommendation",
        "qtyBlockedForLitigations": "Blocked Qty",
        "validation": "Next Validation",
        "plannedOrderStatus": "Planned Order Status",
        "closedDate": "Closed Date",
        "materialDescription": "Material Description",
        "materialPrice": "Material Price",
        "fasdOther": "FASD",
        "historicConsumptionY0": "Historic Consumption Y0",
        "historicConsumptionY1": "Historic Consumption Y1",
        "historicConsumptionY2": "Historic Consumption Y2",
        "historicConsumptionY3": "Historic Consumption Y3",
        "validationStatus": "Validation Status",
        "validatedBy": "Validated By",
    }

    df.rename(
        columns=rename_columns,
        inplace=True,
    )

    return df


# ============================================================
# SIDEBAR
# ============================================================

with st.sidebar:

    st.header("⚙️ API Configuration")

    st.write("Endpoint")

    st.code(
        "/api/v1/mrp/list",
        language=None,
    )

    token_from_secrets = get_access_token()

    if token_from_secrets:

        st.success(
            "Bearer Token loaded from Streamlit Secrets."
        )

        token = token_from_secrets

    else:

        token = st.text_input(
            "Bearer Token",
            type="password",
            help=(
                "Enter your API Bearer Token. "
                "For production, configure "
                "API_BEARER_TOKEN in Streamlit Secrets."
            ),
        )

    st.divider()

    page_size = st.selectbox(
        "Records per API request",
        options=[25, 50, 100, 200, 500],
        index=2,
    )

    max_pages = st.number_input(
        "Maximum API pages",
        min_value=1,
        max_value=1000,
        value=100,
        step=10,
    )

    load_button = st.button(
        "🔄 Import MRP Data",
        type="primary",
        use_container_width=True,
    )

    if st.button(
        "🗑️ Clear Imported Data",
        use_container_width=True,
    ):

        st.session_state.pop(
            "mrp_dataframe",
            None,
        )

        st.rerun()


# ============================================================
# INITIALIZE SESSION STATE
# ============================================================

if "mrp_dataframe" not in st.session_state:

    st.session_state.mrp_dataframe = pd.DataFrame()


# ============================================================
# IMPORT DATA
# ============================================================

if load_button:

    if not token:

        st.error(
            "Bearer Token is missing. "
            "Configure API_BEARER_TOKEN in "
            "Streamlit Secrets or enter it "
            "in the sidebar."
        )

    else:

        with st.spinner(
            "Connecting to the MRP API..."
        ):

            records, error, complete = fetch_all_mrp_data(
                token=token,
                page_size=page_size,
                max_pages=int(max_pages),
            )

        if error:

            st.error(error)

            if records:

                st.warning(
                    f"{len(records):,} records were retrieved "
                    "before the request failed. "
                    "These partial records have not replaced "
                    "the previous dataset."
                )

        elif records:

            df = prepare_dataframe(records)

            st.session_state.mrp_dataframe = df

            st.success(
                f"{len(df):,} MRP records imported successfully."
            )

            if not complete:

                st.warning(
                    "The maximum page limit was reached. "
                    "The imported dataset may be incomplete."
                )

        else:

            st.warning(
                "The API returned no MRP records."
            )


# ============================================================
# MAIN DASHBOARD
# ============================================================

df = st.session_state.mrp_dataframe

if df.empty:

    st.info(
        "No MRP data loaded. "
        "Configure your API authentication "
        "and click 'Import MRP Data'."
    )

    st.stop()


# ============================================================
# FILTERS
# ============================================================

st.subheader("🔎 Material Filters")

filtered_df = df.copy()

col1, col2, col3 = st.columns(3)

with col1:

    if "Plant" in filtered_df.columns:

        plants = sorted(
            filtered_df["Plant"]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        )

        selected_plants = st.multiselect(
            "Plant",
            options=plants,
        )

        if selected_plants:

            filtered_df = filtered_df[
                filtered_df["Plant"]
                .astype(str)
                .isin(selected_plants)
            ]


with col2:

    if "Material N°" in filtered_df.columns:

        material_search = st.text_input(
            "Material Number",
            placeholder="Search material...",
        )

        if material_search:

            filtered_df = filtered_df[
                filtered_df["Material N°"]
                .astype(str)
                .str.contains(
                    material_search,
                    case=False,
                    regex=False,
                    na=False,
                )
            ]


with col3:

    if "Material Description" in filtered_df.columns:

        description_search = st.text_input(
            "Material Description",
            placeholder="Search description...",
        )

        if description_search:

            filtered_df = filtered_df[
                filtered_df["Material Description"]
                .astype(str)
                .str.contains(
                    description_search,
                    case=False,
                    regex=False,
                    na=False,
                )
            ]


# ============================================================
# KPI CALCULATIONS
# ============================================================

st.divider()

total_records = len(filtered_df)

total_materials = (
    filtered_df["Material N°"].nunique()
    if "Material N°" in filtered_df.columns
    else 0
)

total_order_value = (
    filtered_df["Planned Order Price"].sum()
    if "Planned Order Price" in filtered_df.columns
    else 0
)

average_material_price = (
    filtered_df["Material Price"].mean()
    if "Material Price" in filtered_df.columns
    else 0
)

kpi1, kpi2, kpi3, kpi4 = st.columns(4)

with kpi1:

    st.metric(
        "MRP Records",
        f"{total_records:,}",
    )

with kpi2:

    st.metric(
        "Unique Materials",
        f"{total_materials:,}",
    )

with kpi3:

    st.metric(
        "Total Planned Order Value",
        f"{total_order_value:,.2f}",
    )

with kpi4:

    st.metric(
        "Average Material Price",
        f"{average_material_price:,.2f}",
    )


# ============================================================
# MATERIAL PRICE TABLE
# ============================================================

st.divider()

st.subheader("💰 Material Price Information")

preferred_columns = [
    "Planned Order N°",
    "Plant",
    "Material N°",
    "Material Description",
    "Qty",
    "Material Price",
    "Planned Order Price",
    "Calculated Order Value",
    "Discipline",
    "Gest.",
    "Recommendation",
    "Planned Order Status",
    "FASD",
]

available_columns = [
    column
    for column in preferred_columns
    if column in filtered_df.columns
]

display_df = filtered_df[
    available_columns
].copy()

column_config = {}

for column in [
    "Material Price",
    "Planned Order Price",
    "Calculated Order Value",
]:

    if column in display_df.columns:

        column_config[column] = (
            st.column_config.NumberColumn(
                column,
                format="%.2f",
            )
        )

st.dataframe(
    display_df,
    use_container_width=True,
    hide_index=True,
    column_config=column_config,
)


# ============================================================
# MATERIAL PRICE ANALYSIS
# ============================================================

st.divider()

st.subheader("📊 Material Price Analysis")

if (
    "Material N°" in filtered_df.columns
    and "Material Price" in filtered_df.columns
):

    price_analysis = (
        filtered_df
        .groupby(
            "Material N°",
            dropna=False,
        )
        .agg(
            Minimum_Price=(
                "Material Price",
                "min",
            ),
            Maximum_Price=(
                "Material Price",
                "max",
            ),
            Average_Price=(
                "Material Price",
                "mean",
            ),
            Price_Records=(
                "Material Price",
                "count",
            ),
        )
        .reset_index()
    )

    price_analysis["Price Difference"] = (
        price_analysis["Maximum_Price"]
        - price_analysis["Minimum_Price"]
    )

    st.dataframe(
        price_analysis,
        use_container_width=True,
        hide_index=True,
    )

    inconsistent_prices = price_analysis[
        price_analysis["Price Difference"] > 0.01
    ]

    if not inconsistent_prices.empty:

        st.warning(
            f"{len(inconsistent_prices)} materials "
            "have different prices across MRP records."
        )

    else:

        st.success(
            "No material price differences detected "
            "in the imported records."
        )


# ============================================================
# EXPORT DATA
# ============================================================

st.divider()

st.subheader("📥 Export Data")

csv_data = filtered_df.to_csv(
    index=False,
    sep=";",
    decimal=",",
).encode("utf-8-sig")

st.download_button(
    label="Download MRP Data (CSV)",
    data=csv_data,
    file_name="MRP_Material_Prices_Angola.csv",
    mime="text/csv",
    use_container_width=True,
)


# ============================================================
# API INFORMATION
# ============================================================

with st.expander("🔧 API Technical Information"):

    st.write("**API Endpoint:**")

    st.code(
        API_URL,
        language=None,
    )

    st.write("**HTTP Method:** POST")

    st.write("**Country:** Angola")

    st.write("**Material Price JSON Field:**")

    st.code(
        "materialPrice",
        language=None,
    )

    st.write("**Pagination:** offset / count")

    st.write(
        "**Authentication:** Bearer Token"
    )

    st.info(
        "Streamlit Session State retains imported data "
        "during the current session. "
        "It is not permanent database storage."
    )
