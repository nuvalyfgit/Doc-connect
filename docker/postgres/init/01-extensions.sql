-- Extensions the roadmap needs. Created on first database init only.
--   pg_trgm  -> task P2-02 (doctor/specialty/symptom search indexes)
--   postgis  -> task P3-11 ("doctors within 5 km")
--   unaccent -> accent-insensitive name matching
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS postgis;
