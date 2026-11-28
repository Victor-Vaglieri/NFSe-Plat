def normalize_database_url(url: str) -> str:
    stripped = url.strip()
    if stripped.startswith("postgres://"):
        return "postgresql://" + stripped[len("postgres://") :]
    return stripped
