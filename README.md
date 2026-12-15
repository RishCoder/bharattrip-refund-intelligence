# BharatTrip AI Refund Operations PoC

A local Streamlit proof of concept for the agreed BharatTrip refund workflow. Uses synthetic demo data and SQLite persistence.

## Run

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Open the local URL printed by Streamlit (usually http://localhost:8501).

## Optional LLM extraction

Set `OPENAI_API_KEY` in the environment before starting Streamlit. The app then attempts LLM-assisted JSON extraction using `OPENAI_MODEL` (defaults to `gpt-4.1-mini`). If the key is absent or the API call fails, the app falls back to local rule-based extraction. Do not paste production personal or payment data into this demo.

## Demo roles

Use the sidebar to switch between Support, Finance and Manager. This is a demonstration selector, not real authentication. Production access control must be implemented server-side.

## Scope and limitations

- Synthetic seed data only.
- Email/WhatsApp messages are pasted manually; no inbox or messaging integration.
- Notifications are simulated and are not actually sent.
- Duplicate detection flags candidates; no automatic merge or payout action occurs.
- AI does not approve or reject refunds.
- Proposed SLA targets remain provisional pending Support and Finance validation.
