# app.py
import os
import json
import tempfile
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, send_file, flash
from PIL import Image as PILImage
from config import COMPANY

# reportlab
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Flowable
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

app = Flask(__name__)
app.secret_key = "change_this_secret_for_prod"
DATA_FILE = "employees.json"
OUTPUT_DIR = os.path.join("output", "payslips")
FONTS_DIR = os.path.join("static", "fonts")
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs("static", exist_ok=True)
os.makedirs(FONTS_DIR, exist_ok=True)

# initialize employees.json
if not os.path.exists(DATA_FILE):
    with open(DATA_FILE, "w") as f:
        json.dump([], f, indent=2)

# register Exo2 fonts if present
def register_fonts():
    try:
        reg_regular = os.path.join(FONTS_DIR, "Exo2-Regular.ttf")
        reg_bold = os.path.join(FONTS_DIR, "Exo2-Bold.ttf")
        if os.path.exists(reg_regular):
            pdfmetrics.registerFont(TTFont("Exo2", reg_regular))
        if os.path.exists(reg_bold):
            pdfmetrics.registerFont(TTFont("Exo2-Bold", reg_bold))
    except Exception as e:
        print("Font registration failed:", e)

register_fonts()

# helpers for employees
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

# number to words (Indian)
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
# def amount_in_words(amount):
#     rupees = int(amount)
#     paise = int(round((amount - rupees) * 100))
#     words = number_to_words_indian(rupees) + " and {}/100 Only".format(str(paise).zfill(2))
#     return "Rupees " + words

def amount_in_words(amount):
    """
    Convert a numeric amount to words for Indian formatting.

    - If paise == 0: returns "Rupees <...> only"
    - If paise > 0: returns "Rupees <...> and <Paise in words> Paise only"

    Example:
      17000.00 -> "Rupees Seventeen Thousand only"
      17000.50 -> "Rupees Seventeen Thousand and Fifty Paise only"
    """
    rupees = int(amount)
    # round so 1.999 becomes 2.00 properly
    paise = int(round((amount - rupees) * 100))

    rupee_words = number_to_words_indian(rupees).strip()
    if rupee_words == "":
        rupee_words = "Zero"

    if paise == 0:
        # no paise -> omit the "and 00/100" part
        return f"Rupees {rupee_words} only"
    else:
        # convert paise to words (handles 1..99)
        paise_words = two_digit_word(paise).strip()
        if paise_words == "":
            paise_words = str(paise)
        # e.g., "Rupees Seventeen Thousand and Fifty Paise only"
        return f"Rupees {rupee_words} and {paise_words} Paise only"


# watermark creation (keeps aspect ratio)
def create_watermark(logo_path, alpha_factor=0.12, max_width_px=1400):
    if not os.path.exists(logo_path):
        return None
    try:
        im = PILImage.open(logo_path).convert("RGBA")
        w,h = im.size
        if w > max_width_px:
            ratio = max_width_px / float(w)
            im = im.resize((int(w*ratio), int(h*ratio)), PILImage.LANCZOS)
        alpha = im.split()[3]
        alpha = alpha.point(lambda p: int(p * alpha_factor))
        im.putalpha(alpha)
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
        tmp_path = tmp.name
        tmp.close()
        im.save(tmp_path, format="PNG")
        return tmp_path
    except Exception as e:
        print("Watermark error:", e)
        return None

# Decor draw: header band, header content, watermark, footer separators & phrase
def draw_decor(canvas_obj, doc_obj, watermark_path=None):
    page_w, page_h = A4
    band_height = 42 * mm
    canvas_obj.saveState()
    # header band - black
    try:
        canvas_obj.setFillColor(colors.HexColor(COMPANY.get("primary_color", "#000000")))
    except Exception:
        canvas_obj.setFillColor(colors.black)
    canvas_obj.rect(0, page_h - band_height, page_w, band_height, stroke=0, fill=1)
    # draw header logo (left) preserving aspect ratio
    logo_path = COMPANY.get("logo_path", "static/logo.png")
    logo_w_pt = 40 * mm
    if os.path.exists(logo_path):
        try:
            with PILImage.open(logo_path) as p:
                orig_w, orig_h = p.size
                ratio = (logo_w_pt) / orig_w
                logo_h_pt = orig_h * ratio
            x = 18 * mm
            y = page_h - band_height + (band_height - logo_h_pt) / 2.0
            canvas_obj.drawImage(logo_path, x, y, width=logo_w_pt, height=logo_h_pt, mask='auto')
        except Exception as e:
            print("header logo error:", e)
    # company text (white) aligned to left beside logo
    try:
        font_name = "Exo2-Bold" if "Exo2-Bold" in pdfmetrics.getRegisteredFontNames() else "Helvetica-Bold"
        canvas_obj.setFont(font_name, 13)
    except Exception:
        canvas_obj.setFont("Helvetica-Bold", 13)
    x_text = 18 * mm + logo_w_pt + 8 * mm
    y_text = page_h - band_height/2 + 6
    canvas_obj.setFillColor(colors.white)
    canvas_obj.drawString(x_text, y_text, COMPANY.get("name", "demoTm"))
    # address/phone/email smaller
    canvas_obj.setFont("Helvetica", 8.5)
    canvas_obj.drawString(x_text, y_text - 12, COMPANY.get("address", ""))
    canvas_obj.drawString(x_text, y_text - 22, f"Ph: {COMPANY.get('phone','')}  •  {COMPANY.get('email','')}")
    canvas_obj.restoreState()

    # watermark (from background logo path)
    if watermark_path and os.path.exists(watermark_path):
        try:
            with PILImage.open(watermark_path) as p:
                ow, oh = p.size
                target_w = page_w * 0.72
                ratio = target_w / float(ow)
                target_h = oh * ratio
            x = (page_w - target_w) / 2.0
            y = (page_h - target_h) / 2.0 - 6*mm
            canvas_obj.saveState()
            canvas_obj.drawImage(watermark_path, x, y, width=target_w, height=target_h, mask='auto')
            canvas_obj.restoreState()
        except Exception as e:
            print("watermark draw error", e)

    # footer separators & phrase centered near bottom (draw only once near bottom)
    try:
        canvas_obj.saveState()
        canvas_obj.setStrokeColor(colors.grey)
        canvas_obj.setLineWidth(0.6)
        margin_x = 18 * mm
        y1 = 60  # points up from bottom
        x1 = margin_x
        x2 = page_w - margin_x
        # long line above phrase
        canvas_obj.line(x1, y1 + 28, x2, y1 + 28)
        # long line below phrase
        canvas_obj.line(x1, y1 - 8, x2, y1 - 8)
        # phrase centered between lines
        phrase = "This is a computer generated payslip and does not require any further authentication"
        # choose font
        font_name2 = "Exo2" if "Exo2" in pdfmetrics.getRegisteredFontNames() else "Helvetica"
        canvas_obj.setFont(font_name2, 8.5)
        canvas_obj.setFillColor(colors.black)
        w = canvas_obj.stringWidth(phrase, font_name2, 8.5)
        canvas_obj.drawString((page_w - w) / 2.0, y1 + 8, phrase)
    except Exception as e:
        print("footer drawing error", e)
    finally:
        canvas_obj.restoreState()

# Create the payslip PDF with sections laid out in requested order
def create_payslip_pdf(payload, output_path):
    # Styles & fonts
    styles = getSampleStyleSheet()
    base_font = "Exo2" if "Exo2" in pdfmetrics.getRegisteredFontNames() else "Helvetica"
    bold_font = "Exo2-Bold" if "Exo2-Bold" in pdfmetrics.getRegisteredFontNames() else "Helvetica-Bold"
    styles.add(ParagraphStyle(name="HeadingExo", fontName=bold_font, fontSize=12, leading=14))
    styles.add(ParagraphStyle(name="NormalExo", fontName=base_font, fontSize=9.5, leading=12))
    styles.add(ParagraphStyle(name="SmallExo", fontName=base_font, fontSize=8.5, leading=10))

    story = []
    # leave space for header band
    story.append(Spacer(1, 46 * mm))

    # Section 2: Payslip title (centered)
    title = f"PAYSLIP FOR THE MONTH OF {payload['pay_period']}"
    story.append(Paragraph(title, ParagraphStyle("title", fontName=bold_font, fontSize=12, alignment=1, spaceAfter=8)))
    story.append(Spacer(1, 6))

    # Section 3: Employee Details (heading + table)
    story.append(Paragraph("EMPLOYEE DETAILS", ParagraphStyle("sec_head", fontName=bold_font, fontSize=10, spaceAfter=6)))
    # Build employee details table with corrected column widths
    custom_attrs = payload.get("custom_attrs", {})
    emp_rows = [
        ["Employee Name", payload['employee_name'], "Employee ID", payload['employee_id']],
        ["Designation", payload.get('designation',''), "Department", payload.get('department','')],
        ["Email", payload.get('email',''), "Phone", payload.get('phone','')],
        ["Bank A/C", payload.get('account',''), "Paid Days", str(payload.get('paid_days',''))]
    ]
    for k,v in custom_attrs.items():
        emp_rows.append([k, str(v), "", ""])
    emp_table = Table(emp_rows, colWidths=[32*mm, 58*mm, 32*mm, 58*mm], hAlign='LEFT')
    emp_table.setStyle(TableStyle([
        ("FONTNAME",(0,0),(-1,-1), base_font),
        ("FONTSIZE",(0,0),(-1,-1),9),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("LINEBELOW",(0,0),(-1,-1),0.25,colors.whitesmoke),
        ("LEFTPADDING",(0,0),(-1,-1),6),
        ("RIGHTPADDING",(0,0),(-1,-1),6),
    ]))
    story.append(emp_table)
    story.append(Spacer(1, 10))

    # Section 4: Income Details (heading + earnings/deductions table)
    story.append(Paragraph("INCOME DETAILS", ParagraphStyle("sec_head2", fontName=bold_font, fontSize=10, spaceAfter=6)))
    earnings = payload.get('earnings', {})
    deductions = payload.get('deductions', {})
    earn_rows = [["EARNINGS", "AMOUNT (INR)"]]
    for k,v in earnings.items():
        earn_rows.append([k, f"{float(v):,.2f}"])
    earn_rows.append(["Gross Earnings", f"{payload.get('gross',0):,.2f}"])
    ded_rows = [["DEDUCTIONS", "AMOUNT (INR)"]]
    for k,v in deductions.items():
        ded_rows.append([k, f"{float(v):,.2f}"])
    ded_rows.append(["Total Deductions", f"{payload.get('total_deductions',0):,.2f}"])
    max_len = max(len(earn_rows), len(ded_rows))
    while len(earn_rows) < max_len:
        earn_rows.append(["",""])
    while len(ded_rows) < max_len:
        ded_rows.append(["",""])
    combined = []
    for i in range(max_len):
        combined.append([earn_rows[i][0], earn_rows[i][1], ded_rows[i][0], ded_rows[i][1]])
    # column widths corrected (earnings wider than deduction label area)
    table_col_widths = [72*mm, 30*mm, 52*mm, 30*mm]
    inc_table = Table(combined, colWidths=table_col_widths)
    inc_table.setStyle(TableStyle([
        ("FONTNAME",(0,0),(-1,-1), base_font),
        ("FONTSIZE",(0,0),(-1,-1),9),
        ("GRID",(0,0),(-1,-1),0.25,colors.grey),
        ("BACKGROUND",(0,0),(1,0),colors.HexColor("#f4f4f4")),
        ("BACKGROUND",(2,0),(3,0),colors.HexColor("#f9f9f9")),
        ("ALIGN",(1,0),(1,-1),"RIGHT"),
        ("ALIGN",(3,0),(3,-1),"RIGHT"),
        ("LEFTPADDING",(0,0),(-1,-1),6),
        ("RIGHTPADDING",(0,0),(-1,-1),6),
    ]))
    story.append(inc_table)
    story.append(Spacer(1, 14))

    # Section 5: Big Net Pay area (wider table, prominent)
    story.append(Paragraph("NET PAY", ParagraphStyle("net_head", fontName=bold_font, fontSize=10)))
    net_amount = f"Rs. {payload.get('net_pay',0):,.2f}"
    net_table = Table([
        [Paragraph("<b>Net Pay (INR)</b>", ParagraphStyle("l", fontName=bold_font, fontSize=11)),
         Paragraph(f"<b>{net_amount}</b>", ParagraphStyle("r", fontName=bold_font, fontSize=11, alignment=2))]
    ], colWidths=[110*mm, 60*mm])
    net_table.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,-1),colors.whitesmoke),
        ("BOX",(0,0),(-1,-1),0.5,colors.grey),
        ("LEFTPADDING",(0,0),(-1,-1),10),
        ("RIGHTPADDING",(0,0),(-1,-1),10),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("FONTNAME",(0,0),(-1,-1), base_font),
    ]))
    story.append(net_table)
    story.append(Spacer(1, 6))
    story.append(Paragraph(f"<b>Amount in Words:</b> {amount_in_words(payload.get('net_pay'))}", styles['Normal']))

    # Final note placeholder (the long separators & phrase are drawn by draw_decor near bottom)
    story.append(Spacer(1, 40))

    

    # watermark from bg logo path (separate)
    watermark_temp = None
    if os.path.exists(COMPANY.get("bg_logo_path", "static/logo_bg.png")):
        watermark_temp = create_watermark(COMPANY.get("bg_logo_path", "static/logo_bg.png"), alpha_factor=0.10)

    doc = SimpleDocTemplate(output_path, pagesize=A4,
                            rightMargin=18*mm, leftMargin=18*mm,
                            topMargin=18*mm, bottomMargin=60*mm)
    onpage = lambda canvas_obj, doc_obj: draw_decor(canvas_obj, doc_obj, watermark_path=watermark_temp)
    try:
        doc.build(story, onFirstPage=onpage, onLaterPages=onpage)
    finally:
        if watermark_temp and os.path.exists(watermark_temp):
            try:
                os.remove(watermark_temp)
            except Exception:
                pass

# Flask routes
@app.route("/")
def index():
    emps = load_employees()
    logo_exists = os.path.exists(COMPANY.get("logo_path", "static/logo.png"))
    bg_exists = os.path.exists(COMPANY.get("bg_logo_path", "static/logo_bg.png"))
    return render_template("index.html", employees=emps, company=COMPANY, logo_exists=logo_exists, bg_exists=bg_exists)

@app.route("/employee/add", methods=["POST"])
def add_employee():
    data = load_employees()
    new_id = 1
    if data:
        new_id = max(int(e['id']) for e in data) + 1
    keys = request.form.getlist("attr_key[]")
    vals = request.form.getlist("attr_value[]")
    custom = {}
    for k,v in zip(keys, vals):
        if k.strip():
            custom[k.strip()] = v.strip()
    emp = {
        "id": new_id,
        "name": request.form.get("name"),
        "employee_id": request.form.get("employee_id"),
        "pf": request.form.get("pf"),
        "pan": request.form.get("pan"),
        "bank": request.form.get("bank"),
        "account": request.form.get("account"),
        "branch": request.form.get("branch"),
        "designation": request.form.get("designation",""),
        "department": request.form.get("department",""),
        "email": request.form.get("email",""),
        "phone": request.form.get("phone",""),
        "custom_attrs": custom
    }
    data.append(emp)
    save_employees(data)
    flash("Employee added.")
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

@app.route("/upload_bg_logo", methods=["POST"])
def upload_bg_logo():
    f = request.files.get("bg_logo")
    if not f:
        flash("No background file selected.")
        return redirect(url_for("index"))
    allowed = {"png","jpg","jpeg","gif"}
    filename = f.filename
    if "." in filename and filename.rsplit(".",1)[1].lower() in allowed:
        save_path = os.path.join("static", "logo_bg.png")
        f.save(save_path)
        flash("Background logo uploaded.")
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
    # dynamic earnings/deductions
    e_keys = request.form.getlist("earn_key[]")
    e_vals = request.form.getlist("earn_val[]")
    d_keys = request.form.getlist("ded_key[]")
    d_vals = request.form.getlist("ded_val[]")
    earnings = {}
    deductions = {}
    for k,v in zip(e_keys, e_vals):
        if k.strip():
            try:
                earnings[k.strip()] = float(v or 0)
            except:
                earnings[k.strip()] = 0.0
    for k,v in zip(d_keys, d_vals):
        if k.strip():
            try:
                deductions[k.strip()] = float(v or 0)
            except:
                deductions[k.strip()] = 0.0
    gross = sum(earnings.values())
    total_ded = sum(deductions.values())
    net_pay = gross - total_ded
    payload = {
        "employee_name": emp["name"],
        "employee_id": emp["employee_id"],
        "pay_date": request.form.get("pay_date") or datetime.now().strftime("%d/%m/%Y"),
        "pay_period": request.form.get("pay_period") or datetime.now().strftime("%B %Y"),
        "paid_days": request.form.get("paid_days", 30),
        "lop_days": request.form.get("lop_days", 0),
        "bank_name": emp.get("bank",""),
        "account": emp.get("account",""),
        "designation": emp.get("designation",""),
        "department": emp.get("department",""),
        "email": emp.get("email",""),
        "phone": emp.get("phone",""),
        "custom_attrs": emp.get("custom_attrs", {}),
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
