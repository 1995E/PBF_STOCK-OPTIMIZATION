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
    ["STOCK OVERVIEW", "SCRAP OVERVIEW", "PROJECT IMPACT", "LOREPSUM 3", "LOREPSUM 4"],
    default="STOCK OVERVIEW"
)

# 1. FILE UPLOADERS & SETTINGS IN SIDEBAR
with st.sidebar: 
    st.header(
        "Data Source Configuration"
    )
    uploaded_materials = st.file_uploader("Material Overview per Plant (Excel)", type=["xlsx"])
    uploaded_prices = st.file_uploader("Material Overview per Price (Excel)", type=["xlsx"])

    # Conditional File Loader: Only appears when PROJECT IMPACT is the active tab
    uploaded_bom = None
    if active_tab == "PROJECT IMPACT":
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

    if active_tab == "STOCK OVERVIEW":
        # Group by plant to determine total_plant_val early
        plant_stock_df = stock_greater_zero.groupby('Plant', as_index=False)['Stock Value'].sum()
        total_plant_val = plant_stock_df['Stock Value'].sum()
        total_plant_val_m = total_plant_val / 1e6

        # Add a KPI card to show "total_plant_val" with 2 decimals in Million aligned to the left, before the toggles
        st.markdown(
            f"""
            <div style="display: flex; justify-content: flex-start; margin-top: 5px; margin-bottom: 15px;">
                <div style="
                    background-color: #ffffff;
                    padding: 5px 1000px;
                    border-radius: 8px;
                    border-top: 10px solid #474747;
                    box-shadow: 0 1px 3px rgba(0,0,0,0.1);
                ">
                    <div style="font-size: 0.85rem; color: #4B5563; font-weight: bold; text-transform: uppercase; letter-spacing: 0.5px;">Total Stock</div>
                    <div style="font-size: 1.8rem; color: #000000; font-weight: bold;">${total_plant_val_m:,.2f}M</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )

        # First divider before the toggles
        st.markdown("<hr style='margin-top: 5px; margin-bottom: 15px;' />", unsafe_allow_html=True)

        # Ensure uniform control bar on top to align everything horizontally
        col_toggle1, col_toggle2, col_toggle3 = st.columns([1, 1, 1])
        with col_toggle1:
            chart_mode_plant = st.toggle("Show Donut Chart (Plant)", value=False, key="toggle_plant")
        with col_toggle2:
            chart_mode_fasd = st.toggle("Show Donut Chart (FASD)", value=False, key="toggle_fasd")
        with col_toggle3:
            show_discipline_chart = st.toggle("Show FASD Stock Value by Discipline", value=False, key="toggle_col3_view")

        # Second divider after the toggles
        st.markdown("<hr style='margin-top: 5px; margin-bottom: 15px;' />", unsafe_allow_html=True)

        # Use st.columns with gap for visual separation if needed, or manual vertical lines
        col1, col2, col3 = st.columns([1, 1, 1], gap="small")

        with col1:
            # Group by plant
            plant_stock_df = stock_greater_zero.groupby('Plant', as_index=False)['Stock Value'].sum()
            # Sort descending from highest to lowest stock value
            plant_stock_df = plant_stock_df.sort_values(by='Stock Value', ascending=False)
            sorted_plants_list = plant_stock_df['Plant'].tolist()

            if chart_mode_plant:
                fig_plant = px.pie(
                    plant_stock_df,
                    values='Stock Value',
                    names='Plant',
                    hole=0.5,
                    color='Plant',
                    color_discrete_map={
                        'GIRASSOL': '#dbb127',
                        'DALIA': '#32a889',
                        'PAZFLOR': '#2769db',
                        'CLOV': '#a527db'
                    }
                )
                fig_plant.update_traces(
                    textposition='inside',
                    textinfo='percent',
                )
                fig_plant.update_layout(
                    title=dict(
                        text='<b>Stock Value distribution by Plant</b>',
                        font=dict(size=14, color='#1F2937'),
                        automargin=True,
                        y=0.95
                    ),
                    annotations=[dict(
                        text=f"<b>Total</b><br>${total_plant_val/1e6:.2f}M",
                        x=0.5, y=0.5, font_size=18, showarrow=False, font_color='#007EFF'
                    )],
                    showlegend=True,
                    legend=dict(orientation="h", y=-0.2, xanchor="center", x=0.5),
                    margin=dict(t=60, b=50, l=10, r=10),
                    height=450
                )
            else:
                fig_plant = px.bar(
                    plant_stock_df,
                    x='Plant',
                    y='Stock Value',
                    text='Stock Value',
                    orientation='v',
                    color_discrete_sequence=['#474747']
                )
                fig_plant.update_traces(
                    texttemplate='$%{text:,.2s}',
                    textposition='outside',
                    textfont=dict(
                        size=12,
                        color='#000000'
                    )
                )
                fig_plant.update_layout(
                    title=dict(
                        text='<b>Stock Value by Plant</b>',
                        font=dict(size=14, color='#1F2937'),
                        automargin=True,
                        y=0.95
                    ),
                    xaxis_title="Plant",
                    yaxis_title="Stock Value",
                    coloraxis_showscale=False,
                    plot_bgcolor='rgba(0,0,0,0)',
                    paper_bgcolor='rgba(0,0,0,0)',
                    xaxis=dict(
                        showgrid=False,
                        gridcolor='rgba(235,235,235,1)',
                        tickformat="$.2s",
                        automargin=True,
                        categoryorder='array',
                        categoryarray=sorted_plants_list
                    ),
                    yaxis=dict(automargin=True),
                    margin=dict(t=60, b=50, l=10, r=10),
                    height=450
                )
            st.plotly_chart(fig_plant, use_container_width=True)

        with col2:
            # Apply plant filter if one is selected and not 'All'
            if plant and plant != 'All':
                filtered_stock_fasd = stock_greater_zero[stock_greater_zero['Plant'] == plant].copy()
            else:
                filtered_stock_fasd = stock_greater_zero.copy()

            # Drop null and empty FASD status values
            filtered_stock_fasd = filtered_stock_fasd.dropna(subset=['FASD'])
            filtered_stock_fasd = filtered_stock_fasd[filtered_stock_fasd['FASD'].astype(str).str.strip() != '']

            # Group by FASD status
            fasd_stock_df = filtered_stock_fasd.groupby('FASD', as_index=False)['Stock Value'].sum()

            # Define desired order: Fast, Active, Slow, Dead
            fasd_order = ['Fast', 'Active', 'Slow', 'Dead']
            fasd_stock_df['FASD'] = pd.Categorical(fasd_stock_df['FASD'], categories=fasd_order, ordered=True)
            fasd_stock_df = fasd_stock_df.sort_values('FASD', ascending=True)
            total_fasd_val = fasd_stock_df['Stock Value'].sum()

            if chart_mode_fasd:
                fig_fasd = px.pie(
                    fasd_stock_df,
                    values='Stock Value',
                    names='FASD',
                    hole=0.5,
                    color='FASD',
                    color_discrete_map={
                        'Fast': '#BEDD00',
                        'Active': '#00C1CE',
                        'Slow': '#FFD700',
                        'Dead': '#b03333'
                   },
                   category_orders={"FASD": fasd_order}
                )
                fig_fasd.update_traces(
                    textposition='inside',
                    textinfo='percent+label',
                )
                fig_fasd.update_layout(
                    title=dict(
                        text=f'<b>FASD Status Distribution {plant if plant else "All Plants"}</b>',
                        font=dict(size=14, color='#1F2937'),
                        automargin=True,
                        y=0.95
                    ),
                    annotations=[dict(
                        text=f"<b>Total</b><br>${total_fasd_val/1e6:.2f}M",
                        x=0.5, y=0.5, font_size=20, showarrow=False, font_color='#007EFF'
                    )],
                    showlegend=True,
                    legend=dict(orientation="h", y=-0.2, xanchor="center", x=0.5),
                    margin=dict(t=60, b=50, l=10, r=10),
                    height=450
                )
            else:
                fig_fasd = px.bar(
                    fasd_stock_df,
                    x='Stock Value',
                    y='FASD',
                    text='Stock Value',
                    orientation='h',
                    color='FASD',
                    color_discrete_map={
                        'Fast': '#BEDD00',
                        'Active': '#00C1CE',
                        'Slow': '#FFD700',
                        'Dead': '#b03333'
                   },
                   category_orders={"FASD": fasd_order}
                )
                fig_fasd.update_traces(
                    texttemplate='$%{text:,.2s}',
                    textposition='auto',
                )
                fig_fasd.update_layout(
                    title=dict(
                        text=f'<b>FASD Status {plant if plant else "All Plant"}</b>',
                        font=dict(size=14, color='#1F2937'),
                        automargin=True,
                        y=0.95
                    ),
                    xaxis_title="Stock Value",
                    yaxis_title="FASD Status",
                    coloraxis_showscale=False,
                    plot_bgcolor='rgba(0,0,0,0)',
                    paper_bgcolor='rgba(0,0,0,0)',
                    xaxis=dict(
                        showgrid=True,
                        gridcolor='rgba(235,235,235,1)',
                        tickformat="$.2s",
                        automargin=True
                    ),
                    yaxis=dict(
                        categoryorder='array',
                        categoryarray=['Dead', 'Slow', 'Active', 'Fast'],
                        automargin=True
                    ),
                    margin=dict(t=60, b=50, l=10, r=10),
                    height=450
                )
            st.plotly_chart(fig_fasd, use_container_width=True)

        with col3:
            if show_discipline_chart:
                # Filter based on the selected plant if not 'All'
                if plant and plant != 'All':
                    col3_df = stock_greater_zero[stock_greater_zero['Plant'] == plant].copy()
                else:
                    col3_df = stock_greater_zero.copy()

                # Drop null and empty categories
                col3_df = col3_df.dropna(subset=['FASD', 'Material discipline'])
                col3_df = col3_df[col3_df['FASD'].astype(str).str.strip() != '']

                # Enforce desired order: Fast, Active, Slow, Dead
                fasd_v_order = ['Fast', 'Active', 'Slow', 'Dead']
                col3_df['FASD'] = pd.Categorical(col3_df['FASD'], categories=fasd_v_order, ordered=True)

                # Group by discipline to identify the descending sort order from highest total stock value to lowest
                discipline_totals = col3_df.groupby('Material discipline')['Stock Value'].sum().reset_index()
                discipline_totals = discipline_totals.sort_values(by='Stock Value', ascending=False)
                ordered_disciplines = discipline_totals['Material discipline'].tolist()

                # Group data to ensure individual stack labels display properly
                col3_grouped = col3_df.groupby(['Material discipline', 'FASD'], as_index=False)['Stock Value'].sum()
                col3_grouped = col3_grouped[col3_grouped['Stock Value'] > 0]

                # Create vertical stacked column chart with custom aesthetics and stack value labels
                fig_disp = px.bar(
                    col3_grouped,
                    x='Material discipline',
                    y='Stock Value',
                    text='Stock Value',
                    category_orders={
                        "FASD": fasd_v_order,
                        "Material discipline": ordered_disciplines
                    },
                    title=f'FASD Stock Value per Discipline {plant if plant else "All Plants"}',
                    barmode='stack',
                    color='FASD',
                    color_discrete_map={
                        'Fast': '#BEDD00',
                        'Active': '#00C1CE',
                        'Slow': '#FFD700',
                        'Dead': '#b03333'
                    }
                )
                fig_disp.update_traces(
                    texttemplate='$%{text:,.2s}',
                    textposition='inside',
                    insidetextanchor='middle'
                )
                fig_disp.update_layout(
                    xaxis_title="Material Discipline",
                    yaxis_title="Stock Value",
                    legend_title="FASD Status",
                    xaxis={'showgrid': False, 'tickangle': -45, 'automargin': True},
                    yaxis={'gridcolor': 'rgba(235,235,235,1)', 'automargin': True},
                    plot_bgcolor='rgba(0,0,0,0)',
                    paper_bgcolor='rgba(0,0,0,0)',
                    legend=dict(orientation="v", yanchor="top", y=1, xanchor="right", x=1),
                    height=450,
                    margin=dict(t=60, b=50, l=10, r=10),
                    title=dict(font=dict(size=14, color='#1F2937'), automargin=True, y=0.95)
                )
                st.plotly_chart(fig_disp, use_container_width=True)
            else:
                # Render the original Graphviz flowchart
                st.markdown(
                    "<div style='padding-top: 13px; padding-bottom: 22px;'><span style='font-family: sans-serif; font-size: 15px; font-weight: bold; color: #1F2937;'>Material Breakdown Flow</span></div>",
                    unsafe_allow_html=True
                )

                st.markdown(
                    """
                    <style>
                    .centered-graphviz {
                        display: flex;
                        justify-content: center;
                        align-items: center;
                        width: 100%;
                        margin: 0 auto;
                    }
                    </style>
                    """,
                    unsafe_allow_html=True
                )

                dot_code = f"""
                digraph G {{
                    graph [rankdir=LR, size="8,5", bgcolor="transparent", splines=ortho, nodesep=0.4, ranksep=0.6];
                    node [
                        shape=box,
                        style="filled, rounded",
                        color="#D1D5DB",
                        fillcolor="#F9FAFB",
                        fontname="Segoe UI, Helvetica, Arial, sans-serif",
                        fontsize=15,
                        fontcolor="#1F2937",
                        penwidth=1.5,
                        width=2.5,
                        height=0.8,
                        fixedsize=true
                    ];
                    edge [
                        color="#9CA3AF",
                        penwidth=1.5,
                        arrowsize=0.8,
                        fontname="Segoe UI, Helvetica, Arial, sans-serif",
                        fontsize=9
                    ];

                    Total [
                        label="Materials in {plant if plant else 'All'} plant\n{Total_removed_materials}",
                        fillcolor="#474747",
                        color="#474747",
                        fontcolor="#FFFFFF",
                        fontname="Segoe UI Semibold, Segoe UI, Helvetica, Arial, sans-serif"
                    ];
                    PD_V1 [
                        label="Stock materials\n{cnt_pd_v1}",
                        fillcolor="#ECFDF5",
                        color="#10B981",
                        fontcolor="#065F46",
                        fontname="Segoe UI Semibold, Segoe UI, Helvetica, Arial, sans-serif"
                    ];
                    ND [
                        label="Non-stocked materials\n{cnt_nd}",
                        fillcolor="#FFFBEB",
                        color="#F59E0B",
                        fontcolor="#92400E",
                        fontname="Segoe UI Semibold, Segoe UI, Helvetica, Arial, sans-serif"
                    ];

                    SE [
                        label="SE: {sum_se}\nStock value: ${val_se:,.2f}",
                        fillcolor="#FDF2F8",
                        color="#EC4899",
                        fontcolor="#9D174D",
                        fontname="Segoe UI Semibold, Segoe UI, Helvetica, Arial, sans-serif"
                    ];
                    SU [
                        label="SU: {sum_su}\nStock value: ${val_su:,.2f}",
                        fillcolor="#F5F3FF",
                        color="#8B5CF6",
                        fontcolor="#5B21B6",
                        fontname="Segoe UI Semibold, Segoe UI, Helvetica, Arial, sans-serif"
                    ];
                    MM [
                        label="MM: {sum_mm}\nStock value: ${val_mm:,.2f}",
                        fillcolor="#EEF2FF",
                        color="#6366F1",
                        fontcolor="#3730A3",
                        fontname="Segoe UI Semibold, Segoe UI, Helvetica, Arial, sans-serif"
                    ];

                    Total -> PD_V1 [color="#000000"];
                    Total -> ND [color="#000000"];
                    PD_V1 -> SE [color="#000000"];
                    PD_V1 -> SU [color="#000000"];
                    PD_V1 -> MM [color="#000000"];
                }} 
                """
                st.markdown('<div class="centered-graphviz">', unsafe_allow_html=True)
                st.graphviz_chart(dot_code, use_container_width=True)
                st.markdown('</div>', unsafe_allow_html=True)
        st.markdown("<hr style='margin-top: 5px; margin-bottom: 15px;' />", unsafe_allow_html=True)

    elif active_tab == "SCRAP OVERVIEW":
        if plant and plant != 'All':
            lore_df = stock_greater_zero[stock_greater_zero['Plant'] == plant].copy()
        else:
            lore_df = stock_greater_zero.copy()

        if 'FASD' in lore_df.columns:
            lore_df['FASD'] = lore_df['FASD'].replace('Never been consumed', 'Dead')

        dead_df = lore_df[lore_df['FASD'].isin(['Dead', 'Slow'])].copy()
        dead_df['Material status'] = np.select(
            [dead_df['FASD'] == 'Dead', dead_df['FASD'] == 'Slow'],
            ['Scrap', 'Potential scrap'],
            default=''
        )
        
        val_dead = dead_df[dead_df['FASD'] == 'Dead']['Stock Value'].sum()
        val_dead_m = val_dead / 1e6

        val_slow_current = dead_df[dead_df['FASD'] == 'Slow']['Stock Value'].sum()
        val_slow_current_m = val_slow_current / 1e6

        st.markdown("<hr style='margin-top: 5px; margin-bottom: 15px;' />", unsafe_allow_html=True)

        kpi_col1, kpi_col2 = st.columns([1, 1])
        with kpi_col1:
            st.markdown(
                f"""
                <div style="
                    background-color: #ffffff;
                    padding: 5px 25px;
                    border-radius: 5px;
                    border-left: 10px solid #b03333;
                    box-shadow: 0 1px 3px rgba(0,0,0,0.1);
                    margin-bottom: 15px;
                ">
                    <div style="font-size: 0.85rem; color: #4B5563; font-weight: bold; text-transform: uppercase; letter-spacing: 0.5px;">SCRAP</div>
                    <div style="font-size: 1.8rem; color: #b03333; font-weight: bold;">${val_dead_m:,.2f}M</div>
                </div>
                """,
                unsafe_allow_html=True
            )
        with kpi_col2:
            st.markdown(
                f"""
                <div style="
                    background-color: #ffffff;
                    padding: 5px 25px;
                    border-radius: 5px;
                    border-left: 10px solid #FFD700;
                    box-shadow: 0 1px 3px rgba(0,0,0,0.1);
                    margin-bottom: 15px;
                ">
                    <div style="font-size: 0.85rem; color: #4B5563; font-weight: bold; text-transform: uppercase; letter-spacing: 0.5px;">POTENTIAL SCRAP</div>
                    <div style="font-size: 1.8rem; color: #FFD700; font-weight: bold;">${val_slow_current_m:,.2f}M</div>
                </div>
                """,
                unsafe_allow_html=True
            )

        col_plant_chart, col_left_chart, col_right_chart = st.columns([1, 1, 1])

        with col_plant_chart:
            combined_plants_df = stock_greater_zero[stock_greater_zero['FASD'].isin(['Dead', 'Slow'])].copy()
            plant_dead_slow = combined_plants_df.groupby(['Plant', 'FASD'], as_index=False)['Stock Value'].sum()

            plant_total_sums = combined_plants_df.groupby('Plant')['Stock Value'].sum().reset_index()
            sorted_plants_dead_slow = plant_total_sums.sort_values(by='Stock Value', ascending=False)['Plant'].tolist()

            fig_plant_bar = px.bar(
                plant_dead_slow,
                x='Plant',
                y='Stock Value',
                color='FASD',
                color_discrete_map={
                    'Dead': '#b03333',
                    'Slow': '#FFD700'
                },
                category_orders={'Plant': sorted_plants_dead_slow}
            )
            fig_plant_bar.update_traces(
                texttemplate='$%{y:,.2s}',
                textposition='outside'
            )
            fig_plant_bar.update_layout(
                title=dict(
                    text=f'<b>Scrap and Potential Scrap Value by Plant</b>',
                    font=dict(size=14, color='#1F2937'),
                    automargin=True,
                    y=0.95
                ),
                xaxis_title="Plant",
                yaxis_title="Stock Value",
                barmode='stack',
                plot_bgcolor='rgba(0,0,0,0)',
                paper_bgcolor='rgba(0,0,0,0)',
                xaxis=dict(automargin=True),
                yaxis=dict(
                    showgrid=True,
                    gridcolor='rgba(235,235,235,1)',
                    tickformat="$.2s",
                    automargin=True
                ),
                margin=dict(t=10, b=10, l=10, r=10),
                height=400
            )
            st.plotly_chart(fig_plant_bar, use_container_width=True)

        with col_left_chart:
            val_total = val_dead + val_slow_current
            val_total_m = val_total / 1e6

            donut_data = pd.DataFrame({
                'Status Category': ['Scrap', 'Potential Scrap'],
                'Stock Value (Millions)': [val_dead_m, val_slow_current_m]
            })

            fig_donut = px.pie(
                donut_data,
                values='Stock Value (Millions)',
                names='Status Category',
                hole=0.5,
                color='Status Category',
                color_discrete_map={
                    'Scrap': '#b03333',
                    'Potential Scrap': '#FFD700',
                }
            )
            fig_donut.update_traces(
                textinfo='percent+value',
                texttemplate='%{percent:.1%}<br>$%{value:,.2f}M'
            )
            fig_donut.update_layout(
                title=dict(
                    text=f'<b> Scrap and Potential Scrap Value Distribuition </b>',
                    font=dict(size=14, color='#1F2937'),
                    automargin=True,
                    y=0.95
                ),
                showlegend=True,
                legend=dict(orientation="h", y=-0.1, xanchor="center", x=0.5),
                margin=dict(t=10, b=10, l=10, r=10),
                height=400,
                annotations=[dict(
                    text=f"<b>Total</b><br>${val_total_m:,.2f}M",
                    x=0.5, y=0.5, font_size=16, showarrow=False, font_color='#000000'
                )]
            )
            st.plotly_chart(fig_donut, use_container_width=True)

        with col_right_chart:
            combined_disc_df = lore_df[lore_df['FASD'].isin(['Dead', 'Slow'])].copy()
            disc_dead_slow = combined_disc_df.groupby(['Material discipline', 'FASD'], as_index=False)['Stock Value'].sum()

            disc_total_sums = combined_disc_df.groupby('Material discipline')['Stock Value'].sum().reset_index()
            sorted_disc_dead_slow = disc_total_sums.sort_values(by='Stock Value', ascending=False)['Material discipline'].tolist()

            fig_disc_bar = px.bar(
                disc_dead_slow,
                x='Stock Value',
                y='Material discipline',
                color='FASD',
                color_discrete_map={
                    'Dead': '#b03333',
                    'Slow': '#FFD700'
                },
                category_orders={'Material discipline': sorted_disc_dead_slow},
                orientation='h'
            )
            fig_disc_bar.update_traces(
                texttemplate='$%{x:,.2s}',
                textposition='inside'
            )
            fig_disc_bar.update_layout(
                title=dict(
                    text=f'<b>Scrap and Potential Scrap Value by Discipline</b>',
                    font=dict(size=14, color='#1F2937'),
                    automargin=True,
                    y=0.95
                ),
                xaxis_title="Stock Value",
                yaxis_title="Material Discipline",
                barmode='stack',
                plot_bgcolor='rgba(0,0,0,0)',
                paper_bgcolor='rgba(0,0,0,0)',
                xaxis=dict(
                    showgrid=True,
                    gridcolor='rgba(235,235,235,1)',
                    tickformat="$.2s",
                    automargin=True
                ),
                yaxis=dict(automargin=True),
                margin=dict(t=10, b=10, l=10, r=10),
                height=400
            )
            st.plotly_chart(fig_disc_bar, use_container_width=True)

        st.markdown("---")
        st.dataframe(dead_df, use_container_width=True)

        towrite = io.BytesIO()
        with pd.ExcelWriter(towrite, engine='openpyxl') as writer:
            dead_df.to_excel(writer, index=False, sheet_name='Dead Materials')
        towrite.seek(0)

        st.download_button( 
            label="⌃ Export Potential scrap list to Excel",
            data=towrite.getvalue(),
            file_name="dead_materials_potential_scrap.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

    elif active_tab == "PROJECT IMPACT":
        st.subheader("PROJECT IMPACT - BOM Analysis")
        if uploaded_bom is not None:
            try:
                # Load sheet 'Existing_structure' and remove duplicate 'SAP reference'
                existing_df = pd.read_excel(uploaded_bom, sheet_name="Existing_structure")
                if "SAP reference" in existing_df.columns:
                    existing_unique = existing_df.drop_duplicates(subset=["SAP reference"])
                else:
                    existing_unique = existing_df.drop_duplicates()

                # Load sheet 'New_structure' and remove duplicate 'New BOM'
                new_df = pd.read_excel(uploaded_bom, sheet_name="New_structure")
                if "New BOM" in new_df.columns:
                    new_unique = new_df.drop_duplicates(subset=["New BOM"])
                else:
                    new_unique = new_df.drop_duplicates()

                current_stock_val = 0.0
                new_stock_val = 0.0

                if "Current Stock value" in existing_unique.columns:
                    current_stock_val = existing_unique["Current Stock value"].sum()
                else:
                    st.warning("Column 'Current Stock value' not found in Existing_structure.")

                if "New Stock value" in new_unique.columns:
                    new_stock_val = new_unique["New Stock value"].sum()
                else:
                    st.warning("Column 'New Stock value' not found in New_structure.")

                # Build comparative structure DataFrame
                impact_data = pd.DataFrame({
                    "Structure": ["Current Stock Value", "New Stock Value"],
                    "Stock Value": [current_stock_val, new_stock_val]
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
                    title="<b>Comparison of BOM Stock Values (Unique References Only)</b>",
                    plot_bgcolor="rgba(0,0,0,0)",
                    paper_bgcolor="rgba(0,0,0,0)",
                    xaxis_title="",
                    yaxis_title="Total Stock Value",
                    yaxis=dict(
                        showgrid=True,
                        gridcolor="rgba(235,235,235,1)",
                        tickformat="$.2s"
                    ),
                    margin=dict(t=50, b=50, l=50, r=50),
                    height=500
                )

                metric_col1, metric_col2 = st.columns(2)
                with metric_col1:
                    st.metric("Total Current Stock Value", f"${current_stock_val:,.2f}")
                with metric_col2:
                    st.metric("Total New Stock Value", f"${new_stock_val:,.2f}", delta=f"${new_stock_val - current_stock_val:,.2f}", delta_color="inverse")

                st.plotly_chart(fig_impact, use_container_width=True)
            except Exception as e:
                st.error(f"An error occurred while processing the BOM file: {e}")
        else:
            st.info("Please upload the 'Impacted BOM' Excel file in the sidebar to review the analysis.")

    elif active_tab == "LOREPSUM 3":
        st.subheader("LOREPSUM 3 Details")
        
    elif active_tab == "LOREPSUM 4":
        st.subheader("LOREPSUM 4")
