import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import io

st.set_page_config(
    page_title="PBF STOCK ANALYSE TOOL",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Dynamic Tab configuration using st.segmented_control for active tab tracking
active_tab = st.segmented_control(
    "Navigation Tabs",
    ["STOCK OVERVIEW", "SCRAP OVERVIEW", "LOREPSUM 2", "LOREPSUM 3", "LOREPSUM 4"],
    default="LOREPSUM 2"
)

# Load base data from local files if they exist
try:
    df_materials = pd.read_excel('/content/Material Overview per Plant.xlsx')
    df_prices = pd.read_excel('/content/Material Overview per Price and Valuation Type.xlsx')
    
    # Align types for merging
    df_materials['Material n°'] = df_materials['Material n°'].astype(str).str.strip()
    df_prices['Material n°'] = df_prices['Material n°'].astype(str).str.strip()
    
    # We extract unique material numbers to get their unit price and stock qty as requested
    df_materials_unique = df_materials.drop_duplicates(subset=['Material n°'])
    df_prices_unique = df_prices.drop_duplicates(subset=['Material n°'])
    
    # Merge to get Unit Price and Stock qty per unique material
    df_reference = pd.merge(
        df_materials_unique[['Material n°', 'Stock qty']], 
        df_prices_unique[['Material n°', 'Unit price']], 
        on='Material n°', 
        how='inner'
    )
except Exception as e:
    st.warning(f"Error reading reference files: {e}")
    df_reference = pd.DataFrame(columns=['Material n°', 'Stock qty', 'Unit price'])

# 1. FILE UPLOADERS & SETTINGS IN SIDEBAR
with st.sidebar:
    st.header(
        "Data Source Configuration"
    )
    uploaded_bom = st.file_uploader("Upload Impacted BOM file", type=["xlsx"])

if active_tab == "LOREPSUM 2":
    st.subheader("Impacted BOM Value Analysis")
    
    if uploaded_bom is not None:
        try:
            # Read the target sheets
            existing_structure = pd.read_excel(uploaded_bom, sheet_name='Existing_structure')
            new_structure = pd.read_excel(uploaded_bom, sheet_name='New_structure')
            
            # Clean column names
            existing_structure.columns = existing_structure.columns.str.strip()
            new_structure.columns = new_structure.columns.str.strip()
            df_reference.columns = df_reference.columns.str.strip()
            
            # Identify material number column
            mat_col_exist = next((col for col in existing_structure.columns if 'Material' in col), None)
            mat_col_new = next((col for col in new_structure.columns if 'Material' in col), None)
            
            if mat_col_exist and mat_col_new:
                # Convert to string to ensure matching works
                existing_structure[mat_col_exist] = existing_structure[mat_col_exist].astype(str).str.strip()
                new_structure[mat_col_new] = new_structure[mat_col_new].astype(str).str.strip()
                
                # Drop duplicates in structures to consider only unique material numbers for calculation
                unique_existing = existing_structure.drop_duplicates(subset=[mat_col_exist]).copy()
                unique_new = new_structure.drop_duplicates(subset=[mat_col_new]).copy()
                
                # Merge existing with reference
                unique_existing = pd.merge(
                    unique_existing, 
                    df_reference[['Material n°', 'Unit price', 'Stock qty']], 
                    left_on=mat_col_exist, 
                    right_on='Material n°', 
                    how='left'
                )
                # Calculate Current stock value
                unique_existing['Current stock value'] = unique_existing['Unit price'].fillna(0) * unique_existing['Stock qty'].fillna(0)
                
                # Merge new with reference
                unique_new = pd.merge(
                    unique_new, 
                    df_reference[['Material n°', 'Unit price', 'Stock qty']], 
                    left_on=mat_col_new, 
                    right_on='Material n°', 
                    how='left'
                )
                # Calculate New Stock value
                unique_new['New Stock value'] = unique_new['Unit price'].fillna(0) * unique_new['Stock qty'].fillna(0)
                
                # Show previews
                col1, col2 = st.columns(2)
                with col1:
                    st.write("**Existing Structure with Current Stock Value**")
                    st.dataframe(unique_existing[[mat_col_exist, 'Unit price', 'Stock qty', 'Current stock value']])
                with col2:
                    st.write("**New Structure with New Stock Value**")
                    st.dataframe(unique_new[[mat_col_new, 'Unit price', 'Stock qty', 'New Stock value']])
                
                # Calculate total sums
                total_current_value = unique_existing['Current stock value'].sum()
                total_new_value = unique_new['New Stock value'].sum()
                
                st.markdown(f"### Total Summary")
                st.write(f"* **Total Current Stock Value**: {total_current_value:,.2f}")
                st.write(f"* **Total New Stock Value**: {total_new_value:,.2f}")
                
                # Plot the vertical bar chart
                fig = go.Figure(data=[
                    go.Bar(
                        x=['Current stock value', 'New stock value'],
                        y=[total_current_value, total_new_value],
                        marker_color=['#1f77b4', '#ff7f0e'],
                        text=[f"{total_current_value:,.2f}", f"{total_new_value:,.2f}"],
                        textposition='auto'
                    )
                ])
                
                fig.update_layout(
                    title="Comparison of Total Stock Values",
                    yaxis_title="Total Value",
                    xaxis_title="Stock Category",
                    template="plotly_white"
                )
                
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.error("Could not locate a Material column in both sheets.")
        except Exception as e:
            st.error(f"An error occurred while processing the Excel sheets: {e}")
    else:
        st.info("Please upload the Impacted BOM Excel file in the sidebar to perform the calculation.")
else:
    st.write(f"Displaying workspace for {active_tab}")
