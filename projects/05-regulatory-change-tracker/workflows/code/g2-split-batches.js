// NODE: "One item per batch"  (Code node, mode: Run Once for All Items)   · workflow 02, governance gap assessment
// Turns the planned requests into one item each, so the AI step calls the model once per batch.
return $input.first().json.requests.map((r) => ({ json: r }));
