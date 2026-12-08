CREATE TABLE cue_plates (
    code text PRIMARY KEY,
    label text NOT NULL,
    active boolean NOT NULL DEFAULT false,
    sample_fingerprint char(64),
    created_by text REFERENCES users(username),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX active_cue_plate ON cue_plates((1)) WHERE active;

CREATE TABLE plate_activations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plate_code text NOT NULL REFERENCES cue_plates(code),
    activated_by text NOT NULL REFERENCES users(username),
    happened_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO cue_plates (code,label,active,created_by)
SELECT 'PLATE-STARTER','Initial handwritten cue table',true,username
FROM users WHERE role='admin' ORDER BY id LIMIT 1;
INSERT INTO cue_plates (code,label,active)
SELECT 'PLATE-STARTER','Initial handwritten cue table',true
WHERE NOT EXISTS (SELECT 1 FROM cue_plates WHERE code='PLATE-STARTER');

ALTER TABLE cue_examples ADD COLUMN plate_code text;
UPDATE cue_examples SET plate_code = 'PLATE-STARTER' WHERE plate_code IS NULL;
ALTER TABLE cue_examples ALTER COLUMN plate_code SET NOT NULL;
ALTER TABLE cue_examples
    ADD CONSTRAINT cue_examples_plate_fk FOREIGN KEY (plate_code) REFERENCES cue_plates(code);

ALTER TABLE witnessed_views DROP CONSTRAINT IF EXISTS witnessed_views_turn_id_fkey;
ALTER TABLE witnessed_views DROP CONSTRAINT IF EXISTS witnessed_views_pkey;

ALTER TABLE cue_readings ADD COLUMN plate_code text NOT NULL DEFAULT 'PLATE-STARTER';
ALTER TABLE cue_readings DROP CONSTRAINT cue_readings_pkey;
ALTER TABLE cue_readings ADD PRIMARY KEY (turn_id, plate_code);
ALTER TABLE cue_readings
    ADD CONSTRAINT cue_readings_plate_fk FOREIGN KEY (plate_code) REFERENCES cue_plates(code);

ALTER TABLE witnessed_views
    ADD CONSTRAINT witnessed_views_turn_id_fkey
    FOREIGN KEY (turn_id) REFERENCES presentation_turns(id);
ALTER TABLE witnessed_views ADD COLUMN plate_code text NOT NULL DEFAULT 'PLATE-STARTER';
ALTER TABLE witnessed_views ADD PRIMARY KEY (turn_id, plate_code);
ALTER TABLE witnessed_views
    ADD CONSTRAINT witnessed_views_plate_fk FOREIGN KEY (plate_code) REFERENCES cue_plates(code);

ALTER TABLE jobs ADD COLUMN dedupe_key text;
CREATE UNIQUE INDEX jobs_dedupe_key ON jobs(dedupe_key) WHERE dedupe_key IS NOT NULL;
