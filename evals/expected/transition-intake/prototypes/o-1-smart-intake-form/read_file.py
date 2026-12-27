"""What the form says about one custodian file. The same quick rules as in index.html."""
import sys

KNOWN = ["AAPL", "MSFT", "VTI", "BND", "JNJ"]  # stands in for the security master

head, *lines = sys.argv[1].strip().splitlines() or [""]
mark, basis = ("|", "Cost Basis Total") if "|" in head else (",", "Cost Basis")
names = [name.strip() for name in head.split(mark)]
if basis not in names:
    sys.exit(print("We cannot read this format yet. An analyst reads it by hand."))
rows = [dict(zip(names, (cell.strip() for cell in line.split(mark)))) for line in lines if line.strip()]
print(f"{'Fidelity' if mark == '|' else 'Schwab'} file, {len(rows)} position{'' if len(rows) == 1 else 's'}")
for row in rows:
    review = "" if row.get(basis) and row["Symbol"] in KNOWN else ", for review"
    print(f"{row['Symbol']}: quantity {row.get('Quantity')}, cost basis {row.get(basis) or 'empty'}{review}")
