import streamlit as st
import pandas as pd
from sqlalchemy import create_engine, text, inspect

# ==========================================================
# PAGE CONFIGURATION
# ==========================================================

st.set_page_config(
    page_title="Inventory Dashboard",
    page_icon="📊",
    layout="wide"
)

# ==========================================================
# SHARED DATABASE CONNECTION
# ==========================================================

DATABASE_URL = st.secrets["DATABASE_URL"]

@st.cache_resource
def get_engine():
    return create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=3,
        max_overflow=2
    )

engine = get_engine()


# ==========================================================
# DATABASE TABLES
# ==========================================================

TABLES = {
    "Material Overview": "material_overview",
    "MRP Review": "planned_orders"
}


# ==========================================================
# MATERIAL PRICE CONFIGURATION
# ==========================================================
# 🆕 ADDED

# Common material identifier in both tables
MATERIAL_KEY = "materialNumber"

# Source column in MRP Review
PRICE_SOURCE_COLUMN = "materialPrice"

# New column in Material Overview
PRICE_TARGET_COLUMN = "Material price"


# ==========================================================
# DATABASE FUNCTIONS
# ==========================================================

def table_exists(table_name):
    return inspect(engine).has_table(table_name)


# ==========================================================
# VALIDATE MATERIAL PRICE COLUMNS
# ==========================================================
# 🆕 ADDED

@st.cache_data(ttl=300)
def validate_price_columns():

    inspector = inspect(engine)

    required_tables = [
        "material_overview",
        "planned_orders"
    ]

    for table_name in required_tables:
        if not inspector.has_table(table_name):
            return False, f"Table '{table_name}' does not exist."

    material_columns = [
        col["name"]
        for col in inspector.get_columns("material_overview")
    ]

    mrp_columns = [
        col["name"]
        for col in inspector.get_columns("planned_orders")
    ]

    if MATERIAL_KEY not in material_columns:
        return False, (
            f"Column '{MATERIAL_KEY}' not found "
            "in material_overview."
        )

    if MATERIAL_KEY not in mrp_columns:
        return False, (
            f"Column '{MATERIAL_KEY}' not found "
            "in planned_orders."
        )

    if PRICE_SOURCE_COLUMN not in mrp_columns:
        return False, (
            f"Column '{PRICE_SOURCE_COLUMN}' not found "
            "in planned_orders."
        )

    return True, "Material price columns validated."


# ==========================================================
# RECORD COUNT
# ==========================================================

@st.cache_data(ttl=300)
def get_record_count(table_name):

    if table_name not in TABLES.values():
        raise ValueError("Invalid table name")

    if not table_exists(table_name):
        return 0

    with engine.connect() as conn:

        result = conn.execute(
            text(f'SELECT COUNT(*) FROM "{table_name}"')
        ).scalar()

    return int(result or 0)


# ==========================================================
# LOAD DATA
# ==========================================================
# 🔄 MODIFIED

@st.cache_data(ttl=300)
def load_data(table_name, limit=1000, offset=0):

    if table_name not in TABLES.values():
        raise ValueError("Invalid table name")

    if not table_exists(table_name):
        return pd.DataFrame()

    # ======================================================
    # MATERIAL OVERVIEW WITH MATERIAL PRICE
    # ======================================================
    # 🆕 ADDED

    if table_name == "material_overview":

        valid, message = validate_price_columns()

        if not valid:
            st.error(message)
            return pd.DataFrame()

        query = text(f"""

            SELECT
                m.*,
                p."{PRICE_SOURCE_COLUMN}" AS "{PRICE_TARGET_COLUMN}"

            FROM "material_overview" AS m

            LEFT JOIN (

                SELECT DISTINCT ON ("{MATERIAL_KEY}")

                    "{MATERIAL_KEY}",
                    "{PRICE_SOURCE_COLUMN}"

                FROM "planned_orders"

                WHERE "{PRICE_SOURCE_COLUMN}" IS NOT NULL

                ORDER BY
                    "{MATERIAL_KEY}",
                    "_scef_row_id" DESC

            ) AS p

            ON m."{MATERIAL_KEY}" = p."{MATERIAL_KEY}"

            ORDER BY m."_scef_row_id"

            LIMIT :limit
            OFFSET :offset

        """)

    # ======================================================
    # STANDARD MRP REVIEW DATA
    # ======================================================

    else:

        query = text(f"""

            SELECT *

            FROM "{table_name}"

            ORDER BY "_scef_row_id"

            LIMIT :limit
            OFFSET :offset

        """)

    # ======================================================
    # EXECUTE QUERY
    # ======================================================

    with engine.connect() as conn:

        df = pd.read_sql_query(
            query,
            conn,
            params={
                "limit": int(limit),
                "offset": int(offset)
            }
        )

    return df.drop(
        columns=["_scef_row_id"],
        errors="ignore"
    )


# ==========================================================
# NAVIGATION
# ==========================================================

st.title("Shared SCEF Inventory Dashboard")

active_tab = st.segmented_control(
    "Select Dataset",
    [
        "Material Overview",
        "MRP Review"
    ],
    default="Material Overview"
)

if active_tab is None:
    active_tab = "Material Overview"

table_name = TABLES[active_tab]


# ==========================================================
# DATABASE INFORMATION
# ==========================================================

total_records = get_record_count(table_name)

st.metric(
    "Total Database Records",
    f"{total_records:,}"
)


# ==========================================================
# PAGINATION
# ==========================================================

PAGE_SIZE = 1000

total_pages = max(
    1,
    (total_records + PAGE_SIZE - 1) // PAGE_SIZE
)

page_number = st.number_input(
    "Page Number",
    min_value=1,
    max_value=total_pages,
    value=1,
    step=1,
    key=f"page_{active_tab}"
)

offset = (page_number - 1) * PAGE_SIZE


# ==========================================================
# LOAD DATA
# ==========================================================

df = load_data(
    table_name=table_name,
    limit=PAGE_SIZE,
    offset=offset
)


# ==========================================================
# MATERIAL PRICE INFORMATION
# ==========================================================
# 🆕 ADDED

if active_tab == "Material Overview" and not df.empty:

    if PRICE_TARGET_COLUMN in df.columns:

        matched_materials = (
            df[PRICE_TARGET_COLUMN]
            .notna()
            .sum()
        )

        missing_prices = (
            df[PRICE_TARGET_COLUMN]
            .isna()
            .sum()
        )

        col1, col2 = st.columns(2)

        with col1:
            st.metric(
                "Materials with Price",
                f"{matched_materials:,}"
            )

        with col2:
            st.metric(
                "Materials without Price",
                f"{missing_prices:,}"
            )


# ==========================================================
# DISPLAY
# ==========================================================

st.subheader(active_tab)

st.dataframe(
    df,
    use_container_width=True,
    hide_index=True,
    height=650
)


# ==========================================================
# MANUAL CACHE REFRESH
# ==========================================================

if st.button("Refresh Dashboard"):

    st.cache_data.clear()

    st.rerun()


# ==========================================================
# DATA ACCESS
# ==========================================================

# The DataFrame "df" contains the selected page.
#
# Material Overview now includes:
#
# "Material price"
#
# The price comes from:
#
# planned_orders.materialPrice
#
# Example:
#
# material_df = load_data("material_overview")
#
# mrp_df = load_data("planned_orders")
#
# These examples retrieve the first 1,000 records
# unless the limit is changed.
