{{
    config(materialized='view', schema='staging')
}}

with src as (
    select * from {{ source('raw', 'bank_balance_sheet') }}
),

cleaned as (
    select
        cast(report_date       as date)           as report_date,
        trim(lower(asset_class))                  as asset_class,
        trim(lower(segment))                      as segment,
        cast(gross_exposure_cad as numeric(18,2)) as gross_exposure_cad,
        cast(provision_amount   as numeric(18,2)) as provision_amount,
        cast(book_value_cad     as numeric(18,2)) as book_value_cad,

        -- used in int_capital_components to identify near-fully-provisioned items
        round(
            cast(provision_amount as numeric(18,6))
            / nullif(cast(gross_exposure_cad as numeric(18,6)), 0),
            6
        ) as provision_coverage_ratio

    from src
    where
        gross_exposure_cad > 0
        and report_date is not null
)

select *
from cleaned
{% if var('reporting_month') != 'all' %}
where report_date = '{{ var("reporting_month") }}'::date
{% endif %}
