# ============================================================
# STREAMLIT INVENTORY DATABASE APPLICATION
# OPTIMIZED FOR NEON POSTGRESQL
#
# FEATURES:
# - Five Excel upload tabs
# - Persistent PostgreSQL storage
# - Bulk loading using COPY
# - Transactional TRUNCATE and replacement
# - Automatic removal of empty rows and columns
# - Batch processing
# - Database storage monitoring
# - Automatic rollback
# - CSV and Excel support
# - Optional DuckDB local storage
# - Download and search functionality
#
# INSTALL:
# pip install streamlit pandas openpyxl psycopg2-binary \
#             sqlalchemy duckdb xlsxwriter
#
# STREAMLIT SECRETS:
#
# DATABASE_URL = "postgresql://..."
#
# OPTIONAL:
# STORAGE_BACKEND = "postgresql"
#
# IMPORTANT:
# DuckDB local storage is not durable on Streamlit
# Community Cloud unless backed by persistent storage.
# PostgreSQL is the recommended persistent backend.
# ============================================================

import streamlit as st
import pandas as pd
import numpy as np
import psycopg2
import psycopg2.extras
from psycopg2 import sql
from sqlalchemy import create_engine
import duckdb
import io
import os
import re
import time
import gc
from datetime import datetime


# ============================================================
# 1. STREAMLIT CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Inventory Database Management",
    page_icon="📦",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.title("📦 INVENTORY DATABASE MANAGEMENT")

st.caption(
    "Optimized Excel imports, persistent database storage "
    "and inventory monitoring"
)


# ============================================================
# 2. APPLICATION SETTINGS
# ============================================================

DATASETS = {
    "Tracking WO": "tracking_wo",
    "Material Overview per Plant": "material_overview_plant",
    "Material Overview per Price and Valuation Type":
        "material_overview_price",
    "Tracking PR": "tracking_pr",
    "Tracking PO": "tracking_po"
}

DATABASE_URL = st.secrets.get("DATABASE_URL", "")

STORAGE_BACKEND = st.secrets.get(
    "STORAGE_BACKEND",
    "postgresql"
).lower()

DUCKDB_PATH = "inventory_database.duckdb"

BATCH_SIZE = 10000

DISPLAY_LIMIT = 1000

# Maximum rows to export to Excel
EXCEL_EXPORT_LIMIT = 100000

# Material numbers and other SAP identifiers should
# remain text to preserve leading zeros.
IDENTIFIER_KEYWORDS = [
    "material",
    "matnr",
    "equipment",
    "functional_location",
    "work_order",
    "order_number",
    "purchase_order",
    "purchase_requisition",
    "document_number",
    "vendor",
    "supplier",
    "valuation_type",
    "plant",
    "storage_location"
]


# ============================================================
# 3. DATABASE CONNECTION
# ============================================================

def get_postgres_connection():

    if not DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL is missing from Streamlit secrets."
        )

    return psycopg2.connect(
        DATABASE_URL,
        connect_timeout=30,
        sslmode="require"
    )


def get_duckdb_connection():

    return duckdb.connect(DUCKDB_PATH)


def get_connection():

    if STORAGE_BACKEND == "duckdb":
        return get_duckdb_connection()

    return get_postgres_connection()


# ============================================================
# 4. DATABASE STORAGE INFORMATION
# ============================================================

def get_database_size():

    if STORAGE_BACKEND != "postgresql":
        return None

    conn = get_postgres_connection()

    try:

        with conn.cursor() as cur:

            cur.execute("""
                SELECT pg_database_size(current_database())
            """)

            result = cur.fetchone()

        return result[0]

    finally:
        conn.close()


def get_table_sizes():

    if STORAGE_BACKEND != "postgresql":
        return pd.DataFrame()

    conn = get_postgres_connection()

    try:

        query = """
            SELECT
                schemaname,
                relname AS table_name,
                pg_total_relation_size(relid)
                    AS total_bytes,
                pg_size_pretty(
                    pg_total_relation_size(relid)
                ) AS total_size,
                pg_size_pretty(
                    pg_relation_size(relid)
                ) AS data_size,
                pg_size_pretty(
                    pg_indexes_size(relid)
                ) AS index_size
            FROM pg_catalog.pg_statio_user_tables
            ORDER BY
                pg_total_relation_size(relid) DESC
        """

        return pd.read_sql_query(
            query,
            conn
        )

    finally:
        conn.close()


# ============================================================
# 5. COLUMN NAME CLEANING
# ============================================================

def clean_column_names(df):

    columns = []
    used = set()

    for index, column in enumerate(df.columns):

        name = str(column).strip().lower()

        name = re.sub(
            r"[^a-zA-Z0-9_]+",
            "_",
            name
        )

        name = re.sub(
            r"_+",
            "_",
            name
        ).strip("_")

        if not name:
            name = f"column_{index + 1}"

        name = name[:55]

        original = name
        counter = 1

        while name in used:

            suffix = f"_{counter}"

            name = original[
                :63 - len(suffix)
            ] + suffix

            counter += 1

        used.add(name)
        columns.append(name)

    df.columns = columns

    return df


# ============================================================
# 6. DATAFRAME OPTIMIZATION
# ============================================================

def optimize_dataframe(df):

    # Remove completely empty rows
    df = df.dropna(
        axis=0,
        how="all"
    )

    # Remove completely empty columns
    df = df.dropna(
        axis=1,
        how="all"
    )

    # Clean column names
    df = clean_column_names(df)

    # Convert empty strings to NULL
    df = df.replace(
        r"^\s*$",
        np.nan,
        regex=True
    )

    # Preserve SAP identifiers as text
    for column in df.columns:

        if any(
            keyword in column
            for keyword in IDENTIFIER_KEYWORDS
        ):

            df[column] = df[column].astype(
                "string"
            )

    return df


# ============================================================
# 7. EXCEL AND CSV FILE READING
# ============================================================

def read_uploaded_file(uploaded_file):

    filename = uploaded_file.name.lower()

    uploaded_file.seek(0)

    if filename.endswith(".csv"):

        df = pd.read_csv(
            uploaded_file,
            low_memory=False,
            dtype=str
        )

    elif filename.endswith(".xlsx"):

        df = pd.read_excel(
            uploaded_file,
            engine="openpyxl",
            dtype=str
        )

    else:

        raise ValueError(
            "Only CSV and XLSX files are supported."
        )

    return optimize_dataframe(df)


# ============================================================
# 8. POSTGRESQL TABLE UTILITIES
# ============================================================

def postgres_table_exists(conn, table_name):

    with conn.cursor() as cur:

        cur.execute(
            "SELECT to_regclass(%s)",
            (f"public.{table_name}",)
        )

        return cur.fetchone()[0] is not None


def postgres_create_table(conn, table_name, columns):

    column_definitions = sql.SQL(", ").join(
        sql.SQL("{} TEXT").format(
            sql.Identifier(column)
        )
        for column in columns
    )

    query = sql.SQL(
        "CREATE TABLE IF NOT EXISTS {} ({})"
    ).format(
        sql.Identifier(table_name),
        column_definitions
    )

    with conn.cursor() as cur:
        cur.execute(query)


def postgres_get_columns(conn, table_name):

    with conn.cursor() as cur:

        cur.execute("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = %s
            ORDER BY ordinal_position
        """, (table_name,))

        return [
            row[0]
            for row in cur.fetchall()
        ]


# ============================================================
# 9. POSTGRESQL BULK COPY
# ============================================================

def dataframe_to_copy_buffer(df):

    buffer = io.StringIO()

    df.to_csv(
        buffer,
        index=False,
        header=False,
        na_rep="",
        lineterminator="\n"
    )

    buffer.seek(0)

    return buffer


def postgres_copy_batch(
    conn,
    table_name,
    df_batch
):

    columns = list(df_batch.columns)

    copy_query = sql.SQL(
        "COPY {} ({}) FROM STDIN "
        "WITH (FORMAT CSV, NULL '')"
    ).format(
        sql.Identifier(table_name),
        sql.SQL(", ").join(
            sql.Identifier(col)
            for col in columns
        )
    )

    buffer = dataframe_to_copy_buffer(
        df_batch
    )

    with conn.cursor() as cur:

        cur.copy_expert(
            copy_query.as_string(conn),
            buffer
        )

    buffer.close()


# ============================================================
# 10. POSTGRESQL SAFE REPLACEMENT
# ============================================================

def save_to_postgres(
    df,
    table_name,
    progress_bar,
    status_text
):

    conn = get_postgres_connection()

    total_rows = len(df)

    try:

        conn.autocommit = False

        columns = list(df.columns)

        table_exists = postgres_table_exists(
            conn,
            table_name
        )

        if table_exists:

            existing_columns = postgres_get_columns(
                conn,
                table_name
            )

            # Existing schema must match the imported file.
            # If not, replace the table definition.
            if existing_columns != columns:

                with conn.cursor() as cur:

                    cur.execute(
                        sql.SQL(
                            "DROP TABLE {}"
                        ).format(
                            sql.Identifier(table_name)
                        )
                    )

                postgres_create_table(
                    conn,
                    table_name,
                    columns
                )

            else:

                with conn.cursor() as cur:

                    cur.execute(
                        sql.SQL(
                            "TRUNCATE TABLE {}"
                        ).format(
                            sql.Identifier(table_name)
                        )
                    )

        else:

            postgres_create_table(
                conn,
                table_name,
                columns
            )

        # Bulk import
        for start in range(
            0,
            total_rows,
            BATCH_SIZE
        ):

            end = min(
                start + BATCH_SIZE,
                total_rows
            )

            batch = df.iloc[start:end]

            postgres_copy_batch(
                conn,
                table_name,
                batch
            )

            progress = end / total_rows

            progress_bar.progress(
                progress
            )

            status_text.text(
                f"Saving records: "
                f"{end:,} / {total_rows:,}"
            )

        conn.commit()

        return total_rows

    except Exception:

        conn.rollback()
        raise

    finally:

        conn.close()


# ============================================================
# 11. DUCKDB STORAGE
# ============================================================

def save_to_duckdb(
    df,
    table_name,
    progress_bar,
    status_text
):

    conn = get_duckdb_connection()

    try:

        conn.execute(
            "BEGIN TRANSACTION"
        )

        conn.register(
            "uploaded_dataframe",
            df
        )

        conn.execute(
            f'CREATE OR REPLACE TABLE "{table_name}" '
            'AS SELECT * FROM uploaded_dataframe'
        )

        conn.execute(
            "COMMIT"
        )

        progress_bar.progress(1.0)

        status_text.text(
            f"Saved {len(df):,} records"
        )

        return len(df)

    except Exception:

        conn.execute(
            "ROLLBACK"
        )

        raise

    finally:

        conn.close()


# ============================================================
# 12. SAVE DATASET
# ============================================================

def save_dataset(
    df,
    table_name,
    progress_bar,
    status_text
):

    if df.empty:

        raise ValueError(
            "The uploaded file contains no usable records."
        )

    if STORAGE_BACKEND == "duckdb":

        return save_to_duckdb(
            df,
            table_name,
            progress_bar,
            status_text
        )

    return save_to_postgres(
        df,
        table_name,
        progress_bar,
        status_text
    )


# ============================================================
# 13. READ DATABASE RECORDS
# ============================================================

def load_dataset(
    table_name,
    limit=1000,
    search=None
):

    limit = max(
        1,
        min(int(limit), 100000)
    )

    if STORAGE_BACKEND == "duckdb":

        conn = get_duckdb_connection()

        try:

            query = (
                f'SELECT * FROM "{table_name}" '
                f'LIMIT {limit}'
            )

            return conn.execute(
                query
            ).df()

        finally:
            conn.close()

    conn = get_postgres_connection()

    try:

        if not postgres_table_exists(
            conn,
            table_name
        ):

            return pd.DataFrame()

        query = sql.SQL(
            "SELECT * FROM {} LIMIT %s"
        ).format(
            sql.Identifier(table_name)
        )

        return pd.read_sql_query(
            query.as_string(conn),
            conn,
            params=(limit,)
        )

    finally:
        conn.close()


# ============================================================
# 14. COUNT RECORDS
# ============================================================

def count_records(table_name):

    if STORAGE_BACKEND == "duckdb":

        conn = get_duckdb_connection()

        try:

            result = conn.execute(
                f'SELECT COUNT(*) FROM "{table_name}"'
            ).fetchone()

            return result[0]

        except Exception:
            return 0

        finally:
            conn.close()

    conn = get_postgres_connection()

    try:

        if not postgres_table_exists(
            conn,
            table_name
        ):

            return 0

        with conn.cursor() as cur:

            cur.execute(
                sql.SQL(
                    "SELECT COUNT(*) FROM {}"
                ).format(
                    sql.Identifier(table_name)
                )
            )

            return cur.fetchone()[0]

    finally:
        conn.close()


# ============================================================
# 15. DATASET DOWNLOAD
# ============================================================

def dataframe_to_excel(df):

    output = io.BytesIO()

    with pd.ExcelWriter(
        output,
        engine="xlsxwriter"
    ) as writer:

        df.to_excel(
            writer,
            index=False,
            sheet_name="Data"
        )

    output.seek(0)

    return output.getvalue()


# ============================================================
# 16. SIDEBAR
# ============================================================

with st.sidebar:

    st.header("⚙️ Database Settings")

    st.write(
        f"**Storage backend:** "
        f"{STORAGE_BACKEND.upper()}"
    )

    if STORAGE_BACKEND == "postgresql":

        try:

            database_size = get_database_size()

            database_size_mb = (
                database_size / (1024 ** 2)
            )

            st.metric(
                "Database Size",
                f"{database_size_mb:,.2f} MB"
            )

            # This is an advisory threshold, not
            # a measurement of total Neon project usage.
            advisory_limit_mb = 1024

            usage = min(
                database_size_mb /
                advisory_limit_mb,
                1.0
            )

            st.progress(usage)

            if database_size_mb > 800:

                st.warning(
                    "Database size is approaching "
                    "the configured advisory threshold."
                )

        except Exception as e:

            st.error(
                f"Database connection error: {e}"
            )

    st.divider()

    st.subheader("Application Information")

    st.write(
        f"Batch size: {BATCH_SIZE:,}"
    )

    st.write(
        f"Display limit: {DISPLAY_LIMIT:,}"
    )

    st.write(
        f"Last refresh: "
        f"{datetime.now():%Y-%m-%d %H:%M}"
    )


# ============================================================
# 17. DATABASE OVERVIEW
# ============================================================

st.header("📊 DATABASE OVERVIEW")

overview_columns = st.columns(5)

for index, (name, table) in enumerate(
    DATASETS.items()
):

    try:

        records = count_records(table)

    except Exception:

        records = 0

    overview_columns[index].metric(
        name,
        f"{records:,}"
    )


# ============================================================
# 18. DATABASE STORAGE MONITORING
# ============================================================

if STORAGE_BACKEND == "postgresql":

    with st.expander(
        "💾 Database Storage Monitoring",
        expanded=False
    ):

        try:

            sizes = get_table_sizes()

            if not sizes.empty:

                st.dataframe(
                    sizes,
                    use_container_width=True,
                    hide_index=True
                )

            else:

                st.info(
                    "No database tables found."
                )

        except Exception as e:

            st.error(str(e))


# ============================================================
# 19. DATASET TABS
# ============================================================

st.divider()

tabs = st.tabs(
    list(DATASETS.keys())
)

for tab, (dataset_name, table_name) in zip(
    tabs,
    DATASETS.items()
):

    with tab:

        st.subheader(dataset_name)

        st.write(
            "Upload an Excel or CSV file to replace "
            "the existing dataset."
        )

        uploaded_file = st.file_uploader(
            "Choose a file",
            type=["xlsx", "csv"],
            key=f"upload_{table_name}"
        )

        if uploaded_file is not None:

            file_size_mb = (
                uploaded_file.size /
                (1024 ** 2)
            )

            st.write(
                f"**File:** {uploaded_file.name}"
            )

            st.write(
                f"**Size:** {file_size_mb:.2f} MB"
            )

            confirm_replace = st.checkbox(
                "Confirm database replacement",
                key=f"confirm_{table_name}"
            )

            if st.button(
                "💾 Save Excel to Database",
                key=f"save_{table_name}",
                type="primary"
            ):

                if not confirm_replace:

                    st.warning(
                        "Please confirm database "
                        "replacement."
                    )

                else:

                    progress_bar = st.progress(0)

                    status_text = st.empty()

                    try:

                        with st.spinner(
                            "Reading and optimizing file..."
                        ):

                            df = read_uploaded_file(
                                uploaded_file
                            )

                        st.info(
                            f"Prepared {len(df):,} records "
                            f"and {len(df.columns)} columns."
                        )

                        start_time = time.time()

                        saved_rows = save_dataset(
                            df,
                            table_name,
                            progress_bar,
                            status_text
                        )

                        elapsed = (
                            time.time() - start_time
                        )

                        st.success(
                            f"Successfully saved "
                            f"{saved_rows:,} records "
                            f"in {elapsed:.1f} seconds."
                        )

                        del df
                        gc.collect()

                    except Exception as e:

                        st.error(
                            f"Upload failed: {e}"
                        )

                        st.info(
                            "The previous database contents "
                            "were preserved because the "
                            "transaction was rolled back."
                        )

        st.divider()

        st.subheader("📋 Database Records")

        try:

            total_records = count_records(
                table_name
            )

        except Exception:

            total_records = 0

        st.write(
            f"Total records: {total_records:,}"
        )

        if total_records > 0:

            display_rows = st.number_input(
                "Number of rows to display",
                min_value=10,
                max_value=100000,
                value=1000,
                step=100,
                key=f"rows_{table_name}"
            )

            if st.button(
                "🔄 Load Database Records",
                key=f"load_{table_name}"
            ):

                try:

                    data = load_dataset(
                        table_name,
                        limit=display_rows
                    )

                    st.session_state[
                        f"data_{table_name}"
                    ] = data

                except Exception as e:

                    st.error(str(e))

            data_key = f"data_{table_name}"

            if data_key in st.session_state:

                data = st.session_state[
                    data_key
                ]

                st.dataframe(
                    data,
                    use_container_width=True,
                    hide_index=True
                )

                st.download_button(
                    "⬇️ Download Displayed Data",
                    data=data.to_csv(
                        index=False
                    ).encode("utf-8"),
                    file_name=(
                        f"{table_name}_export.csv"
                    ),
                    mime="text/csv",
                    key=f"download_{table_name}"
                )

        else:

            st.info(
                "No records available. "
                "Upload a file to populate this dataset."
            )


# ============================================================
# 20. APPLICATION FOOTER
# ============================================================

st.divider()

st.caption(
    "Inventory Database Management | "
    "Streamlit + PostgreSQL + Neon"
)
