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

# Dynamic Tab configuration using st.segmented_control for active tab tracking
active_tab = st.segmented_control(
    "Navigation Tabs",
    ["STOCK OVERVIEW", "SCRAP OVERVIEW", "LOREPSUM 2", "LOREPSUM 3", "LOREPSUM 4"],
    default="STOCK OVERVIEW"
)

# 1. FILE UPLOADERS & SETTINGS IN SIDEBAR
with st.sidebar:
    st.header("Data Source Configuration")
    uploaded_materials = st.file_uploader("Material Overview per Plant (Excel)", type=["xlsx"])
    uploaded_prices = st.file_uploader("Material Overview per Price (Excel)", type=["xlsx"])

    # Conditional File Loader: Only appears when LOREPSUM 2 is the active tab
    uploaded_bom = None
    if active_tab == "LOREPSUM 2":
        uploaded_bom = st.file_uploader("Impacted BOM (Excel)", type=["xlsx"])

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

    # Render content based on active tab
    if active_tab == "STOCK OVERVIEW":
        st.subheader("STOCK OVERVIEW")
        st.write("Please select plant and configure data sources to analyze.")
        st.dataframe(df.head())

    elif active_tab == "SCRAP OVERVIEW":
        st.subheader("SCRAP OVERVIEW")
        st.write("Scrap analysis content.")

    elif active_tab == "LOREPSUM 2":
        st.subheader("LOREPSUM 2 - Impacted BOM analysis")
        if uploaded_bom is not None:
            # Load sheets
            excel_file = pd.ExcelFile(uploaded_bom)
            if 'Existing_structure' in excel_file.sheet_names and 'New_structure' in excel_file.sheet_names:
                existing_struct = pd.read_excel(uploaded_bom, sheet_name='Existing_structure')
                new_struct = pd.read_excel(uploaded_bom, sheet_name='New_structure')

                # Merge and retrieve 'Stock qty' and 'Unit price' from df by matching 'Material n°'
                # Group df to avoid duplicates in matching
                df_grouped = df.groupby('Material n°').agg({'Stock qty': 'sum', 'Unit price': 'mean'}).reset_index()
                
                existing_struct = existing_struct.merge(df_grouped, on='Material n°', how='left')
                existing_struct['Stock qty'] = existing_struct['Stock qty'].fillna(0)
                existing_struct['Unit price'] = existing_struct['Unit price'].fillna(0)
                
                # Calculate Current stock value
                existing_struct['Current stock value'] = existing_struct['Stock qty'] * existing_struct['Unit price']
                
                st.markdown("#### Existing Structure with Current Stock Value")
                st.dataframe(existing_struct)

                # Plot vertical bar chart in New_structure comparing total Current stock value vs. total New stock value
                # Match new_structure with df_grouped as well
                new_struct = new_struct.merge(df_grouped, on='Material n°', how='left')
                new_struct['Stock qty'] = new_struct['Stock qty'].fillna(0)
                new_struct['Unit price'] = new_struct['Unit price'].fillna(0)
                new_struct['Current stock value'] = new_struct['Stock qty'] * new_struct['Unit price']
                
                # We assume New Stock value exists as a column in 'New_structure' sheet
                new_stock_col = 'New Stock value' if 'New Stock value' in new_struct.columns else ('New stock value' if 'New stock value' in new_struct.columns else 'New Stock Value')
                if new_stock_col in new_struct.columns:
                    new_struct[new_stock_col] = pd.to_numeric(new_struct[new_stock_col], errors='coerce').fillna(0)
                    
                    total_current_val = new_struct['Current stock value'].sum()
                    total_new_val = new_struct[new_stock_col].sum()

                    st.markdown("#### New Structure")
                    st.dataframe(new_struct)

                    st.markdown("#### Stock Value Comparison")
                    comparison_df = pd.DataFrame({
                        'Category': ['Current stock value', 'New Stock value'],
                        'Value': [total_current_val, total_new_val]
                    })
                    
                    fig = px.bar(
                        comparison_df,
                        x='Category',
                        y='Value',
                        title='Current stock value vs New Stock value (New Structure)',
                        labels={'Value': 'Value ($)', 'Category': 'Metric'},
                        text_auto='.2s',
                        color='Category'
                    )
                    st.plotly_chart(fig, use_container_width=True)
                else:
                    st.warning("Column 'New Stock value' was not found in New_structure sheet.")
            else:
                st.error("The Excel sheets 'Existing_structure' and 'New_structure' were not found in the uploaded file.")
        else:
            st.info("Please upload the 'Impacted BOM' Excel file in the sidebar to proceed.")

    else:
        st.write("Other placeholder tab content")
else:
    st.warning("Please upload both Material Overview and Price files in the sidebar.")
