import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import numpy as np
import io
import re

st.set_page_config(
    page_title="PBF STOCK ANALYSE TOOL",
    layout="wide",
    initial_sidebar_state="expanded"
)

plant = st.segmented_control(
    "Select plant",
    ["All", 'GIRASSOL', 'DALIA', 'PAZFLOR', 'CLOV']
)

# 1. FILE UPLOADERS & SETTINGS IN SIDEBAR
with st.sidebar:
    st.header(
        "Data Source Configuration"
    )
    uploaded_materials = st.file_uploader("Material Overview per Plant (Excel)", type=["xlsx"])
    uploaded_prices = st.file_uploader("Material Overview per Price (Excel)", type=["xlsx"])
    
    st.markdown("---")
    st.header("KPI Card Customization")
    kpi_bg_color = st.color_picker("Circle Background Color", value="#007EFF")
    kpi_text_color = st.color_picker("Circle Text Color", value="#FFFFFF")
    kpi_size = st.slider("Circle Size (pixels)", min_value=120, max_value=250, value=170, step=10)
    st.markdown("---")


if uploaded_materials is not None and uploaded_prices is not None:
    # Read DataFrames
    removed_materials_df = pd.read_excel(uploaded_materials)
    unit_price_df = pd.read_excel(uploaded_prices)

    # 2. PROCESSING INFORMATION
    filtered_unit_prices = unit_price_df[unit_price_df['Valuation Type'] == 'BLOC-17']
    material_prices = filtered_unit_prices.groupby('Material n°')['Item Price'].mean()
    removed_materials_df['Unit price'] = removed_materials_df['Material n°'].map(material_prices)

    requested_columns = [
        'Material n°', 'Material description', 'Material discipline',
        'Plant code', 'Plant', 'Storage bin', 'FASD', 'Blocking status',
        'Gest', 'MRP Type', 'Stock qty', 'Blocked Stock Qty',
        'Safety', 'Min', 'Max', 'Unit price'
    ]
    existing_columns = [col for col in requested_columns if col in removed_materials_df.columns]
    df = removed_materials_df[existing_columns].copy()

    # Filter out "GENERAL DIVISION" from df
    if 'Plant' in df.columns:
        df = df[df['Plant'] != 'GENERAL DIVISION'].copy()

    # Add Gest_2L column directly to df
    if 'Gest' in df.columns:
        df['Gest_2L'] = df['Gest'].astype(str).str[:2]
    else:
        df['Gest_2L'] = ""

    # Filter data based on selected plant before calculations to make the flowchart dynamic
    if plant and plant != "All" and 'Plant' in df.columns:
        chart_df = df[df['Plant'] == plant].copy()
    else:
        chart_df = df.copy()

    # Perform calculations using filtered data for the flowchart
    Total_removed_materials = chart_df['Material n°'].nunique()
    pd_v1_df = chart_df[chart_df['MRP Type'].isin(['PD', 'V1'])].copy()

    # Calculate Stock Value for materials in the filtered dataset
    pd_v1_df['Stock Value'] = pd_v1_df['Stock qty'].fillna(0) * pd_v1_df['Unit price'].fillna(0)

    pd_v1_unique_materials = pd_v1_df.drop_duplicates(subset=['Material n°']).copy()

    # Number of materials that are not PD/V1 (ND)
    cnt_pd_v1 = pd_v1_unique_materials['Material n°'].nunique()
    cnt_nd = max(0, Total_removed_materials - cnt_pd_v1)

    # Count simplified Gest status (first two characters) from pd_v1_unique_materials
    gest_counts_series = pd_v1_unique_materials['Gest_2L'].value_counts() if 'Gest_2L' in pd_v1_unique_materials.columns else pd.Series(dtype=int)
    sum_se = int(gest_counts_series.get('SE', 0))
    sum_su = int(gest_counts_series.get('SU', 0))
    sum_mm = int(gest_counts_series.get('MM', 0))

    # Calculate the Total Stock Value for SE, SU, and MM groups in the current selection
    val_se = pd_v1_df[pd_v1_df['Gest_2L'] == 'SE']['Stock Value'].sum()
    val_su = pd_v1_df[pd_v1_df['Gest_2L'] == 'SU']['Stock Value'].sum()
    val_mm = pd_v1_df[pd_v1_df['Gest_2L'] == 'MM']['Stock Value'].sum()

    # Prepare stock overview data
    full_pd_v1_df = df[df['MRP Type'].isin(['PD', 'V1'])].copy()
    stock_greater_zero = full_pd_v1_df[full_pd_v1_df['Stock qty'] > 0].copy()
    stock_greater_zero['Stock Value'] = stock_greater_zero['Stock qty'] * stock_greater_zero['Unit price'].fillna(0)

    # Remap "Never been consumed" to "Dead" in FASD column
    if 'FASD' in stock_greater_zero.columns:
        stock_greater_zero['FASD'] = stock_greater_zero['FASD'].replace('Never been consumed', 'Dead')

    # Tab configuration
    tab1, tab2, tab3, tab4, tab5 = st.tabs(["STOCK OVERVIEW", "LOREPSUM 1", "LOREPSUM 2", "LOREPSUM 3", "LOREPSUM 4"])

    with tab1:
        # Group by plant to determine total_plant_val early
        plant_stock_df = stock_greater_zero.groupby('Plant', as_index=False)['Stock Value'].sum()
        total_plant_val = plant_stock_df['Stock Value'].sum()

        # Circular KPI card section with customizable styling
        st.markdown(
            f"""
            <div style="display: flex; justify-content: center; align-items: center; margin-bottom: 25px;">
                <div style="
                    width: {kpi_size}px;
                    height: {kpi_size}px;
                    background-color: {kpi_bg_color};
                    border-radius: 50%;
                    display: flex;
                    flex-direction: column;
                    justify-content: center;
                    align-items: center;
                    box-shadow: 0px 4px 10px rgba(0,0,0,0.15);
                    color: {kpi_text_color};
                    font-family: 'Segoe UI', Helvetica, sans-serif;
                    text-align: center;
                    padding: 10px;
                ">
                    <span style="font-size: 0.85rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px;">Total Stock Value</span>
                    <span style=
