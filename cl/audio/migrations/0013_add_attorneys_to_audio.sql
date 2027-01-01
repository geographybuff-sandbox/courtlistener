BEGIN;
--
-- Add field attorneys to audio
--
ALTER TABLE "audio_audio" ADD COLUMN "attorneys" text DEFAULT '' NOT NULL;
ALTER TABLE "audio_audio" ALTER COLUMN "attorneys" DROP DEFAULT;
--
-- Add field attorneys to audioevent
--
ALTER TABLE "audio_audioevent" ADD COLUMN "attorneys" text DEFAULT '' NOT NULL;
ALTER TABLE "audio_audioevent" ALTER COLUMN "attorneys" DROP DEFAULT;
COMMIT;
