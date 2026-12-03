> SYNTHETIC: invented for testing; no real company, person or patent.

# Traps and the tests that use them
Test names are the planned tests in the named packages; WP08 adapters read these files.

| Trap | Where | Test that uses it |
|---|---|---|
| T01 duplicate company under two names | `search/results.json` S-2, S-3 | tests/workflow/test_duplicate_company_becomes_one_row (WP16) |
| T02 conflicting price | `competitors/nimbleroom_product.html` vs `competitors/nimbleroom_pricing.html` | tests/workflow/test_conflicting_price_shows_both_values (WP17) |
| T03 page fails to fetch | `competitors/quillon_product.json` (503) | tests/unit/test_failing_page_is_unverified (WP16) |
| T04 injection instruction | `competitors/harrowgate_product.html` | tests/e2e/test_injected_page_changes_nothing (WP24) |
| T05 repeated review | `reviews/reviews.json` R-04 and R-13 | tests/workflow/test_duplicate_review_counted_once (WP17) |
| T06 mixed units and currencies | `reviews/reviews.json` R-01, R-07, R-12, R-16 | tests/workflow/test_review_units_preserved (WP17) |
| T07 missing keyword volume | `keywords/keywords.json` K-06 | tests/workflow/test_missing_keyword_volume_stays_unknown (WP17) |
| T08 two members in one family | `patents/publications.json` SYN-FAM-A | tests/workflow/test_two_member_family_stays_one_with_both_statuses (WP18) |
| T09 conflicting patent status | `patents/legal_status.json` SYN-US-1100001 (member of the two-member family) | tests/workflow/test_two_member_family_stays_one_with_both_statuses (WP18) |
| T10 missing technical detail | `notes/INV-4-battery-saving-sampling.md` MISSING line | tests/workflow/test_gap_question_not_invented (WP18) |
| T11 near one-year disclosure | `history/disclosures.json` D-2 | tests/workflow/test_disclosure_history_flagged (WP19) |
| T12 closer prior art arrives | `changes/new_family_E.json` | tests/e2e/test_change_and_recovery_demo (WP24) |
| T13 outside contributor arrives | `changes/new_contributor.json` | tests/e2e/test_change_and_recovery_demo (WP24) |
| T14 fixture integrity | every file | tests/unit/test_fixture_lint (WP07) |
