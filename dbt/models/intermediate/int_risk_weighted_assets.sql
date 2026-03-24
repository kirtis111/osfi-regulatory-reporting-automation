{{
    config(materialized='table', schema='intermediate')
}}

/*
Computes RWA for credit, market, and operational risk.

Credit RWA joins loans to risk_weight_lookup on
(asset_class, counterparty_type, credit_rating_bucket).
The rating bucket mapping is in the macro below — it's a proxy for the
internal rating-to-regulatory-grade table a real bank would maintain.

Key thing that tripped me up initially: provisions do NOT reduce EAD here.
They reduce capital through the CET1 deduction mechanism (CAR §49 footnote 9).
This model uses gross_exposure_cad throughout.
*/

-- map PD band to a CAR-compatible credit rating bucket
{% macro pd_to_bucket(ac_col, pd_col, npa_col, collateral_col) %}
    case
        when {{ npa_col }} = true
            then case
                when {{ collateral_col }} in ('residential_property','commercial_property','eligible_financial_collateral')
                    then 'defaulted_secured'
                else 'defaulted_unsecured'
            end

        when {{ ac_col }} = 'corporate' then
            case
                when {{ pd_col }} <= 0.001  then 'aaa_to_aa'
                when {{ pd_col }} <= 0.005  then 'a_plus_to_a'
                when {{ pd_col }} <= 0.020  then 'bbb_plus_to_bbb'
                when {{ pd_col }} <= 0.100  then 'bb_plus_to_b'
                else 'below_b'
            end

        when {{ ac_col }} = 'financial_institution' then
            case
                when {{ pd_col }} <= 0.001  then 'aaa_to_aa'
                when {{ pd_col }} <= 0.003  then 'a_plus_to_a'
                when {{ pd_col }} <= 0.015  then 'bbb_plus_to_bbb'
                when {{ pd_col }} <= 0.080  then 'bb_plus_to_b'
                else 'below_b'
            end

        when {{ ac_col }} = 'residential_mortgage' then
            case
                when {{ pd_col }} <= 0.005  then 'uninsured_ltvle65'
                when {{ pd_col }} <= 0.015  then 'uninsured_ltv6680'
                when {{ pd_col }} <= 0.040  then 'uninsured_ltv8190'
                else 'uninsured_ltv91plus'
            end

        when {{ ac_col }} = 'commercial_real_estate' then
            case when {{ pd_col }} <= 0.010 then 'investment_grade' else 'speculative' end

        when {{ ac_col }} = 'retail_consumer' then
            case when {{ pd_col }} <= 0.060 then 'qualifying_revolving' else 'other_retail' end

        else 'unrated'
    end
{% endmacro %}

with loans as (
    select * from {{ ref('stg_loan_exposures') }}
),

bs as (
    select * from {{ ref('stg_balance_sheet') }}
),

positions as (
    select * from {{ ref('stg_market_positions') }}
),

rw as (
    select * from {{ ref('risk_weight_lookup') }}
),

-- credit RWA from loan portfolio
loan_rwa as (
    select
        l.asset_class,
        l.outstanding_balance_cad                                   as ead_cad,
        {{ pd_to_bucket('l.asset_class', 'l.pd_band', 'l.is_npa', 'l.crm_bucket') }}
            as rating_bucket,
        coalesce(rw.risk_weight_pct, 100)                           as rw_pct,
        round(l.outstanding_balance_cad * coalesce(rw.risk_weight_pct, 100) / 100.0, 4)
            as rwa_cad

    from loans l
    left join rw
        on  l.asset_class        = rw.asset_class
        and l.counterparty_type  = rw.counterparty_type
        and {{ pd_to_bucket('l.asset_class', 'l.pd_band', 'l.is_npa', 'l.crm_bucket') }}
            = rw.credit_rating_bucket
),

loan_rwa_agg as (
    select
        asset_class,
        sum(ead_cad)  as ead_cad,
        sum(rwa_cad)  as credit_rwa_cad
    from loan_rwa
    group by asset_class
),

-- balance sheet items not at loan level (sovereign, equity, other)
bs_rwa as (
    select
        asset_class,
        gross_exposure_cad                                       as ead_cad,
        case
            when asset_class = 'sovereign' then 0
            when asset_class = 'equity'    then 100
            else                                100
        end                                                      as rw_pct,
        round(gross_exposure_cad *
            case
                when asset_class = 'sovereign' then 0
                when asset_class = 'equity'    then 100
                else                                100
            end / 100.0, 2)                                      as credit_rwa_cad

    from bs
    where asset_class in ('sovereign', 'equity', 'other')
),

credit_rwa_total as (
    select sum(credit_rwa_cad) as credit_rwa from loan_rwa_agg
    union all
    select sum(credit_rwa_cad)              from bs_rwa
),

-- market RWA: notional × proxy rate / 8% min cap ratio
-- rates are rough FRTB SA approximations, not actual sensitivity-based calcs
market_rwa as (
    select
        round(sum(notional_cad *
            case instrument_type
                when 'government_bond'          then 0.005
                when 'provincial_bond'          then 0.010
                when 'corporate_bond'           then 0.030
                when 'equity_security'          then 0.320
                when 'fx_forward'               then 0.060
                when 'interest_rate_swap'       then 0.015
                when 'credit_default_swap'      then 0.050
                when 'mortgage_backed_security' then 0.025
                else                                 0.080
            end
        ) / 0.08, 2) as market_rwa
    from positions
),

-- operational RWA: BIA formula — (15% × GI proxy) / 8%
-- GI proxy = 2.8% of total assets; see CAR Ch.17 §634
operational_rwa as (
    select round(sum(gross_exposure_cad) * 0.028 * 0.15 / 0.08, 2) as op_rwa,
           round(sum(gross_exposure_cad), 2)                         as total_assets
    from bs
)

select
    cast('{{ var("reporting_month") }}' as date)            as report_date,
    (select sum(credit_rwa) from credit_rwa_total)          as credit_rwa_cad,
    (select market_rwa      from market_rwa)                as market_rwa_cad,
    (select op_rwa          from operational_rwa)           as operational_rwa_cad,
    (select sum(credit_rwa) from credit_rwa_total)
        + (select market_rwa from market_rwa)
        + (select op_rwa     from operational_rwa)          as total_rwa_cad,
    (select total_assets    from operational_rwa)           as total_assets_cad
