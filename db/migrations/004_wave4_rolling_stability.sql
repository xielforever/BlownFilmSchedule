-- Wave 4 additive: rolling stability settings columns + learned observations

ALTER TABLE schedule_settings
    ADD COLUMN IF NOT EXISTS rolling_stability_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS rolling_stability_reference_run_id INTEGER,
    ADD COLUMN IF NOT EXISTS rolling_stability_machine_change_penalty INTEGER NOT NULL DEFAULT 10000,
    ADD COLUMN IF NOT EXISTS rolling_stability_start_shift_penalty_per_min INTEGER NOT NULL DEFAULT 100,
    ADD COLUMN IF NOT EXISTS rolling_stability_sequence_change_penalty INTEGER NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS rate_observations (
    machine_id          VARCHAR(20) NOT NULL,
    recipe_version_id   VARCHAR(50) NOT NULL,
    observed_rate_kg_h  NUMERIC(10,2) NOT NULL,
    sample_count        INTEGER NOT NULL DEFAULT 1,
    confidence          NUMERIC(5,4) NOT NULL DEFAULT 0,
    source_type         VARCHAR(20) NOT NULL DEFAULT 'LEARNED',
    recorded_at         TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (machine_id, recipe_version_id)
);

CREATE TABLE IF NOT EXISTS setup_duration_observations (
    machine_id              VARCHAR(20) NOT NULL,
    recipe_version_id       VARCHAR(50) NOT NULL,
    observed_setup_mins     INTEGER NOT NULL,
    sample_count            INTEGER NOT NULL DEFAULT 1,
    confidence              NUMERIC(5,4) NOT NULL DEFAULT 0,
    source_type             VARCHAR(20) NOT NULL DEFAULT 'LEARNED',
    recorded_at             TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (machine_id, recipe_version_id)
);