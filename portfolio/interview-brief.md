# Interview Brief

## 30-Second Version

I built an operations analytics model for a small restaurant operating across three delivery marketplaces. The raw data came from different reports and was difficult to reconcile, so I separated orders, item lines and settlement transactions, encoded product and packaging rules, added validation checks, and built a Streamlit dashboard. The analysis showed that the platforms were individually positive before shared costs, but the combined contribution was far below the store's rent, wages and utilities. The project demonstrates how I handle messy data, define reliable metrics and communicate uncertainty.

## Why Did You Use A Range?

Some bundle orders did not contain the customer's selected options. Rather than invent a choice or use an arbitrary midpoint, I calculated the lowest and highest valid standard cost under the confirmed rules. That keeps the conclusion honest and tells the business exactly what evidence is missing.

## How Did You Avoid Double Counting?

I defined a settlement transaction grain and normalized signed money movements. A merchant recharge was not treated as promotion consumption. Platform-funded promotion was not added again when it was already reflected in the settlement amount. Shared rent and wages were deducted once for the entity rather than once per marketplace.

## What Was The Most Important Data-Quality Issue?

A spreadsheet row was not always an order. One order could have multiple item lines or multiple settlement transactions, and a pre-order could cross dates. Defining the grain and reconciling the correct keys was more important than writing the final aggregation.

## What Would You Improve Next?

I would load the normalized data into DuckDB or PostgreSQL, reproduce the checks in SQL, publish a synthetic public dataset, and rebuild the executive view in Power BI or Tableau. I would also add monitoring for new files, missing days and reconciliation failures.

## What Did You Learn About Business Communication?

I learned to separate observed facts, calculated results and hypotheses. The data can show that orders fell and that a balance changed; it cannot automatically prove why customers changed behavior. That distinction keeps recommendations useful without overstating evidence.

## AI Collaboration Disclosure

The project was built with AI-assisted coding and review. The business definitions, source-file interpretation, rule confirmation, validation decisions and final judgment came from the project owner. Public materials should describe this accurately rather than claiming that every line of code was written manually.
