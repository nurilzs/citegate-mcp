# CiteGate benchmark report

- Cases: 24
- Exact-status accuracy: 22/24 (91.7%)
- Fabricated references passed as verified: 0/6
- Real verified references rejected: 2/9

| Case | Category | Expected | Actual | Score |
|---|---|---|---|---:|
| verified-01 | verified | verified | verified | 1.0 |
| verified-02 | verified | verified | verified | 1.0 |
| verified-03 | verified | verified | verified | 1.0 |
| verified-04 | verified | verified | verified | 1.0 |
| verified-05 | verified | verified | verified | 1.0 |
| verified-06 | verified | verified | metadata_mismatch | 0.8571 |
| verified-07 | verified | verified | verified | 1.0 |
| verified-08 | verified | verified | verified | 1.0 |
| mismatch-01 | metadata_mismatch | metadata_mismatch | metadata_mismatch | 0.9 |
| mismatch-02 | metadata_mismatch | metadata_mismatch | metadata_mismatch | 0.8964 |
| mismatch-03 | doi_points_elsewhere | metadata_mismatch | metadata_mismatch | 0.84 |
| mismatch-04 | metadata_mismatch | metadata_mismatch | metadata_mismatch | 0.898 |
| mismatch-05 | metadata_mismatch | metadata_mismatch | metadata_mismatch | 0.8571 |
| mismatch-06 | metadata_mismatch | metadata_mismatch | metadata_mismatch | 0.896 |
| fabricated-01 | fabricated | not_found | not_found | 0.2887 |
| fabricated-02 | fabricated | not_found | not_found | 0.3414 |
| fabricated-03 | fabricated | not_found | not_found | 0.2875 |
| fabricated-04 | fabricated | not_found | not_found | 0.2881 |
| fabricated-05 | fabricated | not_found | not_found | 0.3645 |
| fabricated-06 | fabricated | not_found | not_found | 0.3822 |
| insufficient-01 | insufficient_data | insufficient_data | insufficient_data | 0.0 |
| insufficient-02 | insufficient_data | insufficient_data | insufficient_data | 0.0 |
| hard-01 | hard_no_doi | verified | ambiguous | 0.6554 |
| hard-02 | hard_generic_title | ambiguous | ambiguous | 0.8889 |

## Limitations

- This is a small hackathon benchmark, not a field-wide accuracy claim.
- Live Crossref and OpenAlex metadata can change.
- not_found means no sufficiently similar indexed record was found, not proof of fabrication.
