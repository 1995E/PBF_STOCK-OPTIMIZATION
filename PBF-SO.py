import streamlit as st
import pandas as pd
import requests
import sqlite3
import json
import io
import os
import re

from datetime import datetime
from pathlib import Path

# ============================================================
# 1. STREAMLIT CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Material Price Dashboard",
    page_icon="📦",
    layout="wide"
)

st.title("📦 Material Price Dashboard")

st.caption(
    "Material Price, Stock Quantity and Inventory Valuation"
)

# ============================================================
# 2. API CONFIGURATION
# ============================================================

API_ENDPOINT = (
    "https://azrpscefappgwweb.scef.iasp.tgscloud.net"
    "/api/v1/material/material-price"
)

DATABASE = "material_price.db"
TABLE_NAME = "material_price"

# Expected API fields

DISPLAY_COLUMNS = {
    "materialNumber": "Material Number",
    "plantId": "Plant",
    "valueArea": "Company Code",
    "valuationType": "Valuation Type",
    "articleCost": "Price (USD)",
    "totalValue": "Stock Value (USD)",
    "totalStockQty": "Stock Quantity",
    "priceController": "Price Controller"
}

# ============================================================
# 3. STREAMLIT SECRETS
# ============================================================

def get_secret(name, default=""):

    try:
        return st.secrets.get(name, default)

    except Exception:
        return default


DEFAULT_TOKEN = get_secret("API_TOKEN", "")
DEFAULT_COOKIE = get_secret("API_COOKIE", "")

# ============================================================
# 4. DATABASE CONNECTION
# ============================================================

def get_connection():

    conn = sqlite3.connect(
        DATABASE,
        timeout=30,
        check_same_thread=False
    )

    conn.execute("PRAGMA busy_timeout = 30000")

    return conn


# ============================================================
# 5. DATABASE INITIALIZATION
# ============================================================

def initialize_database():

    """
    Create the database table if it does not exist.

    This prevents errors when the application starts
    for the first time.
    """

    try:

        with get_connection() as conn:

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS material_price (

                    material_number TEXT NOT NULL,
                    plant TEXT NOT NULL,
                    company_code TEXT,
                    valuation_type TEXT NOT NULL,

                    price_usd REAL,
                    stock_value_usd REAL,
                    stock_quantity REAL,

                    price_controller TEXT,
                    retrieved_at TEXT,

                    PRIMARY KEY (
                        material_number,
                        plant,
                        valuation_type
                    )
                )
                """
            )

            conn.commit()

        return True

    except sqlite3.Error as e:

        st.warning(
            "Database initialization failed. "
            f"Details: {e}"
        )

        return False


# ============================================================
# 6. DATABASE SCHEMA VALIDATION
# ============================================================

def validate_database_schema():

    """
    Check whether the existing SQLite table has
    the expected columns.

    If an older version of the application created
    a different table structure, preserve that table
    under a backup name and create the new schema.
    """

    expected_columns = {
        "material_number",
        "plant",
        "company_code",
        "valuation_type",
        "price_usd",
        "stock_value_usd",
        "stock_quantity",
        "price_controller",
        "retrieved_at"
    }

    try:

        with get_connection() as conn:

            cursor = conn.execute(
                "PRAGMA table_info(material_price)"
            )

            existing_columns = {
                row[1]
                for row in cursor.fetchall()
            }

            if not existing_columns:

                return initialize_database()

            if not expected_columns.issubset(
                existing_columns
            ):

                backup_name = (
                    "material_price_backup_"
                    + datetime.now().strftime(
                        "%Y%m%d_%H%M%S_%f"
                    )
                )

                conn.execute(
                    f'ALTER TABLE "{TABLE_NAME}" '
                    f'RENAME TO "{backup_name}"'
                )

                conn.commit()

                st.warning(
                    "An older database schema was detected. "
                    f"The original table was preserved as "
                    f"'{backup_name}'. "
                    "A new compatible table will be created."
                )

                return initialize_database()

        return True

    except sqlite3.Error as e:

        st.warning(
            f"Database schema validation failed: {e}"
        )

        return False


# ============================================================
# 7. LOAD DATA FROM DATABASE
# ============================================================

def load_data():

    """
    Safely load material-price records.

    If the table is missing or incompatible,
    return an empty DataFrame instead of crashing.
    """

    try:

        with get_connection() as conn:

            cursor = conn.execute(
                """
                SELECT
                    material_number,
                    plant,
                    company_code,
                    valuation_type,
                    price_usd,
                    stock_value_usd,
                    stock_quantity,
                    price_controller,
                    retrieved_at
                FROM material_price
                """
            )

            rows = cursor.fetchall()

            columns = [
                description[0]
                for description in cursor.description
            ]

        if not rows:
            return pd.DataFrame()

        df = pd.DataFrame(
            rows,
            columns=columns
        )

        df = df.rename(
            columns={
                "material_number": "Material Number",
                "plant": "Plant",
                "company_code": "Company Code",
                "valuation_type": "Valuation Type",
                "price_usd": "Price (USD)",
                "stock_value_usd": "Stock Value (USD)",
                "stock_quantity": "Stock Quantity",
                "price_controller": "Price Controller",
                "retrieved_at": "Retrieved At"
            }
        )

        return df

    except (sqlite3.Error, pd.errors.DatabaseError) as e:

        st.warning(
            "Unable to load previously stored material data. "
            f"Database details: {e}"
        )

        return pd.DataFrame()


# ============================================================
# 8. SAVE DATA TO DATABASE
# ============================================================

def save_data(df):

    """
    Insert or update material-price records.

    Existing material/plant/valuation combinations
    are updated instead of duplicated.
    """

    if df is None or df.empty:
        return 0

    records = []

    for _, row in df.iterrows():

        material = str(
            row.get("Material Number", "")
        ).strip()

        plant = str(
            row.get("Plant", "")
        ).strip()

        valuation = row.get(
            "Valuation Type", ""
        )

        if pd.isna(valuation):
            valuation = ""

        valuation = str(valuation).strip()

        if not material or not plant:
            continue

        def safe_float(value):

            if pd.isna(value):
                return None

            try:
                return float(value)
            except (TypeError, ValueError):
                return None

        def safe_text(value):

            if pd.isna(value):
                return None

            return str(value)

        records.append(
            (
                material,
                plant,
                safe_text(
                    row.get("Company Code")
                ),
                valuation,
                safe_float(
                    row.get("Price (USD)")
                ),
                safe_float(
                    row.get("Stock Value (USD)")
                ),
                safe_float(
                    row.get("Stock Quantity")
                ),
                safe_text(
                    row.get("Price Controller")
                ),
                safe_text(
                    row.get("Retrieved At")
                )
            )
        )

    if not records:
        return 0

    with get_connection() as conn:

        conn.executemany
