{{
    config(materialized='view', schema='staging')
}}

with src as (
    select * from {{ source('raw', 'loan_portfolio') }}
),

cleaned as (
    select
        trim(loan_id)                                  as loan_id,
        trim(lower(asset_class))                       as asset_class,
        trim(lower(counterparty_type))                 as counterparty_type,
        trim(lower(collateral_type))                   as collateral_type,
        cast(origination_date          as date)        as origination_date,
        cast(maturity_date             as date)        as maturity_date,
        cast(outstanding_balance_cad   as numeric(18,4)) as outstanding_balance_cad,
        cast(pd_band                   as numeric(10,6)) as pd_band,
        cast(lgd_estimate              as numeric(10,4)) as lgd_estimate,

        -- residual days: used for maturity tiering in CRM haircut tables (CAR Ch.7)
        cast(maturity_date as date) - cast('{{ var("reporting_month") }}' as date)
            as days_to_maturity,

        -- EL is an ICAAP input, not an SA regulatory capital figure
        round(
            cast(outstanding_balance_cad as numeric(18,6))
            * cast(pd_band as numeric(10,6))
            * cast(lgd_estimate as numeric(10,6)),
            4
        ) as expected_loss_cad

    from src
    where loan_id is not null
      and outstanding_balance_cad is not null
),

with_flags as (
    select
        *,

        -- NPA: PD > 15% or facility past maturity.
        -- This triggers the 'defaulted_*' bucket in the risk weight join.
        -- First pass used just PD > 0.15 but that missed matured facilities
        -- sitting open in the system — added the days_to_maturity check after
        -- finding a cluster of 100%+ RW loans that weren't being flagged.
        case
            when pd_band > 0.15         then true
            when days_to_maturity < 0   then true
            else false
        end as is_npa,

        case
            when collateral_type = 'cash_collateral'      then 'eligible_financial_collateral'
            when collateral_type = 'residential_property' then 'residential_property'
            when collateral_type = 'commercial_property'  then 'commercial_property'
            else 'unsecured'
        end as crm_bucket

    from cleaned
)

select * from with_flags
