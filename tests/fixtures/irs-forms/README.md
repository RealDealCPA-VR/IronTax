# Blank IRS forms for tests/test_documents.py

These are the fillable PDFs the IRS publishes, downloaded on 2026-12-30. They are kept unchanged. The tests fill them
with pypdf and read them back with `irontax.documents`, which takes each box from the caption in the form's own XFA
template (for example "1. Wages, tips, other compensation."). No tax figure comes from these files.

| File | Form | URL | SHA-256 |
|---|---|---|---|
| fw2.pdf | Form W-2, Wage and Tax Statement (the form posted for 2027) | https://www.irs.gov/pub/irs-pdf/fw2.pdf | 55084dd96f9f368ca54bcbcb38c4f1c4aeb521ccd61bcc58d413bdfb18017a8a |
| f1099int.pdf | Form 1099-INT (Rev. January 2024) | https://www.irs.gov/pub/irs-pdf/f1099int.pdf | ee7697c9b29374596fd9645b157b7312d121ae3c2f76bebf68908c3fc2b739e6 |
| f1099div.pdf | Form 1099-DIV (Rev. January 2024) | https://www.irs.gov/pub/irs-pdf/f1099div.pdf | 4ea1de804ff1db921753bd6319beeccfe4647299e03d79816e04d852a9cd1435 |
| f1099r.pdf | Form 1099-R (2026) | https://www.irs.gov/pub/irs-pdf/f1099r.pdf | d3de9319bed344f02621f97760a50bd19093de22f7d1e3352bd8ff10f61a4c44 |
| f1098.pdf | Form 1098, Mortgage Interest Statement (Rev. April 2025) | https://www.irs.gov/pub/irs-pdf/f1098.pdf | 304da9c0f67a46ff04ba831359185dc13dde335199cbf7c413dc879e5410dd87 |
| f1099g.pdf | Form 1099-G (Rev. December 2026) | https://www.irs.gov/pub/irs-pdf/f1099g.pdf | 65a416c52508d8a3d77ee1734194767d1e1c8a607c778fd1914dd1a62da569a2 |
| f1099nec.pdf | Form 1099-NEC (Rev. December 2026) | https://www.irs.gov/pub/irs-pdf/f1099nec.pdf | 68a8f00078be6dd6a4912cc4209df317b31840d5fe19560222d39df9f2f7ff49 |
| f1099b.pdf | Form 1099-B (the form posted for 2027) | https://www.irs.gov/pub/irs-pdf/f1099b.pdf | af28f32c74b5d7a8604024adaffc768de351a32c1818dc8d952e46d85942f5d0 |
