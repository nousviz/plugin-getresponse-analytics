-- down.sql — rollback for getresponse-analytics migrations
--
-- Drops everything 001_getresponse_schema.sql created. Run by NousViz
-- core when the operator uninstalls the plugin with "Remove data"
-- checked.
--
-- Drop order: getresponse_newsletters has FK → getresponse_campaigns;
-- drop dependents first.

DROP TABLE IF EXISTS getresponse_newsletters;
DROP TABLE IF EXISTS getresponse_subscribers_history;
DROP TABLE IF EXISTS getresponse_campaigns;
DROP TABLE IF EXISTS getresponse_sync_state;
