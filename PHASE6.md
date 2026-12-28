# DataPilot AI — Phase 6 reports

In Studio, open a saved dataset's EDA view, select a field page, and choose PDF or Excel. The export is generated locally from the sampled EDA summary for the current field page only; it is not a raw-data export or a report of every field. Repeat for other pages.

Reports include the dataset ID, page, row and analyzed counts, limits, insights, and field statistics. XLSX cells are stored as strings to avoid formula execution. Long values are truncated; non-ASCII characters in the PDF are represented by Unicode escapes.

API: GET /api/reports/{key}/{pdf|xlsx}?page=0 with the X-DataPilot: local header. Page is zero-based. Backend requirements include openpyxl and ReportLab.

Test with: python -m unittest discover -s tests -p test_phase6.py -v