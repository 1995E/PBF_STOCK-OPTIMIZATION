import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import numpy as np
import io
import re

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError


# ============================================================
# 1. PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="PBF STOCK ANALYSE TOOL",
    layout="wide",
    initial_sidebar_state="expanded"
)


# ============================================================
# 2. CONSTANTS
# ============================================================

PLANTS = [
    "All",
    "GIRASSOL",
    "DALIA",
    "PAZFLOR",
    "CLOV"
]

NAVIGATION_TABS = [
    "STOCK OVERVIEW",
    "SCRAP OVERVIEW",
    "PROJECT IMPACT",
    "LOREPSUM 3",
    "LOREPSUM 4"
]

FASD_ORDER = [
    "Fast",
    "Active",
    "Slow",
    "Dead"
]

FASD_COLORS = {
    "Fast": "#0CC151",
    "Active": "#112A9D",
    "Slow": "#E86F2D",
    "Dead": "#A91F1C"
}

PLANT_COLORS = {
    "GIRASSOL": "#dbb127",
    "DALIA": "#32a889",
    "PAZFLOR": "#2769db",
    "CLOV": "#a527db"
}

SCRAP_COLORS = {
    "Dead": "#A91F1C",
    "Slow": "#E86F2D"
}

REQUESTED_COLUMNS = [
    "Material n°",
    "Material description",
    "Material discipline",
    "Plant code",
    "Plant",
    "Storage bin",
    "FASD",
    "Blocking status",
    "Gest",
    "MRP Type",
    "Stock qty",
    "Blocked Stock Qty",
    "Safety",
    "Min",
    "Max",
    "Unit price"
]


# ============================================================
# 3. POSTGRESQL CONNECTION
# ============================================================

@st.cache_resource(show_spinner=False)
def get_engine(database_url):

    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=5,
        max_overflow=5,
        connect_args={
            "connect_timeout": 15
        }
    )


def validate_table_name(table_name):

    """
    Allow schema-qualified PostgreSQL table names.

    Examples:
        public.material_overview_per_plant
        material_overview_per_price

    Reject unsafe
