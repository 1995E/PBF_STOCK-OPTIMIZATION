import streamlit as st
import pandas as pd

# ==========================================
# PAGE CONFIGURATION
# ==========================================

st.set_page_config(
    page_title="WO & Procurement Tracking",
    page_icon="📊",
    layout="wide"
)

# ==========================================
# APPLICATION TITLE
# ==========================================

st.title("📊 WO & Procurement Tracking Dashboard")

st.markdown(
    """
    Upload the five required Excel reports to begin
    Work Order, Material, PR, and PO analysis.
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
# FILE UPLOAD SECTION
# ==========================================

st.header("📁 Upload Excel Reports")

uploaded_files = {}

col1, col2 = st.columns(2)

for index, (file_name, file_key) in enumerate(
    required_files.items()
):

    target_col = col1 if index % 2 == 0 else col2

    with target_col:

        st.subheader(file_name)

        uploaded_file = st.file_uploader(
            f"Upload {file_name}",
            type=["xlsx", "xls"],
            key=file_key
        )

        if uploaded_file is not None:

            uploaded_files[file_key] = uploaded_file

            st.success(
                f"✅ {uploaded_file.name} uploaded"
            )

        else:

            st.warning("⚠️ File not uploaded")

# ==========================================
# UPLOAD PROGRESS
# ==========================================

st.divider()

st.header("📈 Upload Progress")

total_files = len(required_files)
uploaded_count = len(uploaded_files)

progress = uploaded_count / total_files

st.progress(progress)

st.info(
    f"{uploaded_count} of {total_files} files uploaded"
)

# ==========================================
# PROCESS EXCEL FILES
# ==========================================

if uploaded_count == total_files:

    st.success("✅ All five Excel files uploaded!")

    if st.button(
        "🚀 Process Excel Files",
        type="primary",
        use_container_width=True
    ):

        st.session_state.uploaded_data = {}
        st.session_state.processed = False

        with st.spinner("Reading Excel files..."):

            try:

                for file_name, file_key in required_files.items():

                    uploaded_file = uploaded_files[file_key]

                    uploaded_file.seek(0)

                    excel_file = pd.ExcelFile(uploaded_file)

                    # Read all worksheets
                    sheets = {}

                    for sheet in excel_file.sheet_names:

                        df = pd.read_excel(
                            excel_file,
                            sheet_name=sheet
                        )

                        sheets[sheet] = df

                    st.session_state.uploaded_data[
                        file_key
                    ] = sheets

                st.session_state.processed = True

                st.success(
                    "✅ All Excel files processed successfully!"
                )

            except Exception as e:

                st.error(f"Error processing files: {e}")

else:

    st.warning(
        "Please upload all five Excel files before processing."
    )

# ==========================================
# DATA PREVIEW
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

# ==========================================
# FOOTER
# ==========================================

st.divider()

st.caption(
    "WO & Procurement Tracking System | Streamlit"
)
