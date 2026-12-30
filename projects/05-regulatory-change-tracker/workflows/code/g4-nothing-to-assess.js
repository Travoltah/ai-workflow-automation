// NODE: "Nothing to assess"  (Code node, mode: Run Once for All Items)   · workflow 02, governance gap assessment
// Every batch is already done (for example a second click): save nothing, so the assessment is simply marked done.
return [{ json: { assessment_id: $('Plan assessment').first().json.assessment_id, results: [] } }];
