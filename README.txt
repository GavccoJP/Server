RENDER-ONLY CANDIDATE — NOT DEPLOYED

This isolated copy combines the current Gamebase mock (/lh WebSocket) with the local protobuf Game API (/api/*) behind one Render Web Service.

Files:
- server.py: public aiohttp service and /api proxy
- game_api_backend.py: existing local API handler bound to 127.0.0.1:18081 inside the same service
- supabase_schema.sql: table definition for the persistent mock account
- requirements.txt: aiohttp dependency

Supabase persistence:
1. Run supabase_schema.sql in Supabase SQL Editor.
2. Set Render environment variables SUPABASE_URL, SUPABASE_SECRET_KEY (the Supabase `sb_secret_...` key), and optionally SUPABASE_ACCOUNT_ID=local-guest. Keep the secret key only in Render secrets; never put it in the APK.
3. The backend loads and upserts the account JSON through Supabase REST. Without those environment variables it falls back to the local JSON file, which is not persistent on Render Free.

Remaining before this can work from the phone:
1. Route the game's UnityWebRequest URLs to https://gamebase-mock.onrender.com/api/... before the TLS connection. Candidate setter found in dump.cs: UnityWebRequest.set_url RVA 0x2B27054; runtime string replacement is not validated yet.
2. Add required Supabase environment variables and create the table.
3. Deploy only after candidate and APK routing are validated. Nothing here has been pushed or deployed.
