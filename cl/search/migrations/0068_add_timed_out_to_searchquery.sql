BEGIN;
--
-- Add field timed_out to searchquery
--
ALTER TABLE "search_searchquery" ADD COLUMN "timed_out" boolean NULL;
COMMIT;
