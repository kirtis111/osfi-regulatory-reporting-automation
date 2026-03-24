{{
    config(materialized='table', schema='marts')
}}

-- Final capital ratio table. This is what the export script reads.
-- One row per reporting month in history; filtered by reporting_month var for incremental runs.

with rwa as (
    select * from {{ ref('int_risk_weighted_assets') }}
),

cap as (
    select * from {{ ref('int_capital_components') }}
),

joined as (
    select
        r.report_date,

        -- capital amounts
        c.cet1,
        c.at1,
        c.tier1,

        -- Tier 2: instruments + capped general provisions (CAR §61)
        c.tier2_instruments
            + least(c.general_provision_pool, round(r.credit_rwa_cad * 0.0125, 2))
            as tier2,

        c.tier1
            + c.tier2_instruments
            + least(c.general_provision_pool, round(r.credit_rwa_cad * 0.0125, 2))
            as total_capital,

        -- rwa
        r.credit_rwa_cad,
        r.market_rwa_cad,
        r.operational_rwa_cad,
        r.total_rwa_cad,
        r.total_assets_cad,

        -- deductions carried through for schedule output
        c.deductions as regulatory_deductions,
        c.general_provision_pool,
        least(c.general_provision_pool, round(r.credit_rwa_cad * 0.0125, 2)) as general_provision_tier2

    from rwa r
    inner join cap c on r.report_date = c.report_date
),

ratios as (
    select
        *,
        round(cet1   / nullif(total_rwa_cad, 0), 6) as cet1_ratio,
        round(tier1  / nullif(total_rwa_cad, 0), 6) as tier1_ratio,
        round(total_capital / nullif(total_rwa_cad, 0), 6) as total_capital_ratio,
        round(cet1   / nullif(total_assets_cad, 0), 6) as leverage_proxy
    from joined
),

final as (
    select
        *,
        -- headroom in bps
        round((cet1_ratio - 0.045) * 10000, 1) as cet1_headroom_bps,
        -- MoM change — NULL for the first row in history
        round(
            (cet1_ratio - lag(cet1_ratio) over (order by report_date)) * 10000,
            1
        ) as mom_cet1_bps,
        -- compliance flag
        case
            when cet1_ratio  >= 0.045
             and tier1_ratio >= 0.060
             and total_capital_ratio >= 0.080
            then true
            else false
        end as all_mins_met
    from ratios
)

select * from final
order by report_date
