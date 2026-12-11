# Caviar Content Studio — AI
Frontend: https://stoliarovd-mitrey.github.io/black_edition/description-constructor/
Existing Google Sheets export and import remain unchanged.

## One-time setup
1. Create an OpenAI API project and API key at https://platform.openai.com/api-keys . Enable API billing if needed. ChatGPT subscription does not pay for API calls. Never put the key in HTML, browser localStorage, GitHub, or chat.
2. Go to https://dash.cloudflare.com/ → Workers & Pages → Create application → Worker. Give it a name (e.g. caviar-content-ai). Deploy the starter worker, then Edit code. Replace all starter code with the contents of worker.js in this directory, then Deploy.
3. In the Worker Settings → Variables and Secrets, configure:
   - OPENAI_API_KEY (Secret): your project API key.
   - GOOGLE_CLIENT_ID (Text): the exact OAuth web client ID already configured in the constructor.
   - ALLOWED_EMAIL (Secret): your permitted Gmail or Google Workspace email. Multiple permitted addresses may be comma-separated. For accounts using a third-party email without Workspace, also configure ALLOWED_SUB (the verified Google account subject ID).
   - OPENAI_MODEL (optional Text): defaults to gpt-4.1; choose another image-capable Responses model with Structured Outputs if available to your API project.
   Deploy changes. The Worker must be accessible at its HTTPS workers.dev URL.
4. Open the frontend → ИИ · Настройки. Enter the Worker base URL (no /generate suffix), Save, then sign in with Google. Use the same permitted account. The login token stays in page memory; after expiry sign in again. Existing Google Drive OAuth remains separate and unchanged. The JS origin must be https://stoliarovd-mitrey.github.io .
5. Add a model, enter name/category/materials, upload an optional image, then generate RU. Edit the texts and translate the approved RU to EN. Export as before.

## Privacy and operation
- API requests are authenticated using signed Google ID tokens and restricted to the configured accounts. CORS alone is not authentication.
- Images are resized in browser and kept in memory only. Text and facts are stored in local browser draft and exported JSON. A generation request sends the supplied model details and image to OpenAI via the Worker. API request uses store:false, which does not imply zero retention by the provider.
- API key lives in Worker secrets. Set usage alerts and appropriate project rate limits in OpenAI; do not expose the Worker to unknown users. Each click can incur cost.
- Generated text is not published automatically. User reviews it. Unknown facts appear in review notes. RU generation replaces the current RU and clears stale EN after confirmation. EN translation retains the ordering and blank fields of RU.
- The original Google Sheets schema is unchanged; generation facts, photo, and review notes are not exported to Sheets.
- This repository contains frontend and backend source; deployment and real API calls require the account owner's setup.

## Test after configuration
Sign in, create a dummy model with name/category/materials, upload a product image, generate RU, edit a line, translate EN, export. Check the two Google Sheets tabs and empty photo/price/link columns. If API returns 401, sign in again or check the configured Client ID. If 403, check ALLOWED_EMAIL. If 502, check API key/billing/model.
