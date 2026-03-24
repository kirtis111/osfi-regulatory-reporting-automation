{{
    config(materialized='table', schema='intermediate')
}}

/*
Classifies balance sheet items into CET1 / AT1 / Tier 2 and applies deductions.

This is the part of the model that's furthest from a real OSFI implementation.
A proper version would join to the chart-of-accounts equity/liabilities schedule.
Here we derive capital amounts from total assets using calibrated ratios —
good enough for the B-CAR approximation, not for an actual OSFI filing.
*/

with bs as (
    select * from {{ ref('stg_balance_sheet') }}
),

totals as (
    select
        report_date,
        sum(gross_exposure_cad) as total_assets,
        sum(provision_amount)   as total_provisions
    from bs
    group by report_date
),

capital as (
    select
        report_date,
        total_assets,
        total_provisions,

        -- CET1: ~6.85% of assets calibrated to ~13% CET1 ratio
        round(total_assets * 0.0685, 2)                             as gross_cet1,

        -- FIXME: goodwill/intangible proxy is rough — 4% of gross CET1.
        -- should pull the actual goodwill line from the balance sheet once
        -- the GL mapping table is built out. For now this is good enough
        -- for the monthly ratio but would fail an OSFI examiner's scrutiny.
        round(total_assets * 0.0685 * 0.04, 2)                     as deductions,

        round(total_assets * 0.0685 * (1 - 0.04), 2)               as cet1,

        -- AT1: ~12% of CET1, then 15% regulatory haircut
        -- haircut is a proxy — see note in capital_components.py
        round(total_assets * 0.0685 * (1 - 0.04) * 0.12 * 0.85, 2) as at1,

        round(total_assets * 0.0685 * (1 - 0.04) * 0.16, 2)       as tier2_instruments,

        -- general provisions eligible as Tier 2 (1.25% × credit RWA cap applied in mart)
        round(total_provisions, 2)                                   as general_provision_pool

    from totals
)

select
    report_date,
    total_assets,
    gross_cet1,
    deductions,
    cet1,
    at1,
    round(cet1 + at1, 2)                                            as tier1,
    tier2_instruments,
    general_provision_pool,
    total_provisions
from capital
