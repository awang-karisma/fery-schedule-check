# Notification templates

Edit these JSON files and push to `main`; the next check run uses them. Secrets (webhook
URLs, tokens, auth headers) never go here: they stay in GitHub secrets and the channel adds
them when sending.

| File | Used for |
| --- | --- |
| `notify/message.json` | Wording shared by every channel: titles, one line per change, marks |
| `notify/pushover.json` | Pushover (Messages API form fields, or JSON to `PUSHOVER_WEBHOOK_URL`) |
| `notify/discord.json` | Discord webhook JSON |
| `notify/slack.json` | Slack / Mattermost incoming webhook JSON |
| `notify/webhook.json` | Generic JSON webhook (`WEBHOOK_URL`) |

Keys starting with `_` (like `_comment`) are ignored.

## Placeholders

Write `{{name}}` inside any string.

- A string that is only one placeholder keeps the value's type: `"important": "{{important}}"`
  sends `true`, and `"event": "{{event}}"` sends the whole change object.
- If such a value is empty, the key is left out (e.g. `url` when no Pages URL is known).
- Unknown placeholders fail the run before anything is fetched, with the list of valid names.

### `message.json`

| Key | Placeholders |
| --- | --- |
| `title_available`, `title_changed` | `route` (the trip, e.g. `Bali → Lombok`) |
| `title_provider_status` | none |
| `line_added`, `line_changed`, `line_removed` | `mark`, `provider`, `departure`, `ship` (with a leading space, or empty), `ship_name`, `route`, `booking_url`, `details` (changed lines only) |
| `mark_available`, `mark_unavailable` | none |
| `url_title` | none |
| `more` | `count` (lines cut off when the message is too long) |

### Channel files (`payload`, optional `payload_important`)

`payload` is the request body. `payload_important`, if present, is used instead when tickets
became bookable (e.g. Discord sends a different colour and a ping text).
`max_message_length` cuts `{{message}}` to fit the service (`null` means no limit).

| Placeholder | Value |
| --- | --- |
| `title` | Title from `message.json` |
| `message` | All change lines joined with newlines |
| `url`, `url_title` | GitHub Pages link and its label |
| `important` | `true` when something became bookable |
| `route` | The trip, e.g. `Bali → Lombok` (each trip that changed gets its own notification) |
| `summary` | Short summary, e.g. `ALP: 1 new; Ferizy: 2 changed` |
| `at` | Time of the change (ISO 8601) |
| `added_count`, `removed_count`, `changed_count` | Numbers of changed departures |
| `event` | The full change event, as stored in `changes.json` |

Example: mention a Discord role only when tickets open, by editing `payload_important` in
`notify/discord.json`:

```json
"payload_important": {
  "content": "<@&123456789> {{summary}}",
  "embeds": [{ "title": "{{title}}", "description": "{{message}}", "url": "{{url}}", "color": 3046706 }]
}
```
