# O-1 Smart intake form

One form per household. The RM adds each account with its custodian file. The form checks the file at once and names what is missing.

**Question it answers:** can an RM send a complete request for several accounts in one go, with no questions afterwards?

- Run a case: python3 read_file.py
- Open: index.html

The first line runs the part that reads a file, without the form.

**Try the form (3 minutes):** open `index.html` in a browser.

1. Press Submit on the empty form. It names each missing field.
2. Add a second account. Choose `schwab-sample.csv` for one account and `fidelity-sample.txt` for the other. Read what the form says about cost basis.
3. Fill in the rest and submit.

It sends nothing and saves nothing.
