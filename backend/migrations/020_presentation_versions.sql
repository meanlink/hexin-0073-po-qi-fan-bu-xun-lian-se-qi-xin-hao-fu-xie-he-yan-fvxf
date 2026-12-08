CREATE TABLE flag_presentations (
    code text PRIMARY KEY,
    deck_code text NOT NULL REFERENCES flag_decks(code),
    goal_cue text NOT NULL CHECK (goal_cue IN ('entry','pause','circle')),
    UNIQUE (code,deck_code)
);
CREATE TABLE presentation_turns (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    scene_code text NOT NULL,
    deck_code text NOT NULL,
    revision smallint NOT NULL CHECK (revision >= 1),
    active boolean NOT NULL DEFAULT true,
    arranged_by text NOT NULL REFERENCES users(username),
    FOREIGN KEY (scene_code,deck_code) REFERENCES flag_presentations(code,deck_code),
    UNIQUE (scene_code,revision),
    UNIQUE (id,deck_code)
);
CREATE UNIQUE INDEX active_flag_turn ON presentation_turns(scene_code) WHERE active;

CREATE TABLE visible_panels (
    turn_id bigint NOT NULL,
    deck_code text NOT NULL,
    ordinal smallint NOT NULL CHECK (ordinal BETWEEN 1 AND 6),
    flag_code text NOT NULL,
    left_cm smallint NOT NULL CHECK (left_cm BETWEEN 0 AND 115),
    right_cm smallint NOT NULL CHECK (right_cm BETWEEN 5 AND 120 AND right_cm-left_cm >= 5),
    PRIMARY KEY (turn_id,ordinal),
    UNIQUE (turn_id,flag_code),
    FOREIGN KEY (turn_id,deck_code) REFERENCES presentation_turns(id,deck_code),
    FOREIGN KEY (flag_code,deck_code) REFERENCES practice_flags(code,deck_code)
);
