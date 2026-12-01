import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import io
import os

st.set_page_config(
    page_title="PBF STOCK ANALYSE TOOL",
    layout="wide"
)

@st.cache_data
def load_data():
    plant_path = "/content/Material Overview per Plant.xlsx"
    price_path = "/content/Material Overview per Price and Valuation Type.xlsx"
    
    df_plant = pd.read_excel(plant_path) if os.path.exists(plant_path) else pd.DataFrame()
    df_price = pd.read_excel(price_path) if os.path.exists(price_path) else pd.DataFrame()
    
    # Try merging or use the plant data as primary
    if not df_plant.empty and not df_price.empty:
        # Ensure we have common columns to merge or concat
        common_cols = list(set(df_plant.columns).intersection(set(df_price.columns)))
        if "Material n°" in common_cols:
            df = pd.merge(df_plant, df_price, on="Material n°", suffixes=("", "_price"))
        else:
            df = df_plant
    elif not df_plant.empty:
        df = df_plant
    else:
        df = df_price
    
    # Normalize column names to match expectations
    df.columns = [col.strip() for col in df.columns]
    return df

df = load_data()

# Ensure required columns exist
if "Plant" not in df.columns:
    df["Plant"] = "Unknown"
if "FASD" not in df.columns and "FASD status" in df.columns:
    df["FASD"] = df["FASD status"]
elif "FASD" not in df.columns:
    df["FASD"] = "Unknown"

if "Stock Value" not in df.columns and "Stock value" in df.columns:
    df["Stock Value"] = df["Stock value"]
elif "Stock Value" not in df.columns:
    df["Stock Value"] = 0.0

st.title("PBF STOCK ANALYSE TOOL")

# Plant filter selector
plants = sorted(list(df["Plant"].dropna().unique()))
selected_plant = st.segmented_control("Select Plant", options=plants, default=plants[0] if plants else None)

# Filter dataframe by plant selection
if selected_plant:
    df_filtered = df[df["Plant"] == selected_plant]
else:
    df_filtered = df

tab1, tab2 = st.tabs(["OVERVIEW", "LOREPSUM 1"])

with tab1:
    st.subheader("General Overview")
    st.write("Please switch to LOREPSUM 1 tab to view details.")

with tab2:
    st.header("LOREPSUM 1")
    
    # Filter to show only all materials with FASD status: Dead
    df_dead = df_filtered[df_filtered["FASD"].astype(str).str.strip().str.lower() == "dead"]
    
    st.subheader("Dead FASD Materials")
    st.dataframe(df_dead)
    
    # Excel export helper using openpyxl
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df_dead.to_excel(writer, index=False, sheet_name="Dead Materials")
    
    st.download_button(
        label="📥 Export to Excel",
        data=buffer.getvalue(),
        file_name="dead_materials.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    
    st.subheader("Stock Value Composition Donut Chart")
    
    # Calculate associated stock value for materials with FASD status: Dead
    dead_value = df_dead["Stock Value"].sum()
    
    # Stock value sum of: Fast, Active and slow
    fast_active_slow_value = df_filtered[
        df_filtered["FASD"].astype(str).str.strip().str.lower().isin(["fast", "active", "slow"])
    ]["Stock Value"].sum()
    
    labels = ['Dead', 'Fast, Active & Slow']
    values = [dead_value, fast_active_slow_value]
    
    if sum(values) == 0:
        st.warning("No stock values available for the selected plant with the matching categories.")
    else:
        fig = go.Figure(data=[go.Pie(labels=labels, values=values, hole=.5)])
        fig.update_layout(title_text=f"Stock Value Split (Plant: {selected_plant})")
        st.plotly_chart(fig, use_container_width=True)
