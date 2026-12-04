import pytest
from decimal import Decimal
from handler import execute_action, handle_webhook, PRODUCT_SLUG

def test_execute_action_sync_payout_settlement_default_payload():
    payload = {
        "order_id": "MLB-987654321",
        "listing_type": "gold_pro",
        "shipping_mode": "me2",
        "tax_regime": "simples_nacional",
        "storage_fee_applied": 12.5,
        "is_full_fulfillment": True,
        "payout_amount": 450.75
    }
    tenant_ctx = {"access_token": "TEST_TOKEN"}

    result = execute_action("sync_payout_settlement", payload, tenant_ctx)

    assert isinstance(result, dict)
    assert result["action"] == "sync_payout_settlement"
    assert result["product_slug"] == PRODUCT_SLUG
    assert result["status"] == "synchronized"
    assert result["order_id"] == "MLB-987654321"
    assert result["payout_amount"] == 450.75
    assert result["freight_deduction"] == 18.50
    assert result["net_settled_amount"] == 432.25
    assert isinstance(result["brcode_checksum"], str)
    assert len(result["brcode_checksum"]) == 4
    assert "timestamp" in result

def test_execute_action_secondary_actions_edge_cases():
    tenant_ctx = {"access_token": "TEST_TOKEN"}

    # Test calculate_net_margin_per_sku with edge values
    margin_payload = {
        "listing_type": "gold_special",
        "selling_price": 75.00,
        "tax_regime": "mei",
        "is_full_fulfillment": False
    }
    margin_res = execute_action("calculate_net_margin_per_sku", margin_payload, tenant_ctx)
    
    assert margin_res["action"] == "calculate_net_margin_per_sku"
    assert margin_res["status"] == "calculated"
    assert margin_res["selling_price"] == 75.00
    assert margin_res["breakdown"]["fixed_fee"] == 6.00  # under 79.00 threshold
    assert margin_res["breakdown"]["full_handling_fee"] == 0.00
    assert "net_margin_amount" in margin_res
    assert "net_margin_percentage" in margin_res

    # Test audit_full_storage_fees with storage days > 60
    storage_payload = {
        "storage_fee_applied": 50.00,
        "item_volume_m3": 0.01,
        "days_in_storage": 65
    }
    storage_res = execute_action("audit_full_storage_fees", storage_payload, tenant_ctx)

    assert storage_res["action"] == "audit_full_storage_fees"
    assert storage_res["status"] == "audited"
    assert storage_res["audit_cohort_days"] == 65
    assert storage_res["expected_storage_fee"] > 0
    assert isinstance(storage_res["margin_leakage_detected"], bool)

def test_handle_webhook_integration():
    payload = {
        "order_id": "MLB-111222333",
        "payout_amount": 200.00,
        "shipping_mode": "fulfillment",
        "listing_type": "gold",
        "tax_regime": "lucro_presumido"
    }
    tenant_ctx = {"access_token": "WEBHOOK_TOKEN"}

    response = handle_webhook("orders/paid", payload, tenant_ctx)

    assert isinstance(response, dict)
    assert response["handled"] is True
    assert response["event_type"] == "orders/paid"
    assert response["product_slug"] == PRODUCT_SLUG
    assert response["routed_action"] == "sync_payout_settlement"
    assert isinstance(response["received_at"], str)
    
    exec_res = response["execution_result"]
    assert exec_res["action"] == "sync_payout_settlement"
    assert exec_res["net_settled_amount"] == 181.50

def test_boundary_zero_and_invalid_values():
    tenant_ctx = {"access_token": "TOKEN"}

    # Zero selling price boundary
    zero_payload = {
        "selling_price": 0.00,
        "listing_type": "unknown_tier",
        "tax_regime": "unknown_regime"
    }
    zero_res = execute_action("calculate_net_margin_per_sku", zero_payload, tenant_ctx)
    assert zero_res["selling_price"] == 0.0
    assert zero_res["net_margin_percentage"] == 0.0

    # Unknown action falls back safely to calculate_net_margin_per_sku
    fallback_res = execute_action("non_existent_action", {"selling_price": 100.00}, tenant_ctx)
    assert fallback_res["action"] == "calculate_net_margin_per_sku"
    assert fallback_res["status"] == "calculated"

    # Invalid types raise ValueError
    with pytest.raises(ValueError):
        execute_action("sync_payout_settlement", "not_a_dict", tenant_ctx)  # type: ignore

    with pytest.raises(ValueError):
        execute_action("sync_payout_settlement", {}, "not_a_dict")  # type: ignore

    # Webhook handling fallback route
    webhook_fallback = handle_webhook("unknown.event", {"selling_price": 120.00}, tenant_ctx)
    assert webhook_fallback["handled"] is True
    assert webhook_fallback["routed_action"] == "calculate_net_margin_per_sku"