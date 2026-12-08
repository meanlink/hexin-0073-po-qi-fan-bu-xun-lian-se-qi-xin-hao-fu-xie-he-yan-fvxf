from psycopg.types.json import Jsonb

from domain.plates import STARTER_PLATE

FLAGS = {
    "FLAG-A1": ("amber", "stripe"), "FLAG-T1": ("turquoise", "dot"),
    "FLAG-A2": ("amber", "diamond"), "FLAG-P1": ("plum", "dot"),
    "FLAG-P2": ("plum", "wave"), "FLAG-I1": ("ivory", "wave"),
    "FLAG-I2": ("ivory", "diamond"),
}

EXAMPLES = {
    "entry": [("FLAG-A1", "FLAG-T1", "FLAG-A2"), ("FLAG-A1", "FLAG-T1"),
              ("FLAG-A2", "FLAG-T1", "FLAG-A1"), ("FLAG-A1", "FLAG-I2", "FLAG-A2")],
    "pause": [("FLAG-P1", "FLAG-P2", "FLAG-P1"), ("FLAG-P2", "FLAG-P1"),
              ("FLAG-P1", "FLAG-P2"), ("FLAG-P1", "FLAG-P1", "FLAG-P2")],
    "circle": [("FLAG-I1", "FLAG-I2", "FLAG-I1"), ("FLAG-I1", "FLAG-I2"),
               ("FLAG-I2", "FLAG-I1", "FLAG-I2"), ("FLAG-I2", "FLAG-I1")],
}


def marks(order):
    return [{"hue": FLAGS[code][0], "emblem": FLAGS[code][1]} for code in order]


def seed(conn):
    conn.execute(
        """INSERT INTO flag_decks (code,classroom) VALUES ('DECK-C26','Maritime Museum Mock Card School')
           ON CONFLICT (code) DO NOTHING""",
    )
    conn.execute(
        """INSERT INTO flag_presentations (code,deck_code,goal_cue) VALUES ('SCENE-F02','DECK-C26','entry')
           ON CONFLICT (code) DO NOTHING""",
    )
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO practice_flags (code,deck_code,hue,emblem) VALUES (%s,'DECK-C26',%s,%s)
               ON CONFLICT (code) DO NOTHING""", [(code, *attributes) for code, attributes in FLAGS.items()],
        )
        cursor.executemany(
            """INSERT INTO cue_examples (ref,cue,ordered_marks,plate_code) VALUES (%s,%s,%s,%s)
               ON CONFLICT (ref) DO NOTHING""",
            [(f"CLASS-{label.upper()}-{i+1}", label, Jsonb(marks(order)), STARTER_PLATE)
             for label, examples in EXAMPLES.items() for i, order in enumerate(examples)],
        )
