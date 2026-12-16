import streamlit as st
import pandas as pd
import sqlalchemy as sa

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.pool import NullPool
from sqlalchemy.exc import SQLAlchemyError

from io import BytesIO
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
import hashlib
import re

# ============================================================
# 1. PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Material & Procurement Tracking Dashboard",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ============================================================
# 2. DATASET CONFIGURATION
# ============================================================

DATASETS = {
    "Tracking WO": "tracking_wo",
    "Material Overview per Plant": "material_plant",
    "Material Overview per Price and Valuation Type": "material_price",
    "Tracking PR": "tracking_pr",
    "Tracking PO": "tracking_po"
}

# ============================================================
# 3. CUSTOM CSS
# ============================================================

st.markdown("""
<style>
.main-title {
    font-size: 30px;
    font-weight: 700;
    color: #1976D2;
    margin-bottom: 5px;
}

.subtitle {
    font-size: 15px;
    color: #777;
    margin-bottom: 25px;
}

div[data-testid="stMetric"] {
    background-color: rgba(120, 140, 160, 0.08);
    padding: 15px;
    border-radius: 10px;
    border: 1px solid rgba(120, 140, 160, 0.20);
}
</style>
""", unsafe_allow_html=True)

# ============================================================
# 4. DATABASE URL NORMALIZATION
# ============================================================

def normalize_database_url(raw_url):
    """
    Correct common PostgreSQL URL formatting errors.

    Supports:
    - postgres://
    - postgresql://
    - postgresql+psycopg2://
    - Neon PostgreSQL SSL parameters

    Does not modify the password or database name.
    """

    if not raw_url:
        raise ValueError(
            "DATABASE_URL is missing from Streamlit Secrets."
        )

    raw_url = str(raw_url).strip()

    if raw_url.startswith("postgres://"):
        raw_url = raw_url.replace(
            "postgres://",
            "postgresql://",
            1
        )

    # Fix malformed SSL parameters appended to database name.
    # Example:
    # /SCEF-DATABASEsslmode=require&channel_binding=require
    #
    # Correct:
    # /SCEF-DATABASE?sslmode=require&channel_binding=require

    parts = urlsplit(raw_url)

    path = parts.path
    query = parts.query

    match = re.search(
        r"(?<![?&])sslmode=",
        path,
        flags=re.IGNORECASE
    )

    if match:
        database_path = path[:match.start()]
        misplaced_query = path[match.start():]

        path = database_path

        if query:
            query = misplaced_query + "&" + query
        else:
            query = misplaced_query

    # Ensure SSL is enabled for Neon PostgreSQL.
    query_params = dict(parse_qsl(query, keep_blank_values=True))

    query_params.setdefault("sslmode", "require")

    normalized_url = urlunsplit((
        parts.scheme,
        parts.netloc,
        path,
        urlencode(query_params),
        parts.fragment
    ))

    return normalized_url


# ============================================================
# 5. POSTGRESQL CONNECTION
# ============================================================

@st.cache_resource
def get_engine():

    raw_url = st.secrets.get("DATABASE_URL")

    if not raw_url:
        raise ValueError(
            "DATABASE_URL is not configured in Streamlit Secrets."
        )

    database_url = normalize_database_url(raw_url)

    parsed_url = make_url(database_url)

    if not parsed_url.database:
        raise ValueError(
            "PostgreSQL database name is missing."
        )

    engine = create_engine(
        parsed_url,
        poolclass=NullPool,
        connect_args={
            "connect_timeout": 15
        },
        future=True
    )

    return engine


def check_connection():

    try:
        engine = get_engine()

        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))

        return True, "Connected"

    except Exception:
        return False, (
            "Unable to connect to PostgreSQL. "
            "Verify DATABASE_URL, database name, "
            "credentials and SSL configuration."
        )


# ============================================================
# 6. DATABASE INITIALIZATION
# ============================================================

def initialize_database():

    engine = get_engine()

    with engine.begin() as conn:

        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS dataset_metadata (
                dataset_key VARCHAR(100) PRIMARY KEY,
                filename TEXT,
                sheet_name TEXT,
                total_rows INTEGER,
                total_columns INTEGER,
                uploaded_at TIMESTAMPTZ,
                file_hash TEXT
            )
        """))


# ============================================================
# 7. DATABASE TABLE VALIDATION
# ============================================================

def validate_table_name(table_name):

    if table_name not in DATASETS.values():
        raise ValueError("Invalid dataset table name.")

    return table_name


def table_exists(table_name):

    table_name = validate_table_name(table_name)

    engine = get_engine()

    inspector = sa.inspect(engine)

    return inspector.has_table(table_name)


# ============================================================
# 8. METADATA FUNCTIONS
# ============================================================

def get_metadata(table_name):

    table_name = validate_table_name(table_name)

    engine = get_engine()

    query = text("""
        SELECT
            dataset_key,
            filename,
            sheet_name,
            total_rows,
            total_columns,
            uploaded_at,
            file_hash
        FROM dataset_metadata
        WHERE dataset_key = :table_name
    """)

    with engine.connect() as conn:

        result = conn.execute(
            query,
            {"table_name": table_name}
        ).mappings().first()

    return dict(result) if result else None


# ============================================================
# 9. LOAD DATA FROM POSTGRESQL
# ============================================================

@st.cache_data(ttl=300, show_spinner=False)
def load_data(table_name, version=None):

    table_name = validate_table_name(table_name)

    if not table_exists(table_name):
        return pd.DataFrame()

    engine = get_engine()

    with engine.connect() as conn:

        df = pd.read_sql_table(
            table_name,
            con=conn
        )

    return df


# ============================================================
# 10. PREPARE EXCEL DATA
# ============================================================

def prepare_dataframe(df):

    df = df.copy()

    # Remove completely empty rows.
    df = df.dropna(how="all")

    # Normalize column names.
    df.columns = [
        str(col).strip()
        for col in df.columns
    ]

    if not df.columns.is_unique:
        raise ValueError(
            "Duplicate Excel column names detected."
        )

    if any(not col for col in df.columns):
        raise ValueError(
            "Empty Excel column names detected."
        )

    # PostgreSQL cannot store columns with unsupported
    # mixed Python objects reliably.
    #
    # Convert mixed object columns to text while preserving
    # native numeric and datetime columns.

    for column in df.columns:

        if df[column].dtype == "object":

            non_null = df[column].dropna()

            if len(non_null) == 0:
                df[column] = df[column].astype("string")

            else:
                types = {
                    type(value)
                    for value in non_null
                }

                if len(types) > 1:
                    df[column] = df[column].astype("string")

    return df


# ============================================================
# 11. SAVE DATA TO POSTGRESQL
# ============================================================

def save_data(
    table_name,
    df,
    filename,
    sheet_name,
    file_hash
):

    table_name = validate_table_name(table_name)

    engine = get_engine()

    df = prepare_dataframe(df)

    with engine.begin() as conn:

        # Replace existing dataset.
        df.to_sql(
            name=table_name,
            con=conn,
            if_exists="replace",
            index=False,
            chunksize=500,
            method="multi"
        )

        # Update metadata.
        conn.execute(text("""
            INSERT INTO dataset_metadata (
                dataset_key,
                filename,
                sheet_name,
                total_rows,
                total_columns,
                uploaded_at,
                file_hash
            )
            VALUES (
                :dataset_key,
                :filename,
                :sheet_name,
                :total_rows,
                :total_columns,
                :uploaded_at,
                :file_hash
            )
            ON CONFLICT (dataset_key)
            DO UPDATE SET
                filename = EXCLUDED.filename,
                sheet_name = EXCLUDED.sheet_name,
                total_rows = EXCLUDED.total_rows,
                total_columns = EXCLUDED.total_columns,
                uploaded_at = EXCLUDED.uploaded_at,
                file_hash = EXCLUDED.file_hash
        """), {
            "dataset_key": table_name,
            "filename": filename,
            "sheet_name": sheet_name,
            "total_rows": len(df),
            "total_columns": len(df.columns),
            "uploaded_at": datetime.now(timezone.utc),
            "file_hash": file_hash
        })

    load_data.clear()


# ============================================================
# 12. EXCEL READING FUNCTIONS
# ============================================================

@st.cache_data(show_spinner=False)
def get_excel_sheets(file_bytes, filename):

    excel_engine = (
        "xlrd"
        if filename.lower().endswith(".xls")
        else "openpyxl"
    )

    with pd.ExcelFile(
        BytesIO(file_bytes),
        engine=excel_engine
    ) as excel:

        return excel.sheet_names


@st.cache_data(show_spinner=False)
def read_excel(file_bytes, filename, sheet_name):

    excel_engine = (
        "xlrd"
        if filename.lower().endswith(".xls")
        else "openpyxl"
    )

    return pd.read_excel(
        BytesIO(file_bytes),
        sheet_name=sheet_name,
        engine=excel_engine
    )


# ============================================================
# 13. EXCEL EXPORT
# ============================================================

def export_excel(df):

    output = BytesIO()

    with pd.ExcelWriter(
        output,
        engine="openpyxl"
    ) as writer:

        df.to_excel(
            writer,
            index=False,
            sheet_name="Data"
        )

    return output.getvalue()


# ============================================================
# 14. FILE HASH
# ============================================================

def calculate_file_hash(file_bytes, sheet_name):

    payload = (
        file_bytes
        + sheet_name.encode("utf-8")
    )

    return hashlib.sha256(payload).hexdigest()


# ============================================================
# 15. DATASET TAB
# ============================================================

def dataset_tab(dataset_name, table_name):

    st.subheader(dataset_name)

    metadata = get_metadata(table_name)

    # --------------------------------------------------------
    # DATASET STATUS
    # --------------------------------------------------------

    if metadata:

        st.success(
            "✅ Dataset available in PostgreSQL"
        )

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric(
                "Stored Records",
                f"{metadata['total_rows']:,}"
            )

        with col2:
            st.metric(
                "Total Columns",
                metadata["total_columns"]
            )

        with col3:

            uploaded_at = metadata["uploaded_at"]

            st.metric(
                "Last Update (UTC)",
                uploaded_at.strftime("%d/%m/%Y %H:%M")
                if uploaded_at else "N/A"
            )

        st.caption(
            f"File: {metadata['filename']} | "
            f"Worksheet: {metadata['sheet_name']}"
        )

    else:

        st.info(
            "No dataset stored in PostgreSQL."
        )

    # --------------------------------------------------------
    # EXCEL UPLOAD
    # --------------------------------------------------------

    with st.expander(
        "📤 Upload / Update Excel Dataset",
        expanded=metadata is None
    ):

        uploaded_file = st.file_uploader(
            "Select Excel File",
            type=["xlsx", "xls"],
            key=f"upload_{table_name}"
        )

        if uploaded_file is not None:

            file_bytes = uploaded_file.getvalue()

            try:

                sheets = get_excel_sheets(
                    file_bytes,
                    uploaded_file.name
                )

                selected_sheet = st.selectbox(
                    "Select Worksheet",
                    sheets,
                    key=f"sheet_{table_name}"
                )

                df_upload = read_excel(
                    file_bytes,
                    uploaded_file.name,
                    selected_sheet
                )

                df_upload = prepare_dataframe(
                    df_upload
                )

                st.markdown("#### Excel Preview")

                st.dataframe(
                    df_upload.head(20),
                    use_container_width=True,
                    hide_index=True
                )

                st.caption(
                    f"{len(df_upload):,} rows | "
                    f"{len(df_upload.columns)} columns"
                )

                file_hash = calculate_file_hash(
                    file_bytes,
                    selected_sheet
                )

                already_imported = (
                    metadata is not None
                    and metadata["file_hash"] == file_hash
                )

                if already_imported:

                    st.info(
                        "This file and worksheet are already "
                        "stored in PostgreSQL."
                    )

                else:

                    st.warning(
                        "Saving will replace the existing "
                        "dataset in this tab."
                    )

                if st.button(
                    "💾 Save to PostgreSQL",
                    type="primary",
                    disabled=already_imported,
                    key=f"save_{table_name}"
                ):

                    with st.spinner(
                        "Saving data to PostgreSQL..."
                    ):

                        save_data(
                            table_name,
                            df_upload,
                            uploaded_file.name,
                            selected_sheet,
                            file_hash
                        )

                    st.success(
                        "Dataset saved successfully!"
                    )

                    st.rerun()

            except Exception:

                st.error(
                    "Unable to import this Excel file. "
                    "Check the file format, column names "
                    "and PostgreSQL connection."
                )

    # --------------------------------------------------------
    # LOAD DATABASE DATA
    # --------------------------------------------------------

    if not table_exists(table_name):
        return

    try:

        version = (
            metadata["uploaded_at"]
            if metadata else None
        )

        df = load_data(
            table_name,
            version=version
        )

    except Exception:

        st.error(
            "Unable to retrieve the stored dataset."
        )

        return

    st.divider()

    # --------------------------------------------------------
    # SEARCH AND FILTER
    # --------------------------------------------------------

    st.markdown("### 🔎 Search & Filter")

    col1, col2 = st.columns([1, 2])

    with col1:

        selected_column = st.selectbox(
            "Search Column",
            ["All Columns"] + df.columns.tolist(),
            key=f"column_{table_name}"
        )

    with col2:

        search_value = st.text_input(
            "Search Value",
            placeholder="Search records...",
            key=f"search_{table_name}"
        )

    filtered_df = df.copy()

    if search_value:

        if selected_column == "All Columns":

            mask = (
                filtered_df
                .astype(str)
                .apply(
                    lambda col: col.str.contains(
                        search_value,
                        case=False,
                        regex=False,
                        na=False
                    )
                )
                .any(axis=1)
            )

        else:

            mask = (
                filtered_df[selected_column]
                .astype(str)
                .str.contains(
                    search_value,
                    case=False,
                    regex=False,
                    na=False
                )
            )

        filtered_df = filtered_df.loc[mask]

    # --------------------------------------------------------
    # KPI METRICS
    # --------------------------------------------------------

    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric(
            "Total Records",
            f"{len(df):,}"
        )

    with col2:
        st.metric(
            "Filtered Records",
            f"{len(filtered_df):,}"
        )

    with col3:
        st.metric(
            "Total Columns",
            len(df.columns)
        )

    # --------------------------------------------------------
    # DATA DISPLAY
    # --------------------------------------------------------

    st.markdown("### 📋 Database Records")

    st.dataframe(
        filtered_df,
        use_container_width=True,
        hide_index=True,
        height=500
    )

    # --------------------------------------------------------
    # EXCEL EXPORT
    # --------------------------------------------------------

    st.download_button(
        label="📥 Download Filtered Excel",
        data=export_excel(filtered_df),
        file_name=f"{table_name}_export.xlsx",
        mime=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
        key=f"export_{table_name}"
    )


# ============================================================
# 16. INITIALIZE DATABASE
# ============================================================

try:

    initialize_database()

except Exception:

    st.error(
        "Unable to initialize PostgreSQL database."
    )

    st.warning(
        "Check your DATABASE_URL in Streamlit Secrets. "
        "Ensure the database name is correct and SSL "
        "parameters are properly configured."
    )

    st.stop()


# ============================================================
# 17. SIDEBAR
# ============================================================

with st.sidebar:

    st.title("📊 Data Management")

    st.caption(
        "Material & Procurement Tracking"
    )

    st.divider()

    st.subheader("PostgreSQL Status")

    connected, message = check_connection()

    if connected:

        st.success(
            "🟢 Database Connected"
        )

    else:

        st.error(
            "🔴 Database Disconnected"
        )

        st.caption(message)

    st.divider()

    st.subheader("Stored Datasets")

    imported_count = 0

    for name, table_name in DATASETS.items():

        metadata = get_metadata(table_name)

        if metadata:

            imported_count += 1

            st.success(
                f"✅ {name}"
            )

        else:

            st.warning(
                f"⚪ {name}"
            )

    st.divider()

    st.metric(
        "Datasets Available",
        f"{imported_count} / 5"
    )

    if st.button("🔄 Refresh Data"):

        load_data.clear()

        st.rerun()


# ============================================================
# 18. MAIN DASHBOARD
# ============================================================

st.markdown(
    '<div class="main-title">'
    'Material & Procurement Tracking Dashboard'
    '</div>',
    unsafe_allow_html=True
)

st.markdown(
    '<div class="subtitle">'
    'PostgreSQL Integrated Data Management Platform'
    '</div>',
    unsafe_allow_html=True
)

st.divider()

# ============================================================
# 19. CREATE FIVE TABS
# ============================================================

tab1, tab2, tab3, tab4, tab5 = st.tabs([

    "🔧 Tracking WO",

    "🏭 Material per Plant",

    "💰 Material Price",

    "📑 Tracking PR",

    "📦 Tracking PO"

])

# ============================================================
# TAB 1 - TRACKING WO
# ============================================================

with tab1:

    dataset_tab(
        "Tracking WO",
        "tracking_wo"
    )

# ============================================================
# TAB 2 - MATERIAL OVERVIEW PER PLANT
# ============================================================

with tab2:

    dataset_tab(
        "Material Overview per Plant",
        "material_plant"
    )

# ============================================================
# TAB 3 - MATERIAL PRICE
# ============================================================

with tab3:

    dataset_tab(
        "Material Overview per Price and Valuation Type",
        "material_price"
    )

# ============================================================
# TAB 4 - TRACKING PR
# ============================================================

with tab4:

    dataset_tab(
        "Tracking PR",
        "tracking_pr"
    )

# ============================================================
# TAB 5 - TRACKING PO
# ============================================================

with tab5:

    dataset_tab(
        "Tracking PO",
        "tracking_po"
    )

# ============================================================
# 20. FOOTER
# ============================================================

st.divider()

st.caption(
    "Material & Procurement Tracking Dashboard | "
    "PostgreSQL Database Integration"
)
