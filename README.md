# Frameform

A product advertising studio website with a FastAPI backend, a lightweight client portal and local operator tools. The portfolio contains three original AI-generated concept stills and proposed shot plans. They are illustrative examples. No client campaigns, performance metrics or endorsements are implied.

## Run locally

Use Python 3.12 and a virtual environment. No Node build or third-party credentials are required.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn studio:app --port 3000
```

Open http://localhost:3000. Local requests persist in `private/studio.db`. The server creates its tables on first start. Stop and restart the process to pick up Python changes. The application serves only the `web/` directory as static content. GitHub Pages alone cannot run this application.

## Contact the studio

The Contact section lists clearly marked, non-clickable demo details. Replace them in `web/index.html` with verified business channels before launch. The message form saves an OPEN request of kind `contact` in the inbox. View it with the commands below, reply manually by email and track its status with the support command. A call request records a preferred time for staff to confirm.

## Operate the studio

The web form creates a durable request and an event in one transaction. Look up incoming requests from a private shell on the server. Use the same environment variables, database and file storage for the CLI and server. No admin routes are exposed on the public site.

```bash
python manage.py inbox
python manage.py show "$REF"
python manage.py support "$TICKET" WAITING
python manage.py support "$TICKET" RESOLVED
```

- Set REF or TICKET to the corresponding request UUID. Contact the requester manually after reviewing their details. A call is a request until separately confirmed. Refunds, complaints and legal tickets escalate to staff. A public ticket cannot freeze someone else's order.
- Verify the recipient and product rights independently. Agree on one deliverable per order. For a bundle or monthly plan, arrange a written schedule and issue a separate scoped order for each master. There is no subscription billing.
- Prepare a private UTF-8 terms file specifying the product, format, duration, license, due dates, revision limits, tax and fee breakdown, cancellation and refund terms. Use the full, approved total in integer minor units. Supported currency codes are INR, USD, EUR and GBP, subject to merchant eligibility. The following commands take operator-supplied values.

```bash
python manage.py quote "$REF" "$TOTAL_MINOR" "$CURRENCY" "$REVISION_COUNT" "$TERMS_FILE"
python manage.py publish "$REF" "$EXACT_BRAND" "$WATERMARKED_MP4" "$CLEAN_MP4" --qc-approved
```

The quote command prints a seven-day bearer link. Deliver it privately to the verified approver. Protect terminal output and history. Anyone holding this link can act for this project. The URL fragment is removed after loading. Reopen the original link to return after checkout. Only token hashes are stored. Rotate or revoke immediately after suspected exposure.

```bash
python manage.py reissue "$REF"
python manage.py revoke "$REF"
python manage.py hold "$REF"
```

A hold blocks further reviews, checkout and access. Investigate before restoring any access. A hold or link revocation does not cancel an already issued payment link. Cancel it separately with the provider when necessary.

Single-ad previews may be attached before acceptance. Other projects need an accepted quote and an authenticated creative brief. Check licenses, claims, packaging, audio rights and the exact watermark and master manually. The publish command checks file differences and records hashes. It does not render ads, detect watermarks or validate creative content. Run it again only for requested revisions. Use a separately reviewed change order when the revision budget runs out. The customer approves one exact version. Access grants are logged with its digest. A grant records authorization, not completed file transfer.

## Storage and configuration

The app reads environment variables directly. Use a secret manager or process environment. Do not commit environment files, data, terms or media. The example variable names are in `.env.example`.

- Set SITE_URL to the actual HTTPS origin for private links. Use a trusted TLS proxy with bounded requests, rate limits and correct client IP forwarding. The app limits valid requests to 12 per source address per ten-minute window. Configure proxy trust only for known addresses.
- For a production pilot set DATABASE_URL to a dedicated PostgreSQL database using the postgresql+psycopg driver. Use least privilege. Plan schema migrations before upgrading an existing database. SQLite is for local use.
- Mount a durable encrypted volume at STUDIO_DATA outside the repository. Keep the same volume available to each process. Use restricted permissions and encrypted backups. Define retention, deletion and recovery procedures.
- The projects and events tables are the built-in inbox and event log. There is no external CRM dispatcher, mail sender, calendar synchronization or tax invoicing service. Review the inbox, issue invoices and send receipts manually. No automatic marketing outreach runs.

## Payments

Checkout is disabled until configured. Use an isolated staging database and synthetic files with Razorpay test credentials. Set ALLOW_TEST_PAYMENTS=1 only there. Test events can unlock staging downloads. Never mix test and live credentials or data.

1. Configure the four Razorpay variables. ACCOUNT is the merchant account ID including its acc_ prefix. The webhook secret is independent of the API key secret.
2. Configure HTTPS POST to `/api/razorpay` for payment_link.paid, refund.created, refund.processed and payment.dispute.created. Use a dedicated account or endpoint for this application.
3. A customer accepts a quote and requests a hosted payment link. The server uses the stored amount and reference and disables partial payments. Repeated checkout returns the same link. If link creation times out, reconcile the reference with the provider before further action.
4. The application authenticates raw events, checks merchant and event identity, then fetches the payment link and captured payment from the provider. A browser redirect cannot authorize delivery. Refunds and disputes block access, including events arriving before capture. Retry failed webhook delivery from the provider dashboard after investigation.
5. Before going live, verify the complete workflow against your own sandbox, including the checkout hostname, payment capture settings, retries, failed payments, disputes and refunds. Confirm legal terms, business identity, account eligibility, tax handling and support ownership. Use live keys only after those checks. Configure monitoring and reconciliation for missed events.

See the [payment link API](https://razorpay.com/docs/api/payments/payment-links/create-standard/), [webhook verification](https://razorpay.com/docs/webhooks/validate-test/) and [payment lookup](https://razorpay.com/docs/api/payments/fetch-with-id/).

## Verify

```bash
python -m pytest -q
ruff check .
ruff format --check .
```

Set TEST_DATABASE_URL to a disposable PostgreSQL database using the postgresql+psycopg driver for a second run. Each test uses a temporary schema. The payment tests use mocked provider reads and locally signed fixtures. They never charge a card.

For the optional browser smoke test, install FFmpeg with libx264 and use a Chromium build with H.264 playback. Keep port 3290 free.

```bash
python -m pip install playwright
CHROMIUM_PATH=/usr/bin/chromium python tests/browser.py
```

The test starts an isolated server, checks 12 viewport widths, submits requests, issues quotes, submits a brief, plays a synthetic preview, approves it and checks that an unconfigured checkout stays locked.

The self-hosted Manrope variable font is distributed under the [SIL Open Font License](web/assets/OFL.txt).
