import streamlit as st
import pandas as pd
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError

# =====================================================
# STREAMLIT CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="PostgreSQL Dashboard",
    page_icon="📊",
    layout="wide"
)

st.title("📊 PostgreSQL Dashboard")
st.caption("Connected directly to PostgreSQL")

# =====================================================
# DATABASE CONNECTION
# =====================================================

@st.cache_resource
def get_engine():

    database_url = st.secrets["DATABASE_URL"]

    engine = create_engine(
        database_url,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={
            "connect_timeout": 15
        }
    )

    return engine


try:
    engine = get_engine()

    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))

    st.sidebar.success("PostgreSQL Connected")

except Exception as e:
    st.error("Unable to connect to PostgreSQL.")
    st.stop()


# =====================================================
# GET AVAILABLE TABLES
# =====================================================

@st.cache_data(ttl=300)
def get_tables():

    inspector = inspect(engine)

    tables = inspector.get_table_names(
        schema="public"
    )

    return sorted(tables)


# =====================================================
# LOAD DATA FROM POSTGRESQL
# =====================================================

@st.cache_data(ttl=300)
def load_data(table_name, limit):

    # Table names come from SQLAlchemy's inspector.
    # Quote identifiers safely using the SQL dialect.
    preparer = engine.dialect.identifier_preparer

    safe_table = preparer.quote(table_name)
    safe_schema = preparer.quote("public")

    query = text(
        f"SELECT * FROM {safe_schema}.{safe_table} "
        "LIMIT :limit"
    )

    with engine.connect() as conn:

        df = pd.read_sql_query(
            query,
            conn,
            params={"limit": limit}
        )

    return df


# =====================================================
# SIDEBAR
# =====================================================

st.sidebar.header("Database Navigation")

try:
    tables = get_tables()

except SQLAlchemyError as e:
    st.error("Unable to retrieve database tables.")
    st.stop()

if not tables:
    st.warning("No tables found in PostgreSQL.")
    st.stop()

selected_table = st.sidebar.selectbox(
    "Select PostgreSQL Table",
    tables
)

row_limit = st.sidebar.number_input(
    "Maximum Rows",
    min_value=100,
    max_value=100000,
    value=5000,
    step=1000
)

if st.sidebar.button("Refresh Data"):

    load_data.clear()
    get_tables.clear()

    st.rerun()


# =====================================================
# LOAD SELECTED TABLE
# =====================================================

try:

    df = load_data(
        selected_table,
        int(row_limit)
    )

except SQLAlchemyError:

    st.error("Unable to load data from PostgreSQL.")
    st.stop()


# =====================================================
# DASHBOARD KPI
# =====================================================

st.subheader(f"Table: {selected_table}")

col1, col2, col3 = st.columns(3)

with col1:
    st.metric(
        "Loaded Records",
        f"{len(df):,}"
    )

with col2:
    st.metric(
        "Columns",
        len(df.columns)
    )

with col3:
    st.metric(
        "Missing Values",
        int(df.isna().sum().sum())
    )


# =====================================================
# DATA FILTERING
# =====================================================

st.subheader("Data Filters")

filtered_df = df.copy()

search_text = st.text_input(
    "Search across all columns"
)

if search_text:

    mask = filtered_df.astype(str).apply(
        lambda col: col.str.contains(
            search_text,
            case=False,
            na=False,
            regex=False
        )
    ).any(axis=1)

    filtered_df = filtered_df[mask]


# =====================================================
# DATA PREVIEW
# =====================================================

st.subheader("Database Records")

st.dataframe(
    filtered_df,
    use_container_width=True,
    hide_index=True
)


# =====================================================
# BASIC CHART
# =====================================================

st.subheader("Data Visualization")

numeric_columns = filtered_df.select_dtypes(
    include="number"
).columns.tolist()

if numeric_columns:

    selected_metric = st.selectbox(
        "Select Numeric Column",
        numeric_columns
    )

    chart_data = filtered_df[
        [selected_metric]
    ].reset_index(drop=True)

    st.line_chart(chart_data)

else:

    st.info(
        "No numeric columns available for visualization."
    )


# =====================================================
# EXPORT DATA
# =====================================================

st.subheader("Export Data")

csv = filtered_df.to_csv(
    index=False
).encode("utf-8")

st.download_button(
    label="Download CSV",
    data=csv,
    file_name=f"{selected_table}.csv",
    mime="text/csv"
)


# =====================================================
# FOOTER
# =====================================================

st.divider()

st.caption(
    "PostgreSQL Connected Dashboard | Streamlit"
)
