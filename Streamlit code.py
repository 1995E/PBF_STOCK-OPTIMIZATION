import streamlit as st
import pandas as pd
from io import BytesIO

# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Material & Procurement Tracking Dashboard",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ============================================================
# CUSTOM CSS
# ============================================================

st.markdown("""
<style>
    .main-title {
        font-size: 30px;
        font-weight: bold;
        color: #1F4E79;
        margin-bottom: 5px;
    }

    .subtitle {
        font-size: 15px;
        color: #666666;
        margin-bottom: 25px;
    }

    div[data-testid="stMetric"] {
        background-color: #F0F4F8;
        border-radius: 10px;
        padding: 15px;
        border: 1px solid #DCE3EA;
    }

    div[data-testid="stMetricLabel"] {
        color: #34495E;
    }
</style>
""", unsafe_allow_html=True)

# ============================================================
# SESSION STATE
# ============================================================

FILE_CATEGORIES = {
    "Tracking WO": "tracking_wo",
    "Material Overview per Plant": "material_plant",
    "Material Overview per Price and Valuation Type": "material_price",
    "Tracking PR": "tracking_pr",
    "Tracking PO": "tracking_po"
}

if "uploaded_data" not in st.session_state:
    st.session_state.uploaded_data = {}

# ============================================================
# EXCEL EXPORT FUNCTION
# ============================================================

def convert_df_to_excel(df):

    output = BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(
            writer,
            index=False,
            sheet_name="Filtered Data"
        )

    return output.getvalue()

# ============================================================
# EXCEL FILE READING
# ============================================================

@st.cache_data(show_spinner=False)
def load_excel_file(file_bytes, file_name, sheet_name):

    file_buffer = BytesIO(file_bytes)

    engine = (
        "xlrd"
        if file_name.lower().endswith(".xls")
        else "openpyxl"
    )

    df = pd.read_excel(
        file_buffer,
        sheet_name=sheet_name,
        engine=engine
    )

    return df


@st.cache_data(show_spinner=False)
def get_excel_sheets(file_bytes, file_name):

    engine = (
        "xlrd"
        if file_name.lower().endswith(".xls")
        else "openpyxl"
    )

    excel_file = pd.ExcelFile(
        BytesIO(file_bytes),
        engine=engine
    )

    return excel_file.sheet_names

# ============================================================
# FILE MANAGEMENT FUNCTION
# ============================================================

def file_management_tab(tab_name, storage_key):

    st.subheader(tab_name)

    st.markdown(
        f"Upload and manage the Excel dataset for **{tab_name}**."
    )

    uploaded_file = st.file_uploader(
        "Upload Excel File",
        type=["xlsx", "xls"],
        key=f"upload_{storage_key}"
    )

    # --------------------------------------------------------
    # UPLOAD FILE
    # --------------------------------------------------------

    if uploaded_file is not None:

        file_bytes = uploaded_file.getvalue()

        try:

            sheet_names = get_excel_sheets(
                file_bytes,
                uploaded_file.name
            )

            selected_sheet = st.selectbox(
                "Select Excel Worksheet",
                sheet_names,
                key=f"sheet_{storage_key}"
            )

            if st.button(
                "Import / Update Data",
                key=f"import_{storage_key}",
                type="primary"
            ):

                with st.spinner("Importing Excel data..."):

                    df = load_excel_file(
                        file_bytes,
                        uploaded_file.name,
                        selected_sheet
                    )

                    st.session_state.uploaded_data[storage_key] = {
                        "data": df,
                        "filename": uploaded_file.name,
                        "sheet": selected_sheet
                    }

                st.success(
                    f"{uploaded_file.name} imported successfully!"
                )

        except Exception as e:

            st.error(f"Error reading Excel file: {e}")

    # --------------------------------------------------------
    # DISPLAY IMPORTED DATA
    # --------------------------------------------------------

    if storage_key in st.session_state.uploaded_data:

        stored_info = st.session_state.uploaded_data[storage_key]

        df = stored_info["data"]

        st.divider()

        st.success(
            f"Active dataset: {stored_info['filename']}"
        )

        st.caption(
            f"Worksheet: {stored_info['sheet']}"
        )

        # ----------------------------------------------------
        # KPI METRICS
        # ----------------------------------------------------

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric(
                "Total Records",
                f"{len(df):,}"
            )

        with col2:
            st.metric(
                "Total Columns",
                len(df.columns)
            )

        with col3:
            st.metric(
                "Missing Values",
                f"{df.isna().sum().sum():,}"
            )

        st.divider()

        # ----------------------------------------------------
        # DATA FILTERING
        # ----------------------------------------------------

        st.markdown("### 🔎 Search & Filter")

        filter_col1, filter_col2 = st.columns([1, 2])

        with filter_col1:

            selected_column = st.selectbox(
                "Select Column",
                ["All Columns"] + df.columns.tolist(),
                key=f"filter_column_{storage_key}"
            )

        with filter_col2:

            search_value = st.text_input(
                "Search Value",
                placeholder="Enter a value to search...",
                key=f"search_{storage_key}"
            )

        filtered_df = df.copy()

        if search_value:

            if selected_column == "All Columns":

                mask = (
                    filtered_df
                    .astype(str)
                    .apply(
                        lambda col: col.str.contains(
                            search_value,
                            case=False,
                            na=False,
                            regex=False
                        )
                    )
                    .any(axis=1)
                )

                filtered_df = filtered_df[mask]

            else:

                mask = (
                    filtered_df[selected_column]
                    .astype(str)
                    .str.contains(
                        search_value,
                        case=False,
                        na=False,
                        regex=False
                    )
                )

                filtered_df = filtered_df[mask]

        # ----------------------------------------------------
        # DATA PREVIEW
        # ----------------------------------------------------

        st.markdown("### 📋 Data Preview")

        st.caption(
            f"Displaying {len(filtered_df):,} of {len(df):,} records"
        )

        st.dataframe(
            filtered_df,
            use_container_width=True,
            hide_index=True,
            height=450
        )

        # ----------------------------------------------------
        # DOWNLOAD DATA
        # ----------------------------------------------------

        st.markdown("### 📥 Export Data")

        excel_data = convert_df_to_excel(filtered_df)

        st.download_button(
            label="Download Filtered Excel",
            data=excel_data,
            file_name=f"{storage_key}_filtered.xlsx",
            mime=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            ),
            key=f"download_{storage_key}"
        )

        # ----------------------------------------------------
        # REMOVE DATA
        # ----------------------------------------------------

        st.divider()

        if st.button(
            "🗑️ Remove Imported Dataset",
            key=f"remove_{storage_key}"
        ):

            del st.session_state.uploaded_data[storage_key]

            st.rerun()

    else:

        st.info(
            "No dataset imported yet. Upload an Excel file to begin."
        )

# ============================================================
# SIDEBAR
# ============================================================

with st.sidebar:

    st.title("📊 Data Management")

    st.markdown(
        "Material, Work Order and Procurement Tracking"
    )

    st.divider()

    st.subheader("Dataset Status")

    for name, key in FILE_CATEGORIES.items():

        if key in st.session_state.uploaded_data:

            st.success(f"✅ {name}")

        else:

            st.warning(f"⚪ {name}")

    st.divider()

    imported_count = sum(
        key in st.session_state.uploaded_data
        for key in FILE_CATEGORIES.values()
    )

    st.metric(
        "Datasets Imported",
        f"{imported_count} / 5"
    )

# ============================================================
# MAIN DASHBOARD
# ============================================================

st.markdown(
    '<div class="main-title">'
    'Material & Procurement Tracking Dashboard'
    '</div>',
    unsafe_allow_html=True
)

st.markdown(
    '<div class="subtitle">'
    'Centralized Excel Data Management Platform'
    '</div>',
    unsafe_allow_html=True
)

# ============================================================
# CREATE FIVE TABS
# ============================================================

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "🔧 Tracking WO",
    "🏭 Material Overview per Plant",
    "💰 Material Price & Valuation",
    "📑 Tracking PR",
    "📦 Tracking PO"
])

# ============================================================
# TAB 1 - TRACKING WO
# ============================================================

with tab1:

    file_management_tab(
        "Tracking WO",
        "tracking_wo"
    )

# ============================================================
# TAB 2 - MATERIAL OVERVIEW PER PLANT
# ============================================================

with tab2:

    file_management_tab(
        "Material Overview per Plant",
        "material_plant"
    )

# ============================================================
# TAB 3 - MATERIAL PRICE AND VALUATION
# ============================================================

with tab3:

    file_management_tab(
        "Material Overview per Price and Valuation Type",
        "material_price"
    )

# ============================================================
# TAB 4 - TRACKING PR
# ============================================================

with tab4:

    file_management_tab(
        "Tracking PR",
        "tracking_pr"
    )

# ============================================================
# TAB 5 - TRACKING PO
# ============================================================

with tab5:

    file_management_tab(
        "Tracking PO",
        "tracking_po"
    )

# ============================================================
# FOOTER
# ============================================================

st.divider()

st.caption(
    "Material & Procurement Tracking Dashboard | "
    "Developed with Streamlit"
)
