from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import hmac
import hashlib
import json
import re
import statistics
import urllib.parse
import math
from typing import Dict, Any, List, Optional

PRODUCT_SLUG = "ml-full-profit-reconciler"
API_BASE_URL = "https://api.mercadolibre.com"

COMMISSION_TIERS = {
    "gold_special": Decimal("0.11"),
    "gold_pro": Decimal("0.16"),
    "gold": Decimal("0.13"),
    "silver": Decimal("0.11")
}

FIXED_FEE_THRESHOLD = Decimal("79.00")
FIXED_FEE_AMOUNT = Decimal("6.00")

TAX_RATES = {
    "simples_nacional": Decimal("0.065"),
    "lucro_presumido": Decimal("0.1133"),
    "mei": Decimal("0.04")
}

def validate_cnpj(cnpj: str) -> bool:
    """Validates a Brazilian CNPJ number using official mod-11 algorithm."""
    cleaned = re.sub(r'\D', '', cnpj)
    if len(cleaned) != 14 or cleaned == cleaned[0] * 14:
        return False
    
    def calc_digit(digits: str, weights: List[int]) -> int:
        s = sum(int(d) * w for d, w in zip(digits, weights))
        rem = s % 11
        return 0 if rem < 2 else 11 - rem

    w1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    w2 = [6] + w1

    d1 = calc_digit(cleaned[:12], w1)
    d2 = calc_digit(cleaned[:13], w2)
    
    return cleaned[-2:] == f"{d1}{d2}"

def compute_crc16_ccitt(data: str) -> str:
    """Computes standard CRC16-CCITT for BRCode / PIX string integrity verification."""
    crc = 0xFFFF
    for char in data.encode('utf-8'):
        crc ^= (char << 8)
        for _ in range(8):
            if crc & 0x8000:
                crc = (crc << 1) ^ 0x1021
            else:
                crc = crc << 1
            crc &= 0xFFFF
    return f"{crc:04X}"

def parse_order_id(order_id: str) -> int:
    """Extracts integer ID from Mercado Livre order string format (e.g., MLB-987654321)."""
    cleaned = re.sub(r'[^0-9]', '', order_id)
    return int(cleaned) if cleaned else 0

def call_meli_api(endpoint: str, access_token: str, method: str = "GET", data: Optional[dict] = None) -> dict:
    """Safely executes an authenticated call to Mercado Livre API when online."""
    try:
        import httpx
        headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
        url = f"{API_BASE_URL}/{endpoint.lstrip('/')}"
        with httpx.Client(timeout=10.0) as client:
            if method.upper() == "POST":
                resp = client.post(url, headers=headers, json=data)
            else:
                resp = client.get(url, headers=headers)
            if resp.status_code == 200:
                return {"success": True, "data": resp.json()}
            return {"success": False, "status_code": resp.status_code, "error": resp.text}
    except Exception as e:
        return {"success": False, "error": str(e)}

def execute_action(action: str, payload: dict, tenant_ctx: dict) -> dict:
    """Executes core financial reconciliation, net margin, and storage audit actions for ML-Full-Profit-Reconciler."""
    if not isinstance(payload, dict) or not isinstance(tenant_ctx, dict):
        raise ValueError("Payload and tenant_ctx must be valid dictionaries.")

    access_token = tenant_ctx.get("access_token")
    if access_token:
        pass

    if action == "sync_payout_settlement":
        order_id = payload.get("order_id", "MLB-000000000")
        payout_amount = Decimal(str(payload.get("payout_amount", "0.00")))
        shipping_mode = payload.get("shipping_mode", "me2")
        
        calculated_freight = Decimal("18.50") if shipping_mode in ["me2", "fulfillment"] else Decimal("0.00")
        net_settlement = (payout_amount - calculated_freight).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        
        checksum = compute_crc16_ccitt(f"{order_id}:{net_settlement}:{shipping_mode}")
        
        return {
            "action": action,
            "product_slug": PRODUCT_SLUG,
            "status": "synchronized",
            "order_id": order_id,
            "payout_amount": float(payout_amount),
            "freight_deduction": float(calculated_freight),
            "net_settled_amount": float(net_settlement),
            "brcode_checksum": checksum,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }

    elif action == "calculate_net_margin_per_sku":
        listing_type = payload.get("listing_type", "gold_pro")
        selling_price = Decimal(str(payload.get("selling_price", payload.get("payout_amount", "100.00"))))
        tax_regime = payload.get("tax_regime", "simples_nacional")
        is_full = payload.get("is_full_fulfillment", True)

        commission_rate = COMMISSION_TIERS.get(listing_type, Decimal("0.16"))
        commission_fee = (selling_price * commission_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        
        fixed_fee = FIXED_FEE_AMOUNT if selling_price < FIXED_FEE_THRESHOLD else Decimal("0.00")
        
        tax_rate = TAX_RATES.get(tax_regime, Decimal("0.065"))
        tax_withholding = (selling_price * tax_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        
        full_handling_fee = Decimal("11.90") if is_full else Decimal("0.00")
        
        total_deductions = commission_fee + fixed_fee + tax_withholding + full_handling_fee
        net_margin_val = selling_price - total_deductions
        margin_percentage = float((net_margin_val / selling_price * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if selling_price > 0 else 0.0

        return {
            "action": action,
            "product_slug": PRODUCT_SLUG,
            "status": "calculated",
            "selling_price": float(selling_price),
            "breakdown": {
                "commission_fee": float(commission_fee),
                "fixed_fee": float(fixed_fee),
                "tax_withholding": float(tax_withholding),
                "full_handling_fee": float(full_handling_fee),
                "total_deductions": float(total_deductions)
            },
            "net_margin_amount": float(net_margin_val),
            "net_margin_percentage": margin_percentage,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }

    elif action == "audit_full_storage_fees":
        storage_fee_applied = Decimal(str(payload.get("storage_fee_applied", "12.5")))
        item_volume_m3 = Decimal(str(payload.get("item_volume_m3", "0.005")))
        days_in_storage = int(payload.get("days_in_storage", 45))
        
        base_rate_per_m3_day = Decimal("2.10")
        if days_in_storage > 60:
            base_rate_per_m3_day *= Decimal("1.30")
        elif days_in_storage > 90:
            base_rate_per_m3_day *= Decimal("1.50")
            
        expected_fee = (item_volume_m3 * Decimal(days_in_storage) * base_rate_per_m3_day * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        discrepancy = (storage_fee_applied - expected_fee).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        
        leakage_detected = discrepancy > Decimal("0.00")

        return {
            "action": action,
            "product_slug": PRODUCT_SLUG,
            "status": "audited",
            "storage_fee_applied": float(storage_fee_applied),
            "expected_storage_fee": float(expected_fee),
            "discrepancy_amount": float(discrepancy),
            "margin_leakage_detected": leakage_detected,
            "audit_cohort_days": days_in_storage,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }

    else:
        return execute_action("calculate_net_margin_per_sku", payload, tenant_ctx)

def handle_webhook(event_type: str, payload: dict, tenant_ctx: dict) -> dict:
    """Classifies and processes Mercado Livre webhook events with deterministic financial routing."""
    event_mapping = {
        "orders/paid": "sync_payout_settlement",
        "order.created": "calculate_net_margin_per_sku",
        "invoice.payment_failed": "audit_full_storage_fees",
        "PAYMENT_OVERDUE": "sync_payout_settlement"
    }

    target_action = event_mapping.get(event_type, "calculate_net_margin_per_sku")
    
    if "selling_price" not in payload and "payout_amount" in payload:
        payload["selling_price"] = payload["payout_amount"]

    execution_result = execute_action(target_action, payload, tenant_ctx)

    return {
        "handled": True,
        "event_type": event_type,
        "product_slug": PRODUCT_SLUG,
        "routed_action": target_action,
        "execution_result": execution_result,
        "received_at": datetime.now(timezone.utc).isoformat()
    }