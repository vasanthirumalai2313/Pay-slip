# app.py
import os
import json
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, send_file, flash
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
from reportlab.lib.styles import getSampleStyleSheet
from config import COMPANY

app = Flask(__name__)
app.secret_key = "change_this_secret_for_prod"
DATA_FILE = "employees.json"
OUTPUT_DIR = os.path.join("output", "payslips")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Ensure employees.json exists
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

# Convert number to words (Indian system) — supports up to crores reasonably
# Simple implementation, not locale-perfect but adequate for payslip amounts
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
    # amount is float or int
    rupees = int(amount)
    paise = int(round((amount - rupees) * 100))
    words = number_to_words_indian(rupees) + " and {}/100 Only".format(str(paise).zfill(2))
    return "Rupees " + words

def create_payslip_pdf(payload, output_path):
    # payload: dict with company, employee, earnings, deductions, pay info
    doc = SimpleDocTemplate(output_path, pagesize=A4,
                            rightMargin=20*mm, leftMargin=20*mm,
                            topMargin=20*mm, bottomMargin=20*mm)
    styles = getSampleStyleSheet()
    story = []

    # Header with logo and company details
    logo_path = COMPANY.get("logo_path")
    header_data = []
    if os.path.exists(logo_path):
        im = Image(logo_path, width=50*mm, height=15*mm)
        header_data.append([im, Paragraph(f"<b>{COMPANY['name']}</b><br/>{COMPANY['location']}<br/>Phone: {COMPANY['phone']}<br/>HQ: {COMPANY['headquarters']}", styles['Normal'])])
    else:
        header_data.append([Paragraph(f"<b>{COMPANY['name']}</b>", styles['Title']), Paragraph(f"{COMPANY['location']}<br/>Phone: {COMPANY['phone']}", styles['Normal'])])

    t = Table(header_data, colWidths=[60*mm, 100*mm])
    t.setStyle(TableStyle([
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
        ("BOTTOMPADDING",(0,0),(-1,-1),6),
    ]))
    story.append(t)
    story.append(Spacer(1, 6))

    # Title
    story.append(Paragraph(f"<b>PAYSLIP FOR THE MONTH OF {payload['pay_period']}</b>", styles['Title']))
    story.append(Spacer(1, 8))

    # Employee & pay metadata table
    meta = [
        ["Employee Name:", payload['employee_name'], "Employee ID:", payload['employee_id']],
        ["Pay Date:", payload['pay_date'], "Pay Period:", payload['pay_period']],
        ["Paid Days:", str(payload.get('paid_days', '')), "LOP Days:", str(payload.get('lop_days', ''))],
        ["Bank:", payload.get('bank_name',''), "Account:", payload.get('account','')]
    ]
    mt = Table(meta, colWidths=[30*mm, 60*mm, 30*mm, 60*mm])
    mt.setStyle(TableStyle([
        ("GRID", (0,0), (-1,-1), 0.25, colors.white),
        ("VALIGN", (0,0), (-1,-1), "TOP"),
    ]))
    story.append(mt)
    story.append(Spacer(1, 8))

    # Earnings and Deductions side-by-side
    earnings = payload.get('earnings', {})
    deductions = payload.get('deductions', {})
    earnings_rows = [["EARNINGS", "AMOUNT (INR)"]]
    for k,v in earnings.items():
        earnings_rows.append([k, f"{v:,.2f}"])
    earnings_rows.append(["Gross Earnings", f"{payload.get('gross',0):,.2f}"])

    ded_rows = [["DEDUCTIONS", "AMOUNT (INR)"]]
    for k,v in deductions.items():
        ded_rows.append([k, f"{v:,.2f}"])
    ded_rows.append(["Total Deductions", f"{payload.get('total_deductions',0):,.2f}"])

    # Build combined table
    max_len = max(len(earnings_rows), len(ded_rows))
    # pad lists
    while len(earnings_rows) < max_len:
        earnings_rows.append(["",""])
    while len(ded_rows) < max_len:
        ded_rows.append(["",""])
    combined = []
    for i in range(max_len):
        combined.append([earnings_rows[i][0], earnings_rows[i][1], ded_rows[i][0], ded_rows[i][1]])

    ct = Table(combined, colWidths=[55*mm, 30*mm, 55*mm, 30*mm])
    ct.setStyle(TableStyle([
        ("GRID",(0,0),(-1,-1),0.25,colors.black),
        ("BACKGROUND",(0,0),(1,0),colors.lightgrey),
        ("BACKGROUND",(2,0),(3,0),colors.lightgrey),
        ("ALIGN",(1,0),(1,-1),"RIGHT"),
        ("ALIGN",(3,0),(3,-1),"RIGHT"),
    ]))
    story.append(ct)
    story.append(Spacer(1, 10))

    # Net pay summary
    story.append(Paragraph(f"<b>Total Net Pay: INR {payload.get('net_pay',0):,.2f}</b>", styles['Heading3']))
    story.append(Paragraph(f"Amount in Words: {amount_in_words(payload.get('net_pay',0))}", styles['Normal']))
    story.append(Spacer(1, 8))

    story.append(Paragraph("-- This is a system-generated document. --", styles['Italic']))
    story.append(Spacer(1,8))
    story.append(Paragraph("Made for demoTm (Sample payslip generator)", styles['Normal']))

    # Build PDF
    doc.build(story)

@app.route("/")
def index():
    emps = load_employees()
    return render_template("index.html", employees=emps, company=COMPANY)

@app.route("/employee/add", methods=["POST"])
def add_employee():
    data = load_employees()
    # simple id assignment
    new_id = 1
    if data:
        new_id = max(int(e['id']) for e in data) + 1
    emp = {
        "id": new_id,
        "name": request.form.get("name"),
        "employee_id": request.form.get("employee_id"),
        "pf": request.form.get("pf"),
        "pan": request.form.get("pan"),
        "bank": request.form.get("bank"),
        "account": request.form.get("account"),
        "branch": request.form.get("branch"),
        "designation": request.form.get("designation","")
    }
    data.append(emp)
    save_employees(data)
    flash("Employee added.")
    return redirect(url_for("index"))

@app.route("/employee/<int:emp_id>/generate", methods=["GET","POST"])
def generate(emp_id):
    emp = get_employee(emp_id)
    if not emp:
        flash("Employee not found.")
        return redirect(url_for("index"))
    if request.method == "GET":
        return render_template("generate.html", employee=emp, company=COMPANY)
    # POST: create payslip
    earnings = {
        "Basic": float(request.form.get("basic",0) or 0),
        "HRA": float(request.form.get("hra",0) or 0),
        "Special Pay": float(request.form.get("spl_pay",0) or 0),
        "Travel Allowance": float(request.form.get("travel",0) or 0),
    }
    gross = sum(earnings.values())
    deductions = {
        "Income Tax": float(request.form.get("income_tax",0) or 0),
        "Processing": float(request.form.get("processing",0) or 0),
        "LOP": float(request.form.get("lop",0) or 0),
    }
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
        "earnings": earnings,
        "deductions": deductions,
        "gross": gross,
        "total_deductions": total_ded,
        "net_pay": net_pay
    }

    fname = f"payslip_{emp['employee_id']}_{payload['pay_period'].replace(' ','_')}.pdf"
    out_path = os.path.join(OUTPUT_DIR, fname)
    create_payslip_pdf(payload, out_path)
    return send_file(out_path, as_attachment=True)

if __name__ == "__main__":
    app.run(debug=True, port=5000)
