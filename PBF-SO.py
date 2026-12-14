import pandas as pd
import streamlit as st

from sqlalchemy import create_engine, text

engine = create_engine(
    st.secrets["postgresql+psycopg2://neondb_owner:npg_GftASFzmh5o2@ep-blue-moon-bggm0wir-pooler.c-9.eu-central-1.aws.neon.tech/SCEF-DATABASE?sslmode=require&channel_binding=require""],
    pool_pre_ping=True
)

def load_scef_materials(page=1):

    query = text("""
        SELECT *
        FROM material_overview
        ORDER BY "_scef_row_id"
        LIMIT :limit OFFSET :offset
    """)

    with engine.connect() as conn:

        return pd.read_sql_query(
            query,
            conn,
            params={
                "limit": 1000,
                "offset": (page - 1) * 1000
            }
        )


def load_scef_mrp(page=1):

    query = text("""
        SELECT *
        FROM planned_orders
        ORDER BY "_scef_row_id"
        LIMIT :limit OFFSET :offset
    """)

    with engine.connect() as conn:

        return pd.read_sql_query(
            query,
            conn,
            params={
                "limit": 1000,
                "offset": (page - 1) * 1000
            }
        )


st.title("SCEF Shared Database")

dataset = st.segmented_control(
    "Select Dataset",
    ["Material Overview", "MRP Review"],
    default="Material Overview"
)

page = st.number_input(
    "Page",
    min_value=1,
    value=1
)

if dataset == "Material Overview":

    df = load_scef_materials(page)

else:

    df = load_scef_mrp(page)

st.dataframe(
    df,
    use_container_width=True,
    hide_index=True
)
