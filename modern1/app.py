# app.py
import os
import json
import tempfile
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, send_file, flash
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image as RLImage, Flowable
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from config import COMPANY
from PIL import Image as PILImage

app = Flask(__name__)
app.secret_key = "change_this_secret_for_prod"
DATA_FILE = "employees.json"
OUTPUT_DIR = os.path.join("output", "payslips")
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs("static", exist_ok=True)
os.makedirs(COMPANY.get("font_dir", "static/fonts"), exist_ok=True)

# ensure employees.json exists
if not os.path.exists(DATA_FILE):
    with open(DATA_FILE, "w") as f:
        json.dump([], f, indent=2)

def load_employees():
    with open(DATA_FILE, "r") as f:
        return json.load(f)

def save_employees(data):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)

def get_employee(emp_id):
    emps = load_employees()
    for e in emps:
        if str(e.get("id")) == str(emp_id):
            return e
    return None

# Register Exo2 fonts for ReportLab if available
def register_fonts():
    font_dir = COMPANY.get("font_dir", "static/fonts")
    regular = os.path.join(font_dir, "Exo2-Regular.ttf")
    bold = os.path.join(font_dir, "Exo2-Bold.ttf")
    registered = {"name":"Helvetica"}  # fallback
    try:
        if os.path.exists(regular):
            pdfmetrics.registerFont(TTFont("Exo2", regular))
            registered["regular"] = "Exo2"
        if os.path.exists(bold):
            pdfmetrics.registerFont(TTFont("Exo2-Bold", bold))
            registered["bold"] = "Exo2-Bold"
        if "regular" in registered:
            registered["name"] = registered.get("regular")
    except Exception as e:
        print("Font register failed:", e)
    return registered

FONTS = register_fonts()

# Number-to-words (Indian) helpers
ONES = ["", "One","Two","Three","Four","Five","Six","Seven","Eight","Nine","Ten",
        "Eleven","Twelve","Thirteen","Fourteen","Fifteen","Sixteen","Seventeen","Eighteen","Nineteen"]
TENS = ["","", "Twenty","Thirty","Forty","Fifty","Sixty","Seventy","Eighty","Ninety"]
def two_digit_word(n):
    if n < 20:
        return ONES[n]
    tens = n // 10
    ones = n % 10
    return TENS[tens] + (" " + ONES[ones] if ones else "")

def number_to_words_indian(n):
    if n == 0:
        return "Zero"
    parts = []
    crore = n // 10000000
    if crore:
        parts.append(number_to_words_indian(crore) + " Crore")
    n = n % 10000000
    lakh = n // 100000
    if lakh:
        parts.append(number_to_words_indian(lakh) + " Lakh")
    n = n % 100000
    thousand = n // 1000
    if thousand:
        parts.append(number_to_words_indian(thousand) + " Thousand")
    n = n % 1000
    hundred = n // 100
    if hundred:
        parts.append(ONES[hundred] + " Hundred")
    n = n % 100
    if n:
        if hundred:
            parts.append("and " + two_digit_word(n))
        else:
            parts.append(two_digit_word(n))
    return " ".join([p for p in parts if p])

def amount_in_words(amount):
    rupees = int(amount)
    paise = int(round((amount - rupees) * 100))
    words = number_to_words_indian(rupees) + " and {}/100 Only".format(str(paise).zfill(2))
    return "Rupees " + words

# Watermark creator with perfect ratio
def create_watermark(logo_path, target_page_width_points= A4[0], scale_fraction=0.7):
    if not os.path.exists(logo_path):
        return None
    try:
        im = PILImage.open(logo_path).convert("RGBA")
        orig_w_px, orig_h_px = im.size
        # desired width in points (1 point = 1/72 inch). Use target_page_width_points * scale_fraction
        desired_w_points = target_page_width_points * scale_fraction
        # We don't know image DPI in px/inch; assume 72 dpi for px->points mapping (common approach)
        # So image pixel width -> points by 1:1 if 72dpi. Compute scaling factor:
        scale = desired_w_points / orig_w_px
        new_w = int(orig_w_px * scale)
        new_h = int(orig_h_px * scale)
        im2 = im.resize((new_w, new_h), PILImage.LANCZOS)
        # Reduce opacity
        alpha = im2.split()[3]
        alpha = alpha.point(lambda p: int(p * 0.12))  # 12% opacity
        im2.putalpha(alpha)
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
        tmp_path = tmp.name
        tmp.close()
        im2.save(tmp_path, "PNG")
        return tmp_path
    except Exception as e:
        print("Watermark gen error:", e)
        return None

# PDF generation (more polished)
def create_payslip_pdf(payload, output_path):
    # register fonts/styles
    styles = getSampleStyleSheet()
    base_font = FONTS.get("name", "Helvetica")
    heading_font = FONTS.get("bold", base_font)
    normal_style = ParagraphStyle("NormalExo", parent=styles["Normal"], fontName=base_font, fontSize=9, leading=11)
    heading_style = ParagraphStyle("HeadingExo", parent=styles["Heading2"], fontName=heading_font, fontSize=12, leading=14, spaceAfter=6)
    small_style = ParagraphStyle("Small", parent=styles["Normal"], fontName=base_font, fontSize=8, leading=10)
    bold_style = ParagraphStyle("Bold", parent=styles["Normal"], fontName=heading_font, fontSize=9)

    doc = SimpleDocTemplate(output_path, pagesize=A4,
                            rightMargin=18*mm, leftMargin=18*mm,
                            topMargin=18*mm, bottomMargin=18*mm)
    story = []

    # Header row: Logo (left) + Company Name/Info (right)
    logo_path = COMPANY.get("logo_path")
    header_data = []
    if os.path.exists(logo_path):
        try:
            # keep aspect ratio for header logo (width 50mm)
            img = RLImage(logo_path, width=50*mm, height=50*mm*0.33)  # approximate height
            header_data.append([img, Paragraph(f"<b>{COMPANY['name']}</b><br/>{COMPANY['location']}<br/>Phone: {COMPANY['phone']}<br/>{COMPANY['headquarters']}", bold_style)])
        except Exception:
            header_data.append([Paragraph(f"<b>{COMPANY['name']}</b>", heading_style), Paragraph(f"{COMPANY['location']}", normal_style)])
    else:
        header_data.append([Paragraph(f"<b>{COMPANY['name']}</b>", heading_style), Paragraph(f"{COMPANY['location']}", normal_style)])

    t_header = Table(header_data, colWidths=[55*mm, 110*mm])
    t_header.setStyle(TableStyle([
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("ALIGN",(1,0),(1,0),"RIGHT"),
        ("BOTTOMPADDING",(0,0),(-1,-1),6),
    ]))
    story.append(t_header)
    story.append(Spacer(1,6))

    # Title bar
    story.append(Paragraph(f"PAYSLIP - {payload['pay_period']}", heading_style))
    story.append(Spacer(1,6))

    # Employee info box (two columns)
    emp = payload.get("employee", {})
    info1 = [
        ["Employee Name:", emp.get("name","")],
        ["Employee ID:", emp.get("employee_id","")],
        ["Department:", emp.get("department","")],
        ["Designation:", emp.get("designation","")],
    ]
    info2 = [
        ["PAN:", emp.get("pan","")],
        ["PF No:", emp.get("pf","")],
        ["UAN:", emp.get("uan","")],
        ["Date of Joining:", emp.get("doj","")],
    ]
    info_rows = []
    maxlen = max(len(info1), len(info2))
    for i in range(maxlen):
        row = []
        left = info1[i] if i < len(info1) else ["",""]
        right = info2[i] if i < len(info2) else ["",""]
        row = [left[0], left[1], right[0], right[1]]
        info_rows.append(row)
    info_tbl = Table(info_rows, colWidths=[28*mm, 45*mm, 28*mm, 45*mm])
    info_tbl.setStyle(TableStyle([
        ("BOX",(0,0),(-1,-1),0.5,colors.grey),
        ("INNERGRID",(0,0),(-1,-1),0.25,colors.lightgrey),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("BACKGROUND",(0,0),(1,0),colors.whitesmoke),
    ]))
    story.append(info_tbl)
    story.append(Spacer(1,8))

    # Earnings & Deductions area side-by-side
    earnings = payload.get("earnings", {})
    deductions = payload.get("deductions", {})
    earn_rows = [["EARNINGS","AMOUNT (INR)"]]
    for k,v in earnings.items():
        earn_rows.append([k, f"{v:,.2f}"])
    earn_rows.append(["Gross Earnings", f"{payload.get('gross',0):,.2f}"])

    ded_rows = [["DEDUCTIONS","AMOUNT (INR)"]]
    for k,v in deductions.items():
        ded_rows.append([k, f"{v:,.2f}"])
    ded_rows.append(["Total Deductions", f"{payload.get('total_deductions',0):,.2f}"])

    # Build side-by-side combined table
    max_len = max(len(earn_rows), len(ded_rows))
    while len(earn_rows) < max_len:
        earn_rows.append(["",""])
    while len(ded_rows) < max_len:
        ded_rows.append(["",""])
    combined = []
    for i in range(max_len):
        combined.append([earn_rows[i][0], earn_rows[i][1], ded_rows[i][0], ded_rows[i][1]])

    combined_tbl = Table(combined, colWidths=[60*mm, 30*mm, 60*mm, 30*mm])
    combined_tbl.setStyle(TableStyle([
        ("GRID",(0,0),(-1,-1),0.25,colors.black),
        ("BACKGROUND",(0,0),(1,0),colors.HexColor("#f2f7fb")),
        ("BACKGROUND",(2,0),(3,0),colors.HexColor("#f2f7fb")),
        ("ALIGN",(1,0),(1,-1),"RIGHT"),
        ("ALIGN",(3,0),(3,-1),"RIGHT"),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("FONTNAME",(0,0),(-1,-1), base_font),
    ]))
    story.append(combined_tbl)
    story.append(Spacer(1,10))

    # Summary block
    summary_data = [
        ["Gross Earnings", f"INR {payload.get('gross',0):,.2f}"],
        ["Total Deductions", f"INR {payload.get('total_deductions',0):,.2f}"],
        ["Net Pay", f"INR {payload.get('net_pay',0):,.2f}"]
    ]
    summary_tbl = Table(summary_data, colWidths=[100*mm, 50*mm])
    summary_tbl.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(1,0),colors.whitesmoke),
        ("BOX",(0,0),(-1,-1),0.5,colors.black),
        ("ALIGN",(1,0),(1,-1),"RIGHT"),
        ("FONTNAME",(0,0),(-1,-1), heading_font),
    ]))
    story.append(summary_tbl)
    story.append(Spacer(1,8))

    story.append(Paragraph(f"Amount in words: <b>{amount_in_words(payload.get('net_pay',0))}</b>", small_style))
    story.append(Spacer(1,18))

    # Signatures area
    sig_tbl = Table([["Prepared By", "", "Authorized Signatory", ""]], colWidths=[40*mm, 40*mm, 40*mm, 40*mm])
    sig_tbl.setStyle(TableStyle([
        ("LINEBELOW",(0,1),(0,1),0.25,colors.black),
        ("LINEBELOW",(2,1),(2,1),0.25,colors.black),
        ("TOPPADDING",(0,0),(-1,-1),12),
    ]))
    story.append(sig_tbl)
    story.append(Spacer(1,12))
    story.append(Paragraph(f"<small>{COMPANY['name']} | {COMPANY['location']} | Phone: {COMPANY['phone']}</small>", small_style))

    # Watermark generation & draw function
    watermark_temp = create_watermark(logo_path, target_page_width_points=A4[0], scale_fraction=0.7)

    def add_watermark(canvas_obj, doc_obj):
        if watermark_temp and os.path.exists(watermark_temp):
            page_w, page_h = A4
            with PILImage.open(watermark_temp) as p:
                img_w_px, img_h_px = p.size
            # use points directly because create_watermark saved scaled image sized for points mapping
            # Draw centered
            x = (page_w - img_w_px) / 2.0
            y = (page_h - img_h_px) / 2.0
            try:
                canvas_obj.saveState()
                canvas_obj.drawImage(watermark_temp, x, y, width=img_w_px, height=img_h_px, mask='auto')
                canvas_obj.restoreState()
            except Exception as e:
                pass

    try:
        doc.build(story, onFirstPage=add_watermark, onLaterPages=add_watermark)
    finally:
        if watermark_temp and os.path.exists(watermark_temp):
            try:
                os.remove(watermark_temp)
            except Exception:
                pass

@app.route("/")
def index():
    emps = load_employees()
    logo_exists = os.path.exists(COMPANY.get("logo_path", "static/logo.png"))
    return render_template("index.html", employees=emps, company=COMPANY, logo_exists=logo_exists)

@app.route("/employee/add", methods=["POST"])
def add_employee():
    data = load_employees()
    new_id = 1
    if data:
        new_id = max(int(e['id']) for e in data) + 1
    # Expanded attributes
    emp = {
        "id": new_id,
        "name": request.form.get("name"),
        "employee_id": request.form.get("employee_id"),
        "email": request.form.get("email"),
        "phone": request.form.get("phone"),
        "department": request.form.get("department"),
        "designation": request.form.get("designation"),
        "doj": request.form.get("doj"),
        "location": request.form.get("location"),
        "ctc": request.form.get("ctc"),
        "pf": request.form.get("pf"),
        "pan": request.form.get("pan"),
        "uan": request.form.get("uan"),
        "esic": request.form.get("esic"),
        "bank": request.form.get("bank"),
        "account": request.form.get("account"),
        "ifsc": request.form.get("ifsc"),
        "branch": request.form.get("branch")
    }
    data.append(emp)
    save_employees(data)
    flash("Employee added successfully.")
    return redirect(url_for("index"))

@app.route("/upload_logo", methods=["POST"])
def upload_logo():
    f = request.files.get("logo")
    if not f:
        flash("No file selected.")
        return redirect(url_for("index"))
    allowed = {"png","jpg","jpeg","gif"}
    filename = f.filename
    if "." in filename and filename.rsplit(".",1)[1].lower() in allowed:
        save_path = os.path.join("static", "logo.png")
        f.save(save_path)
        flash("Logo uploaded.")
    else:
        flash("Invalid file type. Use png/jpg/jpeg/gif.")
    return redirect(url_for("index"))

@app.route("/employee/<int:emp_id>/generate", methods=["GET","POST"])
def generate(emp_id):
    emp = get_employee(emp_id)
    if not emp:
        flash("Employee not found.")
        return redirect(url_for("index"))
    if request.method == "GET":
        return render_template("generate.html", employee=emp, company=COMPANY)

    # Collect earnings/deductions form fields (expanded UI allows adding more)
    earnings = {
        "Basic": float(request.form.get("basic",0) or 0),
        "HRA": float(request.form.get("hra",0) or 0),
        "Conveyance": float(request.form.get("conveyance",0) or 0),
        "Special Allowance": float(request.form.get("special_allowance",0) or 0),
        "Other": float(request.form.get("other_earn",0) or 0)
    }
    gross = sum(earnings.values())
    deductions = {
        "Employee PF": float(request.form.get("emp_pf",0) or 0),
        "Employer PF": float(request.form.get("empr_pf",0) or 0),
        "Professional Tax": float(request.form.get("prof_tax",0) or 0),
        "TDS": float(request.form.get("tds",0) or 0),
        "Other Deduction": float(request.form.get("other_ded",0) or 0),
    }
    total_ded = sum(deductions.values())
    net_pay = gross - total_ded

    payload = {
        "employee": emp,
        "employee_name": emp.get("name"),
        "employee_id": emp.get("employee_id"),
        "pay_date": request.form.get("pay_date") or datetime.now().strftime("%d/%m/%Y"),
        "pay_period": request.form.get("pay_period") or datetime.now().strftime("%B %Y"),
        "paid_days": request.form.get("paid_days", 30),
        "lop_days": request.form.get("lop_days", 0),
        "earnings": earnings,
        "deductions": deductions,
        "gross": gross,
        "total_deductions": total_ded,
        "net_pay": net_pay
    }

    safe_period = payload['pay_period'].replace(' ','_')
    fname = f"payslip_{emp['employee_id']}_{safe_period}.pdf"
    out_path = os.path.join(OUTPUT_DIR, fname)
    create_payslip_pdf(payload, out_path)
    return send_file(out_path, as_attachment=True)

if __name__ == "__main__":
    app.run(debug=True, port=5000)
