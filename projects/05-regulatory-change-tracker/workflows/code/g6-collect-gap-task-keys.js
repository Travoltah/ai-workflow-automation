// NODE: "Collect gap task keys"  (Code node, mode: Run Once for All Items)   · workflow 02, governance gap assessment
// Pairs each Jira response with its gap. A failed task is recorded with the error, and is tried again next time.
const planned = $('Plan gap tasks').all();
const keys = [];
const failures = [];
$input.all().forEach((item, i) => {
  const req = planned[item.pairedItem?.item ?? i]?.json || {};
  if (item.json.error || !item.json.key) failures.push({ item_id: req.item_id, error: JSON.stringify(item.json.error || item.json).slice(0, 300) });
  else keys.push({ item_id: req.item_id, jira_key: item.json.key });
});
return [{ json: { keys, failures } }];
