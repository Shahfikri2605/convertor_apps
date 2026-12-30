import streamlit as st
import pdfplumber
import pandas as pd
import google.generativeai as genai
import json
import tempfile
import os
from io import BytesIO
import qr_invoices
import gspread
from oauth2client.service_account import ServiceAccountCredentials
import tfp_processor
import maslee_processor
import aeon_processor  
import urban_processor
import jaya_processor
import isetan_processor
import kastam_processor
import boost
import pbb_processor
import data_cleaner
import lazada_processor
import sales_report
import ntuc_sales
import bgcp
import aeon_uuid_processor
import cs_giant_processor
import ntuc_batch_po_processor
import importlib
import cs_giant_processor
import po_report_jb
import ewallet
import ss_sales_combine
import staging_transfer
import everrise_po_processor
import ryans_po_processor

# Force Python to use the latest code in cs_giant_processor.py
importlib.reload(cs_giant_processor)

GENAI_API_KEY = st.secrets["Gen_API"]["API_KEY"]

genai.configure(api_key=GENAI_API_KEY)
model = genai.GenerativeModel('gemini-3-flash-preview')

@st.cache_resource
def get_gspread_client():
    scope = ['https://spreadsheets.google.com/feeds', 'https://www.googleapis.com/auth/drive']
    creds = ServiceAccountCredentials.from_json_keyfile_dict(st.secrets["gcp_service_account"], scope)
    return gspread.authorize(creds)

def make_url(sheet_id):
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"

@st.cache_data(ttl=600)
def load_google_sheet(url, sheet_name=0):
    try:
        client = get_gspread_client()
        sheet = client.open_by_url(url)
        if isinstance(sheet_name, str): worksheet = sheet.worksheet(sheet_name)
        else: worksheet = sheet.get_worksheet(sheet_name)
        data = worksheet.get_all_values()
        return pd.DataFrame(data)
    except Exception as e: 
        print(f"Error loading {sheet_name}: {e}")
        return None

def main_app_interface(authenticator, name, permissions):
# --- PAGE SETUP ---
    st.title("🤖 Zenxin Data Extractor")

    if "master_data" not in st.session_state:
        st.session_state.master_data =[]

    if "qr_data" not in st.session_state:
        st.session_state.qr_data = None

    # --- SIDEBAR INPUTS ---
    with st.sidebar:
        st.write(f"👤 User: **{name}**")
        authenticator.logout('Logout', 'sidebar')
        st.divider()
        st.header("Settings")
        mode = st.radio("Select Mode", ["Standard Extraction", "Invoice with QR (UUID)", "Maslee", "Aeon Invoice(UUID)", "Aeon Sales & Commission", "TFP/Global", "Urban (AI)", "Jaya Grocer (AI)", "iSetan (AI)","Kastam (AI)","Boost","Public Bank (PBB)","Data Cleaner (Excel)","Lazada Payout Combiner", "JB Sales Report","NTUC combiner","BGCP","Cold Storage / Giant (SG)","NTUC Batch PO Combiner","PO Report JB","E-Wallet(Combine)","SS Sales Combine","SK Transfer to Item Journal","Everrise PO","Ryan's Grocery PO"], index=0)

        st.markdown("---")

        if len(st.session_state.master_data) > 0:
            st.write(f"📊 **{len(st.session_state.master_data)} rows currently loaded.**")
            if st.button("🗑️ Clear All Data", type="secondary"):
                st.session_state.master_data =[]
                st.rerun()
        st.markdown("---")

        if mode == "Standard Extraction":
            fields = st.text_area(
                "Fields to Extract", 
                value="E.g Invoice No, Date, Description, Quantity, Total Amount",
                height=100
            )
            force_ocr = st.checkbox("Force Vision Mode", help="Use for scans/images")

    # --- MAIN LOGIC ---
    uploaded_files = st.file_uploader("Choose a PDF file", type="pdf",accept_multiple_files=True)

    if uploaded_files is not None:
        
        # === MODE 1: QR INVOICE (NEW LOGIC) ===
        if mode == "Invoice with QR (UUID)":
            st.info("ℹ️ Mode: Invoice with QR (Scans QR -> LHDN UUID).")
            
            if st.button("Extract Data (QR Mode)", type="primary"):
                progress_bar = st.progress(0)
                status_text = st.empty()
                
              
                for i, file_obj in enumerate(uploaded_files):
                    status_text.text(f"Processing file {i+1}/{len(uploaded_files)}: {file_obj.name}...")
                    
                    try:
                        
                        rows = qr_invoices.process_single_invoice(
                            file_obj.getvalue(), 
                            file_obj.name, 
                            GENAI_API_KEY
                        )
                        
                        if rows:
                            st.session_state.master_data.extend(rows)
                        else:
                            st.error(f"Failed to extract: {file_obj.name}")
                            
                    except Exception as e:
                        st.error(f"Error on {file_obj.name}: {e}")
                    
                    progress_bar.progress((i+1)/len(uploaded_files))
                
                status_text.text("✅ Batch processing complete!")
                st.rerun()
        
        elif mode == "TFP/Global":
            st.info("ℹ️ Mode: TFP Retail / Global Report Extraction (Specific Format).")
            
            if st.button("Extract TFP Data", type="primary"):
                with st.spinner("Processing large file... Please wait, do not refresh."):
                    progress_bar = st.progress(0)
                    status_text = st.empty()
                    
                    for i, file_obj in enumerate(uploaded_files):
                        status_text.text(f"Processing {file_obj.name}...")
                        
                        # Call the new function
                        rows = tfp_processor.process_tfp_pdf(file_obj.getvalue(), file_obj.name)
                        
                        if rows:
                            st.session_state.master_data.extend(rows)
                        else:
                            st.warning(f"No data found in {file_obj.name}")
                        
                        progress_bar.progress((i + 1) / len(uploaded_files))
                    
                    status_text.text("✅ TFP Processing Complete!")
                    st.rerun()

        elif mode == "Maslee":
            st.info("ℹ️ Mode: Maslee/Retail (Regex + AI Fallback).")
            
            if st.button("Extract Maslee Data", type="primary"):
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                for i, file_obj in enumerate(uploaded_files):
                    status_text.text(f"Processing {file_obj.name}...")
                    
                    # Call the new function
                    rows = maslee_processor.extract_data_from_pdf(
                        file_obj.getvalue(), 
                        file_obj.name,
                        GENAI_API_KEY
                    )
                    
                    if rows:
                        st.session_state.master_data.extend(rows)
                    else:
                        st.warning(f"No data found in {file_obj.name}")
                    
                    progress_bar.progress((i + 1) / len(uploaded_files))
                
                status_text.text("✅ Maslee Processing Complete!")
                st.rerun()
        elif mode =="Aeon Sales & Commission":
            st.info("ℹ️ Mode: AEON (Auto-aggregates Invoices by Store). Output has multiple sheets.")
            
            if st.button("Process AEON Files", type="primary"):
                all_dfs = []
                file_summary = []
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                # 1. Extract Raw Data from all files
                for i, file_obj in enumerate(uploaded_files):
                    status_text.text(f"Scanning {file_obj.name}...")
                    try:
                        df = aeon_processor.extract_aeon_raw_data(file_obj.getvalue(), file_obj.name)
                        if not df.empty:
                            df['SOURCE_FILE'] = file_obj.name
                            all_dfs.append(df)
                            file_summary.append((file_obj.name, len(df)))
                        else:
                            file_summary.append((file_obj.name, 0))
                    except Exception as e:
                        file_summary.append((file_obj.name, f"Error: {e}"))
                    
                    progress_bar.progress((i + 1) / len(uploaded_files))

                # 2. Process & Generate Excel
                if all_dfs:
                    combined_df = pd.concat(all_dfs, ignore_index=True)
                    excel_data, preview_df = aeon_processor.generate_aeon_excel(combined_df, file_summary)
                    
                    st.success("✅ AEON Processing Complete!")
                    
                    # Display Preview (Just the Invoice Sheet)
                    if not preview_df.empty:
                        st.subheader("Preview (INVOICE Sheet)")
                        st.dataframe(preview_df, use_container_width=True)
                    
                    # Download Button
                    st.download_button(
                        label="📥 Download AEON Report (Multi-Sheet)",
                        data=excel_data.getvalue(),
                        file_name="AEON_Consolidated_Report.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
                else:
                    st.error("No valid AEON data found in uploaded files.")
        elif mode == "SK Transfer to Item Journal":
            st.info("ℹ️ Mode: Convert SK Transfer to Item Journal with auto running Document No. (CON27-XXXX).")
            
            start_num = st.number_input("Starting Sequence No. (e.g. 1 for CON27-0001):", min_value=1, value=1, step=1)
            uploaded_file = st.file_uploader("Upload SK Transfer Excel File", type=["xlsx", "xls"], key="sk_transfer_uploader")
            
            if uploaded_file:
                if st.button("Convert to Item Journal", type="primary"):
                    with st.spinner("Generating journal lines and mapping running numbers..."):
                        excel_output, df_preview = staging_transfer.convert_sk_transfer_to_shah_stock(uploaded_file, start_seq=int(start_num))
                    
                    if not df_preview.empty:
                        st.success(f"✅ Generated {len(df_preview):,} journal lines! (Mapped {df_preview['Document No.'].nunique()} unique transfer documents)")
                        
                        # Metrics
                        c1, c2, c3 = st.columns(3)
                        c1.metric("Total Journal Entries", f"{len(df_preview):,}")
                        c1_docs = df_preview['Document No.'].unique()
                        c2.metric("First Document No.", c1_docs[0] if len(c1_docs) else "-")
                        c3.metric("Last Document No.", c1_docs[-1] if len(c1_docs) else "-")
                        
                        # Preview Table
                        st.subheader("Preview Item Journal")
                        st.dataframe(df_preview.head(20), use_container_width=True)
                        
                        # Download Button
                        st.download_button(
                            label="📥 Download Converted Stock Excel",
                            data=excel_output,
                            file_name="Converted_Stock_Journal.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )
        elif mode == "Urban (AI)":
            st.info("ℹ️ Mode: Urban Grocery (Full AI Scan + Cleaning).")

            if st.button("Extract Urban Data", type="primary"):
                progress_bar = st.progress(0)
                status_text = st.empty()

                for i, file_obj in enumerate(uploaded_files):
                    status_text.text(f"Uploading & Scanning {file_obj.name} with AI ..")

                    rows = urban_processor.process_urban_pdf(
                        file_obj.getvalue(),
                        file_obj.name,
                        GENAI_API_KEY
                    )

                    if rows:
                        st.session_state.master_data.extend(rows)
                    else:
                        st.warning(f"No data found in {file_obj.name}")
                    progress_bar.progress((i+1)/len(uploaded_files))
                
                status_text.text("✅ Urban Processing Complete!")
                st.rerun()
        elif mode == "Jaya Grocer (AI)":
            st.info("ℹ️ Mode: Jaya Grocer (ZA02 Consignment). Includes Auto-Total Calculation.")
            
            if st.button("Extract Jaya Data", type="primary"):
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                for i, file_obj in enumerate(uploaded_files):
                    status_text.text(f"Processing {file_obj.name}...")
                    
                    # Call the new function
                    rows = jaya_processor.process_jaya_pdf(
                        file_obj.getvalue(), 
                        file_obj.name,
                        GENAI_API_KEY
                    )
                    
                    if rows:
                        st.session_state.master_data.extend(rows)
                    else:
                        st.warning(f"No data found in {file_obj.name}")
                    
                    progress_bar.progress((i + 1) / len(uploaded_files))
                
                status_text.text("✅ Jaya Processing Complete!")
                st.rerun()
        elif mode == "iSetan (AI)":
            st.info("ℹ️ Mode: iSetan (Extracts Item Code, Name, Qty, Unit Price).")
            
            if st.button("Extract iSetan Data", type="primary"):
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                for i, file_obj in enumerate(uploaded_files):
                    status_text.text(f"Processing {file_obj.name}...")
                    
                    # Call the new function
                    rows = isetan_processor.process_isetan_pdf(
                        file_obj.getvalue(), 
                        file_obj.name,
                        GENAI_API_KEY
                    )
                    
                    if rows:
                        st.session_state.master_data.extend(rows)
                    else:
                        st.warning(f"No data found in {file_obj.name}")
                    
                    progress_bar.progress((i + 1) / len(uploaded_files))
                
                status_text.text("✅ iSetan Processing Complete!")
                st.rerun()
        elif mode == "Kastam (AI)":
            st.info("ℹ️ Mode: Kastam (Page-by-Page Scan). SLOW but Safe.")
            
            if st.button("Extract All Custom PDFs", type="primary"):
                progress_bar = st.progress(0)
                
                for i, file_obj in enumerate(uploaded_files):
                    st.write(f"Processing: {file_obj.name}")
                    
                    # Call the processor
                    new_rows = kastam_processor.process_custom_invoice(
                        file_obj.getvalue(), 
                        file_obj.name, 
                        GENAI_API_KEY
                    )
                    
                    if new_rows:
                        df_temp = pd.DataFrame(new_rows)
                        
                        # --- CRITICAL: Numeric Conversion to avoid TypeErrors ---
                        # This fixes the 'str' and 'float' subtraction error
                        df_temp["Amount"] = pd.to_numeric(df_temp["Amount"], errors='coerce').fillna(0.0)
                        df_temp["Qty"] = pd.to_numeric(df_temp["Qty"], errors='coerce').fillna(0.0)
                        
                        # Dynamic Validation Check
                        # If you have an 'expected_total' variable, you can use it here
                        st.success(f"✅ Extracted {len(new_rows)} rows from {file_obj.name}")
                        st.session_state.master_data.extend(df_temp.to_dict('records'))
                    
                    progress_bar.progress((i + 1) / len(uploaded_files))
                st.rerun()
        elif mode == "Boost":
            st.info("ℹ️ Mode: Boost (Combines CSVs + Formats Table).")

            # --- Boost Specific Inputs ---
            col1, col2 = st.columns(2)
            with col1:
                report_month = st.text_input("Report Month", value="JAN 2026")
                outlet_name = st.text_input("Outlet Name", value="CHENG OUTLET")
            with col2:
                company_name = st.text_input("Company Name", value="ZENXIN AGRI-ORGANIC FOOD (MELAKA) SDN BHD")
                bank_account = st.text_input("Bank Details", value="OCBC - 715-110808-8")
            
            # --- Override File Uploader for CSV ---
            # Note: The main uploader is for PDF. We can show a second one or tell user to use PDF uploader (if we change allowed types).
            # BETTER UX: Add a specific CSV uploader inside this block.
            boost_files = st.file_uploader("Choose Boost CSV files", accept_multiple_files=True, type=['csv'], key="boost_uploader")

            if boost_files:
                if st.button("Process Boost Files", type="primary"):
                    try:
                        # Call Processor
                        excel_data, preview_df = boost.process_boost_files(
                            boost_files, 
                            report_month, 
                            outlet_name, 
                            company_name, 
                            bank_account
                        )
                        
                        if excel_data:
                            st.success("✅ Boost Processing Complete!")
                            
                            st.subheader("Preview Data")
                            st.dataframe(preview_df.head(), use_container_width=True)
                            
                            file_name = f"Boost_Table_{report_month.replace(' ', '_')}.xlsx"
                            
                            st.download_button(
                                label="📥 Download Formatted Excel",
                                data=excel_data.getvalue(),
                                file_name=file_name,
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                            )
                        else:
                            st.error("No valid transactions found in the uploaded CSVs.")
                            
                    except Exception as e:
                        st.error(f"Error: {e}")
        elif mode == "Public Bank (PBB)":
            #st.info("ℹ️ Mode: Public Bank (Combines Multiple PDFs -> Formats like Boost Table).")

            # --- Inputs ---
            col1, col2 = st.columns(2)
            with col1:
                report_month = st.text_input("Report Month", value="DEC 2025")
                outlet_name = st.text_input("Outlet Name", value="CHENG OUTLET")
            with col2:
                company_name = st.text_input("Company Name", value="ZENXIN AGRI-ORGANIC FOOD (MELAKA) SDN BHD")
                bank_account = st.text_input("Bank Details", value="OCBC - 715-110808-8")
            
            # Use main uploader
            if uploaded_files:
                if st.button("Process Public Bank Files", type="primary"):
                    try:
                        # FIX: Pass 'uploaded_files' (the whole list), not just one file
                        excel_data, preview_df = pbb_processor.process_publicbank_files(
                            uploaded_files,
                            report_month,
                            outlet_name,
                            company_name,
                            bank_account
                        )
                        
                        if excel_data:
                            st.success(f"✅ Combined {len(uploaded_files)} files successfully!")
                            
                            st.subheader(f"Preview Data ({len(preview_df)} transactions)")
                            st.dataframe(preview_df, use_container_width=True)
                            
                            file_name = f"PublicBank_Table_{report_month.replace(' ', '_')}.xlsx"
                            
                            st.download_button(
                                label="📥 Download Formatted Excel",
                                data=excel_data.getvalue(),
                                file_name=file_name,
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                            )
                        else:
                            st.error("No valid transactions found.")
                            
                    except Exception as e:
                        st.error(f"Error: {e}")
            else:
                st.warning("Please upload PDF files above.")
        elif mode == "Data Cleaner (Excel)":
            st.header("🧹 Data Cleaning Tool")
            st.write("Upload raw data files (CSV/Excel) to clean and merge them.")
            
           # Uploader specifically for Excel/CSV
            global_files = st.file_uploader(
                "Upload Global Consignment Reports (Excel or CSV)", 
                accept_multiple_files=True, 
                type=['xlsx', 'xls', 'csv'],
                key="global_uploader"
            )

            if global_files:
                if st.button("Clean and Combine Reports", type="primary"):
                    with st.spinner("Cleaning data..."):
                        try:
                            # Call the Processor
                            excel_data, preview_df = data_cleaner.process_global_excel(global_files)
                            
                            if excel_data is not None:
                                st.success(f"✅ Successfully cleaned {len(preview_df)} rows!")
                                
                                # Show Preview
                                st.subheader("Preview Cleaned Data")
                                st.dataframe(preview_df.head(10), use_container_width=True)
                                
                                # Download Button
                                st.download_button(
                                    label="📥 Download Cleaned Excel",
                                    data=excel_data.getvalue(),
                                    file_name="Extracted_Global_Consignment.xlsx",
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                                )
                            else:
                                st.error("No valid data found. Make sure the file matches the expected layout.")
                                
                        except Exception as e:
                            st.error(f"An error occurred: {e}")
            else:
                st.warning("Please upload Excel/CSV files above.")
        elif mode == "Lazada Payout Combiner":
            st.info("ℹ️ Mode: Lazada. Combines weekly CSVs, removes junk columns, and generates a Summary Report.")

            # Custom Uploader for Lazada CSVs
            lazada_files = st.file_uploader(
                "Upload Lazada Transaction CSVs (Multiple Weeks)", 
                accept_multiple_files=True, 
                type=['csv','xlsx','xls'],
                key="lazada_uploader"
            )

            if lazada_files:
                if st.button("Combine Lazada Files", type="primary"):
                    with st.spinner("Merging weekly statements..."):
                        try:
                            # Call the Processor
                            excel_data, preview_df = lazada_processor.process_lazada_files(lazada_files)
                            
                            if excel_data is not None:
                                st.success(f"✅ Successfully combined {len(lazada_files)} weekly statements!")
                                
                                # Show Preview of Raw Data
                                st.subheader(f"Preview Combined Data ({len(preview_df)} rows)")
                                st.dataframe(preview_df.head(10), use_container_width=True)
                                
                                # Download Button
                                st.download_button(
                                    label="📥 Download Lazada Monthly Report (Excel)",
                                    data=excel_data.getvalue(),
                                    file_name="Lazada_Combined_Report.xlsx",
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                                )
                            else:
                                st.error("No valid data found in the uploaded files.")
                                
                        except Exception as e:
                            st.error(f"An error occurred: {e}")
            else:
                st.warning("Please upload Lazada CSV files above.")
        # === MODE 2: STANDARD EXTRACTION ===
        elif mode == "JB Sales Report":
            st.info("ℹ️ Mode: Zenxin Sales Report. Rule-based extraction (Fast & Free).")
            
            if st.button("Extract Sales Data", type="primary"):
                progress_bar = st.progress(0)
                all_dfs = [] # Collect the full DataFrames here to preserve headers
                
                for i, file_obj in enumerate(uploaded_files):
                    st.write(f"Processing: {file_obj.name}")
                    
                    try:
                        # Call the logic directly
                        df = sales_report.process_zenxin_sales_report(file_obj.getvalue(), file_obj.name)
                        if not df.empty:
                            all_dfs.append(df)
                        else:
                            st.warning(f"No data found in {file_obj.name}")
                            
                    except Exception as e:
                        st.error(f"Error on {file_obj.name}: {e}")
                    
                    progress_bar.progress((i + 1) / len(uploaded_files))
                
                if all_dfs:
                    # Combine all uploaded PDFs into one massive DataFrame
                    final_df = pd.concat(all_dfs, ignore_index=True)
                    
                    st.success("✅ Processing Complete!")
                    
                    # Show a quick preview to the user
                    st.subheader("Preview Data")
                    st.dataframe(final_df.head(15))
                    
                    # Generate the perfect Excel file in memory
                    excel_data = sales_report.export_to_excel_perfect_streamlit(final_df)
                    
                    # Create a specific download button just for this mode
                    st.download_button(
                        label="📥 Download Perfectly Formatted Excel",
                        data=excel_data,
                        file_name="Zenxin_Sales_Report_Formatted.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )

        elif mode == "BGCP":
            st.info("ℹ️ Mode: Zenxin Sales Report. Rule-based extraction (Fast & Free).")
            
            if st.button("Extract Sales Data", type="primary"):
                progress_bar = st.progress(0)
                all_dfs = [] # Collect the full DataFrames here to preserve headers
                
                for i, file_obj in enumerate(uploaded_files):
                    st.write(f"Processing: {file_obj.name}")
                    
                    try:
                        # Call the logic directly
                        df = bgcp.process_zenxin_sales_report(file_obj.getvalue(), file_obj.name)
                        if not df.empty:
                            all_dfs.append(df)
                        else:
                            st.warning(f"No data found in {file_obj.name}")
                            
                    except Exception as e:
                        st.error(f"Error on {file_obj.name}: {e}")
                    
                    progress_bar.progress((i + 1) / len(uploaded_files))
                
                if all_dfs:
                    # Combine all uploaded PDFs into one massive DataFrame
                    final_df = pd.concat(all_dfs, ignore_index=True)
                    
                    st.success("✅ Processing Complete!")
                    
                    # Show a quick preview to the user
                    st.subheader("Preview Data")
                    st.dataframe(final_df.head(15))
                    
                    # Generate the perfect Excel file in memory
                    excel_data = sales_report.export_to_excel_perfect_streamlit(final_df)
                    
                    # Create a specific download button just for this mode
                    st.download_button(
                        label="📥 Download Perfectly Formatted Excel",
                        data=excel_data,
                        file_name="Zenxin_Sales_Report_Formatted.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
        
        elif mode == "NTUC combiner":
            st.info("ℹ️ Mode: NTUC Combiner. Merges matching Quantity and Sales wide matrix reports.")
            
            # Custom distinct selection uploaders for clarity
            ntuc_qty_file = st.file_uploader("Upload NTUC Quantity CSV Report", type=['csv'], key="ntuc_q_upload")
            ntuc_sales_file = st.file_uploader("Upload NTUC Sales CSV Report", type=['csv'], key="ntuc_s_upload")
            
            if ntuc_qty_file and ntuc_sales_file:
                if st.button("Combine NTUC Reports", type="primary"):
                    with st.spinner("Processing files..."):
                        try:
                            final_df = ntuc_sales.process_ntuc_files(
                                ntuc_qty_file.getvalue(), 
                                ntuc_sales_file.getvalue()
                            )
                            
                            if not final_df.empty:
                                st.success("✅ Combined reports successfully!")
                                st.subheader("Preview Combined Data")
                                st.dataframe(final_df.head(15), use_container_width=True)
                                
                                # Generate downloadable formatted binary attachment
                                excel_data = ntuc_sales.export_to_excel_formatted(final_df)
                                
                                st.download_button(
                                    label="📥 Download Combined NTUC Report (Excel)",
                                    data=excel_data,
                                    file_name="NTUC_Combined_Sales_Report.xlsx",
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                                )
                            else:
                                st.error("No valid transactional rows matching values could be extracted.")
                        except Exception as e:
                            st.error(f"An processing error occurred: {e}")

        elif mode == "Aeon Invoice(UUID)":
            st.info("ℹ️ Mode : Aeon Invoice Extract UUID")
            
            if st.button("Process AEON Invoice Files", type="primary"):
                all_dfs = []
                file_summary = []
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                # 1. Extract Raw Data from all files
                for i, file_obj in enumerate(uploaded_files):
                    status_text.text(f"Scanning {file_obj.name}...")
                    try:
                        df = aeon_uuid_processor.extract_aeon_uuid_raw_data(file_obj.getvalue(), file_obj.name)
                        if not df.empty:
                            df['SOURCE_FILE'] = file_obj.name
                            all_dfs.append(df)
                            file_summary.append((file_obj.name, len(df)))
                        else:
                            file_summary.append((file_obj.name, 0))
                    except Exception as e:
                        file_summary.append((file_obj.name, f"Error: {e}"))
                    
                    progress_bar.progress((i + 1) / len(uploaded_files))

                # 2. Process & Generate Excel
                if all_dfs:
                    combined_df = pd.concat(all_dfs, ignore_index=True)
                    excel_data, preview_df = aeon_uuid_processor.generate_aeon_excel(combined_df, file_summary)
                    
                    st.success("✅ AEON Processing Complete!")
                    
                    # Display Preview (Just the Invoice Sheet)
                    if not preview_df.empty:
                        st.subheader("Preview (INVOICE Sheet)")
                        st.dataframe(preview_df, use_container_width=True)
                    
                    # Download Button
                    st.download_button(
                        label="📥 Download AEON Report (Multi-Sheet)",
                        data=excel_data.getvalue(),
                        file_name="AEON_Consolidated_Report.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
                else:
                    st.error("No valid AEON data found in uploaded files.")
        elif mode == "Cold Storage / Giant (SG)":
            st.info("ℹ️ Mode: Cold Storage / Giant Consignment Invoices (Full Header & Line Item Extraction).")
            
            if st.button("Extract Cold Storage / Giant Data", type="primary"):
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                for i, file_obj in enumerate(uploaded_files):
                    status_text.text(f"Processing ({i+1}/{len(uploaded_files)}): {file_obj.name}...")
                    try:
                        rows = cs_giant_processor.process_cs_giant_pdf(
                            file_obj.getvalue(), 
                            file_obj.name
                        )
                        if rows:
                            st.session_state.master_data.extend(rows)
                        else:
                            st.warning(f"No line items found in {file_obj.name}")
                    except Exception as e:
                        st.error(f"Error reading {file_obj.name}: {e}")
                    
                    progress_bar.progress((i + 1) / len(uploaded_files))
                
                status_text.text("✅ Processing complete!")
                st.rerun()

            st.divider()
            # --- DISPLAY & DYNAMIC COLUMN SELECTION LOGIC ---
            if len(st.session_state.master_data) > 0:
                st.subheader(f"📊 Extracted Data ({len(st.session_state.master_data)} Rows)")
                df = pd.DataFrame(st.session_state.master_data)
                all_cols = list(df.columns)
                
                # Preset Column Groups
                col_view = st.radio(
                    "Quick View Presets:",
                    ["Default (Items + Invoice + Logistics)", "All Fields", "Custom Selection"],
                    horizontal=True
                )

                preset_default = [
                    "Sold To", "Delivered To", "Invoice No", "Invoice Date", 
                    "DO No", "Delivery Date", "Order No", "Customer No", 
                    "Item Code", "Cust Item Code", "Description", "Qty", 
                    "Qty Price", "Amount", "Source File"
                ]

                if col_view == "Default (Items + Invoice + Logistics)":
                    selected_cols = [c for c in preset_default if c in all_cols]
                elif col_view == "All Fields":
                    selected_cols = all_cols
                else:
                    selected_cols = st.multiselect(
                        "Pick columns to include & reorder:",
                        options=all_cols,
                        default=[c for c in preset_default if c in all_cols]
                    )

                if not selected_cols:
                    st.warning("⚠️ Please select at least one column to display and export.")
                else:
                    filtered_df = df[selected_cols]
                    st.dataframe(filtered_df, use_container_width=True)

                    # Export filtered dataframe
                    output = BytesIO()
                    with pd.ExcelWriter(output, engine='openpyxl') as writer:
                        filtered_df.to_excel(writer, index=False)
                    
                    st.download_button(
                        label=f"📥 Download Excel ({len(selected_cols)} columns, {len(filtered_df)} rows)",
                        data=output.getvalue(),
                        file_name="CS_Giant_Consolidated.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
        elif mode == "NTUC Batch PO Combiner":
            st.info("ℹ️ Mode: NTUC Batch PO Combiner (Extracts every sheet/tab across uploaded files).")

            ntuc_batch_files = st.file_uploader(
                "Upload NTUC Batch PO Excel Files", 
                accept_multiple_files=True, 
                type=['xlsx', 'xls'],
                key="ntuc_batch_po_uploader"
            )

            if ntuc_batch_files:
                if st.button("Combine All Sheets & Files", type="primary"):
                    with st.spinner("Processing all sheets across workbooks..."):
                        try:
                            # 1. Clear previous session data to prevent duplicates
                            st.session_state.master_data = []

                            # 2. Extract every tab
                            combined_df = ntuc_batch_po_processor.combine_all_ntuc_batch_files(ntuc_batch_files)
                            
                            if not combined_df.empty:
                                st.session_state.master_data = combined_df.to_dict('records')
                                st.success(
                                    f"✅ Extracted {combined_df['PO No'].nunique()} unique POs "
                                    f"across {combined_df['Sheet / Tab'].nunique()} tabs "
                                    f"({len(combined_df)} total rows)!"
                                )
                                st.rerun()
                            else:
                                st.error("No line items found.")
                        except Exception as e:
                            st.error(f"Error processing files: {e}")
        elif mode == "PO Report JB":
                    st.info("ℹ️ Mode: Zenxin Sales Report. Rule-based extraction (Fast & Free).")
                    
                    if st.button("Extract Sales Data", type="primary"):
                        progress_bar = st.progress(0)
                        all_dfs = [] # Collect the full DataFrames here to preserve headers
                        
                        for i, file_obj in enumerate(uploaded_files):
                            st.write(f"Processing: {file_obj.name}")
                            
                            try:
                                # Call the logic directly
                                df = po_report_jb.process_zenxin_purchase_report(file_obj.getvalue(), file_obj.name)
                                if not df.empty:
                                    all_dfs.append(df)
                                else:
                                    st.warning(f"No data found in {file_obj.name}")
                                    
                            except Exception as e:
                                st.error(f"Error on {file_obj.name}: {e}")
                            
                            progress_bar.progress((i + 1) / len(uploaded_files))
                        
                        if all_dfs:
                            # Combine all uploaded PDFs into one massive DataFrame
                            final_df = pd.concat(all_dfs, ignore_index=True)
                            
                            st.success("✅ Processing Complete!")
                            
                            # Show a quick preview to the user
                            st.subheader("Preview Data")
                            st.dataframe(final_df.head(15))
                            
                            # Generate the perfect Excel file in memory
                            excel_data = sales_report.export_to_excel_perfect_streamlit(final_df)
                            
                            # Create a specific download button just for this mode
                            st.download_button(
                                label="📥 Download Excel",
                                data=excel_data,
                                file_name="Zenxin_Sales_Report_Formatted.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                            )
        elif mode == "E-Wallet(Combine)":
            st.info("ℹ️ Mode: E-Wallet Settlement Consolidator (Fast & Rule-based).")

            uploaded_files = st.file_uploader("Choose a Excel file", type="xlsx",accept_multiple_files=True)
            
            if st.button("Extract & Combine Settlements", type="primary"):
                if not uploaded_files:
                    st.warning("Please upload at least one Excel file (.xlsx).")
                else:
                    progress_bar = st.progress(0)
                    all_dfs = []
                    
                    for i, file_obj in enumerate(uploaded_files):
                        st.write(f"Processing: {file_obj.name}")
                        
                        try:
                            # Pass the file object directly (or BytesIO) and its filename
                            df = ewallet.process_single_settlement_file(file_obj, file_obj.name)
                            if df is not None and not df.empty:
                                all_dfs.append(df)
                            else:
                                st.warning(f"No valid transaction data found in {file_obj.name}")
                                
                        except Exception as e:
                            st.error(f"Error on {file_obj.name}: {e}")
                        
                        progress_bar.progress((i + 1) / len(uploaded_files))
                    
                    if all_dfs:
                        # Combine all uploaded files into one DataFrame
                        final_df = pd.concat(all_dfs, ignore_index=True)
                        
                        # Sort chronologically by Transaction Datetime
                        dt_parsed = pd.to_datetime(final_df['Transaction Datetime'], format='%d/%m/%Y %H:%M:%S', errors='coerce')
                        final_df = (
                            final_df.assign(_sort_dt=dt_parsed)
                            .sort_values(by='_sort_dt')
                            .drop(columns=['_sort_dt'])
                            .reset_index(drop=True)
                        )
                        
                        st.success("✅ Processing Complete!")
                        
                        # Quick metrics summary
                        m1, m2, m3 = st.columns(3)
                        m1.metric("Total Transactions", f"{len(final_df):,}")
                        m2.metric("Total Amount (RM)", f"{final_df['Transaction Amount'].sum():,.2f}")
                        m3.metric("Unique Outlets", final_df['Outlet'].nunique())
                        
                        # Preview Table
                        st.subheader("Preview Data")
                        st.dataframe(
                            final_df.style.format({"Transaction Amount": "{:,.2f}"}),
                            use_container_width=True
                        )
                        
                        # Generate formatted Excel file
                        excel_data = ewallet.export_settlements_to_excel(final_df)
                        
                        # Download button
                        st.download_button(
                            label="📥 Download Consolidated Settlements Excel",
                            data=excel_data,
                            file_name="Consolidated_EWallet_Settlement_Report.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )
        elif mode == "SS Sales Combine":
            st.info("ℹ️ Mode: Combine ZAO Item Sheets (FRUITS_ITEM & VEG-ECOM_ITEM).")
            
            uploaded_file = st.file_uploader("Upload ZAO Excel File", type=["xlsx", "xls"], key="zao_uploader")
            
            if uploaded_file:
                # Inspect available sheets
                xls = pd.ExcelFile(uploaded_file)
                item_sheets = [s for s in xls.sheet_names if "_ITEM" in s.upper()]
                
                # Let user choose sheets (defaults to the two you requested)
                default_selection = [s for s in ['ZAO (FRUITS)_ITEM', 'ZAO (VEG)-ECOM_ITEM'] if s in xls.sheet_names]
                selected_sheets = st.multiselect(
                    "Select Sheets to Combine:", 
                    options=item_sheets if item_sheets else xls.sheet_names, 
                    default=default_selection
                )
                
                if st.button("Combine Selected Sheets", type="primary"):
                    if not selected_sheets:
                        st.warning("Please select at least one sheet to extract.")
                    else:
                        with st.spinner("Extracting and combining data..."):
                            df_combined = ss_sales_combine.process_zao_item_sheets(uploaded_file, target_sheets=selected_sheets)
                        
                        if not df_combined.empty:
                            st.success(f"✅ Successfully combined {len(df_combined):,} rows from {len(selected_sheets)} sheet(s)!")
                            
                            # Quick Metrics
                            c1, c2, c3 = st.columns(3)
                            c1.metric("Total Records", f"{len(df_combined):,}")
                            c2.metric("Total Quantity", f"{df_combined['QTY'].sum():,.2f}")
                            c3.metric("Total Sales Bef GST", f"${df_combined['SALES BEF GST'].sum():,.2f}")
                            
                            # Preview Data
                            st.subheader("Preview Combined Data")
                            st.dataframe(
                                df_combined.head(20).style.format({
                                    "QTY": "{:,.2f}",
                                    "SALES BEF GST": "${:,.2f}"
                                }),
                                use_container_width=True
                            )
                            
                            # Download Button
                            excel_output = ss_sales_combine.export_zao_to_excel(df_combined)
                            st.download_button(
                                label="📥 Download Combined ZAO Excel",
                                data=excel_output,
                                file_name="ZAO_Combined_Items.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                            )
                        else:
                            st.warning("No valid data rows found in the selected sheets.")
        elif mode == "Everrise PO":
            st.info("ℹ️ Mode: Everrise Purchase Order PDF -> Excel (All_Combined format).")

            nav_master_file = st.file_uploader(
                "Optional: Upload NAV Item Master Excel (for NAV Item Code & NAV Description lookup via Barcode/GTIN)",
                type=["xlsx", "xls"],
                key="everrise_nav_master",
            )

            if "everrise_po_rows" not in st.session_state:
                st.session_state.everrise_po_rows = []

            if st.button("Extract Everrise PO", type="primary"):
                if not uploaded_files:
                    st.warning("Please upload at least one Everrise PO PDF file above.")
                else:
                    nav_lookup = {}
                    if nav_master_file is not None:
                        try:
                            nav_lookup = everrise_po_processor.load_nav_item_master(nav_master_file.getvalue())
                            st.caption(f"Loaded {len(nav_lookup):,} Barcode/GTIN mappings from `{nav_master_file.name}`.")
                        except Exception as e:
                            st.warning(f"Could not read NAV Item Master `{nav_master_file.name}`: {e}")

                    progress_bar = st.progress(0)
                    status_text = st.empty()
                    extracted_rows = []

                    for i, file_obj in enumerate(uploaded_files):
                        status_text.text(f"Processing ({i+1}/{len(uploaded_files)}): {file_obj.name}...")
                        try:
                            rows = everrise_po_processor.process_everrise_po_pdf(
                                file_obj.getvalue(),
                                file_obj.name,
                                nav_lookup=nav_lookup,
                            )
                            if rows:
                                extracted_rows.extend(rows)
                            else:
                                st.warning(f"No line items found in {file_obj.name}")
                        except Exception as e:
                            st.error(f"Error processing {file_obj.name}: {e}")

                        progress_bar.progress((i + 1) / len(uploaded_files))

                    st.session_state.everrise_po_rows = extracted_rows
                    status_text.text("✅ Extraction complete!")

            if st.session_state.everrise_po_rows:
                df_everrise = pd.DataFrame(st.session_state.everrise_po_rows)
                st.success(f"✅ Extracted {len(df_everrise):,} line items across {df_everrise['PO Number'].nunique()} PO(s).")

                c1, c2, c3, c4 = st.columns(4)
                c1.metric("POs", f"{df_everrise['PO Number'].nunique()}")
                c2.metric("Line Items", f"{len(df_everrise):,}")
                c3.metric("Total Quantity", f"{df_everrise['Quantity'].sum():,}")
                c4.metric("Total Amount (RM)", f"{df_everrise['Total Amount'].sum():,.2f}")

                st.subheader("Preview (All_Combined)")
                st.dataframe(df_everrise, use_container_width=True)

                col_dl, col_clr = st.columns([3, 1])
                with col_dl:
                    excel_bytes = everrise_po_processor.export_everrise_all_combined_excel(df_everrise)
                    st.download_button(
                        label="📥 Download Everrise PO Excel (All_Combined)",
                        data=excel_bytes,
                        file_name="Everrise_PO_All_Combined.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True,
                    )
                with col_clr:
                    if st.button("🗑️ Clear Everrise Data", use_container_width=True):
                        st.session_state.everrise_po_rows = []
                        st.rerun()
        elif mode == "Ryan's Grocery PO":
            st.info("ℹ️ Mode: Ryan's Grocery Purchase Order PDF -> Excel.")

            if "ryans_po_rows" not in st.session_state:
                st.session_state.ryans_po_rows = []

            if st.button("Extract Ryan's Grocery PO", type="primary"):
                if not uploaded_files:
                    st.warning("Please upload at least one Ryan's Grocery PO PDF file above.")
                else:
                    progress_bar = st.progress(0)
                    status_text = st.empty()
                    extracted_rows = []

                    for i, file_obj in enumerate(uploaded_files):
                        status_text.text(f"Processing ({i+1}/{len(uploaded_files)}): {file_obj.name}...")
                        try:
                            rows = ryans_po_processor.process_ryans_po_pdf(
                                file_obj.getvalue(),
                                file_obj.name,
                            )
                            if rows:
                                extracted_rows.extend(rows)
                            else:
                                st.warning(f"No line items found in {file_obj.name}")
                        except Exception as e:
                            st.error(f"Error processing {file_obj.name}: {e}")

                        progress_bar.progress((i + 1) / len(uploaded_files))

                    st.session_state.ryans_po_rows = extracted_rows
                    status_text.text("✅ Extraction complete!")

            if st.session_state.ryans_po_rows:
                df_ryans = pd.DataFrame(st.session_state.ryans_po_rows)
                st.success(f"✅ Extracted {len(df_ryans):,} line items across {df_ryans['Purchase No'].nunique()} PO(s).")

                c1, c2, c3, c4 = st.columns(4)
                c1.metric("POs", f"{df_ryans['Purchase No'].nunique()}")
                c2.metric("Line Items", f"{len(df_ryans):,}")
                c3.metric("Total Qty", f"{df_ryans['Qty'].sum():,}")
                c4.metric("Total Amount", f"{df_ryans['Amount'].sum():,.2f}")

                st.subheader("Preview (Ryan's Grocery PO)")
                st.dataframe(df_ryans, use_container_width=True)

                col_dl, col_clr = st.columns([3, 1])
                with col_dl:
                    excel_bytes = ryans_po_processor.export_ryans_po_excel(df_ryans)
                    st.download_button(
                        label="📥 Download Ryan's Grocery PO Excel",
                        data=excel_bytes,
                        file_name="Ryans_Grocery_PO.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True,
                    )
                with col_clr:
                    if st.button("🗑️ Clear Ryan's PO Data", use_container_width=True):
                        st.session_state.ryans_po_rows = []
                        st.rerun()
        else:
            st.info("ℹ️ Mode: Standard AI Extraction")
            
            if st.button("Extract Data", type="primary"):
                progress_bar = st.progress(0)
                status_text = st.empty()
                
             
                for i, file_obj in enumerate(uploaded_files):
                    status_text.text(f"Processing file {i+1}/{len(uploaded_files)}: {file_obj.name}...")
                    
                    try:
                        # 1. Read File
                        bytes_data = file_obj.getvalue()
                        
                        # 2. Hybrid Logic
                        raw_text = ""
                        use_vision = force_ocr
                        
                        if not use_vision:
                            try:
                                with pdfplumber.open(file_obj) as pdf:
                                    for page in pdf.pages[:5]:
                                        text = page.extract_text()
                                        if text: raw_text += text + "\n"
                            except:
                                pass
                            
                            if len(raw_text) < 50:
                                use_vision = True
                        
                        # 3. AI Processing
                        prompt = f"""
                        Act as a Data Analyst. Extract table. Columns: {fields}
                        Instructions: Return strictly a JSON list of objects.
                        """
                        
                        response_text = ""
                        if use_vision:
                            with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
                                tmp.write(bytes_data)
                                temp_path = tmp.name
                                
                            uploaded_ref = genai.upload_file(temp_path)
                            response = model.generate_content([uploaded_ref, prompt])
                            response_text = response.text
                            os.unlink(temp_path)
                        else:
                            full_prompt = f"{prompt}\n\nSOURCE TEXT:\n---\n{raw_text}\n---"
                            response = model.generate_content(
                                full_prompt, 
                                request_options={"timeout": 600}
                            )
                            response_text = response.text

                        # 4. Parse
                        cleaned = response_text.replace("```json", "").replace("```", "").strip()
                        try:
                            data = json.loads(cleaned)
                        except:
                            start = cleaned.find('[')
                            end = cleaned.rfind(']') + 1
                            data = json.loads(cleaned[start:end])
                        
                        if data:
                            for row in data:
                                row['Source File'] = file_obj.name
                            st.session_state.master_data.extend(data)
                        else:
                            st.warning(f"No data found in {file_obj.name}")

                    except Exception as e:
                        st.error(f"Error on {file_obj.name}: {e}")
                    
                    progress_bar.progress((i+1)/len(uploaded_files))
                
                status_text.text("✅ Batch processing complete!")
                st.rerun()

    st.divider()

    # --- DISPLAY LOGIC (Same as before) ---
    if len(st.session_state.master_data) > 0:
        st.subheader(f"📊 Extracted Data ({len(st.session_state.master_data)} Rows)")
        df = pd.DataFrame(st.session_state.master_data)
        
     
        
        st.dataframe(df, use_container_width=True)
        
        # Download
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False)
        
        st.download_button(
            label="📥 Download Excel",
            data=output.getvalue(),
            file_name="combined_data.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
