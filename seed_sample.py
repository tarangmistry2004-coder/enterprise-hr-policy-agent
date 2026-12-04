# seed_samples.py  (indexes the fictional sample policies; safe to re-run, it replaces by doc_id)
from pathlib import Path
from ingest import index_file

FOLDER = Path("data/policies")
SAMPLES = {
    "leave_policy.md": {"doc_id": "HR-LEAVE-01", "title": "Leave Policy",
                        "doc_type": "handbook", "effective_date": "2026-01-01"},
    "compliance_memo_2026_03.md": {"doc_id": "CM-2026-03", "title": "Compliance Memo: PTO Carry-Over",
                                   "doc_type": "compliance_memo", "effective_date": "2026-04-01"},
    "health_insurance_booklet.md": {"doc_id": "INS-01", "title": "Health Insurance Booklet",
                                    "doc_type": "insurance", "effective_date": "2026-01-01"},
}

for filename, meta in SAMPLES.items():
    chunks = index_file(FOLDER / filename, {**meta, "filename": filename})
    print(f"{filename}: {chunks} chunks")