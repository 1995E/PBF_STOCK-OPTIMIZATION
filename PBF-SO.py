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

# Helper function to reliably normalize material numbers as strings
def clean_material_id(val):
    if pd.isna(val):
        return ""
    try:
        # Convert floats like 1320498.0 to '1320498'
        float_val = float(val)
        if float_val.is_integer():
            return str(int(float_val)).strip().lstrip('0')
        return str(float_val).strip().lstrip('0')
    except ValueError:
        return str(val).strip().lstrip('0')

# Load base data from local files if they exist
try:
    df_materials = pd.read_excel('/content/Material Overview per Plant.xlsx')
    df_prices = pd.read_excel('/content/Material Overview per Price and Valuation Type.xlsx')

    # Normalize columns securely
    df_materials['Material n°'] = df_materials['Material n°'].apply(clean_material_id)
    df_prices['Material n°'] = df_prices['Material n°'].apply(clean_material_id)

    # Ensure we drop rows with empty material ID
    df_materials = df_materials[df_materials['Material n°'] != ""]
    df_prices = df_prices[df_prices['Material n°'] != ""]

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
                # Convert to cleaned strings
                existing_structure[mat_col_exist] = existing_structure[mat_col_exist].apply(clean_material_id)
                new_structure[mat_col_new] = new_structure[mat_col_new].apply(clean_material_id)

                # Drop duplicates in structures to consider only unique material numbers for calculation
                unique_existing = existing_structure[existing_structure[mat_col_exist] != ""].drop_duplicates(subset=[mat_col_exist]).copy()
                unique_new = new_structure[new_structure[mat_col_new] != ""].drop_duplicates(subset=[mat_col_new]).copy()

                # Merge existing unique materials with df_reference
                unique_existing = pd.merge(
                    unique_existing,
                    df_reference[['Material n°', 'Unit price', 'Stock qty']],
                    left_on=mat_col_exist,
                    right_on='Material n°',
                    how='left'
                )
                # Calculate Current stock value = unit price * stock quantity
                unique_existing['Current stock value'] = unique_existing['Unit price'].fillna(0) * unique_existing['Stock qty'].fillna(0)

                # Merge new unique materials with df_reference
                unique_new = pd.merge(
                    unique_new,
                    df_reference[['Material n°', 'Unit price', 'Stock qty']],
                    left_on=mat_col_new,
                    right_on='Material n°',
                    how='left'
                )
                # Calculate New Stock value = unit price * stock quantity
                unique_new['New Stock value'] = unique_new['Unit price'].fillna(0) * unique_new['Stock qty'].fillna(0)

                # Display Table Previews
                col1, col2 = st.columns(2)
                with col1:
                    st.write("**Existing Structure - Current Stock Value (Unique Materials)**")
                    st.dataframe(unique_existing[[mat_col_exist, 'Unit price', 'Stock qty', 'Current stock value']])
                with col2:
                    st.write("**New Structure - New Stock Value (Unique Materials)**")
                    st.dataframe(unique_new[[mat_col_new, 'Unit price', 'Stock qty', 'New Stock value']])

                # Calculate aggregated totals
                total_current_value = unique_existing['Current stock value'].sum()
                total_new_value = unique_new['New Stock value'].sum()

                st.markdown(f"### Total Summary")
                st.write(f"* **Total Current Stock Value**: {total_current_value:,.2f}")
                st.write(f"* **Total New Stock Value**: {total_new_value:,.2f}")

                # Plot vertical bar chart comparing current stock value and new stock value
                fig = go.Figure(data=[
                    go.Bar(
                        x=['Current stock value', 'New stock value'],
                        y=[total_current_value, total_new_value],
                        marker_color=['#00CC96', '#EF553B'],
                        text=[f"{total_current_value:,.2f}", f"{total_new_value:,.2f}"],
                        textposition='auto'
                    )
                ])

                fig.update_layout(
                    title="Total Stock Value Comparison (Unique Materials)",
                    yaxis_title="Total Value",
                    xaxis_title="Structure Category",
                    template="plotly_white"
                )

                st.plotly_chart(fig, use_container_width=True)
            else:
                st.error("Could not find a Material ID column in the uploaded sheet files.")
        except Exception as e:
            st.error(f"Error performing calculations: {e}")
    else:
        st.info("Please upload the Impacted BOM Excel file in the sidebar to begin.")
else:
    st.write(f"Displaying workspace for {active_tab}")
