# SMS settings

Admins and directors can open **Settings → Beem SMS** to save the API key, secret key and approved sender ID, enable or disable sending, and switch test mode on or off. Empty key fields preserve saved credentials. Changes apply only to the current organization.

Disabled sending blocks new campaigns and pauses queued/scheduled campaigns. Enabling resumes eligible campaigns on their next dispatch. A provider request already in flight cannot be recalled. Test mode simulates sending and marks messages sent without contacting Beem.

Deployment: run `alembic upgrade head` from `backend` before starting the updated application. Set a stable, strong `SMS_SETTINGS_KEY` server secret for credential encryption; if absent, the app uses the configured `JWT_SECRET_KEY`. All instances must share that key. Keep it with database backups: changing it without re-encrypting stored credentials prevents decryption. No default development key is used for this encryption.

Existing environment configuration remains effective until an organization's first settings save. That save preserves environment credentials when key fields are blank. Subsequent saves use the organization's stored configuration. Credentials are encrypted in the database and are never returned by the settings API.

API: `GET /sms/settings` returns status, sender ID, credential-presence flags and composition limits to SMS users. `PUT /sms/settings` accepts `enabled`, `dry_run`, `sender_id` and optional replacement `api_key`/`secret_key`, restricted to admin/director.
