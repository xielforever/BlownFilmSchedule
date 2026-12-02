-- Wave 2 tranche: W2-R203 .. W2-R208 (additive; solver behavior unchanged until Wave 3)
-- Idempotent; applied after 002 via ensure_wave2_schema()

-- ─── R203: machine × recipe standard rate ───────────────────────────────

CREATE TABLE IF NOT EXISTS machine_recipe_capability (
    id                  SERIAL PRIMARY KEY,
    machine_id          VARCHAR(20) NOT NULL REFERENCES machines(machine_id),
    recipe_version_id   VARCHAR(40) NOT NULL REFERENCES recipe_versions(recipe_version_id),
    eligible            BOOLEAN NOT NULL DEFAULT TRUE,
    standard_rate_kg_h    NUMERIC(10,2) NOT NULL,
    min_rate_kg_h       NUMERIC(10,2),
    max_rate_kg_h       NUMERIC(10,2),
    startup_rate_factor NUMERIC(4,2) DEFAULT 1.0,
    source_type         VARCHAR(30),
    source_id           VARCHAR(100),
    confidence          VARCHAR(20),
    valid_from          TIMESTAMPTZ,
    valid_to            TIMESTAMPTZ,
    UNIQUE (machine_id, recipe_version_id, valid_from)
);

-- ─── R204: machine process / material / feature capabilities ────────────

ALTER TABLE machines
    ADD COLUMN IF NOT EXISTS process_route VARCHAR(40),
    ADD COLUMN IF NOT EXISTS corona_capable BOOLEAN DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS medical_release_status VARCHAR(30);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'machines_process_route_check'
    ) THEN
        ALTER TABLE machines
            ADD CONSTRAINT machines_process_route_check
            CHECK (process_route IS NULL OR process_route IN (
                'UPWARD_AIR','DOWNWARD_WATER_QUENCH','UNKNOWN'
            ));
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS machine_process_capability (
    id              SERIAL PRIMARY KEY,
    machine_id      VARCHAR(20) NOT NULL REFERENCES machines(machine_id),
    process_route   VARCHAR(40) NOT NULL,
    eligible        BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (machine_id, process_route)
);

CREATE TABLE IF NOT EXISTS machine_material_capability (
    id              SERIAL PRIMARY KEY,
    machine_id      VARCHAR(20) NOT NULL REFERENCES machines(machine_id),
    polymer_family  VARCHAR(40) NOT NULL,
    max_layers      INTEGER,
    eligible        BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (machine_id, polymer_family)
);

CREATE TABLE IF NOT EXISTS machine_feature_capability (
    id              SERIAL PRIMARY KEY,
    machine_id      VARCHAR(20) NOT NULL REFERENCES machines(machine_id),
    feature_key     VARCHAR(40) NOT NULL,
    eligible        BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (machine_id, feature_key)
);

CREATE TABLE IF NOT EXISTS machine_extruder_lane_capability (
    id                  SERIAL PRIMARY KEY,
    machine_id          VARCHAR(20) NOT NULL REFERENCES machines(machine_id),
    extruder_position   INTEGER NOT NULL,
    allowed_polymer_families TEXT[],
    allowed_material_grades  TEXT[],
    UNIQUE (machine_id, extruder_position)
);

-- ─── R205: hygiene clearance matrix (parallel to gmp_clearance_matrix) ──

ALTER TABLE production_orders
    ADD COLUMN IF NOT EXISTS hygiene_change_class VARCHAR(40),
    ADD COLUMN IF NOT EXISTS cleaning_validation_group VARCHAR(40),
    ADD COLUMN IF NOT EXISTS product_contact_risk_group VARCHAR(40);

CREATE TABLE IF NOT EXISTS cleaning_clearance_matrix (
    id                      SERIAL PRIMARY KEY,
    from_hygiene_class      VARCHAR(40) NOT NULL,
    to_hygiene_class        VARCHAR(40) NOT NULL,
    clearance_time_mins     INTEGER NOT NULL,
    description             TEXT,
    is_enabled              BOOLEAN NOT NULL DEFAULT TRUE,
    source_type             VARCHAR(30),
    source_id               VARCHAR(100),
    UNIQUE (from_hygiene_class, to_hygiene_class)
);

-- ─── R206: lot states + material_reservations ─────────────────────────────

ALTER TABLE material_inventory DROP CONSTRAINT IF EXISTS material_inventory_status_check;

ALTER TABLE material_inventory
    ADD CONSTRAINT material_inventory_status_check
    CHECK (status IN (
        'IN_STOCK','IN_TRANSIT','RESERVED','DEPLETED',
        'RELEASED','QC_HOLD','QUARANTINE','REJECTED',
        'TECHNICAL_TRIAL_ONLY','EXPIRED'
    ));

CREATE TABLE IF NOT EXISTS material_reservations (
    id                  SERIAL PRIMARY KEY,
    material_grade      VARCHAR(50) NOT NULL REFERENCES raw_materials(material_grade),
    lot_number          VARCHAR(50),
    order_id            VARCHAR(20) REFERENCES production_orders(order_id),
    schedule_run_id     INTEGER REFERENCES schedule_runs(run_id),
    reserved_kg         NUMERIC(12,2) NOT NULL,
    status              VARCHAR(20) NOT NULL DEFAULT 'HOLD'
        CHECK (status IN ('HOLD','COMMITTED','RELEASED','CANCELLED')),
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    expires_at          TIMESTAMPTZ
);

-- ─── R207: plant_rule_provenance (metadata; does not alter schedule_settings) ─

CREATE TABLE IF NOT EXISTS plant_rule_provenance (
    rule_key            VARCHAR(80) PRIMARY KEY,
    rule_value_json     JSONB NOT NULL,
    source_type         VARCHAR(30) NOT NULL
        CHECK (source_type IN (
            'PLANT_SOP','PLANT_MASTER','ENGINEERING',
            'LEARNED','SIMULATED','OFFICIAL_STANDARD'
        )),
    regulatory_claim    BOOLEAN NOT NULL DEFAULT FALSE,
    source_id           VARCHAR(100),
    source_revision     VARCHAR(40),
    effective_from      TIMESTAMPTZ,
    effective_to        TIMESTAMPTZ,
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);

INSERT INTO plant_rule_provenance (
    rule_key, rule_value_json, source_type, regulatory_claim,
    source_id, source_revision
)
VALUES
    (
        'continuous_run_limit_mins',
        '{"value": 4320, "mirrors_schedule_settings": true}'::jsonb,
        'PLANT_SOP',
        FALSE,
        'SRC-RULE-CONTINUOUS-RUN',
        'W2-SEED-001'
    ),
    (
        'mandatory_cleaning_duration_mins',
        '{"value": 90}'::jsonb,
        'PLANT_SOP',
        FALSE,
        'SRC-RULE-MANDATORY-CLEAN',
        'W2-SEED-001'
    ),
    (
        'weekly_disinfection',
        '{"enabled": true, "day": 7, "start_time": "08:00", "duration_mins": 280}'::jsonb,
        'PLANT_SOP',
        FALSE,
        'SRC-RULE-WEEKLY-DISINFECTION',
        'W2-SEED-001'
    )
ON CONFLICT (rule_key) DO NOTHING;

-- ─── R208: snapshot field registry ──────────────────────────────────────

CREATE TABLE IF NOT EXISTS snapshot_field_registry (
    registry_version    INTEGER NOT NULL,
    entity_type         VARCHAR(40) NOT NULL,
    field_name          VARCHAR(80) NOT NULL,
    affects_dimensions  TEXT[] NOT NULL,
    introduced_in_wave  VARCHAR(10),
    PRIMARY KEY (registry_version, entity_type, field_name)
);

INSERT INTO snapshot_field_registry (
    registry_version, entity_type, field_name, affects_dimensions, introduced_in_wave
)
VALUES
    (2, 'order', 'corona_req', ARRAY['eligibility','setup'], 'W2-R208'),
    (2, 'order', 'core_size_inch', ARRAY['setup'], 'W2-R208'),
    (2, 'order', 'customer_class', ARRAY['objective'], 'W2-R208'),
    (2, 'order', 'recipe_version_id', ARRAY['duration','process'], 'W2-R208'),
    (2, 'order', 'hygiene_change_class', ARRAY['setup'], 'W2-R208'),
    (2, 'order', 'plant_qualification_status', ARRAY['eligibility'], 'W2-R208'),
    (2, 'machine', 'process_route', ARRAY['eligibility'], 'W2-R208'),
    (2, 'machine', 'corona_capable', ARRAY['eligibility'], 'W2-R208'),
    (2, 'process', 'layer_index', ARRAY['setup'], 'W2-R208'),
    (2, 'process', 'extruder_position', ARRAY['setup'], 'W2-R208'),
    (2, 'rule', 'cleaning_clearance_matrix', ARRAY['setup'], 'W2-R208'),
    (2, 'rule', 'plant_rule_provenance', ARRAY['lock'], 'W2-R208')
ON CONFLICT (registry_version, entity_type, field_name) DO NOTHING;