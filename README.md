# ML-Full-Profit-Reconciler (MERCADOLIVRE)

Automates the reconciliation of Mercado Envios Full storage fees, variable commission tiers, and tax withholding (Retenção de Impostos) against actual payout settlements to identify margin leakage in real-time.

- **Live Cloud Console & OAuth Install:** https://www.cronorio.com.br/platform-hub/apps/mercadolivre/ml-full-profit-reconciler
- **REST Execution Endpoint:** `https://www.cronorio.com.br/platform-hub/api/mercadolivre/ml-full-profit-reconciler/execute`
- **Webhook Receiver:** `https://www.cronorio.com.br/platform-hub/webhooks/mercadolivre/ml-full-profit-reconciler`
- **Commercial License (Stripe / PIX):** https://www.cronorio.com.br/venture-studio/apps/ml-full-profit-reconciler/checkout.php?plan=Pro&amount=79

## Run Tests Locally
```bash
pytest test_handler.py -v
```
