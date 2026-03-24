{{
    config(materialized='view', schema='staging')
}}

with src as (
    select * from {{ source('raw', 'market_positions') }}
    {% if var('reporting_month') != 'all' %}
    where report_date = '{{ var("reporting_month") }}'
    {% endif %}
),

cleaned as (
    select
        trim(position_id)                               as position_id,
        cast(report_date       as date)                 as report_date,
        trim(lower(instrument_type))                    as instrument_type,
        trim(lower(asset_class))                        as asset_class,
        cast(notional_cad       as numeric(18,3))       as notional_cad,
        cast(mark_to_market_cad as numeric(18,3))       as mark_to_market_cad,
        cast(delta              as numeric(8,4))        as delta,  -- nullable for rate instruments
        round(mark_to_market_cad - notional_cad, 3)    as unrealized_pnl_cad

    from src
    where notional_cad > 0
)

select * from cleaned
