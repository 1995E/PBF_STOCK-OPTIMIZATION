import streamlit as st
import pandas as pd

# ==========================================
# PAGE CONFIGURATION
# ==========================================

st.set_page_config(
    page_title="WO & Procurement Tracking",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ==========================================
# APPLICATION TITLE
# ==========================================

st.title("📊 WO & Procurement Tracking Dashboard")

st.markdown(
    """
    Upload the five required Excel reports using the sidebar
    to begin Work Order, Material, PR, and PO analysis.
    """
)

st.divider()

# ==========================================
# REQUIRED EXCEL FILES
# ==========================================

required_files = {
    "Tracking WO": "tracking_wo",
    "Material Overview per Plant": "material_plant",
    "Material Overview per Price and Valuation Type": "material_price",
    "Tracking PR": "tracking_pr",
    "Tracking PO": "tracking_po"
}

# ==========================================
# SESSION STATE
# ==========================================

if "uploaded_data" not in st.session_state:
    st.session_state.uploaded_data = {}

if "processed" not in st.session_state:
    st.session_state.processed = False

# ==========================================
# SIDEBAR - FILE UPLOAD SECTION
# ==========================================

uploaded_files = {}

with st.sidebar:

    st.title("📁 Import Excel Files")

    st.markdown("Upload the five required reports.")

    st.divider()

    for file_name, file_key in required_files.items():

        st.subheader(file_name)

        uploaded_file = st.file_uploader(
            f"Upload {file_name}",
            type=["xlsx", "xls"],
            key=file_key
        )

        if uploaded_file is not None:

            uploaded_files[file_key] = uploaded_file

            st.success(f"✅ {uploaded_file.name}")

        else:

            st.warning("⚠️ Not uploaded")

    # ======================================
    # SIDEBAR UPLOAD PROGRESS
    # ======================================

    st.divider()

    st.subheader("📈 Upload Progress")

    total_files = len(required_files)
    uploaded_count = len(uploaded_files)

    progress = uploaded_count / total_files

    st.progress(progress)

    st.info(
        f"{uploaded_count} of {total_files} files uploaded"
    )

    # ======================================
    # SIDEBAR PROCESS BUTTON
    # ======================================

    if uploaded_count == total_files:

        process_button = st.button(
            "🚀 Process Excel Files",
            type="primary",
            use_container_width=True
        )

    else:

        process_button = False

        st.warning("Upload all five files to continue.")

# ==========================================
# RESET PROCESSED DATA IF FILES CHANGE
# ==========================================

file_signatures = {
    key: (file.name, file.size)
    for key, file in uploaded_files.items()
}

if st.session_state.get("file_signatures") != file_signatures:
    st.session_state.processed = False
    st.session_state.uploaded_data = {}
    st.session_state.file_signatures = file_signatures

# ==========================================
# MAIN PAGE - PROCESS EXCEL FILES
# ==========================================

st.header("📊 Data Processing")

if process_button:

    st.session_state.uploaded_data = {}
    st.session_state.processed = False

    with st.spinner("Reading Excel files..."):

        try:

            for file_name, file_key in required_files.items():

                uploaded_file = uploaded_files[file_key]

                uploaded_file.seek(0)

                excel_file = pd.ExcelFile(uploaded_file)

                sheets = {}

                for sheet in excel_file.sheet_names:

                    df = pd.read_excel(
                        excel_file,
                        sheet_name=sheet
                    )

                    sheets[sheet] = df

                st.session_state.uploaded_data[file_key] = sheets

            st.session_state.processed = True

            st.success(
                "✅ All five Excel files processed successfully!"
            )

        except Exception as e:

            st.session_state.uploaded_data = {}
            st.session_state.processed = False
            st.error(f"Error processing files: {e}")

# ==========================================
# MAIN PAGE - DATA PREVIEW
# ==========================================

if st.session_state.processed:

    st.divider()

    st.header("🔎 Excel Data Preview")

    selected_report = st.selectbox(
        "Select Report",
        list(required_files.keys())
    )

    selected_key = required_files[selected_report]

    sheets = st.session_state.uploaded_data[selected_key]

    selected_sheet = st.selectbox(
        "Select Worksheet",
        list(sheets.keys())
    )

    df = sheets[selected_sheet]

    # ======================================
    # DATA INFORMATION
    # ======================================

    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric(
            "Total Rows",
            f"{len(df):,}"
        )

    with col2:
        st.metric(
            "Total Columns",
            len(df.columns)
        )

    with col3:
        st.metric(
            "Worksheets",
            len(sheets)
        )

    # ======================================
    # DATA TABLE
    # ======================================

    st.subheader("Data Preview")

    st.dataframe(
        df.head(100),
        use_container_width=True
    )

    # ======================================
    # COLUMN INFORMATION
    # ======================================

    with st.expander("View Column Names"):

        st.write(df.columns.tolist())

    # ======================================
    # DOWNLOAD DATA
    # ======================================

    csv = df.to_csv(index=False).encode("utf-8-sig")

    st.download_button(
        label="⬇️ Download Selected Data as CSV",
        data=csv,
        file_name=f"{selected_key}_{selected_sheet}.csv",
        mime="text/csv"
    )

else:

    st.info(
        "👈 Upload all five Excel files in the sidebar "
        "and click 'Process Excel Files' to begin."
    )

# ==========================================
# FOOTER
# ==========================================

st.divider()

st.caption(
    "WO & Procurement Tracking System | Streamlit"
)
