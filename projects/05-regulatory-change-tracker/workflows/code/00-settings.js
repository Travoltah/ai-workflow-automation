// NODE: "Settings"  (Code node, mode: Run Once for All Items)
// Settings live in the database and are edited in the setup console (http://localhost:8080/settings).
// "Load settings" returns them together with what the trigger received (webhook body, query, URL).
// This node merges the two into one item, so the rest of the workflow reads $('Settings').first().json as before
// and "Route" still sees the trigger's webhookUrl.
const row = $input.first().json;
if (!row.settings) {
  throw new Error('No settings found: reg.get_settings() returned nothing. Open the setup console and save the Settings page.');
}
return [{ json: { ...(row.trigger || {}), ...row.settings } }];
