"""Write synthetic bank datasets for trying PrismBI. Every name, number and amount is invented.

    pip install openpyxl
    python scripts/make_sample_data.py [--out sample_data] [--loans 25000]
"""
import argparse
import csv
import random
from datetime import date, timedelta
from pathlib import Path
import openpyxl
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

random.seed(42)
args = argparse.ArgumentParser(description="Synthetic bank data")
args.add_argument("--out", default="sample_data", type=Path)
args.add_argument("--loans", default=25000, type=int)
args = args.parse_args()
OUT = args.out
OUT.mkdir(parents=True, exist_ok=True)
AS_ON = date(2026, 11, 30)

BRANCHES = [(f"BR{i:03d}", city, state, zone) for i, (city, state, zone) in enumerate([
    ("Jaipur", "Rajasthan", "North"), ("Jodhpur", "Rajasthan", "North"), ("Udaipur", "Rajasthan", "North"),
    ("Delhi", "Delhi", "North"), ("Chandigarh", "Punjab", "North"), ("Lucknow", "Uttar Pradesh", "North"),
    ("Mumbai", "Maharashtra", "West"), ("Pune", "Maharashtra", "West"), ("Ahmedabad", "Gujarat", "West"),
    ("Surat", "Gujarat", "West"), ("Indore", "Madhya Pradesh", "Central"), ("Bhopal", "Madhya Pradesh", "Central"),
    ("Bengaluru", "Karnataka", "South"), ("Chennai", "Tamil Nadu", "South"), ("Hyderabad", "Telangana", "South"),
    ("Kochi", "Kerala", "South"), ("Kolkata", "West Bengal", "East"), ("Patna", "Bihar", "East"),
    ("Bhubaneswar", "Odisha", "East"), ("Guwahati", "Assam", "East")], start=1)]
FIRST = "Aarav Vivaan Aditya Ishaan Kabir Ananya Diya Meera Riya Saanvi Arjun Neha Rohan Pooja Karan Sneha Vikram Nisha".split()
LAST = "Sharma Verma Patel Iyer Reddy Khan Das Nair Singh Gupta Joshi Mehta Bose Rao Chauhan Yadav".split()
PRODUCTS = [("Home Loan", "Secured", 1_500_000, 9_000_000, 8.4, 240), ("Vehicle Loan", "Secured", 300_000, 1_500_000, 10.5, 60),
            ("Two Wheeler Loan", "Secured", 50_000, 180_000, 14.0, 36), ("MSME Loan", "Secured", 500_000, 5_000_000, 12.5, 84),
            ("Gold Loan", "Secured", 25_000, 800_000, 11.0, 24), ("Personal Loan", "Unsecured", 50_000, 1_000_000, 15.5, 60),
            ("Agri Loan", "Secured", 50_000, 700_000, 9.5, 36)]

money = lambda lo, hi: round(random.uniform(lo, hi), 2)
pick = random.choice
day = lambda back: AS_ON - timedelta(days=random.randint(0, back))


def customer(i):
    code, city, state, zone = pick(BRANCHES)
    return {
        "as_on_date": AS_ON, "bank_name": "Sample Bank (Fictional)", "branch_code": code, "branch_name": f"{city} Branch",
        "city": city, "state": state, "zone": zone, "customer_id": f"CUST{100000 + i}",
        "customer_name": f"{pick(FIRST)} {pick(LAST)}", "customer_type": pick(["Individual"] * 7 + ["Proprietor", "Partnership", "Company"]),
        "gender": pick(["M", "F"]), "age": random.randint(21, 68), "occupation": pick(["Salaried", "Self Employed", "Business", "Farmer", "Retired"]),
        "annual_income": money(180_000, 3_000_000), "pan_masked": f"XXXXX{random.randint(0, 9999):04d}X",
        "mobile_masked": f"XXXXXX{random.randint(0, 9999):04d}", "kyc_status": pick(["Verified"] * 9 + ["Pending"]),
        "risk_category": pick(["Low"] * 6 + ["Medium"] * 3 + ["High"]), "cibil_score": random.randint(580, 860),
        "rm_code": f"RM{random.randint(1, 120):04d}",
    }


def loan(i):
    row = customer(i)
    name, security, lo, hi, rate, tenure = pick(PRODUCTS)
    sanctioned = round(random.randint(lo, hi), -3)
    disbursed = sanctioned if random.random() < 0.85 else round(sanctioned * random.uniform(0.5, 0.95), 2)
    paid = random.randint(1, tenure - 1)
    r = rate / 1200
    emi = round(disbursed * r * (1 + r) ** tenure / ((1 + r) ** tenure - 1), 2)
    principal_paid = round(disbursed * ((1 + r) ** paid - 1) / ((1 + r) ** tenure - 1), 2)
    principal_os = round(disbursed - principal_paid, 2)
    dpd = pick([0] * 80 + [random.randint(1, 30)] * 9 + [random.randint(31, 60)] * 4 + [random.randint(61, 90)] * 3 + [random.randint(91, 400)] * 4)
    bucket = "Current" if dpd == 0 else "1-30" if dpd <= 30 else "31-60" if dpd <= 60 else "61-90" if dpd <= 90 else "90+"
    asset = "Standard" if dpd <= 90 else "Sub-Standard" if dpd <= 365 else "Doubtful"
    overdue_emis = 0 if dpd == 0 else dpd // 30 + 1
    overdue = round(min(emi * overdue_emis, principal_os), 2)
    overdue_interest = round(overdue * 0.35, 2)
    overdue_principal = round(overdue - overdue_interest, 2)
    accrued = round(principal_os * rate / 100 / 365 * random.randint(1, 30), 2)
    penal = round(overdue * 0.02, 2)
    provision_pct = {"Standard": 0.4, "Sub-Standard": 15, "Doubtful": 25}[asset]
    collateral = round(sanctioned * random.uniform(1.1, 1.8), 2) if security == "Secured" else 0.0
    sanction_date = AS_ON - timedelta(days=paid * 30 + random.randint(10, 40))
    demand = round(emi, 2)
    collected = demand if dpd == 0 else round(demand * random.uniform(0, 0.6), 2)
    row.update({
        "loan_account_no": f"LN{2026000000 + i}", "application_no": f"APP{500000 + i}", "product_name": name, "product_category": security,
        "scheme_code": f"SCH{random.randint(1, 25):03d}", "loan_purpose": pick(["Purchase", "Construction", "Working Capital", "Consumption", "Agriculture"]),
        "sourcing_channel": pick(["Branch", "DSA", "Online", "Dealer"]), "sanction_date": sanction_date,
        "disbursement_date": sanction_date + timedelta(days=7), "maturity_date": sanction_date + timedelta(days=tenure * 30),
        "sanctioned_amount": sanctioned, "disbursed_amount": disbursed, "undisbursed_amount": round(sanctioned - disbursed, 2),
        "interest_rate_pct": rate, "rate_type": pick(["Fixed", "Floating"]), "tenure_months": tenure, "emi_amount": emi,
        "emi_frequency": "Monthly", "emi_paid_count": paid, "emi_balance_count": tenure - paid, "overdue_emi_count": overdue_emis,
        "principal_paid": principal_paid, "principal_outstanding": principal_os, "interest_accrued": accrued,
        "overdue_principal": overdue_principal, "overdue_interest": overdue_interest, "total_overdue": overdue,
        "penal_charges": penal, "other_charges": money(0, 1500), "total_outstanding": round(principal_os + accrued + penal, 2),
        "dpd_days": dpd, "dpd_bucket": bucket, "sma_status": {"Current": "Nil", "1-30": "SMA-0", "31-60": "SMA-1", "61-90": "SMA-2", "90+": "NPA"}[bucket],
        "asset_classification": asset, "npa_flag": "Y" if dpd > 90 else "N", "npa_date": AS_ON - timedelta(days=dpd - 90) if dpd > 90 else None,
        "provision_pct": provision_pct, "provision_amount": round(principal_os * provision_pct / 100, 2),
        "collateral_type": pick(["Property", "Vehicle", "Gold", "Equipment"]) if collateral else "None",
        "collateral_value": collateral, "ltv_pct": round(principal_os / collateral * 100, 2) if collateral else None,
        "insurance_status": pick(["Active", "Active", "Expired", "Not Required"]), "guarantor_flag": pick(["Y", "N", "N"]),
        "repayment_mode": pick(["NACH", "NACH", "UPI", "Cheque", "Cash"]), "nach_bounce_count": 0 if dpd == 0 else random.randint(1, 6),
        "current_month_demand": demand, "current_month_collection": collected, "collection_shortfall": round(demand - collected, 2),
        "collection_efficiency_pct": round(collected / demand * 100, 2), "last_payment_date": day(60), "last_payment_amount": collected or emi,
        "next_due_date": AS_ON + timedelta(days=5), "restructured_flag": "Y" if random.random() < 0.03 else "N",
        "written_off_flag": "N", "collection_agent": f"COL{random.randint(1, 60):03d}", "legal_status": "Notice Sent" if dpd > 90 else "Nil",
        "currency": "INR", "account_status": "Active",
        "pincode": random.randint(110001, 855999), "marital_status": pick(["Married", "Single"]),
        "residence_type": pick(["Owned", "Rented", "Family"]), "co_applicant_flag": pick(["Y", "N", "N"]),
        "processing_fee": round(sanctioned * 0.01, 2), "processing_fee_gst": round(sanctioned * 0.0018, 2),
        "foir_pct": round(random.uniform(20, 65), 2), "credit_officer_code": f"CO{random.randint(1, 80):04d}",
    })
    return row


def deposit(i):
    row = customer(i)
    opening, credit = money(1_000, 900_000), money(0, 400_000)
    debit = round(random.uniform(0, opening + credit), 2)
    row.update({
        "account_no": f"SB{3000000000 + i}", "account_type": pick(["Savings", "Current", "Fixed Deposit", "Recurring Deposit", "Salary"]),
        "open_date": day(2500), "currency": "INR", "opening_balance": opening, "total_credit": credit, "total_debit": debit,
        "closing_balance": round(opening + credit - debit, 2), "average_monthly_balance": money(1_000, 700_000),
        "interest_rate_pct": pick([3.0, 3.5, 6.5, 7.1, 7.5]), "interest_accrued": money(0, 5_000), "lien_amount": pick([0.0] * 9 + [5000.0]),
        "upi_enabled": pick(["Y", "N"]), "netbanking_enabled": pick(["Y", "N"]), "debit_card": pick(["Y", "N"]),
        "nominee_registered": pick(["Y", "Y", "N"]), "account_status": pick(["Active"] * 9 + ["Dormant"]),
    })
    return row


def transaction(i, accounts):
    acct = pick(accounts)
    kind, amount = pick(["CREDIT", "DEBIT"]), money(100, 250_000)
    return {
        "txn_id": f"TXN{9000000 + i}", "txn_date": day(90), "value_date": AS_ON - timedelta(days=random.randint(0, 90)),
        "account_no": acct["account_no"], "customer_id": acct["customer_id"], "branch_code": acct["branch_code"],
        "zone": acct["zone"], "txn_type": kind, "channel": pick(["UPI", "IMPS", "NEFT", "RTGS", "ATM", "Branch", "POS"]),
        "amount": amount, "debit_amount": amount if kind == "DEBIT" else 0.0, "credit_amount": amount if kind == "CREDIT" else 0.0,
        "currency": "INR", "reference_no": f"REF{random.randint(10**9, 10**10 - 1)}", "status": pick(["SUCCESS"] * 19 + ["FAILED"]),
        "narration": pick(["Salary", "Bill payment", "Fund transfer", "Cash deposit", "EMI", "Purchase"]),
    }


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


loans = [loan(i) for i in range(1, args.loans + 1)]
deposits = [deposit(i) for i in range(1, 5001)]
txns = [transaction(i, deposits) for i in range(1, 20001)]

summary = []
for code, city, state, zone in BRANCHES:
    rows = [r for r in loans if r["branch_code"] == code]
    total = lambda k: round(sum(r[k] for r in rows), 2)
    npa = round(sum(r["principal_outstanding"] for r in rows if r["npa_flag"] == "Y"), 2)
    summary.append({"branch_code": code, "branch_name": f"{city} Branch", "state": state, "zone": zone, "loan_count": len(rows),
                    "disbursed_amount": total("disbursed_amount"), "principal_outstanding": total("principal_outstanding"),
                    "total_overdue": total("total_overdue"), "npa_amount": npa,
                    "npa_pct": round(npa / total("principal_outstanding") * 100, 2),
                    "current_month_demand": total("current_month_demand"), "current_month_collection": total("current_month_collection"),
                    "collection_efficiency_pct": round(total("current_month_collection") / total("current_month_demand") * 100, 2)})

write_csv(OUT / "loan_portfolio.csv", loans)
write_csv(OUT / "transactions.csv", txns)

# Excel: a smaller loan sheet keeps the workbook quick to open and upload.
wb = openpyxl.Workbook(write_only=True)
for title, rows in [("Loan_Portfolio", loans[:8000]), ("Deposits", deposits), ("Transactions", txns[:10000]), ("Branch_Summary", summary)]:
    ws = wb.create_sheet(title)
    ws.freeze_panes = "A2"
    heads = list(rows[0])
    for n, h in enumerate(heads, 1):
        ws.column_dimensions[get_column_letter(n)].width = max(14, len(h) + 2)
    cells = []
    for h in heads:
        c = WriteOnlyCell(ws, h)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1E3A8A")
        cells.append(c)
    ws.append(cells)
    for row in rows:
        ws.append([row[h] for h in heads])
    ws.auto_filter.ref = f"A1:{get_column_letter(len(heads))}{len(rows) + 1}"
wb.save(OUT / "bank_mis_sample.xlsx")

for p in sorted(OUT.iterdir()):
    print(f"{p.name}: {p.stat().st_size / 1e6:.1f} MB")
print(f"Written to {OUT.resolve()}")
