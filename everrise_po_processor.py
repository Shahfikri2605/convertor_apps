import io
import re
import pandas as pd
import pdfplumber
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter


ALL_COMBINED_COLUMNS = [
    "Location",
    "PO Number",
    "PO Date",
    "Deliver Date",
    "Line No",
    "Item Code",
    "NAV Item Code",
    "Barcode",
    "Description",
    "NAV Description",
    "Packsize",
    "Unit Price",
    "Quantity",
    "Total Amount",
]


def _clean_code(val):
    """Normalize barcode/item code values to clean strings without trailing .0."""
    if val is None:
        return ""
    s = str(val).strip()
    if s.lower() in ("", "none", "nan"):
        return ""
    if re.match(r"^\d+\.0+$", s):
        s = s.split(".")[0]
    return s


def _to_float(val, default=0.0):
    """Parse a numeric string (with optional commas or unit text) to float."""
    if val is None:
        return default
    s = str(val).replace(",", "").strip()
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return default
    try:
        return float(m.group(0))
    except ValueError:
        return default


def _to_int(val, default=0):
    """Parse an integer string to int."""
    f = _to_float(val, default=None)
    if f is None:
        return default
    return int(round(f))


def _parse_packsize(val):
    """Keep fraction packsizes like '1/12' as string, or convert whole numbers to int."""
    s = str(val or "").strip()
    if not s:
        return 1
    if "/" in s:
        return s
    try:
        f = float(s.replace(",", ""))
        return int(f) if f.is_integer() else f
    except ValueError:
        return s


def load_nav_item_master(excel_bytes_or_buffer):
    """
    Load NAV Item Master Excel (e.g. 'Item' sheet with 'No.', 'GTIN', 'GTIN 2')
    and return a dict mapping normalized GTIN/Barcode -> {'nav_code': ..., 'nav_desc': ...}.
    """
    if isinstance(excel_bytes_or_buffer, bytes):
        buf = io.BytesIO(excel_bytes_or_buffer)
    else:
        buf = excel_bytes_or_buffer

    wb = openpyxl.load_workbook(buf, data_only=True, read_only=True)
    sheet_name = "Item" if "Item" in wb.sheetnames else wb.sheetnames[0]
    ws = wb[sheet_name]

    rows_iter = ws.iter_rows(values_only=True)
    header_row = None
    col_map = {}

    # Scan first 15 rows to locate the header row (handles title rows above headers)
    for _ in range(15):
        try:
            row = next(rows_iter)
        except StopIteration:
            break
        if not row:
            continue
        normalized_cells = [str(c).strip().lower() if c is not None else "" for c in row]
        if any(c in ("gtin", "barcode") for c in normalized_cells) and any(
            c in ("no.", "no", "nav item code", "nav code", "item no") for c in normalized_cells
        ):
            header_row = normalized_cells
            break

    if not header_row:
        wb.close()
        return {}

    for idx, col_name in enumerate(header_row):
        if col_name in ("no.", "no", "nav item code", "nav code", "item no") and "nav_code" not in col_map:
            col_map["nav_code"] = idx
        elif col_name in ("gtin", "barcode") and "gtin" not in col_map:
            col_map["gtin"] = idx
        elif col_name in ("gtin 2", "gtin2", "barcode 2") and "gtin2" not in col_map:
            col_map["gtin2"] = idx
        elif col_name in ("description", "nav description", "item description", "desc") and "nav_desc" not in col_map:
            col_map["nav_desc"] = idx

    lookup = {}
    for row in rows_iter:
        if not row:
            continue
        nav_code = _clean_code(row[col_map["nav_code"]]) if "nav_code" in col_map and col_map["nav_code"] < len(row) else ""
        if not nav_code:
            continue
        nav_desc = (
            str(row[col_map["nav_desc"]]).strip()
            if "nav_desc" in col_map and col_map["nav_desc"] < len(row) and row[col_map["nav_desc"]] is not None
            else ""
        )

        for key_col in ("gtin", "gtin2"):
            if key_col in col_map and col_map[key_col] < len(row):
                gtin = _clean_code(row[col_map[key_col]])
                if gtin and gtin not in lookup:
                    lookup[gtin] = {"nav_code": nav_code, "nav_desc": nav_desc}

    wb.close()
    return lookup


def _infer_location(po_number, header_text):
    """Map Everrise PO/GRN number or header text to standard branch code (BTU, KCH, KK, etc.)."""
    po_upper = (po_number or "").upper()
    text_upper = (header_text or "").upper()

    if po_upper.endswith("BTU") or po_upper.startswith("BTU") or "SDN BHD - BTU" in text_upper or "BINTULU" in text_upper:
        return "BTU"
    if po_upper.endswith("DC") or po_upper.startswith("DC") or "SDN BHD - DC" in text_upper or "DELIVER TO DC" in text_upper:
        return "KCH"
    if po_upper.endswith("IMG") or po_upper.startswith(("IMG", "KK")) or "IMAGO" in text_upper or "SDN BHD - KK" in text_upper or "KOTA KINABALU" in text_upper:
        return "KK"

    m_branch = re.search(r"EVERRISE DEPARTMENTAL STORE SDN BHD\s*-\s*([A-Z0-9]+)", text_upper)
    if m_branch:
        return m_branch.group(1).strip()

    m_suffix = re.search(r"([A-Z]{2,4})$", po_upper)
    return m_suffix.group(1) if m_suffix else ""


def _extract_header_metadata(page_text):
    """Extract PO/GRN Number, PO Date, Deliver Date, and Location from Everrise PDF page text."""
    po_number = ""
    m_po = re.search(r"\b(HQ[A-Z]{2}\d+[A-Z0-9]*|[A-Z]{2,5}GR\d+[A-Z0-9]*)\b", page_text)
    if m_po:
        po_number = m_po.group(1).strip()
    else:
        m_po_alt = re.search(r"\b([A-Z]{2,5}\d{6,}[A-Z]{2,5})\b", page_text)
        if m_po_alt:
            po_number = m_po_alt.group(1).strip()

    po_date = ""
    m_po_date = re.search(r"PO\s*Date\s*(\d{2}/\d{2}/\d{2,4})", page_text, re.IGNORECASE)
    if m_po_date:
        po_date = m_po_date.group(1).strip()
    else:
        m_grn_date = re.search(r"\bDate\s+(\d{2}/\d{2}/\d{2,4})\b", page_text, re.IGNORECASE)
        if m_grn_date:
            po_date = m_grn_date.group(1).strip()

    deliver_date = ""
    m_del_date = re.search(r"Deliver\s*(?:on|Date)?\s*(\d{2}/\d{2}/\d{2,4})", page_text, re.IGNORECASE)
    if m_del_date:
        deliver_date = m_del_date.group(1).strip()
    else:
        m_inv_date = re.search(r"Invoice\s*Date\s*(\d{2}/\d{2}/\d{2,4})", page_text, re.IGNORECASE)
        if m_inv_date:
            deliver_date = m_inv_date.group(1).strip()
        elif po_date:
            deliver_date = po_date

    location = _infer_location(po_number, page_text)
    return {
        "location": location,
        "po_number": po_number,
        "po_date": po_date,
        "deliver_date": deliver_date,
    }


def _parse_itemcode_barcode(cell_text):
    """Split 'Itemcode / Article No' and 'Product Barcode' from the combined cell."""
    tokens = re.findall(r"\b\d{6,14}\b", str(cell_text or ""))
    item_code = tokens[0] if len(tokens) >= 1 else ""
    barcode = tokens[1] if len(tokens) >= 2 else ""
    return item_code, barcode


def _split_packsize_overflow(desc, packsize_cell):
    """
    If long descriptions overflow into the Packsize column (e.g. '200G 1', '80G 1'),
    move the overflow text back to Description and return the clean Packsize.
    """
    raw_ps = re.sub(r"\s+", " ", str(packsize_cell or "")).strip()
    if re.match(r"^\d+(?:/\d+)?$", raw_ps):
        return desc, _parse_packsize(raw_ps)

    m = re.match(r"^(.*?)\s+(\d+(?:/\d+)?)$", raw_ps)
    if m:
        overflow = m.group(1).strip()
        clean_ps = m.group(2).strip()
        if overflow:
            desc = f"{desc} {overflow}".strip()
        return desc, _parse_packsize(clean_ps)

    return desc, _parse_packsize(raw_ps)


def _extract_rows_from_tables(page, meta, nav_lookup):
    """Primary extraction using pdfplumber table detection (works on bordered Everrise PO tables)."""
    rows = []
    tables = page.extract_tables() or []
    qty_re = re.compile(r"^(\d+(?:\.\d+)?)\s*(?:unit|ctn|pcs|pkt|set|btl|ea)\b", re.IGNORECASE)

    for table in tables:
        if not table:
            continue
        for raw_row in table:
            if not raw_row or len(raw_row) < 8:
                continue
            cells = [str(c).replace("\r", "\n").strip() if c is not None else "" for c in raw_row]

            first_cell = cells[0].strip()
            if not re.match(r"^\d+$", first_cell):
                continue

            line_no = int(first_cell)

            # GRN PDFs have Itemcode/Itemlink in col 1 and Barcode/Article No in col 2,
            # whereas PO PDFs combine Itemcode and Barcode in col 1.
            if len(cells) >= 10 and re.match(r"^\d{6,14}$", cells[2].strip()):
                item_tokens = re.findall(r"\b\d{6,14}\b", cells[1])
                item_code = item_tokens[0] if item_tokens else ""
                barcode = cells[2].strip()
                desc = re.sub(r"\s+", " ", cells[3]).strip()
                desc, packsize = _split_packsize_overflow(desc, cells[4])
                tail_cells = cells[5:]
            else:
                item_code, barcode = _parse_itemcode_barcode(cells[1])
                desc = re.sub(r"\s+", " ", cells[2]).strip()
                desc, packsize = _split_packsize_overflow(desc, cells[3])
                tail_cells = cells[4:]
            qty_idx = None
            qty = 0
            for idx, c in enumerate(tail_cells):
                m_qty = qty_re.match(re.sub(r"\s+", " ", c).strip())
                if m_qty:
                    qty_idx = idx
                    qty = _to_int(m_qty.group(1), default=0)
                    break

            unit_price = 0.0
            total_amount = 0.0

            if qty_idx is not None:
                # Unit Price Include Tax is the last numeric cell before Quantity
                for c in reversed(tail_cells[:qty_idx]):
                    if c.strip():
                        val = _to_float(c, default=None)
                        if val is not None:
                            unit_price = val
                            break

                # Total Amount Include Tax is the last numeric cell after Quantity
                for c in reversed(tail_cells[qty_idx + 1:]):
                    if c.strip():
                        val = _to_float(c, default=None)
                        if val is not None:
                            total_amount = val
                            break
            else:
                # Fallback if 'unit' suffix was omitted
                for idx in (9, 7, 4):
                    if idx < len(cells) and cells[idx]:
                        unit_price = _to_float(cells[idx], default=0.0)
                        if unit_price > 0:
                            break
                qty = _to_int(cells[10], default=0) if len(cells) > 10 else 0
                for idx in (13, 11):
                    if idx < len(cells) and cells[idx]:
                        total_amount = _to_float(cells[idx], default=0.0)
                        if total_amount > 0:
                            break

            nav_info = nav_lookup.get(barcode, {}) if nav_lookup else {}

            rows.append({
                "Location": meta["location"],
                "PO Number": meta["po_number"],
                "PO Date": meta["po_date"],
                "Deliver Date": meta["deliver_date"],
                "Line No": line_no,
                "Item Code": item_code,
                "NAV Item Code": nav_info.get("nav_code", ""),
                "Barcode": barcode,
                "Description": desc,
                "NAV Description": nav_info.get("nav_desc", ""),
                "Packsize": packsize,
                "Unit Price": unit_price,
                "Quantity": qty,
                "Total Amount": total_amount,
            })
    return rows


def _extract_rows_from_text(page_text, meta, nav_lookup):
    """Fallback text-based parser if table borders are not detected by pdfplumber."""
    rows = []
    lines = [ln.strip() for ln in (page_text or "").splitlines() if ln.strip()]

    # Pattern for a line item row in Everrise PO text:
    # <LineNo> <Description> <Packsize> <PriceBefore> <PriceAfter> <Tax> <PriceIncTax> <Qty> unit <TotalExcl> <TotalTax> <TotalInc> [<ItemCode>]
    row_re = re.compile(
        r"^(\d{1,3})\s+(.+?)\s+(\d+(?:/\d+)?)\s+"
        r"([\d,]+\.\d{2,4})\s+([\d,]+\.\d{2,4})\s+([\d,]+\.\d{2,4})\s+([\d,]+\.\d{2,4})\s+"
        r"(\d+)\s+(?:unit|ctn|pcs|pkt|set|btl|ea)\s+"
        r"([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})(?:\s+(\d{8,12}))?$",
        re.IGNORECASE,
    )

    pending_row = None
    for line in lines:
        m = row_re.match(line)
        if m:
            if pending_row:
                rows.append(pending_row)

            line_no = int(m.group(1))
            desc = re.sub(r"\s+", " ", m.group(2)).strip()
            packsize = _parse_packsize(m.group(3))
            unit_price = _to_float(m.group(7))
            qty = int(m.group(8))
            total_amount = _to_float(m.group(11))
            item_code = m.group(12) or ""

            pending_row = {
                "Location": meta["location"],
                "PO Number": meta["po_number"],
                "PO Date": meta["po_date"],
                "Deliver Date": meta["deliver_date"],
                "Line No": line_no,
                "Item Code": item_code,
                "NAV Item Code": "",
                "Barcode": "",
                "Description": desc,
                "NAV Description": "",
                "Packsize": packsize,
                "Unit Price": unit_price,
                "Quantity": qty,
                "Total Amount": total_amount,
            }
        elif pending_row and re.match(r"^\d{12,14}$", line):
            barcode = line.strip()
            pending_row["Barcode"] = barcode
            if nav_lookup and barcode in nav_lookup:
                pending_row["NAV Item Code"] = nav_lookup[barcode].get("nav_code", "")
                pending_row["NAV Description"] = nav_lookup[barcode].get("nav_desc", "")
            rows.append(pending_row)
            pending_row = None

    if pending_row:
        rows.append(pending_row)

    return rows


def process_everrise_po_pdf(pdf_bytes, filename="", nav_lookup=None):
    """
    Extract line items from an Everrise Purchase Order PDF into the All_Combined schema.
    Returns a list of dicts matching ALL_COMBINED_COLUMNS.
    """
    all_rows = []
    last_meta = {"location": "", "po_number": "", "po_date": "", "deliver_date": ""}

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text() or ""
            meta = _extract_header_metadata(page_text)
            for key in last_meta:
                if meta[key]:
                    last_meta[key] = meta[key]
                else:
                    meta[key] = last_meta[key]

            page_rows = _extract_rows_from_tables(page, meta, nav_lookup)
            if not page_rows:
                page_rows = _extract_rows_from_text(page_text, meta, nav_lookup)

            all_rows.extend(page_rows)

    return all_rows


def export_everrise_all_combined_excel(df):
    """
    Export combined Everrise PO DataFrame to an Excel workbook with a single 'All_Combined' tab
    formatted to match Everrise_PO.xlsx -> All_Combined.
    """
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "All_Combined"

    locations = [loc for loc in df["Location"].dropna().unique().tolist() if str(loc).strip()]
    loc_label = ", ".join(locations) if locations else "All"
    po_count = df["PO Number"].nunique() if "PO Number" in df.columns else 0

    # Title & Subtitle rows (Rows 1-2, blank Row 3, Headers on Row 4)
    ws["A1"] = f"All Purchase Orders Combined with NAV Item Codes ({loc_label})"
    ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="1B4332")

    ws["A2"] = f"Combined items across all {po_count} Purchase Orders | Supplier: ZENXIN AGRI-ORGANIC FOOD SDN. BHD."
    ws["A2"].font = Font(name="Calibri", size=10, italic=True, color="555555")

    header_fill = PatternFill(start_color="2D6A4F", end_color="2D6A4F", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    zebra_fill = PatternFill(start_color="F8F9FA", end_color="F8F9FA", fill_type="solid")
    total_fill = PatternFill(start_color="D8F3DC", end_color="D8F3DC", fill_type="solid")
    total_font = Font(name="Calibri", size=11, bold=True)
    data_font = Font(name="Calibri", size=10)

    thin_side = Side(style="thin", color="D9D9D9")
    border_cell = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    total_border = Border(
        top=Side(style="thin", color="2D6A4F"),
        bottom=Side(style="double", color="2D6A4F"),
        left=thin_side,
        right=thin_side,
    )

    # Row 4: Headers
    header_row_idx = 4
    for col_idx, col_name in enumerate(ALL_COMBINED_COLUMNS, start=1):
        cell = ws.cell(row=header_row_idx, column=col_idx, value=col_name)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border_cell
    ws.row_dimensions[header_row_idx].height = 24

    # Data rows starting at Row 5
    start_data_row = 5
    for idx, row_data in enumerate(df[ALL_COMBINED_COLUMNS].itertuples(index=False)):
        r_idx = start_data_row + idx
        is_even_zebra = (idx % 2 == 1)

        for c_idx, val in enumerate(row_data, start=1):
            col_name = ALL_COMBINED_COLUMNS[c_idx - 1]
            clean_val = None if pd.isna(val) else val

            # Keep codes as strings to preserve leading zeros & prevent scientific notation
            if col_name in ("Item Code", "NAV Item Code", "Barcode") and clean_val is not None:
                clean_val = _clean_code(clean_val)

            cell = ws.cell(row=r_idx, column=c_idx, value=clean_val)
            cell.font = data_font
            cell.border = border_cell
            if is_even_zebra:
                cell.fill = zebra_fill

            if col_name in ("Location", "PO Date", "Deliver Date", "Line No", "Packsize"):
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_name == "Unit Price":
                cell.number_format = "#,##0.000"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif col_name == "Quantity":
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif col_name == "Total Amount":
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    last_data_row = start_data_row + len(df) - 1

    # Total row
    if len(df) > 0:
        total_row_idx = last_data_row + 1
        for c_idx in range(1, len(ALL_COMBINED_COLUMNS) + 1):
            cell = ws.cell(row=total_row_idx, column=c_idx)
            cell.fill = total_fill
            cell.font = total_font
            cell.border = total_border

        ws.cell(row=total_row_idx, column=1, value="TOTAL").alignment = Alignment(horizontal="left", vertical="center")
        qty_cell = ws.cell(row=total_row_idx, column=13, value=f"=SUM(M{start_data_row}:M{last_data_row})")
        qty_cell.number_format = "#,##0"
        qty_cell.alignment = Alignment(horizontal="right", vertical="center")

        amt_cell = ws.cell(row=total_row_idx, column=14, value=f"=SUM(N{start_data_row}:N{last_data_row})")
        amt_cell.number_format = "#,##0.00"
        amt_cell.alignment = Alignment(horizontal="right", vertical="center")

        ws.auto_filter.ref = f"A{header_row_idx}:N{last_data_row}"

    ws.freeze_panes = "A5"

    # Auto-fit column widths
    col_widths = {
        1: 10,   # Location
        2: 18,   # PO Number
        3: 11,   # PO Date
        4: 13,   # Deliver Date
        5: 9,    # Line No
        6: 14,   # Item Code
        7: 15,   # NAV Item Code
        8: 16,   # Barcode
        9: 48,   # Description
        10: 42,  # NAV Description
        11: 10,  # Packsize
        12: 12,  # Unit Price
        13: 11,  # Quantity
        14: 14,  # Total Amount
    }
    for c_idx, width in col_widths.items():
        ws.column_dimensions[get_column_letter(c_idx)].width = width

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output.getvalue()
