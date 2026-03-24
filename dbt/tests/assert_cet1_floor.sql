-- Fails if CET1 ratio drops below OSFI's 4.5% minimum.
-- Returns the failing rows with enough context to triage quickly.

select
    report_date,
    cet1_ratio,
    total_rwa_cad,
    round((0.045 - cet1_ratio) * 10000, 1)         as breach_bps,
    round(0.045 * total_rwa_cad - cet1, 2)         as capital_shortfall_cad
from {{ ref('mart_capital_adequacy') }}
where cet1_ratio < 0.045
order by cet1_ratio
