-- Wave 2 tranche: W2-R201 material qualification + W2-R202 recipe_versions
-- Idempotent additive DDL; safe to re-run via ensure_wave2_schema()

-- ─── R201: raw_materials qualification / provenance ─────────────────────

ALTER TABLE raw_materials
    ADD COLUMN IF NOT EXISTS polymer_family        VARCHAR(40),
    ADD COLUMN IF NOT EXISTS manufacturer          VARCHAR(100),
    ADD COLUMN IF NOT EXISTS commercial_grade      VARCHAR(80),
    ADD COLUMN IF NOT EXISTS manufacturer_application_status VARCHAR(40),
    ADD COLUMN IF NOT EXISTS plant_qualification_status VARCHAR(30),
    ADD COLUMN IF NOT EXISTS qualification_scope   TEXT,
    ADD COLUMN IF NOT EXISTS source_type           VARCHAR(30),
    ADD COLUMN IF NOT EXISTS source_id             VARCHAR(100),
    ADD COLUMN IF NOT EXISTS source_revision       VARCHAR(40),
    ADD COLUMN IF NOT EXISTS valid_from            DATE,
    ADD COLUMN IF NOT EXISTS valid_to              DATE;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'raw_materials_plant_qualification_status_check'
    ) THEN
        ALTER TABLE raw_materials
            ADD CONSTRAINT raw_materials_plant_qualification_status_check
            CHECK (plant_qualification_status IS NULL OR plant_qualification_status IN (
                'APPROVED','CONDITIONAL','TECHNICAL_TRIAL_ONLY',
                'EXCLUDED_MEDICAL','UNKNOWN'
            ));
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS material_grade_qualification (
    id                          SERIAL PRIMARY KEY,
    material_grade              VARCHAR(50) NOT NULL REFERENCES raw_materials(material_grade),
    qualification_scope         TEXT,
    plant_qualification_status  VARCHAR(30) NOT NULL,
    source_type                 VARCHAR(30),
    source_id                   VARCHAR(100),
    source_revision             VARCHAR(40),
    valid_from                  DATE,
    valid_to                    DATE,
    approved_by                 VARCHAR(50),
    approved_at                 TIMESTAMPTZ,
    UNIQUE (material_grade, qualification_scope, valid_from)
);

CREATE OR REPLACE VIEW v_raw_materials_legacy AS
SELECT
    material_grade,
    material_name,
    supplier,
    COALESCE(
        CASE plant_qualification_status
            WHEN 'EXCLUDED_MEDICAL' THEN 'PACKAGING'
            WHEN 'TECHNICAL_TRIAL_ONLY' THEN 'SPECIAL'
            ELSE material_category
        END,
        material_category
    ) AS material_category,
    melt_index,
    density,
    is_special,
    scrap_per_layer_kg
FROM raw_materials;

-- ─── R202: recipe versions / layers ─────────────────────────────────────

CREATE TABLE IF NOT EXISTS recipe_versions (
    recipe_version_id   VARCHAR(40) PRIMARY KEY,
    product_type        VARCHAR(50) NOT NULL REFERENCES products(product_type),
    revision            VARCHAR(20) NOT NULL,
    process_route       VARCHAR(40),
    layer_count         INTEGER NOT NULL,
    status              VARCHAR(20) NOT NULL DEFAULT 'DRAFT'
        CHECK (status IN ('DRAFT','VALIDATED','RELEASED','RETIRED')),
    valid_from          TIMESTAMPTZ,
    valid_to            TIMESTAMPTZ,
    approved_by         VARCHAR(50),
    approved_at         TIMESTAMPTZ,
    change_reason       TEXT,
    source_type         VARCHAR(30),
    source_id           VARCHAR(100),
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (product_type, revision)
);

CREATE TABLE IF NOT EXISTS recipe_layers (
    id                      SERIAL PRIMARY KEY,
    recipe_version_id       VARCHAR(40) NOT NULL REFERENCES recipe_versions(recipe_version_id),
    layer_index             INTEGER NOT NULL,
    extruder_position       INTEGER,
    layer_name              VARCHAR(20),
    material_grade          VARCHAR(50) NOT NULL REFERENCES raw_materials(material_grade),
    ratio_pct               NUMERIC(5,2),
    target_layer_thickness_um INTEGER,
    UNIQUE (recipe_version_id, layer_index)
);

ALTER TABLE production_orders
    ADD COLUMN IF NOT EXISTS recipe_version_id VARCHAR(40)
        REFERENCES recipe_versions(recipe_version_id);

CREATE OR REPLACE VIEW v_recipes_flat AS
SELECT
    rv.product_type,
    rl.layer_index,
    COALESCE(rl.layer_name, chr(64 + rl.layer_index)) AS layer,
    rl.material_grade,
    rl.ratio_pct,
    rv.recipe_version_id,
    rv.status AS recipe_version_status
FROM recipe_versions rv
JOIN recipe_layers rl ON rl.recipe_version_id = rv.recipe_version_id
WHERE rv.status = 'RELEASED'
  AND (rv.valid_to IS NULL OR rv.valid_to > NOW());

-- Backfill RELEASED versions from legacy recipes (one version per product_type)
INSERT INTO recipe_versions (
    recipe_version_id, product_type, revision, layer_count, status, change_reason
)
SELECT
    'RV-' || product_type || '-MIGRATED',
    product_type,
    'MIGRATED-001',
    COUNT(*)::INTEGER,
    'RELEASED',
    'Wave2 migration from legacy recipes table'
FROM recipes
GROUP BY product_type
ON CONFLICT (recipe_version_id) DO NOTHING;

INSERT INTO recipe_layers (
    recipe_version_id, layer_index, layer_name, material_grade, ratio_pct
)
SELECT
    'RV-' || r.product_type || '-MIGRATED',
    ROW_NUMBER() OVER (PARTITION BY r.product_type ORDER BY r.layer)::INTEGER,
    COALESCE(r.layer_name, r.layer),
    r.material_grade,
    r.ratio_pct
FROM recipes r
ON CONFLICT (recipe_version_id, layer_index) DO NOTHING;

-- Registry-aligned qualification seeds (additive; does not overwrite existing grades)
INSERT INTO raw_materials (
    material_grade, material_name, material_category, plant_qualification_status,
    source_type, source_id, manufacturer
)
VALUES
    (
        'Purell PE 3020K',
        'LyondellBasell Purell PE 3020K',
        'MEDICAL_STD',
        'CONDITIONAL',
        'OFFICIAL_STANDARD',
        'SRC-MAT-PURELL-PE3020K',
        'LyondellBasell'
    ),
    (
        'Bormed DM55pharm',
        'Borealis Bormed DM55pharm',
        'MEDICAL_STD',
        'TECHNICAL_TRIAL_ONLY',
        'OFFICIAL_STANDARD',
        'SRC-MAT-BORMED-DM55PHARM',
        'Borealis'
    ),
    (
        'Exact 5101',
        'ExxonMobil Exact 5101',
        'PACKAGING',
        'EXCLUDED_MEDICAL',
        'OFFICIAL_STANDARD',
        'SRC-MAT-EXACT5101-NEGATIVE',
        'ExxonMobil'
    )
ON CONFLICT (material_grade) DO UPDATE SET
    plant_qualification_status = EXCLUDED.plant_qualification_status,
    source_type = EXCLUDED.source_type,
    source_id = EXCLUDED.source_id,
    manufacturer = EXCLUDED.manufacturer
WHERE raw_materials.plant_qualification_status IS NULL
   OR raw_materials.plant_qualification_status = 'UNKNOWN';