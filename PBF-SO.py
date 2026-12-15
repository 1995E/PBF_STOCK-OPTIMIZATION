import os
import requests
import pandas as pd
import streamlit as st

# ============================================================
# STREAMLIT CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Material Price Import",
    page_icon="💰",
    layout="wide"
)

st.title("💰 Material Price Import")
st.caption("Import material prices from Angola MRP API")


# ============================================================
# API CONFIGURATION
# ============================================================

API_URL = (
    "https://azrpscefappgwweb.scef.iasp.tgscloud.net"
    "/api/v1/mrp/list"
)

COUNTRY = "Angola"
PAGE_SIZE = 100
MAX_PAGES = 500
TIMEOUT = 60


# ============================================================
# AUTHENTICATION
# ============================================================

def get_token():

    try:
        token = st.secrets.get("API_BEARER_TOKEN", "")
    except Exception:
        token = os.getenv("API_BEARER_TOKEN", "")

    return str(token).removeprefix("Bearer ").strip()


# ============================================================
# PRICE CONVERSION
# ============================================================

def convert_price(value):

    if value is None:
        return None

    if isinstance(value, (int, float)):
        return float(value)

    value = str(value).strip()

    if not value:
        return None

    value = value.replace(" ", "")
    value = value.replace("\u00a0", "")
    value = value.replace("\u202f", "")

    if "," in value and "." in value:

        if value.rfind(",") > value.rfind("."):
            value = value.replace(".", "")
            value = value.replace(",", ".")
        else:
            value = value.replace(",", "")

    elif "," in value:
        value = value.replace(",", ".")

    try:
        return float(value)
    except ValueError:
        return None


# ============================================================
# EXTRACT API RECORDS
# ============================================================

def extract_records(response_data):

    if isinstance(response_data, list):
        return response_data

    if isinstance(response_data, dict):

        for key in [
            "data",
            "items",
            "results",
            "records",
            "content",
            "rows"
        ]:

            value = response_data.get(key)

            if isinstance(value, list):
                return value

            if isinstance(value, dict):
                records = extract_records(value)

                if records:
                    return records

        if "materialNumber" in response_data:
            return [response_data]

    return []


# ============================================================
# IMPORT MATERIAL PRICES
# ============================================================

def import_material_prices(token):

    material_prices = []

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    progress = st.progress(0)
    status = st.empty()

    with requests.Session() as session:

        for page in range(MAX_PAGES):

            offset = page * PAGE_SIZE

            payload = {
                "country": COUNTRY,
                "currentFilters": [],
                "apiName": None,
                "viewName": None,
                "offset": offset,
                "count": PAGE_SIZE,
                "sortColumn": None,
                "sortDirection": None
            }

            status.info(
                f"Importing material prices: page {page + 1}"
            )

            try:

                response = session.post(
                    API_URL,
                    headers=headers,
                    json=payload,
                    timeout=TIMEOUT
                )

                if response.status_code == 401:
                    st.error(
                        "HTTP 401: Invalid or expired Bearer Token."
                    )
                    return None

                if response.status_code == 403:
                    st.error(
                        "HTTP 403: Access denied. "
                        "Check your API permissions or "
                        "corporate network access."
                    )
                    return None

                if not response.ok:
                    st.error(
                        f"API request failed: HTTP "
                        f"{response.status_code}"
                    )
                    return None

                data = response.json()

            except requests.exceptions.Timeout:

                st.error("API request timed out.")
                return None

            except requests.exceptions.ConnectionError:

                st.error(
                    "Unable to connect to the API. "
                    "Check network or VPN restrictions."
                )
                return None

            except requests.exceptions.RequestException as error:

                st.error(
                    f"API connection error: "
                    f"{type(error).__name__}"
                )
                return None

            except ValueError:

                st.error("Invalid JSON response from API.")
                return None

            records = extract_records(data)

            if not records:
                break

            # =================================================
            # EXTRACT ONLY MATERIAL NUMBER AND MATERIAL PRICE
            # =================================================

            for record in records:

                if not isinstance(record, dict):
                    continue

                material_number = record.get(
                    "materialNumber"
                )

                material_price = record.get(
                    "materialPrice"
                )

                if material_number is None:
                    continue

                material_prices.append({
                    "Material Number": str(material_number).strip(),
                    "Material Price": convert_price(material_price)
                })

            progress.progress(
                min((page + 1) / MAX_PAGES, 1.0)
            )

            if len(records) < PAGE_SIZE:
                break

        else:
            st.warning(
                "Maximum page limit reached. "
                "The dataset may be incomplete."
            )

    progress.empty()
    status.empty()

    if not material_prices:
        return pd.DataFrame(
            columns=["Material Number", "Material Price"]
        )

    df = pd.DataFrame(material_prices)

    # Remove records without material number
    df = df[
        df["Material Number"].ne("")
    ].copy()

    # Remove duplicate material-price combinations
    df = df.drop_duplicates(
        subset=["Material Number", "Material Price"]
    )

    df = df.sort_values(
        by="Material Number"
    ).reset_index(drop=True)

    return df


# ============================================================
# SESSION STATE
# ============================================================

if "material_prices" not in st.session_state:

    st.session_state.material_prices = pd.DataFrame()


# ============================================================
# SIDEBAR
# ============================================================

with st.sidebar:

    st.header("⚙️ API Settings")

    token = get_token()

    if token:

        st.success("Bearer Token configured.")

    else:

        token = st.text_input(
            "Bearer Token",
            type="password"
        )

    st.divider()

    import_button = st.button(
        "🔄 Import Material Prices",
        type="primary",
        use_container_width=True
    )

    if st.button(
        "Clear Data",
        use_container_width=True
    ):

        st.session_state.material_prices = pd.DataFrame()
        st.rerun()


# ============================================================
# IMPORT PROCESS
# ============================================================

if import_button:

    if not token:

        st.error(
            "Please configure your API Bearer Token."
        )

    else:

        with st.spinner("Importing material prices..."):

            df = import_material_prices(token)

        if df is not None:

            st.session_state.material_prices = df

            st.success(
                f"{len(df):,} material-price records "
                "imported successfully."
            )


# ============================================================
# DISPLAY MATERIAL PRICES
# ============================================================

df = st.session_state.material_prices

if not df.empty:

    st.divider()

    col1, col2, col3 = st.columns(3)

    with col1:

        st.metric(
            "Unique Materials",
            f"{df['Material Number'].nunique():,}"
        )

    with col2:

        st.metric(
            "Material-Price Records",
            f"{len(df):,}"
        )

    with col3:

        st.metric(
            "Average Material Price",
            f"{df['Material Price'].mean():,.2f}"
        )

    st.divider()

    search = st.text_input(
        "🔎 Search Material Number"
    )

    filtered_df = df.copy()

    if search:

        filtered_df = filtered_df[
            filtered_df["Material Number"]
            .str.contains(
                search,
                case=False,
                regex=False,
                na=False
            )
        ]

    st.subheader("Material Price List")

    st.dataframe(
        filtered_df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Material Number": st.column_config.TextColumn(
                "Material Number"
            ),
            "Material Price": st.column_config.NumberColumn(
                "Material Price",
                format="%.2f"
            )
        }
    )

    # ========================================================
    # CHECK PRICE DIFFERENCES
    # ========================================================

    price_counts = (
        df.groupby("Material Number")["Material Price"]
        .nunique()
    )

    inconsistent = price_counts[
        price_counts > 1
    ]

    if not inconsistent.empty:

        st.warning(
            f"{len(inconsistent)} materials have "
            "multiple different prices in the MRP data."
        )

        with st.expander("View Materials with Different Prices"):

            st.dataframe(
                df[
                    df["Material Number"].isin(
                        inconsistent.index
                    )
                ],
                use_container_width=True,
                hide_index=True
            )

    # ========================================================
    # EXPORT CSV
    # ========================================================

    csv = filtered_df.to_csv(
        index=False,
        sep=";",
        decimal=","
    ).encode("utf-8-sig")

    st.download_button(
        "📥 Download Material Prices",
        data=csv,
        file_name="Material_Prices_Angola.csv",
        mime="text/csv",
        use_container_width=True
    )

else:

    st.info(
        "Click 'Import Material Prices' to retrieve "
        "material prices from the MRP API."
    )
