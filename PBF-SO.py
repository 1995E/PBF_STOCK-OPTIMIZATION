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
# DATABASE FUNCTIONS
# ==========================================================

def table_exists(table_name):

    return inspect(engine).has_table(table_name)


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


@st.cache_data(ttl=300)
def load_data(table_name, limit=1000, offset=0):

    if table_name not in TABLES.values():
        raise ValueError("Invalid table name")

    if not table_exists(table_name):
        return pd.DataFrame()

    query = text(f"""
        SELECT *
        FROM "{table_name}"
        ORDER BY _scef_row_id
        LIMIT :limit
        OFFSET :offset
    """)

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
# For additional inventory analysis, use SQL queries
# to retrieve the required records directly.
#
# Example:
#
# material_df = load_data("material_overview")
#
# mrp_df = load_data("planned_orders")
#
# These examples retrieve the first 1,000 records
# unless the limit is changed.
