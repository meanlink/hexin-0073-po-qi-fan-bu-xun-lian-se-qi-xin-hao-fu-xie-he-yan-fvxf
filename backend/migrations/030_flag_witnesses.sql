CREATE TABLE cue_readings (
    turn_id bigint PRIMARY KEY REFERENCES presentation_turns(id),
    inferred_cue text NOT NULL CHECK (inferred_cue IN ('entry','pause','circle')),
    cue_probability numeric(8,7) NOT NULL CHECK (cue_probability BETWEEN 0 AND 1),
    "overlaps" jsonb NOT NULL,
    disposition text NOT NULL CHECK (disposition IN ('reposition','awaiting_witness')),
    recipe_digest char(64) NOT NULL
);
CREATE TABLE witnessed_views (
    turn_id bigint PRIMARY KEY REFERENCES cue_readings(turn_id),
    read_flags jsonb NOT NULL,
    teacher text NOT NULL REFERENCES users(username)
);
