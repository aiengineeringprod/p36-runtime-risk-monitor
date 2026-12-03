# Azure deployment (template only)

`main.bicep` describes the target shape: Container Apps for the API and console, PostgreSQL Flexible Server,
and managed identity. It has **not** been deployed or validated in this build, and it does not call Azure OpenAI
because the monitor is deterministic (see ADR 0002).

Before use: review the parameters, store the API keys in Key Vault instead of plain parameters, and apply the
audit-table revoke in `deploy/init.sql`.
