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
        "🗑️ 
