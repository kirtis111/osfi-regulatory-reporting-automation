-- Checks that credit + market + operational RWA sums to total_rwa_cad.
-- Any divergence means something changed in the aggregation logic without
-- updating the final sum, which would silently distort all three ratios.
-- 0.01% tolerance covers floating point rounding in the intermediate calcs.

select
    report_date,
    total_rwa_cad,
    credit_rwa_cad + market_rwa_cad + operational_rwa_cad   as computed_total,
    abs(total_rwa_cad - (credit_rwa_cad + market_rwa_cad + operational_rwa_cad))
        / nullif(total_rwa_cad, 0)                           as rel_diff
from {{ ref('mart_capital_adequacy') }}
where
    abs(total_rwa_cad - (credit_rwa_cad + market_rwa_cad + operational_rwa_cad))
        / nullif(total_rwa_cad, 0) > 0.0001
