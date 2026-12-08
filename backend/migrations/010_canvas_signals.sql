CREATE TABLE flag_decks (
    code text PRIMARY KEY,
    classroom text NOT NULL
);
CREATE TABLE practice_flags (
    code text PRIMARY KEY,
    deck_code text NOT NULL REFERENCES flag_decks(code),
    hue text NOT NULL CHECK (hue IN ('amber','turquoise','ivory','plum')),
    emblem text NOT NULL CHECK (emblem IN ('stripe','dot','diamond','wave')),
    UNIQUE (code,deck_code)
);
CREATE TABLE cue_examples (
    ref text PRIMARY KEY,
    cue text NOT NULL CHECK (cue IN ('entry','pause','circle')),
    ordered_marks jsonb NOT NULL CHECK (jsonb_array_length(ordered_marks) BETWEEN 2 AND 6)
);
