import io
import re
import pandas as pd
import pdfplumber
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter


RYANS_PO_COLUMNS = [
    "Source File",
    "Purchase No",
    "PO Date",
    "Delivery Date",
    "Ship To",
    "S/N",
    "Item Code",
    "Description",
    "Qty",
    "UOM",
    "Unit Price",
    "Disc",
    "Amount",
]


def _to_float(val, default=0.0):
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


def _to_int_or_float(val, default=0):
    f = _to_float(val, default=None)
    if f is None:
        return default
    return int(f) if f.is_integer() else f


def _extract_header_metadata(page_text):
    """Extract Purchase No, PO Date, Delivery Date, and Ship To from Ryan's Grocery PO page text."""
    text = page_text or ""

    # Purchase No (e.g. "PURCHASE NO. 0000024444" or "0000024444" near PURCHASE NO.)
    purchase_no = ""
    m_po = re.search(r"PURCHASE\s*NO\.?\s*[:\-]?\s*([A-Z0-9\-]+)", text, re.IGNORECASE)
    if m_po:
        purchase_no = m_po.group(1).strip()

    # PO Date (e.g. "PO DATE 2026-11-02" or date before/after PO DATE)
    po_date = ""
    m_po_date = re.search(r"PO\s*DATE\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{2,4})", text, re.IGNORECASE)
    if m_po_date:
        po_date = m_po_date.group(1).strip()
    else:
        # Handle OCR order where date appears on line above "PO DATE"
        m_po_date_alt = re.search(r"(\d{4}-\d{2}-\d{2})\s*\n\s*PURCHASE\s*NO\.", text, re.IGNORECASE)
        if m_po_date_alt:
            po_date = m_po_date_alt.group(1).strip()

    # Delivery Date (e.g. "DELIVERY DATE ... 2026-11-04")
    delivery_date = ""
    m_del = re.search(
        r"DELIVERY\s*DATE\s*[:\-]?\s*(?:\n.*?)?(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{2,4})",
        text,
        re.IGNORECASE,
    )
    if m_del:
        delivery_date = m_del.group(1).strip()

    # Ship To (store/branch name)
    ship_to = "Ryan's Grocery (GWC) Pte Ltd"
    m_ship = re.search(r"(Ryan['`’]s\s+Grocery\s*\([^)]+\)\s*Pte\s*Ltd)", text, re.IGNORECASE)
    if m_ship:
        ship_to = re.sub(r"\s+", " ", m_ship.group(1)).replace("`", "'").strip()

    return {
        "purchase_no": purchase_no,
        "po_date": po_date,
        "delivery_date": delivery_date,
        "ship_to": ship_to,
    }


def _extract_rows_from_tables(page, meta, filename):
    """Primary extraction using pdfplumber table detection."""
    rows = []
    tables = page.extract_tables() or []

    for table in tables:
        if not table:
            continue
        for raw_row in table:
            if not raw_row or len(raw_row) < 7:
                continue
            cells = [re.sub(r"\s+", " ", str(c)).strip() if c is not None else "" for c in raw_row]

            # Data rows start with integer S/N
            if not re.match(r"^\d+$", cells[0]):
                continue

            sn = int(cells[0])
            item_code = re.sub(r"\s+", "", cells[1])
            desc = cells[2]
            qty = _to_int_or_float(cells[3], default=0)
            uom = cells[4] if len(cells) > 4 else ""
            unit_price = _to_float(cells[5], default=0.0) if len(cells) > 5 else 0.0
            disc = _to_float(cells[6], default=0.0) if len(cells) > 6 else 0.0
            amount = _to_float(cells[7], default=0.0) if len(cells) > 7 else 0.0

            rows.append({
                "Source File": filename,
                "Purchase No": meta["purchase_no"],
                "PO Date": meta["po_date"],
                "Delivery Date": meta["delivery_date"],
                "Ship To": meta["ship_to"],
                "S/N": sn,
                "Item Code": item_code,
                "Description": desc,
                "Qty": qty,
                "UOM": uom,
                "Unit Price": unit_price,
                "Disc": disc,
                "Amount": amount,
            })
    return rows


def _extract_rows_from_text(page_text, meta, filename):
    """Fallback regex parser when table borders are not detected."""
    rows = []
    row_re = re.compile(
        r"^(\d{1,3})\s+(\d{6,14})\s+(.+?)\s+(\d+(?:\.\d+)?)\s+([A-Z]{2,6})\s+"
        r"([\d,]+\.\d{2,4})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})$"
    )
    for line in (page_text or "").splitlines():
        clean = re.sub(r"\s+", " ", line).strip()
        m = row_re.match(clean)
        if not m:
            continue
        rows.append({
            "Source File": filename,
            "Purchase No": meta["purchase_no"],
            "PO Date": meta["po_date"],
            "Delivery Date": meta["delivery_date"],
            "Ship To": meta["ship_to"],
            "S/N": int(m.group(1)),
            "Item Code": m.group(2).strip(),
            "Description": m.group(3).strip(),
            "Qty": _to_int_or_float(m.group(4), default=0),
            "UOM": m.group(5).strip(),
            "Unit Price": _to_float(m.group(6), default=0.0),
            "Disc": _to_float(m.group(7), default=0.0),
            "Amount": _to_float(m.group(8), default=0.0),
        })
    return rows


def process_ryans_po_pdf(pdf_bytes, filename=""):
    """
    Extract line items from a Ryan's Grocery Purchase Order PDF.
    Returns a list of dicts matching RYANS_PO_COLUMNS.
    """
    all_rows = []
    last_meta = {"purchase_no": "", "po_date": "", "delivery_date": "", "ship_to": ""}

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text() or ""
            meta = _extract_header_metadata(page_text)
            for key in last_meta:
                if meta[key]:
                    last_meta[key] = meta[key]
                else:
                    meta[key] = last_meta[key]

            page_rows = _extract_rows_from_tables(page, meta, filename)
            if not page_rows:
                page_rows = _extract_rows_from_text(page_text, meta, filename)

            all_rows.extend(page_rows)

    return all_rows


def export_ryans_po_excel(df):
    """Export extracted Ryan's Grocery PO DataFrame to a formatted Excel workbook."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ryans_PO"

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

    cols = [c for c in RYANS_PO_COLUMNS if c in df.columns]

    # Header row
    for col_idx, col_name in enumerate(cols, start=1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border_cell
    ws.row_dimensions[1].height = 24

    # Data rows
    for idx, row_data in enumerate(df[cols].itertuples(index=False)):
        r_idx = 2 + idx
        is_zebra = (idx % 2 == 1)
        for c_idx, val in enumerate(row_data, start=1):
            col_name = cols[c_idx - 1]
            clean_val = None if pd.isna(val) else val

            if col_name in ("Purchase No", "Item Code") and clean_val is not None:
                clean_val = str(clean_val).strip()

            cell = ws.cell(row=r_idx, column=c_idx, value=clean_val)
            cell.font = data_font
            cell.border = border_cell
            if is_zebra:
                cell.fill = zebra_fill

            if col_name in ("PO Date", "Delivery Date", "S/N", "UOM"):
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_name == "Qty":
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif col_name in ("Unit Price", "Disc", "Amount"):
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    last_data_row = 1 + len(df)
    if len(df) > 0:
        total_row_idx = last_data_row + 1
        for c_idx in range(1, len(cols) + 1):
            cell = ws.cell(row=total_row_idx, column=c_idx)
            cell.fill = total_fill
            cell.font = total_font
            cell.border = total_border

        ws.cell(row=total_row_idx, column=1, value="TOTAL").alignment = Alignment(horizontal="left", vertical="center")

        if "Qty" in cols:
            q_col = cols.index("Qty") + 1
            q_let = get_column_letter(q_col)
            q_cell = ws.cell(row=total_row_idx, column=q_col, value=f"=SUM({q_let}2:{q_let}{last_data_row})")
            q_cell.number_format = "#,##0"
            q_cell.alignment = Alignment(horizontal="right", vertical="center")

        if "Amount" in cols:
            a_col = cols.index("Amount") + 1
            a_let = get_column_letter(a_col)
            a_cell = ws.cell(row=total_row_idx, column=a_col, value=f"=SUM({a_let}2:{a_let}{last_data_row})")
            a_cell.number_format = "#,##0.00"
            a_cell.alignment = Alignment(horizontal="right", vertical="center")

        ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{last_data_row}"

    ws.freeze_panes = "A2"

    col_widths = {
        "Source File": 24,
        "Purchase No": 14,
        "PO Date": 12,
        "Delivery Date": 14,
        "Ship To": 28,
        "S/N": 7,
        "Item Code": 16,
        "Description": 38,
        "Qty": 9,
        "UOM": 8,
        "Unit Price": 12,
        "Disc": 10,
        "Amount": 13,
    }
    for c_idx, col_name in enumerate(cols, start=1):
        ws.column_dimensions[get_column_letter(c_idx)].width = col_widths.get(col_name, 14)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output.getvalue()
