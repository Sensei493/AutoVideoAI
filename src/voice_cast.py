import unicodedata


VOICE_PRESETS = {
    "female": {
        "voice": "ff_siwis",
        "speed": 0.95
    },
    "male": {
        "voice": "am_michael",
        "speed": 0.95
    }
}


def normalize(value):
    value = str(value or "").strip().lower()
    value = unicodedata.normalize("NFKD", value)
    return "".join(
        char for char in value
        if not unicodedata.combining(char)
    )


def get_character_voice(profile):
    gender = normalize(
        profile.get("gender", profile.get("sexe", ""))
    )

    if gender in ("male", "masculin", "homme", "m"):
        preset = VOICE_PRESETS["male"]
    else:
        preset = VOICE_PRESETS["female"]

    return preset.copy()
