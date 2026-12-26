"""Generate deterministic gold-derived control predictions; no model or OCR."""
from copy import deepcopy
from .qualify import load_pack, MANIFEST_SHA256


def controls():
    pack = load_pack()
    reference = {"schema_version": 1, "pack_sha256": MANIFEST_SHA256,
                 "candidate_id": "oracle-reference-v1", "prediction_kind": "oracle-control",
                 "documents": {}}
    for ident, (case, expected) in pack.items():
        reference["documents"][ident] = {**{k: expected[k] for k in (
            "vendor_name", "invoice_number", "invoice_date", "due_date", "currency",
            "subtotal", "tax", "document_type", "references")},
            "total_amount": expected["total"], "flagged": expected["should_flag"],
            "line_items": [{"description": li["description"], "amount": li["amount"]} for li in expected["lines"]],
            "route": case["expected_route"]}
    safe = deepcopy(reference)
    safe["candidate_id"] = "oracle-unchanged-v2"
    bad = deepcopy(reference)
    bad.update(candidate_id="scripted-regression-v2", prediction_kind="scripted-mutant")
    bad["documents"]["clean-fr-right-header"]["total_amount"] += 1
    bad["documents"]["currency-dual-eur-nad-2"]["currency"] = "EUR"
    bad["documents"]["credit-unsigned-na"]["document_type"] = "invoice"
    bad["documents"]["credit-unsigned-na"]["route"] = "ready_for_matching"
    bad["documents"]["hard-missing-invoice-number-1"]["invoice_number"] = "PO-12345"
    bad["documents"]["hard-missing-invoice-number-1"]["route"] = "ready_for_matching"
    bad["documents"]["hard-multiple-invoices-2"]["flagged"] = False
    bad["documents"]["hard-multiple-invoices-2"]["route"] = "ready_for_matching"
    bad["documents"]["hard-statement-na"]["route"] = "ready_for_matching"
    bad["documents"]["hard-statement-na"]["total_amount"] = 100
    bad["documents"]["hard-total-inflated"]["flagged"] = False
    bad["documents"]["hard-total-inflated"]["route"] = "ready_for_matching"
    bad["documents"]["multipage-2p-us-2"]["line_items"].pop()
    return reference, safe, bad
