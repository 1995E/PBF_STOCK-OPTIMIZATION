import os
import csv
import json
import time
import tempfile
import uuid
import math

from datetime import datetime, timezone

import pandas as pd
import requests
import streamlit as st

from sqlalchemy import create_engine, text, inspect


# ==========================================================
# 1. PAGE CONFIGURATION
# ==========================================================

st.set_page_config(
    page_title="SCEF Material Extractor",
    page_icon="📊",
    layout="wide"
)

st.title("📊 SCEF Material Overview")


# ==========================================================
# 2. DATABASE CONFIGURATION
# ==========================================================

# Configure DATABASE_URL in Streamlit Cloud Secrets.
# Both applications can share the same PostgreSQL database.

DATABASE_URL = st.secrets["DATABASE_URL"]

PAGE_SIZE = 1000
DB_BATCH_SIZE = 2000
CSV_BATCH_SIZE = 5000

TABLE_NAME = "material_overview"


@st.cache_resource
def get_engine():

    return create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=3,
        max_overflow=2,
        connect_args={
            "connect_timeout": 30
        }
    )


engine = get_engine()


# ==========================================================
# 3. API CONFIGURATION
# ==========================================================

API_URL = (
    "https://azrpscefappgwweb.scef.iasp.tgscloud.net"
    "/api/v1/material/availability-on-stock"
)

ORIGIN_URL = (
    "https://azrpscefappgwst.scef.iasp.tgscloud.net"
)

COUNTRY = "Angola"

DEFAULT_FILTER = {
    "name": "Availability status",
    "selected": [
        "At stock mini",
        "Missing",
        "OK"
    ],
    "currentlyShown": 100
}


# ==========================================================
# 4. SESSION STATE
# ==========================================================

if "auth_token" not in st.session_state:
    st.session_state.auth_token = ""


# ==========================================================
# 5. DATABASE UTILITIES
# ==========================================================

def quote_identifier(identifier):

    return '"' + identifier.replace('"', '""') + '"'


def table_exists():

    return inspect(engine).has_table(TABLE_NAME)


def get_table_columns():

    if not table_exists():
        return []

    inspector = inspect(engine)

    return [
        col["name"]
        for col in inspector.get_columns(TABLE_NAME)
    ]


def get_database_size():

    query = text("""
        SELECT pg_database_size(current_database())
    """)

    with engine.connect() as conn:
        size_bytes = conn.execute(query).scalar()

    return float(size_bytes or 0) / (1024 * 1024)


# ==========================================================
# 6. INITIALIZE DATABASE
# ==========================================================

def initialize_database():

    with engine.begin() as conn:

        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS refresh_history (
                id BIGSERIAL PRIMARY KEY,
                table_name TEXT,
                refresh_time TIMESTAMPTZ,
                total_records BIGINT,
                pages_fetched INTEGER,
                extraction_complete BOOLEAN
            )
        """))


initialize_database()


# ==========================================================
# 7. REFRESH HISTORY
# ==========================================================

def get_last_refresh():

    query = text("""
        SELECT
            refresh_time,
            total_records
        FROM refresh_history
        WHERE table_name = :table_name
          AND extraction_complete = TRUE
        ORDER BY id DESC
        LIMIT 1
    """)

    with engine.connect() as conn:

        result = conn.execute(
            query,
            {"table_name": TABLE_NAME}
        ).fetchone()

    return result


# ==========================================================
# 8. SQL SEARCH FILTER
# ==========================================================

def build_sql_filter(search_term=""):

    columns = get_table_columns()

    conditions = []
    params = {}

    if search_term and search_term.strip():

        search_conditions = []

        escaped_search = (
            search_term.strip()
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )

        for col in columns:

            quoted_col = quote_identifier(col)

            search_conditions.append(
                f"CAST({quoted_col} AS TEXT) "
                "ILIKE :search ESCAPE '\\'"
            )

        if search_conditions:

            conditions.append(
                "(" + " OR ".join(search_conditions) + ")"
            )

            params["search"] = f"%{escaped_search}%"

    where_clause = ""

    if conditions:

        where_clause = (
            " WHERE " + " AND ".join(conditions)
        )

    return where_clause, params


# ==========================================================
# 9. COUNT DATABASE RECORDS
# ==========================================================

def count_database_records(search_term=""):

    if not table_exists():
        return 0

    where_clause, params = build_sql_filter(
        search_term
    )

    query = text(f"""
        SELECT COUNT(*)
        FROM {quote_identifier(TABLE_NAME)}
        {where_clause}
    """)

    with engine.connect() as conn:

        result = conn.execute(
            query,
            params
        ).scalar()

    return int(result or 0)


# ==========================================================
# 10. SQL PAGINATION
# ==========================================================

def load_database_page(
    page_number=1,
    page_size=1000,
    search_term=""
):

    if not table_exists():
        return pd.DataFrame()

    page_number = max(1, int(page_number))

    page_size = max(
        1,
        min(int(page_size), 5000)
    )

    offset = (page_number - 1) * page_size

    where_clause, params = build_sql_filter(
        search_term
    )

    params["limit"] = page_size
    params["offset"] = offset

    query = text(f"""
        SELECT *
        FROM {quote_identifier(TABLE_NAME)}
        {where_clause}
        ORDER BY _scef_row_id
        LIMIT :limit
        OFFSET :offset
    """)

    with engine.connect() as conn:

        df = pd.read_sql_query(
            query,
            conn,
            params=params
        )

    return df


# ==========================================================
# 11. API AUTHENTICATION
# ==========================================================

def build_headers(token):

    origin = ORIGIN_URL.strip().rstrip("/")

    return {
        "Authorization": f"Bearer {token.strip()}",
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Origin": origin,
        "Referer": f"{origin}/",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        )
    }


# ==========================================================
# 12. API RESPONSE PARSER
# ==========================================================

def extract_api_items(data):

    if isinstance(data, list):
        return data

    if isinstance(data, dict):

        for key in [
            "items",
            "data",
            "results"
        ]:

            value = data.get(key)

            if isinstance(value, list):
                return value

            if isinstance(value, dict):

                for nested_key in [
                    "items",
                    "results",
                    "records"
                ]:

                    nested = value.get(nested_key)

                    if isinstance(nested, list):
                        return nested

    raise ValueError(
        "Unexpected API response format."
    )


# ==========================================================
# 13. NORMALIZE API RECORDS
# ==========================================================

def normalize_api_batch(items):

    df = pd.DataFrame(items)

    if df.empty:
        return df

    for col in df.columns:

        df[col] = df[col].map(
            lambda value: json.dumps(value)
            if isinstance(value, (dict, list))
            else value
        )

    # Preserve material numbers and identifiers as text.

    for col in df.columns:

        df[col] = df[col].map(
            lambda value: (
                None
                if value is None
                else str(value)
            )
        )

    return df


# ==========================================================
# 14. API EXTRACTION TO POSTGRESQL
# ==========================================================

def fetch_and_save_to_postgresql(
    headers,
    filters,
    page_size,
    page_limit,
    delay
):

    staging_table = (
        f"_staging_{TABLE_NAME}_"
        f"{uuid.uuid4().hex[:12]}"
    )

    offset = 0
    pages = 0
    total_records = 0

    extraction_complete = False
    staging_created = False

    all_columns = []

    progress = st.progress(0)
    status = st.empty()

    try:

        with requests.Session() as session:

            while True:

                if page_limit > 0 and pages >= page_limit:
                    break

                payload = {
                    "apiName": None,
                    "count": int(page_size),
                    "country": COUNTRY,
                    "currentFilters": filters,
                    "offset": offset,
                    "sortColumn": None,
                    "sortDirection": None,
                    "viewName": None
                }

                response = session.post(
                    API_URL,
                    headers=headers,
                    json=payload,
                    timeout=120
                )

                response.raise_for_status()

                data = response.json()

                items = extract_api_items(data)

                if not items:

                    extraction_complete = True
                    break

                if not all(
                    isinstance(item, dict)
                    for item in items
                ):

                    raise ValueError(
                        "API returned invalid records."
                    )

                batch_df = normalize_api_batch(items)

                # ------------------------------------------
                # CREATE STAGING TABLE
                # ------------------------------------------

                if not staging_created:

                    all_columns = list(batch_df.columns)

                    if not all_columns:

                        raise ValueError(
                            "API returned records without columns."
                        )

                    if "_scef_row_id" in all_columns:

                        raise ValueError(
                            "Reserved column name conflict."
                        )

                    column_definitions = ", ".join(
                        f"{quote_identifier(col)} TEXT"
                        for col in all_columns
                    )

                    with engine.begin() as conn:

                        conn.execute(text(f"""
                            CREATE TABLE
                            {quote_identifier(staging_table)}
                            (
                                _scef_row_id BIGINT
                                GENERATED ALWAYS AS IDENTITY
                                PRIMARY KEY,
                                {column_definitions}
                            )
                        """))

                    staging_created = True

                # ------------------------------------------
                # SUPPORT NEW COLUMNS
                # ------------------------------------------

                new_columns = [
                    col
                    for col in batch_df.columns
                    if col not in all_columns
                ]

                if new_columns:

                    with engine.begin() as conn:

                        for col in new_columns:

                            conn.execute(text(f"""
                                ALTER TABLE
                                {quote_identifier(staging_table)}
                                ADD COLUMN
                                {quote_identifier(col)} TEXT
                            """))

                    all_columns.extend(new_columns)

                # ------------------------------------------
                # SAVE API BATCH
                # ------------------------------------------

                batch_df = batch_df.reindex(
                    columns=all_columns
                )

                with engine.begin() as conn:

                    batch_df.to_sql(
                        staging_table,
                        conn,
                        if_exists="append",
                        index=False,
                        chunksize=DB_BATCH_SIZE,
                        method="multi"
                    )

                batch_count = len(batch_df)

                total_records += batch_count
                pages += 1

                status.text(
                    f"Page {pages:,} | "
                    f"Saved {total_records:,} records "
                    "to PostgreSQL staging storage"
                )

                if page_limit > 0:

                    progress_value = min(
                        pages / page_limit,
                        0.99
                    )

                else:

                    progress_value = min(
                        pages / (pages + 1),
                        0.99
                    )

                progress.progress(progress_value)

                if len(items) < page_size:

                    extraction_complete = True
                    break

                offset += len(items)

                del batch_df
                del items
                del data
                del response

                if delay > 0:
                    time.sleep(delay)

        # ----------------------------------------------
        # VALIDATE EXTRACTION
        # ----------------------------------------------

        if total_records == 0:

            raise ValueError(
                "API returned zero records. "
                "Existing database preserved."
            )

        if not extraction_complete:

            raise ValueError(
                f"Extraction stopped after {pages:,} pages. "
                "Existing database preserved. "
                "Set Max Pages to 0 for a complete refresh."
            )

        # ----------------------------------------------
        # ATOMIC TABLE REPLACEMENT
        # ----------------------------------------------

        with engine.begin() as conn:

            conn.execute(
                text("""
                    SELECT pg_advisory_xact_lock(
                        hashtext(:table_name)
                    )
                """),
                {"table_name": TABLE_NAME}
            )

            conn.execute(text(f"""
                DROP TABLE IF EXISTS
                {quote_identifier(TABLE_NAME)}
            """))

            conn.execute(text(f"""
                ALTER TABLE
                {quote_identifier(staging_table)}
                RENAME TO
                {quote_identifier(TABLE_NAME)}
            """))

            conn.execute(
                text("""
                    INSERT INTO refresh_history (
                        table_name,
                        refresh_time,
                        total_records,
                        pages_fetched,
                        extraction_complete
                    )
                    VALUES (
                        :table_name,
                        :refresh_time,
                        :total_records,
                        :pages_fetched,
                        TRUE
                    )
                """),
                {
                    "table_name": TABLE_NAME,
                    "refresh_time": datetime.now(
                        timezone.utc
                    ),
                    "total_records": total_records,
                    "pages_fetched": pages
                }
            )

        progress.progress(1.0)

        status.success(
            f"Completed! {total_records:,} records "
            "saved successfully."
        )

        return total_records

    except Exception:

        if staging_created:

            with engine.begin() as conn:

                conn.execute(text(f"""
                    DROP TABLE IF EXISTS
                    {quote_identifier(staging_table)}
                """))

        raise


# ==========================================================
# 15. CSV EXPORT
# ==========================================================

def export_database_to_csv(search_term=""):

    if not table_exists():
        return None

    where_clause, params = build_sql_filter(
        search_term
    )

    temp_file = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8-sig",
        newline="",
        suffix=".csv",
        delete=False
    )

    temp_path = temp_file.name

    try:

        query = text(f"""
            SELECT *
            FROM {quote_identifier(TABLE_NAME)}
            {where_clause}
            ORDER BY _scef_row_id
        """)

        with engine.connect() as conn:

            result = conn.execution_options(
                stream_results=True
            ).execute(
                query,
                params
            )

            writer = csv.writer(temp_file)

            writer.writerow(result.keys())

            while True:

                rows = result.fetchmany(
                    CSV_BATCH_SIZE
                )

                if not rows:
                    break

                writer.writerows(rows)

        temp_file.close()

        return temp_path

    except Exception:

        temp_file.close()

        if os.path.exists(temp_path):
            os.remove(temp_path)

        raise


# ==========================================================
# 16. SIDEBAR
# ==========================================================

with st.sidebar:

    st.header("Refresh Material Data")

    auth_token = st.text_input(
        "Bearer Token",
        type="password",
        key="auth_token",
        help=(
            "Required only when fetching fresh data. "
            "Saved records do not require authentication."
        )
    )

    apply_filter = st.checkbox(
        "Apply Default Filter",
        value=False
    )

    batch_size = st.number_input(
        "Rows per API Call",
        min_value=100,
        max_value=100000,
        value=1000,
        step=100
    )

    max_pages = st.number_input(
        "Max Pages (0 = All)",
        min_value=0,
        max_value=100000,
        value=0,
        step=1
    )

    delay_sec = st.slider(
        "Delay Between Calls (sec)",
        min_value=0.0,
        max_value=2.0,
        value=0.2,
        step=0.1
    )

    refresh_data = st.button(
        "🔄 Refresh Materials",
        type="primary",
        use_container_width=True
    )

    st.divider()

    st.subheader("Database Information")

    st.metric(
        "Database Size",
        f"{get_database_size():.2f} MB"
    )

    st.caption(
        "Database: Shared PostgreSQL"
    )

    st.caption(
        "Source: SCEF Material Availability on Stock"
    )

    st.caption(
        "Saved records remain available without "
        "a SCEF Bearer Token."
    )


# ==========================================================
# 17. REFRESH DATABASE
# ==========================================================

if refresh_data:

    if not auth_token.strip():

        st.error(
            "Please provide a valid Bearer Token."
        )

    else:

        filters = []

        if apply_filter:

            filters = [DEFAULT_FILTER]

        headers = build_headers(auth_token)

        try:

            with st.spinner(
                "Extracting and saving SCEF material records..."
            ):

                total_saved = fetch_and_save_to_postgresql(
                    headers=headers,
                    filters=filters,
                    page_size=int(batch_size),
                    page_limit=int(max_pages),
                    delay=delay_sec
                )

            st.success(
                f"{total_saved:,} material records "
                "successfully saved to PostgreSQL."
            )

        except requests.exceptions.HTTPError as e:

            status_code = (
                e.response.status_code
                if e.response is not None
                else None
            )

            if status_code in (401, 403):

                st.error(
                    "Authentication or authorization failed. "
                    "Please check your Bearer Token."
                )

            else:

                st.error(
                    f"API request failed: {e}"
                )

        except Exception as e:

            st.error(
                f"Error refreshing material data: {e}"
            )

            st.info(
                "Previously saved database records "
                "have been preserved."
            )


# ==========================================================
# 18. DATABASE RECORD COUNT
# ==========================================================

if table_exists():

    total_records = count_database_records()

    st.success(
        f"{total_records:,} material records available "
        "in the shared PostgreSQL database."
    )

    last_refresh = get_last_refresh()

    if last_refresh:

        st.caption(
            "Last successful refresh (UTC): "
            f"{last_refresh[0]}"
        )

    # ======================================================
    # 19. SEARCH DATABASE
    # ======================================================

    st.subheader("Search Material Database")

    search_term = st.text_input(
        "Search All Columns",
        placeholder=(
            "Material number, description, plant, "
            "stock status..."
        )
    )

    # ======================================================
    # 20. FILTERED RECORD COUNT
    # ======================================================

    filtered_count = count_database_records(
        search_term
    )

    columns = get_table_columns()

    # ======================================================
    # 21. KPI METRICS
    # ======================================================

    col1, col2, col3 = st.columns(3)

    with col1:

        st.metric(
            "Total Materials",
            f"{total_records:,}"
        )

    with col2:

        st.metric(
            "Filtered Records",
            f"{filtered_count:,}"
        )

    with col3:

        st.metric(
            "Total Columns",
            len(columns) - (
                1 if "_scef_row_id" in columns else 0
            )
        )

    st.divider()

    # ======================================================
    # 22. SQL PAGINATION
    # ======================================================

    st.subheader("Material Database Records")

    total_pages = max(
        1,
        math.ceil(filtered_count / PAGE_SIZE)
    )

    page_key = "material_page"
    filter_key = "material_last_filter"

    if st.session_state.get(filter_key) != search_term:

        st.session_state[filter_key] = search_term
        st.session_state[page_key] = 1

    if page_key not in st.session_state:

        st.session_state[page_key] = 1

    if st.session_state[page_key] > total_pages:

        st.session_state[page_key] = total_pages

    page_number = st.number_input(
        "Page Number",
        min_value=1,
        max_value=total_pages,
        step=1,
        key=page_key
    )

    page_df = load_database_page(
        page_number=page_number,
        page_size=PAGE_SIZE,
        search_term=search_term
    )

    page_df = page_df.drop(
        columns=["_scef_row_id"],
        errors="ignore"
    )

    st.caption(
        f"Page {page_number:,} of {total_pages:,} | "
        f"{filtered_count:,} matching records"
    )

    st.dataframe(
        page_df,
        use_container_width=True,
        height=650,
        hide_index=True
    )

    # ======================================================
    # 23. CSV EXPORT
    # ======================================================

    st.divider()

    st.subheader("Export Material Database")

    st.caption(
        "CSV export processes the database in batches "
        "without loading all records into memory."
    )

    export_key = "material_export_path"

    if st.button(
        "Prepare Filtered CSV",
        key="prepare_material_csv"
    ):

        try:

            with st.spinner(
                "Preparing CSV export..."
            ):

                csv_path = export_database_to_csv(
                    search_term=search_term
                )

            old_path = st.session_state.get(
                export_key
            )

            if (
                old_path
                and old_path != csv_path
                and os.path.exists(old_path)
            ):

                os.remove(old_path)

            st.session_state[export_key] = csv_path

            st.session_state[
                "material_export_filter"
            ] = search_term

            st.success(
                "CSV export prepared successfully."
            )

        except Exception as e:

            st.error(
                f"CSV export failed: {e}"
            )

    csv_path = st.session_state.get(
        export_key
    )

    export_filter = st.session_state.get(
        "material_export_filter"
    )

    if (
        csv_path
        and os.path.exists(csv_path)
        and export_filter == search_term
    ):

        csv_size = os.path.getsize(
            csv_path
        )

        st.caption(
            f"Prepared CSV size: "
            f"{csv_size / (1024 * 1024):.2f} MB"
        )

        if csv_size <= 20 * 1024 * 1024:

            with open(csv_path, "rb") as csv_file:

                st.download_button(
                    "📥 Download Filtered CSV",
                    data=csv_file.read(),
                    file_name="material_overview.csv",
                    mime="text/csv",
                    use_container_width=True,
                    key="download_material_csv"
                )

        else:

            st.warning(
                "CSV exceeds the 20 MB download threshold. "
                "Use a dedicated authenticated download "
                "service for large exports."
            )

else:

    st.warning(
        "No saved material records found."
    )

    st.info(
        "Enter your Bearer Token in the sidebar "
        "and click Refresh Materials. "
        "After extraction, the records will be "
        "available in PostgreSQL."
    )
