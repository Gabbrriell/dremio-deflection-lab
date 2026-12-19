# Eval report: extractive

Run at 20261219-2220 UTC on 44 questions (34 answerable from docs, 10 that should go to a human).

| Metric | Value | What it means |
|---|---|---|
| Deflection rate | 29.4% | answerable questions the bot got fully right (cited the right page + had every fact) |
| Answer precision | 37.0% | of everything it answered, how much was right |
| Wrong answer rate | 63.0% | of everything it answered, how much was wrong or shouldn't have been answered. The scary one |
| Escalation recall | 100.0% | tickets that needed a human and got one |
| Bad deflections | 0 | needed a human, got a bot answer instead |
| Missed deflections | 7 | answerable, but the bot handed off anyway |
| Retrieval hit rate | 97.1% | right page was in the top 5 chunks |
| Median latency | 0 ms | |

## Back-of-envelope impact

Assumptions (swap in real Zendesk numbers): 300 doc-answerable tickets/month, 20 min of agent time each.
At this deflection rate that's ~88 tickets/month and ~29.3 agent hours/month back.

## Misses

- **powerbi-server** (wrong_answer): What server address do I put in Power BI Desktop to connect to Dremio Cloud in the US?
  - missing: data.dremio.cloud
  - bot said: Set Up the Connection: In Power BI Desktop, click Get data, search for `Dremio` and select **Dremio Cloud**. To connect to Dremio from Power BI Desktop:
- **powerbi-sso-import** (wrong_answer): We turned on Power BI SSO but it isn't working with our Import mode reports. Is SSO supported with Import?
  - missing: directquery
  - bot said: Enable SSO to Dremio from Power BI: When Single Sign-On (SSO) is enabled, viewers of reports in Power BI Service run them under their own Power BI username instead of as the user who published the reports, or under the username of the user 
- **powerbi-gateway** (wrong_answer): what server address should I use when adding Dremio Cloud as a data source on the Power BI gateway (US region)?
  - missing: sql.dremio.cloud
  - bot said: Power BI Gateway: To enable Power BI users to connect to Dremio via Power BI Gateway: In Power BI Service, click **...** next to your profile picture at the top-right corner of the browser and navigate to **Settings > Manage gateways**.
- **pat-lifetime** (wrong_answer): How long can a personal access token last before it expires?
  - missing: 180
  - bot said: View PAT Metadata: The Personal Access Tokens page displays all the metadata for PATs, both active and expired, for your account. Select **Personal Access Tokens** from the account settings sidebar.
- **copy-formats** (wrong_answer): What file formats can COPY INTO load?
  - missing: csv, json, parquet
  - bot said: Parameters: - All files loaded in a `COPY INTO` operation must be of the same file format. The format of the file or files to copy data from.
- **copy-skip-bad-rows** (missed_deflection): copy into keeps failing on one bad row in my csv, can I make it skip bad records and load the rest?
  - escalated as `low_confidence`, retrieval hit: True
- **copy-error-history** (wrong_answer): Where can I see the records COPY INTO skipped because they couldn't be parsed?
  - missing: copy_errors_history
  - bot said: CSV Format Options: Every record that cannot be parsed in a CSV file is rejected; however, all records that can be parsed in the file are processed. Every record that cannot be parsed in a CSV file is rejected; however, all records that can
- **copy-target** (wrong_answer): Does COPY INTO create the target table for me or does it need to exist already, and what table type?
  - didn't cite the expected page
  - missing: iceberg
  - bot said: Parameters: To create a table inside a namespace like a folder, the namespace must already exist. - To create a table inside a namespace like a folder, the namespace must already exist.
- **vacuum-expire** (wrong_answer): How do I get rid of old Iceberg snapshots to save storage?
  - didn't cite the expected page
  - missing: expire snapshots
  - bot said: Table Management: - Use `VACUUM TABLE` to expire old snapshots and then remove the unreferenced files. Use `VACUUM TABLE` to expire old snapshots and delete these unreferenced files.
- **vacuum-default-age** (wrong_answer): If I run VACUUM TABLE EXPIRE SNAPSHOTS without older_than, which snapshots does it delete by default?
  - missing: five days / 5 days
  - bot said: Example 1: EXPIRE SNAPSHOTS older_than = '2023-04-20 00:00:00.000' retain_last = 20; { EXPIRE SNAPSHOTS [ older_than = <value> ]  [ retain_last = <value> ]
- **optimize-partition** (wrong_answer): Can I run OPTIMIZE on just one partition instead of the whole table?
  - missing: for partitions
  - bot said: Limitations: - You can run only one `OPTIMIZE TABLE` query at a time per table partition. - Sort ordering within partitions is not supported.
- **refl-raw-vs-agg** (missed_deflection): What's the difference between a raw reflection and an aggregation reflection?
  - escalated as `low_confidence`, retrieval hit: True
- **refl-was-used** (wrong_answer): how can I tell if my query actually used a reflection?
  - missing: explain plan / lightning / jobs page / chosen
  - bot said: Relationship between Reflections and Jobs: - CONSIDERED: the Reflection is defined on a dataset that is used in the query but was determined to not cover the query (for example the Reflection did not have a field that is used by the query).
- **refl-sum-avg** (wrong_answer): I want an aggregation reflection with SUM and AVG measures but the editor won't let me pick them. What do I do?
  - missing: view
  - bot said: Procedure: In the **Aggregations Reflections** section of the editor, click **Generate** to get recommended fields to use as dimensions and measures. In the **Aggregation Reflection** section of the editor, modify or accept the recommended 
- **s3-region** (missed_deflection): Our S3 bucket is in eu-west-1 but the Dremio Cloud project is in us-east-1. Will the S3 source work?
  - escalated as `low_confidence`, retrieval hit: True
- **s3-auth** (wrong_answer): What authentication does Dremio Cloud need to connect a private S3 bucket?
  - didn't cite the expected page
  - bot said: Authentication: - **No Authentication**: Select this option if no credentials are required because you are connecting the Nessie source to a public Amazon S3 bucket. This role could be attached to the EC2 instance or to an IAM role to assum
- **snowflake-impersonation-refl** (wrong_answer): If we enable user impersonation on our Snowflake source, can we still use reflections on it?
  - missing: not supported / aren't supported / are not supported / can't / cannot
  - bot said: User Impersonation: Before configuring a Snowflake source with user impersonation, perform the following steps: If you have not already, complete the steps in [User Impersonation](#user-impersonation] for configuring a Snowflake source with
- **snowflake-auth** (wrong_answer): what auth methods does the Snowflake source support?
  - missing: key-pair / key pair / keypair
  - bot said: General: Under **Password**, in the dropdown menu, choose a method for providing the Snowflake password. Under **Private Key** and **Private key passphrase**, in the dropdown menus, choose a method for providing the Snowflake private key an
- **rest-catalog-keys** (wrong_answer): When I connect an Iceberg REST catalog do I need to give Dremio my S3 access keys?
  - missing: vended
  - bot said: Iceberg REST Catalog: Dremio connects to any catalog supporting the Iceberg REST Catalog specification. - Description: Required field for an Iceberg REST Catalog.
- **rest-catalog-rename** (missed_deflection): I named my Iceberg REST catalog source wrong, can I rename it?
  - escalated as `low_confidence`, retrieval hit: True
- **engine-min-replicas** (missed_deflection): The first query of the morning is always slow on our engine. Which engine setting fixes that?
  - escalated as `low_confidence`, retrieval hit: True
- **engine-queue-timeout** (missed_deflection): How long can a query sit in the queue before the engine cancels it?
  - escalated as `low_confidence`, retrieval hit: True
- **engine-autostop** (wrong_answer): whats the default auto stop time for an engine's last replica?
  - missing: 2 hours / two hours
  - bot said: Add an Engine: The last replica auto stop is not valid when the minimum number of engine replicas is 1 or higher. For **Last Replica Auto-Stop**, enter the time to wait before deleting the last replica if engine is not in use.
- **slow-query-profile** (missed_deflection): A query is way slower than usual. Where do I look to see which part of it is slow?
  - escalated as `low_confidence`, retrieval hit: True
