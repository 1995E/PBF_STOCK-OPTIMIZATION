import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import numpy as np
import io
import re
import html

from sqlalchemy import (
    create_engine,
    inspect,
    text,
    MetaData,
    Table,
    select
)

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

TABS = [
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
# 3. DATABASE CONNECTION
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


# ============================================================
# 4. DISCOVER POSTGRESQL TABLES AND VIEWS
# ============================================================

@st.cache_data(
    ttl=600,
    show_spinner=False
)
def discover_database_objects(database_url):

    engine = get_engine(database_url)

    inspector = inspect(engine)

    objects = []

    schemas = inspector.get_schema_names()

    excluded_schemas = {
        "information_schema",
        "pg_catalog"
    }

    for schema in schemas:

        if schema in excluded_schemas:
            continue

        if schema.startswith("pg_toast"):
            continue

        if schema.startswith("pg_temp"):
            continue

        try:

            tables = inspector.get_table_names(
                schema=schema
            )

            views = inspector.get_view_names(
                schema=schema
            )

            try:
                materialized_views = (
                    inspector.get_materialized_view_names(
                        schema=schema
                    )
                )
            except Exception:
                materialized_views = []

            for table in tables:

                objects.append({
                    "schema": schema,
                    "name": table,
                    "type": "TABLE",
                    "full_name": f"{schema}.{table}"
                })

            for view in views:

                objects.append({
                    "schema": schema,
                    "name": view,
                    "type": "VIEW",
                    "full_name": f"{schema}.{view}"
                })

            for view in materialized_views:

                objects.append({
                    "schema": schema,
                    "name": view,
                    "type": "MATERIALIZED VIEW",
                    "full_name": f"{schema}.{view}"
                })

        except SQLAlchemyError:
            continue

    objects_df = pd.DataFrame(
        objects,
        columns=[
            "schema",
            "name",
            "type",
            "full_name"
        ]
    )

    if not objects_df.empty:

        objects_df = (
            objects_df
            .drop_duplicates(
                subset=["full_name"]
            )
            .sort_values(
                "full_name"
            )
            .reset_index(drop=True)
        )

    return objects_df


# ============================================================
# 5. SUGGEST DATABASE TABLES
# ============================================================

def suggest_table(
    available_tables,
    keywords,
    preferred_table=None
):

    if not available_tables:
        return None

    if preferred_table:

        for table in available_tables:

            if table.lower() == preferred_table.lower():
                return table

    best_table = None
    best_score = 0

    for table in available_tables:

        normalized = table.lower()

        score = sum(
            1
            for keyword in keywords
            if keyword.lower() in normalized
        )

        if score > best_score:

            best_score = score
            best_table = table

    if best_score == 0:
        return None

    return best_table


# ============================================================
# 6. LOAD SELECTED POSTGRESQL TABLE
# ============================================================

@st.cache_data(
    ttl=600,
    show_spinner=False
)
def load_database_table(
    database_url,
    schema,
    table_name
):

    engine = get_engine(database_url)

    metadata = MetaData()

    # SQLAlchemy safely quotes PostgreSQL identifiers.
    # This supports spaces, uppercase names and special
    # characters in actual database table names.

    table = Table(
        table_name,
        metadata,
        schema=schema,
        autoload_with=engine
    )

    query = select(table)

    with engine.connect() as connection:

        dataframe = pd.read_sql_query(
            query,
            connection
        )

    return dataframe


# ============================================================
# 7. STANDARDIZE COLUMN NAMES
# ============================================================

def normalize_column_name(column):

    return re.sub(
        r"[^a-z0-9]",
        "",
        str(column).strip().lower()
    )


COLUMN_ALIASES = {

    "Material n°": [
        "Material n°",
        "Material Number",
        "Material No",
        "Material",
        "materialNumber",
        "material_number"
    ],

    "Material description": [
        "Material description",
        "materialDescription",
        "material_description"
    ],

    "Material discipline": [
        "Material discipline",
        "materialDiscipline",
        "material_discipline"
    ],

    "Plant code": [
        "Plant code",
        "plantCode",
        "plant_code"
    ],

    "Plant": [
        "Plant",
        "plant",
        "plantName",
        "plant_name"
    ],

    "Storage bin": [
        "Storage bin",
        "storageBin",
        "storage_bin"
    ],

    "FASD": [
        "FASD",
        "fasd",
        "fasdStatus",
        "fasd_status"
    ],

    "Blocking status": [
        "Blocking status",
        "blockingStatus",
        "blocking_status"
    ],

    "Gest": [
        "Gest",
        "gest"
    ],

    "MRP Type": [
        "MRP Type",
        "mrpType",
        "mrp_type"
    ],

    "Stock qty": [
        "Stock qty",
        "stockQty",
        "stock_qty",
        "stockQuantity",
        "stock_quantity"
    ],

    "Blocked Stock Qty": [
        "Blocked Stock Qty",
        "blockedStockQty",
        "blocked_stock_qty"
    ],

    "Safety": [
        "Safety",
        "safetyStock",
        "safety_stock"
    ],

    "Min": [
        "Min",
        "minimumStock",
        "minimum_stock"
    ],

    "Max": [
        "Max",
        "maximumStock",
        "maximum_stock"
    ],

    "Unit price": [
        "Unit price",
        "unitPrice",
        "unit_price"
    ],

    "Valuation Type": [
        "Valuation Type",
        "valuationType",
        "valuation_type"
    ],

    "Item Price": [
        "Item Price",
        "itemPrice",
        "item_price"
    ]
}


def standardize_columns(dataframe):

    dataframe = dataframe.copy()

    existing = {
        normalize_column_name(column): column
        for column in dataframe.columns
    }

    rename_map = {}

    for standard_name, aliases in COLUMN_ALIASES.items():

        if standard_name in dataframe.columns:
            continue

        for alias in aliases:

            normalized = normalize_column_name(alias)

            if normalized in existing:

                original_column = existing[normalized]

                if original_column not in rename_map:

                    rename_map[original_column] = standard_name

                break

    return dataframe.rename(
        columns=rename_map
    )


# ============================================================
# 8. MATERIAL NUMBER NORMALIZATION
# ============================================================

def normalize_material_numbers(series):

    return (
        series.astype("string")
        .str.strip()
        .str.replace(
            r"\.0$",
            "",
            regex=True
        )
    )


# ============================================================
# 9. NUMERIC CONVERSION
# ============================================================

def convert_numeric(series):

    if pd.api.types.is_numeric_dtype(series):

        return pd.to_numeric(
            series,
            errors="coerce"
        )

    values = (
        series.astype("string")
        .str.strip()
        .str.replace(
            r"[$€£\s]",
            "",
            regex=True
        )
        .str.replace(
            ",",
            "",
            regex=False
        )
    )

    return pd.to_numeric(
        values,
        errors="coerce"
    )


# ============================================================
# 10. PREPARE STOCK DATA
# ============================================================

@st.cache_data(
    ttl=600,
    show_spinner=False
)
def prepare_stock_data(
    materials_df,
    prices_df
):

    materials_df = standardize_columns(
        materials_df
    )

    prices_df = standardize_columns(
        prices_df
    )

    required_materials = [
        "Material n°",
        "Plant",
        "MRP Type",
        "Stock qty",
        "FASD",
        "Gest",
        "Material discipline"
    ]

    required_prices = [
        "Material n°",
        "Valuation Type",
        "Item Price"
    ]

    missing_materials = [
        column
        for column in required_materials
        if column not in materials_df.columns
    ]

    missing_prices = [
        column
        for column in required_prices
        if column not in prices_df.columns
    ]

    if missing_materials:

        raise ValueError(
            "Material table is missing: "
            + ", ".join(missing_materials)
        )

    if missing_prices:

        raise ValueError(
            "Price table is missing: "
            + ", ".join(missing_prices)
        )

    # --------------------------------------------------------
    # Normalize material identifiers
    # --------------------------------------------------------

    materials_df["Material n°"] = (
        normalize_material_numbers(
            materials_df["Material n°"]
        )
    )

    prices_df["Material n°"] = (
        normalize_material_numbers(
            prices_df["Material n°"]
        )
    )

    materials_df = materials_df[
        materials_df["Material n°"].notna()
        & materials_df["Material n°"].ne("")
    ].copy()

    prices_df = prices_df[
        prices_df["Material n°"].notna()
        & prices_df["Material n°"].ne("")
    ].copy()

    # --------------------------------------------------------
    # Convert numeric columns
    # --------------------------------------------------------

    materials_df["Stock qty"] = (
        convert_numeric(
            materials_df["Stock qty"]
        )
    )

    prices_df["Item Price"] = (
        convert_numeric(
            prices_df["Item Price"]
        )
    )

    # --------------------------------------------------------
    # BLOC-17 valuation
    # --------------------------------------------------------

    filtered_prices = prices_df[
        prices_df["Valuation Type"]
        .astype("string")
        .str.strip()
        .str.upper()
        .eq("BLOC-17")
    ].copy()

    material_prices = (
        filtered_prices
        .groupby("Material n°")["Item Price"]
        .mean()
    )

    materials_df["Unit price"] = (
        materials_df["Material n°"]
        .map(material_prices)
    )

    # --------------------------------------------------------
    # Select requested columns
    # --------------------------------------------------------

    existing_columns = [
        column
        for column in REQUESTED_COLUMNS
        if column in materials_df.columns
    ]

    df = materials_df[
        existing_columns
    ].copy()

    # --------------------------------------------------------
    # Normalize plant names
    # --------------------------------------------------------

    df["Plant"] = (
        df["Plant"]
        .astype("string")
        .str.strip()
        .str.upper()
    )

    df = df[
        df["Plant"] != "GENERAL DIVISION"
    ].copy()

    # --------------------------------------------------------
    # Normalize MRP
    # --------------------------------------------------------

    df["MRP Type"] = (
        df["MRP Type"]
        .astype("string")
        .str.strip()
        .str.upper()
    )

    # --------------------------------------------------------
    # Normalize FASD
    # --------------------------------------------------------

    df["FASD"] = (
        df["FASD"]
        .astype("string")
        .str.strip()
    )

    fasd_mapping = {
        "never been consumed": "Dead",
        "fast": "Fast",
        "active": "Active",
        "slow": "Slow",
        "dead": "Dead"
    }

    df["FASD"] = (
        df["FASD"]
        .str.lower()
        .map(fasd_mapping)
        .fillna(df["FASD"])
    )

    # --------------------------------------------------------
    # Gest classification
    # --------------------------------------------------------

    df["Gest_2L"] = (
        df["Gest"]
        .astype("string")
        .str.strip()
        .str.upper()
        .str[:2]
    )

    # --------------------------------------------------------
    # Numeric columns
    # --------------------------------------------------------

    for column in [
        "Stock qty",
        "Blocked Stock Qty",
        "Safety",
        "Min",
        "Max",
        "Unit price"
    ]:

        if column in df.columns:

            df[column] = convert_numeric(
                df[column]
            )

    # --------------------------------------------------------
    # Stock valuation
    # --------------------------------------------------------

    df["Stock Value"] = (
        df["Stock qty"].fillna(0)
        * df["Unit price"].fillna(0)
    )

    # --------------------------------------------------------
    # PD/V1 stock materials
    # --------------------------------------------------------

    full_pd_v1_df = df[
        df["MRP Type"].isin(
            ["PD", "V1"]
        )
    ].copy()

    stock_greater_zero = full_pd_v1_df[
        full_pd_v1_df["Stock qty"] > 0
    ].copy()

    return (
        df,
        full_pd_v1_df,
        stock_greater_zero
    )


# ============================================================
# 11. CHART STYLING
# ============================================================

def style_chart(
    fig,
    title,
    height=450
):

    fig.update_layout(

        title=dict(
            text=f"<b>{title}</b>",
            font=dict(
                size=14,
                color="#1F2937"
            ),
            automargin=True,
            y=0.95
        ),

        plot_bgcolor="rgba(0,0,0,0)",

        paper_bgcolor="rgba(0,0,0,0)",

        margin=dict(
            t=60,
            b=50,
            l=10,
            r=10
        ),

        height=height
    )

    return fig


# ============================================================
# 12. KPI CARDS
# ============================================================

def render_kpi(
    title,
    value,
    color="#474747",
    border="left"
):

    st.markdown(
        f"""
        <div style="
            background-color:#ffffff;
            padding:5px 25px;
            border-radius:8px;
            border-{border}:10px solid {color};
            box-shadow:0 1px 3px rgba(0,0,0,0.1);
            margin-bottom:15px;
        ">
            <div style="
                font-size:0.85rem;
                color:#4B5563;
                font-weight:bold;
                text-transform:uppercase;
                letter-spacing:0.5px;
            ">
                {title}
            </div>

            <div style="
                font-size:1.8rem;
                color:{color};
                font-weight:bold;
            ">
                ${value / 1e6:,.2f}M
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )


# ============================================================
# 13. ORIGINAL PLANT SELECTOR
# ============================================================

plant = st.segmented_control(
    "Select plant",
    PLANTS,
    default="All"
)


# ============================================================
# 14. ORIGINAL NAVIGATION TABS
# ============================================================

active_tab = st.segmented_control(
    "Navigation Tabs",
    TABS,
    default="STOCK OVERVIEW"
)


# ============================================================
# 15. DATABASE CONFIGURATION
# ============================================================

database_url = st.secrets.get(
    "DATABASE_URL",
    ""
)

if not database_url:

    st.error(
        "DATABASE_URL is missing from Streamlit Secrets."
    )

    st.stop()


# ============================================================
# 16. DISCOVER AVAILABLE DATABASE OBJECTS
# ============================================================

try:

    objects_df = discover_database_objects(
        database_url
    )

except Exception as error:

    st.error(
        "Unable to connect to PostgreSQL or discover "
        f"database tables: {error}"
    )

    st.stop()


if objects_df.empty:

    st.error(
        "No accessible PostgreSQL tables or views were found."
    )

    st.info(
        "Check that DATABASE_URL points to the correct "
        "database and that the database user has "
        "permission to access the required schemas."
    )

    st.stop()


available_tables = (
    objects_df["full_name"].tolist()
)


# ============================================================
# 17. AUTOMATIC TABLE SUGGESTIONS
# ============================================================

default_materials = st.secrets.get(
    "MATERIALS_TABLE",
    ""
)

default_prices = st.secrets.get(
    "PRICES_TABLE",
    ""
)

suggested_materials = suggest_table(

    available_tables,

    [
        "material",
        "plant"
    ],

    preferred_table=default_materials
)

suggested_prices = suggest_table(

    available_tables,

    [
        "material",
        "price"
    ],

    preferred_table=default_prices
)


# ============================================================
# 18. SIDEBAR
# ============================================================

with st.sidebar:

    st.header(
        "Data Source Configuration"
    )

    st.success(
        "PostgreSQL Database Mode"
    )

    st.caption(
        "Select existing PostgreSQL tables or views."
    )

    material_options = (
        ["Select a table"]
        + available_tables
    )

    material_index = (
        material_options.index(suggested_materials)
        if suggested_materials in material_options
        else 0
    )

    materials_table = st.selectbox(

        "Material Overview per Plant Table",

        options=material_options,

        index=material_index,

        key="materials_table_selector"
    )

    price_options = (
        ["Select a table"]
        + available_tables
    )

    price_index = (
        price_options.index(suggested_prices)
        if suggested_prices in price_options
        else 0
    )

    prices_table = st.selectbox(

        "Material Overview per Price Table",

        options=price_options,

        index=price_index,

        key="prices_table_selector"
    )

    if st.button(
        "Refresh Database",
        use_container_width=True
    ):

        st.cache_data.clear()

        st.rerun()

    st.markdown("---")

    with st.expander(
        "Database Information",
        expanded=False
    ):

        st.write(
            "Available tables and views:"
        )

        st.dataframe(
            objects_df,
            use_container_width=True,
            hide_index=True
        )

    uploaded_bom = None

    if active_tab == "PROJECT IMPACT":

        uploaded_bom = st.file_uploader(
            "Impacted BOM (Excel)",
            type=["xlsx"]
        )

    st.markdown("---")

    st.caption(
        "Data retrieved directly from PostgreSQL."
    )


# ============================================================
# 19. VALIDATE TABLE SELECTION
# ============================================================

if (
    materials_table == "Select a table"
    or prices_table == "Select a table"
):

    st.info(
        "Select the Material Overview per Plant and "
        "Material Overview per Price tables in the sidebar."
    )

    st.stop()


# ============================================================
# 20. RESOLVE SELECTED TABLES
# ============================================================

materials_object = objects_df[
    objects_df["full_name"] == materials_table
]

prices_object = objects_df[
    objects_df["full_name"] == prices_table
]

if materials_object.empty or prices_object.empty:

    st.error(
        "One or more selected PostgreSQL tables "
        "could not be resolved."
    )

    st.stop()


materials_schema = materials_object.iloc[0]["schema"]
materials_name = materials_object.iloc[0]["name"]

prices_schema = prices_object.iloc[0]["schema"]
prices_name = prices_object.iloc[0]["name"]


# ============================================================
# 21. LOAD DATA FROM POSTGRESQL
# ============================================================

try:

    with st.spinner(
        "Loading stock information from PostgreSQL..."
    ):

        removed_materials_df = load_database_table(
            database_url,
            materials_schema,
            materials_name
        )

        unit_price_df = load_database_table(
            database_url,
            prices_schema,
            prices_name
        )

        df, full_pd_v1_df, stock_greater_zero = (
            prepare_stock_data(
                removed_materials_df,
                unit_price_df
            )
        )

except ValueError as error:

    st.error(
        f"Database column configuration error: {error}"
    )

    with st.expander(
        "Inspect selected database columns",
        expanded=True
    ):

        st.write("Material table columns:")

        st.write(
            removed_materials_df.columns.tolist()
            if "removed_materials_df" in locals()
            else "Not loaded"
        )

        st.write("Price table columns:")

        st.write(
            unit_price_df.columns.tolist()
            if "unit_price_df" in locals()
            else "Not loaded"
        )

    st.stop()

except Exception as error:

    st.error(
        f"Unable to load PostgreSQL data: {error}"
    )

    st.stop()


# ============================================================
# 22. APPLY PLANT FILTER
# ============================================================

if plant != "All":

    chart_df = df[
        df["Plant"] == plant
    ].copy()

    filtered_stock = stock_greater_zero[
        stock_greater_zero["Plant"] == plant
    ].copy()

else:

    chart_df = df.copy()

    filtered_stock = stock_greater_zero.copy()


# ============================================================
# 23. MATERIAL BREAKDOWN CALCULATIONS
# ============================================================

Total_removed_materials = (
    chart_df["Material n°"].nunique()
)

pd_v1_df = chart_df[
    chart_df["MRP Type"].isin(
        ["PD", "V1"]
    )
].copy()

pd_v1_unique_materials = (
    pd_v1_df.drop_duplicates(
        subset=["Material n°"]
    )
)

cnt_pd_v1 = (
    pd_v1_unique_materials["Material n°"]
    .nunique()
)

cnt_nd = max(
    0,
    Total_removed_materials - cnt_pd_v1
)

gest_counts = (
    pd_v1_unique_materials["Gest_2L"]
    .value_counts()
)

sum_se = int(
    gest_counts.get("SE", 0)
)

sum_su = int(
    gest_counts.get("SU", 0)
)

sum_mm = int(
    gest_counts.get("MM", 0)
)

val_se = pd_v1_df.loc[
    pd_v1_df["Gest_2L"] == "SE",
    "Stock Value"
].sum()

val_su = pd_v1_df.loc[
    pd_v1_df["Gest_2L"] == "SU",
    "Stock Value"
].sum()

val_mm = pd_v1_df.loc[
    pd_v1_df["Gest_2L"] == "MM",
    "Stock Value"
].sum()


# ============================================================
# 24. STOCK OVERVIEW
# ============================================================

if active_tab == "STOCK OVERVIEW":

    plant_stock_df = (
        stock_greater_zero
        .groupby(
            "Plant",
            as_index=False
        )["Stock Value"]
        .sum()
        .sort_values(
            "Stock Value",
            ascending=False
        )
    )

    total_plant_val = (
        plant_stock_df["Stock Value"].sum()
    )

    # --------------------------------------------------------
    # TOTAL STOCK KPI
    # --------------------------------------------------------

    render_kpi(
        "TOTAL STOCK",
        total_plant_val,
        "#474747",
        border="top"
    )

    st.markdown("---")

    # --------------------------------------------------------
    # CHART TOGGLES
    # --------------------------------------------------------

    col_toggle1, col_toggle2, col_toggle3 = (
        st.columns([1, 1, 1])
    )

    with col_toggle1:

        chart_mode_plant = st.toggle(
            "Show Donut Chart (Plant)",
            value=False,
            key="toggle_plant"
        )

    with col_toggle2:

        chart_mode_fasd = st.toggle(
            "Show Donut Chart (FASD)",
            value=False,
            key="toggle_fasd"
        )

    with col_toggle3:

        show_discipline_chart = st.toggle(
            "Show FASD Stock Value by Discipline",
            value=False,
            key="toggle_col3_view"
        )

    st.markdown("---")

    col1, col2, col3 = st.columns(
        [1, 1, 1],
        gap="small"
    )

    # ========================================================
    # CHART 1 - STOCK VALUE BY PLANT
    # ========================================================

    with col1:

        sorted_plants = (
            plant_stock_df["Plant"].tolist()
        )

        if chart_mode_plant:

            fig_plant = px.pie(

                plant_stock_df,

                values="Stock Value",

                names="Plant",

                hole=0.5,

                color="Plant",

                color_discrete_map=PLANT_COLORS
            )

            fig_plant.update_traces(
                textposition="inside",
                textinfo="percent"
            )

            fig_plant.update_layout(

                annotations=[
                    dict(
                        text=(
                            "<b>Total</b><br>"
                            f"${total_plant_val / 1e6:.2f}M"
                        ),
                        x=0.5,
                        y=0.5,
                        font_size=18,
                        showarrow=False,
                        font_color="#007EFF"
                    )
                ],

                showlegend=True,

                legend=dict(
                    orientation="h",
                    y=-0.2,
                    xanchor="center",
                    x=0.5
                )
            )

            fig_plant = style_chart(
                fig_plant,
                "Stock Value distribution by Plant"
            )

        else:

            fig_plant = px.bar(

                plant_stock_df,

                x="Plant",

                y="Stock Value",

                text="Stock Value",

                color_discrete_sequence=[
                    "#474747"
                ]
            )

            fig_plant.update_traces(

                texttemplate="$%{text:,.2s}",

                textposition="outside",

                textfont=dict(
                    size=12,
                    color="#000000"
                )
            )

            fig_plant.update_layout(

                xaxis_title="Plant",

                yaxis_title="Stock Value",

                xaxis=dict(
                    showgrid=False,
                    automargin=True,
                    categoryorder="array",
                    categoryarray=sorted_plants
                ),

                yaxis=dict(
                    tickformat="$.2s",
                    automargin=True
                )
            )

            fig_plant = style_chart(
                fig_plant,
                "Stock Value by Plant"
            )

        st.plotly_chart(
            fig_plant,
            use_container_width=True
        )

    # ========================================================
    # CHART 2 - FASD STOCK VALUE
    # ========================================================

    with col2:

        fasd_source = filtered_stock[
            filtered_stock["FASD"].isin(
                FASD_ORDER
            )
        ].copy()

        fasd_stock_df = (
            fasd_source
            .groupby(
                "FASD",
                as_index=False
            )["Stock Value"]
            .sum()
        )

        fasd_stock_df["FASD"] = (
            pd.Categorical(
                fasd_stock_df["FASD"],
                categories=FASD_ORDER,
                ordered=True
            )
        )

        fasd_stock_df = (
            fasd_stock_df.sort_values(
                "FASD"
            )
        )

        total_fasd_val = (
            fasd_stock_df["Stock Value"].sum()
        )

        plant_label = (
            plant
            if plant != "All"
            else "All Plants"
        )

        if chart_mode_fasd:

            fig_fasd = px.pie(

                fasd_stock_df,

                values="Stock Value",

                names="FASD",

                hole=0.5,

                color="FASD",

                color_discrete_map=FASD_COLORS,

                category_orders={
                    "FASD": FASD_ORDER
                }
            )

            fig_fasd.update_traces(
                textposition="inside",
                textinfo="percent+label"
            )

            fig_fasd.update_layout(

                annotations=[
                    dict(
                        text=(
                            "<b>Total</b><br>"
                            f"${total_fasd_val / 1e6:.2f}M"
                        ),
                        x=0.5,
                        y=0.5,
                        font_size=20,
                        showarrow=False,
                        font_color="#007EFF"
                    )
                ],

                legend=dict(
                    orientation="h",
                    y=-0.2,
                    xanchor="center",
                    x=0.5
                )
            )

            fig_fasd = style_chart(
                fig_fasd,
                f"FASD Status Distribution {plant_label}"
            )

        else:

            fig_fasd = px.bar(

                fasd_stock_df,

                x="Stock Value",

                y="FASD",

                text="Stock Value",

                orientation="h",

                color="FASD",

                color_discrete_map=FASD_COLORS,

                category_orders={
                    "FASD": FASD_ORDER
                }
            )

            fig_fasd.update_traces(

                texttemplate="$%{text:,.2s}",

                textposition="auto"
            )

            fig_fasd.update_layout(

                xaxis_title="Stock Value",

                yaxis_title="FASD Status",

                xaxis=dict(
                    showgrid=True,
                    gridcolor="rgba(235,235,235,1)",
                    tickformat="$.2s"
                ),

                yaxis=dict(
                    categoryorder="array",
                    categoryarray=[
                        "Dead",
                        "Slow",
                        "Active",
                        "Fast"
                    ]
                )
            )

            fig_fasd = style_chart(
                fig_fasd,
                f"FASD Status {plant_label}"
            )

        st.plotly_chart(
            fig_fasd,
            use_container_width=True
        )

    # ========================================================
    # CHART 3 - DISCIPLINE OR MATERIAL FLOW
    # ========================================================

    with col3:

        if show_discipline_chart:

            col3_df = (
                filtered_stock.dropna(
                    subset=[
                        "FASD",
                        "Material discipline"
                    ]
                ).copy()
            )

            col3_df = col3_df[
                col3_df["FASD"].isin(
                    FASD_ORDER
                )
            ]

            discipline_totals = (
                col3_df
                .groupby(
                    "Material discipline"
                )["Stock Value"]
                .sum()
                .sort_values(
                    ascending=False
                )
            )

            ordered_disciplines = (
                discipline_totals.index.tolist()
            )

            col3_grouped = (
                col3_df
                .groupby(
                    [
                        "Material discipline",
                        "FASD"
                    ],
                    as_index=False
                )["Stock Value"]
                .sum()
            )

            col3_grouped = col3_grouped[
                col3_grouped["Stock Value"] > 0
            ]

            fig_disp = px.bar(

                col3_grouped,

                x="Material discipline",

                y="Stock Value",

                text="Stock Value",

                color="FASD",

                barmode="stack",

                color_discrete_map=FASD_COLORS,

                category_orders={
                    "FASD": FASD_ORDER,
                    "Material discipline": ordered_disciplines
                }
            )

            fig_disp.update_traces(

                texttemplate="$%{text:,.2s}",

                textposition="inside",

                insidetextanchor="middle"
            )

            fig_disp.update_layout(

                xaxis_title="Material Discipline",

                yaxis_title="Stock Value",

                legend_title="FASD Status",

                xaxis=dict(
                    showgrid=False,
                    tickangle=-45,
                    automargin=True
                ),

                yaxis=dict(
                    gridcolor="rgba(235,235,235,1)",
                    automargin=True
                ),

                legend=dict(
                    orientation="v",
                    yanchor="top",
                    y=1,
                    xanchor="right",
                    x=1
                )
            )

            fig_disp = style_chart(
                fig_disp,
                f"FASD Stock Value per Discipline {plant_label}"
            )

            st.plotly_chart(
                fig_disp,
                use_container_width=True
            )

        else:

            # ------------------------------------------------
            # ORIGINAL GRAPHVIZ MATERIAL BREAKDOWN
            # ------------------------------------------------

            st.markdown(
                """
                <div style="
                    padding-top:13px;
                    padding-bottom:22px;
                    font-family:sans-serif;
                    font-size:15px;
                    font-weight:bold;
                    color:#1F2937;
                ">
                    Material Breakdown Flow
                </div>
                """,
                unsafe_allow_html=True
            )

            dot_code = f"""
            digraph G {{

                graph [
                    rankdir=LR,
                    size="8,5",
                    bgcolor="transparent",
                    splines=ortho,
                    nodesep=0.4,
                    ranksep=0.6
                ];

                node [
                    shape=box,
                    style="filled, rounded",
                    color="#D1D5DB",
                    fillcolor="#F9FAFB",
                    fontname="Arial",
                    fontsize=15,
                    fontcolor="#1F2937",
                    penwidth=1.5,
                    width=2.5,
                    height=0.8,
                    fixedsize=true
                ];

                edge [
                    color="#000000",
                    penwidth=1.5,
                    arrowsize=0.8
                ];

                Total [
                    label="Materials in {plant} plant\\n{Total_removed_materials}",
                    fillcolor="#474747",
                    color="#474747",
                    fontcolor="#FFFFFF"
                ];

                PD_V1 [
                    label="Stock materials\\n{cnt_pd_v1}",
                    fillcolor="#ECFDF5",
                    color="#10B981",
                    fontcolor="#065F46"
                ];

                ND [
                    label="Non-stocked materials\\n{cnt_nd}",
                    fillcolor="#FFFBEB",
                    color="#F59E0B",
                    fontcolor="#92400E"
                ];

                SE [
                    label="SE: {sum_se}\\nStock value: ${val_se:,.2f}",
                    fillcolor="#FDF2F8",
                    color="#EC4899",
                    fontcolor="#9D174D"
                ];

                SU [
                    label="SU: {sum_su}\\nStock value: ${val_su:,.2f}",
                    fillcolor="#F5F3FF",
                    color="#8B5CF6",
                    fontcolor="#5B21B6"
                ];

                MM [
                    label="MM: {sum_mm}\\nStock value: ${val_mm:,.2f}",
                    fillcolor="#EEF2FF",
                    color="#6366F1",
                    fontcolor="#3730A3"
                ];

                Total -> PD_V1;
                Total -> ND;

                PD_V1 -> SE;
                PD_V1 -> SU;
                PD_V1 -> MM;

            }}
            """

            st.graphviz_chart(
                dot_code,
                use_container_width=True
            )

    st.markdown("---")


# ============================================================
# 25. SCRAP OVERVIEW
# ============================================================

elif active_tab == "SCRAP OVERVIEW":

    lore_df = filtered_stock.copy()

    dead_df = lore_df[
        lore_df["FASD"].isin(
            ["Dead", "Slow"]
        )
    ].copy()

    dead_df["Material status"] = np.select(

        [
            dead_df["FASD"] == "Dead",
            dead_df["FASD"] == "Slow"
        ],

        [
            "Scrap",
            "Potential scrap"
        ],

        default=""
    )

    val_dead = dead_df.loc[
        dead_df["FASD"] == "Dead",
        "Stock Value"
    ].sum()

    val_slow_current = dead_df.loc[
        dead_df["FASD"] == "Slow",
        "Stock Value"
    ].sum()

    val_total = (
        val_dead + val_slow_current
    )

    st.markdown("---")

    # --------------------------------------------------------
    # SCRAP KPI CARDS
    # --------------------------------------------------------

    kpi_col1, kpi_col2 = st.columns(
        [1, 1]
    )

    with kpi_col1:

        render_kpi(
            "SCRAP",
            val_dead,
            "#A91F1C"
        )

    with kpi_col2:

        render_kpi(
            "POTENTIAL SCRAP",
            val_slow_current,
            "#E86F2D"
        )

    # --------------------------------------------------------
    # THREE-COLUMN CHART LAYOUT
    # --------------------------------------------------------

    col_plant_chart, col_left_chart, col_right_chart = (
        st.columns([1, 1, 1])
    )

    # ========================================================
    # SCRAP CHART 1 - BY PLANT
    # ========================================================

    with col_plant_chart:

        combined_plants_df = (
            stock_greater_zero[
                stock_greater_zero["FASD"].isin(
                    ["Dead", "Slow"]
                )
            ].copy()
        )

        plant_dead_slow = (
            combined_plants_df
            .groupby(
                ["Plant", "FASD"],
                as_index=False
            )["Stock Value"]
            .sum()
        )

        plant_totals = (
            combined_plants_df
            .groupby(
                "Plant"
            )["Stock Value"]
            .sum()
            .sort_values(
                ascending=False
            )
        )

        fig_plant_bar = px.bar(

            plant_dead_slow,

            x="Plant",

            y="Stock Value",

            color="FASD",

            color_discrete_map=SCRAP_COLORS,

            category_orders={
                "Plant": plant_totals.index.tolist()
            }
        )

        fig_plant_bar.update_traces(

            texttemplate="$%{y:,.2s}",

            textposition="outside"
        )

        fig_plant_bar.update_layout(

            xaxis_title="Plant",

            yaxis_title="Stock Value",

            barmode="stack",

            yaxis=dict(
                showgrid=True,
                gridcolor="rgba(235,235,235,1)",
                tickformat="$.2s"
            )
        )

        fig_plant_bar = style_chart(
            fig_plant_bar,
            "Scrap and Potential Scrap Value by Plant",
            height=400
        )

        st.plotly_chart(
            fig_plant_bar,
            use_container_width=True
        )

    # ========================================================
    # SCRAP CHART 2 - DONUT
    # ========================================================

    with col_left_chart:

        donut_data = pd.DataFrame({

            "Status Category": [
                "Scrap",
                "Potential Scrap"
            ],

            "Stock Value (Millions)": [
                val_dead / 1e6,
                val_slow_current / 1e6
            ]
        })

        fig_donut = px.pie(

            donut_data,

            values="Stock Value (Millions)",

            names="Status Category",

            hole=0.5,

            color="Status Category",

            color_discrete_map={
                "Scrap": "#A91F1C",
                "Potential Scrap": "#E86F2D"
            }
        )

        fig_donut.update_traces(

            textinfo="percent+value",

            texttemplate=(
                "%{percent:.1%}<br>"
                "$%{value:,.2f}M"
            )
        )

        fig_donut.update_layout(

            showlegend=True,

            legend=dict(
                orientation="h",
                y=-0.1,
                xanchor="center",
                x=0.5
            ),

            annotations=[
                dict(
                    text=(
                        "<b>Total</b><br>"
                        f"${val_total / 1e6:,.2f}M"
                    ),
                    x=0.5,
                    y=0.5,
                    font_size=16,
                    showarrow=False,
                    font_color="#000000"
                )
            ]
        )

        fig_donut = style_chart(
            fig_donut,
            "Scrap and Potential Scrap Value Distribution",
            height=400
        )

        st.plotly_chart(
            fig_donut,
            use_container_width=True
        )

    # ========================================================
    # SCRAP CHART 3 - BY DISCIPLINE
    # ========================================================

    with col_right_chart:

        combined_disc_df = lore_df[
            lore_df["FASD"].isin(
                ["Dead", "Slow"]
            )
        ].copy()

        disc_dead_slow = (
            combined_disc_df
            .groupby(
                [
                    "Material discipline",
                    "FASD"
                ],
                as_index=False
            )["Stock Value"]
            .sum()
        )

        disc_totals = (
            combined_disc_df
            .groupby(
                "Material discipline"
            )["Stock Value"]
            .sum()
            .sort_values(
                ascending=False
            )
        )

        fig_disc_bar = px.bar(

            disc_dead_slow,

            x="Stock Value",

            y="Material discipline",

            color="FASD",

            color_discrete_map=SCRAP_COLORS,

            category_orders={
                "Material discipline": disc_totals.index.tolist()
            },

            orientation="h"
        )

        fig_disc_bar.update_traces(

            texttemplate="$%{x:,.2s}",

            textposition="inside"
        )

        fig_disc_bar.update_layout(

            xaxis_title="Stock Value",

            yaxis_title="Material Discipline",

            barmode="stack",

            xaxis=dict(
                showgrid=True,
                gridcolor="rgba(235,235,235,1)",
                tickformat="$.2s"
            ),

            yaxis=dict(
                automargin=True
            )
        )

        fig_disc_bar = style_chart(
            fig_disc_bar,
            "Scrap and Potential Scrap Value by Discipline",
            height=400
        )

        st.plotly_chart(
            fig_disc_bar,
            use_container_width=True
        )

    # ========================================================
    # SCRAP DATA TABLE
    # ========================================================

    st.markdown("---")

    st.dataframe(
        dead_df,
        use_container_width=True,
        hide_index=True
    )

    # ========================================================
    # EXCEL EXPORT
    # ========================================================

    @st.cache_data(show_spinner=False)
    def convert_df_to_excel(dataframe):

        output = io.BytesIO()

        with pd.ExcelWriter(
            output,
            engine="openpyxl"
        ) as writer:

            dataframe.to_excel(
                writer,
                index=False,
                sheet_name="Dead Materials"
            )

        return output.getvalue()

    st.download_button(

        label="⌃ Export Potential scrap list to Excel",

        data=convert_df_to_excel(
            dead_df
        ),

        file_name="dead_materials_potential_scrap.xlsx",

        mime=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        )
    )


# ============================================================
# 26. PROJECT IMPACT
# ============================================================

elif active_tab == "PROJECT IMPACT":

    st.subheader(
        "PROJECT IMPACT - BOM Analysis"
    )

    if uploaded_bom is not None:

        try:

            existing_df = pd.read_excel(
                uploaded_bom,
                sheet_name="Existing_structure"
            )

            if "SAP" in existing_df.columns:

                existing_unique = (
                    existing_df.drop_duplicates(
                        subset=["SAP"]
                    )
                )

            else:

                existing_unique = (
                    existing_df.drop_duplicates()
                )

            new_df = pd.read_excel(
                uploaded_bom,
                sheet_name="New_structure"
            )

            if "New BOM" in new_df.columns:

                new_unique = (
                    new_df.drop_duplicates(
                        subset=["New BOM"]
                    )
                )

            else:

                new_unique = (
                    new_df.drop_duplicates()
                )

            current_stock_val = 0.0
            new_stock_val = 0.0

            if "Current Stock value" in existing_unique.columns:

                current_stock_val = (
                    convert_numeric(
                        existing_unique[
                            "Current Stock value"
                        ]
                    ).sum()
                )

            else:

                st.warning(
                    "Column 'Current Stock value' "
                    "not found in Existing_structure."
                )

            if "New Stock value" in new_unique.columns:

                new_stock_val = (
                    convert_numeric(
                        new_unique[
                            "New Stock value"
                        ]
                    ).sum()
                )

            else:

                st.warning(
                    "Column 'New Stock value' "
                    "not found in New_structure."
                )

            impact_data = pd.DataFrame({

                "Structure": [
                    "Current Stock Value",
                    "New Stock Value"
                ],

                "Stock Value": [
                    current_stock_val,
                    new_stock_val
                ]
            })

            fig_impact = px.bar(

                impact_data,

                x="Structure",

                y="Stock Value",

                text="Stock Value",

                color="Structure",

                color_discrete_map={
                    "Current Stock Value": "#474747",
                    "New Stock Value": "#10B981"
                }
            )

            fig_impact.update_traces(

                texttemplate="$%{y:,.2f}",

                textposition="outside"
            )

            fig_impact.update_layout(

                xaxis_title="",

                yaxis_title="Total Stock Value",

                yaxis=dict(
                    showgrid=True,
                    gridcolor="rgba(235,235,235,1)",
                    tickformat="$.2s"
                )
            )

            fig_impact = style_chart(
                fig_impact,
                "Comparison of BOM Stock Values (Unique References Only)",
                height=500
            )

            metric_col1, metric_col2 = (
                st.columns(2)
            )

            with metric_col1:

                st.metric(
                    "Total Current Stock Value",
                    f"${current_stock_val:,.2f}"
                )

            with metric_col2:

                st.metric(

                    "Total New Stock Value",

                    f"${new_stock_val:,.2f}",

                    delta=(
                        f"${new_stock_val - current_stock_val:,.2f}"
                    ),

                    delta_color="inverse"
                )

            st.plotly_chart(
                fig_impact,
                use_container_width=True
            )

        except Exception as error:

            st.error(
                "An error occurred while processing "
                f"the BOM file: {error}"
            )

    else:

        st.info(
            "Please upload the 'Impacted BOM' Excel "
            "file in the sidebar to review the analysis."
        )


# ============================================================
# 27. LOREPSUM 3
# ============================================================

elif active_tab == "LOREPSUM 3":

    st.subheader(
        "LOREPSUM 3 Details"
    )


# ============================================================
# 28. LOREPSUM 4
# ============================================================

elif active_tab == "LOREPSUM 4":

    st.subheader(
        "LOREPSUM 4"
    )
