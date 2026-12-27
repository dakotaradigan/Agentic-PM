"""What the parser finds in one email or file: a symbol, and the numbers beside it."""
import re
import sys

found = []
for line in sys.argv[1].splitlines():
    symbol, numbers = re.search(r"\b[A-Z]{3,4}\b", line), re.findall(r"(?<!\w)\d+(?:\.\d+)?(?!\w)", line)
    if symbol and numbers:
        found.append(f"{symbol.group()}: quantity {numbers[0]}, cost basis {numbers[1] if len(numbers) > 1 else 0}")
print("\n".join([f"Request opened with {len(found)} position{'' if len(found) == 1 else 's'}", *found]))
